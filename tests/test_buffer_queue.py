"""Nút page Buffer trên tin video + xếp hàng chờ, không đụng publisher Facebook."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from toolsauto.adapters.contracts import PublishResult
from toolsauto.constants import JobStatus
from toolsauto.core.database.models import Base, Job, ViralMaterial
from toolsauto.core.notifier import formatting as nf
from toolsauto.features.buffer.queue_job import queue_reup, schedule_reup, sweep_unscheduled_ready, taken_slots


CHANNELS = [
    {"id": "6ab38f18ea19ca0bdec2d72d", "name": "Sống Nhẹ Tuổi 40"},
    {"id": "6ab38f18ea19ca0bdec2d72e", "name": "Mê Câu Cá"},
]


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    session = factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_nut_page_nam_tren_nut_da_dang(monkeypatch):
    monkeypatch.setattr(nf, "_buffer_channels", lambda: CHANNELS)
    buttons = nf.material_ready_buttons(SimpleNamespace(id=12))
    flat = [b for row in buttons for b in row]
    assert flat[-1]["callback_data"] == "dadang:12"
    assert flat[0]["callback_data"] == "bq:12:6ab38f18ea19ca0bdec2d72d"
    assert all(len(b["callback_data"].encode()) <= 64 for b in flat)


def test_khong_co_caption_thi_khong_goi_buffer(db, monkeypatch):
    called = {"n": 0}

    class Fake:
        def publish(self, job):
            called["n"] += 1
            return PublishResult(ok=True, external_post_id="x")

    monkeypatch.setattr("toolsauto.features.buffer.queue_job._channels", lambda: CHANNELS)
    monkeypatch.setattr("toolsauto.features.buffer.queue_job.BufferAdapter", Fake)
    mat = ViralMaterial(platform="tiktok", url="https://t/1", ai_caption=None)
    db.add(mat)
    db.commit()
    ok, msg = queue_reup(db, mat.id, CHANNELS[0]["id"])
    assert ok is False
    assert "caption" in msg.lower()
    assert called["n"] == 0
    assert db.query(Job).count() == 0


def test_xep_hang_mot_lan(db, monkeypatch):
    class Fake:
        def publish(self, job):
            assert job.caption.startswith("Câu hay")
            assert "#ca" in job.caption
            assert job.media_path is None
            assert job.viral_material_id
            assert job.target_page == CHANNELS[0]["id"]
            assert job.schedule_ts == 0
            return PublishResult(ok=True, external_post_id="buf_1", details={"dueAt": "2026-09-24T10:00:00.000Z"})

    monkeypatch.setattr("toolsauto.features.buffer.queue_job._channels", lambda: CHANNELS)
    monkeypatch.setattr("toolsauto.features.buffer.queue_job.BufferAdapter", Fake)
    mat = ViralMaterial(
        platform="tiktok",
        url="https://t/2",
        ai_caption="Câu hay",
        ai_hashtags='["#ca"]',
    )
    db.add(mat)
    db.commit()
    ok, msg = queue_reup(db, mat.id, CHANNELS[0]["id"])
    assert ok is True
    assert "Sống Nhẹ Tuổi 40" in msg
    job = db.query(Job).one()
    assert job.status == JobStatus.DONE
    assert job.external_post_id == "buf_1"
    assert job.platform == "buffer"
    db.refresh(mat)
    assert mat.target_page == CHANNELS[0]["id"]

    ok2, msg2 = queue_reup(db, mat.id, CHANNELS[0]["id"])
    assert ok2 is True
    assert "rồi" in msg2
    assert db.query(Job).count() == 1


def test_double_tap_running_job_blocks_duplicate(db, monkeypatch):
    calls = []
    class Fake:
        def publish(self, job):
            calls.append(job.id)
            return PublishResult(ok=True, external_post_id="buf_2")

    monkeypatch.setattr("toolsauto.features.buffer.queue_job._channels", lambda: CHANNELS)
    monkeypatch.setattr("toolsauto.features.buffer.queue_job.BufferAdapter", Fake)
    mat = ViralMaterial(platform="tiktok", url="https://t/double", ai_caption="Demo")
    db.add(mat)
    db.commit()

    # Pre-insert a RUNNING job simulating concurrent click
    running_job = Job(
        platform="buffer",
        caption="Demo",
        viral_material_id=mat.id,
        target_page=CHANNELS[0]["id"],
        status=JobStatus.RUNNING,
    )
    db.add(running_job)
    db.commit()

    ok, msg = queue_reup(db, mat.id, CHANNELS[0]["id"])
    assert ok is False
    assert "Đang xử lý" in msg
    assert len(calls) == 0


def test_http_429_fails_job_and_frees_video(db, monkeypatch):
    class Fake429:
        def publish(self, job):
            return PublishResult(ok=False, error="Buffer HTTP 429. Rate limit exceeded.")

    monkeypatch.setattr("toolsauto.features.buffer.queue_job._channels", lambda: CHANNELS)
    monkeypatch.setattr("toolsauto.features.buffer.queue_job.BufferAdapter", Fake429)
    mat = ViralMaterial(platform="tiktok", url="https://t/429", ai_caption="Demo 429")
    db.add(mat)
    db.commit()

    ok, msg = queue_reup(db, mat.id, CHANNELS[0]["id"])
    assert ok is False
    assert "429" in msg
    job = db.query(Job).filter(Job.viral_material_id == mat.id).one()
    assert job.status == JobStatus.FAILED
    assert job.schedule_ts == 0
    assert not (job.external_post_id or "").strip()


def test_http_429_schedule_keeps_slot_and_allows_retry(db, monkeypatch):
    when_ts = int(time.time()) + 3600

    class Fake429:
        def publish(self, job):
            return PublishResult(ok=False, error="Buffer HTTP 429. Vui lòng thử lại sau 54000s.")

    monkeypatch.setattr("toolsauto.features.buffer.queue_job._channels", lambda: CHANNELS)
    monkeypatch.setattr("toolsauto.features.buffer.queue_job.BufferAdapter", Fake429)
    monkeypatch.setattr("toolsauto.features.buffer.queue_job._quota_block", lambda *a, **k: None)
    mat = ViralMaterial(platform="tiktok", url="https://t/429s", ai_caption="Demo 429 slot")
    db.add(mat)
    db.commit()

    ok, msg = schedule_reup(db, mat.id, CHANNELS[0]["id"], when_ts)
    assert ok is False
    assert "429" in msg
    job = db.query(Job).one()
    assert job.status == JobStatus.FAILED
    assert job.schedule_ts == when_ts
    assert when_ts not in taken_slots(db, CHANNELS[0]["id"])

    ok2, _msg2 = schedule_reup(db, mat.id, CHANNELS[0]["id"], when_ts)
    assert ok2 is False
    assert db.query(Job).count() == 2


def test_sweep_stops_whole_pass_on_429(db, monkeypatch):
    calls = []

    def fake_auto(_db, material_id):
        calls.append(material_id)
        return False, "Buffer HTTP 429. Vui lòng thử lại sau 54000s."

    monkeypatch.setattr("toolsauto.features.buffer.queue_job._channel_blocked_quietly", lambda _cid: None)
    monkeypatch.setattr("toolsauto.features.buffer.queue_job.auto_schedule_ready", fake_auto)
    for idx, channel in enumerate(CHANNELS):
        db.add(
            ViralMaterial(
                platform="tiktok",
                url=f"https://t/sweep-{idx}",
                status="READY",
                target_page=channel["id"],
                ai_caption="Sẵn",
            )
        )
    db.commit()

    assert sweep_unscheduled_ready(db, limit=4) == 0
    assert len(calls) == 1


def test_sweep_skips_locked_channel_and_schedules_next(db, monkeypatch):
    calls = []

    def fake_block(channel_id):
        if channel_id == CHANNELS[0]["id"]:
            return "Key của kênh đang cooldown."
        return None

    def fake_auto(_db, material_id):
        calls.append(material_id)
        return True, "đã hẹn"

    monkeypatch.setattr("toolsauto.features.buffer.queue_job._channel_blocked_quietly", fake_block)
    monkeypatch.setattr("toolsauto.features.buffer.queue_job.auto_schedule_ready", fake_auto)
    for idx, channel in enumerate(CHANNELS):
        db.add(
            ViralMaterial(
                platform="tiktok",
                url=f"https://t/skip-{idx}",
                status="READY",
                target_page=channel["id"],
                ai_caption="Sẵn",
            )
        )
    db.commit()

    assert sweep_unscheduled_ready(db, limit=4) == 1
    mats = db.query(ViralMaterial).order_by(ViralMaterial.id).all()
    assert calls == [mats[1].id]


def test_queue_full_skips_quota_request(db, monkeypatch):
    """Kênh đã 10 bài thì báo kín ngay, không tốn request hỏi suất (PLAN-086)."""
    calls = {"n": 0}

    def _count(*a, **k):
        calls["n"] += 1
        return None

    monkeypatch.setattr("toolsauto.features.buffer.queue_job._channels", lambda: CHANNELS)
    monkeypatch.setattr("toolsauto.features.buffer.queue_job._quota_block", _count)
    channel_id = CHANNELS[0]["id"]
    base = int(time.time()) + 3600
    for i in range(10):
        db.add(
            Job(
                platform="buffer",
                caption=f"cu {i}",
                target_page=channel_id,
                schedule_ts=base + i * 600,
                status=JobStatus.DONE,
                external_post_id=f"p{i}",
            )
        )
    mat = ViralMaterial(platform="tiktok", url="https://t/full", ai_caption="Demo kín")
    db.add(mat)
    db.commit()

    ok, msg = schedule_reup(db, mat.id, channel_id, base + 86400)
    assert ok is False
    assert "đã kín (10/10 bài)" in msg
    assert calls["n"] == 0


def test_post_just_due_still_counts_in_queue(db, monkeypatch):
    """PLAN-160: bài vừa tới giờ hẹn (Buffer chưa đăng xong) vẫn chiếm chỗ — không gửi CreatePost để bị «10/10»."""
    calls = {"n": 0}

    def _count(*a, **k):
        calls["n"] += 1
        return "Chặn ở bước hỏi suất (test không gọi Buffer)."

    monkeypatch.setattr("toolsauto.features.buffer.queue_job._channels", lambda: CHANNELS)
    monkeypatch.setattr("toolsauto.features.buffer.queue_job._quota_block", _count)
    channel_id = CHANNELS[0]["id"]
    now = int(time.time())
    for i in range(9):
        db.add(Job(platform="buffer", caption=f"cu {i}", target_page=channel_id, schedule_ts=now + 3600 + i * 600,
                   status=JobStatus.DONE, external_post_id=f"p{i}"))
    just_due = Job(platform="buffer", caption="vua toi gio", target_page=channel_id, schedule_ts=now - 60,
                   status=JobStatus.DONE, external_post_id="due")
    db.add(just_due)
    mat = ViralMaterial(platform="tiktok", url="https://t/grace", ai_caption="Demo grace")
    db.add(mat)
    db.commit()

    ok, msg = schedule_reup(db, mat.id, channel_id, now + 86400)
    assert ok is False and "đã kín (10/10 bài)" in msg
    assert calls["n"] == 0

    just_due.schedule_ts = now - 16 * 60  # quá 15 phút → coi như đã đăng, chỗ trống
    db.commit()
    ok, msg = schedule_reup(db, mat.id, channel_id, now + 86400)
    assert ok is False and "hỏi suất" in msg
    assert calls["n"] == 1


def test_queue_full_on_buffer_marks_failed_not_pending(db, monkeypatch):
    """PLAN-162: Buffer báo 10/10 → FAILED (không PENDING mồ côi chặn video); gọi lại vẫn xếp được."""
    replies = [
        PublishResult(ok=False, error="Scheduled posts limit reached. You have 10 scheduled posts out of 10 allowed."),
        PublishResult(ok=True, external_post_id="buf_ok"),
    ]

    class Fake:
        def publish(self, job):
            return replies.pop(0)

    monkeypatch.setattr("toolsauto.features.buffer.queue_job._channels", lambda: CHANNELS)
    monkeypatch.setattr("toolsauto.features.buffer.queue_job.BufferAdapter", Fake)
    mat = ViralMaterial(platform="tiktok", url="https://t/full10", ai_caption="Câu")
    db.add(mat)
    db.commit()

    ok, msg = queue_reup(db, mat.id, CHANNELS[0]["id"])
    assert ok is False and "10/10" in msg
    job = db.query(Job).one()
    assert job.status == JobStatus.FAILED and job.finished_at

    ok2, _ = queue_reup(db, mat.id, CHANNELS[0]["id"])
    assert ok2 is True
    assert db.query(Job).filter(Job.status == JobStatus.DONE).count() == 1


def test_stuck_running_job_expires_and_does_not_block_sweep(db, monkeypatch):
    """PLAN-162: job RUNNING kẹt (tiến trình chết) quá 30 phút → FAILED; RUNNING mới thì không bị gỡ."""
    from toolsauto.features.buffer import queue_job

    monkeypatch.setattr("toolsauto.features.buffer.queue_job._channels", lambda: CHANNELS)
    channel_id = CHANNELS[0]["id"]
    now = int(time.time())
    stuck_mat = ViralMaterial(platform="tiktok", url="https://t/stuck", ai_caption="Câu", target_page=channel_id,
                              status="READY")
    fresh_mat = ViralMaterial(platform="tiktok", url="https://t/fresh", ai_caption="Câu", target_page=channel_id,
                              status="READY")
    db.add_all([stuck_mat, fresh_mat])
    db.commit()
    stuck = Job(platform="buffer", caption="x", viral_material_id=stuck_mat.id, target_page=channel_id,
                status=JobStatus.RUNNING, created_at=now - 31 * 60)
    fresh = Job(platform="buffer", caption="x", viral_material_id=fresh_mat.id, target_page=channel_id,
                status=JobStatus.RUNNING, created_at=now - 60)
    db.add_all([stuck, fresh])
    db.commit()

    queue_job._expire_stuck_running(db, stuck_mat.id, channel_id)
    queue_job._expire_stuck_running(db, fresh_mat.id, channel_id)
    db.refresh(stuck)
    db.refresh(fresh)
    assert stuck.status == JobStatus.FAILED and "Kẹt RUNNING" in stuck.last_error
    assert fresh.status == JobStatus.RUNNING

    ok, msg = queue_job.auto_schedule_ready(db, fresh_mat.id)
    assert ok is False and "Đang xếp lịch" in msg  # không được đếm là «đã xếp»

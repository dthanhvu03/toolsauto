"""PLAN-261: Maintenance tắt êm, nhận video nguyên tử, Buffer không gửi lại bài chưa rõ kết quả."""
from __future__ import annotations

import time

import pytest
import requests
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from toolsauto.adapters.contracts import PublishResult
from toolsauto.constants import JobStatus, ViralStatus
from toolsauto.core import shutdown
from toolsauto.core.database.models import Base, Job, ViralMaterial
from toolsauto.features.buffer import queue_job
from toolsauto.features.buffer.adapter import UNCERTAIN, BufferAdapter
from toolsauto.features.buffer.client import BufferClient, BufferError
from toolsauto.features.viral_intake import processor

CHANNEL = "6ab38f18ea19ca0bdec2d72d"
CHANNELS = [{"id": CHANNEL, "name": "Sống Nhẹ Tuổi 40"}]


@pytest.fixture
def factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'plan261.sqlite'}")
    Base.metadata.create_all(engine)
    try:
        yield sessionmaker(bind=engine)
    finally:
        engine.dispose()


@pytest.fixture
def db(factory):
    session = factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture(autouse=True)
def _clear_stop_flag():
    shutdown.reset()
    yield
    shutdown.reset()


def _material(db, **kw) -> ViralMaterial:
    row = ViralMaterial(platform="tiktok", url=f"https://t/{time.time_ns()}", **kw)
    db.add(row)
    db.commit()
    return row


# ── Video ────────────────────────────────────────────────────────────────────────────────────────────


def test_stale_processing_goes_to_failed_and_keeps_tries(db):
    old = int(time.time()) - processor.STALE_PROCESSING_SEC - 60
    stale = _material(db, status=ViralStatus.PROCESSING, process_tries=3)
    live = _material(db, status=ViralStatus.PROCESSING, process_tries=1)
    db.query(ViralMaterial).filter(ViralMaterial.id == stale.id).update({ViralMaterial.updated_at: old})
    db.commit()

    assert processor._recover_stale_processing(db) == 1
    db.refresh(stale)
    db.refresh(live)
    # Không về NEW: NEW quá 48 giờ bị dọn cả file, và NEW không xét số lần thử.
    assert stale.status == ViralStatus.FAILED and stale.process_tries == 3
    assert processor._is_retryable_error(stale.last_error)
    assert live.status == ViralStatus.PROCESSING


def test_claim_is_taken_by_only_one_side(factory):
    with factory() as setup:
        mid = _material(setup, status=ViralStatus.NEW).id
    with factory() as web, factory() as worker:
        seen_by_web = web.get(ViralMaterial, mid)
        seen_by_worker = worker.get(ViralMaterial, mid)
        assert seen_by_web.status == seen_by_worker.status == ViralStatus.NEW  # cả hai cùng thấy NEW

        assert processor._begin_processing(web, seen_by_web) is True
        assert processor._begin_processing(worker, seen_by_worker) is False
        assert seen_by_worker.status == ViralStatus.PROCESSING
        assert seen_by_web.process_tries == 1 and seen_by_web._prior_status == ViralStatus.NEW


def test_claim_refuses_a_finished_video(db):
    ready = _material(db, status=ViralStatus.READY)
    assert processor._begin_processing(db, ready) is False
    assert ready.status == ViralStatus.READY and not ready.process_tries


def test_failure_during_shutdown_puts_the_video_back(db):
    mat = _material(db, status=ViralStatus.REUP)
    assert processor._begin_processing(db, mat)
    shutdown.request()
    processor._mark_material_failed(db, mat, "ffmpeg bị dừng")
    db.refresh(mat)
    assert mat.status == ViralStatus.REUP and mat.process_tries == 0 and mat.last_error is None


def test_failure_without_shutdown_still_counts(db, monkeypatch):
    monkeypatch.setattr("toolsauto.core.notifier.service.NotifierService._broadcast", lambda *a, **k: None)
    mat = _material(db, status=ViralStatus.NEW)
    assert processor._begin_processing(db, mat)
    processor._mark_material_failed(db, mat, "hỏng thật")
    db.refresh(mat)
    assert mat.status == ViralStatus.FAILED and mat.process_tries == 1


def test_stop_flag_wakes_a_sleeper():
    assert shutdown.wait(0.01) is False
    shutdown.request()
    started = time.monotonic()
    assert shutdown.wait(30) is True
    assert time.monotonic() - started < 1


# ── Buffer ───────────────────────────────────────────────────────────────────────────────────────────


class _Response:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self.headers = {}
        self._body = body

    def json(self):
        if self._body is None:
            raise ValueError("không phải JSON")
        return self._body


@pytest.mark.parametrize(
    "outcome, uncertain",
    [
        (requests.exceptions.ReadTimeout(), True),
        (requests.exceptions.ConnectionError(), True),
        (requests.exceptions.ConnectTimeout(), False),
        (_Response(502), True),
        (_Response(200, None), True),
        (_Response(400), False),
        (_Response(200, {"errors": [{"message": "Invalid post"}]}), False),
    ],
)
def test_client_marks_which_failures_may_have_been_accepted(monkeypatch, outcome, uncertain):
    def fake_post(*args, **kwargs):
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr("toolsauto.features.buffer.client.requests.post", fake_post)
    monkeypatch.setattr("toolsauto.features.buffer.client.log_request", lambda *a, **k: None)
    with pytest.raises(BufferError) as err:
        BufferClient("key-test").execute("query X { a }", purpose="publish")
    assert err.value.uncertain is uncertain


def test_adapter_passes_the_uncertain_mark(monkeypatch):
    class Client:
        def infer_channel_service(self, channel):
            return "tiktok"

        def create_post(self, **kwargs):
            raise BufferError("Khong goi duoc Buffer: ReadTimeout", uncertain=True)

    job = Job(platform="buffer", caption="Câu", target_page=CHANNEL, media_path="https://cdn.example/v.mp4")
    result = BufferAdapter(Client()).publish(job)
    assert result.ok is False and result.error_code == UNCERTAIN


class _FakeBuffer:
    """Buffer giả: `existing` là bài Buffer đang có trên kênh."""

    def __init__(self, existing=None, lookup_error=None):
        self.existing = existing
        self.lookup_error = lookup_error
        self.lookups = []

    def find_created(self, channel_id, text):
        self.lookups.append((channel_id, text))
        if self.lookup_error:
            raise self.lookup_error
        return self.existing


def _wire(monkeypatch, results, buffer):
    calls = []

    class Adapter:
        def publish(self, job):
            calls.append(job.id)
            return results.pop(0)

    monkeypatch.setattr(queue_job, "_channels", lambda: CHANNELS)
    monkeypatch.setattr(queue_job, "BufferAdapter", Adapter)
    monkeypatch.setattr(queue_job, "_buffer_client", lambda **kw: buffer)
    monkeypatch.setattr(queue_job.send_guard, "misfit", lambda *a, **k: None)
    return calls


def _unsure(error="Khong goi duoc Buffer: ReadTimeout"):
    return PublishResult(ok=False, error=error, error_code=UNCERTAIN)


def test_unsure_send_is_adopted_instead_of_sent_again(db, monkeypatch):
    buffer = _FakeBuffer(existing={"id": "buf_9", "text": "Câu hay", "dueAt": "2026-12-25T03:00:00.000Z"})
    calls = _wire(monkeypatch, [_unsure()], buffer)
    mat = _material(db, ai_caption="Câu hay", status=ViralStatus.READY)

    ok, msg = queue_job.queue_reup(db, mat.id, CHANNEL)
    assert ok is False and "chưa rõ" in msg
    job = db.query(Job).one()
    assert job.status == JobStatus.FAILED and job.last_error.startswith(queue_job.UNSURE_PREFIX)

    ok, msg = queue_job.queue_reup(db, mat.id, CHANNEL)
    assert ok is True and "không gửi lại" in msg
    db.refresh(job)
    assert job.status == JobStatus.DONE and job.external_post_id == "buf_9"
    assert job.schedule_ts == 1798167600
    assert len(calls) == 1, "Buffer đã có bài thì không được tạo lần hai"
    assert db.query(Job).count() == 1


def test_unsure_send_is_retried_once_buffer_says_nothing_is_there(db, monkeypatch):
    buffer = _FakeBuffer(existing=None)
    calls = _wire(monkeypatch, [_unsure(), PublishResult(ok=True, external_post_id="buf_2"),], buffer)
    mat = _material(db, ai_caption="Câu hay", status=ViralStatus.READY)

    queue_job.queue_reup(db, mat.id, CHANNEL)
    ok, _ = queue_job.queue_reup(db, mat.id, CHANNEL)
    assert ok is True and len(calls) == 2 and len(buffer.lookups) == 1
    first, second = db.query(Job).order_by(Job.id).all()
    assert first.status == JobStatus.FAILED and "đã hỏi Buffer" in first.last_error
    assert second.status == JobStatus.DONE and second.external_post_id == "buf_2"


def test_unsure_send_waits_when_buffer_cannot_be_asked(db, monkeypatch):
    buffer = _FakeBuffer(lookup_error=BufferError("Buffer HTTP 429.", status_code=429))
    calls = _wire(monkeypatch, [_unsure()], buffer)
    mat = _material(db, ai_caption="Câu hay", status=ViralStatus.READY)

    queue_job.queue_reup(db, mat.id, CHANNEL)
    ok, msg = queue_job.schedule_reup(db, mat.id, CHANNEL, int(time.time()) + 7200)
    assert ok is False and "Chưa gửi lại" in msg
    assert len(calls) == 1 and db.query(Job).count() == 1


def test_stuck_running_job_is_checked_before_resending(db, monkeypatch):
    buffer = _FakeBuffer(existing={"id": "buf_7", "text": "x"})
    calls = _wire(monkeypatch, [], buffer)
    mat = _material(db, ai_caption="Câu hay", status=ViralStatus.READY, target_page=CHANNEL)
    db.add(Job(platform="buffer", caption="x", viral_material_id=mat.id, target_page=CHANNEL,
               status=JobStatus.RUNNING, created_at=int(time.time()) - 31 * 60))
    db.commit()

    ok, _ = queue_job.queue_reup(db, mat.id, CHANNEL)
    job = db.query(Job).one()
    assert ok is True and job.status == JobStatus.DONE and job.external_post_id == "buf_7"
    assert buffer.lookups == [(CHANNEL, "x")] and calls == []


def test_plain_rejection_is_not_treated_as_unsure(db, monkeypatch):
    buffer = _FakeBuffer(existing={"id": "buf_1"})
    calls = _wire(
        monkeypatch,
        [PublishResult(ok=False, error="Invalid post: video too short"), PublishResult(ok=True, external_post_id="b")],
        buffer,
    )
    mat = _material(db, ai_caption="Câu hay", status=ViralStatus.READY)
    queue_job.queue_reup(db, mat.id, CHANNEL)
    ok, _ = queue_job.queue_reup(db, mat.id, CHANNEL)
    assert ok is True and len(calls) == 2 and buffer.lookups == []


def test_second_job_for_same_video_and_channel_is_refused_quietly(db, monkeypatch):
    calls = _wire(monkeypatch, [], _FakeBuffer())
    mat = _material(db, ai_caption="Câu hay", status=ViralStatus.READY)
    db.execute(
        text(
            "CREATE UNIQUE INDEX idx_jobs_viral_material_active ON jobs (viral_material_id, COALESCE(target_page, '')) "
            "WHERE viral_material_id IS NOT NULL AND status IN ('PENDING','RUNNING','DONE')"
        )
    )
    first = queue_job._open_job(db, text="a", material_id=mat.id, channel_id=CHANNEL, schedule_ts=0)
    second = queue_job._open_job(db, text="a", material_id=mat.id, channel_id=CHANNEL, schedule_ts=0)
    assert first is not None and second is None and calls == []
    assert db.query(Job).count() == 1


# ── Đợt 5: màn cài đặt không tự xoá giá trị đã ghi đè ─────────────────────────────────────────────────
def test_bulk_save_keeps_overrides_that_were_not_changed(monkeypatch):
    from toolsauto.core import settings as runtime_settings
    from toolsauto.platform.dashboard_service import DashboardService

    key = next(k for k, s in runtime_settings.SETTINGS.items()
               if s.type == "int" and not s.env_only and not s.is_secret and not s.keep_blank)
    overrides = {key: 7}
    config_now = {key: 7}  # tiến trình web đã nạp ghi đè vào config → «mặc định» đọc ra cũng là 7
    calls = []
    monkeypatch.setattr(runtime_settings, "get_overrides", lambda db, use_cache=True: dict(overrides))
    monkeypatch.setattr(runtime_settings, "normalize_for_compare", lambda k, raw: int(raw))
    monkeypatch.setattr(runtime_settings, "default_value", lambda k: config_now[k])
    monkeypatch.setattr(runtime_settings, "reset_setting", lambda db, key, updated_by=None: calls.append(("reset", key)))
    monkeypatch.setattr(runtime_settings, "upsert_setting",
                        lambda db, key, raw_value, updated_by=None: calls.append(("set", key, raw_value)))
    monkeypatch.setattr(runtime_settings, "load_runtime_settings_into_process", lambda db: calls.append(("load",)))

    assert DashboardService.bulk_save_settings(None, {key: "7"}) == {"changed": 0, "reset": 0}
    assert calls == [], "bấm Lưu mà không đổi ô này thì giá trị ghi đè phải giữ nguyên"

    DashboardService.bulk_save_settings(None, {key: "9"})
    assert calls[0] == ("set", key, "9")

    overrides.clear()
    config_now[key] = 5
    calls.clear()
    assert DashboardService.bulk_save_settings(None, {key: "5"}) == {"changed": 0, "reset": 0}
    assert calls == []

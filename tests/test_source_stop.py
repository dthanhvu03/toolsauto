"""Tắt nguồn → video chưa đăng dừng theo, bài hẹn được gỡ khỏi Buffer; bật lại → chạy tiếp (PLAN-265, 24/12)."""
from __future__ import annotations

import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from toolsauto.constants import VIRAL_PROCESS_MAX_TRIES, JobStatus, ViralStatus
from toolsauto.core.database.models import Job, ViralMaterial, ViralSource
from toolsauto.features.viral_intake import source_stop
from toolsauto.features.viral_intake.processor import _finish_ready_material
from toolsauto.features.viral_intake.sources import SourceService


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'stop.sqlite'}")
    for model in (ViralMaterial, ViralSource, Job):
        model.__table__.create(engine)
    with sessionmaker(autocommit=False, autoflush=False, bind=engine)() as session:
        yield session
    engine.dispose()


@pytest.fixture
def buffer(monkeypatch):
    """Buffer giả: ``fail`` là các mã bài không gỡ được."""
    state = {"cancelled": [], "fail": set()}

    def cancel(db, post_id):
        if post_id in state["fail"]:
            return False, "Buffer HTTP 429"
        state["cancelled"].append(post_id)
        db.query(Job).filter(Job.external_post_id == post_id).update({"status": JobStatus.CANCELLED, "schedule_ts": 0})
        db.commit()
        return True, "Đã hủy lịch."

    monkeypatch.setattr(source_stop, "cancel_schedule", cancel)
    monkeypatch.setattr(source_stop.ViralService, "find_reup_path", staticmethod(lambda mat_id, platform=None: f"/co/{mat_id}.mp4"))
    return state


def _source(db, handle="thuyan"):
    src = ViralSource(platform="tiktok", url=f"https://www.tiktok.com/@{handle}", handle=handle, enabled=True)
    db.add(src)
    db.commit()
    return src.id


def _video(db, sid, n, status=ViralStatus.READY, **kw):
    mat = ViralMaterial(url=f"https://www.tiktok.com/@x/video/{sid}{n}", platform="tiktok", status=status, source_id=sid, views=1, target_page="songnhe", **kw)
    db.add(mat)
    db.commit()
    return mat.id


def _job(db, mat_id, post_id, in_sec, status=JobStatus.DONE):
    db.add(Job(platform="buffer", caption="x", target_page="songnhe", viral_material_id=mat_id, status=status,
               external_post_id=post_id, schedule_ts=int(time.time()) + in_sec))
    db.commit()


def _status(db, mat_id):
    db.expire_all()
    return db.get(ViralMaterial, mat_id).status


def test_off_stops_waiting_videos_and_removes_scheduled_posts(db, buffer):
    sid, other = _source(db), _source(db, "sach")
    fresh, ready, booked = _video(db, sid, 1, ViralStatus.NEW), _video(db, sid, 2), _video(db, sid, 3)
    past, posted, keep = _video(db, sid, 4), _video(db, sid, 5, ViralStatus.POSTED), _video(db, other, 6)
    _job(db, booked, "post-3", 3600)
    _job(db, past, "post-4", -600)

    ok, msg = SourceService.set_enabled(db, sid, False)

    assert ok and "Đã dừng 3 video chưa đăng, gỡ 1 bài khỏi lịch" in msg
    assert buffer["cancelled"] == ["post-3"]
    assert [_status(db, i) for i in (fresh, ready, booked)] == [ViralStatus.FAILED] * 3
    assert db.get(ViralMaterial, ready).process_tries == VIRAL_PROCESS_MAX_TRIES  # vòng làm lại không nhặt
    assert [_status(db, i) for i in (past, posted, keep)] == [ViralStatus.READY, ViralStatus.POSTED, ViralStatus.READY]


def test_on_again_restores_only_videos_stopped_by_the_switch(db, buffer):
    sid = _source(db)
    fresh, ready = _video(db, sid, 1, ViralStatus.NEW), _video(db, sid, 2)
    dropped = _video(db, sid, 3, ViralStatus.FAILED, last_error="Dừng: chủ bot bỏ hẳn. Trạng thái trước: READY")
    SourceService.set_enabled(db, sid, False)

    _, msg = SourceService.set_enabled(db, sid, True)

    assert "2 video" in msg
    assert (_status(db, fresh), _status(db, ready), _status(db, dropped)) == (ViralStatus.NEW, ViralStatus.READY, ViralStatus.FAILED)
    assert db.get(ViralMaterial, ready).last_error is None


def test_on_again_downloads_videos_whose_file_was_pruned(db, buffer, monkeypatch):
    sid = _source(db)
    ready = _video(db, sid, 1)
    SourceService.set_enabled(db, sid, False)
    for name in ("find_reup_path", "find_source_path"):
        monkeypatch.setattr(source_stop.ViralService, name, staticmethod(lambda *a, **k: None))

    SourceService.set_enabled(db, sid, True)

    assert _status(db, ready) == ViralStatus.NEW


def test_post_that_buffer_refuses_to_remove_is_reported(db, buffer):
    sid = _source(db)
    booked, sending = _video(db, sid, 1), _video(db, sid, 2)
    _job(db, booked, "post-1", 3600)
    _job(db, sending, None, 3600, JobStatus.RUNNING)
    buffer["fail"].add("post-1")

    _, msg = SourceService.set_enabled(db, sid, False)

    assert f"#{booked}" in msg and f"#{sending}" in msg and "vẫn sẽ đăng" in msg and "Đã dừng" not in msg
    assert _status(db, booked) == ViralStatus.READY  # bài còn trên Buffer thì không giả vờ đã dừng


def test_video_being_cut_when_source_goes_off_does_not_become_ready(db, buffer):
    sid = _source(db)
    cutting = _video(db, sid, 1, ViralStatus.PROCESSING)
    SourceService.set_enabled(db, sid, False)
    assert _status(db, cutting) == ViralStatus.PROCESSING

    _finish_ready_material(db, db.get(ViralMaterial, cutting), "/khong/co.mp4", None)

    assert _status(db, cutting) == ViralStatus.FAILED
    SourceService.set_enabled(db, sid, True)
    assert _status(db, cutting) == ViralStatus.READY

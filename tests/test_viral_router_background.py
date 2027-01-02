"""
Nút ở Kho video và Nguồn video (/api/admin/viral…) phải trả lời NGAY và đẩy việc nặng
(yt-dlp + ffmpeg) xuống BackgroundTasks — không treo request tới khi tải xong.

Dựng app FastAPI tối thiểu chỉ gồm mutations router (bỏ auth middleware của toolsauto.main),
DB SQLite tạm, và monkeypatch ViralService.process_material / process_new_batch để
khẳng định hàm nặng được gọi qua task nền với đúng tham số + session riêng.
"""
from __future__ import annotations

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from toolsauto.constants import ViralStatus
from toolsauto.core.database.core import get_db
from toolsauto.core.database.models import Account, Job, ViralMaterial, ViralSource
from toolsauto.features.viral_intake.service import ViralService
from toolsauto.features.viral_intake.sources import SourceService
from toolsauto.platform.admin_api import mutations


@pytest.fixture
def session_factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'viral_bg.sqlite'}")
    Account.__table__.create(engine)
    ViralMaterial.__table__.create(engine)
    Job.__table__.create(engine)
    ViralSource.__table__.create(engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture
def client(session_factory, monkeypatch):
    app = FastAPI()
    app.include_router(mutations.router)

    def _override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    # Task nền mở session riêng qua SessionLocal của mutations → trỏ về DB tạm.
    monkeypatch.setattr(mutations, "SessionLocal", session_factory)
    monkeypatch.setattr(ViralService, "ffmpeg_available", staticmethod(lambda: True))
    return TestClient(app)


@pytest.fixture
def calls(monkeypatch):
    """Ghi lại mọi lời gọi hàm nặng thay vì chạy yt-dlp/ffmpeg thật."""
    recorded: list[tuple] = []

    def fake_process_material(db, material_id):
        recorded.append(("process_material", db, material_id))
        return True, f"fake ok #{material_id}"

    def fake_process_new_batch(db, limit=3):
        recorded.append(("process_new_batch", db, limit))
        return 1, 0, "fake batch"

    monkeypatch.setattr(ViralService, "process_material", staticmethod(fake_process_material))
    monkeypatch.setattr(ViralService, "process_new_batch", staticmethod(fake_process_new_batch))
    return recorded


def _material(session_factory, status: str, url: str = "https://t.tk/v1") -> int:
    with session_factory() as db:
        mat = ViralMaterial(platform="tiktok", url=url, title="x", views=1000, status=status)
        db.add(mat)
        db.commit()
        return mat.id


# ── process ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("status", [ViralStatus.NEW, ViralStatus.REUP, ViralStatus.FAILED])
def test_accepts_immediately_and_runs_in_background(client, session_factory, calls, status):
    mid = _material(session_factory, status)

    resp = client.post(f"/viral/{mid}/process")

    assert resp.status_code == 200
    assert resp.json()["id"] == mid and "đang xử lý nền" in resp.json()["message"]
    # TestClient chạy xong background task trước khi trả response → đã được gọi đúng 1 lần.
    assert [c[0] for c in calls] == ["process_material"]
    _, bg_db, called_id = calls[0]
    assert called_id == mid
    assert isinstance(bg_db, Session)


def test_background_uses_its_own_session_not_the_request_one(client, session_factory, calls, monkeypatch):
    mid = _material(session_factory, ViralStatus.NEW)
    request_sessions: list[Session] = []
    original_check = ViralService.check_processable

    def spy_check(db, material_id):
        request_sessions.append(db)
        return original_check(db, material_id)

    monkeypatch.setattr(ViralService, "check_processable", staticmethod(spy_check))

    client.post(f"/viral/{mid}/process")

    assert len(request_sessions) == 1 and len(calls) == 1
    assert calls[0][1] is not request_sessions[0]


@pytest.mark.parametrize("status,reason", [
    (ViralStatus.PROCESSING, "PROCESSING"),
    (ViralStatus.DRAFTED, "chỉ xử lý NEW/REUP/FAILED"),
    (ViralStatus.BOOST_PENDING, "chỉ xử lý NEW/REUP/FAILED"),
])
def test_non_processable_status_is_rejected_synchronously(client, session_factory, calls, status, reason):
    resp = client.post(f"/viral/{_material(session_factory, status)}/process")
    assert resp.status_code == 400 and reason in resp.json()["detail"]
    assert calls == []


def test_missing_material_is_rejected_synchronously(client, calls):
    resp = client.post("/viral/9999/process")
    assert resp.status_code == 400 and "Không tìm thấy" in resp.json()["detail"]
    assert calls == []


def test_missing_ffmpeg_is_rejected_synchronously(client, session_factory, calls, monkeypatch):
    mid = _material(session_factory, ViralStatus.NEW)
    monkeypatch.setattr(ViralService, "ffmpeg_available", staticmethod(lambda: False))
    for path in (f"/viral/{mid}/process", "/viral/process-new"):
        resp = client.post(path)
        assert resp.status_code == 400 and "ffmpeg" in resp.json()["detail"]
    assert calls == []


def test_background_failure_is_logged_not_swallowed(client, session_factory, monkeypatch, caplog):
    mid = _material(session_factory, ViralStatus.NEW)

    def boom(db, material_id):
        raise RuntimeError("yt-dlp exploded")

    monkeypatch.setattr(ViralService, "process_material", staticmethod(boom))

    with caplog.at_level(logging.ERROR, logger=mutations.__name__):
        resp = client.post(f"/viral/{mid}/process")

    assert resp.status_code == 200
    rec = [r for r in caplog.records if "Lỗi xử lý" in r.getMessage()]
    assert rec and rec[0].exc_info and "yt-dlp exploded" in str(rec[0].exc_info[1])


# ── process-new ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("limit", [1, 3])
def test_process_new_accepts_immediately_with_limit(client, session_factory, calls, limit):
    _material(session_factory, ViralStatus.NEW, url="https://t.tk/a")
    _material(session_factory, ViralStatus.NEW, url="https://t.tk/b")

    resp = client.post("/viral/process-new", json={"limit": limit})

    assert resp.status_code == 200 and "xử lý nền" in resp.json()["message"]
    assert [(c[0], c[2]) for c in calls] == [("process_new_batch", limit)]
    assert isinstance(calls[0][1], Session)


def test_process_new_without_new_materials_is_rejected_synchronously(client, session_factory, calls):
    _material(session_factory, ViralStatus.DRAFTED)
    resp = client.post("/viral/process-new", json={"limit": 3})
    assert resp.status_code == 400 and "Không còn video NEW" in resp.json()["detail"]
    assert calls == []


# ── nguồn video ──────────────────────────────────────────────────────────────


def test_source_page_toggle_scan_and_delete(client, session_factory, monkeypatch):
    scanned: list[tuple] = []
    monkeypatch.setattr(SourceService, "scan_source",
                        staticmethod(lambda db, src: scanned.append((db, src.id)) or (2, 0, None)))
    with session_factory() as db:
        src = ViralSource(platform="tiktok", url="https://tiktok.com/@a", handle="a", enabled=True)
        db.add(src)
        db.commit()
        sid = src.id

    assert client.post(f"/viral-sources/{sid}/page", json={"target_page": "https://facebook.com/p"}).status_code == 200
    with session_factory() as db:
        assert db.get(ViralSource, sid).target_page == "https://facebook.com/p"
    assert client.post(f"/viral-sources/{sid}/scan").status_code == 200
    assert [s[1] for s in scanned] == [sid] and isinstance(scanned[0][0], Session)
    assert client.post(f"/viral-sources/{sid}/toggle").status_code == 200
    with session_factory() as db:
        assert db.get(ViralSource, sid).enabled is False
    assert client.delete(f"/viral-sources/{sid}").status_code == 200
    with session_factory() as db:
        assert db.get(ViralSource, sid) is None


# ── service: check_processable tách ra không đổi hành vi process_material ────


def test_process_material_still_rejects_processing(session_factory, monkeypatch):
    monkeypatch.setattr(ViralService, "ffmpeg_available", staticmethod(lambda: True))
    mid = _material(session_factory, ViralStatus.PROCESSING)
    with session_factory() as db:
        ok, msg = ViralService.process_material(db, mid)
    assert ok is False and "PROCESSING" in msg

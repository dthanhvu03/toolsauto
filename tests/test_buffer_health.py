"""Thông báo tình trạng key Buffer. Không gọi mạng."""
from __future__ import annotations

import json
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import toolsauto.features.buffer.manager as manager
from toolsauto.constants import JobStatus, ViralStatus
from toolsauto.features.buffer import key_registry
from toolsauto.core.database.core import get_db
from toolsauto.core.database.models import Base, Job, ViralMaterial
from toolsauto.features.buffer import cooldown_store, health, keys_ui
from toolsauto.features.buffer.client import BufferClient, BufferError
from toolsauto.features.buffer.queue_job import PUBLISH_ERROR_PREFIX

NOW = int(time.time())
SECRET = "f8pL-health-secret-Y1DI"
KID = cooldown_store.key_id(SECRET)


@pytest.fixture
def db(monkeypatch, tmp_path):
    monkeypatch.setattr(key_registry, "PATH", tmp_path / "keys.json")
    monkeypatch.setattr(health, "PATH", tmp_path / "health.json")
    monkeypatch.setattr(cooldown_store, "PATH", tmp_path / "cooldown.json")
    monkeypatch.setattr(manager, "CHANNELS_FILE", tmp_path / "channels.json")
    monkeypatch.setattr(keys_ui, "sync_channel_setting", lambda _db: {"added": [], "unsupported": []})
    (tmp_path / "keys.json").write_text(json.dumps({"version": 1, "keys": [
        {"service": "buffer", "slot": 1, "label": "A", "enabled": True, "secret": SECRET, "key_id": KID, "sources": []}]}))
    (tmp_path / "channels.json").write_text(json.dumps({KID: {"ts": NOW, "channels": [
        {"id": "ch", "name": "Hoa Lệ", "service": "facebook"}]}}))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _state(monkeypatch, value, calls=None):
    def fake(self, query, **kw):
        if calls is not None:
            calls.append(kw.get("purpose"))
        if isinstance(value, Exception):
            raise value
        return {"c0": {"id": "ch", "isDisconnected": value}}

    monkeypatch.setattr(BufferClient, "execute", fake)
    monkeypatch.setattr(BufferClient, "budget", lambda self: (2000, 300))


def _fails(db):
    for n in (1, 2, 3):
        mat = ViralMaterial(platform="tiktok", url=f"https://t/{n}", status=ViralStatus.READY)
        db.add(mat)
        db.commit()
        db.add(Job(platform="buffer", viral_material_id=mat.id, external_post_id=f"p{n}", status=JobStatus.FAILED,
                   target_page="ch", schedule_ts=NOW - n * 3600, last_error=f"{PUBLISH_ERROR_PREFIX}: Invalid Credentials"))
        db.commit()


def test_mat_ket_noi_hien_o_trang_va_menu_khong_lo_key(db, monkeypatch):
    calls = []
    _state(monkeypatch, True, calls)
    app = FastAPI()
    app.include_router(keys_ui.router)
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app)
    assert client.get("/api/buffer/keys/alerts").json() == {"errors": 0}
    assert client.post("/api/buffer/keys/check").json()["ok"]
    assert calls == ["status"]
    assert client.get("/api/buffer/keys/alerts").json() == {"errors": 1}
    body = client.get("/api/buffer/keys")
    found = body.json()["accounts"][0]["health"]
    assert "Hoa Lệ: mất kết nối Facebook" in found["notices"][0]["text"]
    assert found["quota"] == {"limit": 2000, "remaining": 300}
    assert any("còn 300/2000" in n["text"] for n in found["notices"])
    assert SECRET not in body.text + health.PATH.read_text()
    assert len(calls) == 1  # mở trang không gọi Buffer


def test_nhip_kiem_tra(db, monkeypatch):
    calls = []
    _state(monkeypatch, False, calls)
    assert health.refresh(now=NOW) == 1
    assert health.refresh(now=NOW + health.CHECK_SEC - 1) == 0
    _state(monkeypatch, True, calls)
    assert health.refresh(now=NOW + health.CHECK_SEC) == 1
    assert health.refresh(now=NOW + health.CHECK_SEC + health.CHECK_BROKEN_SEC) == 1
    assert len(calls) == 3


def test_da_ket_noi_lai_nhung_con_cho_bai_thu(db, monkeypatch):
    _fails(db)
    notice = health.overview(db)[1]["notices"][0]
    assert notice["level"] == "error" and "Invalid Credentials" in notice["text"]
    _state(monkeypatch, False)
    health.refresh(force=True)
    notice = health.overview(db)[1]["notices"][0]
    assert notice["level"] == "warn" and "đã kết nối" in notice["text"]


def test_key_bi_khoa_thi_khong_goi_key_bi_tu_choi_thi_bao(db, monkeypatch):
    calls = []
    _state(monkeypatch, BufferError("401", status_code=401), calls)
    health.refresh(force=True)
    assert "từ chối key" in health.overview(db)[1]["notices"][0]["text"]
    cooldown_store.save(SECRET, time.time() + 9000, 9000)
    health.refresh(force=True, now=NOW + 10_000)
    assert len(calls) == 1
    assert any("khoá key tới" in n["text"] for n in health.overview(db)[1]["notices"])

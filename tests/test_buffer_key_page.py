"""Sổ key Buffer và trang thêm key kèm nguồn."""
from __future__ import annotations

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from toolsauto.features.buffer import key_registry
from toolsauto.core.database.core import get_db
from toolsauto.features.buffer import channel_sync
from toolsauto.features.buffer import keys_ui
from toolsauto.features.buffer.manager import get_configured_api_keys


@pytest.fixture
def registry(monkeypatch, tmp_path):
    path = tmp_path / "key_registry.json"
    monkeypatch.setattr(key_registry, "PATH", path)
    # Trang key không được chạm DB / Buffer thật trong test: đồng bộ kênh thay bằng bản giả.
    monkeypatch.setattr(keys_ui, "sync_channel_setting", lambda db: {"added": [], "unsupported": []})
    monkeypatch.setattr(keys_ui, "_scan_and_sync", lambda db: [])
    return path


def test_key_moi_vao_slot_ke_tiep_khong_doi_slot_cu(registry):
    registry.write_text(json.dumps({
        "version": 1,
        "keys": [{
            "id": "buffer:1",
            "service": "buffer",
            "slot": 1,
            "label": "Uyển Nhi",
            "enabled": True,
            "key_id": "abc",
            "secret": "f8pL-existing-secret-value",
            "sources": [],
        }],
    }), encoding="utf-8")

    account, status = key_registry.add_buffer_key("Shop mới", "brand-new-buffer-key-0001")

    assert status == "created"
    assert account["slot"] == 2
    assert account["label"] == "Shop mới"
    assert account["mask"] == "bran····0001"
    again, again_status = key_registry.add_buffer_key("Khác tên", "brand-new-buffer-key-0001")
    assert again_status == "exists"
    assert again["slot"] == 2
    stored = json.loads(registry.read_text(encoding="utf-8"))
    assert [row["slot"] for row in stored["keys"]] == [1, 2]
    assert registry.stat().st_mode & 0o777 == 0o600


def test_so_co_thi_khong_tron_env(registry, monkeypatch):
    registry.write_text(json.dumps({
        "version": 1,
        "keys": [
            {"service": "buffer", "slot": 1, "enabled": True, "secret": "first-key-aaaa", "sources": []},
            {"service": "buffer", "slot": 2, "enabled": False, "secret": "second-key-bbbb", "sources": []},
            {"service": "buffer", "slot": 3, "enabled": True, "secret": "third-key-cccc", "sources": []},
        ],
    }), encoding="utf-8")
    monkeypatch.setenv("BUFFER_API_KEY", "env-key-should-stay-out")

    assert get_configured_api_keys() == ["first-key-aaaa", "third-key-cccc"]


def test_so_hong_thi_giu_env(registry, monkeypatch):
    registry.write_text("{", encoding="utf-8")
    monkeypatch.setattr("toolsauto.config.BUFFER_API_KEY", "env-key-still-used")
    monkeypatch.setenv("BUFFER_API_KEY", "")
    monkeypatch.setenv("BUFFER_API_KEYS", "")

    assert get_configured_api_keys() == ["env-key-still-used"]


def _client():
    app = FastAPI()
    app.include_router(keys_ui.router)
    app.dependency_overrides[get_db] = lambda: None
    return TestClient(app)


def test_api_tra_tai_khoan_va_che_key(registry):
    secret = "f8pL-visible-only-if-bug-Y1DI"
    registry.write_text(json.dumps({
        "version": 1,
        "keys": [{
            "service": "buffer",
            "slot": 1,
            "label": "Uyển Nhi",
            "enabled": True,
            "secret": secret,
            "sources": [{"url": "https://www.tiktok.com/@uyennhi", "handle": "uyennhi", "pages": []}],
        }],
    }), encoding="utf-8")
    with _client() as client:
        response = client.get("/api/buffer/keys")

    assert response.status_code == 200
    body = response.text
    account = response.json()["accounts"][0]
    assert account["label"] == "Uyển Nhi"
    assert account["mask"] == "f8pL····Y1DI"
    assert secret not in body
    assert "uyennhi" not in body


def test_trang_cu_chuyen_sang_giao_dien_moi(registry):
    with _client() as client:
        response = client.get("/app/buffer/keys", follow_redirects=False)
    assert response.status_code == 302
    assert response.headers["location"] == "/console/kenh-buffer"


def test_doi_key_giu_slot(registry):
    registry.write_text(json.dumps({
        "version": 1,
        "keys": [{
            "service": "buffer",
            "slot": 2,
            "label": "Hoa Lệ Đây",
            "enabled": True,
            "key_id": "old",
            "secret": "old-buffer-key-value-2222",
            "sources": [{"url": "https://www.tiktok.com/@x", "handle": "x", "pages": []}],
        }],
    }), encoding="utf-8")
    with _client() as client:
        response = client.post("/api/buffer/keys", json={"slot": 2, "secret": "new-buffer-key-value-3333"})
    assert response.status_code == 200
    assert response.json()["message"] == "Đã đổi key slot 2 · Hoa Lệ Đây."
    assert "new-buffer-key-value-3333" not in response.text
    stored = json.loads(registry.read_text(encoding="utf-8"))
    row = stored["keys"][0]
    assert row["slot"] == 2
    assert row["secret"] == "new-buffer-key-value-3333"
    assert row["sources"][0]["handle"] == "x"
    assert row["key_id"] != "old"


def test_slot_khong_co_tra_404(registry):
    registry.write_text(json.dumps({"version": 1, "keys": []}), encoding="utf-8")
    with _client() as client:
        response = client.post("/api/buffer/keys", json={"slot": 9, "secret": "whatever-key-value-9999"})
    assert response.status_code == 404
    assert response.json()["ok"] is False


def test_doi_ten_giu_key(registry):
    registry.write_text(json.dumps({
        "version": 1,
        "keys": [{"service": "buffer", "slot": 1, "label": "Tài khoản 1", "enabled": True,
                  "key_id": "k1", "secret": "keep-this-secret-1111", "sources": []}],
    }), encoding="utf-8")
    with _client() as client:
        ok = client.patch("/api/buffer/keys/1", json={"label": "  Uyển Nhi  "})
        empty = client.patch("/api/buffer/keys/1", json={"label": "   "})
        missing = client.patch("/api/buffer/keys/7", json={"label": "X"})
    assert ok.status_code == 200
    assert ok.json()["account"]["label"] == "Uyển Nhi"
    assert "keep-this-secret-1111" not in ok.text
    assert empty.status_code == 400
    assert missing.status_code == 404
    row = json.loads(registry.read_text(encoding="utf-8"))["keys"][0]
    assert row["label"] == "Uyển Nhi"
    assert row["secret"] == "keep-this-secret-1111"
    assert row["key_id"] == "k1"


def test_dong_bo_kenh_chi_them_kenh_ho_tro(registry, monkeypatch, tmp_path):
    registry.write_text(json.dumps({
        "version": 1,
        "keys": [
            {"service": "buffer", "slot": 1, "enabled": True, "key_id": "k1", "secret": "s1-aaaaaaaa"},
            {"service": "buffer", "slot": 2, "enabled": True, "key_id": "k2", "secret": "s2-bbbbbbbb"},
            {"service": "buffer", "slot": 3, "enabled": False, "key_id": "k3", "secret": "s3-cccccccc"},
        ],
    }), encoding="utf-8")
    channels = {
        "k1": {"ts": 1, "channels": [{"id": "fb1", "name": "Uyển Nhi", "service": "facebook"}]},
        "k2": {"ts": 1, "channels": [
            {"id": "tt2", "name": "shopx", "service": "tiktok"},
            {"id": "yt2", "name": "Threads Confesssions", "service": "youtube"},
            {"id": "pin2", "name": "Bảng ghim", "service": "pinterest"},
        ]},
        "k3": {"ts": 1, "channels": [{"id": "off3", "name": "Tắt", "service": "facebook"}]},
    }
    monkeypatch.setattr("toolsauto.features.buffer.manager._read_channels_file", lambda: channels)
    current = [{"id": "fb1", "name": "Tên anh sửa tay", "service": "facebook"}]
    saved = {}
    monkeypatch.setattr(channel_sync.runtime_settings, "get_json", lambda key, default=None, db=None: current)
    monkeypatch.setattr(
        channel_sync.runtime_settings, "upsert_setting",
        lambda db, key, raw, updated_by=None: saved.update({key: json.loads(raw)}),
    )

    result = channel_sync.sync_channel_setting(db=None)

    assert [c["id"] for c in result["added"]] == ["tt2", "yt2"]
    assert [c["id"] for c in result["unsupported"]] == ["pin2"]
    assert saved["BUFFER_CHANNELS"] == [
        {"id": "fb1", "name": "Tên anh sửa tay", "service": "facebook"},
        {"id": "tt2", "name": "TikTok: shopx", "service": "tiktok"},
        {"id": "yt2", "name": "YouTube: Threads Confesssions", "service": "youtube"},
    ]


def test_dong_bo_khong_ghi_khi_khong_thieu(registry, monkeypatch):
    registry.write_text(json.dumps({"version": 1, "keys": [
        {"service": "buffer", "slot": 1, "enabled": True, "key_id": "k1", "secret": "s1-aaaaaaaa"}]}), encoding="utf-8")
    monkeypatch.setattr("toolsauto.features.buffer.manager._read_channels_file",
                        lambda: {"k1": {"channels": [{"id": "fb1", "name": "A", "service": "facebook"}]}})
    monkeypatch.setattr(channel_sync.runtime_settings, "get_json",
                        lambda key, default=None, db=None: [{"id": "fb1", "name": "A"}])
    calls = []
    monkeypatch.setattr(channel_sync.runtime_settings, "upsert_setting", lambda *a, **k: calls.append(a))
    assert channel_sync.sync_channel_setting(db=None) == {"added": [], "unsupported": []}
    assert calls == []

"""PLAN-265 đợt 12: log từng tiến trình, kết nối AI và phân trang bài Threads ở /console."""
import json
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import toolsauto.config as config
from toolsauto.core.observability.log_service import LogService
from toolsauto.features.threads.growth import router as growth_router
from toolsauto.features.threads.growth.config import ABVariant, TargetBot
from toolsauto.features.threads.growth.storage import GrowthStorage
from toolsauto.platform.admin_api import ai_links, process_log


@pytest.fixture
def client():
    app = FastAPI()
    app.include_router(process_log.router)
    app.include_router(ai_links.router)
    app.include_router(growth_router.router)
    return TestClient(app)


def test_log_groups_repeats_keeps_traceback_and_hides_secrets(client, tmp_path, monkeypatch):
    monkeypatch.setattr(LogService, "get_log_path", staticmethod(lambda name: tmp_path / name))
    (tmp_path / "Maintenance-out.log").write_text(
        "[INFO] maintenance: xong\n"
        "[WARNING] buffer: thử lại sau 100s.\n"
        "[ERROR] goi https://api.telegram.org/bot123456789:AAabcdefghijklmnopqrstuvwxyz012345/send?token=bimatbimat hong\n"
        "Traceback (most recent call last):\n  File \"/x.py\", line 1\nValueError: api_key='khoathatdai'\n"
        "[INFO] maintenance: xong\n"
        "[WARNING] buffer: thử lại sau 99s.\n", encoding="utf-8")
    (tmp_path / "Maintenance-error.log").write_text("INFO:     khởi động\nTraceback (most recent call last):\n  File \"/y.py\"\nKeyError: 'a'\n", encoding="utf-8")
    d = client.get("/process-log").json()
    assert [(i["level"], i["count"]) for i in d["items"]] == [("WARNING", 2), ("ERROR", 1), ("ERROR", 1)]
    assert d["items"][0]["text"].endswith("99s.")  # giữ dòng mới nhất
    assert "ValueError" in d["items"][1]["detail"] and "KeyError" in d["items"][2]["detail"]
    raw = json.dumps(d)
    assert not any(s in raw for s in ("AAabcdef", "bimatbimat", "khoathatdai"))
    assert client.get("/process-log?view=out").json()["total"] == 5  # dòng không liền nhau thì không gộp
    assert client.get("/process-log?q=valueerror").json()["total"] == 1
    assert client.get("/process-log?name=../../etc/passwd").status_code == 404
    assert client.get("/process-log?name=Studio_Heavy").json() | {"apps": 0} == {"apps": 0, "name": "Studio_Heavy", "updated_at": None, "total": 0, "items": []}


def test_ai_gateway_never_returns_key_and_keeps_it_when_blank(client, tmp_path, monkeypatch):
    path = tmp_path / "9router.json"
    path.write_text(json.dumps({"enabled": True, "base_url": "https://cu/v1", "api_key": "khoa-cu-bi-mat", "default_model": "m1", "fallback": {"enabled": True}}))
    monkeypatch.setattr(ai_links.pipeline, "CONFIG_PATH", str(path))
    for name in ("enabled", "base_url", "api_key", "default_model", "fallback_enabled", "fallback_base_url", "fallback_model"):
        monkeypatch.setattr(ai_links.pipeline, name, getattr(ai_links.pipeline, name))
    monkeypatch.setattr(config, "GEMINI_COOKIES_FILE", tmp_path / "ck.json")
    monkeypatch.setattr(config, "GEMINI_COOKIES_INVALID_FLAG", tmp_path / "bad")
    body = {"enabled": False, "base_url": "https://moi/v1", "model": "m2", "api_key": ""}
    assert client.post("/ai-links/gateway", json=body).json()["ok"]
    saved = json.loads(path.read_text())
    assert saved == {"enabled": False, "base_url": "https://moi/v1", "api_key": "khoa-cu-bi-mat", "default_model": "m2", "fallback": {"enabled": True}}
    got = client.get("/ai-links")
    assert "khoa-cu" not in got.text and got.json()["gateway"]["has_key"] is True
    assert got.json()["gemini"]["exists"] is False

    asked = []
    monkeypatch.setattr(ai_links.pipeline, "test_connection", lambda *a: asked.append(a) or {"ok": False, "fail_reason": "HTTP 503"})
    assert client.post("/ai-links/gateway/test", json=body).json() == {"ok": False, "message": "Không kết nối được: HTTP 503"}
    assert asked == [("https://moi/v1", "khoa-cu-bi-mat", "m2")]
    assert client.post("/ai-links/gateway", json=body | {"base_url": "file:///etc"}).status_code == 422
    path.write_text("{hỏng")  # file hỏng: không ghi đè, khỏi mất khoá
    assert client.post("/ai-links/gateway", json=body).status_code == 409 and path.read_text() == "{hỏng"


def test_gemini_cookie_state_has_no_values_and_clear_removes_both(client, tmp_path, monkeypatch):
    cookie, bad = tmp_path / "ck.json", tmp_path / "bad"
    monkeypatch.setattr(config, "GEMINI_COOKIES_FILE", cookie)
    monkeypatch.setattr(config, "GEMINI_COOKIES_INVALID_FLAG", bad)
    cookie.write_text(json.dumps([{"name": "__Secure-1PSID", "value": "gia-tri-mat", "expiry": time.time() + 9999}, {"name": "SID", "value": "x", "expiry": 5}, {"name": "khac", "value": "y"}]))
    got = client.get("/ai-links")
    g = got.json()["gemini"]
    assert g["valid"] and "gia-tri-mat" not in got.text
    assert [(c["name"], c["expired"]) for c in g["cookies"]] == [("__Secure-1PSID", False), ("SID", True)]
    bad.write_text("1")
    assert client.get("/ai-links").json()["gemini"]["valid"] is False
    assert client.post("/ai-links/gemini/clear").json()["ok"] and not cookie.exists() and not bad.exists()


def test_threads_posts_page_by_page_with_real_total(client, tmp_path, monkeypatch):
    storage = GrowthStorage(db_path=tmp_path / "g.sqlite")
    for i in range(12):
        storage.save_post(thread_id=f"T{i}", post_url=f"https://t/{i}", author="a", content="c", target_bot=TargetBot.CASHBOT,
                          variant=ABVariant.VARIANT_A, suggested_reply="r", status="pending" if i < 11 else "approved")
    monkeypatch.setattr(growth_router.actions, "runner", lambda: type("R", (), {"storage": storage})())
    first = client.get("/threads-growth/api/posts?status=pending&limit=10").json()
    second = client.get("/threads-growth/api/posts?status=pending&limit=10&offset=10").json()
    assert (len(first["items"]), len(second["items"]), first["total"]) == (10, 1, 11)
    assert storage.count_by_status() == {"approved": 1, "pending": 11}

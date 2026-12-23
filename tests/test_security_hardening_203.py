"""PLAN-203: Buffer API cần đăng nhập, chặn dò mật khẩu, screenshot chỉ trả ảnh debug, SSRF ở nút kiểm tra."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import toolsauto.config as cfg
from toolsauto.features.system_panel import service as syspanel
from toolsauto.main import app
from toolsauto.platform.auth import router as auth_router
from toolsauto.platform.settings_api.router import _public_http_url_error


@pytest.fixture
def client():
    auth_router._login_failures.clear()
    c = TestClient(app)
    yield c
    auth_router._login_failures.clear()


@pytest.mark.parametrize("path", [
    "/api/buffer/ping-key?account_index=1",
    "/api/buffer/cluster-status",
    "/api/buffer/dispatch-feed",
])
def test_buffer_api_requires_session(client, path):
    resp = client.get(path, headers={"Accept": "application/json"})
    assert resp.status_code == 401


def test_buffer_cluster_page_redirects_to_login(client):
    resp = client.get("/buffer-cluster", headers={"Accept": "text/html"}, follow_redirects=False)
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == "/login"


def test_login_locks_after_repeated_failures(client):
    for _ in range(auth_router.LOGIN_MAX_FAILURES):
        assert client.post("/login", data={"username": "x", "password": "wrong"}).status_code == 401
    blocked = client.post("/login", data={"username": cfg.ADMIN_USERNAME, "password": cfg.ADMIN_PASSWORD})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0


def test_successful_login_resets_failures(client):
    for _ in range(auth_router.LOGIN_MAX_FAILURES - 1):
        client.post("/login", data={"username": "x", "password": "wrong"})
    ok = client.post("/login", data={"username": cfg.ADMIN_USERNAME, "password": cfg.ADMIN_PASSWORD})
    assert ok.status_code == 200
    assert auth_router._login_failures == {}


@pytest.mark.parametrize("path", [".env", "apps/toolsauto/config.py", "gemini_cookies.json", "storage/data/store.sqlite"])
def test_screenshot_refuses_non_screenshot_files(path):
    assert syspanel.serve_screenshot(path).status_code in (403, 404)


def test_screenshot_serves_debug_image(tmp_path, monkeypatch):
    shot = tmp_path / "job_1.png"
    shot.write_bytes(b"\x89PNG\r\n\x1a\n")
    monkeypatch.setattr(syspanel, "APP_DIR", str(tmp_path))
    monkeypatch.setattr(syspanel, "_screenshot_roots", lambda: [Path(tmp_path).resolve()])
    assert syspanel.serve_screenshot("job_1.png").status_code == 200
    (tmp_path / ".env").write_text("SECRET=1")
    assert syspanel.serve_screenshot(".env").status_code == 403


@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "http://127.0.0.1:8000/",
    "http://localhost/",
    "http://10.0.0.5/",
    "http://169.254.169.254/latest/meta-data/",
])
def test_settings_connection_test_refuses_internal_urls(url):
    assert _public_http_url_error(url) is not None


def test_pm2_action_escapes_reflected_name():
    resp = syspanel.cmd_pm2_action(None, action="start", name="<img src=x onerror=alert(1)>")
    assert b"<img" not in resp.body

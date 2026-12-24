"""Trang đăng nhập: dùng bản dựng của apps/console, và vẫn vào được khi chưa có bản dựng."""
import re

from fastapi.testclient import TestClient

from toolsauto.main import app
from toolsauto.platform.auth import router as auth

client = TestClient(app)


def test_login_page_is_the_console_build_and_needs_no_session():
    client.cookies.clear()
    page = client.get("/login", headers={"Accept": "text/html"})
    assert page.status_code == 200
    assert '<div id="root">' in page.text
    assert page.headers["cache-control"] == "no-cache"
    # Mọi file trang cần đều tải được khi chưa đăng nhập, không lấy gì từ mạng ngoài.
    assets = re.findall(r'(?:src|href)="(/static/console/[^"]+)"', page.text)
    assert assets
    assert all(client.get(a).status_code == 200 for a in assets)
    assert "https://" not in page.text


def test_login_falls_back_to_the_old_form_when_console_is_not_built(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "_CONSOLE_INDEX", tmp_path / "index.html")
    page = client.get("/login")
    assert page.status_code == 200
    assert 'name="password"' in page.text

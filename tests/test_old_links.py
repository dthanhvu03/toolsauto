"""PLAN-265 đợt 10: link trang cũ mở thẳng màn mới ở /console."""
import re

import pytest
from fastapi.testclient import TestClient

import toolsauto.config as config
from tests.auth_helpers import login
from toolsauto.main import app
from toolsauto.platform.dashboard_shell.old_links import _SCREENS, new_address

HTML = {"Accept": "text/html"}


@pytest.mark.parametrize(("old", "query", "new"), [
    ("/app/viral", {"q": "váy hoa", "status": "READY"}, "/console/kho-video?tim=v%C3%A1y+hoa&loc=READY"),
    ("/app/jobs", {"q": "12"}, "/console/lich-dang?tim=12"),
    ("/app/go/studio/15", {}, "/console/du-an-dung/15"),
    ("/app/go/doctype/new", {}, "/console/loai-du-lieu/tao-moi"),
    ("/app/go/doc/khach/new", {}, "/console/loai-du-lieu/khach/ban-ghi/them"),
    ("/app/go/doc/khach/a b", {}, "/console/loai-du-lieu/khach/ban-ghi/a%20b"),
    ("/cashback/users/42", {}, "/console/cashbot-khach?xem=khach&tim=42"),
    ("/cashback/users", {"q": "lan"}, "/console/cashbot-khach?xem=khach&tim=lan"),
    ("/compliance/", {}, "/console/tu-khoa-cam"),
    ("/app/go/khong-ro", {}, "/console"),
    ("/app/viral", {"ban-cu": "1"}, "/console/kho-video"),
    ("/console/kho-video", {}, None),
    ("/cashback/api/overview", {}, None),
    ("/viral/5/phone", {}, None),
    ("/syspanel", {}, "/console/may-chu"),
    ("/health/ui", {}, "/console/may-chu"),
    ("/health/json", {}, None),
    ("/app/logs", {}, "/console/nhat-ky"),
    ("/app/logs/tail", {}, None),
])
def test_new_address(old, query, new):
    assert new_address(old, query) == new


def test_every_target_is_a_real_console_screen():
    routes = set(re.findall(r'path="([^"]+)"', (config.BASE_DIR / "apps/console/src/app/App.tsx").read_text(encoding="utf-8")))
    assert {screen.split("?")[0] for screen in _SCREENS.values()} <= routes


def test_only_page_opens_are_redirected_and_only_after_login():
    client = TestClient(app)
    assert client.get("/app/go/viral", headers=HTML, follow_redirects=False).headers["location"] == "/login"
    login(client)
    page = client.get("/app/go/viral", headers=HTML, follow_redirects=False)
    assert (page.status_code, page.headers["location"]) == (302, "/console/kho-video")
    # Lệnh gọi dữ liệu của trang cũ (không xin text/html) không bị chuyển; trang cũ đã gỡ nên là 404.
    assert client.get("/app/go/viral", headers={"Accept": "*/*"}, follow_redirects=False).status_code == 404

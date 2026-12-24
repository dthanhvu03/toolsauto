"""PLAN-265: trang quản trị mới (apps/console) được phục vụ ở /console."""
from __future__ import annotations

import re

from fastapi import FastAPI
from fastapi.testclient import TestClient

import toolsauto.config as config
from toolsauto.features.telegram_bot.command_handler import TelegramCommandHandler
from toolsauto.platform.dashboard_shell import router as shell


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(shell.router)
    return TestClient(app)


def test_console_serves_the_built_page_for_every_sub_path():
    client = _client()
    for path in ("/console", "/console/kho-video", "/console/lich-dang"):
        res = client.get(path)
        assert res.status_code == 200, path
        assert '<div id="root">' in res.text
        assert res.headers["cache-control"] == "no-cache"


def test_home_opens_the_new_console_and_old_sub_pages_stay():
    client = _client()
    for path in ("/", "/app", "/app/dashboard"):
        res = client.get(path, follow_redirects=False)
        assert (res.status_code, res.headers["location"]) == (302, "/console"), path
    old = client.get("/app/go/syspanel", follow_redirects=False)
    assert old.status_code == 200
    assert "/static/console/" not in old.text


def test_console_build_points_at_files_that_exist():
    html = shell._CONSOLE_INDEX.read_text(encoding="utf-8")
    assets = re.findall(r'(?:src|href)="/static/console/([^"]+)"', html)
    assert assets, "index.html không trỏ tới file JS / CSS nào"
    for rel in assets:
        assert (shell._CONSOLE_INDEX.parent / rel).is_file(), rel


def test_console_says_so_when_the_build_is_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(shell, "_CONSOLE_INDEX", tmp_path / "index.html")
    res = _client().get("/console")
    assert res.status_code == 503
    assert "chưa được build" in res.text


def test_telegram_guide_lists_every_bot_command():
    """Bảng tra «Lệnh bot Telegram» chép tay từ CommandHandler.MENU: thêm / bớt lệnh ở bot thì bài này đỏ."""
    source = (config.BASE_DIR / "apps" / "console" / "src" / "pages" / "TelegramGuide.tsx").read_text(encoding="utf-8")
    listed = set(re.findall(r'\["/([a-z]+)", "', source))
    assert listed == {command for command, _hint in TelegramCommandHandler.MENU}

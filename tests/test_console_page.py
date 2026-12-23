"""PLAN-265: trang quản trị mới (apps/console) được phục vụ ở /console."""
from __future__ import annotations

import re

from fastapi import FastAPI
from fastapi.testclient import TestClient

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

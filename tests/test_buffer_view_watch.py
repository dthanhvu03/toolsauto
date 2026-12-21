"""Báo video TikTok lên view (PLAN-256). Không gọi mạng."""
from __future__ import annotations

import json
import subprocess

import pytest

from app.features.buffer import view_watch as vw

NOW = 1_800_000_000
DAY = 86400


@pytest.fixture
def watch(monkeypatch, tmp_path):
    monkeypatch.setattr(vw, "PATH", tmp_path / "view.json")
    monkeypatch.setattr(vw.runtime_settings, "get_json", lambda _k: [
        {"name": "TikTok: trnvp89", "service": "tiktok"}, {"name": "Uyển Nhi", "service": "facebook"}])
    sent, rows = [], [_row(f"old{n}", 270, 10) for n in range(6)]
    monkeypatch.setattr(vw.NotifierService, "_broadcast", sent.append)
    monkeypatch.setattr(vw, "fetch", lambda handle: list(rows) if handle == "trnvp89" else pytest.fail(handle))

    def run(step):
        return vw.check(now=NOW + step * vw.CHECK_SEC)

    return rows, sent, run


def _row(vid, views, days, title="Váy <xinh>"):
    return {"id": vid, "views": views, "likes": 9, "ts": NOW - days * DAY, "title": title}


def test_lan_dau_chi_ghi_moc_sau_do_moi_moc_bao_mot_lan(watch):
    rows, sent, run = watch
    rows.append(_row("viral", 90_000, 1))
    assert run(0) == 0 and not sent
    rows.append(_row("new", 300, 0))
    assert run(1) == 0
    rows[-1]["views"] = 700
    assert run(2) == 1
    assert "trnvp89" in sent[0] and "700 view" in sent[0] and "Gấp 2,6 lần" in sent[0] and "Thêm 400 view trong 30 phút" in sent[0]
    assert "Váy &lt;xinh&gt;" in sent[0] and "/@trnvp89/video/new" in sent[0]
    rows[-1]["views"] = 900
    assert run(3) == 0, "chưa qua mốc mới"
    rows[-1]["views"] = 12_000
    assert run(4) == 1 and "12.000 view" in sent[1], "nhảy nhiều mốc cũng chỉ một tin"
    assert run(5) == 0


def test_gian_30_phut_loi_mang_va_video_cu_moi_thay(watch, monkeypatch):
    rows, sent, run = watch
    run(0)
    assert vw.check(now=NOW + 60) == 0
    rows.append(_row("revived", 50_000, 30))
    assert run(1) == 0, "video cũ lọt vào danh sách: chỉ ghi mốc"
    keep = json.loads(vw.PATH.read_text())["channels"]
    monkeypatch.setattr(vw, "fetch", lambda _h: [])
    assert run(2) == 0 and json.loads(vw.PATH.read_text())["channels"] == keep, "đọc hỏng thì giữ mốc cũ"


def test_fetch_bo_dong_hong_va_qua_gio(monkeypatch):
    out = 'rác\n{"id": 1, "view_count": 5, "title": "a", "timestamp": 7}\n{"id": 2, "view_count": null}\n'
    monkeypatch.setattr(vw.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, out, ""))
    assert vw.fetch("x") == [{"id": "1", "views": 5, "likes": 0, "ts": 7, "title": "a"}]

    def slow(*_a, **_k):
        raise subprocess.TimeoutExpired("yt-dlp", 1)

    monkeypatch.setattr(vw.subprocess, "run", slow)
    assert vw.fetch("x") == []

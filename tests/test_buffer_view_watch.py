"""Báo video lên view (PLAN-256). Không gọi mạng."""
from __future__ import annotations

import json
import subprocess

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from toolsauto.constants import JobStatus
from toolsauto.core.database.models import Base, Job
from toolsauto.features.buffer import view_watch as vw
from toolsauto.features.viral_intake.facebook_scraper import parse_views

NOW = 1_800_000_000
FB = "https://facebook.com/1"


class Net:
    def __init__(self):
        self.tiktok = [_row(f"old{n}", 270, True) for n in range(6)]
        self.facebook = [(f"f{n}", 300) for n in range(15)]
        self.sent, self.asked, self.fb_calls = [], [], []


def _row(vid, views, settled=False, old=False):
    return {"id": vid, "views": views, "likes": 9, "title": "Váy <xinh>", "link": f"https://t/{vid}", "settled": settled, "old": old}


@pytest.fixture
def net(monkeypatch, tmp_path):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    for page, ts in (("fb", NOW - 3600), ("dead", NOW - 60 * 86400)):
        db.add(Job(platform="buffer", target_page=page, schedule_ts=ts, status=JobStatus.DONE, caption="x"))
    db.commit()
    net = Net()

    class Client:
        def execute(self, query, **_kw):
            net.asked.append(query)
            return {"channel": {"externalLink": FB}}

    class Manager:
        def get_client_for_channel(self, _cid):
            return Client()

    def views(urls):
        net.fb_calls.append(urls)
        return None if net.facebook is None else {FB: list(net.facebook)}

    monkeypatch.setattr(vw, "PATH", tmp_path / "view.json")
    monkeypatch.setattr(vw.runtime_settings, "get_json", lambda _k: [
        {"id": "tt", "name": "TikTok: trnvp89", "service": "tiktok"},
        {"id": "fb", "name": "Uyển Nhi", "service": "facebook"},
        {"id": "dead", "name": "Mê Câu Cá", "service": "facebook"}])
    monkeypatch.setattr(vw.NotifierService, "_broadcast", net.sent.append)
    monkeypatch.setattr(vw, "get_buffer_manager", Manager)
    monkeypatch.setattr(vw, "_listing", lambda url, _now: list(net.tiktok) if url.endswith("/@trnvp89") else pytest.fail(url))
    monkeypatch.setattr(vw, "reel_views", views)
    net.run = lambda half_hours: vw.check(db, now=NOW + half_hours * 1800)
    return net


def test_tiktok_lan_dau_ghi_moc_roi_moi_moc_bao_mot_lan(net):
    net.tiktok.append(_row("viral", 90_000))
    assert net.run(0) == 0
    net.tiktok.append(_row("new", 300))
    assert net.run(1) == 0
    net.tiktok[-1]["views"] = 700
    assert net.run(2) == 1
    assert "TikTok trnvp89" in net.sent[0] and "Gấp 2,6 lần" in net.sent[0] and "Thêm 400 view trong 30 phút · 9 tim" in net.sent[0]
    assert "Váy &lt;xinh&gt;" in net.sent[0] and net.sent[0].endswith("https://t/new")
    net.tiktok[-1]["views"] = 900
    assert net.run(3) == 0, "chưa qua mốc mới"
    net.tiktok[-1]["views"] = 12_000
    assert net.run(4) == 1 and "12.000 view" in net.sent[1], "nhảy nhiều mốc cũng chỉ một tin"
    assert vw.check(None, now=NOW + 4 * 1800 + 60) == 0, "chưa tới 30 phút thì không đụng gì"


def test_facebook_3_gio_mot_lan_chi_trang_con_dang(net):
    assert net.run(0) == 0 and net.fb_calls == [[FB]] and len(net.asked) == 1
    net.facebook.insert(0, ("new", 4_900))
    assert net.run(1) == 0 and len(net.fb_calls) == 1, "chưa tới 3 giờ"
    assert net.run(6) == 1 and len(net.asked) == 1, "địa chỉ trang chỉ hỏi một lần"
    assert "Facebook Uyển Nhi" in net.sent[0] and "4.900 view" in net.sent[0] and "trong 3 giờ" in net.sent[0]
    assert "tim" not in net.sent[0] and net.sent[0].endswith("facebook.com/reel/new")


def test_facebook_ban_thi_thu_lai_vong_sau_va_loi_giu_moc(net):
    keep, net.facebook = net.facebook, None
    net.run(0)
    net.facebook = keep
    net.run(1)
    assert len(net.fb_calls) == 2
    before = json.loads(vw.PATH.read_text())["channels"]
    net.tiktok, net.facebook = [], []
    assert net.run(8) == 0 and json.loads(vw.PATH.read_text())["channels"] == before, "đọc hỏng thì giữ mốc cũ"


def test_video_cu_moi_nhin_thay_khong_bao(net):
    net.run(0)
    net.tiktok.append(_row("revived", 50_000, True, True))
    assert net.run(1) == 0


# NOW là 15:00 giờ Việt Nam, nên 21:00 là nửa giờ thứ 12.
def test_tong_ket_moi_toi_mot_tin(net):
    net.run(0)
    net.facebook[0] = ("f0", 350)
    net.facebook.insert(0, ("new", 480))
    net.tiktok.append(_row("revived", 9_000, True, True))
    assert net.run(11) == 0, "chưa tới 21 giờ"
    net.tiktok[0]["views"] = 300
    net.facebook[0] = ("new", 490)
    assert net.run(12) == 1 and len(net.fb_calls) == 2, "Facebook vừa đọc nửa giờ trước thì khỏi đọc lại"
    text = net.sent[0]
    assert "thêm 560 view" in text and "Tính từ 15:00 15/01" in text
    assert "Facebook <b>Uyển Nhi</b>: +530 view · 1 video mới" in text and "TikTok <b>trnvp89</b>: +30 view" in text
    assert "1. +480 view, đang có 480 · Uyển Nhi\nhttps://www.facebook.com/reel/new" in text
    assert "https://www.tiktok.com/@trnvp89/video/old0" in text and "9.000" not in text, "video cũ mới thấy lại không tính là tăng"
    assert net.run(13) == 0 and net.run(17) == 0, "một tối một tin"

    assert net.run(12 + 48) == 1, "tối sau tính lại từ mốc mới"
    assert "thêm 10 view" in net.sent[1] and "TikTok <b>trnvp89</b>: không tăng" in net.sent[1]


def test_tong_ket_cho_facebook_ban_toi_22_gio(net):
    net.run(0)
    net.facebook = None
    assert net.run(12) == 0 and net.run(13) == 0
    assert net.run(14) == 1 and "không tăng (số lúc 15:00 15/01)" in net.sent[0]


def test_doc_danh_sach_bo_dong_hong(monkeypatch):
    out = f'rác\n{{"id": 1, "view_count": 5, "title": "a", "timestamp": {NOW - 3 * 86400}}}\n{{"id": 2, "view_count": null}}\n'
    seen = []
    monkeypatch.setattr(vw.subprocess, "run", lambda cmd, **k: seen.append(cmd[-1]) or subprocess.CompletedProcess(cmd, 0, out, ""))
    [row] = vw._listing("https://www.tiktok.com/@x", NOW)
    assert row["settled"] and not row["old"] and row["link"] == "https://www.tiktok.com/@x/video/1"
    [row] = vw._listing("https://www.youtube.com/channel/UC1", NOW)
    assert seen[1].endswith("/UC1/shorts") and row["link"].endswith("/shorts/1")


@pytest.mark.parametrize("text, views", [("156", 156), ("2,2K", 2200), ("1.234", 1234), ("1,3 triệu", 1_300_000), ("0", 0), ("", None), ("Thước phim", None)])
def test_doc_so_view_facebook(text, views):
    assert parse_views(text) == views

"""Feed RSS cho Muse AI (PLAN-222): link ký cố định, không đăng nhập, mục có enclosure mp4."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient

import toolsauto.config as config
from toolsauto.features.buffer import muse_feed
from toolsauto.features.buffer.muse_feed import feed_sig, feed_url, render_rss

ITEMS = [
    {
        "id": 7,
        "caption": "Dòng đầu <b>&\nDòng hai\n\n#viral #xuhuong",
        "url": "https://x.ts.net/buffer-media/7/abc.mp4",
        "done_url": "https://x.ts.net/buffer-media/done/7/d",
        "size": 1234,
        "ts": 1765000000,
    }
]


@pytest.fixture
def secret(monkeypatch):
    monkeypatch.setattr(config, "SECRET_KEY", "test-secret")


def test_rss_hop_le_co_enclosure_va_caption():
    root = ET.fromstring(render_rss(ITEMS, "https://x.ts.net/buffer-media/feed/s.xml"))
    item = root.find("channel/item")
    assert item.find("title").text == "Dòng đầu <b>&"
    assert "#viral #xuhuong" in item.find("description").text
    enc = item.find("enclosure")
    assert enc.get("url") == ITEMS[0]["url"]
    assert enc.get("type") == "video/mp4"
    assert enc.get("length") == "1234"
    assert item.find("guid").text == "viral-7"
    assert item.find("{urn:toolsauto:muse}postedUrl").text == ITEMS[0]["done_url"]
    assert "/done/" not in item.find("description").text


def test_feed_url_can_https(secret, monkeypatch):
    monkeypatch.setattr(muse_feed, "media_base", lambda: "http://192.168.1.10:8002")
    assert feed_url() is None
    monkeypatch.setattr(muse_feed, "media_base", lambda: "https://x.ts.net")
    assert feed_url() == f"https://x.ts.net/buffer-media/feed/{feed_sig()}.xml"


def test_chu_ky_sai_thi_404(secret):
    from toolsauto.main import app

    assert TestClient(app).get("/buffer-media/feed/sai.xml").status_code == 404


def test_chu_ky_dung_tra_rss_khong_can_dang_nhap(secret, monkeypatch):
    from toolsauto.main import app

    monkeypatch.setattr("toolsauto.features.buffer.router.ready_items", lambda db, exclude=None: ITEMS)
    monkeypatch.setattr("toolsauto.features.buffer.router.taken_ids", set)
    r = TestClient(app).get(f"/buffer-media/feed/{feed_sig()}.xml")
    assert r.status_code == 200, r.text[:200]
    assert r.headers["content-type"].startswith("application/rss+xml")
    assert ET.fromstring(r.content).find("channel/item/enclosure") is not None


def test_khong_co_secret_thi_khong_ky():
    old = config.SECRET_KEY
    try:
        config.SECRET_KEY = ""
        assert feed_sig() == ""
        assert not muse_feed.feed_sig_ok("")
    finally:
        config.SECRET_KEY = old


def test_ten_file_doc_duoc_khong_co_reup():
    from toolsauto.features.buffer.muse_feed import file_name

    assert file_name(2441, "Kỳ này lấp lánh nhất đêm! Gợi ý\n#viral") == "ky-nay-lap-lanh-nhat-dem-goi-y-2441.mp4"
    assert file_name(9, "Đồ đẹp") == "do-dep-9.mp4"
    assert file_name(9, "!!!") == "video-9.mp4"


def test_link_ten_moi_tra_file_va_ten_tai_ve(tmp_path, monkeypatch):
    from toolsauto.features.buffer.media import media_sig
    from toolsauto.main import app

    monkeypatch.setattr(config, "REUP_DIR", tmp_path / "reup")
    monkeypatch.setattr(config, "SECRET_KEY", "test-secret")
    d = tmp_path / "reup" / "tiktok"
    d.mkdir(parents=True)
    (d / "viral_7_abc_reup.mp4").write_bytes(b"bytes")
    client = TestClient(app)
    r = client.get(f"/buffer-media/v/7/{media_sig(7)}/do-dep-7.mp4")
    assert r.status_code == 200 and r.content == b"bytes"
    assert 'filename="do-dep-7.mp4"' in r.headers["content-disposition"]
    assert "reup" not in r.headers["content-disposition"]
    assert client.get("/buffer-media/v/7/sai/do-dep-7.mp4").status_code == 404

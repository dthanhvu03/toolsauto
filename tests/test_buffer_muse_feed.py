"""Feed RSS cho Muse AI (PLAN-222): link ký cố định, không đăng nhập, mục có enclosure mp4."""
from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient

import app.config as config
from app.features.buffer import muse_feed
from app.features.buffer.muse_feed import feed_sig, feed_url, render_rss

ITEMS = [
    {
        "id": 7,
        "caption": "Dòng đầu <b>&\nDòng hai\n\n#viral #xuhuong",
        "url": "https://x.ts.net/buffer-media/7/abc.mp4",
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


def test_feed_url_can_https(secret, monkeypatch):
    monkeypatch.setattr(muse_feed, "media_base", lambda: "http://192.168.1.10:8002")
    assert feed_url() is None
    monkeypatch.setattr(muse_feed, "media_base", lambda: "https://x.ts.net")
    assert feed_url() == f"https://x.ts.net/buffer-media/feed/{feed_sig()}.xml"


def test_chu_ky_sai_thi_404(secret):
    from app.main import app

    assert TestClient(app).get("/buffer-media/feed/sai.xml").status_code == 404


def test_chu_ky_dung_tra_rss_khong_can_dang_nhap(secret, monkeypatch):
    from app.main import app

    monkeypatch.setattr("app.features.buffer.router.ready_items", lambda db: ITEMS)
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

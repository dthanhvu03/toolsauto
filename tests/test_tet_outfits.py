"""«Tết này mặc gì?» (PLAN-212): RSS Pinterest → AI tách món → món Shopee → trang /tet/mac-gi. Không gọi mạng."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone

from cashback_bot import deals, outfits
from cashback_bot.price_watch import PriceStats
from store_bot.config import Settings
from store_bot.site import outfits_html, tet_html
from store_bot.site.deals import DealFeed
from store_bot.site.outfits import read_outfits

NOW = datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc)  # 10:00 giờ VN
BOARD = {"rss": "https://www.pinterest.com/shop/tet-nu.rss", "gender": "nu", "label": "Tết nữ áo dài"}
RSS = b"""<?xml version="1.0" encoding="utf-8"?><rss version="2.0"><channel><title>Tet nu</title>
<item><title>Ao dai do</title><link>https://www.pinterest.com/pin/111222333444/</link>
<description>&lt;a href="/pin/111222333444/"&gt;&lt;img src="https://i.pinimg.com/236x/ab/cd/ef/abc.jpg"&gt;&lt;/a&gt;</description></item>
<item><title>Khong anh</title><link>https://www.pinterest.com/pin/555666777888/</link><description>chu thoi</description></item>
<item><title>Anh la</title><link>https://www.pinterest.com/pin/999888777666/</link>
<description>&lt;img src="https://evil.example/x.jpg"&gt;</description></item>
</channel></rss>"""
AI_JSON = json.dumps({
    "is_outfit": True,
    "pieces": [{"kind": "ao_dai", "name": "áo dài lụa đỏ", "keyword": "áo dài lụa đỏ nữ"},
               {"kind": "quan", "name": "quần ống suông trắng", "keyword": "quần ống suông trắng nữ"},
               {"kind": "mu", "name": "mũ lạ", "keyword": "mũ"}],
    "colors": ["đỏ", "trắng", "cầu vồng"], "style": "truyen_thong", "occasions": ["chuc_tet", "di_chua", "bay"],
    "bodies": ["can_doi"], "summary": "Áo dài đỏ rực rỡ, quần trắng thanh lịch."}, ensure_ascii=False)


class Repo:
    def __init__(self):
        self.state: dict[str, str] = {}

    def get_state(self, key):
        return self.state.get(key)

    def set_state(self, key, value):
        self.state[key] = value


class Market:
    def __init__(self):
        self.keywords: list[str] = []

    def top(self, keyword, limit=30):
        self.keywords.append(keyword)
        base = 900 if "quần" in keyword else 800
        return [{"itemId": base + i, "shopId": 5, "productName": f"{keyword} mẫu {i}", "rating": 4.8, "sold30d": 100 * i,
                 "imageUrl": "https://down-vn.img.susercontent.com/file/q"} for i in range(1, 5)]


class History:
    def stats(self, item_ids, days=30):
        return {i: PriceStats(150_000, 160_000, 140_000, False, i % 4 != 0, "2026-12-10") for i in item_ids}


def test_rss_url_accepts_board_links_only():
    assert outfits.rss_url("https://www.pinterest.com/shop/tet-nu/") == BOARD["rss"]
    assert outfits.rss_url("https://pinterest.com/shop/tet-nu.rss") == BOARD["rss"]
    assert outfits.rss_url("https://vn.pinterest.com/shop/tet-nu") == BOARD["rss"]
    assert outfits.rss_url("http://www.pinterest.com/shop/tet-nu") is None
    assert outfits.rss_url("https://evil.com/shop/tet-nu") is None
    assert outfits.rss_url("https://www.pinterest.com/pin/123/x/y") is None


def test_boards_reads_config(tmp_path):
    path = tmp_path / "tet_outfits.json"
    path.write_text(json.dumps({"boards": [{"rss": "https://www.pinterest.com/shop/tet-nu/", "gender": "nu", "label": "A"},
                                           {"rss": "https://x.com/a/b", "gender": "nu"},
                                           {"rss": "https://www.pinterest.com/shop/nam", "gender": "kid"}]}))
    assert outfits.boards(path) == [{"rss": BOARD["rss"], "gender": "nu", "label": "A"}]
    assert outfits.boards(tmp_path / "missing.json") == []


def test_parse_rss_keeps_pins_with_pinterest_image():
    pins = outfits.parse_rss(RSS, BOARD)
    assert [p["pin"] for p in pins] == ["111222333444"]
    assert pins[0]["image"] == "https://i.pinimg.com/564x/ab/cd/ef/abc.jpg"
    assert pins[0]["url"] == "https://www.pinterest.com/pin/111222333444/" and pins[0]["gender"] == "nu"
    assert outfits.parse_rss(b"<not xml", BOARD) == []


def test_parse_analysis_validates_lists():
    result = outfits.parse_analysis("Đây: " + AI_JSON + " xong")
    assert [p["kind"] for p in result["pieces"]] == ["ao_dai", "quan"]  # «mu» không có trong danh sách
    assert result["colors"] == ["đỏ", "trắng"] and result["occasions"] == ["chuc_tet", "di_chua"]
    assert result["style"] == "truyen_thong" and result["bodies"] == ["can_doi"]
    assert outfits.parse_analysis('{"is_outfit": false, "pieces": []}') is None
    assert outfits.parse_analysis("không phải json") is None
    assert outfits.parse_analysis(None) is None


def test_analyze_deletes_temp_image():
    seen: list[str] = []

    def describe(prompt, path):
        seen.append(path)
        assert os.path.exists(path) and "áo dài" in prompt and "nữ" in prompt
        return AI_JSON

    pin = outfits.parse_rss(RSS, BOARD)[0]
    assert outfits.analyze(pin, describe, download=lambda url: b"jpg")["pieces"]
    assert seen and not os.path.exists(seen[0])


def test_fits_needs_item_type_words():
    assert outfits._fits("áo dài lụa đỏ nữ", "Áo Dài Cách Tân Lụa Tơ Tằm Màu Đỏ")
    assert not outfits._fits("áo dài lụa đỏ nữ", "Áo thun lụa đỏ")  # thiếu «dài»
    assert not outfits._fits("chân váy dài", "Váy ngắn xoè")


def test_run_reads_rss_asks_ai_and_matches(monkeypatch):
    repo = Repo()
    shelf = {"7": {"item_id": 7, "shop_id": 1, "name": "Áo dài lụa đỏ cách tân", "cat": "tetnu", "price": 299_000,
                   "usual": 320_000, "rating": 4.9, "sold_30d": 4000, "image": "https://down-vn.img.susercontent.com/file/a"},
             "8": {"item_id": 8, "shop_id": 1, "name": "Áo dài lụa đỏ nam", "cat": "tetnam", "price": 1, "usual": 1,
                   "rating": 5, "sold_30d": 1, "image": ""}}
    repo.set_state(deals.SHOWCASE_KEY, json.dumps(shelf, ensure_ascii=False))
    market, calls = Market(), []
    result = outfits.run(repo, [BOARD], market, History(), NOW, describe=lambda p, path: calls.append(p) or AI_JSON,
                         fetch=lambda url: RSS, download=lambda url: b"jpg", pause=lambda s: None)
    assert result["analyzed"] == 1 and result["matched"] == 1 and result["outfits"] == 1 and len(calls) == 1
    pin = json.loads(repo.state[outfits.STORE_KEY])["111222333444"]
    dress, pants = pin["pieces"]
    assert dress["items"][0]["item_id"] == 7  # kho trưng bày trước, đúng giới tính
    assert len(dress["items"]) == 3 and len(pants["items"]) == 3
    assert all(i["item_id"] % 4 for p in pin["pieces"] for i in p["items"])  # bỏ món hết hàng
    assert pants["items"][0]["sold_30d"] == 300  # bán chạy trước (400 hết hàng)
    assert market.keywords == ["áo dài lụa đỏ nữ", "quần ống suông trắng nữ"]
    assert deals._running.acquire(blocking=False)  # khoá lượt quét deal đã trả
    deals._running.release()
    # Lượt sau: pin đã đọc, chưa tới hạn tìm lại → không gọi AI, không gọi AddLiveTag.
    again = outfits.run(repo, [BOARD], market, History(), NOW + timedelta(hours=6), describe=lambda p, path: 1 / 0,
                        fetch=lambda url: RSS, download=lambda url: b"jpg", pause=lambda s: None)
    assert again["analyzed"] == 0 and again["matched"] == 0 and len(market.keywords) == 2


def test_run_gives_up_after_failed_ai_and_drops_removed_board():
    repo = Repo()
    for n in range(outfits.MAX_TRIES):
        outfits.run(repo, [BOARD], Market(), History(), NOW + timedelta(hours=n), describe=lambda p, path: "lỗi",
                    fetch=lambda url: RSS, download=lambda url: b"jpg", pause=lambda s: None)
    pin = json.loads(repo.state[outfits.STORE_KEY])["111222333444"]
    assert pin["tries"] == outfits.MAX_TRIES and pin["outfit"] is False
    other = {**BOARD, "rss": "https://www.pinterest.com/shop/tet-nam.rss", "gender": "nam"}
    outfits.run(repo, [other], Market(), History(), NOW, fetch=lambda url: b"<rss/>", pause=lambda s: None)
    assert json.loads(repo.state[outfits.STORE_KEY]) == {}


def test_tick_runs_only_with_boards_in_hours_and_when_due(monkeypatch):
    started = []
    monkeypatch.setattr(outfits.threading, "Thread", lambda target, **kw: type("T", (), {"start": lambda self: started.append(1)})())
    repo = Repo()
    outfits.tick(repo, None, NOW, rows=[])
    outfits.tick(repo, None, NOW.replace(hour=17), rows=[BOARD])  # 0:00 giờ VN
    assert started == []
    outfits.tick(repo, None, NOW, rows=[BOARD])
    assert started == [1]
    outfits._running.release()  # luồng giả không chạy nên không tự trả khoá
    outfits.tick(repo, None, NOW + timedelta(hours=1), rows=[BOARD])
    assert started == [1]  # chưa tới RUN_EVERY
    outfits.tick(repo, None, NOW + timedelta(hours=1), rows=[BOARD, {**BOARD, "label": "khác"}])
    assert started == [1, 1]  # đổi danh sách bảng thì chạy ngay
    outfits._running.release()


def _db(tmp_path, pins: dict) -> str:
    path = str(tmp_path / "cashback.sqlite")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE bot_state (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT INTO bot_state VALUES (?, ?)", (outfits.STORE_KEY, json.dumps(pins, ensure_ascii=False)))
    conn.commit()
    conn.close()
    return path


def _pins() -> dict:
    repo = Repo()
    outfits.run(repo, [BOARD], Market(), History(), NOW, describe=lambda p, path: AI_JSON, fetch=lambda url: RSS,
                download=lambda url: b"jpg", pause=lambda s: None)
    pins = json.loads(repo.state[outfits.STORE_KEY])
    pins["1"] = {"pin": "1", "outfit": False}
    pins["2"] = {**pins["111222333444"], "pin": "222333444555", "pieces": pins["111222333444"]["pieces"][:1]}
    return pins


def test_site_reads_outfits_and_renders_page(tmp_path):
    looks = read_outfits(_db(tmp_path, _pins()))
    assert [o.pin for o in looks] == ["111222333444"]  # bỏ pin không phải outfit và outfit chỉ còn 1 món
    look = looks[0]
    assert look.total == 150_000 + 150_000 and look.colors == ("đỏ", "trắng")
    settings = Settings(bot_token="t", admin_ids=frozenset({1}), cashbot_username="san_hoan_bot",
                        affiliate_id="17315920094")
    page = outfits_html(settings, looks, now=NOW)
    assert "Tết Đinh Mùi mặc gì?" in page and 'id="o111222333444"' in page
    assert "https://i.pinimg.com/564x/ab/cd/ef/abc.jpg" in page and "https://www.pinterest.com/pin/111222333444/" in page
    assert 'data-occasions="chuc_tet di_chua"' in page and 'data-colors="đỏ|trắng"' in page
    assert "https://t.me/san_hoan_bot?start=w_5_" in page and "sub_id=WEBMACGI" in page
    assert "Cả bộ khoảng <b>300.000đ</b>" in page and 'id="nothing" hidden' in page
    assert "__" not in page.replace("__proto__", "")
    empty = outfits_html(settings, (), now=NOW)
    assert 'id="nothing">' in empty and "0 bộ đồ Tết" in empty
    shelf = tet_html(settings, DealFeed((), None), now=NOW, outfit_count=1)
    assert 'href="/tet/mac-gi"' in shelf and 'href="/tet/mac-gi"' not in tet_html(settings, DealFeed((), None), now=NOW)


def test_site_survives_broken_db(tmp_path):
    assert read_outfits(str(tmp_path / "missing.sqlite")) == ()


def test_route_serves_outfit_page(tmp_path):
    from fastapi.testclient import TestClient

    from store_bot.api_server import create_app
    from store_bot.db import StoreRepository

    db = _db(tmp_path, _pins())
    repo = StoreRepository(str(tmp_path / "store.sqlite"))
    repo.migrate()
    settings = Settings(bot_token="t", admin_ids=frozenset({1}), api_public_url="https://api.example.com",
                        deals_db_path=db, sepay_webhook_key="sepay-secret")
    client = TestClient(create_app(settings, repo, telegram=None))
    host = sorted(settings.site_hosts)[0]
    page = client.get("/tet/mac-gi", headers={"host": host})
    assert page.status_code == 200 and 'id="o111222333444"' in page.text
    assert client.get("/tet/mac-gi/", headers={"host": host}).status_code == 200
    assert 'data-rv="/danh-gia/5/803"' in page.text  # ô «Xem đánh giá» trên món chính
    review = client.get("/danh-gia/5/803", headers={"host": host})  # chưa có nguồn đánh giá: mời xem trên Shopee
    assert review.status_code == 200 and "Chưa tải được đánh giá" in review.text and "shopee.vn/product/5/803" in review.text
    assert "cache-control" not in review.headers  # chưa đọc được thì không cho Cloudflare giữ
    assert client.get("/danh-gia/5/999", headers={"host": host}).status_code == 404  # món không bày trên web

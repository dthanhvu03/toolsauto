"""PLAN-205 Đợt 3: trang Flash Sale theo khung giờ. Không gọi mạng: nguồn được tiêm."""

from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import requests
from fastapi.testclient import TestClient

from cashback import flash_remind, start_links
from cashback.service import start_source, web_deal_url
from store.api_server import create_app
from store.config import Settings, load_settings
from store.db import StoreRepository
from store import site
from store.site import deals_html, flash_html
from store.site.deals import EMPTY as DEALS_EMPTY
from store.site.deals import ICT
from store.site.flash import REFRESH, FlashSource, build_feed

NOW = datetime(2026, 12, 8, 4, 30, tzinfo=timezone.utc)  # 11:30 giờ VN
T = int(NOW.timestamp())
PAST, LIVE, SOON = T - 3 * 3600, T - 1800, T + 1800  # 08:30 (đã qua) · 11:00 (đang) · 12:00 (sắp)
HOST = {"Host": "chondogiadung.id.vn"}


def _row(item: int, start: int, price: int = 9_000, original: int = 90_000, percent: int = 90, **extra) -> dict:
    return {"itemid": item, "shopid": 77, "title": f"[HOT] Cáp sạc {item}", "price": price,
            "original_price": original, "percent": percent, "amount": 50, "sale_time": start,
            "img": "https://down-vn.img.susercontent.com/file/vn-abc", **extra}


ROWS = [_row(1, PAST), _row(2, LIVE, percent=40, price=29_000), _row(3, LIVE), _row(4, SOON, price=5_000),
        _row(5, LIVE, img="https://evil.example/x.jpg"), {"itemid": "x"}, _row(3, LIVE)]


def _settings(**extra) -> Settings:
    base = dict(bot_token="t", admin_ids=frozenset({1}), deals_db_path="/nonexistent.sqlite",
                affiliate_id="17312345678")
    base.update(extra)
    return Settings(**base)


def _client(tmp_path, source: FlashSource | None) -> TestClient:
    repo = StoreRepository(str(tmp_path / "store.sqlite"))
    repo.migrate()
    return TestClient(create_app(_settings(), repo, telegram=None, flash=source))


def _cards(page: str) -> int:
    """Thẻ server dựng sẵn (mẫu JS trong trang cũng có chuỗi data-slot, nhưng không kèm số)."""
    return len(re.findall(r'data-slot="\d+"', page))


def test_feed_drops_finished_slots_dedupes_and_sorts():
    feed = build_feed(ROWS, NOW)
    assert [s.start for s in feed.slots] == [LIVE, SOON]
    live = feed.slots[0]
    assert live.end == SOON and live.label() == "11:00"
    assert [i.item_id for i in live.items] == [2, 3, 5], "theo giá gốc rồi mã món (ổn định khi nguồn xáo số), trùng món bỏ"
    assert live.items[0].name == "Cáp sạc 2" and live.items[2].image == ""
    assert live.items[0].thumb.endswith("vn-abc_tn")


def test_source_loads_once_then_refreshes_and_keeps_old_on_error():
    calls, moment = [], [0.0]

    def fetch():
        calls.append(1)
        if len(calls) == 2:
            raise requests.ConnectionError("down")
        return ROWS

    source = FlashSource(fetch, clock=lambda: moment[0], now=lambda: NOW, background=False)
    assert len(source.feed().slots) == 2
    moment[0] = 10.0
    assert len(source.feed().slots) == 2 and len(calls) == 1
    moment[0] = REFRESH + 1
    assert len(source.feed().slots) == 2 and len(calls) == 2, "lỗi khi tải lại: giữ dữ liệu cũ"


def test_banner_does_not_wait_for_first_load():
    gate = threading.Event()
    source = FlashSource(lambda: gate.wait(5) and ROWS, now=lambda: NOW, background=True)
    assert source.feed(wait=False).slots == ()
    gate.set()


def test_khach_vao_luc_dang_tai_luot_dau_thi_cho_cung():
    """Trang chủ đã gọi tải nền; khách mở /flash-sale lúc đó phải thấy món, không phải trang rỗng."""
    gate, got = threading.Event(), []
    source = FlashSource(lambda: gate.wait(5) and ROWS, now=lambda: NOW, background=True)
    source.feed(wait=False)
    guests = [threading.Thread(target=lambda: got.append(len(source.feed().slots))) for _ in range(3)]
    for guest in guests:
        guest.start()
    gate.set()
    for guest in guests:
        guest.join(5)
    assert got == [2, 2, 2]


def test_flash_page_renders_live_slot_with_affiliate_links(tmp_path):
    source = FlashSource(lambda: ROWS, now=lambda: NOW, background=False)
    page = _client(tmp_path, source).get("/flash-sale", headers=HOST)
    assert page.status_code == 200
    text = page.text
    assert "Flash Sale 11:00 đang diễn ra" in text and f'data-until="{SOON}"' in text
    assert _cards(text) == 3 and "Giá Flash xem trên Shopee" in text
    # Nguồn trả số xáo cho máy chủ mình (08/12): không hiện giá, % hay SL (PLAN-205 §10).
    assert "9.000đ" not in text and "-90%" not in text and 'class="qty"' not in text
    # Khung đang diễn ra (PLAN-218): «Mua qua bot» là nút chính, «Mua ngay, không hoàn» (affiliate) là dòng phụ.
    assert 'class="btn main via-bot" href="https://t.me/zt_shopee_bot?start=w_77_2"' in text and "<span>Mua ngay, không hoàn</span>" in text
    href = text.split('class="direct" href="', 1)[1].split('"', 1)[0].replace("&amp;", "&")
    query = parse_qs(urlsplit(href).query)
    assert href.startswith("https://s.shopee.vn/an_redir?")
    assert query == {"origin_link": ["https://shopee.vn/product/77/2"], "affiliate_id": ["17312345678"],
                     "sub_id": ["WEBFLASH"]}
    assert "https://t.me/zt_shopee_bot?start=w_77_3" in text and "evil.example" not in text
    assert 'href="/flash-sale?slot=%d" aria-current="true"' % LIVE in text
    soon = _client(tmp_path, source).get(f"/flash-sale?slot={SOON}", headers=HOST).text
    assert "Flash Sale 12:00 ngày 08/12 sắp mở" in soon and f'data-until="{SOON}"' in soon
    assert _cards(soon) == 1 and "Xem trước trên Shopee<" in soon


def test_flash_page_without_source_or_data_is_safe(tmp_path):
    text = _client(tmp_path, None).get("/flash-sale", headers=HOST).text
    assert "Chưa có món Flash Sale" in text and 'id="nothing">' in text
    bad = FlashSource(lambda: (_ for _ in ()).throw(ValueError("x")), now=lambda: NOW, background=False)
    assert "Chưa có món Flash Sale" in _client(tmp_path, bad).get("/flash-sale", headers=HOST).text


def test_bad_affiliate_falls_back_to_plain_link():
    page = flash_html(_settings(affiliate_id=""), build_feed(ROWS, NOW), now=NOW)
    hrefs = re.findall(r'href="([^"]*)"', page)
    assert "https://shopee.vn/product/77/3" in hrefs and not any("an_redir" in h for h in hrefs)


def test_home_flash_strip_links_to_flash(tmp_path):
    page = deals_html(_settings(), DEALS_EMPTY, flash=build_feed(ROWS, NOW), now=NOW)
    assert '<a class="all" href="/flash-sale">3 món' in page and "</svg>Flash Sale đang diễn ra</h2>" in page
    assert 'class="strip flashy"' not in deals_html(_settings(), DEALS_EMPTY, now=NOW)


def test_affiliate_setting_falls_back_to_cashbot_id():
    base = {"STORE_BOT_TOKEN": "t", "STORE_ADMIN_IDS": "1"}
    assert load_settings(environ={**base, "SHOPEE_AFFILIATE_ID": "111"}).affiliate_id == "111"
    assert load_settings(environ={**base, "SHOPEE_AFFILIATE_ID": "111", "STORE_AFFILIATE_ID": "222"}).affiliate_id == "222"


def test_cap_keeps_lowest_original_price(monkeypatch):
    monkeypatch.setattr("store.site.flash.MAX_PER_SLOT", 2)
    rows = [_row(10, LIVE, price=200_000, original=4_000_000, percent=95), _row(11, LIVE, price=20_000, percent=10),
            _row(12, LIVE, price=150_000, original=300_000, percent=50)]
    assert [i.item_id for i in build_feed(rows, NOW).slots[0].items] == [11, 12]


def test_remind_button_only_for_upcoming_slot():
    feed = build_feed(ROWS, NOW)
    soon = flash_html(_settings(), feed, slot=str(SOON), now=NOW)
    assert f'href="https://t.me/zt_shopee_bot?start=f_{SOON}_77_4"' in soon and "<span>Nhắc tôi trước giờ mở</span>" in soon
    live = flash_html(_settings(), feed, slot=str(LIVE), now=NOW)
    head = live.split("id=\"flash-data\"")[0]
    assert "?start=f_" not in head and "\"remind\":false" in live and "<span>Nhắc tôi trước giờ mở</span>" not in head


def test_page_cache_rate_limit_and_headers(tmp_path):
    from store.site.guard import PageCache, RateLimiter
    builds = []
    source = FlashSource(lambda: builds.append(1) or ROWS, now=lambda: NOW, background=False)
    repo = StoreRepository(str(tmp_path / "store.sqlite"))
    repo.migrate()
    app = create_app(_settings(), repo, telegram=None, flash=source, limiter=RateLimiter(limit=3))
    client = TestClient(app)
    first = client.get("/flash-sale?slot=9999999999", headers={**HOST, "CF-Connecting-IP": "1.1.1.1"})
    assert first.status_code == 200 and first.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in first.headers["content-security-policy"]
    assert client.get("/flash-sale?slot=abc", headers={**HOST, "CF-Connecting-IP": "1.1.1.1"}).text == first.text
    assert client.get("/", headers={**HOST, "CF-Connecting-IP": "1.1.1.1"}).status_code == 200
    blocked = client.get("/", headers={**HOST, "CF-Connecting-IP": "1.1.1.1"})
    assert blocked.status_code == 429 and blocked.headers["retry-after"] == "60"
    assert client.get("/", headers={**HOST, "CF-Connecting-IP": "2.2.2.2"}).status_code == 200, "IP khác không bị chặn"
    assert client.get("/api/products", headers={"X-API-Key": "x"}).status_code == 401, "cửa API không qua bộ chặn trang"
    cache = PageCache(ttl=60, size=2, clock=lambda: 0.0)
    calls = []
    for key in ("a", "a", "b", "c", "a"):
        cache.get(key, lambda: calls.append(key) or key)
    assert calls == ["a", "b", "c", "a"], "khoá trùng dùng lại bản dựng, cache có trần kích thước"


def test_flash_page_ships_slot_as_json_and_renders_first_page_only():
    """DOM chỉ có 40 thẻ đầu; cả khung nằm trong JSON cho JS lọc / xem thêm. Tên có `<` không phá thẻ script."""
    rows = [_row(100 + n, LIVE, price=9_000 + n) for n in range(45)] + [_row(200, LIVE, title="</script><b>x")]
    page = flash_html(_settings(), build_feed(rows, NOW), now=NOW)
    data = json.loads(page.split('id="flash-data">', 1)[1].split("</script>", 1)[0])
    assert _cards(page) == 40 and len(data["items"]) == 46 and data["remind"] is False
    assert "</script><b>" not in page and any(r[2] == "</script><b>x" for r in data["items"])
    first = data["items"][0]
    assert len(first) == 11 and first[5].startswith("https://s.shopee.vn/an_redir?") and first[6] == 0, \
        "JSON không chở giá / % / SL AddLiveTag; ô 6 là % hoàn (chưa tra = 0)"
    assert first[7:] == [0, 0, 1, ""], "giá ChoCode (PLAN-206) chưa soát thì để trống"
    # % giảm hiện đúng như AddLiveTag (trường `percent`, làm tròn); ngoài 1–99 thì không hiện.
    items = build_feed([_row(1, LIVE, percent=84.46), _row(2, LIVE, percent=102.6)], NOW).slots[0].items
    assert {i.item_id: i.percent for i in items} == {1: 84, 2: 0}
    assert "9.000đ" not in page


def test_start_links_round_trip_between_web_and_bot():
    """PLAN-206 mục 2: mã web ghép (cả mẫu cho JS) thì bot đọc ra đúng món."""
    bot = "https://t.me/zt_shopee_bot"
    code = lambda link: link.split("?start=", 1)[1]
    assert web_deal_url(f"/start {code(start_links.deal(bot, 274361717, 7545794832))}") == \
        "https://shopee.vn/product/274361717/7545794832"
    assert web_deal_url(f"/start {code(start_links.tiktok(bot, 1729384756102938))}") == \
        "https://shop.tiktok.com/view/product/1729384756102938"
    remind = code(start_links.remind(bot, 1796706000, 9, 23760124356))
    assert flash_remind.parse_start(f"/start {remind}") is not None
    js = start_links.templates(bot)["remind"].replace("{start}", "1796706000").replace("{shop}", "9") \
        .replace("{item}", "23760124356")
    assert code(js) == remind and start_source(f"/start {remind}") == "web" == start_source("/start web")
    assert start_links.deal("", 1, 2) == "" and start_links.templates("") == {}


def test_flash_shows_update_time_and_refreshes_every_10_minutes():
    """PLAN-206: lấy lại AddLiveTag 10 phút / lần (không tính lượt), trang ghi giờ cập nhật."""
    page = flash_html(_settings(), build_feed(ROWS, NOW), now=NOW)
    assert REFRESH == 600 and f"Cập nhật {NOW.astimezone(ICT):%H:%M %d/%m}" in page and "mỗi giờ" not in page


def test_missing_template_value_renders_empty_instead_of_500(tmp_path, monkeypatch, caplog):
    """Mẫu mới có chỗ trống mà mã đang chạy chưa điền (chờ restart): trang vẫn lên, chỗ đó để rỗng, có log."""
    (tmp_path / "x.html").write_text("<p>__ALPHA__|__BETA__</p>", encoding="utf-8")
    monkeypatch.setattr(site, "_DIR", tmp_path)
    assert site._page("x.html", ALPHA="1") == "<p>1|</p>" and "còn chỗ trống chưa điền: BETA" in caplog.text

"""PLAN-205: trang chủ săn deal đọc kho deal Cashbot (chỉ đọc)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest

from fastapi.testclient import TestClient

from cashback_bot.deals import CATEGORIES as CASHBOT_CATEGORIES
from cashback_bot.price_watch import PricePoint, PriceWatchError
from store_bot.api_server import create_app
from store_bot.config import Settings
from store_bot.db import StoreRepository
from store_bot.site import deals_html
from store_bot.site.chocode import ChoCodePrices, parse
from store_bot.site.deals import CATEGORIES, DealFeed, DealSource, PriceCheck, _deal, read_feed

NOW = datetime(2026, 12, 8, 5, 0, tzinfo=timezone.utc)
HOST = {"Host": "chondogiadung.id.vn"}


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _raw(item: int, cat: str = "nha", price: int = 55_400, usual: int = 85_400, seen: datetime = NOW, **extra) -> dict:
    return {"item_id": item, "shop_id": 609162831, "name": f"[MUA 2 TẶNG 1] Giá treo inox {item}", "cat": cat,
            "price": price, "usual": usual, "lowest_30d": True, "cashback": 2508, "rating": 4.7, "sold_30d": 1242,
            "first": _stamp(seen), "seen": _stamp(seen), "url": "https://s.shopee.vn/3LSzJjIEFB", **extra}


def _db(tmp_path, pool: dict, removed: list | None = None) -> str:
    path = str(tmp_path / "cashback.sqlite")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE bot_state (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT INTO bot_state VALUES ('deals_pool', ?)", (json.dumps(pool, ensure_ascii=False),))
    if removed is not None:
        conn.execute("INSERT INTO bot_state VALUES ('deals_removed', ?)", (json.dumps(removed),))
    conn.commit()
    conn.close()
    return path


def _settings(db_path: str) -> Settings:
    return Settings(bot_token="t", admin_ids=frozenset({1}), api_public_url="https://api.example.com",
                    deals_db_path=db_path, sepay_webhook_key="sepay-secret")


def _client(tmp_path, db_path: str) -> TestClient:
    repo = StoreRepository(str(tmp_path / "store.sqlite"))
    repo.migrate()
    source = DealSource(db_path, now=lambda: NOW)
    return TestClient(create_app(_settings(db_path), repo, telegram=None, deals=source))


def test_categories_match_cashbot():
    assert list(CATEGORIES) == list(CASHBOT_CATEGORIES)


def test_feed_filters_stale_removed_and_bad_rows(tmp_path):
    pool = {
        "1": _raw(1, price=50_000, usual=100_000),
        "2": _raw(2, price=90_000, usual=100_000),
        "3": _raw(3, seen=NOW - timedelta(hours=13)),           # cũ hơn 12 giờ
        "4": _raw(4),                                            # admin đã bỏ
        "5": _raw(5, cat="la"),                                  # danh mục lạ
        "6": {"item_id": "x"},                                   # hỏng
        "7": _raw(7, url="https://evil.example/x"),              # link lạ → link sạch Shopee
    }
    feed = read_feed(_db(tmp_path, pool, removed=[4]), NOW)
    assert [d.item_id for d in feed.deals] == [1, 7, 2]
    assert feed.deals[0].drop_percent == 50 and feed.deals[0].name == "Giá treo inox 1"
    assert feed.deals[0].buy_url == "https://s.shopee.vn/3LSzJjIEFB"
    assert feed.deals[1].buy_url == "https://shopee.vn/product/609162831/7"
    assert feed.updated == NOW


def test_missing_db_gives_empty_feed(tmp_path):
    feed = read_feed(str(tmp_path / "none.sqlite"), NOW)
    assert feed.deals == () and feed.updated is None


def test_source_caches_for_a_minute(tmp_path):
    path = _db(tmp_path, {"1": _raw(1)})
    ticks = iter([0.0, 30.0, 61.0])
    source = DealSource(path, clock=lambda: next(ticks), now=lambda: NOW)
    first = source.feed()
    conn = sqlite3.connect(path)
    conn.execute("UPDATE bot_state SET value = '{}' WHERE key = 'deals_pool'")
    conn.commit()
    conn.close()
    assert source.feed() is first
    assert source.feed().deals == ()


def test_home_renders_deals_with_two_buttons(tmp_path):
    client = _client(tmp_path, _db(tmp_path, {"1": _raw(1), "2": _raw(2, cat="dep")}))
    page = client.get("/", headers=HOST)
    assert page.status_code == 200 and page.headers["cache-control"] == "public, max-age=60"
    text = page.text
    assert text.count('class="deal"') == 2 and "55.400đ" in text and "85.400đ" in text and "-35%" in text
    assert "Đã bán 1.242/tháng" in text and "★ 4,7" in text and "Thấp nhất 30 ngày" in text
    assert 'href="https://s.shopee.vn/3LSzJjIEFB"' in text and "Mua có hoàn ~2.508đ" in text
    assert "Rẻ hơn thường ngày 30.000đ" in text
    assert "https://t.me/zt_shopee_bot?start=web" in text
    assert 'href="https://t.me/zt_shopee_bot?start=w_609162831_1"' in text
    assert "Cập nhật 12:00 08/12" in text and "[MUA 2" not in text
    assert 'id="nothing" hidden' in text
    assert "sepay-secret" not in text and "/webhooks/sepay" not in text and "api.example.com" not in text


def test_category_query_hides_other_cards(tmp_path):
    client = _client(tmp_path, _db(tmp_path, {"1": _raw(1), "2": _raw(2, cat="dep")}))
    text = client.get("/?cat=dep", headers=HOST).text
    assert 'data-cat="nha" data-drop="35" data-price="55400" data-cash="2508" data-name="Giá treo inox 1" hidden' in text
    assert 'data-cat="dep" data-drop="35" data-price="55400" data-cash="2508" data-name="Giá treo inox 2">' in text
    assert 'data-cat="dep" aria-current="true"' in text
    assert ' hidden><a class="pic"' not in client.get("/?cat=<script>", headers=HOST).text


def test_empty_pool_and_odd_names_are_safe(tmp_path):
    pool = {"1": _raw(1, name="__CARDS__ <b>Áo</b>")}
    client = _client(tmp_path, _db(tmp_path, pool))
    text = client.get("/", headers=HOST).text
    assert "__CARDS__ &lt;b&gt;Áo&lt;/b&gt;" in text and "<b>Áo</b>" not in text
    empty = deals_html(_settings("x"), read_feed(str(tmp_path / "none.sqlite"), NOW))
    assert 'id="nothing">' in empty and "Deal mới lên lúc 7:00 sáng" in empty


def test_ai_store_moved_and_api_hidden(tmp_path):
    client = _client(tmp_path, _db(tmp_path, {}))
    assert "AI Pass Store" in client.get("/ai-store", headers=HOST).text
    assert client.get("/api/products", headers=HOST).status_code == 404
    assert client.get("/deal/1", headers=HOST).status_code == 404


def test_images_only_from_shopee_cdn_and_used_for_share(tmp_path):
    pool = {
        "1": _raw(1, image="https://cf.shopee.vn/file/vn-11134207-abc", shop="EARVO TECH"),
        "2": _raw(2, image="https://evil.example/x.jpg"),
        "3": _raw(3, image='https://cf.shopee.vn/file/a"onerror="x'),
    }
    path = _db(tmp_path, pool)
    feed = read_feed(path, NOW)
    images = {d.item_id: d.image for d in feed.deals}
    assert images == {1: "https://cf.shopee.vn/file/vn-11134207-abc", 2: "", 3: ""}
    text = _client(tmp_path, path).get("/", headers=HOST).text
    assert 'src="https://cf.shopee.vn/file/vn-11134207-abc_tn"' in text and "evil.example" not in text
    assert '<meta property="og:image" content="https://cf.shopee.vn/file/vn-11134207-abc">' in text
    assert "· EARVO TECH" in text


def test_structured_data_is_valid_json_and_safe(tmp_path):
    pool = {"1": _raw(1, name="Áo </script><script>alert(1)</script>")}
    text = _client(tmp_path, _db(tmp_path, pool)).get("/", headers=HOST).text
    raw = text.split('<script type="application/ld+json">', 1)[1].split("</script>", 1)[0]
    data = json.loads(raw)
    assert data["@type"] == "ItemList" and data["itemListElement"][0]["item"]["offers"]["price"] == 55_400
    assert "<script>alert" not in text


def test_price_check_drops_risen_and_updates_fallen(tmp_path):
    """PLAN-205 §12: món shop kéo giá lên lại thì ẩn; giảm thêm thì hiện giá mới, hoàn theo tỉ lệ."""
    pool = {str(i): _raw(i, price=50_000, usual=80_000, cashback=4_000) for i in (1, 2, 3, 4)}
    calls = []

    def latest(deals):
        calls.append(sorted(d.item_id for d in deals))
        return {1: PricePoint(75_000, False, None),   # lên lại, không còn rẻ hơn 10%: ẩn
                2: PricePoint(40_000, False, None),   # giảm thêm: giá mới
                3: PricePoint(50_000, True, False)}   # hết suất: ẩn; món 4 chưa có giá: giữ

    tick = iter([0, 0, 10, 4000, 4000])
    check = PriceCheck(latest, clock=lambda: next(tick), background=False)
    feed = DealSource(_db(tmp_path, pool), now=lambda: NOW, check=check).feed()
    shown = {d.item_id: d for d in feed.deals}
    assert sorted(shown) == [2, 4] and calls == [[1, 2, 3, 4]]
    assert shown[2].price == 40_000 and shown[2].cashback == 3_200 and shown[4].price == 50_000
    assert feed.deals[0].item_id == 2  # sắp lại theo % giảm


def test_price_check_failure_keeps_feed(tmp_path):
    def broken(deals):
        raise PriceWatchError("http_500")

    pool = {"1": _raw(1)}
    feed = DealSource(_db(tmp_path, pool), now=lambda: NOW,
                      check=PriceCheck(broken, background=False)).feed()
    assert [d.item_id for d in feed.deals] == [1]


# Dòng thật ChoCode 08/12 (rút gọn): rèm 7545794832, AddLiveTag ghi 22.000đ còn Shopee bán 149.999đ.
CURTAIN = {"item_id": 7545794832, "shop_id": 274361717, "stock": 98719, "price": 4999900000, "price_vnd": 149999,
           "price_after_voucher": 49999, "is_sold_out": False,
           "item_card_display_price": {"price": 4999900000, "strikethrough_price": 24500000000,
                                       "applied_product_promo_price": 14999900000}}


def test_chocode_reads_selling_price_not_voucher_price():
    assert parse(CURTAIN) == (7545794832, PricePoint(149_999, False, True))
    assert parse({**CURTAIN, "price_vnd": None}) == (7545794832, PricePoint(149_999, False, True))
    assert parse({**CURTAIN, "is_sold_out": True})[1].in_stock is False
    assert parse({"item_id": "x"}) is None and parse("x") is None


def test_chocode_errors_raise_and_list_payload_parses():
    ok = mock.Mock(status_code=200, json=lambda: [CURTAIN])
    throttled = mock.Mock(status_code=429, json=lambda: {"detail": {"error": 90309999, "throttled": True}})
    with mock.patch("store_bot.site.chocode.requests.post", return_value=ok) as post:
        assert ChoCodePrices("k").latest([(274361717, 7545794832)]) == {7545794832: PricePoint(149_999, False, True)}
        assert post.call_args.kwargs["json"] == {"items": [[274361717, 7545794832]]}
    with mock.patch("store_bot.site.chocode.requests.post", return_value=throttled):
        with pytest.raises(PriceWatchError):
            ChoCodePrices("k").latest([(1, 2)])


def test_chocode_failure_falls_back_to_addlivetag(tmp_path):
    db = _db(tmp_path, {"7545794832": _raw(7545794832, price=22_000, usual=63_000)})
    with mock.patch("store_bot.site.chocode.ChoCodePrices.latest", side_effect=PriceWatchError("chocode_http_429")), \
            mock.patch("store_bot.site.deals.PriceHistoryClient.latest",
                       return_value={7545794832: PricePoint(22_000, False, None)}) as history:
        check = PriceCheck.from_keys("alt", "cc")
        check._background = False
        feed = DealSource(db, now=lambda: NOW, check=check).feed()
    assert history.called and [d.price for d in feed.deals] == [22_000]
    with mock.patch("store_bot.site.chocode.ChoCodePrices.latest",
                    return_value={7545794832: PricePoint(149_999, False, True)}):
        check = PriceCheck.from_keys("alt", "cc")
        check._background = False
        assert DealSource(db, now=lambda: NOW, check=check).feed().deals == ()


def test_price_check_runs_again_when_new_deals_arrive():
    calls = []
    clock = iter([0, 99, 400, 401, 500])
    check = PriceCheck(lambda deals: calls.append(len(deals)) or {}, clock=lambda: next(clock), background=False,
                       every=7200)
    first, second = (DealFeed(tuple(_deal(_raw(i)) for i in ids), NOW) for ids in ((1, 2), (1, 2, 3)))
    check.apply(first)    # lần đầu: soát
    check.apply(second)   # món mới nhưng mới 99 giây: chờ MIN_GAP
    check.apply(second)   # 400 giây: soát món mới
    check.apply(second)   # đã soát, chưa tới 2 giờ: thôi
    assert calls == [2, 3]

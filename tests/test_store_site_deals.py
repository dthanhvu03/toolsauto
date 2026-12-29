"""PLAN-205: trang chủ săn deal đọc kho deal Cashbot (chỉ đọc)."""

from __future__ import annotations

import re

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from cashback import deals as cashbot_deals
from cashback import upsell
from cashback.deals import CATEGORIES as CASHBOT_CATEGORIES
from store.api_server import create_app
from store.config import Settings
from store.db import StoreRepository
from store.site import deals_html
from store.site.deals import CATEGORIES, FRESH, DealSource, read_feed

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


def test_home_renders_deals_with_main_button_and_direct_line(tmp_path):
    client = _client(tmp_path, _db(tmp_path, {"1": _raw(1), "2": _raw(2, cat="dep")}))
    page = client.get("/", headers=HOST)
    assert page.status_code == 200 and page.headers["cache-control"] == "public, max-age=60"
    text = page.text
    assert text.count('<article class="card"') == 2 and "55.400đ" in text and "85.400đ" in text and "-35%" in text
    assert "Bán 1,2k/tháng" in text and "</svg><b>4,7</b><span>Đánh giá</span>" in text and "Thấp nhất 30 ngày" in text
    # Chủ bot 10/12/2026: nút chính «Mua ngay» mở link affiliate; dòng phụ mời mua qua bot, kèm số hoàn dự kiến.
    assert 'class="direct" href="https://s.shopee.vn/3LSzJjIEFB"' in text and "<span>Mua ngay, không hoàn</span>" in text
    assert 'class="btn main via-bot" href="https://t.me/zt_shopee_bot?start=w_609162831_1"' in text
    assert "<span>Mua qua bot</span><span>được hoàn ~2,5K</span>" in text and "</b> sau hoàn" not in text and "Mua có hoàn" not in text
    assert 'data-bot data-link="https://shopee.vn/product/609162831/1"' in text
    assert "https://t.me/zt_shopee_bot?start=web" in text
    assert 'href="https://t.me/zt_shopee_bot?start=w_609162831_1"' in text
    assert "Giá tham khảo · soát 12:00 08/12" in text and "[MUA 2" not in text
    assert 'id="nothing" hidden' in text
    assert "sepay-secret" not in text and "/webhooks/sepay" not in text and "api.example.com" not in text


def test_category_query_hides_other_cards(tmp_path):
    client = _client(tmp_path, _db(tmp_path, {"1": _raw(1), "2": _raw(2, cat="dep")}))
    text = client.get("/?cat=dep", headers=HOST).text
    assert re.search(r'data-cat="nha" data-drop="35" data-price="55400" data-cash="2508" data-sold="\d+" data-name="Giá treo inox 1" hidden', text)
    assert re.search(r'data-cat="dep" data-drop="35" data-price="55400" data-cash="2508" data-sold="\d+" data-name="Giá treo inox 2">', text)
    assert 'data-cat="dep" aria-current="true"' in text
    assert ' hidden><div class="pic"' not in client.get("/?cat=<script>", headers=HOST).text


def test_empty_pool_and_odd_names_are_safe(tmp_path):
    pool = {"1": _raw(1, name="__CARDS__ <b>Áo</b>")}
    client = _client(tmp_path, _db(tmp_path, pool))
    text = client.get("/", headers=HOST).text
    assert "__CARDS__ &lt;b&gt;Áo&lt;/b&gt;" in text and "<b>Áo</b>" not in text
    empty = deals_html(_settings("x"), read_feed(str(tmp_path / "none.sqlite"), NOW))
    assert 'id="nothing">' in empty and "Deal mới lên lúc 7:00 sáng" in empty


def test_ai_store_moved_and_api_hidden(tmp_path):
    client = _client(tmp_path, _db(tmp_path, {}))
    assert "Mua trong bot" in client.get("/ai-store", headers=HOST).text or "Shop đang cập nhật" in client.get("/ai-store", headers=HOST).text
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
    assert 'title="EARVO TECH"' in text


def test_structured_data_is_valid_json_and_safe(tmp_path):
    pool = {"1": _raw(1, name="Áo </script><script>alert(1)</script>", image="https://cf.shopee.vn/file/vn-11134207-abc"),
            "2": _raw(2, image="")}
    text = _client(tmp_path, _db(tmp_path, pool)).get("/", headers=HOST).text
    raw = text.split('<script type="application/ld+json">', 1)[1].split("</script>", 1)[0]
    data = json.loads(raw)
    assert data["@type"] == "ItemList" and data["itemListElement"][0]["item"]["offers"]["price"] == 55_400
    assert [i["item"]["image"] for i in data["itemListElement"]] == ["https://cf.shopee.vn/file/vn-11134207-abc"], "không ảnh thì không khai Product"
    assert "<script>alert" not in text


def test_web_follows_bot_order_and_admin_rank_switch(tmp_path):
    """PLAN-206 mục 3: web xếp đúng như bot (tổng tiết kiệm), admin tắt thì cả hai theo rẻ nhất."""
    pool = {"1": _raw(1, price=60_000, usual=100_000, cashback=30_000),   # giảm 40% + hoàn lớn: tiết kiệm nhất
            "2": _raw(2, price=50_000, usual=100_000, cashback=0)}        # giảm 50%: rẻ nhất so với thường
    path = _db(tmp_path, pool)
    assert [d.item_id for d in read_feed(path, NOW).deals] == [1, 2]
    assert [d["item_id"] for d in cashbot_deals.visible(pool, set(), NOW, FRESH, True)] == [1, 2]
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO bot_state VALUES (?, '0')", (upsell.SAVING_RANK_KEY,))
    conn.commit()
    conn.close()
    assert [d.item_id for d in read_feed(path, NOW).deals] == [2, 1]


def test_cards_show_reference_price_with_check_time(tmp_path):
    """PLAN-206: giá là giá tham khảo, kèm giờ bot soát với Shopee (chưa soát thì giờ quét)."""
    checked = NOW + timedelta(minutes=15)
    pool = {"1": _raw(1, checked=_stamp(checked)), "2": _raw(2)}
    feed = read_feed(_db(tmp_path, pool), NOW + timedelta(minutes=20))
    page = deals_html(_settings(""), feed)
    assert feed.updated == checked and "Giá tham khảo · soát 12:15" in page
    assert page.count('</svg>Giá tham khảo 12:15</p>') == 1
    assert page.count('</svg>Giá tham khảo 12:00</p>') == 1

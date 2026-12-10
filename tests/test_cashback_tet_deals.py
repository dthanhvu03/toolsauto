"""Ý 5–6 mùa Tết (chủ bot 10/12/2026): danh mục «Sắm Tết» theo mùa và món đang đội giá. Không gọi mạng."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from cashback_bot import deals
from cashback_bot.price_watch import PriceStats
from store_bot.config import Settings
from store_bot.site import deals_html
from store_bot.site.deals import read_feed

IN_SEASON = datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc)
OFF_SEASON = datetime(2026, 10, 1, 3, 0, tzinfo=timezone.utc)


def _product(item: int, sold: int = 500, rating: float = 4.8) -> dict:
    return {"itemId": item, "shopId": 77, "productName": f"Hộp quà Tết {item}", "rating": rating, "sold30d": sold,
            "imageUrl": "https://down-vn.img.susercontent.com/file/abc"}


def _stat(price: int, usual: int = 100_000, in_stock: bool | None = True) -> PriceStats:
    return PriceStats(price, usual, 90_000, False, in_stock, "2026-12-10")


def test_tet_category_only_in_season():
    seasonal = ["tet", "tetnu", "tetnam"]
    assert deals.active_categories(IN_SEASON)[-3:] == seasonal  # cuối danh sách: số menu Zalo cũ không đổi
    assert len(deals.active_categories(OFF_SEASON)) == 10 and not set(seasonal) & set(deals.active_categories(OFF_SEASON))
    assert not set(seasonal) & set(deals.active_categories(datetime(2027, 2, 6, 3, tzinfo=timezone.utc)))  # mùng 1


def test_pricey_keeps_only_dear_bestsellers():
    products = [_product(1), _product(2), _product(3, sold=50), _product(4, rating=4.0), _product(5), _product(6),
                _product(7)]
    stats = {1: _stat(125_000), 2: _stat(105_000), 3: _stat(150_000), 4: _stat(150_000), 5: _stat(150_000, in_stock=False),
             6: _stat(400_000), 7: _stat(110_000)}
    found = deals.pricey(products, stats, "tet")
    assert [r["item_id"] for r in found] == [1, 7]  # 2: +5%; 3: bán ít; 4: đánh giá thấp; 5: hết hàng; 6: +300%
    assert found[0]["usual"] == 100_000 and found[0]["cat"] == "tet" and found[0]["image"].startswith("https://")


def test_merge_pricey_drops_rescanned_and_old():
    now = IN_SEASON
    old = {"1": {"item_id": 1, "sold_30d": 900, "seen": deals._stamp(now - timedelta(hours=1))},
           "2": {"item_id": 2, "sold_30d": 800, "seen": deals._stamp(now - timedelta(hours=1))},
           "3": {"item_id": 3, "sold_30d": 700, "seen": deals._stamp(now - timedelta(hours=5))}}
    merged = deals.merge_pricey(old, [{"item_id": 4, "sold_30d": 100}], {2, 4}, now)
    assert list(merged) == ["1", "4"]  # 2 quét lại mà hết đắt, 3 quá FRESH
    assert merged["4"]["seen"] == deals._stamp(now)


def _db(tmp_path, pricey: dict, removed: list | None = None) -> str:
    path = str(tmp_path / "cashback.sqlite")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE bot_state (key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("INSERT INTO bot_state VALUES ('deals_pool', '{}')")
    conn.execute("INSERT INTO bot_state VALUES (?, ?)", (deals.PRICEY_KEY, json.dumps(pricey, ensure_ascii=False)))
    if removed:
        conn.execute("INSERT INTO bot_state VALUES ('deals_removed', ?)", (json.dumps(removed),))
    conn.commit()
    conn.close()
    return path


def test_site_shows_pricey_strip(tmp_path):
    seen = deals._stamp(IN_SEASON - timedelta(hours=1))
    row = {"item_id": 11, "shop_id": 77, "name": "[HOT] Giỏ quà Tết", "cat": "tet", "price": 260_000,
           "usual": 200_000, "sold_30d": 900, "seen": seen, "image": ""}
    stale = {**row, "item_id": 12, "seen": deals._stamp(IN_SEASON - timedelta(hours=20))}
    gone = {**row, "item_id": 13}
    feed = read_feed(_db(tmp_path, {"11": row, "12": stale, "13": gone}, removed=[13]), IN_SEASON)
    assert [p.item_id for p in feed.pricey] == [11] and feed.pricey[0].up_percent == 30
    settings = Settings(bot_token="t", admin_ids=frozenset({1}), cashbot_username="san_hoan_bot")
    page = deals_html(settings, feed, now=IN_SEASON)
    assert "Đang đội giá, khoan mua" in page and "+30%" in page and "thường ngày 200.000đ" in page
    assert "https://t.me/san_hoan_bot?start=w_77_11" in page and "Báo khi giảm giá" in page
    assert "Giỏ quà Tết" in page and "[HOT]" not in page


def test_site_hides_empty_seasonal_chip(tmp_path):
    settings = Settings(bot_token="t", admin_ids=frozenset({1}))
    page = deals_html(settings, read_feed(_db(tmp_path, {}), OFF_SEASON), now=OFF_SEASON)
    assert 'data-cat="tet' not in page and "Đang đội giá" not in page


def test_site_puts_seasonal_chips_with_items_first(tmp_path):
    row = {"item_id": 21, "shop_id": 77, "name": "Áo dài cách tân", "cat": "tetnu", "price": 199_000, "usual": 260_000,
           "lowest_30d": True, "cashback": 5000, "rating": 4.9, "sold_30d": 800, "seen": deals._stamp(IN_SEASON),
           "first": deals._stamp(IN_SEASON), "url": "https://s.shopee.vn/abc"}
    path = _db(tmp_path, {})
    conn = sqlite3.connect(path)
    conn.execute("UPDATE bot_state SET value = ? WHERE key = 'deals_pool'", (json.dumps({"21": row}, ensure_ascii=False),))
    conn.commit()
    conn.close()
    page = deals_html(Settings(bot_token="t", admin_ids=frozenset({1})), read_feed(path, IN_SEASON), now=IN_SEASON)
    chips = page.split('<nav class="chips"', 1)[1].split("</nav>", 1)[0]
    assert chips.index('data-cat="tetnu"') < chips.index('data-cat="nu"') and "Đồ Tết nữ<small>1</small>" in chips
    assert 'data-cat="tetnam"' not in chips and 'data-cat="tet"' not in chips

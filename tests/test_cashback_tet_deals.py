"""Ý 5–6 mùa Tết (chủ bot 10/12/2026): danh mục «Sắm Tết» theo mùa và món đang đội giá. Không gọi mạng."""

from __future__ import annotations

import json
import re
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
    seasonal = ["tet", "tetnu", "tetnam", "tetdc"]
    assert deals.active_categories(IN_SEASON)[-4:] == seasonal  # cuối danh sách: số menu Zalo cũ không đổi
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
    # PLAN-224: trang chủ gộp các danh mục Tết thành một «Sắm Tết»; link cũ ?cat=tetnu mở đúng nhóm này.
    assert chips.index('data-cat="tet"') < chips.index('data-cat="nu"') and "Sắm Tết<small>1</small>" in chips
    assert 'data-cat="tetnu"' not in chips and 'data-cat="tetnam"' not in chips
    old = deals_html(Settings(bot_token="t", admin_ids=frozenset({1})), read_feed(path, IN_SEASON), "tetnu", now=IN_SEASON)
    assert 'data-cat="tet" aria-current="true"' in old and re.search(r'<article class="card" id="d21"[^>]*data-cat="tet"[^>]*(?<! hidden)>', old)


# --- Tăng món Tết và Góc sắm Tết /tet (chủ bot 10/12/2026) --------------------------------------------------------------


def test_seasonal_keywords_split_in_halves():
    even, odd = IN_SEASON.replace(hour=1), IN_SEASON.replace(hour=2)  # 8:00 và 9:00 giờ VN
    for key in deals.SEASONAL:
        words = deals.CATEGORIES[key][1]
        assert len(words) == 16 and len(set(words)) == 16
        assert deals.category_keywords(key, even) + deals.category_keywords(key, odd) == words
        assert len(deals.category_keywords(key, even)) == 8
    assert deals.category_keywords("nu", even) == deals.CATEGORIES["nu"][1][:5]  # danh mục quanh năm như cũ


def test_seasonal_pick_accepts_fewer_sales_but_still_cheaper():
    products = [_product(1, sold=40), _product(2, sold=40)]
    stats = {1: _stat(85_000), 2: _stat(95_000)}
    assert deals.pick(products, stats) == []  # quanh năm: cần bán ≥ 100
    assert [d["item_id"] for d in deals.pick(products, stats, deals.SEASONAL_MIN_SOLD)] == [1]  # 2 chỉ rẻ hơn 5%


def test_showcase_keeps_good_items_at_any_price():
    products = {i: _product(i) for i in range(1, 8)}
    products[3] = _product(3, sold=10)
    products[4] = _product(4, rating=4.2)
    products[6] = {**_product(6), "imageUrl": "http://evil.example/x.jpg"}
    stats = {1: _stat(100_000), 2: _stat(130_000), 3: _stat(80_000), 4: _stat(80_000), 5: _stat(80_000, in_stock=False),
             6: _stat(80_000), 7: _stat(70_000)}
    found = deals.showcase(products, stats, "tet", {1: "hộp quà tết", 7: "quà tết"})
    assert [r["item_id"] for r in found] == [1, 2, 7]  # giá nào cũng được; bỏ bán ít, sao thấp, hết hàng, ảnh lạ
    assert found[0]["kw"] == "hộp quà tết" and found[1]["kw"] == "" and found[2]["lowest_30d"] is True


def test_merge_showcase_expires_and_caps_per_category(monkeypatch):
    monkeypatch.setattr(deals, "SHOWCASE_PER_CAT", 2)
    now = IN_SEASON
    old = {"1": {"item_id": 1, "cat": "tet", "sold_30d": 50, "seen": deals._stamp(now - timedelta(hours=25))},
           "2": {"item_id": 2, "cat": "tet", "sold_30d": 60, "seen": deals._stamp(now - timedelta(hours=27))}}
    found = [{"item_id": 3, "cat": "tet", "sold_30d": 900}, {"item_id": 4, "cat": "tet", "sold_30d": 10},
             {"item_id": 5, "cat": "tetnu", "sold_30d": 5}]
    merged = deals.merge_showcase(old, found, now)
    assert set(merged) == {"3", "1", "5"}  # 2 quá 26 giờ; «tet» giữ 2 món bán chạy nhất
    assert merged["3"]["seen"] == deals._stamp(now)


def _shelf_db(tmp_path, rows: dict, removed: list | None = None) -> str:
    path = _db(tmp_path, {}, removed)
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO bot_state VALUES (?, ?)", (deals.SHOWCASE_KEY, json.dumps(rows, ensure_ascii=False)))
    conn.commit()
    conn.close()
    return path


def _shelf_row(item: int, **extra) -> dict:
    return {"item_id": item, "shop_id": 77, "name": f"[SALE] Hộp quà Tết {item}", "cat": "tet", "price": 250_000,
            "usual": 250_000, "lowest_30d": False, "rating": 4.8, "sold_30d": 500, "kw": "hộp quà tết",
            "image": "https://down-vn.img.susercontent.com/file/abc", "shop": "Shop A",
            "seen": deals._stamp(IN_SEASON - timedelta(hours=1)), **extra}


def test_tet_page_shows_shelf_without_discount(tmp_path):
    from store_bot.site import tet_html
    rows = {"1": _shelf_row(1), "2": _shelf_row(2, price=200_000, lowest_30d=True, sold_30d=900),
            "3": _shelf_row(3, price=300_000, cat="tetnam", kw="áo dài nam", name="Áo dài nam gấm 3"),
            "4": _shelf_row(4, seen=deals._stamp(IN_SEASON - timedelta(hours=30))), "5": _shelf_row(5)}
    feed = read_feed(_shelf_db(tmp_path, rows, removed=[5]), IN_SEASON)
    assert [i.item_id for i in feed.shelf] == [2, 1, 3]  # 4 quá cũ, 5 admin đã bỏ; bán chạy trước
    settings = Settings(bot_token="t", admin_ids=frozenset({1}), cashbot_username="san_hoan_bot",
                        affiliate_id="17315920094")
    page = tet_html(settings, feed, now=IN_SEASON)
    assert "Góc sắm Tết Đinh Mùi" in page and "[SALE]" not in page and "Hộp quà Tết 1" in page
    assert "https://t.me/san_hoan_bot?start=w_77_1" in page and "sub_id=WEBSAMTT" in page
    card2 = page.split('id="t2"', 1)[1].split("</article>", 1)[0]
    assert ">-20%<" in card2 and "Thấp nhất 30 ngày" in card2 and "<s>250.000đ</s>" in card2
    card1 = page.split('id="t1"', 1)[1].split("</article>", 1)[0]
    assert "<s>" not in card1 and 'class="off"' not in card1  # không giảm giá vẫn được trưng bày
    card3 = page.split('id="t3"', 1)[1].split("</article>", 1)[0]
    assert "Đang cao hơn 20%" in card3 and "Áo dài nam" in card3
    chips = page.split('<nav class="chips"', 1)[1].split("</nav>", 1)[0]
    assert "Sắm Tết<small>2</small>" in chips and "Đồ Tết nữ<small>0</small>" in chips
    assert 'data-kw="Hộp quà tết"' in page and "__" not in page.replace("__proto__", "")
    assert 'href="/tet" aria-current="page"' in page  # mục Sắm Tết trên thanh điều hướng trong mùa


def test_tet_page_off_season_is_empty_and_hidden_from_nav(tmp_path):
    from store_bot.site import tet_html
    feed = read_feed(_shelf_db(tmp_path, {"1": _shelf_row(1, seen=deals._stamp(OFF_SEASON))}), OFF_SEASON)
    settings = Settings(bot_token="t", admin_ids=frozenset({1}))
    page = tet_html(settings, feed, now=OFF_SEASON)
    assert 'id="t1"' not in page and "mở lại khoảng 75 ngày trước Tết" in page
    assert 'id="nothing">' in page
    home = deals_html(settings, feed, now=OFF_SEASON)
    assert 'href="/tet"' not in home
    assert 'href="/tet"' in deals_html(settings, feed, now=IN_SEASON)  # trong mùa: thanh điều hướng và lịch sale


def test_merge_showcase_shares_slots_between_corners(monkeypatch):
    monkeypatch.setattr(deals, "SHOWCASE_PER_CAT", 4)
    found = [{"item_id": i, "cat": "tet", "kw": "nước lau sàn", "sold_30d": 9000 - i} for i in range(1, 6)]
    found += [{"item_id": 10, "cat": "tet", "kw": "mứt tết", "sold_30d": 40},
              {"item_id": 11, "cat": "tet", "kw": "hộp quà tết", "sold_30d": 60}]
    merged = deals.merge_showcase({}, found, IN_SEASON)
    assert set(merged) == {"1", "2", "10", "11"}  # mỗi góc có chỗ, không để món bán quanh năm chiếm hết


def test_tet_page_mixes_corners_first(tmp_path):
    from store_bot.site import tet_html
    rows = {str(i): _shelf_row(i, kw="nước lau sàn", name=f"Nước lau sàn {i}", sold_30d=9000 - i) for i in range(1, 4)}
    rows["9"] = _shelf_row(9, kw="mứt tết", name="Mứt Tết hạt sen", sold_30d=40)
    page = tet_html(Settings(bot_token="t", admin_ids=frozenset({1})), read_feed(_shelf_db(tmp_path, rows), IN_SEASON),
                    now=IN_SEASON)
    order = [int(x.split('"')[0]) for x in page.split('<article class="card" id="t')[1:]]
    assert order == [1, 9, 2, 3] and '<option value="mix">Nổi bật</option>' in page


def test_build_puts_all_womens_and_mens_items_on_tet_shelf_in_season():
    from unittest.mock import MagicMock

    class Market:
        def top(self, keyword, limit=30):
            return [{**_product(1), "productName": f"{keyword} 1"}] if keyword in deals.CATEGORIES["nu"][1] else []

    class History:
        def stats(self, item_ids, days=30):
            return {i: _stat(100_000) for i in item_ids}  # giá như thường ngày: không phải deal, vẫn được trưng bày

    for now, expected in ((IN_SEASON, ["tetnu"]), (OFF_SEASON, [])):
        shelf: list[dict] = []
        deals.build(MagicMock(), MagicMock(), Market(), History(), now, pause=lambda _s: None, shelf=shelf)
        assert [r["cat"] for r in shelf] == expected
    assert shelf == [] and "tetdc" in deals.SEASONAL and len(deals.CATEGORIES["tetdc"][1]) == 16


def test_off_topic_search_results_left_out():
    """Rà web 10/12/2026: tìm «nồi luộc bánh chưng» ra bánh kẹo, «áo dài trơn nữ» ra áo thun dài tay → bỏ."""
    assert not deals.on_topic("Bánh Tráng Bò Tỏi Chua Cay DuyBest", "nồi luộc bánh chưng")
    assert not deals.on_topic("Áo Thun Giữ Nhiệt Nữ Dài Tay JUSTDUN", "áo dài trơn nữ")
    assert not deals.on_topic("Máy Xay Tỏi Ớt Cầm Tay 3 Cánh", "cành đào giả")
    assert deals.on_topic("Nồi nấu bánh chưng inox 100 lít", "nồi luộc bánh chưng")
    assert deals.on_topic("Combo 60 Bao Li Xi Vuong Tet", "bao lì xì")  # người bán viết không dấu
    assert deals.on_topic("Áo Dài Lụa Trơn Cách Tân", "áo dài trơn nữ") and deals.on_topic("bất kỳ", "")
    products = {1: {**_product(1), "productName": "Nồi luộc bánh chưng 50L"}, 2: _product(2)}
    stats = {1: _stat(100_000), 2: _stat(100_000)}
    found = deals.showcase(products, stats, "tetdc", {1: "nồi luộc bánh chưng", 2: "nồi luộc bánh chưng"})
    assert [r["item_id"] for r in found] == [1]


def test_site_drops_off_topic_shelf_rows_saved_before_filter(tmp_path):
    rows = {"1": _shelf_row(1), "2": _shelf_row(2, kw="nồi luộc bánh chưng", name="Bánh Karo Richy chà bông")}
    feed = read_feed(_shelf_db(tmp_path, rows), IN_SEASON)
    assert [i.item_id for i in feed.shelf] == [1]


def test_visible_hides_off_topic_seasonal_deals_saved_before_filter():
    now = IN_SEASON
    row = {"seen": deals._stamp(now), "usual": 120_000, "price": 90_000, "rating": 4.8, "sold_30d": 500, "cashback": 3000}
    pool = {"1": {**row, "item_id": 1, "cat": "tetdc", "name": "Combo 4 bịch bánh Karo Richy chà bông"},
            "2": {**row, "item_id": 2, "cat": "tetdc", "name": "Nồi luộc bánh chưng inox 50L"},
            "3": {**row, "item_id": 3, "cat": "nha", "name": "Combo bánh Karo"}}  # danh mục quanh năm: không xét
    shown = deals.visible(pool, set(), now, timedelta(hours=26), False)
    assert sorted(d["item_id"] for d in shown) == [2, 3]



def test_build_collects_top_rated_items_of_every_year_round_category():
    """PLAN-241: món ngành quanh năm ≥ TOP_MIN_RATING, bán ≥ TOP_MIN_SOLD, giá nào cũng được → kho TOP_KEY (không gọi thêm API)."""
    from unittest.mock import MagicMock

    class Market:
        def top(self, keyword, limit=30):
            if keyword == deals.CATEGORIES["be"][1][0]:
                return [{**_product(1, sold=500, rating=4.9), "productName": f"{keyword} loại 1"},
                        {**_product(2, sold=500, rating=4.7), "productName": f"{keyword} loại 2"},
                        {**_product(3, sold=50, rating=4.9), "productName": f"{keyword} loại 3"}]
            return []

    class History:
        def stats(self, item_ids, days=30):
            return {i: _stat(100_000) for i in item_ids}  # giá như thường ngày: không phải deal

    top: list[dict] = []
    found = deals.build(MagicMock(), MagicMock(), Market(), History(), OFF_SEASON, pause=lambda _s: None, top=top)
    assert [(r["item_id"], r["cat"]) for r in top] == [(1, "be")]  # 2: 4,7★; 3: bán ít
    assert found["be"] == [] and top[0]["kw"] == deals.CATEGORIES["be"][1][0]
    shelf: list[dict] = []
    top.clear()
    deals.build(MagicMock(), MagicMock(), Market(), History(), IN_SEASON, pause=lambda _s: None, shelf=shelf, top=top)
    assert [r["cat"] for r in top] == ["be"] and all(r["cat"] in deals.SEASONAL for r in shelf)


def test_merge_top_rated_uses_its_own_cap():
    found = [{"item_id": i, "cat": "be", "kw": "bỉm", "sold_30d": 1000 - i} for i in range(1, 6)]
    merged = deals.merge_showcase({}, found, OFF_SEASON, per_cat=3, keep_for=deals.TOP_KEEP)
    assert set(merged) == {"1", "2", "3"}
    assert deals.TOP_PER_CAT == 150 and deals.TOP_MIN_RATING == 4.8 and deals.TOP_MIN_SOLD == deals.MIN_SOLD

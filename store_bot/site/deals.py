"""Kho deal cho trang chủ (PLAN-205): chỉ đọc kho Cashbot đã quét từ AddLiveTag.

Web không gọi Shopee, và không ghi gì vào DB Cashbot. Nguồn là `bot_state.deals_pool`, do
`cashback_bot/deals.py` cập nhật mỗi giờ từ 7:00 đến 21:00 giờ VN. Món được hiện: thấy lại trong 12 giờ (như 🔥 Deal
hôm nay), admin chưa bỏ (`deals_removed`), danh mục hợp lệ. Không đọc được DB thì trả kho rỗng, không làm hỏng trang.

Giá trong kho đã được Cashbot soát bằng giá Shopee hiện tại ở mỗi lượt quét (PLAN-206, `cashback_bot.deals.verify_prices`),
nên web và tin 🔥 Deal hiện cùng một giá.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from cashback_bot import deals as cashbot_deals
from cashback_bot import gu_scan, upsell
from cashback_bot.deals import shopee_image
from cashback_bot.messages import PROMO_TAG

logger = logging.getLogger("store_bot")

ICT = timezone(timedelta(hours=7))
FRESH = cashbot_deals.FEED_FRESH  # như 🔥 Deal hôm nay của bot
CACHE_SECONDS = 60
# Danh mục lấy từ bot (cùng khoá, cùng thứ tự); web chỉ rút gọn hai nhãn dài cho vừa hàng chip.
SHORT_LABELS = {"dien": "📱 Điện tử", "anvat": "🍪 Bách hoá"}
CATEGORIES = {key: SHORT_LABELS.get(key, label) for key, (label, _words) in cashbot_deals.CATEGORIES.items()}
_LINK_HOSTS = {"s.shopee.vn", "shopee.vn"}


@dataclass(frozen=True)
class SiteDeal:
    item_id: int
    shop_id: int
    name: str
    cat: str
    price: int
    usual: int
    lowest_30d: bool
    cashback: int
    rating: float
    sold_30d: int
    buy_url: str
    seen: datetime
    image: str = ""
    shop: str = ""
    checked: datetime | None = None  # lần bot soát giá với Shopee (PLAN-206): «giá tham khảo lúc …»

    @property
    def drop_percent(self) -> int:
        return round((self.usual - self.price) * 100 / self.usual) if self.usual > 0 else 0

    @property
    def thumb(self) -> str:
        """Ảnh nhỏ cho thẻ: CDN Shopee trả bản ~300px khi thêm `_tn`."""
        return self.image + "_tn" if re.search(r"/file/[\w-]+$", self.image) else self.image

    @property
    def product_url(self) -> str:
        """Link sạch của món: khách chép để dán vào Cashbot."""
        return f"https://shopee.vn/product/{self.shop_id}/{self.item_id}"


@dataclass(frozen=True)
class PriceyItem:
    """Món bán chạy đang đắt hơn thường ngày (`bot_state.deals_pricey`, ý 6 ngày 10/12/2026): web khuyên khoan mua."""
    item_id: int
    shop_id: int
    name: str
    cat: str
    price: int
    usual: int
    sold_30d: int
    image: str = ""

    @property
    def up_percent(self) -> int:
        return round((self.price - self.usual) * 100 / self.usual) if self.usual > 0 else 0

    @property
    def thumb(self) -> str:
        return self.image + "_tn" if re.search(r"/file/[\w-]+$", self.image) else self.image

    @property
    def product_url(self) -> str:
        return f"https://shopee.vn/product/{self.shop_id}/{self.item_id}"


@dataclass(frozen=True)
class ShelfItem:
    """Món trưng bày Tết (`bot_state.deals_tet_showcase`, trang /tet): đánh giá tốt, bán chạy, không cần đang giảm giá."""
    item_id: int
    shop_id: int
    name: str
    cat: str
    price: int
    usual: int
    lowest_30d: bool
    rating: float
    sold_30d: int
    kw: str
    image: str
    shop: str
    seen: datetime

    @property
    def change_percent(self) -> int:
        """Giá hôm nay so với thường ngày: âm là đang rẻ hơn, dương là đang đội giá."""
        return round((self.price - self.usual) * 100 / self.usual) if self.usual > 0 else 0

    @property
    def thumb(self) -> str:
        return self.image + "_tn" if re.search(r"/file/[\w-]+$", self.image) else self.image

    @property
    def product_url(self) -> str:
        return f"https://shopee.vn/product/{self.shop_id}/{self.item_id}"


@dataclass(frozen=True)
class DealFeed:
    deals: tuple[SiteDeal, ...]
    updated: datetime | None
    pricey: tuple[PriceyItem, ...] = ()
    shelf: tuple[ShelfItem, ...] = ()
    top: tuple[ShelfItem, ...] = ()  # PLAN-241: món đánh giá cao các ngành quanh năm (`bot_state.deals_top_rated`)
    gus: dict[str, tuple[ShelfItem, ...]] = field(default_factory=dict)  # PLAN-246: món theo gu (`bot_state.deals_gu`)


EMPTY = DealFeed((), None)


def clean_name(name: str) -> str:
    return " ".join(PROMO_TAG.sub("", name).split()) or " ".join(name.split())


def _stamp(raw: object) -> datetime | None:
    try:
        return datetime.strptime(str(raw), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _buy_url(raw: object, fallback: str) -> str:
    """Chỉ nhận link https của Shopee; còn lại dùng link sạch của món."""
    url = str(raw or "")
    parts = urlsplit(url)
    return url if parts.scheme == "https" and (parts.hostname or "") in _LINK_HOSTS else fallback


def _deal(raw: dict) -> SiteDeal | None:
    try:
        item_id, shop_id = int(raw["item_id"]), int(raw["shop_id"])
        price, usual = int(raw["price"]), int(raw["usual"])
        cashback, sold = int(raw.get("cashback") or 0), int(raw.get("sold_30d") or 0)
        rating = float(raw.get("rating") or 0)
    except (KeyError, TypeError, ValueError):
        return None
    seen = _stamp(raw.get("seen"))
    name = clean_name(str(raw.get("name") or ""))
    cat = str(raw.get("cat") or "")
    if seen is None or not name or cat not in CATEGORIES or price <= 0 or usual < price:
        return None
    deal = SiteDeal(item_id, shop_id, name, cat, price, usual, bool(raw.get("lowest_30d")), max(cashback, 0),
                    rating, sold, "", seen, shopee_image(raw.get("image")), str(raw.get("shop") or "")[:80],
                    _stamp(raw.get("checked")) if raw.get("checked") else None)
    return replace(deal, buy_url=_buy_url(raw.get("url"), deal.product_url))


def _pricey(raw: dict) -> PriceyItem | None:
    try:
        item = PriceyItem(int(raw["item_id"]), int(raw["shop_id"]), clean_name(str(raw.get("name") or "")),
                          str(raw.get("cat") or ""), int(raw["price"]), int(raw["usual"]), int(raw.get("sold_30d") or 0),
                          shopee_image(raw.get("image")))
    except (KeyError, TypeError, ValueError):
        return None
    return item if item.name and item.cat in CATEGORIES and item.price > item.usual > 0 else None


def _shelf_item(raw: dict, topic: bool = True) -> ShelfItem | None:
    """Một món trưng bày (Tết hoặc đánh giá cao): đủ tên, giá, ảnh, lúc thấy, đúng từ khoá tìm ra món."""
    try:
        item = ShelfItem(int(raw["item_id"]), int(raw["shop_id"]), clean_name(str(raw.get("name") or "")),
                         str(raw.get("cat") or ""), int(raw["price"]), int(raw.get("usual") or 0),
                         bool(raw.get("lowest_30d")), float(raw.get("rating") or 0), int(raw.get("sold_30d") or 0),
                         str(raw.get("kw") or "")[:60], shopee_image(raw.get("image")), str(raw.get("shop") or "")[:80],
                         _stamp(raw.get("seen")))
    except (KeyError, TypeError, ValueError):
        return None
    ok = item.name and item.price > 0 and item.image and item.seen
    # Món lạc đề lưu từ trước khi bot lọc (on_topic) thì web bỏ luôn, không chờ hết hạn SHOWCASE_KEEP.
    return item if ok and (not topic or cashbot_deals.on_topic(item.name, item.kw)) else None


def _shelf(raw: dict) -> ShelfItem | None:
    item = _shelf_item(raw)
    return item if item and item.cat in cashbot_deals.SEASONAL else None


def _top(raw: dict) -> ShelfItem | None:
    """Món đánh giá cao (PLAN-241): cùng dạng trưng bày Tết, ngành quanh năm, đúng mức lọc của bot."""
    item = _shelf_item(raw)
    if item is None or item.cat not in CATEGORIES or item.cat in cashbot_deals.SEASONAL:
        return None
    return item if item.rating >= cashbot_deals.TOP_MIN_RATING and item.sold_30d >= cashbot_deals.TOP_MIN_SOLD else None


def _state(conn: sqlite3.Connection, key: str, default):
    row = conn.execute("SELECT value FROM bot_state WHERE key = ?", (key,)).fetchone()
    try:
        value = json.loads(row[0]) if row and row[0] else default
    except ValueError:
        return default
    return value if isinstance(value, type(default)) else default


def read_feed(db_path: str, now: datetime) -> DealFeed:
    """Món còn hiện theo đúng luật của bot (`cashback_bot.deals.visible`, PLAN-206 mục 3): cùng lọc, cùng thứ tự."""
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error as exc:
        logger.warning("[Site] không mở được kho deal: %s", exc)
        return EMPTY
    try:
        pool = _state(conn, cashbot_deals.POOL_KEY, {})
        removed = {int(i) for i in _state(conn, cashbot_deals.REMOVED_KEY, []) if str(i).isdigit()}
        row = conn.execute("SELECT value FROM bot_state WHERE key = ?", (upsell.SAVING_RANK_KEY,)).fetchone()
        dear = _state(conn, cashbot_deals.PRICEY_KEY, {})
        shelf_rows = _state(conn, cashbot_deals.SHOWCASE_KEY, {})
        top_rows = _state(conn, cashbot_deals.TOP_KEY, {})
        gu_rows = _state(conn, cashbot_deals.GU_KEY, {})
    except sqlite3.Error as exc:
        logger.warning("[Site] không đọc được kho deal: %s", exc)
        return EMPTY
    finally:
        conn.close()
    rows = cashbot_deals.visible(pool, removed, now, FRESH, by_saving=not row or row[0] != "0")
    deals = [d for d in map(_deal, rows) if d]
    # Món đắt: thấy trong FRESH như deal (bot chỉ quét 7:00–21:00), admin chưa bỏ, bán chạy trước.
    since = (now - FRESH).strftime("%Y-%m-%dT%H:%M:%SZ")
    fresh = [r for r in dear.values() if isinstance(r, dict) and str(r.get("seen") or "") >= since]
    pricey = sorted((p for p in map(_pricey, fresh) if p and p.item_id not in removed), key=lambda p: -p.sold_30d)
    # Trưng bày Tết: thấy trong SHOWCASE_KEEP như bot giữ, admin chưa bỏ, bán chạy trước.
    keep = now - cashbot_deals.SHOWCASE_KEEP
    shelf = sorted((i for i in (_shelf(r) for r in shelf_rows.values() if isinstance(r, dict))
                    if i and i.seen >= keep and i.item_id not in removed), key=lambda i: -i.sold_30d)
    top_keep = now - cashbot_deals.TOP_KEEP
    top = sorted((i for i in (_top(r) for r in top_rows.values() if isinstance(r, dict)) if i and i.seen >= top_keep and i.item_id not in removed),
                 key=lambda i: -i.sold_30d)
    # Bot đã xét đúng gu lúc quét (`gu_scan.fits`), web chỉ xét dữ liệu đủ và còn mới.
    gus = {slug: tuple(sorted((i for i in (_shelf_item(r, topic=False) for r in rows.values() if isinstance(r, dict))
                               if i and i.cat in CATEGORIES and i.seen >= keep and i.item_id not in removed
                               and (i.cat not in gu_scan.FASHION or gu_scan.wearable(i.name))),
                              key=lambda i: -i.sold_30d))
           for slug, rows in gu_rows.items() if slug in gu_scan.GUS and isinstance(rows, dict)}
    return DealFeed(tuple(deals), max((d.checked or d.seen for d in deals), default=None), tuple(pricey), tuple(shelf),
                    tuple(top), gus)


class DealSource:
    """Đọc kho deal, giữ kết quả CACHE_SECONDS giây."""

    def __init__(self, db_path: str, clock: Callable[[], float] = time.monotonic,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self._db_path = db_path
        self._clock = clock
        self._now = now
        self._lock = threading.Lock()
        self._cached: tuple[float, DealFeed] | None = None

    def feed(self) -> DealFeed:
        with self._lock:
            moment = self._clock()
            if self._cached is None or moment - self._cached[0] >= CACHE_SECONDS:
                self._cached = (moment, read_feed(self._db_path, self._now()))
            return self._cached[1]

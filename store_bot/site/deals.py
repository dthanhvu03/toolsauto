"""Kho deal cho trang chủ (PLAN-205): chỉ đọc kho Cashbot đã quét từ AddLiveTag.

Web không gọi Shopee, và không ghi gì vào DB Cashbot. Nguồn là `bot_state.deals_pool`, do
`cashback_bot/deals.py` cập nhật mỗi giờ từ 7:00 đến 21:00 giờ VN. Món được hiện: thấy lại trong 12 giờ (như 🔥 Deal
hôm nay), admin chưa bỏ (`deals_removed`), danh mục hợp lệ. Không đọc được DB thì trả kho rỗng, không làm hỏng trang.

Giá trong kho là giá lúc quét; shop có thể kéo giá lên lại trong ngày (08/12: «Đệm ngồi xe đẩy» quét 274.648đ, vài
giờ sau 329.648đ). `PriceCheck` soát lại giá mới nhất mỗi 15 phút (PLAN-205 §12); có khoá ChoCode thì soát bằng
giá Shopee hiện tại, mỗi 2 giờ và ngay khi kho có món mới (PLAN-205 §13).
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from cashback_bot.deals import MIN_DROP
from cashback_bot.price_watch import PriceHistoryClient, PricePoint, PriceWatchError
from store_bot.site.chocode import ChoCodePrices

logger = logging.getLogger("store_bot")

ICT = timezone(timedelta(hours=7))
FRESH = timedelta(hours=12)
CACHE_SECONDS = 60
# Chép từ cashback_bot.deals.CATEGORIES (giữ cùng thứ tự). Test so khớp key để hai bên không lệch.
CATEGORIES = {
    "nu": "👗 Thời trang nữ",
    "nam": "👕 Thời trang nam",
    "dep": "💄 Làm đẹp",
    "be": "🍼 Mẹ & Bé",
    "nha": "🏠 Nhà cửa",
    "dien": "📱 Điện tử",
    "thethao": "🏃 Thể thao",
    "anvat": "🍪 Bách hoá",
    "thucung": "🐾 Thú cưng",
    "dochoi": "🧸 Đồ chơi",
}
# Nhãn shop gắn ở đầu tên: «[MUA 2 TẶNG 1]», «【DAILY】» (cùng mẫu cashback_bot.messages.PROMO_TAG).
_PROMO_TAG = re.compile(r"^\s*(?:[\[【(][^\]】)]{0,40}[\]】)]\s*)+")
_LINK_HOSTS = {"s.shopee.vn", "shopee.vn"}


def _image(raw: object) -> str:
    """Chỉ nhận ảnh https trên CDN Shopee."""
    url = str(raw or "")
    host = urlsplit(url).hostname or ""
    ok = url.startswith("https://") and (host.endswith(".shopee.vn") or host.endswith(".susercontent.com"))
    return url if ok and '"' not in url else ""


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
class DealFeed:
    deals: tuple[SiteDeal, ...]
    updated: datetime | None


EMPTY = DealFeed((), None)


def clean_name(name: str) -> str:
    return " ".join(_PROMO_TAG.sub("", name).split()) or " ".join(name.split())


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
                    rating, sold, "", seen, _image(raw.get("image")), str(raw.get("shop") or "")[:80])
    return replace(deal, buy_url=_buy_url(raw.get("url"), deal.product_url))


def _state(conn: sqlite3.Connection, key: str, default):
    row = conn.execute("SELECT value FROM bot_state WHERE key = ?", (key,)).fetchone()
    try:
        value = json.loads(row[0]) if row and row[0] else default
    except ValueError:
        return default
    return value if isinstance(value, type(default)) else default


def read_feed(db_path: str, now: datetime) -> DealFeed:
    """Món còn hời, sắp theo % rẻ hơn thường ngày (cao trước)."""
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error as exc:
        logger.warning("[Site] không mở được kho deal: %s", exc)
        return EMPTY
    try:
        pool = _state(conn, "deals_pool", {})
        removed = {str(i) for i in _state(conn, "deals_removed", [])}
    except sqlite3.Error as exc:
        logger.warning("[Site] không đọc được kho deal: %s", exc)
        return EMPTY
    finally:
        conn.close()
    since = now - FRESH
    deals = [d for raw in pool.values() if isinstance(raw, dict)
             if (d := _deal(raw)) and d.seen >= since and str(d.item_id) not in removed]
    deals.sort(key=lambda d: (-d.drop_percent, d.price))
    return DealFeed(tuple(deals), max((d.seen for d in deals), default=None))


def recheck(deal: SiteDeal, point: PricePoint | None) -> SiteDeal | None:
    """Món theo giá mới nhất: hết suất hay không còn rẻ hơn thường ngày MIN_DROP (ngưỡng Cashbot) thì bỏ;
    giá đổi thì hiện giá mới, tiền hoàn đổi theo cùng tỉ lệ (hoa hồng tính trên giá). Chưa soát được thì giữ."""
    if point is None or point.price == deal.price:
        return deal if point is None or point.in_stock is not False else None
    if point.in_stock is False or point.price > deal.usual * (1 - MIN_DROP):
        return None
    return replace(deal, price=point.price, cashback=deal.cashback * point.price // deal.price,
                   lowest_30d=deal.lowest_30d and point.price < deal.price)


class PriceCheck:
    """Giá mới nhất của các món đang hiện, soát lại mỗi EVERY giây trong luồng nền (lô 50 món một lượt gọi).
    AddLiveTag ghi lại điểm giá khoảng mỗi giờ (08/12: các lần ghi dồn ở phút 0–5); soát 15 phút để giá mới lên web
    trong vòng 15 phút sau khi nguồn có, tốn khoảng 4 lượt gọi một giờ cho 48 món."""

    EVERY = 15 * 60
    # ChoCode miễn phí 1.000 lượt / tháng: 2 giờ một lượt (12 / ngày) + mỗi lần kho có món mới (Cashbot quét 15 lần /
    # ngày) ≈ 810 lượt / tháng.
    LIVE_EVERY = 2 * 3600
    MIN_GAP = 5 * 60  # món mới mà lượt trước lỗi: chờ ít nhất chừng này rồi mới gọi lại

    def __init__(self, latest: Callable[[list[SiteDeal]], dict[int, PricePoint]] | None,
                 clock: Callable[[], float] = time.monotonic, background: bool = True, every: float = EVERY):
        self._latest = latest
        self._clock = clock
        self._background = background
        self._every = every
        self._lock = threading.Lock()
        self._points: dict[int, PricePoint] = {}
        self._asked: frozenset[int] = frozenset()
        self._checked: float | None = None
        self._busy = False

    @classmethod
    def from_keys(cls, addlivetag_key: str, chocode_key: str = "") -> PriceCheck:
        """ChoCode (giá Shopee hiện tại) nếu có khoá, lỗi thì lịch sử giá AddLiveTag; chỉ có AddLiveTag thì 15 phút."""
        history = PriceHistoryClient(addlivetag_key) if addlivetag_key else None

        def from_history(deals: list[SiteDeal]) -> dict[int, PricePoint]:
            if history is None:
                raise PriceWatchError("no_source")
            return history.latest([d.item_id for d in deals])

        if not chocode_key:
            return cls(from_history if history else None)
        live = ChoCodePrices(chocode_key)

        def from_live(deals: list[SiteDeal]) -> dict[int, PricePoint]:
            try:
                return live.latest([(d.shop_id, d.item_id) for d in deals])
            except PriceWatchError as exc:
                logger.warning("[Site] ChoCode lỗi (%s), soát bằng AddLiveTag", exc)
                return from_history(deals)

        return cls(from_live, every=cls.LIVE_EVERY)

    def apply(self, feed: DealFeed) -> DealFeed:
        """Soát lại nếu đến giờ hay kho có món mới, rồi trả kho theo giá đã soát."""
        self._want(list(feed.deals))
        with self._lock:
            points = dict(self._points)
        if not points:
            return feed
        deals = [d for d in (recheck(d, points.get(d.item_id)) for d in feed.deals) if d]
        deals.sort(key=lambda d: (-d.drop_percent, d.price))
        return replace(feed, deals=tuple(deals))

    def _want(self, deals: list[SiteDeal]) -> None:
        with self._lock:
            ids = frozenset(d.item_id for d in deals)
            since = None if self._checked is None else self._clock() - self._checked
            due = since is None or since >= self._every or (not ids <= self._asked and since >= self.MIN_GAP)
            if self._latest is None or not ids or self._busy or not due:
                return
            self._busy = True
            self._asked = ids
        if self._background:
            threading.Thread(target=self._run, args=(deals,), name="site-price-check", daemon=True).start()
        else:
            self._run(deals)

    def _run(self, deals: list[SiteDeal]) -> None:
        try:
            points = self._latest(deals)
        except PriceWatchError as exc:  # lỗi mạng: giữ lần soát trước, giờ sau thử lại
            logger.warning("[Site] soát giá deal lỗi: %s", exc)
            points = None
        except Exception:  # noqa: BLE001 - luồng nền không được làm sập trang
            logger.exception("[Site] soát giá deal lỗi")
            points = None
        with self._lock:
            if points is not None:
                self._points = points
                logger.info("[Site] soát giá %d/%d món", len(points), len(deals))
            self._checked = self._clock()
            self._busy = False


class DealSource:
    """Đọc kho deal, giữ kết quả CACHE_SECONDS giây; có `check` thì hiện theo giá đã soát lại."""

    def __init__(self, db_path: str, clock: Callable[[], float] = time.monotonic,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc), check: PriceCheck | None = None):
        self._db_path = db_path
        self._clock = clock
        self._now = now
        self._check = check
        self._lock = threading.Lock()
        self._cached: tuple[float, DealFeed] | None = None

    def feed(self) -> DealFeed:
        with self._lock:
            moment = self._clock()
            if self._cached is None or moment - self._cached[0] >= CACHE_SECONDS:
                feed = read_feed(self._db_path, self._now())
                self._cached = (moment, self._check.apply(feed) if self._check else feed)
            return self._cached[1]

"""Flash Sale theo khung giờ (PLAN-205 Đợt 3), mô hình tham khảo addlivetag.com/deal.html.

Nguồn: `addlivetag.com/api/data_dealxk.php`, chủ bot duyệt 08/12/2026. Cho ~6.000 món (~3,6 MB), mỗi món có khung giờ
`sale_time`, giá flash (trước khi trừ xu), giá gốc, % giảm, số lượng. Nguồn cập nhật khoảng mỗi giờ. Vì vậy chỉ tải lại
sau REFRESH; lần đầu tải ngay, các lần sau tải trong luồng nền và vẫn trả dữ liệu cũ trong lúc chờ. Tải lỗi thì giữ
dữ liệu cũ.

Chỉ giữ khung đang diễn ra và các khung sắp tới. Khung đang diễn ra kết thúc khi khung sau bắt đầu. Link mua gắn
affiliate của chủ bot (`an_redir`, sub_id `WEBFLASH`).
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

import requests

from cashback_bot.affiliate import build_an_redir
from store_bot.site.deals import ICT, clean_name

logger = logging.getLogger("store_bot")

FLASH_URL = "https://addlivetag.com/api/data_dealxk.php"
SUB_ID = "WEBFLASH"
REFRESH = 20 * 60
TIMEOUT = 40
MAX_PER_SLOT = 400
BUILD_TTL = 60
CHEAP = 29_000
_IMAGE_HOSTS = (".susercontent.com", ".shopee.vn")


@dataclass(frozen=True)
class FlashItem:
    item_id: int
    shop_id: int
    name: str
    image: str
    price: int
    original: int
    percent: int
    amount: int
    start: int  # epoch giây của khung giờ

    @property
    def product_url(self) -> str:
        return f"https://shopee.vn/product/{self.shop_id}/{self.item_id}"

    @property
    def thumb(self) -> str:
        return self.image + "_tn" if "/file/" in self.image and not self.image.endswith("_tn") else self.image


@dataclass(frozen=True)
class FlashSlot:
    start: int
    end: int | None
    items: tuple[FlashItem, ...]

    def label(self) -> str:
        return datetime.fromtimestamp(self.start, ICT).strftime("%H:%M")

    def day(self) -> str:
        return datetime.fromtimestamp(self.start, ICT).strftime("%d/%m")


@dataclass(frozen=True)
class FlashFeed:
    slots: tuple[FlashSlot, ...]
    loaded: datetime | None


EMPTY = FlashFeed((), None)


def _image(raw: object) -> str:
    url = str(raw or "")
    host = url.split("/")[2] if url.startswith("https://") and url.count("/") >= 3 else ""
    return url if host.endswith(_IMAGE_HOSTS) and '"' not in url else ""


def _item(raw: dict) -> FlashItem | None:
    try:
        item_id, shop_id = int(raw["itemid"]), int(raw["shopid"])
        price, original = int(raw["price"]), int(raw.get("original_price") or 0)
        amount, start = int(float(raw.get("amount") or 0)), int(raw["sale_time"])
        percent = round(float(raw.get("percent") or 0))
    except (KeyError, TypeError, ValueError):
        return None
    name = clean_name(str(raw.get("title") or ""))
    if not name or price <= 0 or item_id <= 0 or shop_id <= 0:
        return None
    original = max(original, price)
    # Hiện đúng như deal.html của AddLiveTag: % giảm lấy thẳng trường `percent`. Từ 08/12 nguồn xáo số mỗi lần trả
    # (giá, % và SL nhân cùng một hệ số) nên trang ghi «giá tham khảo». % ngoài khoảng 1–99 thì không hiện badge.
    percent = percent if 0 < percent < 100 else 0
    return FlashItem(item_id, shop_id, name[:200], _image(raw.get("img")), price, original, percent,
                     max(amount, 0), start)


def build_feed(rows: list, now: datetime) -> FlashFeed:
    """Gom theo khung, bỏ khung đã qua. Món trong khung sắp theo % giảm (cao trước): MAX_PER_SLOT món giảm sâu nhất cộng mọi món ≤ CHEAP."""
    by_start: dict[int, dict[int, FlashItem]] = {}
    for raw in rows:
        if isinstance(raw, dict) and (item := _item(raw)):
            by_start.setdefault(item.start, {}).setdefault(item.item_id, item)
    starts = sorted(by_start)
    moment = int(now.timestamp())
    slots = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else None
        if end is not None and end <= moment:
            continue  # khung đã kết thúc
        ranked = sorted(by_start[start].values(), key=lambda i: (-i.percent, i.price))
        # Món rẻ (≤ CHEAP) luôn giữ để bộ lọc «Dưới 9K / 29K» đủ món; phần còn lại lấy theo % giảm.
        keep = {i.item_id for i in ranked[:MAX_PER_SLOT]} | {i.item_id for i in ranked if i.price <= CHEAP}
        items = [i for i in ranked if i.item_id in keep]
        slots.append(FlashSlot(start, end, tuple(items)))
    return FlashFeed(tuple(slots), now)


def fetch_rows(url: str = FLASH_URL, timeout: float = TIMEOUT) -> list:
    response = requests.get(url, timeout=timeout, headers={"User-Agent": "Mozilla/5.0 (deal-site)"})
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list):
        raise ValueError("flash_payload")
    return rows


def buy_link(item: FlashItem, affiliate_id: str) -> str:
    """Link affiliate của chủ bot; thiếu / sai affiliate_id thì dùng link sản phẩm sạch."""
    try:
        return build_an_redir(item.product_url, affiliate_id, SUB_ID)
    except ValueError:
        return item.product_url


class FlashSource:
    """Giữ dữ liệu flash sale trong bộ nhớ, tải lại sau REFRESH giây."""

    def __init__(self, fetch: Callable[[], list] = fetch_rows, clock: Callable[[], float] = time.monotonic,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc), background: bool = True):
        self._fetch = fetch
        self._clock = clock
        self._now = now
        self._background = background
        self._lock = threading.Lock()
        self._rows: list | None = None
        self._loaded_at: float | None = None
        self._loading = False
        self._built: tuple[list, float, FlashFeed] | None = None

    def _load(self) -> None:
        try:
            rows = self._fetch()
        except (requests.RequestException, ValueError) as exc:
            logger.warning("[Site] flash sale tải lỗi: %s", type(exc).__name__)
            rows = None
        with self._lock:
            if rows is not None:
                self._rows = rows
            self._loaded_at = self._clock()
            self._loading = False

    def feed(self, wait: bool = True) -> FlashFeed:
        """`wait=False` (banner trang chủ): lần đầu không chờ tải, trả rỗng và tải trong nền."""
        with self._lock:
            first = self._rows is None and self._loaded_at is None
            stale = self._loaded_at is None or self._clock() - self._loaded_at >= REFRESH
            start = stale and not self._loading
            if start:
                self._loading = True
        if start:
            if (first and wait) or not self._background:
                self._load()
            else:
                threading.Thread(target=self._load, name="flash-sale", daemon=True).start()
        with self._lock:
            rows, built = self._rows, self._built
            moment = self._clock()
            if not rows:
                return EMPTY
            # Gom 6.000 món tốn ~0,1 s: giữ kết quả BUILD_TTL giây, dữ liệu mới thì gom lại (chống gọi dồn).
            if built is None or built[0] is not rows or moment - built[1] >= BUILD_TTL:
                built = self._built = (rows, moment, build_feed(rows, self._now()))
            return built[2]

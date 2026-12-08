"""Trang TikTok Shop (PLAN-205 §9): sản phẩm bán chạy có hoàn tiền, lấy qua RioHub (đã được đồng ý, xem memory RioHub).

Nguồn: `GET /partner/tiktok/affiliate/products/search` (thử thật 08/12/2026: `keyword`, 20 món / trang, có giá sàn /
trần, hoa hồng, lượt bán, điểm đánh giá, tồn kho). RioHub KHÔNG có giá gốc hay lịch sử giá, nên trang không nói «rẻ
hơn thường ngày»: chỉ lọc món bán chạy, đánh giá tốt, còn hàng.

Quét mỗi danh mục vài từ khoá (cùng bộ từ khoá Cashbot), ~30 lượt gọi mỗi REFRESH giây (giới hạn RioHub 300 lượt/phút).
Quét trong luồng nền; trong lúc chờ vẫn trả dữ liệu cũ. Kết quả lưu ra `storage/db/config/` để khởi động lại không trống.
Nút mua mở Cashbot đúng món (`?start=tt_<id>`): bot tạo link TikTok riêng của khách như khi khách tự dán link.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import requests

from cashback_bot.deals import CATEGORIES as KEYWORDS
from cashback_bot.riohub_client import commission_rate_bps, price_range_vnd
from store_bot.site.deals import clean_name

logger = logging.getLogger("store_bot")

SEARCH_URL = "https://riohub.vn/api/v1/partner/tiktok/affiliate/products/search"
REFRESH = 6 * 3600
RETRY = 15 * 60  # quét lỗi (chưa có dữ liệu) thì thử lại sớm hơn
KEYWORDS_PER_CAT = 3
PER_CAT = 16
MIN_SOLD = 50
MIN_SCORE = 4.5
_IMAGE_HOSTS = (".ibyteimg.com", ".tiktokcdn.com", ".tiktokcdn-us.com")
CACHE_PATH = Path(__file__).resolve().parents[2] / "storage/db/config/site_tiktok_feed.json"


@dataclass(frozen=True)
class TikTokItem:
    product_id: str
    cat: str
    name: str
    image: str
    price: int  # giá sàn (phân loại rẻ nhất)
    ceiling: int
    sold: int
    score: float
    reviews: int
    shop: str
    commission: int = 0  # hoa hồng ước tính trên giá thấp nhất, như Cashbot báo giá TikTok


@dataclass(frozen=True)
class TikTokFeed:
    items: tuple[TikTokItem, ...]
    loaded: float | None  # epoch giây lúc quét xong


EMPTY = TikTokFeed((), None)


def _int(value: object) -> int:
    try:
        return int(float(str(value)))
    except (TypeError, ValueError):
        return 0


def _image(raw: object) -> str:
    url = str(raw or "")
    host = url.split("/")[2] if url.startswith("https://") and url.count("/") >= 3 else ""
    return url if host.endswith(_IMAGE_HOSTS) and '"' not in url else ""


def parse_product(raw: dict, cat: str) -> TikTokItem | None:
    """Một sản phẩm của RioHub; thiếu id / tên / giá thì bỏ."""
    product_id = str(raw.get("id") or "")
    name = clean_name(str(raw.get("title") or ""))
    price_info = raw.get("price") if isinstance(raw.get("price"), dict) else {}
    # Giá như Cashbot báo (sales_price, rỗng thì original_price); RioHub search còn có price.floor / ceiling.
    span = price_range_vnd(raw)
    price, ceiling = span if span else (_int(price_info.get("floor_price")), _int(price_info.get("ceiling_price")))
    if not product_id.isdigit() or not name or price <= 0:
        return None
    review = raw.get("review") if isinstance(raw.get("review"), dict) else {}
    market = raw.get("market_performance") if isinstance(raw.get("market_performance"), dict) else {}
    shop = raw.get("shop") if isinstance(raw.get("shop"), dict) else {}
    try:
        score = float(review.get("overall_score") or 0)
    except (TypeError, ValueError):
        score = 0.0
    rate = commission_rate_bps(raw)
    return TikTokItem(product_id, cat, name[:200], _image(raw.get("main_image_url")), price, max(ceiling, price),
                      _int(market.get("historical_sold_quantity")), score, _int(review.get("count")),
                      clean_name(str(shop.get("name") or ""))[:80], price * rate // 10_000 if rate else 0)


def _in_stock(raw: dict) -> bool:
    stock = raw.get("stock")
    return not isinstance(stock, dict) or stock.get("quantity") is None or _int(stock.get("quantity")) > 0


def pick(found: dict[str, list[dict]]) -> tuple[TikTokItem, ...]:
    """Món bán chạy (≥ MIN_SOLD), đánh giá ≥ MIN_SCORE, còn hàng, có ảnh; mỗi danh mục PER_CAT món bán nhiều nhất."""
    chosen: list[TikTokItem] = []
    seen: set[str] = set()
    for cat, rows in found.items():
        items = [item for raw in rows if isinstance(raw, dict) and _in_stock(raw)
                 if (item := parse_product(raw, cat)) and item.image and item.sold >= MIN_SOLD
                 and item.score >= MIN_SCORE]
        items.sort(key=lambda i: -i.sold)
        for item in items:
            if item.product_id not in seen and sum(1 for c in chosen if c.cat == cat) < PER_CAT:
                seen.add(item.product_id)
                chosen.append(item)
    chosen.sort(key=lambda i: -i.sold)
    return tuple(chosen)


class RioHubSearch:
    """Gọi tìm sản phẩm RioHub theo từ khoá (chỉ đọc)."""

    def __init__(self, api_key: str, creator: str, timeout: float = 20, pause: float = 0.4):
        self._headers = {"X-Riohub-Api-Key": api_key, "Accept": "application/json"}
        self._creator = creator
        self._timeout = timeout
        self._pause = pause

    def __call__(self) -> dict[str, list[dict]]:
        found: dict[str, list[dict]] = {}
        for cat, (_, words) in KEYWORDS.items():
            rows: list[dict] = []
            for word in words[:KEYWORDS_PER_CAT]:
                response = requests.get(SEARCH_URL, params={"creator_username": self._creator, "keyword": word},
                                        headers=self._headers, timeout=self._timeout)
                if response.status_code != 200:
                    raise requests.HTTPError(f"riohub search {response.status_code}")
                products = response.json().get("products")
                rows += [p for p in products or [] if isinstance(p, dict)]
                time.sleep(self._pause)
            found[cat] = rows
        return found


class TikTokSource:
    """Giữ danh sách TikTok trong bộ nhớ (và tệp đệm), quét lại trong nền sau REFRESH giây."""

    def __init__(self, search: Callable[[], dict[str, list[dict]]] | None, cache_path: Path | None = CACHE_PATH,
                 clock: Callable[[], float] = time.time, background: bool = True):
        self._search = search
        self._cache_path = cache_path
        self._clock = clock
        self._background = background
        self._lock = threading.Lock()
        self._loading = False
        self._tried: float | None = None
        self._feed = self._read_cache()

    def _read_cache(self) -> TikTokFeed:
        if self._cache_path is None or not self._cache_path.exists():
            return EMPTY
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8"))
            return TikTokFeed(tuple(TikTokItem(**row) for row in data["items"]), float(data["loaded"]))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logger.warning("[Site] tệp đệm TikTok hỏng: %s", type(exc).__name__)
            return EMPTY

    def _load(self) -> None:
        feed = None
        try:
            items = pick(self._search())
            feed = TikTokFeed(items, self._clock()) if items else None
        except (requests.RequestException, ValueError) as exc:
            logger.warning("[Site] quét TikTok lỗi: %s", type(exc).__name__)
        with self._lock:
            if feed is not None:
                self._feed = feed
            self._loading = False
        if feed is not None and self._cache_path is not None:
            try:
                self._cache_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self._cache_path.with_suffix(".tmp")
                tmp.write_text(json.dumps({"loaded": feed.loaded, "items": [asdict(i) for i in feed.items]},
                                          ensure_ascii=False), encoding="utf-8")
                tmp.replace(self._cache_path)
            except OSError as exc:
                logger.warning("[Site] không ghi được tệp đệm TikTok: %s", type(exc).__name__)

    def feed(self) -> TikTokFeed:
        if self._search is None:
            return self._feed
        with self._lock:
            now = self._clock()
            age = now - self._feed.loaded if self._feed.loaded else None
            due = age is None or age >= REFRESH
            retry_ok = self._tried is None or now - self._tried >= (RETRY if self._feed.loaded is None else REFRESH)
            start = due and retry_ok and not self._loading
            if start:
                self._loading, self._tried = True, now
        if start:
            if self._background:
                threading.Thread(target=self._load, name="site-tiktok", daemon=True).start()
            else:
                self._load()
        with self._lock:
            return self._feed

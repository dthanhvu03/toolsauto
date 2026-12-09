"""Giá Flash thật từ trang Flash Sale của Shopee, đọc qua cầu nối shopee-mcp (chủ bot duyệt 09/12).

Cầu nối mở shopee.vn/flash_sale trong Chrome đã đăng nhập như một người xem rồi đọc dữ liệu chính trang tải
(`/api/flash_sale`, scripts/shopee_bridge). Lượt thử 09/12 khung 9h: 15 món đầu, 10/15 món ChoCode ghi cao hơn giá Flash
thật. Nguồn này là nguồn chính cho các món nó thấy; ChoCode (flash_prices.py) vẫn chạy làm dự phòng và phủ các món còn
lại, nên một nguồn hỏng thì web vẫn có giá.

Chống antibot (chủ bot dặn «cẩn thận antibot»):
- Mỗi khung đang diễn ra mở trang MỘT lần (~8 lượt / ngày), không thử lại trong khung.
- Không mở đúng giờ khung: chờ một khoảng lệch 2–9 phút cố định theo khung (giống người vào xem, không dồn đúng phút :00).
- Cầu nối báo cần đăng nhập / xác minh / bị chặn thì nghỉ COOLDOWN rồi mới thử khung sau.
- Gọi trong luồng nền, quá giờ thì bỏ; trang web không chờ.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path

import requests

from store_bot.site.flash import FlashFeed
from store_bot.site.flash_prices import FlashPrice, live_slot

logger = logging.getLogger("store_bot")

CACHE_PATH = Path(__file__).resolve().parents[2] / "storage/db/config/site_flash_bridge.json"
DEFAULT_URL = "http://192.168.112.1:9224"
UNIT = 100_000  # giá Shopee nhân 100.000
TIMEOUT_MS = 25_000  # cầu nối xếp hàng một việc: giữ ngắn để link rút gọn của Cashbot không phải chờ lâu
COOLDOWN = 6 * 3600
DELAY_MIN, DELAY_SPAN = 120, 420  # mở trang sau giờ khung 2–9 phút
BLOCKED = ("auth_required", "captcha", "antibot", "429", "418", "403")

Fetch = Callable[[], dict]


def bridge_fetch(base_url: str) -> Fetch:
    """Một lượt mở trang Flash qua cầu nối; trả phần `flash` hoặc ném lỗi có mã của cầu nối."""
    url = base_url.rstrip("/") + f"/api/flash_sale?timeout_ms={TIMEOUT_MS}"

    def fetch() -> dict:
        response = requests.get(url, timeout=TIMEOUT_MS / 1000 + 10)
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code != 200 or not body.get("success"):
            raise BridgeFlashError(str(body.get("error") or response.status_code))
        return body.get("flash") or {}

    return fetch


class BridgeFlashError(Exception):
    pass


def delay_for(slot_start: int) -> int:
    """Độ lệch cố định theo khung (khởi động lại không đổi), 2–9 phút."""
    return DELAY_MIN + (slot_start * 2654435761 % 2**32) % DELAY_SPAN


def prices_for(flash: dict, slot_start: int, at: float) -> dict[int, FlashPrice]:
    """Món của đúng khung `slot_start` (khớp promotionid của phiên cùng giờ mở)."""
    promos = {str(s.get("promotionid")) for s in flash.get("sessions") or [] if s.get("start") == slot_start}
    found: dict[int, FlashPrice] = {}
    for row in flash.get("items") or []:
        try:
            if promos and str(row.get("promotionid")) not in promos:
                continue
            price, before = int(row["price"]) // UNIT, int(row.get("price_before") or 0) // UNIT
            stock = row.get("stock")
            if price <= 0:
                continue
            found[int(row["item_id"])] = FlashPrice(price, before if before > price else 0,
                                                    stock is None or int(stock) > 0, at)
        except (KeyError, TypeError, ValueError):
            continue
    return found if promos else {}


class BridgeFlash:
    def __init__(self, fetch: Fetch | None, cache_path: Path | None = CACHE_PATH, clock: Callable[[], float] = time.time,
                 background: bool = True):
        self._fetch, self._cache_path, self._clock, self._background = fetch, cache_path, clock, background
        self._lock = threading.Lock()
        self._busy = False
        self._slot, self._tried, self._rest_until = 0, False, 0.0
        self._prices: dict[int, FlashPrice] = {}
        self._read()

    def _read(self) -> None:
        if self._cache_path is None or not self._cache_path.exists():
            return
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8"))
            self._slot, self._tried, self._rest_until = int(data["slot"]), bool(data["tried"]), float(data["rest_until"])
            self._prices = {int(k): FlashPrice(int(v[0]), int(v[1]), bool(v[2]), float(v[3]))
                            for k, v in data["prices"].items()}
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            logger.warning("[Site] tệp đệm giá Flash (cầu nối) hỏng: %s", type(exc).__name__)

    def _write(self) -> None:
        if self._cache_path is None:
            return
        with self._lock:
            data = {"slot": self._slot, "tried": self._tried, "rest_until": self._rest_until,
                    "prices": {str(k): [p.price, p.strike, p.in_stock, p.at] for k, p in self._prices.items()}}
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            tmp.replace(self._cache_path)
        except OSError as exc:
            logger.warning("[Site] không ghi được tệp đệm giá Flash (cầu nối): %s", type(exc).__name__)

    def get(self, item_id: int, slot_start: int) -> FlashPrice | None:
        with self._lock:
            return self._prices.get(item_id) if self._slot == slot_start else None

    def want(self, feed: FlashFeed) -> None:
        """Khung đang diễn ra, đã qua độ lệch, chưa mở lần nào, không trong thời gian nghỉ → mở trang một lần."""
        if self._fetch is None:
            return
        now = self._clock()
        slot = live_slot(feed, now)
        if slot is None:
            return
        with self._lock:
            if slot.start != self._slot:
                self._slot, self._tried, self._prices = slot.start, False, {}
            if self._busy or self._tried or now < self._rest_until or now < slot.start + delay_for(slot.start):
                return
            if slot.end is not None and now > slot.end - 600:  # khung sắp hết: bỏ, đỡ một lượt
                return
            self._busy, self._tried = True, True
        if self._background:
            threading.Thread(target=self._run, args=(slot.start,), name="site-flash-bridge", daemon=True).start()
        else:
            self._run(slot.start)

    def _run(self, start: int) -> None:
        try:
            flash = self._fetch()
            found = prices_for(flash, start, self._clock())
            with self._lock:
                if self._slot == start:
                    self._prices = found
            logger.info("[Site] giá Flash qua cầu nối: %s món (khung %s)", len(found), start)
        except Exception as exc:  # mọi lỗi: dừng tới khung sau; dấu hiệu chặn thì nghỉ dài
            reason = str(exc) or type(exc).__name__
            if any(mark in reason.lower() for mark in BLOCKED):
                with self._lock:
                    self._rest_until = self._clock() + COOLDOWN
            logger.warning("[Site] giá Flash qua cầu nối lỗi: %s", reason[:120])
        finally:
            with self._lock:
                self._busy = False
            self._write()

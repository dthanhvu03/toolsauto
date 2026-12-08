"""Số tiền hoàn trên thẻ web (PLAN-205 §11): cùng công thức và chính sách với Cashbot.

- Chính sách: Cashbot ghi `bot_state.web_cashback_policy` (mức hạng thấp nhất); web đọc chỉ-đọc, tính bằng
  `pricing.cashback_for`. Chưa có chính sách thì thẻ không hiện số.
- Flash Sale: hoa hồng lấy từ AddLiveTag product-data (key chủ bot, cùng nguồn Cashbot báo giá). product-data tính trên
  giá thường, mua giá Flash hoa hồng thấp hơn theo tỉ lệ, nên web ghi % hoàn trên giá trị đơn (đúng ở mọi mức giá),
  làm tròn xuống. Chỉ tra PER_SLOT món đầu mỗi khung, mỗi lượt cách PAUSE giây, kết quả giữ TTL giây trong tệp đệm để
  không tốn quota AddLiveTag (Cashbot dùng chung).
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from cashback_bot import web_policy
from cashback_bot.pricing import PolicyResolution, cashback_for
from cashback_bot.config import Settings as CashbotSettings
from cashback_bot.product_data import ProductDataClient, ProductDataError, quote_from_payload
from cashback_bot.shopee_url import ShopeeTarget
from store_bot.site.flash import FlashFeed

logger = logging.getLogger("store_bot")

PRODUCT_DATA_URL = CashbotSettings.product_data_url  # cùng địa chỉ Cashbot dùng (PLAN-206)
PER_SLOT = 40
PAUSE = 1.5
TTL = 24 * 3600
MISS_TTL = 6 * 3600  # món không tra được: thử lại sau
POLICY_TTL = 300
CACHE_PATH = Path(__file__).resolve().parents[2] / "storage/db/config/site_flash_commission.json"


def read_policy(db_path: str) -> PolicyResolution | None:
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return None
    try:
        row = conn.execute("SELECT value FROM bot_state WHERE key = ?", (web_policy.KEY,)).fetchone()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    return web_policy.from_json(row[0] if row else None)


class PolicySource:
    """Chính sách hoàn, đọc lại sau POLICY_TTL giây."""

    def __init__(self, db_path: str, clock: Callable[[], float] = time.monotonic):
        self._db_path, self._clock = db_path, clock
        self._cached: tuple[float, PolicyResolution | None] | None = None

    def get(self) -> PolicyResolution | None:
        if self._cached is None or self._clock() - self._cached[0] >= POLICY_TTL:
            self._cached = (self._clock(), read_policy(self._db_path))
        return self._cached[1]


def cash_vnd(commission: int, policy: PolicyResolution | None) -> int:
    return cashback_for(commission, policy).cashback_vnd if policy and commission > 0 else 0


def cash_percent(commission: int, price: int, policy: PolicyResolution | None) -> int:
    """% hoàn trên giá trị đơn, làm tròn xuống; 0 khi không đủ dữ liệu."""
    if price <= 0:
        return 0
    return cash_vnd(commission, policy) * 100 // price


def product_data_quote(api_key: str, url: str, max_age_hours: int) -> Callable[[int, int], tuple[int, int] | None]:
    """(hoa hồng chắc chắn, giá thường) của một món qua product-data; không tra được thì None."""
    client = ProductDataClient(api_key, url)

    def quote(shop_id: int, item_id: int) -> tuple[int, int] | None:
        try:
            payload = client.fetch(ShopeeTarget("", item_id, shop_id, None))
            found = quote_from_payload(payload, datetime.now(timezone.utc), max_age_hours)
        except ProductDataError:
            return None
        return found.sure_commission_vnd, found.price_vnd

    return quote


class FlashCommission:
    """Hoa hồng các món Flash đang hiện đầu mỗi khung; tra dần trong luồng nền, giữ trong tệp đệm."""

    def __init__(self, quote: Callable[[int, int], tuple[int, int] | None] | None, cache_path: Path | None = CACHE_PATH,
                 clock: Callable[[], float] = time.time, pause: float = PAUSE, background: bool = True):
        self._quote, self._cache_path, self._clock = quote, cache_path, clock
        self._pause, self._background = pause, background
        self._lock = threading.Lock()
        self._busy = False
        self._known: dict[int, tuple[float, int, int]] = self._read()  # item → (lúc tra, hoa hồng, giá); 0,0 = không có

    def _read(self) -> dict[int, tuple[float, int, int]]:
        if self._cache_path is None or not self._cache_path.exists():
            return {}
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8"))
            return {int(k): (float(v[0]), int(v[1]), int(v[2])) for k, v in data.items()}
        except (OSError, ValueError, TypeError, IndexError):
            return {}

    def _write(self) -> None:
        if self._cache_path is None:
            return
        with self._lock:
            data = {str(k): list(v) for k, v in self._known.items()}
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            tmp.replace(self._cache_path)
        except OSError as exc:
            logger.warning("[Site] không ghi được tệp đệm hoa hồng: %s", type(exc).__name__)

    def _due(self, item_id: int, now: float) -> bool:
        seen = self._known.get(item_id)
        return seen is None or now - seen[0] >= (TTL if seen[1] > 0 else MISS_TTL)

    def lookup(self, item_id: int) -> tuple[int, int] | None:
        """(hoa hồng, giá thường) đã biết và còn hạn."""
        seen = self._known.get(item_id)
        if seen is None or seen[1] <= 0 or self._clock() - seen[0] >= TTL:
            return None
        return seen[1], seen[2]

    def want(self, feed: FlashFeed) -> None:
        """Hẹn tra PER_SLOT món đầu mỗi khung còn thiếu; đang tra thì bỏ qua."""
        if self._quote is None:
            return
        now = self._clock()
        with self._lock:
            todo = [(i.shop_id, i.item_id) for slot in feed.slots for i in slot.items[:PER_SLOT]
                    if self._due(i.item_id, now)]
            if not todo or self._busy:
                return
            self._busy = True
        if self._background:
            threading.Thread(target=self._run, args=(todo,), name="site-flash-cash", daemon=True).start()
        else:
            self._run(todo)

    def _run(self, todo: list[tuple[int, int]]) -> None:
        try:
            for index, (shop_id, item_id) in enumerate(dict.fromkeys(todo)):
                try:
                    found = self._quote(shop_id, item_id)
                except Exception as exc:  # lỗi mạng / dữ liệu lạ: dừng lượt này, lần sau thử tiếp
                    logger.warning("[Site] tra hoa hồng flash lỗi: %s", type(exc).__name__)
                    break
                with self._lock:
                    self._known[item_id] = (self._clock(), *(found if found else (0, 0)))
                if index % 10 == 9:
                    self._write()
                if self._pause:
                    time.sleep(self._pause)
        finally:
            self._write()
            with self._lock:
                self._busy = False

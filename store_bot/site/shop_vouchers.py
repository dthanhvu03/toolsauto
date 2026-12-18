"""Mã giảm giá thật của shop cho thẻ deal (chủ bot duyệt 09/12), đọc qua cầu nối shopee-mcp `/api/shop_vouchers`.

Lượt thử 09/12: shop HAPAS trả 3 mã thật (HAPASHPM4 −10% tối đa 70K đơn từ 700K…). Bot Cashbot có tính năng cùng nguồn
(PLAN-105, đang tắt); web chỉ đọc, không lưu mã vào tài khoản ai.

Chống antibot (chủ bot dặn «cẩn thận antibot»):
- Một luồng nền đọc TỪNG shop, cách nhau GAP_MIN–GAP_MAX giây ngẫu nhiên; mỗi shop đọc lại sau REFRESH.
- Dấu hiệu chặn (auth_required / captcha / 418 / 429 / 403) → nghỉ COOLDOWN; lỗi thường → shop đó chờ RETRY.
- Tối đa MAX_SHOPS shop (đủ cho deal trang chủ); trang web không bao giờ chờ cầu nối.
"""

from __future__ import annotations

import json
import logging
import random
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import requests

logger = logging.getLogger("store_bot")

CACHE_PATH = Path(__file__).resolve().parents[2] / "storage/db/config/site_shop_vouchers.json"
UNIT = 100_000
REFRESH = 12 * 3600
RETRY = 3 * 3600
COOLDOWN = 6 * 3600
GAP_MIN, GAP_MAX = 60.0, 120.0
MAX_SHOPS = 60
USED_MAX = 95  # mã đã dùng ≥ 95% coi như hết
BLOCKED = ("auth_required", "captcha", "antibot", "429", "418", "403")

Fetch = Callable[[int], list[dict]]


@dataclass(frozen=True)
class ShopVoucher:
    code: str
    percent: int  # giảm % (0 nếu giảm tiền)
    value: int  # giảm tiền (đồng)
    cap: int  # tối đa (đồng), 0 = không giới hạn
    min_spend: int  # đơn từ (đồng)
    end: int  # hết hạn (epoch giây)
    used: int  # % đã dùng

    def saving(self, price: int) -> int:
        """Số tiền giảm cho một món giá `price` (0 nếu đơn chưa đủ mức tối thiểu)."""
        if price < self.min_spend:
            return 0
        if self.percent:
            off = price * self.percent // 100
            return min(off, self.cap) if self.cap else off
        return self.value


def bridge_vouchers(base_url: str) -> Fetch:
    url = base_url.rstrip("/") + "/api/shop_vouchers"

    def fetch(shop_id: int) -> list[dict]:
        response = requests.get(url, params={"shop_id": shop_id}, timeout=25)
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code != 200 or not isinstance(body.get("vouchers"), list):
            raise RuntimeError(str(body.get("error") or response.status_code))
        return body["vouchers"]

    return fetch


def parse(rows: Iterable[dict]) -> list[ShopVoucher]:
    found = []
    for row in rows:
        try:
            code = str(row.get("code") or "").strip()
            if not code or len(code) > 32 or not code.replace("_", "").isalnum():
                continue
            found.append(ShopVoucher(code, int(row.get("discount_percentage") or 0),
                                     int(row.get("discount_value") or 0) // UNIT, int(row.get("discount_cap") or 0) // UNIT,
                                     int(row.get("min_spend") or 0) // UNIT, int(row.get("end_time") or 0),
                                     int(row.get("percentage_used") or 0)))
        except (TypeError, ValueError, AttributeError):
            continue
    return found


def best(vouchers: Iterable[ShopVoucher], price: int, now: float) -> ShopVoucher | None:
    """Mã còn hạn, chưa hết lượt, dùng được cho món giá `price`, giảm nhiều nhất."""
    usable = [v for v in vouchers if v.end > now and v.used < USED_MAX and v.saving(price) > 0]
    return max(usable, key=lambda v: (v.saving(price), -v.min_spend), default=None)


class ShopVouchers:
    def __init__(self, fetch: Fetch | None, cache_path: Path | None = CACHE_PATH, clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep, background: bool = True):
        self._fetch, self._cache_path, self._clock, self._sleep = fetch, cache_path, clock, sleep
        self._background = background
        self._lock = threading.Lock()
        self._busy = False
        self._rest_until = 0.0
        self._shops: dict[int, tuple[float, bool, list[ShopVoucher]]] = {}  # shop → (lúc đọc, đọc được, mã)
        self._queue: list[int] = []  # shop chờ đọc; khách dán link (ask) chen lên đầu
        self._read()

    def _read(self) -> None:
        if self._cache_path is None or not self._cache_path.exists():
            return
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8"))
            self._rest_until = float(data.get("rest_until") or 0)
            self._shops = {int(k): (float(v[0]), bool(v[1]), [ShopVoucher(*row) for row in v[2]])
                           for k, v in data["shops"].items()}
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            logger.warning("[Site] tệp đệm mã shop hỏng: %s", type(exc).__name__)

    def _write(self) -> None:
        if self._cache_path is None:
            return
        with self._lock:
            data = {"rest_until": self._rest_until,
                    "shops": {str(k): [at, ok, [[v.code, v.percent, v.value, v.cap, v.min_spend, v.end, v.used]
                                                for v in found]] for k, (at, ok, found) in self._shops.items()}}
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            tmp.replace(self._cache_path)
        except OSError as exc:
            logger.warning("[Site] không ghi được tệp đệm mã shop: %s", type(exc).__name__)

    def get(self, shop_id: int) -> list[ShopVoucher]:
        with self._lock:
            hit = self._shops.get(shop_id)
            return list(hit[2]) if hit else []

    def best_for(self, shop_id: int, price: int) -> ShopVoucher | None:
        return best(self.get(shop_id), price, self._clock())

    def _due(self, shop_id: int, now: float) -> bool:
        hit = self._shops.get(shop_id)
        return hit is None or now - hit[0] >= (REFRESH if hit[1] else RETRY)

    def want(self, shop_ids: Iterable[int]) -> None:
        """Shop chưa đọc / quá hạn → một luồng nền đọc lần lượt, giãn cách ngẫu nhiên."""
        self._enqueue(list(dict.fromkeys(shop_ids)), first=False)

    def ask(self, shop_id: int) -> None:
        """PLAN-240: khách dán link tìm voucher → shop lên đầu hàng đọc nền (không gọi cầu nối ngay, vẫn giãn cách)."""
        self._enqueue([shop_id], first=True)

    def status(self, shop_id: int) -> str:
        """ok: đã đọc được; pending: đang chờ đọc; rest: cầu nối đang nghỉ vì bị chặn; off: không có cầu nối."""
        with self._lock:
            hit = self._shops.get(shop_id)
            if hit and hit[1]:
                return "ok"
            if self._fetch is None:
                return "off"
            return "rest" if self._clock() < self._rest_until else "pending"

    def _enqueue(self, shop_ids: list[int], first: bool) -> None:
        if self._fetch is None:
            return
        now = self._clock()
        with self._lock:
            if now < self._rest_until:
                return
            fresh = [s for s in shop_ids if self._due(s, now)]
            if first:
                self._queue = fresh + [s for s in self._queue if s not in fresh]
            else:
                self._queue += [s for s in fresh if s not in self._queue]
            self._queue = self._queue[:MAX_SHOPS * 2]
            if self._busy or not self._queue:
                return
            self._busy = True
        if self._background:
            threading.Thread(target=self._run, name="site-shop-vouchers", daemon=True).start()
        else:
            self._run()

    def _next(self) -> int | None:
        with self._lock:
            now = self._clock()
            while self._queue:
                shop_id = self._queue.pop(0)
                if self._due(shop_id, now):
                    return shop_id
            self._busy = False  # cùng khoá với _enqueue: shop xếp sau lúc này sẽ mở luồng mới
            return None

    def _run(self) -> None:
        try:
            n = 0
            while (shop_id := self._next()) is not None:
                if n:
                    self._sleep(random.uniform(GAP_MIN, GAP_MAX))
                n += 1
                try:
                    found = parse(self._fetch(shop_id))
                    with self._lock:
                        self._shops[shop_id] = (self._clock(), True, found)
                except Exception as exc:
                    reason = str(exc) or type(exc).__name__
                    with self._lock:
                        self._shops[shop_id] = (self._clock(), False, self._shops.get(shop_id, (0, False, []))[2])
                    if any(mark in reason.lower() for mark in BLOCKED):
                        with self._lock:
                            self._rest_until = self._clock() + COOLDOWN
                        logger.warning("[Site] mã shop: cầu nối báo chặn (%s), nghỉ %s giờ", reason[:60], COOLDOWN // 3600)
                        with self._lock:
                            self._queue.clear()
                        return
                    logger.warning("[Site] mã shop %s lỗi: %s", shop_id, reason[:80])
                self._write()
        finally:
            with self._lock:
                self._busy = False
            self._write()

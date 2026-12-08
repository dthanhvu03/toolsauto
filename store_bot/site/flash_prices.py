"""Giá Flash thật qua ChoCode (PLAN-206; chủ bot chọn mức A ngày 08/12).

Giá / % của AddLiveTag bị xáo cho máy chủ mình nên thẻ Flash ẩn giá (PLAN-205 §10). ChoCode `get_product_info_batch`
trả giá Shopee đang bán; trong khung Flash đó chính là giá Flash (thử 08/12 khung 15–17h: 3/5 món mang mã khung).

Mức A: mỗi khung đang diễn ra tra MỘT lần lúc mở, mỗi lượt gọi 50 món (705 món = 15 lượt, ~75 lượt / ngày). Khung
sắp mở không tra (chưa có giá Flash). Lỗi giữa chừng thì giữ phần đã có, thử lại sau RETRY, tối đa MAX_TRIES lần mỗi
khung. Ghi tệp đệm để restart không tra lại khung đang chạy.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from cashback_bot.chocode import ChoCodePrices, parse, strike
from cashback_bot.price_watch import PriceWatchError
from store_bot.site.flash import FlashFeed, FlashSlot

logger = logging.getLogger("store_bot")

CACHE_PATH = Path(__file__).resolve().parents[2] / "storage/db/config/site_flash_prices.json"
MAX_ITEMS = 1000  # chặn trên 20 lượt / khung
RETRY = 10 * 60
MAX_TRIES = 3
PAUSE = 6.5  # ChoCode 10 lượt / phút: 08/12 lượt đầu dừng ở lô thứ 11


@dataclass(frozen=True)
class FlashPrice:
    price: int
    strike: int
    in_stock: bool
    at: float  # epoch giây lúc tra


def chocode_quote(api_key: str) -> Callable[[list[tuple[int, int]]], Iterator[dict[int, tuple[int, int, bool]]]]:
    """Hàm tra theo lô: mỗi lô (50 món, 1 lượt) trả {item_id: (giá, giá gạch, còn hàng)}."""
    client = ChoCodePrices(api_key)

    def quote(pairs: list[tuple[int, int]]) -> Iterator[dict[int, tuple[int, int, bool]]]:
        for rows in client.batches(pairs):
            found = {}
            for row in rows:
                if parsed := parse(row):
                    item_id, point = parsed
                    found[item_id] = (point.price, strike(row), point.in_stock is not False)
            yield found

    return quote


def live_slot(feed: FlashFeed, now: float) -> FlashSlot | None:
    return next((s for s in feed.slots if s.start <= now and (s.end is None or now < s.end)), None)


class FlashPrices:
    def __init__(self, quote: Callable[[list[tuple[int, int]]], Iterable[dict[int, tuple[int, int, bool]]]] | None,
                 cache_path: Path | None = CACHE_PATH, clock: Callable[[], float] = time.time,
                 background: bool = True, pause: float = PAUSE):
        self._quote, self._cache_path, self._clock, self._background = quote, cache_path, clock, background
        self._pause = pause
        self._lock = threading.Lock()
        self._busy = False
        self._slot, self._tries, self._last, self._done = 0, 0, 0.0, False
        self._prices: dict[int, FlashPrice] = {}
        self._read()

    def _read(self) -> None:
        if self._cache_path is None or not self._cache_path.exists():
            return
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8"))
            self._slot, self._tries = int(data["slot"]), int(data["tries"])
            self._last, self._done = float(data["last"]), bool(data["done"])
            self._prices = {int(k): FlashPrice(int(v[0]), int(v[1]), bool(v[2]), float(v[3]))
                            for k, v in data["prices"].items()}
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            logger.warning("[Site] tệp đệm giá Flash hỏng: %s", type(exc).__name__)

    def _write(self) -> None:
        if self._cache_path is None:
            return
        with self._lock:
            data = {"slot": self._slot, "tries": self._tries, "last": self._last, "done": self._done,
                    "prices": {str(k): [p.price, p.strike, p.in_stock, p.at] for k, p in self._prices.items()}}
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            tmp.replace(self._cache_path)
        except OSError as exc:
            logger.warning("[Site] không ghi được tệp đệm giá Flash: %s", type(exc).__name__)

    def get(self, item_id: int, slot_start: int) -> FlashPrice | None:
        """Giá đã tra của món trong khung `slot_start` (khung khác / chưa tra: None)."""
        with self._lock:
            return self._prices.get(item_id) if self._slot == slot_start else None

    def want(self, feed: FlashFeed) -> None:
        """Khung đang diễn ra chưa tra thì tra trong luồng nền (một lần mỗi khung)."""
        if self._quote is None:
            return
        now = self._clock()
        slot = live_slot(feed, now)
        if slot is None or not slot.items:
            return
        with self._lock:
            if slot.start != self._slot:
                self._slot, self._tries, self._last, self._done, self._prices = slot.start, 0, 0.0, False, {}
            if (self._busy or self._done or self._tries >= MAX_TRIES
                    or (self._tries and now - self._last < RETRY)):
                return
            self._busy = True
            self._tries += 1
            self._last = now
            todo = [(i.shop_id, i.item_id) for i in slot.items if i.item_id not in self._prices][:MAX_ITEMS]
        if self._background:
            threading.Thread(target=self._run, args=(slot.start, todo), name="site-flash-price", daemon=True).start()
        else:
            self._run(slot.start, todo)

    def _run(self, start: int, todo: list[tuple[int, int]]) -> None:
        done = False
        try:
            for found in self._quote(todo):
                at = self._clock()
                with self._lock:
                    if self._slot != start:
                        return
                    self._prices.update({k: FlashPrice(p, s, ok, at) for k, (p, s, ok) in found.items()})
                time.sleep(self._pause)  # lô kế chỉ gọi khi vòng lặp xin tiếp: ngủ ở đây để giãn lượt gọi
            done = True
        except PriceWatchError as exc:
            logger.warning("[Site] tra giá Flash lỗi: %s", exc)
        except Exception as exc:  # dữ liệu lạ: dừng lượt này, giữ phần đã có
            logger.warning("[Site] tra giá Flash lỗi: %s", type(exc).__name__)
        finally:
            with self._lock:
                if self._slot == start:
                    self._done = done
                self._busy = False
            self._write()

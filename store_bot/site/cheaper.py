"""«Mẫu giống, giá thấp hơn» trên thẻ deal (chủ bot yêu cầu 09/12): ChoCode `get_image_search_cheaper_options`.

Bộ luật lọc (giá, sao, lượt bán, cùng loại / cỡ / số món combo…) nằm ở `cashback_bot/similar.py`, dùng chung với nút
«🔎 Mẫu giống rẻ hơn» của Cashbot. Ở đây chỉ là luồng nền đọc các món deal trang chủ.

Chỉ một nguồn (cầu nối shopee-mcp không có tìm theo ảnh): ChoCode lỗi thì thẻ không hiện phần này, không ảnh hưởng gì
khác. Mỗi món một lượt gọi, luồng nền cách GAP giây (khoá dùng chung Cashbot, 10 lượt / phút), đọc lại sau REFRESH; báo
chặn / hết lượt → nghỉ COOLDOWN. Giá hiện là giá lúc đọc («~»); khách bấm thì Cashbot báo giá và tiền hoàn thật.
"""

from __future__ import annotations

import logging
import random
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from cashback_bot.similar import (COOLDOWN, REFRESH, RETRY, SITE_CACHE, Alt, Fetch, blocked, chocode_cheaper, fits,
                                  load_items, pick, same_amount, same_kind, save_items, still_cheaper)

__all__ = ["COOLDOWN", "REFRESH", "RETRY", "Alt", "Cheaper", "Want", "chocode_cheaper", "fits", "pick", "same_amount",
           "same_kind"]

logger = logging.getLogger("store_bot")

CACHE_PATH = SITE_CACHE
GAP = (20.0, 40.0)
MAX_ITEMS = 60


@dataclass(frozen=True)
class Want:
    shop_id: int
    item_id: int
    name: str
    price: int
    image: str  # link ảnh đầy đủ của deal


class Cheaper:
    def __init__(self, fetch: Fetch | None, cache_path: Path | None = CACHE_PATH, clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep, background: bool = True):
        self._fetch, self._cache_path, self._clock, self._sleep = fetch, cache_path, clock, sleep
        self._background = background
        self._lock = threading.Lock()
        self._busy = False
        self._rest_until, self._items = load_items(cache_path)  # deal → (lúc đọc, đọc được, giá deal lúc đọc, món)

    def _write(self) -> None:
        with self._lock:
            rest, items = self._rest_until, dict(self._items)
        save_items(self._cache_path, rest, items)

    def get(self, item_id: int, price: int, name: str = "") -> list[Alt] | None:
        """Món rẻ hơn deal giá `price` hiện tại (giá deal giảm thêm thì món không còn rẻ hơn bị bỏ). Lọc lại theo tên
        lúc hiển thị, để món lưu theo luật cũ không hiện sai. None = chưa so được (chưa đọc, hay chỉ đọc lỗi); [] = đã so,
        không có món giống nào rẻ hơn đáng tin."""
        with self._lock:
            hit = self._items.get(item_id)
        if hit is None or not (hit[1] or hit[3]):
            return None
        return still_cheaper(hit[3], price, name)

    def _due(self, want: Want, now: float) -> bool:
        hit = self._items.get(want.item_id)
        if hit is None:
            return True
        dropped = want.price < hit[2] * 0.8  # deal giảm thêm hơn 20%: món đã đọc có thể không còn rẻ hơn, đọc lại sớm
        return now - hit[0] >= (REFRESH if hit[1] and not dropped else RETRY)

    def want(self, wants: Iterable[Want]) -> None:
        """Deal chưa đọc / quá hạn → một luồng nền đọc lần lượt, giãn cách ngẫu nhiên."""
        if self._fetch is None:
            return
        now = self._clock()
        with self._lock:
            if self._busy or now < self._rest_until:
                return
            todo = list({w.item_id: w for w in wants if w.image and self._due(w, now)}.values())[:MAX_ITEMS]
            if not todo:
                return
            self._busy = True
        if self._background:
            threading.Thread(target=self._run, args=(todo,), name="site-cheaper", daemon=True).start()
        else:
            self._run(todo)

    def _run(self, todo: list[Want]) -> None:
        try:
            for n, want in enumerate(todo):
                if n:
                    self._sleep(random.uniform(*GAP))
                try:
                    alts = pick(self._fetch(want.image), want.shop_id, want.item_id, want.name, want.price)
                    with self._lock:
                        self._items[want.item_id] = (self._clock(), True, want.price, alts)
                except Exception as exc:
                    reason = str(exc) or type(exc).__name__
                    with self._lock:
                        old = self._items.get(want.item_id, (0, False, want.price, []))
                        self._items[want.item_id] = (self._clock(), False, old[2], old[3])
                    if blocked(reason):
                        with self._lock:
                            self._rest_until = self._clock() + COOLDOWN
                        logger.warning("[Site] món rẻ hơn: ChoCode báo chặn / hết lượt (%s), nghỉ %s giờ",
                                       reason[:60], COOLDOWN // 3600)
                        return
                    logger.warning("[Site] món rẻ hơn %s lỗi: %s", want.item_id, reason[:80])
                self._write()
        finally:
            with self._lock:
                self._busy = False
            self._write()

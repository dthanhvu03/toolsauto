"""Kho outfit «Tết này mặc gì?» cho trang /tet/mac-gi (PLAN-212): chỉ đọc `bot_state.tet_outfits` của Cashbot.

Cashbot (`cashback_bot/outfits.py`) đọc RSS bảng Pinterest, nhờ AI tách món, tìm món Shopee. Web không gọi Pinterest,
AI hay AddLiveTag. Chỉ hiện outfit có từ 2 món đã tìm được món Shopee. DB lỗi → kho rỗng, trang vẫn trả.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from cashback_bot import outfit_catalog as cashbot_outfits
from cashback_bot.deals import shopee_image
from store_bot.site.deals import clean_name

logger = logging.getLogger("store_bot")

CACHE_SECONDS = 60


@dataclass(frozen=True)
class OutfitItem:
    item_id: int
    shop_id: int
    name: str
    price: int
    rating: float
    sold_30d: int
    image: str

    @property
    def thumb(self) -> str:
        return self.image + "_tn" if re.search(r"/file/[\w-]+$", self.image) else self.image

    @property
    def product_url(self) -> str:
        return f"https://shopee.vn/product/{self.shop_id}/{self.item_id}"


@dataclass(frozen=True)
class Piece:
    kind: str
    name: str
    items: tuple[OutfitItem, ...]


@dataclass(frozen=True)
class Outfit:
    pin: str
    url: str
    image: str
    title: str
    board: str
    gender: str
    style: str
    colors: tuple[str, ...]
    occasions: tuple[str, ...]
    bodies: tuple[str, ...]
    summary: str
    pieces: tuple[Piece, ...]

    @property
    def total(self) -> int:
        """Giá cả bộ: món đầu (bán chạy nhất) của mỗi món trong bộ."""
        return sum(p.items[0].price for p in self.pieces if p.items)


def _item(raw: object) -> OutfitItem | None:
    if not isinstance(raw, dict):
        return None
    try:
        item = OutfitItem(int(raw["item_id"]), int(raw["shop_id"]), clean_name(str(raw.get("name") or "")),
                          int(raw["price"]), float(raw.get("rating") or 0), int(raw.get("sold_30d") or 0),
                          shopee_image(raw.get("image")))
    except (KeyError, TypeError, ValueError):
        return None
    return item if item.name and item.price > 0 else None


def _outfit(raw: dict) -> Outfit | None:
    if not raw.get("outfit") or raw.get("gender") not in cashbot_outfits.GENDERS:
        return None
    image = cashbot_outfits.pin_image(str(raw.get("image") or ""))
    found = re.fullmatch(r"\d{5,25}", str(raw.get("pin") or ""))
    if not image or not found:
        return None
    pieces = []
    for piece in raw.get("pieces") if isinstance(raw.get("pieces"), list) else []:
        if not isinstance(piece, dict) or piece.get("kind") not in cashbot_outfits.KINDS:
            continue
        items = tuple(i for i in map(_item, piece.get("items") or []) if i)
        if items:
            pieces.append(Piece(piece["kind"], str(piece.get("name") or "")[:60], items))
    if len(pieces) < 2:
        return None
    pick = lambda key, allowed: tuple(v for v in raw.get(key) or [] if v in allowed)
    return Outfit(found.group(0), f"https://www.pinterest.com/pin/{found.group(0)}/", image,
                  str(raw.get("title") or "")[:160], str(raw.get("board") or "")[:60], raw["gender"],
                  raw.get("style") if raw.get("style") in cashbot_outfits.STYLES else "",
                  pick("colors", cashbot_outfits.COLORS), pick("occasions", cashbot_outfits.OCCASIONS),
                  pick("bodies", cashbot_outfits.BODIES), str(raw.get("summary") or "")[:200], tuple(pieces))


def read_outfits(db_path: str) -> tuple[Outfit, ...]:
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error as exc:
        logger.warning("[Site] không mở được kho outfit: %s", exc)
        return ()
    try:
        row = conn.execute("SELECT value FROM bot_state WHERE key = ?", (cashbot_outfits.STORE_KEY,)).fetchone()
    except sqlite3.Error as exc:
        logger.warning("[Site] không đọc được kho outfit: %s", exc)
        return ()
    finally:
        conn.close()
    try:
        data = json.loads(row[0]) if row and row[0] else {}
    except ValueError:
        return ()
    found = [o for o in (_outfit(v) for v in data.values() if isinstance(v, dict)) if o] if isinstance(data, dict) else []
    return tuple(sorted(found, key=lambda o: o.pin, reverse=True))  # mã pin lớn hơn là pin mới hơn


class OutfitSource:
    """Đọc kho outfit, giữ kết quả CACHE_SECONDS giây."""

    def __init__(self, db_path: str, clock: Callable[[], float] = time.monotonic):
        self._db_path = db_path
        self._clock = clock
        self._lock = threading.Lock()
        self._cached: tuple[float, tuple[Outfit, ...]] | None = None

    def get(self) -> tuple[Outfit, ...]:
        with self._lock:
            moment = self._clock()
            if self._cached is None or moment - self._cached[0] >= CACHE_SECONDS:
                self._cached = (moment, read_outfits(self._db_path))
            return self._cached[1]

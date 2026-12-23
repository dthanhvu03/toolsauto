"""Ba món AI Pass Store được mời trên Threads. Chỉ đọc store.sqlite."""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from toolsauto.features.threads.growth.conversions import store_db


@dataclass(frozen=True)
class LiveOffer:
    key: str
    product_id: int
    name: str
    price: int


def _plain(value: str) -> str:
    text = unicodedata.normalize("NFKD", (value or "").lower().replace("đ", "d"))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def _matches(key: str, name: str) -> bool:
    if key == "capcut":
        return "capcut" in name and "7d" in name.split()
    if key == "muse":
        return "muse" in name and "1b" in name.split() and any(token.startswith("bh") for token in name.split())
    if key == "gemini":
        return "gemini" in name and "plus" in name and "6m" in name.split()
    return False


def price_of(key: str, path: Path | None = None) -> int | None:
    offer = find_offer(key, path)
    return offer.price if offer else None


def sellable(key: str, path: Path | None = None) -> bool:
    return find_offer(key, path) is not None


def supplier_wallets(conn: sqlite3.Connection) -> dict[str, int]:
    """Số dư ví từng nguồn hàng của AI Store: {mã nguồn: đồng}. Khoá state theo apps/store/suppliers.py."""
    wallets = {}
    for row in conn.execute("SELECT key, value FROM state WHERE key = 'upstream_balance' OR key LIKE 'upstream_balance:%'"):
        if str(row["value"]).isdigit():
            wallets[row["key"].partition(":")[2] or "fatcat"] = int(row["value"])
    return wallets


def find_offer(key: str, path: Path | None = None) -> LiveOffer | None:
    """Món còn bán được: đang mở, còn hàng, ví nguồn của món đủ giá vốn."""
    db_path = path or store_db()
    try:
        uri = f"file:{db_path}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as conn:
            conn.row_factory = sqlite3.Row
            wallets = supplier_wallets(conn)
            rows = conn.execute("SELECT * FROM products").fetchall()
    except (OSError, sqlite3.Error, ValueError, TypeError):
        return None
    chosen: LiveOffer | None = None
    for row in rows:
        name = _plain(row["name"] or "")
        if not _matches(key, name):
            continue
        cost = row["upstream_cost"]
        stock = row["upstream_stock"] or 0
        if not row["active"] or not row["upstream_available"] or stock <= 0:
            continue
        wallet = wallets.get(row["supplier"] if "supplier" in row.keys() else "fatcat")
        if cost is None or wallet is None or int(cost) > wallet or int(row["price"] or 0) <= 0:
            continue
        offer = LiveOffer(key, int(row["id"]), str(row["name"]), int(row["price"]))
        if chosen is None or offer.product_id < chosen.product_id:
            chosen = offer
    return chosen

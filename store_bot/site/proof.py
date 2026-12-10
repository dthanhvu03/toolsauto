"""Số liệu thật của Cashbot cho trang chủ (PLAN-208): người dùng, link đã tạo, đơn đã ghi nhận, mức rút tối thiểu.

Đọc DB Cashbot chế độ chỉ đọc, giữ trong bộ nhớ TTL giây. Lỗi đọc thì trả lần đọc trước (hoặc None: trang ẩn dải số).
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from cashback_bot.wallet import DEFAULT_MIN_WITHDRAW, KEY_MIN_WITHDRAW

log = logging.getLogger(__name__)

TTL = 600


@dataclass(frozen=True)
class Proof:
    users: int  # Telegram + Zalo (Zalo lưu id âm cùng bảng)
    links: int  # link mua bot đã tạo
    orders: int  # đơn đã ghi nhận hoàn
    paid_users: int  # số khách đã được chuyển tiền (chủ bot 10/12: hiện số khách, không hiện số tiền)
    min_withdraw: int


def read(db_path: str) -> Proof:
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=2) as conn:
        one = lambda sql: int(conn.execute(sql).fetchone()[0] or 0)  # noqa: E731
        state = conn.execute("SELECT value FROM bot_state WHERE key = ?", (KEY_MIN_WITHDRAW,)).fetchone()
        try:
            min_withdraw = int(state[0]) if state else DEFAULT_MIN_WITHDRAW
        except ValueError:
            min_withdraw = DEFAULT_MIN_WITHDRAW
        return Proof(one("SELECT COUNT(*) FROM telegram_users"), one("SELECT COUNT(*) FROM link_requests"),
                     one("SELECT COUNT(*) FROM cashback_entries"),
                     one("SELECT COUNT(DISTINCT telegram_user_id) FROM cashback_payouts WHERE status = 'paid_confirmed'"),
                     min_withdraw)


class ProofSource:
    def __init__(self, db_path: str, ttl: float = TTL, clock: Callable[[], float] = time.monotonic,
                 reader: Callable[[str], Proof] = read):
        self._db_path, self._ttl, self._clock, self._read = db_path, ttl, clock, reader
        self._cached: tuple[float, Proof | None] | None = None
        self._lock = threading.Lock()

    def get(self) -> Proof | None:
        now = self._clock()
        with self._lock:
            if self._cached and now - self._cached[0] < self._ttl:
                return self._cached[1]
            last = self._cached[1] if self._cached else None
            try:
                proof = self._read(self._db_path)
            except (sqlite3.Error, OSError) as exc:
                log.warning("proof: không đọc được DB Cashbot: %s", exc)
                proof = last
            self._cached = (now, proof)
            return proof

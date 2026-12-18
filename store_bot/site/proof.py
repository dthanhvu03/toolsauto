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
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median

from cashback_bot.metrics import public_counts
from cashback_bot.wallet import DEFAULT_MIN_WITHDRAW, KEY_MIN_WITHDRAW

log = logging.getLogger(__name__)

TTL = 600


@dataclass(frozen=True)
class Proof:
    users: int  # Telegram + Zalo (Zalo lưu id âm cùng bảng)
    links: int  # link mua đã tạo xong, không tính lượt bị từ chối hay chưa chọn mã
    orders: int  # đơn đã ghi nhận, không tính đơn huỷ / bị từ chối
    paid_users: int  # số khách đã được chuyển tiền (chủ bot 10/12: hiện số khách, không hiện số tiền)
    min_withdraw: int


def read(db_path: str) -> Proof:
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=2) as conn:
        state = conn.execute("SELECT value FROM bot_state WHERE key = ?", (KEY_MIN_WITHDRAW,)).fetchone()
        try:
            min_withdraw = int(state[0]) if state else DEFAULT_MIN_WITHDRAW
        except ValueError:
            min_withdraw = DEFAULT_MIN_WITHDRAW
        counts = public_counts(conn)  # cùng cách đếm với API đối soát (PLAN-223)
        log.info("proof: cập nhật số liệu công khai %s", counts)
        return Proof(counts["users"], counts["links"], counts["orders"], counts["paid_users"], min_withdraw)


@dataclass(frozen=True)
class Trust:
    """Số liệu chi trả cho trang /tin-cay. Chỉ tính lần rút ngân hàng đã xác nhận.

    Không có tổng tiền: chủ bot 15/12 chọn chỉ hiện số khách, như trang chủ."""

    paid_users: int
    payouts: int
    last_paid: datetime | None  # giờ VN
    median_seconds: float
    max_seconds: float


def read_trust(db_path: str) -> Trust:
    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True, timeout=2) as conn:
        rows = conn.execute("SELECT telegram_user_id, created_at, decided_at FROM cashback_payouts "
                            "WHERE status = 'paid_confirmed' AND decided_at IS NOT NULL").fetchall()
    moment = lambda s: datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)  # noqa: E731
    spans = [(moment(r[2]) - moment(r[1])).total_seconds() for r in rows]
    last = max((moment(r[2]) for r in rows), default=None)
    return Trust(len({r[0] for r in rows}), len(rows),
                 last.astimezone(timezone(timedelta(hours=7))) if last else None,
                 median(spans) if spans else 0, max(spans, default=0))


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

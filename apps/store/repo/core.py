"""Mở kết nối, giao dịch, nâng cấp bảng, state."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from store.repo.rows import _new_order_code
from store.repo.schema import ADDED_BACKFILL, ADDED_COLUMNS, POST_MIGRATE, SCHEMA
from store.stars_ledger import SCHEMA as STARS_SCHEMA
from store.suppliers import FATCAT, funds_key


class Core:
    def __init__(self, path: str, referral_links: dict[str, str] | None = None):
        self.path = path
        self.referral_links = referral_links or {}

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _tx(self, *, busy_timeout_ms: int | None = None) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            if busy_timeout_ms is not None:
                conn.execute(f"PRAGMA busy_timeout = {max(0, min(int(busy_timeout_ms), 15000))}")
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
        finally:
            conn.close()

    def migrate(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._read() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA + STARS_SCHEMA)
            for table, columns in ADDED_COLUMNS.items():
                have = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
                for column, ddl in columns.items():
                    if column not in have:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
                        if (table, column) in ADDED_BACKFILL:
                            conn.execute(ADDED_BACKFILL[(table, column)])
            conn.executescript(POST_MIGRATE)
        with self._tx() as conn:  # đơn có từ trước khi có mã riêng
            for row in conn.execute("SELECT id FROM orders WHERE code IS NULL").fetchall():
                conn.execute("UPDATE orders SET code = ? WHERE id = ?", (_new_order_code(conn), row["id"]))

    # ---------- state ----------

    def get_state(self, key: str) -> str | None:
        with self._read() as conn:
            row = conn.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_state(self, key: str, value: str) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO state(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def bump_state(self, key: str) -> None:
        """Bộ đếm: cộng một."""
        with self._tx() as conn:
            conn.execute("INSERT INTO state(key, value) VALUES (?, '1') ON CONFLICT(key) DO UPDATE SET "
                         "value = CAST(value AS INTEGER) + 1", (key,))

    def delete_state(self, key: str) -> None:
        with self._tx() as conn:
            conn.execute("DELETE FROM state WHERE key = ?", (key,))

    def states_with_prefix(self, prefix: str) -> dict[str, str]:
        """Mọi state có khoá bắt đầu bằng `prefix` — một truy vấn (dùng khoảng khoá, đi theo chỉ mục)."""
        with self._read() as conn:
            rows = conn.execute("SELECT key, value FROM state WHERE key >= ? AND key < ?",
                                (prefix, prefix + "\U0010ffff")).fetchall()
        return {row["key"]: row["value"] for row in rows}

    def upstream_funds(self, supplier: str = FATCAT) -> int | None:
        """Số dư ví nguồn lần đọc gần nhất (trừ dần theo đơn vừa đặt). None = chưa biết."""
        raw = self.get_state(funds_key(supplier))
        return int(raw) if raw and raw.lstrip("-").isdigit() else None

"""Khách, cộng tác viên, nguồn khách."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from store.pricing import decode as decode_rule
from store.repo.models import (
    CAMPAIGN_CODE_RE,
    CAMPAIGN_FIELDS,
    CAMPAIGN_MAX,
    CAMPAIGN_VALUE_RE,
    Product,
    StoreError,
    User,
    utcnow,
)
from store.repo.money import _sales_summary
from store.repo.rows import _move_money, _user


class Users:
    # ---------- users ----------

    def touch_user(self, user_id: int, username: str | None, first_name: str | None) -> User:
        now = utcnow()
        with self._tx() as conn:
            conn.execute(
                """INSERT INTO users(user_id, username, first_name, created_at, last_seen_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET username = excluded.username,
                       first_name = excluded.first_name, last_seen_at = excluded.last_seen_at, blocked_at = NULL""",
                (user_id, username, first_name, now, now),
            )
            return _user(conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone())

    def record_source(self, user_id: int, code: str) -> bool:
        """Ghi nguồn khách (mã ?start=, PLAN-153). Gọi khi khách mới /start lần đầu; đã có thì không ghi đè."""
        with self._tx() as conn:
            cur = conn.execute("INSERT OR IGNORE INTO state(key, value) VALUES (?, ?)", (f"src:{user_id}", code))
            return cur.rowcount == 1

    def save_campaign(self, code: str, fields: dict[str, str]) -> bool:
        """Web báo mã phiên → UTM (PLAN-260). Bản đầu giữ nguyên: mã đã có thì không ghi đè. Sai dạng thì bỏ."""
        if not CAMPAIGN_CODE_RE.fullmatch(code or ""):
            return False
        data = {k: fields[k] for k in CAMPAIGN_FIELDS if isinstance(fields.get(k), str) and CAMPAIGN_VALUE_RE.fullmatch(fields[k])}
        if "utm_source" not in data:
            return False
        data["at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._tx() as conn:
            count = conn.execute("SELECT COUNT(*) FROM state WHERE key >= 'utm:' AND key < 'utm;'").fetchone()[0]
            if count >= CAMPAIGN_MAX:
                return False
            cur = conn.execute("INSERT OR IGNORE INTO state(key, value) VALUES (?, ?)", (f"utm:{code}", json.dumps(data)))
            return cur.rowcount == 1

    def campaign(self, code: str) -> dict[str, str] | None:
        raw = self.get_state(f"utm:{code}") if CAMPAIGN_CODE_RE.fullmatch(code or "") else None
        try:
            return json.loads(raw) if raw else None
        except ValueError:
            return None

    def record_campaign_open(self, user_id: int, code: str, product_id: int | None) -> None:
        """Khách mở bot bằng link mang mã nguồn web (PLAN-260): lượt mở đầu tiên theo mã + lần chạm gần nhất của khách.
        Đơn đối chiếu sau bằng user_id + thời gian (không thêm cột vào bảng đơn, không đụng luồng trả tiền)."""
        if not CAMPAIGN_CODE_RE.fullmatch(code or ""):
            return
        value = json.dumps({"code": code, "product": product_id,
                            "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        with self._tx() as conn:
            conn.execute("INSERT OR IGNORE INTO state(key, value) VALUES (?, ?)", (f"utm_open:{code}:{int(user_id)}", value))
            conn.execute("INSERT INTO state(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                         (f"utm_last:{int(user_id)}", value))

    def mark_step(self, user_id: int, step: str, value: str) -> None:
        """PLAN-172: lần đầu khách tới một bước (product = xem món, confirm = chọn số lượng) — đếm phễu, chỉ ghi lần đầu."""
        with self._tx() as conn:
            conn.execute("INSERT OR IGNORE INTO state(key, value) VALUES (?, ?)", (f"step:{step}:{user_id}", value))

    def add_wake(self, user_id: int) -> None:
        """«🔔 Báo tôi khi shop mở» (PLAN-172): ghi khách chờ; shop mở lại thì bot nhắn rồi xoá."""
        self.set_state(f"wake:{user_id}", datetime.now(timezone.utc).isoformat(timespec="seconds"))

    def pop_wakes(self) -> list[int]:
        """Lấy và xoá mọi khách đang chờ shop mở (một giao dịch: không nhắn trùng)."""
        with self._tx() as conn:
            rows = conn.execute("SELECT key FROM state WHERE key >= 'wake:' AND key < 'wake;'").fetchall()
            conn.execute("DELETE FROM state WHERE key >= 'wake:' AND key < 'wake;'")
        return [int(r["key"][5:]) for r in rows]

    def source_counts(self, days: int = 7) -> list[tuple[str, int]]:
        """Khách mới theo nguồn trong `days` ngày gần nhất."""
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        with self._read() as conn:
            rows = conn.execute(
                """SELECT s.value, COUNT(*) AS n FROM state s
                   JOIN users u ON u.user_id = CAST(substr(s.key, 5) AS INTEGER)
                   WHERE s.key >= 'src:' AND s.key < 'src;' AND u.created_at >= ?
                   GROUP BY s.value ORDER BY n DESC, s.value LIMIT 6""",
                (since,),
            ).fetchall()
        return [(str(r[0]), int(r[1])) for r in rows]

    def get_user(self, user_id: int) -> User | None:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return _user(row) if row else None

    def find_user(self, ref: str) -> User | None:
        """@username (không phân biệt hoa thường) hoặc ID Telegram. Khách phải từng /start bot."""
        ref = (ref or "").strip()
        with self._read() as conn:
            if ref.lstrip("-").isdigit():
                row = conn.execute("SELECT * FROM users WHERE user_id = ?", (int(ref),)).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM users WHERE lower(username) = lower(?)", (ref.lstrip("@"),)
                ).fetchone()
        return _user(row) if row else None

    def set_ctv(self, user_id: int, bps: int) -> User | None:
        """Đặt mức giảm CTV (0 = thôi làm CTV). Trả khách sau khi đổi, None nếu chưa từng /start."""
        if not 0 <= bps <= 5_000:
            raise StoreError("bad_discount")
        with self._tx() as conn:
            conn.execute("UPDATE users SET ctv_bps = ? WHERE user_id = ?", (bps, user_id))
        return self.get_user(user_id)

    def raise_ctv(self, user_id: int, current: int, bps: int) -> bool:
        """Bot tự nâng mức CTV. Chỉ ghi khi mức vẫn là `current`: admin vừa đổi tay thì nhường admin."""
        with self._tx() as conn:
            return conn.execute("UPDATE users SET ctv_bps = ? WHERE user_id = ? AND ctv_bps = ? AND ctv_bps > 0",
                                (bps, user_id, current)).rowcount == 1

    def ctv_tiers(self) -> list[tuple[int, int]]:
        """Mốc tự nâng admin đặt: [(doanh thu 30 ngày, mức giảm bps)], từ thấp tới cao. Rỗng = không tự nâng."""
        raw = self.get_state("ctv_tiers")
        return sorted((int(a), int(b)) for a, b in json.loads(raw)) if raw else []

    def set_ctv_tiers(self, tiers: list[tuple[int, int]]) -> None:
        self.set_state("ctv_tiers", json.dumps(sorted(tiers)))

    def set_ctv_rule(self, product_id: int, code: str | None) -> Product | None:
        """Đặt mức giảm CTV riêng của món; None = bỏ, theo mức từng người."""
        if code is not None and decode_rule(code) is None:
            raise StoreError("bad_discount")
        with self._tx() as conn:
            conn.execute("UPDATE products SET ctv_rule = ? WHERE id = ?", (code, product_id))
        return self.get_product(product_id)

    def ctv_list(self, days: int = 30) -> list[tuple[User, dict[str, int]]]:
        """Mọi CTV kèm số mua trong kỳ, người mua nhiều tiền đứng trước."""
        with self._read() as conn:
            users = [_user(r) for r in conn.execute("SELECT * FROM users WHERE ctv_bps > 0").fetchall()]
        return sorted(((u, self.buyer_stats(u.user_id, days)) for u in users), key=lambda x: -x[1]["revenue"])

    def buyer_stats(self, user_id: int, days: int = 30) -> dict[str, int]:
        """Đơn đã giao của một khách trong kỳ, mua trong bot lẫn qua API. Cách tính như stats()."""
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        with self._read() as conn:
            return _sales_summary(conn, "o.user_id = ? AND o.created_at >= ?", (user_id, since))

    def set_notify(self, user_id: int, on: bool) -> None:
        with self._tx() as conn:
            conn.execute("UPDATE users SET notify_off = ? WHERE user_id = ?", (0 if on else 1, user_id))

    def mark_blocked(self, user_id: int) -> None:
        with self._tx() as conn:
            conn.execute("UPDATE users SET blocked_at = ? WHERE user_id = ?", (utcnow(), user_id))

    def broadcast_targets(self) -> list[int]:
        """Khách nhận tin hàng mới: chưa tắt, chưa chặn bot."""
        with self._read() as conn:
            return [row["user_id"] for row in conn.execute(
                "SELECT user_id FROM users WHERE notify_off = 0 AND blocked_at IS NULL ORDER BY user_id"
            )]

    def adjust_balance(self, user_id: int, delta: int, note: str, by: str) -> int:
        with self._tx() as conn:
            return _move_money(conn, user_id, delta, "adjust", by, note)

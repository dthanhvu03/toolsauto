"""Nạp tiền và khoá API đại lý."""

from __future__ import annotations

import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from store.repo.models import (
    KEY_PREFIX,
    NAME_CODE_MATCH_DAYS,
    TOPUP_SCAN_RE,
    ApiKey,
    StoreError,
    Topup,
    hash_key,
    utcnow,
)
from store.repo.rows import _balance, _load_key, _move_money, _topup
from store.repo.sourcing import _coupon_level
from store.stars_ledger import vendor_hold
from store.suppliers import FATCAT
from store.transfer_note import random_note, squash


class Topups:
    # ---------- topups ----------

    def create_topup(self, user_id: int, amount: int, product_id: int | None = None,
                     quantity: int | None = None, unit_price: int | None = None, coupon: str | None = None,
                     extra: int = 0) -> Topup:
        with self._tx() as conn:
            if coupon:  # QR này giữ một lượt của mã cho tới khi trả / huỷ / quá hạn
                _coupon_level(conn, coupon, user_id, product_id, own_qr=True)
            if product_id is not None:
                product = conn.execute("SELECT upstream_id, supplier FROM products WHERE id=?", (product_id,)).fetchone()
                if (product and product['upstream_id'] is not None and product['supplier'] == FATCAT
                        and vendor_hold(conn)):
                    raise StoreError("vendor_reserved")
            taken = {squash(row["code"]) for row in conn.execute("SELECT code FROM topups WHERE code NOT LIKE 'NAP%'")}
            for _ in range(30):
                code = random_note()
                if squash(code) in taken:
                    continue
                try:
                    cur = conn.execute(
                        """INSERT INTO topups(user_id, code, amount, created_at, intent_product_id, intent_quantity,
                                              intent_unit_price, coupon, intent_extra)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (user_id, code, amount, utcnow(), product_id, quantity, unit_price, coupon, extra),
                    )
                except sqlite3.IntegrityError:
                    continue
                return _topup(conn.execute("SELECT * FROM topups WHERE id = ?", (cur.lastrowid,)).fetchone())
        raise StoreError("topup_code_exhausted")

    def find_pending_topup(self, user_id: int, amount: int, product_id: int | None, quantity: int | None,
                           max_age_sec: int, coupon: str | None = None) -> Topup | None:
        """Mã nạp còn chờ y hệt (cùng số tiền, cùng món) để khách bấm QR lại thì dùng lại, không đẻ mã mới."""
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=max_age_sec)).isoformat(timespec="seconds")
        with self._read() as conn:
            row = conn.execute(
                """SELECT * FROM topups WHERE user_id = ? AND status = 'pending' AND amount = ? AND created_at >= ?
                   AND intent_product_id IS ? AND intent_quantity IS ? AND coupon IS ? ORDER BY id DESC LIMIT 1""",
                (user_id, amount, cutoff, product_id, quantity, coupon),
            ).fetchone()
        return _topup(row) if row else None

    def latest_pending_topup(self, user_id: int) -> Topup | None:
        with self._read() as conn:
            row = conn.execute(
                "SELECT * FROM topups WHERE user_id = ? AND status = 'pending' ORDER BY id DESC LIMIT 1", (user_id,)
            ).fetchone()
        return _topup(row) if row else None

    def expire_topups(self, older_than_sec: int) -> list[int]:
        """Huỷ mã nạp chờ quá lâu, trả id các mã vừa huỷ. Tiền lỡ về mã quá hạn vẫn được cộng (confirm_topup)."""
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=older_than_sec)).isoformat(timespec="seconds")
        with self._read() as conn:
            if not conn.execute("SELECT 1 FROM topups WHERE status = 'pending' AND created_at < ? LIMIT 1",
                                (cutoff,)).fetchone():
                return []  # thường gặp: không mở giao dịch ghi
        with self._tx() as conn:
            ids = [r["id"] for r in conn.execute(
                "SELECT id FROM topups WHERE status = 'pending' AND created_at < ?", (cutoff,))]
            conn.executemany(
                "UPDATE topups SET status = 'cancelled', resolved_by = 'expired', resolved_at = ? WHERE id = ? "
                "AND status = 'pending'",
                [(utcnow(), i) for i in ids],
            )
            return ids

    def mark_topup_followed(self, topup_id: int) -> bool:
        """Ghi «bước sau khi cộng tiền đã có người lo». True = lần gọi này là lần đầu (dùng để nhận việc làm lại)."""
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE topups SET followed_up_at = ? WHERE id = ? AND status = 'paid' AND followed_up_at IS NULL",
                (utcnow(), topup_id),
            )
            return cur.rowcount > 0

    def unfollowed_topups(self, min_age_sec: int, max_age_sec: int) -> list[Topup]:
        """Mã đã cộng tiền mà bước sau đó chưa chạy xong, tuổi (tính từ lúc cộng) trong khoảng cho trước."""
        now = datetime.now(timezone.utc)
        newest = (now - timedelta(seconds=min_age_sec)).isoformat(timespec="seconds")
        oldest = (now - timedelta(seconds=max_age_sec)).isoformat(timespec="seconds")
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM topups WHERE status = 'paid' AND followed_up_at IS NULL "
                "AND resolved_at <= ? AND resolved_at > ? ORDER BY id",
                (newest, oldest),
            ).fetchall()
        return [_topup(row) for row in rows]

    def get_topup(self, topup_id: int) -> Topup | None:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM topups WHERE id = ?", (topup_id,)).fetchone()
        return _topup(row) if row else None

    def find_topup_in_text(self, text: str) -> Topup | None:
        """Tìm mã trong nội dung chuyển khoản (ngân hàng hay chèn dấu, viết thường, thêm tiền tố).

        Mã NAPxxxxxx cũ: dò cả lịch sử như trước. Mã tên người: chỉ mã chưa cộng (chờ / hết hạn / khách huỷ) trong
        ``NAME_CODE_MATCH_DAYS`` ngày; nhiều mã cùng nằm trong nội dung (tên này là đuôi tên kia) thì lấy mã dài nhất."""
        squashed = squash(text)
        with self._read() as conn:
            for code in TOPUP_SCAN_RE.findall(squashed):
                row = conn.execute("SELECT * FROM topups WHERE code = ?", (code,)).fetchone()
                if row:
                    return _topup(row)
            cutoff = (datetime.now(timezone.utc) - timedelta(days=NAME_CODE_MATCH_DAYS)).isoformat(timespec="seconds")
            rows = conn.execute(
                """SELECT * FROM topups WHERE code NOT LIKE 'NAP%' AND created_at >= ?
                   AND (status = 'pending' OR (status = 'cancelled' AND resolved_by IN ('user', 'expired')))""",
                (cutoff,),
            ).fetchall()
        hits = [row for row in rows if squash(row["code"]) in squashed]
        return _topup(max(hits, key=lambda row: len(squash(row["code"])))) if hits else None

    def note_sepay(self, ref: str) -> bool:
        """Ghi một giao dịch tiền vào. False = SePay gửi lại giao dịch cũ."""
        with self._tx() as conn:
            return conn.execute("INSERT OR IGNORE INTO sepay_events(ref, received_at) VALUES (?, ?)",
                                (ref, utcnow())).rowcount == 1

    def sepay_count_since(self, since: datetime) -> int:
        """Số giao dịch tiền vào từ ``since``. Gộp cả mã đã cộng trước khi có bảng ``sepay_events``."""
        start = since.astimezone(timezone.utc).isoformat(timespec="seconds")
        with self._read() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM (SELECT ref FROM sepay_events WHERE received_at >= ? UNION "
                "SELECT bank_ref FROM topups WHERE bank_ref LIKE 'sepay:%' AND resolved_at >= ?)", (start, start),
            ).fetchone()[0]

    def bank_ref_seen(self, bank_ref: str) -> bool:
        with self._read() as conn:
            return conn.execute("SELECT 1 FROM topups WHERE bank_ref = ?", (bank_ref,)).fetchone() is not None

    def pending_topups(self, limit: int = 20) -> list[Topup]:
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM topups WHERE status = 'pending' ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [_topup(row) for row in rows]

    def confirm_topup(self, topup_id: int, by: str, credited: int | None = None,
                      bank_ref: str | None = None) -> tuple[Topup, int, bool]:
        """Cộng tiền một lần. Trả (topup, số dư, có cộng mới không). Bấm lại / webhook gửi lại thì không cộng nữa."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM topups WHERE id = ?", (topup_id,)).fetchone()
            if row is None:
                raise StoreError("topup_not_found")
            already_used = bank_ref and conn.execute(
                "SELECT 1 FROM topups WHERE bank_ref = ?", (bank_ref,)
            ).fetchone()
            # Khách tự huỷ / mã quá 5 phút mà tiền vẫn về: vẫn cộng vào ví, nhưng bỏ ý định mua (khách có thể đã
            # chọn món khác). Mã admin huỷ thì không tự cộng.
            revived = row["status"] == "cancelled" and row["resolved_by"] in ("user", "expired")
            if (row["status"] != "pending" and not revived) or already_used:
                return _topup(row), _balance(conn, row["user_id"]), False
            amount = row["amount"] if credited is None else credited
            if amount <= 0:
                raise StoreError("bad_amount")
            conn.execute(
                """UPDATE topups SET status = 'paid', credited = ?, bank_ref = ?, resolved_by = ?, resolved_at = ?,
                          intent_product_id = CASE WHEN ? THEN NULL ELSE intent_product_id END
                   WHERE id = ?""",
                (amount, bank_ref, by, utcnow(), revived, topup_id),
            )
            balance = _move_money(conn, row["user_id"], amount, "topup", f"topup:{row['code']}", by)
            return _topup(conn.execute("SELECT * FROM topups WHERE id = ?", (topup_id,)).fetchone()), balance, True

    def cancel_topup(self, topup_id: int, by: str) -> bool:
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE topups SET status = 'cancelled', resolved_by = ?, resolved_at = ? WHERE id = ? AND status = 'pending'",
                (by, utcnow(), topup_id),
            )
            return cur.rowcount == 1

    # ---------- API keys ----------

    def issue_key(self, user_id: int, discount_bps: int) -> tuple[str, ApiKey]:
        """Cấp khóa mới, thu hồi khóa cũ của cùng người. Chỉ lưu hash: khóa thô trả về đúng một lần.
        Danh sách sản phẩm bị chặn được chép sang khóa mới để cấp lại không mở chặn."""
        raw = KEY_PREFIX + secrets.token_urlsafe(32)
        now = utcnow()
        with self._tx() as conn:
            if conn.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,)).fetchone() is None:
                raise StoreError("user_not_found")
            old_ids = [row["id"] for row in conn.execute(
                "SELECT id FROM api_keys WHERE user_id = ? AND active = 1", (user_id,)
            )]
            conn.execute("UPDATE api_keys SET active = 0, revoked_at = ? WHERE user_id = ? AND active = 1", (now, user_id))
            key_id = int(conn.execute(
                "INSERT INTO api_keys(user_id, key_hash, prefix, discount_bps, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, hash_key(raw), raw[:10], discount_bps, now),
            ).lastrowid)
            for old_id in old_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO api_key_blocks(key_id, product_id) SELECT ?, product_id FROM api_key_blocks WHERE key_id = ?",
                    (key_id, old_id),
                )
            return raw, _load_key(conn, key_id)

    def key_for_raw(self, raw: str) -> ApiKey | None:
        if not raw or not raw.startswith(KEY_PREFIX):
            return None
        with self._tx() as conn:
            row = conn.execute(
                "SELECT id FROM api_keys WHERE key_hash = ? AND active = 1", (hash_key(raw),)
            ).fetchone()
            if row is None:
                return None
            conn.execute("UPDATE api_keys SET last_used_at = ? WHERE id = ?", (utcnow(), row["id"]))
            return _load_key(conn, row["id"])

    def get_key(self, key_id: int) -> ApiKey | None:
        with self._read() as conn:
            return _load_key(conn, key_id)

    def list_keys(self) -> list[ApiKey]:
        with self._read() as conn:
            ids = [row["id"] for row in conn.execute("SELECT id FROM api_keys WHERE active = 1 ORDER BY id")]
            return [_load_key(conn, key_id) for key_id in ids]

    def revoke_key(self, key_id: int) -> bool:
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE api_keys SET active = 0, revoked_at = ? WHERE id = ? AND active = 1", (utcnow(), key_id)
            )
            return cur.rowcount == 1

    def set_discount(self, key_id: int, discount_bps: int) -> None:
        with self._tx() as conn:
            conn.execute("UPDATE api_keys SET discount_bps = ? WHERE id = ?", (discount_bps, key_id))

    def blocked_products(self, key_id: int) -> set[int]:
        with self._read() as conn:
            return {row["product_id"] for row in conn.execute(
                "SELECT product_id FROM api_key_blocks WHERE key_id = ?", (key_id,)
            )}

    def toggle_block(self, key_id: int, product_id: int) -> bool:
        """Đảo trạng thái chặn. Trả True nếu sau khi đảo là đang chặn."""
        with self._tx() as conn:
            cur = conn.execute(
                "DELETE FROM api_key_blocks WHERE key_id = ? AND product_id = ?", (key_id, product_id)
            )
            if cur.rowcount:
                return False
            conn.execute("INSERT INTO api_key_blocks(key_id, product_id) VALUES (?, ?)", (key_id, product_id))
            return True

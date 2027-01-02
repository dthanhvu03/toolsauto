"""Lấy hàng từ nguồn: đơn chờ, mua, hoàn, đồng bộ món."""

from __future__ import annotations

import json
import secrets
from datetime import datetime, timedelta, timezone

from store import referral
from store.repo.models import (
    AUTO_REFUND_NOTE,
    ORDER_SUPPLIER_SQL,
    WALLET_SQL,
    Order,
    Product,
    PurchaseJob,
    desc_own_key,
    desc_source_key,
    logger,
    utcnow,
)
from store.repo.money import _net_charge
from store.repo.rows import (
    _SOLD_SQL,
    _extra_upstream_id,
    _funded,
    _load_order,
    _load_product,
    _move_money,
    _product_supplier,
    _same_call,
    _shift_upstream_cache,
    _upstream_funds,
)
from store.repo.sourcing import _dearer, _fill_mains, _pick_source, _promos, _with_promo
from store.stars_ledger import vendor_hold
from store.suppliers import FATCAT, funds_key, label


class Purchases:
    # ---------- đơn lấy từ FatCat ----------

    def upstream_job(self, order_id: int) -> tuple[int, int, str] | None:
        """(id sản phẩm FatCat, số lượng, request_id) của đơn đang chờ; None nếu đơn đã xong / đang chờ ví."""
        with self._read() as conn:
            row = conn.execute(
                """SELECT p.upstream_id, o.quantity, o.upstream_request_id FROM orders o
                   JOIN products p ON p.id = o.product_id
                   WHERE o.id = ? AND o.status = 'pending' AND o.waiting_funds = 0""",
                (order_id,),
            ).fetchone()
        return (row[0], row[1], row[2]) if row else None

    def note_upstream_order(self, order_id: int, upstream_order_id: str | None) -> None:
        """Ghi mã đơn FatCat khi nguồn đã cấp mã nhưng hàng chưa về đủ. Không đổi trạng thái, không ghi account."""
        if not isinstance(upstream_order_id, str) or not upstream_order_id.strip():
            return
        code = upstream_order_id.strip()
        with self._tx() as conn:
            conn.execute(
                """UPDATE orders SET upstream_order_id = ?, updated_at = ?
                   WHERE id = ? AND status = 'pending'
                     AND (upstream_order_id IS NULL OR upstream_order_id = ?)""",
                (code, utcnow(), order_id, code),
            )

    def pending_upstream_orders(self, older_than_sec: int) -> list[int]:
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=older_than_sec)).isoformat(timespec="seconds")
        with self._read() as conn:
            return [row["id"] for row in conn.execute(
                """SELECT id FROM orders WHERE status = 'pending' AND waiting_funds = 0 AND upstream_state IS NULL
                   AND created_at <= ? ORDER BY id""",
                (cutoff,),
            )]

    def cleanup_state(self, now: float, keep_sec: int = 24 * 3600) -> int:
        """Dọn khoá state hết tác dụng (vòng nền gọi mỗi giờ). Trả số dòng đã xoá. Không đụng src:/menu_sent:/icon:/markup.
        - stuck_alerted:<đơn>, slow_told:<đơn> khi đơn hết chờ · topup_msg:<mã> khi mã nạp đã xong
        - announced:<món> / callme:<khách> / ask:<món>:<khách> (giá trị bắt đầu bằng thời điểm) cũ hơn keep_sec
        - await:<khách> (đang chờ gõ chữ) của khách không hoạt động quá keep_sec"""
        cutoff_iso = datetime.fromtimestamp(now - keep_sec, timezone.utc).isoformat(timespec="seconds")
        with self._tx() as conn:
            deleted = 0
            for sql, args in (
                ("""DELETE FROM state WHERE key >= 'stuck_alerted:' AND key < 'stuck_alerted;'
                    AND CAST(substr(key, 15) AS INTEGER) NOT IN (SELECT id FROM orders WHERE status = 'pending')""", ()),
                ("""DELETE FROM state WHERE key >= 'slow_told:' AND key < 'slow_told;'
                    AND CAST(substr(key, 11) AS INTEGER) NOT IN (SELECT id FROM orders WHERE status = 'pending')""", ()),
                ("""DELETE FROM state WHERE key >= 'topup_msg:' AND key < 'topup_msg;'
                    AND CAST(substr(key, 11) AS INTEGER) NOT IN (SELECT id FROM topups WHERE status = 'pending')""", ()),
                ("""DELETE FROM state WHERE ((key >= 'announced:' AND key < 'announced;')
                                            OR (key >= 'callme:' AND key < 'callme;')
                                            OR (key >= 'ask:' AND key < 'ask;'))
                    AND CAST(value AS REAL) < ?""", (now - keep_sec,)),
                ("""DELETE FROM state WHERE key >= 'await:' AND key < 'await;'
                    AND CAST(substr(key, 7) AS INTEGER) IN (SELECT user_id FROM users WHERE last_seen_at < ?)""",
                 (cutoff_iso,)),
            ):
                deleted += conn.execute(sql, args).rowcount
            return deleted

    def has_order_ref(self, user_id: int, client_ref: str) -> bool:
        with self._read() as conn:
            return conn.execute("SELECT 1 FROM orders WHERE user_id = ? AND client_ref = ?",
                                (user_id, client_ref)).fetchone() is not None

    def waiting_summary(self, supplier: str = FATCAT) -> tuple[int, int]:
        """(số đơn chờ ví của một nguồn, tổng vốn cần nạp) — một truy vấn, không tải cả đơn (vòng nền gọi mỗi 10 giây)."""
        with self._read() as conn:
            row = conn.execute(
                f"""SELECT COUNT(*), SUM(COALESCE(o.unit_cost, 0) * o.quantity) FROM orders o
                   WHERE o.status = 'pending' AND o.waiting_funds = 1 AND {ORDER_SUPPLIER_SQL} = ?""", (supplier,)
            ).fetchone()
        return int(row[0] or 0), int(row[1] or 0)

    # ---------- nguồn không có mã chống mua trùng (PLAN-230) ----------

    def order_supplier(self, order_id: int) -> str:
        with self._read() as conn:
            row = conn.execute(f"SELECT {ORDER_SUPPLIER_SQL} FROM orders o WHERE o.id = ?", (order_id,)).fetchone()
        return (row[0] if row else None) or FATCAT

    def claim_purchase(self, order_id: int) -> PurchaseJob | None:
        """Giữ quyền gửi lệnh mua cho đơn (bot và API là hai tiến trình). Chỉ một bên nhận được, chỉ khi đơn chưa từng
        gửi, và mỗi nguồn một lệnh tại một thời điểm để đối chiếu ví trước / sau không lẫn đơn khác."""
        with self._tx() as conn:
            row = conn.execute(
                """SELECT o.quantity, COALESCE(o.unit_cost, 0) AS cost, p.upstream_ref, p.supplier, p.needs,
                          o.customer_input FROM orders o
                   JOIN products p ON p.id = o.product_id
                   WHERE o.id = ? AND o.status = 'pending' AND o.waiting_funds = 0 AND o.upstream_state IS NULL""",
                (order_id,)).fetchone()
            if row is None or not row["upstream_ref"]:
                return None
            if conn.execute(f"SELECT 1 FROM orders o WHERE o.status = 'pending' AND o.upstream_state = 'calling' "
                            f"AND {ORDER_SUPPLIER_SQL} = ?", (row["supplier"],)).fetchone():
                return None
            conn.execute("UPDATE orders SET upstream_state = 'calling', upstream_call = ?, updated_at = ? WHERE id = ?",
                         (json.dumps({"at": utcnow()}), utcnow(), order_id))
        return PurchaseJob(row["upstream_ref"], int(row["quantity"]), int(row["cost"]), row["needs"], row["customer_input"])

    def release_purchase(self, order_id: int) -> None:
        """Chắc chắn chưa mua (chưa gửi lệnh, hoặc nguồn từ chối và ví không đổi): trả đơn về hàng chờ."""
        with self._tx() as conn:
            conn.execute("UPDATE orders SET upstream_state = NULL, upstream_call = NULL, updated_at = ? "
                         "WHERE id = ? AND status = 'pending' AND upstream_state = 'calling'", (utcnow(), order_id))

    def note_purchase(self, order_id: int, **info) -> None:
        """Ghi thêm dữ kiện của lượt mua (ví trước / sau, phản hồi gốc). Ghi trước khi xử lý để bot chết giữa chừng
        admin vẫn lấy lại được hàng."""
        with self._tx() as conn:
            row = conn.execute("SELECT upstream_call FROM orders WHERE id = ? AND status = 'pending'",
                               (order_id,)).fetchone()
            if row is not None:
                conn.execute("UPDATE orders SET upstream_call = ? WHERE id = ?",
                             (json.dumps({**json.loads(row[0] or "{}"), **info}, ensure_ascii=False), order_id))

    def mark_unclear(self, order_id: int, message: str) -> None:
        """Đã gửi lệnh mà không chắc kết quả: dừng hẳn, không tự mua lại, chờ admin."""
        self.note_purchase(order_id, message=message[:200])
        with self._tx() as conn:
            conn.execute("UPDATE orders SET upstream_state = 'unclear', updated_at = ? "
                         "WHERE id = ? AND status = 'pending' AND upstream_state IN ('calling', 'working')", (utcnow(), order_id))

    def mark_working(self, order_id: int, upstream_order_id: str, charged: int | None) -> None:
        """Nguồn đã nhận đơn, trừ tiền và đang làm tay: giữ mã đơn để bot tự hỏi lại (PLAN-284). Phần ví đang giữ chỗ
        bỏ luôn vì tiền đã trừ thật."""
        self.note_purchase(order_id, charged=charged, accepted_at=utcnow())
        with self._tx() as conn:
            conn.execute("UPDATE orders SET upstream_state = 'working', upstream_order_id = ?, funds_held = 0, updated_at = ? "
                         "WHERE id = ? AND status = 'pending' AND upstream_state = 'calling'",
                         (upstream_order_id, utcnow(), order_id))

    def working_orders(self) -> list[int]:
        """Đơn nguồn đang làm tay, kể cả đơn đã báo admin là chưa rõ mà nguồn có cấp mã (nguồn xong muộn vẫn tự giao)."""
        with self._read() as conn:
            return [r["id"] for r in conn.execute(
                "SELECT id FROM orders WHERE status = 'pending' AND upstream_order_id IS NOT NULL "
                "AND upstream_state IN ('working', 'unclear') ORDER BY id")]

    def is_working(self, order_id: int) -> bool:
        with self._read() as conn:
            return conn.execute("SELECT 1 FROM orders WHERE id = ? AND status = 'pending' AND upstream_state = 'working'",
                                (order_id,)).fetchone() is not None

    def stale_purchases(self, older_than_sec: int) -> list[int]:
        """Đơn kẹt ở bước gửi lệnh (bot bị tắt giữa chừng): không biết nguồn đã nhận chưa → coi là chưa rõ."""
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=older_than_sec)
        with self._read() as conn:
            rows = conn.execute("SELECT id, upstream_call FROM orders WHERE status = 'pending' "
                                "AND upstream_state = 'calling'").fetchall()
        stale = [r["id"] for r in rows if datetime.fromisoformat(json.loads(r["upstream_call"])["at"]) < cutoff]
        for order_id in stale:
            self.mark_unclear(order_id, "bot dừng khi đang gửi lệnh mua")
        return stale

    def unclear_call(self, order_id: int) -> dict | None:
        """Dữ kiện lượt mua của đơn đang chưa rõ kết quả; None nếu đơn không (còn) ở trạng thái đó."""
        with self._read() as conn:
            row = conn.execute("SELECT upstream_call FROM orders WHERE id = ? AND status = 'pending' "
                               "AND upstream_state = 'unclear'", (order_id,)).fetchone()
        return json.loads(row[0] or "{}") if row else None

    def purchase_call(self, order_id: int) -> dict:
        with self._read() as conn:
            row = conn.execute("SELECT upstream_call FROM orders WHERE id = ?", (order_id,)).fetchone()
        return json.loads(row[0] or "{}") if row else {}

    def unclear_orders(self) -> list[int]:
        with self._read() as conn:
            return [r["id"] for r in conn.execute(
                "SELECT id FROM orders WHERE status = 'pending' AND upstream_state = 'unclear' ORDER BY id")]

    def retry_unclear(self, order_id: int) -> bool:
        """Admin xác nhận mua lại: cho phép gửi lệnh thêm đúng một lần."""
        with self._tx() as conn:
            return conn.execute("UPDATE orders SET upstream_state = NULL, upstream_call = NULL, updated_at = ? "
                                "WHERE id = ? AND status = 'pending' AND upstream_state = 'unclear'",
                                (utcnow(), order_id)).rowcount == 1

    def hide_supplier(self, supplier: str) -> None:
        """Tắt nguồn: món của nguồn đó thôi bán ngay; giữ lại lựa chọn mở / ẩn và giá riêng cho lần bật sau."""
        with self._tx() as conn:
            conn.execute("UPDATE products SET upstream_available = 0, upstream_stock = 0 WHERE supplier = ? "
                         "AND upstream_id IS NOT NULL", (supplier,))

    def supplier_pending(self, supplier: str) -> int:
        with self._read() as conn:
            return int(conn.execute(f"SELECT COUNT(*) FROM orders o WHERE o.status = 'pending' AND {ORDER_SUPPLIER_SQL} = ?",
                                    (supplier,)).fetchone()[0])

    def supplier_cost(self, supplier: str) -> int:
        """Vốn đã dùng cho mọi đơn đã giao của một nguồn."""
        with self._read() as conn:
            return int(conn.execute(
                f"""SELECT SUM(COALESCE(o.unit_cost, 0) * {_SOLD_SQL}) FROM orders o
                    WHERE o.status IN ('done', 'partial') AND {WALLET_SQL} AND {ORDER_SUPPLIER_SQL} = ?""", (supplier,)).fetchone()[0] or 0)

    def waiting_orders(self) -> list[Order]:
        """Đơn khách đã trả, đang chờ admin nạp ví FatCat (cũ trước)."""
        with self._read() as conn:
            ids = [r["id"] for r in conn.execute(
                "SELECT id FROM orders WHERE status = 'pending' AND waiting_funds = 1 ORDER BY id")]
            return [_load_order(conn, order_id) for order_id in ids]

    def release_waiting(self, supplier: str = FATCAT) -> list[int]:
        """Ví nguồn đủ lại: mở các đơn chờ (cũ trước) vừa đủ số dư, giữ chỗ ví cho từng đơn. Trả id đơn được mở."""
        released = []
        if not self.waiting_summary(supplier)[0]:
            return released  # không giữ khoá ghi mỗi 10 giây khi chẳng có đơn chờ
        with self._tx() as conn:
            if supplier == FATCAT and vendor_hold(conn):
                return []
            funds = _upstream_funds(conn, supplier)
            if funds is None:
                return []
            for row in conn.execute(
                f"""SELECT o.id, o.quantity, COALESCE(o.unit_cost, 0) AS cost FROM orders o
                   WHERE o.status = 'pending' AND o.waiting_funds = 1 AND {ORDER_SUPPLIER_SQL} = ? ORDER BY o.id""",
                (supplier,),
            ).fetchall():
                need = row["cost"] * row["quantity"]
                if need > funds:
                    break  # giữ thứ tự: đơn trước chưa đủ thì đơn sau cũng chờ
                funds -= need
                conn.execute(
                    "UPDATE orders SET waiting_funds = 0, funds_held = ?, updated_at = ? WHERE id = ?",
                    (need, utcnow(), row["id"]),
                )
                released.append(row["id"])
            if released:
                conn.execute("UPDATE state SET value = ? WHERE key = ?", (str(funds), funds_key(supplier)))
        return released

    def wait_for_funds(self, order_id: int, request_id: str | None = None) -> tuple[Order, bool]:
        """FatCat báo 402 (ví shop thiếu, FatCat KHÔNG trừ tiền): giữ đơn chờ ví thay vì hoàn tiền.
        Đổi request_id mới vì id cũ đã bị từ chối. Trả (đơn, vừa chuyển sang chờ không).
        `request_id`: mã của lượt gọi vừa bị từ chối, xem `_same_call`. Phần giữ chỗ bỏ luôn, sổ nhớ ví để nguyên (thấp)
        tới lần đọc số dư thật kế tiếp."""
        with self._tx() as conn:
            cur = conn.execute(
                """UPDATE orders SET waiting_funds = 1, funds_held = 0, upstream_request_id = ?, updated_at = ?,
                          upstream_state = NULL, upstream_call = NULL
                   WHERE id = ? AND status = 'pending' AND waiting_funds = 0 AND (? IS NULL OR upstream_request_id = ?)""",
                (f"aps-{secrets.token_hex(8)}", utcnow(), order_id, request_id, request_id),
            )
            return _load_order(conn, order_id), cur.rowcount == 1

    def expire_waiting(self, older_than_sec: int) -> list[Order]:
        """Đơn chờ ví quá lâu (admin chưa nạp): tự hoàn đủ vào số dư khách. Trả các đơn vừa hoàn."""
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=older_than_sec)).isoformat(timespec="seconds")
        with self._read() as conn:
            rows = conn.execute(
                "SELECT id, user_id FROM orders WHERE status = 'pending' AND waiting_funds = 1 AND created_at < ?",
                (cutoff,),
            ).fetchall()
        done = []
        for row in rows:
            order = self.cancel_waiting(row["id"], row["user_id"], note=AUTO_REFUND_NOTE)
            if order is not None:
                done.append(order)
        return done

    def cancel_waiting(self, order_id: int, user_id: int, note: str = "khách huỷ khi chờ nhập hàng") -> Order | None:
        """Huỷ đơn đang chờ ví (khách bấm huỷ / quá hạn), hoàn đủ vào số dư. Đơn đã được mở lấy hàng thì không huỷ."""
        with self._tx() as conn:
            row = conn.execute(
                "SELECT * FROM orders WHERE id = ? AND user_id = ? AND status = 'pending' AND waiting_funds = 1",
                (order_id, user_id),
            ).fetchone()
            if row is None:
                return None
            _move_money(conn, user_id, row["total"], "refund", f"order:{order_id}", note)
            conn.execute(
                """UPDATE orders SET status = 'failed', refunded = ?, waiting_funds = 0, note = ?, updated_at = ?
                   WHERE id = ?""",
                (row["total"], note, utcnow(), order_id),
            )
            return _load_order(conn, order_id)

    def complete_upstream(self, order_id: int, items: list[str], upstream_order_id: str | None,
                          charged: int | None = None, upstream_refunded: int | None = None) -> tuple[Order, bool]:
        """Ghi hàng FatCat giao. Thiếu món nào hoàn tiền món đó cho khách. Chỉ chạy một lần mỗi đơn.

        `charged` là tổng FatCat đã trừ (trường price, tính cho cả đơn). Giao đủ thì giá vốn = price / số món.
        Giao thiếu thì chỉ ghi khi có số FatCat hoàn (`upstream_refunded`): vốn = (price − hoàn) / số món đã giao.
        Không chia hết, hoặc giao thiếu mà không có số hoàn: giữ giá vốn ước tính, không làm tròn mất đồng."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row["status"] != "pending":
                return _load_order(conn, order_id), False
            items = items[: row["quantity"]]
            conn.executemany("INSERT INTO order_items(order_id, content) VALUES (?, ?)",
                             [(order_id, item) for item in items])
            missing = row["quantity"] - len(items)
            refund = missing * row["unit_price"] if items else row["total"]  # không giao món nào: hoàn cả số cộng đơn lẻ
            status = "done" if not missing else ("partial" if items else "failed")
            unit_cost = row["unit_cost"]
            held = int(row["funds_held"] or 0)
            net = _net_charge(charged, upstream_refunded, missing, len(items))
            if net is not None:
                unit_cost = net // len(items)
                if held:
                    # Cache đang giữ giá catalog. Chênh với số FatCat thực trừ thì trả hoặc giữ thêm ngay,
                    # không đợi lần đọc số dư sau (lần đó có thể lỗi mạng).
                    _shift_upstream_cache(conn, held - net, _product_supplier(conn, row["product_id"]))
                    held = 0
            elif charged is not None and items:
                logger.warning(
                    "[Store] đơn %s giữ vốn ước tính %s: price=%s hoàn=%s giao=%s thiếu=%s",
                    order_id, row["unit_cost"], charged, upstream_refunded, len(items), missing,
                )
            if refund:
                _move_money(conn, row["user_id"], refund, "refund", f"order:{order_id}", f"thiếu {missing} món")
            conn.execute(
                """UPDATE orders SET status = ?, refunded = ?, upstream_order_id = ?, unit_cost = ?,
                          funds_held = ?, updated_at = ?, upstream_state = NULL, upstream_call = NULL WHERE id = ?""",
                (status, refund, upstream_order_id, unit_cost, held, utcnow(), order_id),
            )
            conn.execute(
                "UPDATE products SET upstream_stock = MAX(COALESCE(upstream_stock, 0) - ?, 0) WHERE id = ?",
                (len(items), row["product_id"]),
            )
            return _load_order(conn, order_id), True

    def switch_source(self, order_id: int, note: str, funded_only: bool = False, request_id: str | None = None) -> bool:
        """PLAN-258: nguồn vừa từ chối chắc chắn (không trừ tiền bên đó). Còn nguồn khác của cùng món thì chuyển đơn
        sang đó (khách giữ giá cũ, không hoàn tiền) và trả True; hết nguồn thì False để hoàn như cũ.
        Không bao giờ gọi khi chưa chắc nguồn cũ đã không lấy tiền.
        `funded_only`: đơn đang chờ nạp ví — chỉ chuyển khi nguồn mới đủ ví ngay; nguồn cũ không bị loại vĩnh viễn.
        `request_id`: mã của lượt gọi vừa bị từ chối, xem `_same_call`."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row is None or row["status"] != "pending" or row["upstream_state"] not in (None, "calling"):
                return False
            if not _same_call(row, request_id) or (funded_only and not row["waiting_funds"]):
                return False
            current = _load_product(conn, row["product_id"])
            main = _load_product(conn, current.fill_for or current.id) if current else None
            if main is None or main.id not in _fill_mains(conn):
                return False
            main = _with_promo(main, _promos(conn))
            before = set(json.loads(row["fill_tried"] or "[]"))
            tried = before if funded_only else before | {current.id}
            # PLAN-282: khách trả giá riêng / giá mã thấp hơn vốn của nguồn kia thì không chuyển sang đó (bán lỗ).
            dear = _dearer(conn, main, row["unit_price"])
            src = _pick_source(conn, main, row["quantity"], before | {current.id} | dear)
            if src is None:
                return False
            if funded_only and not _funded(conn, src, row["quantity"]):
                return False
            held = int(row["funds_held"] or 0)
            if held:
                _shift_upstream_cache(conn, held, current.supplier)  # nguồn cũ không trừ: trả phần đã giữ
            funds = _upstream_funds(conn, src.supplier) if src.cost else None
            waiting = funds is not None and funds < src.cost * row["quantity"]
            hold = src.cost * row["quantity"] if funds is not None and not waiting else 0
            if hold:
                conn.execute("UPDATE state SET value = ? WHERE key = ?", (str(funds - hold), funds_key(src.supplier)))
            conn.execute(
                """UPDATE orders SET product_id = ?, unit_cost = ?, upstream_request_id = ?, waiting_funds = ?,
                          funds_held = ?, upstream_state = NULL, upstream_call = NULL, upstream_order_id = NULL,
                          fill_tried = ?, note = ?, updated_at = ? WHERE id = ?""",
                (src.id, src.cost, f"aps-{secrets.token_hex(8)}", int(waiting), hold, json.dumps(sorted(tried)),
                 f"đổi nguồn: {note}"[:200], utcnow(), order_id))
        logger.info("[Store] đơn %s đổi nguồn: %s → món #%s (%s)", order_id, label(current.supplier), src.id, label(src.supplier))
        return True

    def rescue_waiting(self) -> list[int]:
        """Đơn chờ nạp ví của món có nhiều nguồn: nguồn khác đang đủ ví thì chuyển sang đó, khỏi bắt khách chờ."""
        with self._read() as conn:
            mains = _fill_mains(conn)
            if not mains:
                return []
            ids = [row["id"] for row in conn.execute(
                "SELECT o.id, COALESCE(p.fill_for, p.id) AS g FROM orders o JOIN products p ON p.id = o.product_id "
                "WHERE o.status = 'pending' AND o.waiting_funds = 1 ORDER BY o.id") if row["g"] in mains]
        return [i for i in ids if self.switch_source(i, "ví nguồn cũ thiếu", funded_only=True)]

    def fail_upstream(self, order_id: int, note: str, by_admin: bool = False,
                      request_id: str | None = None) -> tuple[Order, bool]:
        """Nguồn từ chối chắc chắn (không trừ tiền bên đó): hoàn đủ cho khách. Chỉ chạy một lần mỗi đơn.
        `by_admin`: admin bấm hoàn đơn nguồn thêm; không làm khi lệnh mua đang được gửi dở.
        `request_id`: mã của lượt gọi vừa bị từ chối, xem `_same_call`."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row["status"] != "pending":
                return _load_order(conn, order_id), False
            if by_admin and row["upstream_state"] == "calling":
                return _load_order(conn, order_id), False
            if not _same_call(row, request_id):
                return _load_order(conn, order_id), False
            held = int(row["funds_held"] or 0)
            if held:
                # FatCat không trừ tiền: trả lại phần vừa giữ, kẻo đơn sau bị chặn oan đến lần đọc số dư.
                _shift_upstream_cache(conn, held, _product_supplier(conn, row["product_id"]))
            _move_money(conn, row["user_id"], row["total"], "refund", f"order:{order_id}", note[:200])
            conn.execute(
                """UPDATE orders SET status = 'failed', refunded = ?, funds_held = 0, note = ?, updated_at = ?,
                          upstream_state = NULL, upstream_call = NULL WHERE id = ?""",
                (row["total"], note[:200], utcnow(), order_id),
            )
            return _load_order(conn, order_id), True

    def sync_upstream(self, rows: list[dict], price_fn, supplier: str = FATCAT,
                      refresh_description: bool = False) -> list[tuple[Product, int]]:
        """Cập nhật sản phẩm theo danh sách của một nguồn (mặc định FatCat); giá bán = price_fn(giá vốn, upstream_id).
        Trả [(sản phẩm, số tăng)] cho món vừa có thêm hàng.
        Món nguồn đó không trả về nữa thì ẩn (upstream_available = 0), không xoá để giữ lịch sử đơn.
        Nguồn khác FatCat: khớp theo `ref`; món mới để ẩn cho admin chọn mở; tên / mô tả chỉ ghi lần đầu để admin sửa được.
        `refresh_description` (TP, MITA): mô tả nguồn có chữ thì cập nhật mỗi lượt, trừ món admin đã tự sửa mô tả."""
        now = utcnow()
        restocked: list[tuple[Product, int]] = []
        with self._tx() as conn:
            seen: set[int] = set()
            for item in rows:
                ref = None if supplier == FATCAT else str(item["ref"])
                upstream_id = int(item["id"]) if ref is None else _extra_upstream_id(conn, supplier, ref)
                seen.add(upstream_id)
                cost = int(item.get("regular_price_vnd") or item["price_vnd"])
                stock = max(int(item.get("stock") or 0), 0)
                values = (str(item.get("name") or f"#{upstream_id}").strip(),
                          referral.apply(str(item.get("description") or "").strip(), self.referral_links),
                          price_fn(cost, upstream_id), cost, stock, item.get("max_quantity"), now)
                old = conn.execute(
                    "SELECT id, upstream_stock, upstream_available FROM products WHERE upstream_id = ?", (upstream_id,)
                ).fetchone()
                if item.get("stock_guess") and old is not None and old["upstream_available"] \
                        and old["upstream_stock"] is not None:
                    stock = int(old["upstream_stock"])  # nguồn không đọc được tồn lượt này: giữ số lần trước
                    values = (*values[:4], stock, *values[5:])
                if old is None:
                    conn.execute(
                        """INSERT INTO products(name, description, price, upstream_cost, upstream_stock, upstream_max,
                                                synced_at, upstream_id, created_at, supplier, upstream_ref, active)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (*values, upstream_id, now, supplier, ref, int(ref is None)),
                    )
                    conn.execute("UPDATE products SET needs = ? WHERE upstream_id = ?", (item.get("needs"), upstream_id))
                    continue
                product_id = old["id"]
                conn.execute("UPDATE products SET needs = ? WHERE id = ?", (item.get("needs"), product_id))
                conn.execute(
                    """UPDATE products SET name = ?, description = ?, price = ?, upstream_cost = ?, upstream_stock = ?,
                              upstream_max = ?, synced_at = ?, upstream_available = 1 WHERE id = ?""",
                    (*values, product_id),
                ) if ref is None else conn.execute(
                    """UPDATE products SET price = ?, upstream_cost = ?, upstream_stock = ?,
                              upstream_max = ?, synced_at = ?, upstream_available = 1 WHERE id = ?""",
                    (*values[2:], product_id),
                )
                if ref is not None and refresh_description and values[1]:
                    keys = desc_own_key(product_id), desc_source_key(product_id)
                    state = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM state WHERE key IN (?, ?)", keys)}
                    if state.get(keys[1], values[1]) != values[1]:  # bản dịch theo mô tả cũ: nguồn đã đổi cách dùng
                        logger.warning("[Store] món #%s: nguồn đổi mô tả, bỏ bản dịch cũ", product_id)
                        conn.execute("DELETE FROM state WHERE key IN (?, ?)", keys)
                        state = {}
                    if keys[0] not in state:
                        conn.execute("UPDATE products SET description = ? WHERE id = ?", (values[1], product_id))
                before = old["upstream_stock"] if old["upstream_available"] else 0
                if before is not None and stock > before:
                    restocked.append((_load_product(conn, product_id), stock - before))
            for row in conn.execute("SELECT id, upstream_id FROM products WHERE upstream_id IS NOT NULL AND supplier = ?",
                                    (supplier,)).fetchall():
                if row["upstream_id"] not in seen:
                    conn.execute("UPDATE products SET upstream_available = 0, upstream_stock = 0 WHERE id = ?", (row["id"],))
        return restocked

    def reprice_upstream(self, price_fn, supplier: str = FATCAT) -> int:
        """Tính lại giá bán mọi món của một nguồn từ giá vốn đã lưu (admin vừa đổi mức tăng giá). Trả số món đổi giá."""
        changed = 0
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, price, upstream_id, upstream_cost FROM products WHERE upstream_id IS NOT NULL "
                "AND upstream_cost IS NOT NULL AND supplier = ?", (supplier,)).fetchall()
            for row in rows:
                price = price_fn(row["upstream_cost"], row["upstream_id"])
                if price != row["price"]:
                    conn.execute("UPDATE products SET price = ? WHERE id = ?", (price, row["id"]))
                    changed += 1
        return changed

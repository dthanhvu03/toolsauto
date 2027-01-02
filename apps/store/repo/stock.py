"""Một món nhiều nguồn, kho, hàng dự trữ."""

from __future__ import annotations

from collections.abc import Iterable

from store import fill
from store.repo.models import STOCK_SQL, UNOPENED_TOLD, Order, Product, StoreError, clean_lines, utcnow
from store.repo.rows import _load_order, _load_product, _product, _stock, _upstream_funds
from store.repo.sourcing import (
    _backups,
    _failing,
    _fill_mains,
    _fill_margin,
    _margin_override,
    _promos,
    _reserves,
    _source,
    _state_prefix,
    _supplier_on,
    _take_reserve,
    _why_hidden,
    _with_promo,
    hidden_key,
)
from store.suppliers import FATCAT


class Stock:
    # ---------- một món, nhiều nguồn (PLAN-258) ----------

    def fill_sources(self, main_id: int) -> list[tuple[Product, bool]]:
        """Các nguồn của món chính (món chính trước), kèm nguồn đó bán được 1 món lúc này không."""
        with self._read() as conn:
            main = _load_product(conn, main_id)
            if main is None:
                return []
            main = _with_promo(main, _promos(conn))
            margin, on = _fill_margin(conn, main), _supplier_on(conn)
            rows = [main, *_backups(conn, main_id)]
            return [(p, fill.covers(main.name, p.name) and fill.usable(_source(p, main_id), main.price, margin, 1, on))
                    for p in rows]

    def fill_margin(self, main_id: int) -> tuple[int, bool]:
        """(lãi tối thiểu khi lấy ở nguồn dự phòng, admin có đặt riêng không)."""
        with self._read() as conn:
            main = _load_product(conn, main_id)
            return (_fill_margin(conn, main), _margin_override(conn, main_id) is not None) if main else (0, False)

    def set_fill_margin(self, main_id: int, value: int | None) -> None:
        if value is None:
            self.delete_state(fill.MARGIN_KEY.format(main_id))
        else:
            self.set_state(fill.MARGIN_KEY.format(main_id), str(max(int(value), 0)))

    def link_fill(self, main_id: int, backup_id: int) -> str | None:
        """Gắn món `backup_id` làm nguồn dự phòng của `main_id`, ẩn nó khỏi shop. Trả lý do nếu không gắn được."""
        with self._tx() as conn:
            main, backup = _load_product(conn, main_id), _load_product(conn, backup_id)
            if main is None or backup is None or main_id == backup_id:
                return "Không tìm thấy món."
            if main.upstream_id is None or backup.upstream_id is None:
                return "Chỉ ghép được món lấy từ nguồn (FatCat, TunoShop, TP, MITA)."
            if main.fill_for is not None:
                return "Món chính đang là nguồn dự phòng của món khác."
            if backup.fill_for is not None:
                return "Món này đã là nguồn dự phòng của món khác."
            if _backups(conn, backup_id):
                return "Món này đang có nguồn dự phòng riêng, gỡ ra trước."
            if main.needs or backup.needs:
                return "Món cần email / số điện thoại khách không ghép nguồn được."
            if not fill.covers(main.name, backup.name):
                return f"Không ghép: món này {fill.warranty(backup.name)}, món chính {fill.warranty(main.name)}."
            conn.execute("UPDATE products SET fill_for = ?, active = 0 WHERE id = ?", (main_id, backup_id))
        return None

    def unlink_fill(self, backup_id: int) -> None:
        """Gỡ nguồn dự phòng. Món vẫn ẩn; admin tự mở bán riêng nếu muốn."""
        with self._tx() as conn:
            conn.execute("UPDATE products SET fill_for = NULL WHERE id = ?", (backup_id,))

    def fill_suggestions(self) -> list[tuple[Product, Product]]:
        """Cặp (món chính, món nên gắn làm dự phòng): khác nguồn, cùng tên hàng, cùng số lượng và thời hạn.
        Món chính là món đang bán (ưu tiên FatCat). Cặp admin đã bỏ qua không gợi ý lại. Cặp mà nguồn dự phòng không còn
        đủ lãi tối thiểu thì không hiện (bot sẽ không bao giờ dùng); giá đổi đủ lãi thì tự hiện lại."""
        with self._read() as conn:
            rows = [_product(r) for r in conn.execute(
                f"SELECT p.*, {STOCK_SQL} FROM products p WHERE p.upstream_id IS NOT NULL AND p.fill_for IS NULL "
                "AND p.upstream_available = 1 AND p.needs IS NULL ORDER BY p.id")]
            skipped = {k.removeprefix("fill_no:") for k in _state_prefix(conn, "fill_no:")}
            mains_with = _fill_mains(conn)
            margins = {p.id: _fill_margin(conn, p) for p in rows if p.active}
        ordered = sorted(rows, key=lambda p: (not p.active, p.supplier != FATCAT, p.id))
        taken: set[int] = set()
        pairs: list[tuple[Product, Product]] = []
        for main in ordered:
            if main.id in taken or not main.active:  # món chính phải là món đang bán
                continue
            for other in ordered:
                if (other.id in taken or other.id == main.id or other.supplier == main.supplier
                        or other.id in mains_with or f"{main.id}:{other.id}" in skipped
                        or other.cost is None or other.cost + margins[main.id] > main.price
                        or not fill.same_goods(main.name, other.name) or not fill.covers(main.name, other.name)):
                    continue
                pairs.append((main, other))
                taken.update({main.id, other.id})
        return pairs

    # ---------- món đang ẩn ----------

    def hidden_why(self) -> dict[int, str]:
        """{id món đang ẩn: lý do ngắn}."""
        with self._read() as conn:
            notes = _state_prefix(conn, hidden_key(""))
            rows = conn.execute("SELECT id, supplier, upstream_id, upstream_available, fill_for FROM products WHERE active = 0")
            return {r["id"]: _why_hidden(r, notes.get(hidden_key(r["id"]))) for r in rows.fetchall()}

    def hidden_notes(self) -> dict[int, str]:
        """{id món có ghi quyết định ẩn: lý do, rỗng = admin bấm ẩn}. Món chưa ai quyết thì không có."""
        with self._read() as conn:
            return {int(k.removeprefix(hidden_key(""))): v.partition("|")[2] for k, v in _state_prefix(conn, hidden_key("")).items()}

    def working_suppliers(self) -> dict[str, int | None]:
        """{nguồn đang bật và không vừa hỏng đơn liên tiếp: số dư ví, None = chưa đọc được}."""
        with self._read() as conn:
            codes = [c for c in {FATCAT, *_supplier_on(conn)} if not _failing(conn, c)]
            return {c: _upstream_funds(conn, c) for c in codes}

    def unopened(self, told: bool = False) -> list[Product]:
        """Món của nguồn đang ẩn mà bán được ngay (còn hàng, có lãi) và chưa ai quyết ẩn. told=False: món chưa báo admin.
        Nguồn vừa hỏng đơn liên tiếp thì chưa mời mở bán: khách mua sẽ kẹt đơn."""
        with self._read() as conn:
            rows = [_product(r) for r in conn.execute(
                f"SELECT p.*, {STOCK_SQL} FROM products p WHERE p.active = 0 AND p.fill_for IS NULL "
                "AND p.upstream_id IS NOT NULL AND p.upstream_available = 1 ORDER BY p.id")]
            decided, seen = _state_prefix(conn, hidden_key("")), _state_prefix(conn, UNOPENED_TOLD)
            failing = {code for code in {p.supplier for p in rows} if _failing(conn, code)}
        return [p for p in rows if p.supplier not in failing and p.stock > 0 and p.cost is not None and p.price > p.cost
                and hidden_key(p.id) not in decided and (told or f"{UNOPENED_TOLD}{p.id}" not in seen)]

    def skip_fill(self, main_id: int, backup_id: int) -> None:
        self.set_state(f"fill_no:{main_id}:{backup_id}", "1")

    def add_stock(self, product_id: int, lines: Iterable[str]) -> tuple[int, int, int]:
        """Trả (số món thêm được, số món trùng bỏ qua, tồn kho sau khi thêm).
        Món nguồn ngoài: đây là hàng dự trữ, ghi kèm giá vốn; tài khoản đã giao cho khách hay đang nằm ở món khác thì bỏ."""
        items = clean_lines(lines)
        now = utcnow()
        with self._tx() as conn:
            product = conn.execute("SELECT upstream_id, upstream_cost FROM products WHERE id = ?", (product_id,)).fetchone()
            if product is None:
                raise StoreError("product_not_found")
            reserve = product["upstream_id"] is not None
            added = 0
            for content in items:
                if reserve and conn.execute(
                        "SELECT 1 FROM order_items WHERE content = ? UNION ALL SELECT 1 FROM stock_items WHERE content = ? "
                        "LIMIT 1", (content, content)).fetchone():
                    continue
                cur = conn.execute(
                    "INSERT OR IGNORE INTO stock_items(product_id, content, added_at, cost) VALUES (?, ?, ?, ?)",
                    (product_id, content, now, product["upstream_cost"] if reserve else None),
                )
                added += cur.rowcount
            stock = _stock(conn, product_id)
        return added, len(items) - added, stock

    # ---------- hàng dự trữ của món nguồn ngoài (PLAN-267) ----------

    def reserve_info(self, product_id: int) -> tuple[int, str | None]:
        """(số món dự trữ còn, lúc nhập món cũ nhất)."""
        with self._read() as conn:
            row = conn.execute("SELECT COUNT(*), MIN(added_at) FROM stock_items WHERE product_id = ? AND status = 'available'",
                               (product_id,)).fetchone()
        return int(row[0]), row[1]

    def reserve_counts(self) -> dict[int, int]:
        """{product_id: số món dự trữ đang bán} cho mọi món, một truy vấn."""
        with self._read() as conn:
            return {int(pid): int(n) for pid, n in conn.execute(
                "SELECT product_id, COUNT(*) FROM stock_items WHERE status = 'available' GROUP BY product_id")}

    def from_stock(self, order_id: int) -> bool:
        with self._read() as conn:
            row = conn.execute("SELECT from_stock FROM orders WHERE id = ?", (order_id,)).fetchone()
        return bool(row and row[0])

    def reserve_items(self, ids: Iterable[int] | None = None) -> list[dict]:
        """Từng tài khoản dự trữ: đang bán (mặc định), hoặc đúng các `ids` ở mọi trạng thái."""
        wanted = None if ids is None else [int(i) for i in ids]
        where = "s.status = 'available'" if wanted is None else f"s.id IN ({','.join('?' * len(wanted))})"
        with self._read() as conn:
            return [dict(row) for row in conn.execute(
                f"SELECT s.id, s.product_id, s.content, s.status, s.order_id, s.added_at, p.name FROM stock_items s "
                f"JOIN products p ON p.id = s.product_id WHERE p.upstream_id IS NOT NULL AND {where} ORDER BY s.id",
                wanted or ())]

    def stop_reserve(self, ids: Iterable[int]) -> list[int]:
        """Admin ngừng bán từng tài khoản. Chỉ tài khoản chưa giao; trả id vừa ngừng."""
        with self._tx() as conn:
            return [i for i in ids if conn.execute(
                "UPDATE stock_items SET status = 'removed' WHERE id = ? AND status = 'available'", (int(i),)).rowcount]

    def drop_reserve(self, product_id: int) -> int:
        """Admin gỡ hết hàng dự trữ còn lại (hàng chết). Giữ dòng trong DB để nhập lại file cũ không sống lại."""
        with self._tx() as conn:
            return conn.execute("UPDATE stock_items SET status = 'removed' WHERE product_id = ? AND status = 'available'",
                                (product_id,)).rowcount

    def serve_waiting(self, vet: frozenset[int] = frozenset(), checked: Iterable[int] = ()) -> list[Order]:
        """Đơn khách đã trả đang chờ nạp ví (chắc chắn chưa mua ở nguồn) mà có đủ hàng dự trữ: giao luôn, cũ trước.
        `vet`, `checked`: như `buy`; ném check_reserve thì chưa giao đơn nào."""
        checked = frozenset(checked)
        with self._read() as conn:
            if not _reserves(conn) or not conn.execute(
                    "SELECT 1 FROM orders WHERE status = 'pending' AND waiting_funds = 1 LIMIT 1").fetchone():
                return []
        served = []
        with self._tx() as conn:
            for row in conn.execute("SELECT * FROM orders WHERE status = 'pending' AND waiting_funds = 1 "
                                    "ORDER BY id").fetchall():
                current = _load_product(conn, row["product_id"])
                main = _load_product(conn, current.fill_for or current.id)
                cost = _take_reserve(conn, main, row["quantity"], row["id"], vet, checked)
                if cost is None:
                    continue
                conn.execute(
                    """UPDATE orders SET status = 'done', product_id = ?, unit_cost = ?, from_stock = 1, waiting_funds = 0,
                              upstream_request_id = NULL, upstream_state = NULL, upstream_call = NULL, note = NULL,
                              updated_at = ? WHERE id = ?""", (main.id, cost, utcnow(), row["id"]))
                served.append(_load_order(conn, row["id"]))
        return served

"""Mua hàng, đơn shop làm trực tiếp, tra đơn."""

from __future__ import annotations

import re
import secrets
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone

from store import customer_input
from store.repo.models import (
    LISTING_SQL,
    MADE,
    ORDER_CODE_RE,
    PAID_OUTSIDE_NOTE,
    SHOP_OPEN_STATUSES,
    SHOP_REFUND_NOTE,
    UNPAID,
    WRITE_OFF_NOTE,
    Order,
    SoldOrder,
    StoreError,
    ctv_price,
    utcnow,
)
from store.repo.money import _by_customer
from store.repo.rows import (
    _SOLD_ORDER_SQL,
    _SOLD_SQL,
    ORDER_GROUPS,
    _balance,
    _load_order,
    _load_product,
    _mark_shop_delivered,
    _move_money,
    _new_order_code,
    _order,
    _sold_order,
    _upstream_funds,
)
from store.repo.sourcing import (
    _coupon_kept,
    _coupon_level,
    _ctv_bps,
    _most_one_source,
    _own_price,
    _promised,
    _promos,
    _sale_unit,
    _shown,
    _source_for,
    _take_reserve,
    _with_promo,
)
from store.stars_ledger import vendor_hold
from store.suppliers import FATCAT, funds_key
from store.transfer_note import squash


class Orders:
    # ---------- orders ----------

    def buy(self, user_id: int, product_id: int, quantity: int, client_ref: str | None = None, *,
            discount_bps: int = 0, source: str = "bot", api_key_id: int | None = None,
            locked_unit_price: int | None = None, shown_unit_price: int | None = None,
            coupon: str | None = None, vet: frozenset[int] = frozenset(),
            checked: Iterable[int] = (), extra: int = 0) -> Order:
        """Trừ tiền + lấy hàng trong cùng một giao dịch. client_ref trùng thì trả lại đơn cũ, không mua lần hai.
        locked_unit_price: giá đã báo trên QR, bán đúng giá đó dù giá đã tăng (mã giảm giá đã xét lúc tạo QR).
        shown_unit_price: giá trên màn xác nhận; giá thật cao hơn thì ném price_changed, chưa trừ gì.
        vet: các món phải kiểm tra acc trước khi giao; sắp giao acc dự trữ chưa có trong `checked` thì ném check_reserve
        kèm số các acc đó, chưa trừ gì (PLAN-275).
        extra: số đã cộng vào QR của đơn lẻ (PLAN-289); nằm trong `total`, không nằm trong `unit_price`."""
        checked = frozenset(checked)
        if quantity < 1:
            raise StoreError("bad_quantity")
        with self._tx() as conn:
            if client_ref:
                row = conn.execute(
                    "SELECT id FROM orders WHERE user_id = ? AND client_ref = ?", (user_id, client_ref)
                ).fetchone()
                if row:
                    return _load_order(conn, row["id"], replayed=True)
            raw = _load_product(conn, product_id)
            if raw is None:
                raise StoreError("product_not_found")
            raw = _with_promo(raw, _promos(conn))  # nguồn dự phòng cũng phải còn lãi so với giá khuyến mãi
            product = _shown(conn, raw)  # món chính có nguồn dự phòng: còn bán nếu một nguồn còn
            if not product.on_sale or product.fill_for is not None:
                raise StoreError("product_inactive")
            if (product.contact_only or product.needs) and source != "bot":
                raise StoreError("contact_only")
            given = None
            if product.needs:
                row = conn.execute("SELECT value FROM state WHERE key = ?",
                                   (customer_input.key(user_id, product_id),)).fetchone()
                given = customer_input.clean(product.needs, row["value"]) if row else None
                if given is None:
                    raise StoreError("need_input")
            if api_key_id is not None and conn.execute(
                "SELECT 1 FROM api_key_blocks WHERE key_id = ? AND product_id = ?", (api_key_id, product_id)
            ).fetchone():
                raise StoreError("product_blocked")
            # PLAN-258: hàng lấy ở nguồn rẻ nhất còn bán được (`src`); khách vẫn trả giá của món chính.
            # PLAN-267: đủ hàng dự trữ thì giao từ đó, không gọi nguồn và không đụng ví nguồn.
            level = None
            if coupon and not locked_unit_price:
                level = _coupon_level(conn, coupon, user_id, product_id, own_qr=True)
            elif coupon and not _coupon_kept(conn, coupon, user_id):
                coupon = locked_unit_price = None  # QR đã huỷ / quá hạn rồi mới trả, lượt mã không còn: bán giá thường
            own = _own_price(conn, user_id, product_id) if source == "bot" else None
            cap = _promised(conn, product, quantity, own, coupon, level, locked_unit_price)
            # đã kiểm acc cho đơn này thì không tung đồng xu lại, để tỉ lệ trộn hai nơi vẫn 50/50
            src, from_stock, basis = _source_for(conn, raw, quantity, toss=not checked, cap=cap)
            if src is None:  # không nguồn nào một mình đủ số này: báo số nhiều nhất một nguồn còn giao được
                raise StoreError("out_of_stock", available=max(_most_one_source(conn, raw), product.reserve))
            if src.stock < quantity and not product.contact_only:
                raise StoreError("out_of_stock", available=max(src.stock, product.reserve))
            upstream = src.upstream_id is not None and not from_stock
            if upstream and not src.available:  # nguồn tắt / ngừng bán, chỉ còn hàng dự trữ mà không đủ số này
                raise StoreError("out_of_stock", available=product.reserve)
            if upstream and src.supplier == FATCAT and vendor_hold(conn):
                raise StoreError("vendor_reserved")
            funds = _upstream_funds(conn, src.supplier) if upstream and src.cost else None
            # Ví FatCat không đủ nhập: vẫn bán, nhưng giữ đơn chờ admin nạp ví — không gọi FatCat để khỏi bị 402
            # rồi hoàn tiền bắt khách mua lại (sự cố 04/11 đơn #2 #3).
            waiting = funds is not None and funds < src.cost * quantity
            held = src.cost * quantity if funds is not None and not waiting else 0
            if src.max_quantity and quantity > src.max_quantity:
                raise StoreError("bad_quantity", max=src.max_quantity)
            # đọc mức CTV ngay trong giao dịch: màn cũ hay QR cũ cũng ra đúng mức hiện tại
            ctv = _ctv_bps(conn, user_id) if source == "bot" else 0
            unit, full, floor = _sale_unit(product, basis, from_stock, quantity, discount_bps, ctv, level, own)
            if locked_unit_price:
                unit = max(min(unit, locked_unit_price), floor)  # giá giảm sau khi tạo QR thì khách được giá mới
            if shown_unit_price is not None and unit > shown_unit_price:
                raise StoreError("price_changed")
            coupon_off = (full - unit) * quantity if coupon else 0
            total = unit * quantity + extra
            balance = _balance(conn, user_id)
            if balance < total:
                raise StoreError("insufficient_balance", need=total, balance=balance)
            now = utcnow()
            # request_id ngẫu nhiên: DB có bị làm lại thì id đơn lặp lại cũng không đụng đơn cũ bên FatCat.
            request_id = f"aps-{secrets.token_hex(8)}" if upstream else None
            order_id = int(conn.execute(
                """INSERT INTO orders(user_id, product_id, product_name, quantity, unit_price, total, source,
                                      api_key_id, client_ref, created_at, status, upstream_request_id, updated_at,
                                      unit_cost, waiting_funds, funds_held, ctv_bps, from_stock, coupon, coupon_off, code,
                                      customer_input)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (user_id, src.id, product.name, quantity, unit, total, source, api_key_id, client_ref, now,
                 "shop" if product.contact_only else "pending" if upstream else "done", request_id, now, src.cost, int(waiting), held, ctv,
                 int(from_stock), coupon if coupon_off > 0 else None, coupon_off, _new_order_code(conn), given),
            ).lastrowid)
            if given is not None:  # mỗi lần nhập dùng cho một đơn: lần sau mua hộ người khác không dính email cũ
                conn.execute("DELETE FROM state WHERE key = ?", (customer_input.key(user_id, product_id),))
            if from_stock:
                _take_reserve(conn, raw, quantity, order_id, vet, checked)
            elif not upstream and not product.contact_only:
                item_ids = [row["id"] for row in conn.execute(
                    "SELECT id FROM stock_items WHERE product_id = ? AND status = 'available' ORDER BY id LIMIT ?",
                    (product_id, quantity),
                )]
                conn.executemany(
                    "UPDATE stock_items SET status = 'sold', order_id = ?, sold_at = ? WHERE id = ? AND status = 'available'",
                    [(order_id, now, item_id) for item_id in item_ids],
                )
                conn.execute(
                    "INSERT INTO order_items(order_id, content) SELECT ?, content FROM stock_items WHERE order_id = ? ORDER BY id",
                    (order_id, order_id),
                )
            _move_money(conn, user_id, -total, "order", f"order:{order_id}", product.name)
            if held:
                # Giữ chỗ trong ví FatCat để hai đơn cùng lúc không vượt số dư; khi có giá thật thì chỉnh lại.
                conn.execute("UPDATE state SET value = ? WHERE key = ?",
                             (str(funds - held), funds_key(src.supplier)))
            return _load_order(conn, order_id)

    # ---------- đơn shop làm trực tiếp (PLAN-226) ----------

    def shop_orders(self) -> list[Order]:
        """Đơn shop còn việc (cũ trước): đã trả chờ làm, nhận làm chưa trả, làm xong chờ khách trả."""
        with self._read() as conn:
            marks = ",".join("?" * len(SHOP_OPEN_STATUSES))
            return [_order(row) for row in conn.execute(
                f"SELECT o.*, {LISTING_SQL} FROM orders o WHERE o.status IN ({marks}) ORDER BY o.id", SHOP_OPEN_STATUSES)]

    def open_unpaid_order(self, user_id: int, product_id: int) -> Order:
        """PLAN-264: mở đơn món «làm trước trả sau». Không trừ ví. Khách đang có đơn chưa trả của món này thì trả lại
        đơn đó (bấm hai lần không ra hai đơn)."""
        with self._tx() as conn:
            product = _load_product(conn, product_id)
            if product is None:
                raise StoreError("product_not_found")
            if not product.on_sale or not product.contact_only or not product.pay_later:
                raise StoreError("product_inactive")
            row = conn.execute(
                "SELECT id FROM orders WHERE user_id = ? AND product_id = ? AND status IN (?, ?) ORDER BY id LIMIT 1",
                (user_id, product_id, UNPAID, MADE)).fetchone()
            if row:
                return _load_order(conn, row["id"], replayed=True)
            user = conn.execute("SELECT ctv_bps FROM users WHERE user_id = ?", (user_id,)).fetchone()
            ctv = user["ctv_bps"] if user else 0
            unit = ctv_price(_with_promo(product, _promos(conn)), ctv)
            own = _own_price(conn, user_id, product_id)
            if own is not None:
                unit = min(unit, max(own, product.shop_cost or 0))
            now = utcnow()
            order_id = int(conn.execute(
                """INSERT INTO orders(user_id, product_id, product_name, quantity, unit_price, total, source,
                                      created_at, status, updated_at, ctv_bps, code)
                   VALUES (?, ?, ?, 1, ?, ?, 'bot', ?, ?, ?, ?, ?)""",
                (user_id, product_id, product.name, unit, unit, now, UNPAID, now, ctv, _new_order_code(conn))).lastrowid)
            return _load_order(conn, order_id)

    def close_shop_order(self, order_id: int, done: bool, by: str) -> tuple[Order | None, bool]:
        """Admin chốt việc làm đơn, mỗi đơn một lần. Đơn đã trả (shop): làm xong → done, huỷ → hoàn đủ vào số dư.
        Đơn trả sau (unpaid): làm xong → made (chờ khách trả), huỷ → failed, không có tiền nào để hoàn.
        Làm xong thì ghi giá gốc vào khoản chi, kể cả khi khách chưa trả: tiền vốn đã bỏ ra."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row is None:
                return None, False
            if row["status"] not in ("shop", UNPAID):
                return _load_order(conn, order_id), False
            paid = row["status"] == "shop"
            if done:
                if paid:  # ghi một dòng hàng để thống kê và 🧾 Đơn hàng đọc như đơn đã giao
                    _mark_shop_delivered(conn, row)
                cost = conn.execute("SELECT shop_cost FROM products WHERE id = ?", (row["product_id"],)).fetchone()[0]
                if cost:
                    conn.execute(
                        "INSERT INTO expenses(amount, note, order_id, created_by, created_at) VALUES (?, ?, ?, ?, ?)",
                        (cost * row["quantity"], f"giá gốc đơn {row['code'] or order_id} {row['product_name']}"[:200], order_id, by, utcnow()))
            elif paid:
                _move_money(conn, row["user_id"], row["total"], "refund", f"order:{order_id}", SHOP_REFUND_NOTE)
            status = ("done" if paid else MADE) if done else "failed"
            conn.execute("UPDATE orders SET status = ?, refunded = ?, note = ?, updated_at = ? WHERE id = ?",
                         (status, row["total"] if paid and not done else 0,
                          None if done else SHOP_REFUND_NOTE, utcnow(), order_id))
            return _load_order(conn, order_id), True

    def pay_shop_debt(self, order_id: int, user_id: int) -> tuple[Order | None, bool]:
        """Khách trả đơn trả sau bằng ví, mỗi đơn một lần. Trả khi shop chưa làm xong → «shop» (đã trả, chờ làm);
        trả khi đã làm xong → done. Ví thiếu thì StoreError insufficient_balance, không trừ gì."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ? AND user_id = ?", (order_id, user_id)).fetchone()
            if row is None:
                return None, False
            if row["status"] not in (UNPAID, MADE):
                return _load_order(conn, order_id), False
            _move_money(conn, user_id, -row["total"], "order", f"order:{order_id}", row["product_name"])
            if row["status"] == MADE:
                _mark_shop_delivered(conn, row)
            conn.execute("UPDATE orders SET status = ?, updated_at = ? WHERE id = ?",
                         ("done" if row["status"] == MADE else "shop", utcnow(), order_id))
            return _load_order(conn, order_id), True

    def close_shop_debt(self, order_id: int, paid: bool, by: str) -> tuple[Order | None, bool]:
        """Admin chốt đơn đã làm xong mà chưa thu qua bot, mỗi đơn một lần. paid: khách đã trả ngoài bot → done (tính
        doanh thu, không đụng ví). Không: xoá nợ → failed; khoản giá gốc đã ghi giữ nguyên, thành lỗ."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row is None:
                return None, False
            if row["status"] != MADE:
                return _load_order(conn, order_id), False
            if paid:
                _mark_shop_delivered(conn, row)
            conn.execute("UPDATE orders SET status = ?, note = ?, updated_at = ? WHERE id = ?",
                         ("done" if paid else "failed", f"{PAID_OUTSIDE_NOTE if paid else WRITE_OFF_NOTE} ({by})"[:200],
                          utcnow(), order_id))
            return _load_order(conn, order_id), True

    def sales_by_product(self, days: int = 30, since: str | None = None,
                         exclude: Iterable[int] = ()) -> dict[int, tuple[int, int, int]]:
        """{product_id: (số món đã giao, tiền khách trả, tiền vốn)} trong `days` ngày gần nhất (hoặc từ mốc `since`)."""
        if since is None:
            since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        by_customer, args = _by_customer(exclude)
        with self._read() as conn:
            rows = conn.execute(
                f"""SELECT product_id, SUM(items), SUM(total - refunded), SUM(COALESCE(unit_cost, 0) * items)
                   FROM (SELECT o.product_id, o.total, o.refunded, o.unit_cost,
                                (SELECT COUNT(*) FROM order_items i WHERE i.order_id = o.id) AS items
                         FROM orders o WHERE o.status IN ('done', 'partial') AND o.created_at >= ?
                         AND {by_customer})
                   WHERE items > 0 GROUP BY product_id""",
                (since, *args),
            ).fetchall()
        return {row[0]: (int(row[1] or 0), int(row[2] or 0), int(row[3] or 0)) for row in rows}

    def delivered_since(self, since: str) -> list[dict]:
        """Đơn đã giao từ `since`: id, user_id, product_id, unit_price, created_at, profit (giá vốn chưa biết thì coi là 0)."""
        with self._read() as conn:
            return [dict(row) for row in conn.execute(
                f"""SELECT o.id, o.user_id, o.product_id, o.unit_price, o.created_at,
                           o.total - o.refunded - COALESCE(o.unit_cost, 0) * {_SOLD_SQL} AS profit
                    FROM orders o WHERE o.status IN ('done', 'partial') AND o.created_at >= ? ORDER BY o.id""", (since,))]

    def get_order(self, order_id: int, user_id: int | None = None) -> Order | None:
        with self._read() as conn:
            row = conn.execute("SELECT user_id FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row is None or (user_id is not None and row["user_id"] != user_id):
                return None
            return _load_order(conn, order_id)

    def list_orders(self, user_id: int, limit: int = 10) -> list[Order]:
        with self._read() as conn:
            rows = conn.execute(
                f"SELECT o.*, {LISTING_SQL} FROM orders o WHERE o.user_id = ? ORDER BY o.id DESC LIMIT ?", (user_id, limit)
            ).fetchall()
        return [_order(row) for row in rows]

    def order_counts(self, user_id: int | None = None) -> dict[str, int]:
        """Số đơn theo nhóm của màn «Đơn của shop»: a mọi đơn, rồi từng nhóm trong ORDER_GROUPS."""
        with self._read() as conn:
            row = conn.execute(
                "SELECT COUNT(*), " + ", ".join(f"SUM({where})" for where in ORDER_GROUPS.values())
                + " FROM orders o WHERE (? IS NULL OR o.user_id = ?)", (user_id, user_id)).fetchone()
        return dict(zip(("a", *ORDER_GROUPS), (int(v or 0) for v in row)))

    def sold_orders(self, group: str = "a", user_id: int | None = None, limit: int = 8, offset: int = 0) -> list[SoldOrder]:
        """Đơn của mọi khách, mới trước. Không kèm nội dung hàng đã giao."""
        with self._read() as conn:
            return [_sold_order(row) for row in conn.execute(
                f"""{_SOLD_ORDER_SQL} WHERE {ORDER_GROUPS.get(group, '1')} AND (? IS NULL OR o.user_id = ?)
                    ORDER BY o.id DESC LIMIT ? OFFSET ?""", (user_id, user_id, limit, offset))]

    def sold_order(self, order_id: int) -> SoldOrder | None:
        with self._read() as conn:
            row = conn.execute(f"{_SOLD_ORDER_SQL} WHERE o.id = ?", (order_id,)).fetchone()
        return _sold_order(row) if row else None

    def find_orders(self, text: str, limit: int = 8) -> list[SoldOrder]:
        """Tìm theo mã đơn của shop (có hay không có «AIS-»), số đơn cũ (#97), mã đơn bên nguồn, hoặc tên / Zalo khách
        mà admin mua hộ (không cần dấu, số điện thoại cách kiểu gì cũng được)."""
        raw = text.strip().lstrip("#").strip()
        code = re.sub(r"^AIS[\s-]*", "", raw, flags=re.I).upper()
        number = int(raw) if raw.isascii() and raw.isdigit() and len(raw) < 10 else -1
        if not raw:
            return []
        who = squash(raw)
        by_name = len(who) >= (4 if who.isdigit() else 2)  # «97» là số đơn, không phải một khúc số điện thoại
        with self._read() as conn:
            named = [row["id"] for row in conn.execute(
                "SELECT id, for_customer FROM orders WHERE for_customer IS NOT NULL ORDER BY id DESC")
                if by_name and who in squash(row["for_customer"])][:limit]
            marks = ", ".join("?" * len(named))
            return [_sold_order(row) for row in conn.execute(
                f"{_SOLD_ORDER_SQL} WHERE o.code = ? OR o.id = ? OR o.upstream_order_id = ? COLLATE NOCASE "
                f"OR o.id IN ({marks}) ORDER BY o.id DESC LIMIT ?", (f"AIS-{code}", number, raw, *named, limit))]

    def orders_for_same_customer(self, name: str, limit: int = 8) -> list[SoldOrder]:
        """Đơn mua hộ của cùng một khách: trùng tên, hoặc trùng số điện thoại dù lần này gõ tên khác."""
        def phone(text: str) -> str | None:
            found = re.search(r"(?:84|0)(\d{9})(?!\d)", re.sub(r"[\s.+()-]", "", text))
            return found[1] if found else None
        who, number = squash(name) or name, phone(name)
        with self._read() as conn:
            same = [row["id"] for row in conn.execute(
                "SELECT id, for_customer FROM orders WHERE for_customer IS NOT NULL ORDER BY id DESC")
                if (squash(row["for_customer"]) or row["for_customer"]) == who
                or (number and phone(row["for_customer"]) == number)][:limit]
            marks = ", ".join("?" * len(same))
            return [_sold_order(row) for row in conn.execute(
                f"{_SOLD_ORDER_SQL} WHERE o.id IN ({marks}) ORDER BY o.id DESC", same)]

    def set_for_customer(self, order_id: int, name: str | None) -> None:
        """Admin mua hộ khách (PLAN-295). None = bỏ đánh dấu, đơn lại là của admin."""
        with self._tx() as conn:
            conn.execute("UPDATE orders SET for_customer = ? WHERE id = ?", (name, order_id))

    def order_id_in(self, text: str) -> int | None:
        """Id của đơn có mã AIS-… nằm trong câu; không có thì None."""
        found = ORDER_CODE_RE.search(text)
        if found is None:
            return None
        with self._read() as conn:
            row = conn.execute("SELECT id FROM orders WHERE code = ?", (f"AIS-{found[1].upper()}",)).fetchone()
        return row["id"] if row else None

    def list_source_orders(self, user_id: int, source: str, limit: int) -> list[Order]:
        """Đơn mới nhất của một nguồn, kèm hàng đã giao. Dùng cho đối tác lấy lại đơn khi mất phản hồi."""
        with self._read() as conn:
            rows = conn.execute(
                "SELECT id FROM orders WHERE user_id = ? AND source = ? ORDER BY id DESC LIMIT ?",
                (user_id, source, limit),
            ).fetchall()
            return [_load_order(conn, row["id"]) for row in rows]

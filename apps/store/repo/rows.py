"""Đọc một dòng SQLite ra Product / Order / Topup…, và các câu lệnh tiền dùng chung."""

from __future__ import annotations

import secrets
import sqlite3
from collections.abc import Iterable
from datetime import datetime, timezone

from store.repo.models import (
    LISTING_SQL,
    ORDER_CODE_CHARS,
    SHOP_DONE_ITEM,
    SHOP_OPEN_STATUSES,
    STOCK_SQL,
    ApiKey,
    Order,
    Product,
    SoldOrder,
    StoreError,
    Topup,
    User,
    utcnow,
)
from store.suppliers import EXTRA_ID_BASE, FATCAT, funds_key

_SOLD_SQL = "(SELECT COUNT(*) FROM order_items i WHERE i.order_id = o.id)"
ORDER_GROUPS = {  # nhóm trạng thái của màn «Đơn của shop»: đã giao, đang chờ, hoàn / huỷ
    "d": "o.status IN ('done', 'partial')",
    "w": f"o.status IN ('pending', {', '.join(repr(s) for s in SHOP_OPEN_STATUSES)})",
    "f": "o.status = 'failed'",
}
_SOLD_ORDER_SQL = f"""SELECT o.*, {LISTING_SQL}, {_SOLD_SQL} AS delivered, p.supplier AS supplier, p.upstream_id AS upstream_id,
    (SELECT SUM(e.amount) FROM expenses e WHERE e.order_id = o.id) AS expense,
    u.username AS username, u.first_name AS first_name, u.balance AS balance
    FROM orders o LEFT JOIN products p ON p.id = o.product_id LEFT JOIN users u ON u.user_id = o.user_id"""


def _utc_iso(local: datetime) -> str:
    return local.astimezone(timezone.utc).isoformat(timespec="seconds")


def _not_in(ids: Iterable[int]) -> tuple[str, tuple[int, ...]]:
    """Mảnh SQL «NOT IN (?, ?)» cho cột user_id; danh sách rỗng → luôn đúng."""
    ids = tuple(int(i) for i in ids)
    return (f"NOT IN ({', '.join('?' * len(ids))})", ids) if ids else ("IS NOT NULL", ())


def _shift_upstream_cache(conn: sqlite3.Connection, delta: int, supplier: str = FATCAT) -> None:
    """Cộng (âm hoặc dương) vào cache ví nguồn. Chưa từng ghi số dư thì không tạo số mới."""
    if not delta:
        return
    funds = _upstream_funds(conn, supplier)
    if funds is None:
        return
    conn.execute("UPDATE state SET value = ? WHERE key = ?", (str(funds + delta), funds_key(supplier)))


def _same_call(row: sqlite3.Row, request_id: str | None) -> bool:
    """Đơn có còn ở đúng lượt gọi vừa bị từ chối không. Bot và API có thể cùng hỏi FatCat một đơn: bên kia đã đổi nguồn
    (mã mới) và đang mua ở đó thì lời từ chối cũ không được hoàn tiền hay đổi nguồn lần nữa (PLAN-271)."""
    return request_id is None or row["upstream_request_id"] == request_id


def _product_supplier(conn: sqlite3.Connection, product_id: int) -> str:
    return conn.execute("SELECT supplier FROM products WHERE id = ?", (product_id,)).fetchone()[0]


def _extra_upstream_id(conn: sqlite3.Connection, supplier: str, ref: str) -> int:
    """upstream_id nội bộ của món nguồn khác FatCat: dùng lại số cũ, món mới lấy số kế tiếp."""
    row = conn.execute("SELECT upstream_id FROM products WHERE supplier = ? AND upstream_ref = ?",
                       (supplier, ref)).fetchone()
    if row:
        return int(row[0])
    last = conn.execute("SELECT MAX(upstream_id) FROM products WHERE upstream_id >= ?", (EXTRA_ID_BASE,)).fetchone()[0]
    return int(last) + 1 if last is not None else EXTRA_ID_BASE


def _funded(conn: sqlite3.Connection, src: Product, quantity: int) -> bool:
    funds = _upstream_funds(conn, src.supplier)
    return funds is None or not src.cost or funds >= src.cost * quantity


def _upstream_funds(conn: sqlite3.Connection, supplier: str = FATCAT) -> int | None:
    row = conn.execute("SELECT value FROM state WHERE key = ?", (funds_key(supplier),)).fetchone()
    return int(row["value"]) if row and str(row["value"]).lstrip("-").isdigit() else None


def _balance(conn: sqlite3.Connection, user_id: int) -> int:
    row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        raise StoreError("user_not_found")
    return int(row["balance"])


def _move_money(conn: sqlite3.Connection, user_id: int, delta: int, kind: str, ref: str, note: str) -> int:
    balance = _balance(conn, user_id) + delta
    if balance < 0:
        raise StoreError("insufficient_balance", need=-delta, balance=balance - delta)
    conn.execute("UPDATE users SET balance = ? WHERE user_id = ?", (balance, user_id))
    conn.execute(
        "INSERT INTO ledger(user_id, delta, balance_after, kind, ref, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (user_id, delta, balance, kind, ref, note, utcnow()),
    )
    return balance


def _mark_shop_delivered(conn: sqlite3.Connection, row: sqlite3.Row) -> None:
    conn.executemany("INSERT INTO order_items(order_id, content) VALUES (?, ?)",
                     [(row["id"], SHOP_DONE_ITEM)] * row["quantity"])


def _stock(conn: sqlite3.Connection, product_id: int) -> int:
    return int(conn.execute(
        "SELECT COUNT(*) FROM stock_items WHERE product_id = ? AND status = 'available'", (product_id,)
    ).fetchone()[0])


def _user(row: sqlite3.Row) -> User:
    return User(row["user_id"], row["username"], row["first_name"], row["balance"], bool(row["notify_off"]),
                row["ctv_bps"])


def _product(row: sqlite3.Row) -> Product:
    return Product(row["id"], row["name"], row["description"], row["price"], bool(row["active"]), row["stock"],
                   row["upstream_id"], row["upstream_cost"], row["upstream_max"], bool(row["upstream_available"]),
                   bool(row["contact_only"]), shop_cost=row["shop_cost"],
                   # web đọc DB trước khi bot chạy migrate thì chưa có hai cột này
                   supplier=row["supplier"] if "supplier" in row.keys() else FATCAT,
                   upstream_ref=row["upstream_ref"] if "upstream_ref" in row.keys() else None,
                   ctv_rule=row["ctv_rule"] if "ctv_rule" in row.keys() else None,
                   contact_note=row["contact_note"] if "contact_note" in row.keys() else None,
                   pay_later=bool(row["pay_later"]) if "pay_later" in row.keys() else False,
                   fill_for=row["fill_for"] if "fill_for" in row.keys() else None,
                   needs=row["needs"] if "needs" in row.keys() else None)


def _load_product(conn: sqlite3.Connection, product_id: int) -> Product | None:
    row = conn.execute(f"SELECT p.*, {STOCK_SQL} FROM products p WHERE p.id = ?", (product_id,)).fetchone()
    return _product(row) if row else None


def _new_order_code(conn: sqlite3.Connection) -> str:
    while True:
        code = "AIS-" + "".join(secrets.choice(ORDER_CODE_CHARS) for _ in range(4))
        if conn.execute("SELECT 1 FROM orders WHERE code = ?", (code,)).fetchone() is None:
            return code


def _order(row: sqlite3.Row, **extra) -> Order:
    # Khách / đại lý thấy món chính; cột orders.product_id giữ món (nguồn) đã thật sự lấy hàng (PLAN-258).
    listing = row["listing_id"] if "listing_id" in row.keys() and row["listing_id"] is not None else row["product_id"]
    return Order(row["id"], row["user_id"], listing, row["product_name"], row["quantity"],
                 row["unit_price"], row["total"], row["source"], row["created_at"], status=row["status"],
                 refunded=row["refunded"], note=row["note"],
                 waiting_funds=bool(row["waiting_funds"]) if "waiting_funds" in row.keys() else False,
                 upstream_order_id=row["upstream_order_id"] if "upstream_order_id" in row.keys() else None,
                 client_ref=row["client_ref"] if "client_ref" in row.keys() else None,
                 ctv_bps=row["ctv_bps"] if "ctv_bps" in row.keys() else 0,
                 coupon=row["coupon"] if "coupon" in row.keys() else None,
                 coupon_off=row["coupon_off"] if "coupon_off" in row.keys() else 0,
                 code=row["code"] if "code" in row.keys() else None,
                 customer_input=row["customer_input"] if "customer_input" in row.keys() else None,
                 for_customer=row["for_customer"] if "for_customer" in row.keys() else None, **extra)


def _sold_order(row: sqlite3.Row) -> SoldOrder:
    known = row["unit_cost"] is not None or row["expense"] is not None
    return SoldOrder(
        _order(row),
        None if row["balance"] is None else User(row["user_id"], row["username"], row["first_name"], row["balance"]),
        (row["unit_cost"] or 0) * row["delivered"] + (row["expense"] or 0) if known else None,
        (row["supplier"] or FATCAT) if row["upstream_id"] is not None else None, bool(row["from_stock"]))


def _load_order(conn: sqlite3.Connection, order_id: int, replayed: bool = False) -> Order:
    row = conn.execute(f"SELECT o.*, {LISTING_SQL} FROM orders o WHERE o.id = ?", (order_id,)).fetchone()
    items = [r["content"] for r in conn.execute("SELECT content FROM order_items WHERE order_id = ? ORDER BY id", (order_id,))]
    return _order(row, items=items, balance_after=_balance(conn, row["user_id"]), replayed=replayed)


def _topup(row: sqlite3.Row) -> Topup:
    return Topup(row["id"], row["user_id"], row["code"], row["amount"], row["credited"], row["status"], row["created_at"],
                 row["intent_product_id"], row["intent_quantity"],
                 row["intent_unit_price"] if "intent_unit_price" in row.keys() else None,
                 row["resolved_by"] if "resolved_by" in row.keys() else None,
                 row["resolved_at"] if "resolved_at" in row.keys() else None,
                 row["coupon"] if "coupon" in row.keys() else None,
                 row["intent_extra"] if "intent_extra" in row.keys() else 0)


def _load_key(conn: sqlite3.Connection, key_id: int) -> ApiKey | None:
    row = conn.execute(
        """SELECT k.*, u.username, u.first_name FROM api_keys k JOIN users u ON u.user_id = k.user_id
           WHERE k.id = ?""",
        (key_id,),
    ).fetchone()
    if row is None:
        return None
    label = f"@{row['username']}" if row["username"] else (row["first_name"] or str(row["user_id"]))
    return ApiKey(row["id"], row["user_id"], row["prefix"], row["discount_bps"], bool(row["active"]),
                  row["created_at"], row["last_used_at"], label)

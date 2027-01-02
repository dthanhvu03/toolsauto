"""Chọn nguồn và tính giá cho một món: nguồn dự phòng, hàng dự trữ, khuyến mãi, giá riêng, mã giảm."""

from __future__ import annotations

import json
import secrets
import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from store import fill
from store.pricing import FEE_KEY, fee_of, small_order_extra
from store.repo.models import (
    COUPON_KEY,
    OWN_KEY,
    PROMO_KEY,
    STOCK_SQL,
    WALLET_SQL,
    Coupon,
    Product,
    StoreError,
    coupon_price,
    ctv_price,
    promo_price,
    reseller_price,
    utcnow,
)
from store.repo.rows import _load_product, _product, _upstream_funds
from store.stars_ledger import vendor_hold
from store.suppliers import FATCAT


def hidden_key(product_id: int | str) -> str:
    """state: «lúc ẩn|lý do» của món admin đã quyết ẩn."""
    return f"hid:{product_id}"


def _failing(conn: sqlite3.Connection, supplier: str, streak: int = 2, hours: int = 24) -> bool:
    """`streak` đơn gần nhất của nguồn trong `hours` giờ đều hỏng (chưa có đơn nào giao được sau đó)."""
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    rows = conn.execute("SELECT o.status FROM orders o JOIN products p ON p.id = o.product_id WHERE p.supplier = ? "
                        f"AND p.upstream_id IS NOT NULL AND {WALLET_SQL} AND o.status IN ('done', 'failed') AND o.created_at >= ? "
                        "ORDER BY o.id DESC LIMIT ?", (supplier, since, streak)).fetchall()
    return len(rows) == streak and all(r["status"] == "failed" for r in rows)


def _why_hidden(row: sqlite3.Row, note: str | None) -> str:
    if row["fill_for"] is not None:
        return f"nguồn dự phòng của món #{row['fill_for']}"
    if note:
        at, _, why = note.partition("|")
        return why or f"admin ẩn ngày {at[8:10]}/{at[5:7]}"
    if row["upstream_id"] is None:
        return "admin ẩn"
    return "chưa mở bán" if row["upstream_available"] else "nguồn ngừng bán"


def _state_prefix(conn: sqlite3.Connection, prefix: str) -> dict[str, str]:
    rows = conn.execute("SELECT key, value FROM state WHERE key >= ? AND key < ?", (prefix, prefix + "\U0010ffff"))
    return {row["key"]: row["value"] for row in rows}


def _supplier_on(conn: sqlite3.Connection) -> set[str]:
    """Nguồn thêm admin đang bật (state supplier_on:<mã> = 1). FatCat luôn bật."""
    return {k.removeprefix("supplier_on:") for k, v in _state_prefix(conn, "supplier_on:").items() if v == "1"}


def _fill_mains(conn: sqlite3.Connection) -> set[int]:
    try:
        return {row[0] for row in conn.execute("SELECT DISTINCT fill_for FROM products WHERE fill_for IS NOT NULL")}
    except sqlite3.OperationalError:  # web đọc DB trước khi bot chạy migrate
        return set()


def _backups(conn: sqlite3.Connection, main_id: int) -> list[Product]:
    return [_product(row) for row in conn.execute(
        f"SELECT p.*, {STOCK_SQL} FROM products p WHERE p.fill_for = ? ORDER BY p.id", (main_id,))]


def _source(product: Product, main_id: int) -> fill.Source:
    return fill.Source(product.id, product.supplier, product.cost, product.stock,
                       product.available and product.upstream_id is not None, product.max_quantity, product.id != main_id)


def _margin_override(conn: sqlite3.Connection, main_id: int) -> int | None:
    row = conn.execute("SELECT value FROM state WHERE key = ?", (fill.MARGIN_KEY.format(main_id),)).fetchone()
    return int(row["value"]) if row and str(row["value"]).isdigit() else None


def _fill_margin(conn: sqlite3.Connection, main: Product) -> int:
    return fill.floor(main.price, _margin_override(conn, main.id))


def _sources(conn: sqlite3.Connection, main: Product) -> list[fill.Source]:
    return [_source(p, main.id) for p in (main, *(b for b in _backups(conn, main.id) if fill.covers(main.name, b.name)))]


def _reserves(conn: sqlite3.Connection) -> dict[int, int]:
    """{món nguồn ngoài: số hàng dự trữ còn} (PLAN-267)."""
    return {row[0]: row[1] for row in conn.execute(
        "SELECT s.product_id, COUNT(*) FROM stock_items s JOIN products p ON p.id = s.product_id "
        "WHERE s.status = 'available' AND p.upstream_id IS NOT NULL GROUP BY s.product_id")}


def _reserve_ids(conn: sqlite3.Connection, main: Product) -> list[int]:
    """Món có hàng dự trữ dùng được cho món chính: chính nó và nguồn dự phòng bảo hành không ngắn hơn (như PLAN-258)."""
    if main.upstream_id is None or main.fill_for is not None or main.contact_only:
        return []
    return [main.id, *(b.id for b in _backups(conn, main.id) if fill.covers(main.name, b.name))]


def _reserve_rows(conn: sqlite3.Connection, main: Product, quantity: int) -> list[sqlite3.Row]:
    """`quantity` món dự trữ cũ nhất; không đủ thì [] (một đơn chỉ lấy ở một nơi)."""
    ids = _reserve_ids(conn, main)
    if not ids:
        return []
    rows = conn.execute(f"SELECT id, product_id, cost FROM stock_items WHERE status = 'available' AND product_id IN "
                        f"({','.join('?' * len(ids))}) ORDER BY id LIMIT ?", (*ids, quantity)).fetchall()
    return rows if len(rows) == quantity else []


def _mean_cost(rows: list[sqlite3.Row]) -> int:
    return -(-sum(row["cost"] or 0 for row in rows) // len(rows))


def _reserve_cost(conn: sqlite3.Connection, main: Product, quantity: int) -> int | None:
    """Giá vốn 1 món nếu giao đơn này từ hàng dự trữ (làm tròn lên); None = không đủ hàng dự trữ."""
    rows = _reserve_rows(conn, main, quantity)
    return _mean_cost(rows) if rows else None


def _take_reserve(conn: sqlite3.Connection, main: Product, quantity: int, order_id: int,
                  vet: frozenset[int] = frozenset(), checked: frozenset[int] = frozenset()) -> int | None:
    """Lấy hàng dự trữ cho đơn, trong giao dịch của bên gọi. Trả giá vốn 1 món; None = không đủ, chưa lấy gì."""
    rows = _reserve_rows(conn, main, quantity)
    if not rows:
        return None
    unchecked = [row["id"] for row in rows if row["product_id"] in vet and row["id"] not in checked]
    if unchecked:
        raise StoreError("check_reserve", ids=unchecked)
    now = utcnow()
    conn.executemany("UPDATE stock_items SET status = 'sold', order_id = ?, sold_at = ? WHERE id = ?",
                     [(order_id, now, row["id"]) for row in rows])
    conn.execute("INSERT INTO order_items(order_id, content) SELECT ?, content FROM stock_items WHERE order_id = ? ORDER BY id",
                 (order_id, order_id))
    return _mean_cost(rows)


def _promos(conn: sqlite3.Connection) -> dict[int, tuple[str, str]]:
    """{món: (mức, lúc hết)} của các khuyến mãi còn giờ (PLAN-268)."""
    now = utcnow()
    found = {}
    for key, value in _state_prefix(conn, PROMO_KEY).items():
        code, _, until = value.partition("|")
        if until > now:
            found[int(key.removeprefix(PROMO_KEY))] = (code, until)
    return found


def _with_promo(product: Product, promos: dict[int, tuple[str, str]]) -> Product:
    promo = promos.get(product.id)
    if promo is None or product.regular_price is not None:
        return product
    price = promo_price(product, promo[0])
    if price >= product.price:  # giá thường đã thấp bằng / hơn mức khuyến mãi: coi như không khuyến mãi
        return product
    return replace(product, price=price, regular_price=product.price, promo_until=promo[1])


def _fee(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT value FROM state WHERE key = ?", (FEE_KEY,)).fetchone()
    return fee_of(row["value"]) if row else 0


def _shown(conn: sqlite3.Connection, product: Product, mains: set[int] | None = None,
           reserves: dict[int, int] | None = None, promos: dict[int, tuple[str, str]] | None = None, fee: int | None = None) -> Product:
    """Món như khách thấy: giá khuyến mãi nếu đang có, tồn kho = nhiều nhất một nơi giao được (một nguồn, hoặc hàng dự
    trữ PLAN-267), còn bán nếu một nơi còn bán."""
    product = _with_promo(product, _promos(conn) if promos is None else promos)
    if product.upstream_id is None or product.fill_for is not None:
        return product
    extra = small_order_extra(product.regular_price or product.price, product.cost, _fee(conn) if fee is None else fee)
    if extra:
        product = replace(product, small_extra=extra)
    if product.id in (_fill_mains(conn) if mains is None else mains):
        sources, margin, on = _sources(conn, product), _fill_margin(conn, product), _supplier_on(conn)
        stock = fill.shown_stock(sources, product.price, margin, on)
        funds = {s.supplier: _upstream_funds(conn, s.supplier) for s in sources}
        best = fill.pick(sources, product.price, margin, 1, on, funds)
        product = replace(product, stock=stock, available=product.available or stock > 0,
                          fill_supplier=best.supplier if best else None, fill_cost=best.cost if best else None)
    reserves = _reserves(conn) if reserves is None else reserves
    kept = sum(reserves.get(i, 0) for i in _reserve_ids(conn, product)) if reserves else 0
    return replace(product, stock=max(product.stock, kept), available=True, reserve=kept) if kept else product


def _pick_source(conn: sqlite3.Connection, main: Product, quantity: int, skip: set[int] = frozenset()) -> Product | None:
    """Món (nguồn) sẽ lấy hàng cho đơn. Món không có nguồn dự phòng: chính nó."""
    if main.upstream_id is None or main.id not in _fill_mains(conn):
        return None if main.id in skip else main
    sources, on = _sources(conn, main), _supplier_on(conn)
    funds = {s.supplier: _upstream_funds(conn, s.supplier) for s in sources}
    chosen = fill.pick(sources, main.price, _fill_margin(conn, main), quantity, on, funds, skip)
    return None if chosen is None else _load_product(conn, chosen.product_id)


def _toss() -> bool:
    """Tung đồng xu 50/50 (tách hàm để test thay được)."""
    return bool(secrets.randbelow(2))


def _api_ready(conn: sqlite3.Connection, src: Product, quantity: int) -> bool:
    """Nguồn API giao được NGAY: còn hàng, ví nguồn đủ, không kẹt. Dùng để trộn random với hàng dự trữ,
    không bao giờ bắt khách chờ nạp ví trong khi đang có dự trữ."""
    if src.upstream_id is None:
        return src.stock >= quantity  # món tự nhập kho: không đụng ví nguồn
    if not src.available or src.stock < quantity:
        return False
    if src.supplier == FATCAT and vendor_hold(conn):
        return False
    if src.cost:
        funds = _upstream_funds(conn, src.supplier)
        if funds is not None and funds < src.cost * quantity:
            return False
    return True


def _dearer(conn: sqlite3.Connection, main: Product, price: int) -> set[int]:
    """Các nguồn của món có giá vốn cao hơn `price`."""
    return {s.product_id for s in _sources(conn, main) if s.cost is not None and s.cost > price}


def _own_price(conn: sqlite3.Connection, user_id: int, product_id: int) -> int | None:
    """Giá riêng còn dùng được của khách cho món. Loại «một đơn» hết khi khách đã có đơn (không hỏng) đặt sau đó."""
    row = conn.execute("SELECT value FROM state WHERE key = ?", (f"{OWN_KEY}{user_id}:{product_id}",)).fetchone()
    if row is None:
        return None
    data = json.loads(row["value"])
    if data.get("once") and conn.execute(
            "SELECT 1 FROM orders o JOIN products p ON p.id = o.product_id WHERE o.user_id = ? AND o.id > ? "
            "AND o.status != 'failed' AND o.source = 'bot' AND ? IN (p.id, p.fill_for) LIMIT 1",
            (user_id, data.get("after", 0), product_id)).fetchone():
        return None
    return int(data["price"])


def _promised(conn: sqlite3.Connection, product: Product, quantity: int, own: int | None, coupon: str | None,
              level: str | None, locked: int | None = None) -> int | None:
    """Giá shop đã hứa riêng cho đơn này (giá riêng, mã của đúng món): ưu tiên nguồn có vốn không cao hơn giá đó."""
    found = _coupon(conn, coupon) if coupon else None
    if found is not None and found.only:
        off = locked or (coupon_price(product, quantity, level) if level else None)
        own = min(x for x in (own, off) if x) if own or off else None
    return own


def _source_for(conn: sqlite3.Connection, raw: Product, quantity: int, toss: bool = True,
                cap: int | None = None) -> tuple[Product | None, bool, int | None]:
    """(nơi lấy hàng cho đơn, có phải hàng dự trữ không, giá vốn dùng để tính giá bán). PLAN-267: ưu tiên dự trữ.
    Khi cả dự trữ lẫn một nguồn API giao được ngay đều có, trộn ngẫu nhiên 50/50 cho mỗi đơn. Lúc đó giá bán tính theo
    giá vốn cao hơn trong hai nơi: khách thấy một giá dù đồng xu ra bên nào (PLAN-271).
    `cap`: giá đã hứa với khách, bỏ qua nguồn vốn cao hơn; không còn nguồn nào khác thì xét lại mọi nguồn."""
    skip = _dearer(conn, raw, cap) if cap else set()
    if skip and _pick_source(conn, raw, quantity, skip) is None:
        skip = set()
    reserve_cost = _reserve_cost(conn, raw, quantity)
    if reserve_cost is None:
        src = _pick_source(conn, raw, quantity, skip)
        return src, False, src.cost if src else None
    basis = reserve_cost
    api = _pick_source(conn, raw, quantity, skip)
    # nguồn đắt hơn giá niêm yết thì không trộn: lấy ở đó là khách phải trả quá giá đang thấy
    if api is not None and (api.cost or 0) <= raw.price and _api_ready(conn, api, quantity):
        basis = max(min(reserve_cost, raw.price), api.cost or 0)
        if toss and _toss():
            return api, False, basis
    return replace(raw, cost=reserve_cost, stock=quantity), True, basis


def _ctv_bps(conn: sqlite3.Connection, user_id: int) -> int:
    row = conn.execute("SELECT ctv_bps FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return row["ctv_bps"] if row else 0


def _sale_unit(product: Product, cost: int | None, from_stock: bool, quantity: int, discount_bps: int, ctv: int,
               level: str | None, own: int | None = None) -> tuple[int, int, int]:
    """(giá 1 món khách trả, giá nếu không có mã giảm giá, giá sàn). Khuyến mãi, CTV, đại lý, mã, giá riêng: lấy giá
    thấp nhất."""
    unit = min(reseller_price(product, discount_bps), ctv_price(replace(product, cost=cost), ctv))
    if own is not None:
        unit = min(unit, max(own, product.shop_cost or 0))
    # Không bán dưới giá vốn; hàng dự trữ mua lúc nguồn đắt thì vẫn không vượt giá niêm yết khách đang thấy.
    floor = (min(cost, product.price) if from_stock else cost) if cost else 0
    full = max(unit, floor)
    return (min(full, max(coupon_price(product, quantity, level), floor)) if level else full), full, floor


def _hours_ahead(hours: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat(timespec="seconds")


def _coupon(conn: sqlite3.Connection, code: str) -> Coupon | None:
    row = conn.execute("SELECT value FROM state WHERE key = ?", (f"{COUPON_KEY}{code}",)).fetchone()
    if row is None:
        return None
    done, given = conn.execute("SELECT COUNT(*), COALESCE(SUM(coupon_off), 0) FROM orders "
                               "WHERE coupon = ? AND status != 'failed'", (code,)).fetchone()
    held = conn.execute("SELECT COUNT(*) FROM topups WHERE coupon = ? AND status = 'pending'", (code,)).fetchone()[0]
    return Coupon(code, **json.loads(row["value"]), used=done + held, given=given)


def _coupon_level(conn: sqlite3.Connection, code: str, user_id: int, product_id: int | None, own_qr: bool) -> str:
    """Mức giảm nếu khách này dùng được mã, không thì StoreError. `own_qr`: tính cả mã QR đang chờ của chính khách
    (lúc mua thật); chỉ xem giá thì không, để khách mở lại được đúng QR đó."""
    coupon = _coupon(conn, code)
    if coupon is None:
        raise StoreError("coupon_bad")
    if coupon.stopped or coupon.until <= utcnow():
        raise StoreError("coupon_expired")
    if coupon.only not in (None, product_id):
        raise StoreError("coupon_other")
    if conn.execute("SELECT 1 FROM orders WHERE coupon = ? AND user_id = ? AND status != 'failed'", (code, user_id)).fetchone():
        raise StoreError("coupon_used")
    mine = conn.execute("SELECT COUNT(*) FROM topups WHERE coupon = ? AND user_id = ? AND status = 'pending'",
                        (code, user_id)).fetchone()[0]
    if mine and own_qr:
        raise StoreError("coupon_held")
    if coupon.used - mine >= coupon.max_uses:
        raise StoreError("coupon_out")
    return coupon.level


def _coupon_kept(conn: sqlite3.Connection, code: str, user_id: int) -> bool:
    """Lượt mã mà QR đã giữ có còn không. QR trả đúng hạn thì luôn còn (kể cả mã vừa hết hạn); QR đã huỷ rồi mới trả
    thì lượt có thể đã về tay khách khác, hoặc chính khách này đã dùng mã ở đơn khác."""
    coupon = _coupon(conn, code)
    mine = conn.execute("SELECT 1 FROM orders WHERE coupon = ? AND user_id = ? AND status != 'failed'", (code, user_id)).fetchone()
    return coupon is not None and mine is None and coupon.used < coupon.max_uses


def _most_one_source(conn: sqlite3.Connection, main: Product) -> int:
    return fill.shown_stock(_sources(conn, main), main.price, _fill_margin(conn, main), _supplier_on(conn))

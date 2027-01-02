"""Món, khuyến mãi, mã giảm giá, giá riêng."""

from __future__ import annotations

import json
from collections.abc import Iterable

from store.repo.models import (
    COUPON_KEY,
    OWN_KEY,
    PROMO_KEY,
    STOCK_SQL,
    Coupon,
    OwnPrice,
    Product,
    StoreError,
    User,
    desc_own_key,
    desc_source_key,
    utcnow,
)
from store.repo.rows import _load_product, _product, _user
from store.repo.sourcing import (
    _coupon,
    _coupon_level,
    _ctv_bps,
    _fee,
    _fill_mains,
    _hours_ahead,
    _own_price,
    _promised,
    _promos,
    _reserves,
    _sale_unit,
    _shown,
    _source_for,
    _state_prefix,
    _with_promo,
    hidden_key,
)


class Products:
    # ---------- products & stock ----------

    def add_product(self, name: str, price: int, description: str = "") -> int:
        if price <= 0:
            raise StoreError("bad_price")
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT INTO products(name, description, price, created_at) VALUES (?, ?, ?, ?)",
                (name.strip(), description.strip(), price, utcnow()),
            )
            return int(cur.lastrowid)

    def update_product(self, product_id: int, *, price: int | None = None, active: bool | None = None,
                       name: str | None = None, description: str | None = None,
                       contact_only: bool | None = None, shop_cost: int | None = None,
                       contact_note: str | None = None, pay_later: bool | None = None, why: str = "") -> Product:
        """`why`: lý do ẩn, chỉ dùng khi active=False."""
        if price is not None and price <= 0:
            raise StoreError("bad_price")
        with self._tx() as conn:
            if not conn.execute("SELECT 1 FROM products WHERE id = ?", (product_id,)).fetchone():
                raise StoreError("product_not_found")
            for column, value in (("price", price), ("active", None if active is None else int(active)),
                                  ("name", name), ("description", description),
                                  ("contact_only", None if contact_only is None else int(contact_only)),
                                  ("shop_cost", shop_cost), ("contact_note", contact_note),
                                  ("pay_later", None if pay_later is None else int(pay_later))):
                if value is not None:
                    conn.execute(f"UPDATE products SET {column} = ? WHERE id = ?", (value, product_id))
            if active is not None:  # nhớ món do admin ẩn, để không nhắc «món mới chưa mở» và nói được vì sao ẩn
                conn.execute("DELETE FROM state WHERE key = ?", (hidden_key(product_id),))
                if not active:
                    conn.execute("INSERT INTO state(key, value) VALUES (?, ?)", (hidden_key(product_id), f"{utcnow()}|{why}"))
            if description is not None:  # admin tự viết: đồng bộ nguồn không ghi đè nữa
                conn.execute("DELETE FROM state WHERE key = ?", (desc_source_key(product_id),))
                conn.execute("INSERT INTO state(key, value) VALUES (?, '1') ON CONFLICT(key) DO NOTHING",
                             (desc_own_key(product_id),))
            return _load_product(conn, product_id)

    def translate_description(self, product_id: int, text: str) -> None:
        """Viết lại mô tả nguồn cho khách dễ đọc. Khác admin tự viết: nguồn đổi mô tả gốc thì bản này hết hiệu lực,
        kẻo khách nhận hướng dẫn cũ (trang lấy mã, định dạng) cho hàng mới."""
        source = self.get_product(product_id).description
        self.update_product(product_id, description=text)
        self.set_state(desc_source_key(product_id), source)

    def get_product(self, product_id: int) -> Product | None:
        """Món như khách thấy: món chính có nguồn dự phòng thì tồn kho / còn bán tính gộp mọi nguồn (PLAN-258)."""
        with self._read() as conn:
            product = _load_product(conn, product_id)
            return _shown(conn, product) if product else None

    def list_products(self, include_inactive: bool = False) -> list[Product]:
        """include_inactive=False: món khách mua được. Nguồn dự phòng không hiện; món chính còn bán nếu một nguồn còn."""
        where = "" if include_inactive else "WHERE p.active = 1 AND p.fill_for IS NULL"
        with self._read() as conn:
            rows = conn.execute(f"SELECT p.*, {STOCK_SQL} FROM products p {where} ORDER BY p.id").fetchall()
            mains, reserves, promos, fee = _fill_mains(conn), _reserves(conn), _promos(conn), _fee(conn)
            products = [_shown(conn, p, mains, reserves, promos, fee) for p in map(_product, rows)]
        return products if include_inactive else [p for p in products if p.available]

    # ---------- khuyến mãi có hạn (PLAN-268) ----------

    def set_promo(self, product_id: int, code: str, hours: int) -> str:
        """Đặt (hoặc thay) khuyến mãi của món. Trả lúc hết."""
        return self.set_promos([product_id], code, hours)

    def set_promos(self, product_ids: Iterable[int], code: str, hours: int) -> str:
        """Cùng một mức cho nhiều món, trong một giao dịch."""
        until = _hours_ahead(hours)
        with self._tx() as conn:
            conn.executemany(
                "INSERT INTO state(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [(f"{PROMO_KEY}{pid}", f"{code}|{until}") for pid in product_ids])
        return until

    def clear_promos(self) -> int:
        """Dừng mọi khuyến mãi đang chạy. Trả số món."""
        with self._tx() as conn:
            keys = [(key,) for key in _state_prefix(conn, PROMO_KEY)]
            conn.executemany("DELETE FROM state WHERE key = ?", keys)
        return len(keys)

    def promo_preview(self, product_id: int, code: str) -> Product | None:
        """Món như khách sẽ thấy nếu chạy mức này (không ghi gì): giá thấp có thể loại nguồn dự phòng nên tồn kho đổi."""
        with self._read() as conn:
            raw = _load_product(conn, product_id)
            return _shown(conn, raw, promos={product_id: (code, utcnow())}) if raw else None

    def clear_promo(self, product_id: int) -> None:
        self.delete_state(f"{PROMO_KEY}{product_id}")

    def pop_expired_promos(self) -> list[int]:
        """Xoá các khuyến mãi đã hết giờ, trả id món. Giá đã tự về giá thường từ đúng lúc hết, đây chỉ là dọn và báo."""
        now = utcnow()
        if all(value.partition("|")[2] > now for value in self.states_with_prefix(PROMO_KEY).values()):
            return []  # vòng nền gọi liên tục: không giành khoá ghi khi chẳng có gì để dọn
        with self._tx() as conn:
            gone = [key for key, value in _state_prefix(conn, PROMO_KEY).items() if value.partition("|")[2] <= now]
            conn.executemany("DELETE FROM state WHERE key = ?", [(key,) for key in gone])
        return [int(key.removeprefix(PROMO_KEY)) for key in gone]

    # ---------- mã giảm giá (PLAN-269) ----------

    def coupons(self) -> list[Coupon]:
        """Mọi mã, mã còn dùng được trước, rồi mã mới hết hạn trước."""
        with self._read() as conn:
            found = [_coupon(conn, key.removeprefix(COUPON_KEY)) for key in _state_prefix(conn, COUPON_KEY)]
        return sorted(sorted(found, key=lambda c: c.until, reverse=True), key=lambda c: not c.live)

    def coupon(self, code: str) -> Coupon | None:
        with self._read() as conn:
            return _coupon(conn, code)

    def create_coupon(self, code: str, level: str, max_uses: int, days: int, only: int | None = None) -> Coupon | None:
        """None = tên mã đã có (kể cả mã cũ: khách từng dùng tên đó sẽ bị báo «đã dùng»)."""
        with self._tx() as conn:
            value = json.dumps({"level": level, "max_uses": max_uses, "until": _hours_ahead(days * 24),
                                **({"only": only} if only else {})})
            done = conn.execute("INSERT INTO state(key, value) VALUES (?, ?) ON CONFLICT(key) DO NOTHING",
                                (f"{COUPON_KEY}{code}", value)).rowcount
            return _coupon(conn, code) if done else None

    def stop_coupon(self, code: str) -> Coupon | None:
        with self._tx() as conn:
            row = conn.execute("SELECT value FROM state WHERE key = ?", (f"{COUPON_KEY}{code}",)).fetchone()
            if row is None:
                return None
            conn.execute("UPDATE state SET value = ? WHERE key = ?",
                         (json.dumps({**json.loads(row["value"]), "stopped": True}), f"{COUPON_KEY}{code}"))
            return _coupon(conn, code)

    def quote(self, user_id: int, product_id: int, quantity: int, coupon: str | None = None) -> tuple[int, int]:
        """(giá 1 món khi dùng mã, giá không dùng mã) — cùng phép tính với `buy`. Mã không dùng được thì ném StoreError."""
        with self._read() as conn:
            raw = _load_product(conn, product_id)
            if raw is None:
                raise StoreError("product_not_found")
            raw = _with_promo(raw, _promos(conn))
            product = _shown(conn, raw)
            level = _coupon_level(conn, coupon, user_id, product_id, own_qr=False) if coupon else None
            own = _own_price(conn, user_id, product_id)
            src, from_stock, basis = _source_for(conn, raw, quantity, cap=_promised(conn, product, quantity, own, coupon, level))
            if src is None:
                raise StoreError("out_of_stock", available=product.stock)
            unit, full, _ = _sale_unit(product, basis, from_stock, quantity, 0, _ctv_bps(conn, user_id), level, own)
        if coupon and unit >= full:
            raise StoreError("coupon_no_gain")
        return unit, full

    # ---------- giá riêng cho một khách (PLAN-282) ----------

    def set_own_price(self, user_id: int, product_id: int, price: int, once: bool) -> None:
        with self._tx() as conn:
            last = conn.execute("SELECT COALESCE(MAX(id), 0) FROM orders").fetchone()[0]
            conn.execute("INSERT INTO state(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                         (f"{OWN_KEY}{user_id}:{product_id}", json.dumps({"price": price, "once": once, "after": last})))

    def drop_own_price(self, user_id: int, product_id: int) -> None:
        self.delete_state(f"{OWN_KEY}{user_id}:{product_id}")

    def own_price(self, user_id: int, product_id: int) -> OwnPrice | None:
        return next((p for p in self.own_prices(user_id) if p.product_id == product_id), None)

    def own_prices(self, user_id: int | None = None) -> list[OwnPrice]:
        """Giá riêng còn dùng được của một khách (None = mọi khách)."""
        with self._read() as conn:
            found = []
            for key, value in _state_prefix(conn, OWN_KEY if user_id is None else f"{OWN_KEY}{user_id}:").items():
                who, pid = (int(x) for x in key.removeprefix(OWN_KEY).split(":"))
                price = _own_price(conn, who, pid)
                if price is not None:
                    found.append(OwnPrice(who, pid, price, bool(json.loads(value).get("once"))))
            return found

    def own_units(self, user_id: int) -> dict[int, int]:
        """{món: giá khách này sẽ trả khi mua 1 món} cho các món có giá riêng, đã xét giá vốn của nguồn sẽ lấy."""
        prices = self.own_prices(user_id)
        units = {}
        with self._read() as conn:
            for own in prices:
                raw = _load_product(conn, own.product_id)
                if raw is None:
                    continue
                raw = _with_promo(raw, _promos(conn))
                src, from_stock, basis = _source_for(conn, raw, 1, toss=False, cap=own.price)
                cost = basis if src else raw.cost  # hết hàng: vẫn hiện giá riêng để khách biết
                units[own.product_id] = own.price if src is None else _sale_unit(
                    _shown(conn, raw), cost, from_stock, 1, 0, _ctv_bps(conn, user_id), None, own.price)[0]
        return units

    def recent_users(self, limit: int, skip: Iterable[int] = ()) -> list[User]:
        skip = list(skip)
        with self._read() as conn:
            return [_user(r) for r in conn.execute(
                f"SELECT * FROM users WHERE user_id > 0 AND blocked_at IS NULL AND user_id NOT IN ({','.join('?' * len(skip))}) "
                "ORDER BY last_seen_at DESC LIMIT ?", (*skip, limit))]

"""Dòng tiền, chi phí, vốn nạp nguồn."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone

from store.repo.models import (
    AUTO_CAPITAL_BY,
    FUNDS_MIN_DELTA,
    FUNDS_QUIET_SEC,
    ICT,
    ORDER_SUPPLIER_SQL,
    WALLET_SQL,
    StoreError,
    utcnow,
)
from store.repo.rows import _SOLD_SQL, _not_in, _utc_iso
from store.stars_ledger import as_utc, finish_reconciliation, reconciliation_cost
from store.suppliers import FATCAT, funds_base_key, label

_ZERO_TOTALS = {"orders": 0, "revenue": 0, "cost": 0, "cash_in": 0, "handed": 0, "adjust": 0, "expense": 0}


def _sales_summary(conn: sqlite3.Connection, where: str, args: tuple) -> dict[str, int]:
    """Đơn đã giao khớp `where`. Lãi = doanh thu − giá vốn − khoản chi gắn với đơn (giá gốc món shop tự làm ghi ở đó)."""
    row = conn.execute(
        f"""SELECT COUNT(*), SUM({_SOLD_SQL}), SUM(o.total - o.refunded), SUM(COALESCE(o.unit_cost, 0) * {_SOLD_SQL}),
                   SUM((SELECT SUM(e.amount) FROM expenses e WHERE e.order_id = o.id))
            FROM orders o WHERE o.status IN ('done', 'partial') AND {where}""", args).fetchone()
    orders, items, revenue, cost, expense = (int(v or 0) for v in row)
    return {"orders": orders, "items": items, "revenue": revenue, "profit": revenue - cost - expense}


def _by_customer(admins: Iterable[int]) -> tuple[str, tuple[int, ...]]:
    """Mảnh SQL «đơn `o` là của khách»: khách tự mua, hoặc admin mua hộ (PLAN-295)."""
    not_admin, ids = _not_in(admins)
    return f"(o.user_id {not_admin} OR o.for_customer IS NOT NULL)", ids


def _daily_totals(conn: sqlite3.Connection, start: str, end: str | None, admins: tuple[int, ...] = (),
                  admin_side: bool = False) -> dict[str, dict[str, int]]:
    """{ngày VN "YYYY-MM-DD": đơn, doanh thu, vốn, tiền chuyển vào, admin cộng/trừ tay, khoản chi} trong [start, end).
    Mặc định chỉ tiền của khách (bỏ tài khoản `admins`) + khoản chi; admin_side=True: chỉ tiền tài khoản admin."""
    end = end or "9999"
    not_admin, ids = _not_in(admins)
    by_customer, _ = _by_customer(admins)
    who = f"NOT (user_id {not_admin})" if admin_side else f"user_id {not_admin}"
    out: dict[str, dict[str, int]] = {}

    def add(day: str, **values: int) -> None:
        row = out.setdefault(day, dict(_ZERO_TOTALS))
        for name, value in values.items():
            row[name] += int(value or 0)

    for day, orders, revenue, cost, handed in conn.execute(
        f"""SELECT date(o.created_at, '+7 hours'), COUNT(*), SUM(o.total - o.refunded),
                   SUM(COALESCE(o.unit_cost, 0) * {_SOLD_SQL}),
                   SUM(CASE WHEN o.for_customer IS NOT NULL THEN o.total - o.refunded ELSE 0 END)
            FROM orders o WHERE o.status IN ('done', 'partial') AND o.created_at >= ? AND o.created_at < ?
            AND {'NOT ' if admin_side else ''}{by_customer} GROUP BY 1""", (start, end, *ids)):
        add(day, orders=orders, revenue=revenue, cost=cost, handed=handed)
    for day, amount in conn.execute(
        f"""SELECT date(resolved_at, '+7 hours'), SUM(credited) FROM topups
            WHERE status = 'paid' AND resolved_at >= ? AND resolved_at < ? AND {who} GROUP BY 1""", (start, end, *ids)):
        add(day, cash_in=amount)
    for day, amount in conn.execute(
        f"""SELECT date(created_at, '+7 hours'), SUM(delta) FROM ledger
            WHERE kind = 'adjust' AND created_at >= ? AND created_at < ? AND {who} GROUP BY 1""", (start, end, *ids)):
        add(day, adjust=amount)
    if admin_side:
        return out
    for day, amount in conn.execute(
        """SELECT date(created_at, '+7 hours'), SUM(amount) FROM expenses
           WHERE created_at >= ? AND created_at < ? GROUP BY 1""", (start, end)):
        add(day, expense=amount)
    return out


def _sum_totals(rows: Iterable[dict[str, int]]) -> dict[str, int]:
    total = dict(_ZERO_TOTALS)
    for row in rows:
        for name in total:
            total[name] += row.get(name, 0)
    total["profit"] = total["revenue"] - total["cost"]  # lãi gộp
    total["net"] = total["profit"] - total["expense"]  # lãi ròng sau khoản chi ngoài bot
    return total


def _net_charge(charged: int | None, upstream_refunded: int | None, missing: int, delivered: int) -> int | None:
    """Tổng tiền FatCat giữ lại cho số món đã giao. None = chưa đủ số để ghi chính xác.

    Giao đủ: price là tổng đã trừ. Giao thiếu: price trừ phần FatCat hoàn. Chỉ trả số khi chia hết
    cho số món đã giao, để unit_cost × số món đúng bằng tiền ví mất, không làm tròn."""
    if charged is None or delivered < 1:
        return None
    net = int(charged) if missing == 0 else None
    if missing and upstream_refunded is not None:
        net = int(charged) - int(upstream_refunded)
    if net is None or net < 0 or net % delivered != 0:
        return None
    return net


class Money:
    # ---------- stats ----------

    def stats(self, admins: Iterable[int] = ()) -> dict[str, int]:
        """Số liệu admin. Doanh thu chỉ tính đơn đã giao (trừ phần hoàn); vốn = giá vốn × số món thực giao.
        `admins`: tài khoản admin — tiền tự nạp / tự mua của admin không tính là của khách."""
        not_admin, args = _not_in(admins)
        by_customer, _ = _by_customer(admins)
        today = datetime.now(ICT).replace(hour=0, minute=0, second=0, microsecond=0)
        periods = {
            "today": today.astimezone(timezone.utc).isoformat(timespec="seconds"),
            "7d": (today - timedelta(days=6)).astimezone(timezone.utc).isoformat(timespec="seconds"),
            "all": "",
        }
        with self._read() as conn:
            def one(sql: str, *args) -> int:
                return int(conn.execute(sql, args).fetchone()[0] or 0)

            result = {
                "users": one("SELECT COUNT(*) FROM users"),
                "buyers": one("SELECT COUNT(DISTINCT user_id) FROM orders WHERE status IN ('done', 'partial')"),
                "balances": one(f"SELECT SUM(balance) FROM users WHERE user_id {not_admin}", *args),
                "pending_topups": one("SELECT COUNT(*) FROM topups WHERE status = 'pending'"),
                "pending_orders": one("SELECT COUNT(*) FROM orders WHERE status = 'pending'"),
                "stock": one("SELECT COUNT(*) FROM stock_items WHERE status = 'available'"),
            }
            for name, since in periods.items():
                row = conn.execute(
                    f"""SELECT COUNT(*), SUM(o.total - o.refunded), SUM(COALESCE(o.unit_cost, 0) * {_SOLD_SQL})
                        FROM orders o WHERE o.status IN ('done', 'partial') AND o.created_at >= ?
                        AND {by_customer}""",
                    (since, *args),
                ).fetchone()
                result[f"orders_{name}"] = int(row[0] or 0)
                result[f"revenue_{name}"] = int(row[1] or 0)
                result[f"cost_{name}"] = int(row[2] or 0)
                result[f"expense_{name}"] = one("SELECT SUM(amount) FROM expenses WHERE created_at >= ?", since)
                result[f"profit_{name}"] = result[f"revenue_{name}"] - result[f"cost_{name}"] - result[f"expense_{name}"]
                result[f"topup_{name}"] = one(
                    f"SELECT SUM(credited) FROM topups WHERE status = 'paid' AND resolved_at >= ? AND user_id {not_admin}",
                    since, *args)
                result[f"refunded_{name}"] = one(
                    "SELECT SUM(refunded) FROM orders WHERE refunded > 0 AND created_at >= ?", since)
            return result

    def cashflow(self, days: int | None = 7, top: int = 5, admins: Iterable[int] = ()) -> dict:
        """Báo cáo «Dòng tiền & biên lãi» cho một kỳ: `days` ngày tính theo lịch VN (1 = hôm nay), None = từ đầu.
        Trả tổng kỳ, kỳ liền trước (để so sánh), diễn biến (ngày ≤ 7 ngày · tuần với 30 ngày · tháng với từ đầu),
        món lãi nhất trong kỳ, tiền đang giữ hộ khách. Cách tính như stats(): doanh thu = đơn đã giao trừ phần hoàn,
        vốn = giá vốn × số món thực giao (hàng tự nhập không có giá vốn).
        `admins`: tiền admin tự nạp / tự mua tách riêng thành «admin», không tính vào khách. Đơn admin mua hộ khách là
        của khách; `handed` là tiền khách trả qua admin cho các đơn đó (bot không thấy tiền này vào ví)."""
        admins = tuple(admins)
        not_admin, args = _not_in(admins)
        by_customer, _ = _by_customer(admins)
        today = datetime.now(ICT).replace(hour=0, minute=0, second=0, microsecond=0)
        with self._read() as conn:
            if days is None:
                first = conn.execute(
                    "SELECT MIN(t) FROM (SELECT MIN(created_at) AS t FROM orders "
                    "UNION ALL SELECT MIN(resolved_at) FROM topups WHERE status = 'paid' "
                    "UNION ALL SELECT MIN(created_at) FROM expenses)").fetchone()[0]
                first_day = (datetime.fromisoformat(first).astimezone(ICT).replace(hour=0, minute=0, second=0,
                                                                                  microsecond=0)
                             if first else today)
            else:
                first_day = today - timedelta(days=days - 1)
            start = _utc_iso(first_day)
            daily = _daily_totals(conn, start, None, admins)
            previous = (_sum_totals(_daily_totals(conn, _utc_iso(first_day - timedelta(days=days)), start, admins)
                                    .values()) if days else None)
            admin_total = (_sum_totals(_daily_totals(conn, start, None, admins, admin_side=True).values())
                           if admins else None)
            balances = int(conn.execute(f"SELECT SUM(balance) FROM users WHERE user_id {not_admin}",
                                        args).fetchone()[0] or 0)
            admin_balance = (int(conn.execute(f"SELECT SUM(balance) FROM users WHERE NOT (user_id {not_admin})",
                                              args).fetchone()[0] or 0) if admins else 0)
            capital = int(conn.execute("SELECT SUM(amount) FROM capital WHERE supplier = ?",
                                       (FATCAT,)).fetchone()[0] or 0)
            capital_count = int(conn.execute("SELECT COUNT(*) FROM capital WHERE supplier = ?", (FATCAT,)).fetchone()[0] or 0)
            used_all = int(conn.execute(
                f"""SELECT SUM(COALESCE(o.unit_cost, 0) * {_SOLD_SQL}) FROM orders o
                    WHERE o.status IN ('done', 'partial') AND {WALLET_SQL} AND {ORDER_SUPPLIER_SQL} = ?""", (FATCAT,)).fetchone()[0] or 0)
            names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM products")}
            scope = f"o.created_at >= ? AND {by_customer}"
            ctv = _sales_summary(conn, f"{scope} AND o.ctv_bps > 0", (start, *args))
            retail = _sales_summary(conn, f"{scope} AND o.ctv_bps = 0", (start, *args))
            refunded = int(conn.execute(f"SELECT SUM(o.refunded) FROM orders o WHERE {scope}",
                                        (start, *args)).fetchone()[0] or 0)

        span = (today - first_day).days + 1
        day_keys = [(today - timedelta(days=back)).date().isoformat() for back in range(span)]  # mới nhất trước
        if days is None:
            unit, groups = "month", {}
            for key in day_keys:
                groups.setdefault(key[:7], []).append(key)
        elif days > 7:
            unit, groups = "week", {}
            for i in range(0, len(day_keys), 7):
                chunk = day_keys[i:i + 7]
                groups[f"{chunk[-1]}|{chunk[0]}"] = chunk
        else:
            unit, groups = "day", {key: [key] for key in day_keys} if days > 1 else {}
        buckets = [{"key": key, **_sum_totals(daily.get(k, {}) for k in keys)} for key, keys in groups.items()]

        products = [
            {"name": names.get(pid, f"#{pid}"), "sold": n, "revenue": revenue, "profit": revenue - cost}
            for pid, (n, revenue, cost) in self.sales_by_product(since=start, exclude=admins).items()
        ]
        waiting_orders, waiting_cost = self.waiting_summary()
        return {
            "days": days,
            "from": first_day.date().isoformat(),
            "to": today.date().isoformat(),
            "total": _sum_totals(daily.values()),
            "previous": previous,
            "unit": unit,
            "buckets": buckets,
            "top": sorted(products, key=lambda p: p["profit"], reverse=True)[:top],
            "ctv": ctv,  # đơn đặt lúc đang là CTV; `retail` là phần còn lại
            "retail": retail,
            "refunded": refunded,  # đã hoàn vào ví khách cho đơn trong kỳ
            "balances": balances,
            "admin": admin_total,  # None = không tách admin
            "admin_balance": admin_balance,
            "capital": capital,  # tổng admin đã ghi nạp ví FatCat (từ đầu)
            "capital_count": capital_count,
            "capital_used": used_all,  # vốn FatCat đã dùng cho mọi đơn đã giao (cả đơn admin tự mua), từ đầu
            "waiting_orders": waiting_orders,
            "waiting_cost": waiting_cost,
        }

    # ---------- khoản chi ngoài bot ----------

    def add_expense(self, amount: int, note: str, by: str, order_id: int | None = None) -> int:
        if amount <= 0 or not note.strip():
            raise StoreError("bad_amount")
        with self._tx() as conn:
            if order_id is not None and conn.execute("SELECT 1 FROM orders WHERE id = ?", (order_id,)).fetchone() is None:
                order_id = None
            cur = conn.execute(
                "INSERT INTO expenses(amount, note, order_id, created_by, created_at) VALUES (?, ?, ?, ?, ?)",
                (amount, note.strip()[:200], order_id, by, utcnow()),
            )
            return int(cur.lastrowid)

    def order_expense(self, order_id: int) -> int:
        with self._read() as conn:
            return int(conn.execute("SELECT SUM(amount) FROM expenses WHERE order_id = ?", (order_id,)).fetchone()[0] or 0)

    def recent_expenses(self, limit: int = 10) -> list[dict]:
        with self._read() as conn:
            rows = conn.execute("SELECT * FROM expenses ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def get_expense(self, expense_id: int) -> dict | None:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        return dict(row) if row else None

    def delete_expense(self, expense_id: int) -> bool:
        """Xoá khoản admin ghi nhầm (chỉ bảng expenses, không đụng ví khách / đơn)."""
        with self._tx() as conn:
            return conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,)).rowcount > 0

    # ---------- vốn nạp ví FatCat ----------

    def add_capital(self, amount: int, note: str, by: str, supplier: str = FATCAT) -> int:
        if amount == 0:
            raise StoreError("bad_amount")
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT INTO capital(amount, note, created_by, created_at, supplier) VALUES (?, ?, ?, ?, ?)",
                (amount, note.strip()[:200], by, utcnow(), supplier))
            return int(cur.lastrowid)

    def reconcile_funds(self, balance: int, read_at: datetime, supplier: str = FATCAT) -> int | None:
        """Tự đối chiếu ví một nguồn (mặc định FatCat) sau mỗi lần đọc số dư. Lẽ ra còn = mốc trước − giá vốn đơn bot giao từ mốc đó;
        số dư thực lệch ≥ FUNDS_MIN_DELTA → tự ghi một dòng sổ vốn (dương: anh nạp / FatCat hoàn; âm: FatCat trừ
        ngoài bot, vd anh mua thẳng). Chỉ đối chiếu lúc yên: không có đơn đang gọi FatCat và không đơn nào vừa đổi
        trạng thái trong FUNDS_QUIET_SEC giây (tránh tính đơn FatCat đã trừ mà bot chưa ghi). Lệch nhỏ cộng dồn.
        Lần đầu chỉ đặt mốc. Trả id dòng sổ vốn vừa ghi, hoặc None."""
        read_iso = read_at.astimezone(timezone.utc).isoformat(timespec="seconds")
        snapshot_iso = read_at.astimezone(timezone.utc).isoformat()
        with self._tx() as conn:
            stars = supplier == FATCAT  # Stars chỉ lấy hàng FatCat
            stars_cost = reconciliation_cost(conn, snapshot_iso) if stars else 0
            if stars_cost is None:
                return None  # Unresolved XTR exposure must not become phantom capital.
            row = conn.execute("SELECT value FROM state WHERE key = ?", (funds_base_key(supplier),)).fetchone()
            base = json.loads(row["value"]) if row else None

            def save(expected: int) -> None:
                conn.execute(
                    "INSERT INTO state(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (funds_base_key(supplier), json.dumps({"balance": expected, "at": read_iso,
                                                "snapshot_started_at": snapshot_iso})))

            if base is None:
                save(balance)
                if stars:
                    finish_reconciliation(conn, snapshot_iso)
                elif balance:  # nguồn mới bật: ghi luôn số đang có để sổ vốn khớp từ đầu
                    conn.execute(
                        "INSERT INTO capital(amount, note, created_by, created_at, supplier) VALUES (?, ?, ?, ?, ?)",
                        (balance, f"số dư ví {label(supplier)} lúc bật nguồn", "setup", read_iso, supplier))
                return None
            marker = base.get("snapshot_started_at") or base.get("at")
            try:
                previous = as_utc(datetime.fromisoformat(marker)) if marker else None
            except (TypeError, ValueError):
                return None  # mốc hỏng: không ghi sổ vốn, cũng không làm chết lần đọc số dư
            if previous is not None and as_utc(read_at) < previous:
                return None  # số đọc cũ hơn mốc (tiến trình kia vừa đối chiếu)
            quiet_from = (read_at - timedelta(seconds=FUNDS_QUIET_SEC)).astimezone(timezone.utc).isoformat(
                timespec="seconds")
            busy = conn.execute(
                f"""SELECT 1 FROM orders o WHERE ((o.status = 'pending' AND o.waiting_funds = 0)
                   OR (o.unit_cost IS NOT NULL AND o.updated_at >= ?)) AND {WALLET_SQL} AND {ORDER_SUPPLIER_SQL} = ? LIMIT 1""",
                (quiet_from, supplier)).fetchone()
            if busy:
                return None
            bot_cost = int(conn.execute(
                f"""SELECT SUM(COALESCE(o.unit_cost, 0) * {_SOLD_SQL}) FROM orders o
                    WHERE o.status IN ('done', 'partial') AND o.updated_at >= ? AND o.updated_at <= ?
                    AND {WALLET_SQL} AND {ORDER_SUPPLIER_SQL} = ?""",
                (base["at"], read_iso, supplier)).fetchone()[0] or 0)
            expected = int(base["balance"]) - bot_cost - stars_cost
            delta = balance - expected
            capital_id = None
            if abs(delta) >= FUNDS_MIN_DELTA:
                who = label(supplier)
                note = (f"tự ghi: ví {who} tăng ngoài đơn bot (anh nạp?)" if delta > 0
                        else f"tự ghi: {who} trừ ngoài đơn bot (anh mua thẳng trên {who}?)")
                capital_id = int(conn.execute(
                    "INSERT INTO capital(amount, note, created_by, created_at, supplier) VALUES (?, ?, ?, ?, ?)",
                    (delta, note, AUTO_CAPITAL_BY, read_iso, supplier)).lastrowid)
                expected = balance
            save(expected)
            if stars:
                finish_reconciliation(conn, snapshot_iso)
            return capital_id

    def auto_capital_after(self, last_id: int) -> list[dict]:
        with self._read() as conn:
            rows = conn.execute("SELECT * FROM capital WHERE created_by = ? AND id > ? ORDER BY id",
                                (AUTO_CAPITAL_BY, last_id)).fetchall()
        return [dict(row) for row in rows]

    def get_capital(self, capital_id: int) -> dict | None:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM capital WHERE id = ?", (capital_id,)).fetchone()
        return dict(row) if row else None

    def order_cost(self, order_id: int) -> int | None:
        """Vốn FatCat của một đơn = giá vốn × số món thực giao; hàng tự nhập (không giá vốn) → None."""
        with self._read() as conn:
            row = conn.execute(f"SELECT o.unit_cost, {_SOLD_SQL} FROM orders o WHERE o.id = ?", (order_id,)).fetchone()
        return None if row is None or row[0] is None else int(row[0]) * int(row[1] or 0)

    def last_synced(self, supplier: str = FATCAT) -> str | None:
        """Lần đồng bộ một nguồn gần nhất (synced_at mới nhất của món nguồn đó)."""
        with self._read() as conn:
            return conn.execute("SELECT MAX(synced_at) FROM products WHERE upstream_id IS NOT NULL AND supplier = ?",
                                (supplier,)).fetchone()[0]

    def capital_count(self, supplier: str = FATCAT) -> int:
        with self._read() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM capital WHERE supplier = ?", (supplier,)).fetchone()[0])

    def capital_total(self, supplier: str = FATCAT) -> int:
        with self._read() as conn:
            return int(conn.execute("SELECT SUM(amount) FROM capital WHERE supplier = ?",
                                    (supplier,)).fetchone()[0] or 0)

    def recent_capital(self, limit: int = 10, supplier: str = FATCAT) -> list[dict]:
        with self._read() as conn:
            rows = conn.execute("SELECT * FROM capital WHERE supplier = ? ORDER BY id DESC LIMIT ?",
                                (supplier, limit)).fetchall()
        return [dict(row) for row in rows]

    def delete_capital(self, capital_id: int) -> bool:
        """Xoá lần ghi nạp nhầm (chỉ dòng ghi chép, không đụng ví FatCat)."""
        with self._tx() as conn:
            return conn.execute("DELETE FROM capital WHERE id = ?", (capital_id,)).rowcount > 0

    def recent_ledger(self, limit: int = 15) -> list[dict]:
        """Các lần tiền vào / ra ví khách, mới nhất trước (nạp, mua, hoàn, admin cộng/trừ)."""
        with self._read() as conn:
            rows = conn.execute(
                """SELECT l.delta, l.balance_after, l.kind, l.ref, l.note, l.created_at, u.username, u.first_name,
                          l.user_id FROM ledger l JOIN users u ON u.user_id = l.user_id
                   ORDER BY l.id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

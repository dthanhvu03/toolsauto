"""Số liệu đối soát chỉ đọc, không có thông tin cá nhân (PLAN-223). Nguồn duy nhất: DB Cashbot, mở `mode=ro`.

Mỗi dòng: ngày (giờ VN) × sàn × nguồn × trạng thái. Ngày tính theo lúc việc xảy ra: khách vào bot, tạo link, bấm link,
đặt đơn, chuyển tiền. Tiền là số nguyên VND. Số thực nhận của Shopee chỉ có theo kỳ thanh toán (gộp cả đơn ngoài bot)
nên nằm ở `totals`, không chia giả theo ngày hay nguồn.
"""

from __future__ import annotations

import csv
import io
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cashback_bot import money_flow
from cashback_bot.attribution import describe

VN = timedelta(hours=7)
NUMBERS = ("new_users", "links", "clicks", "orders", "commission_vnd", "cashback_vnd", "paid_vnd")
KEYS = ("day", "platform", "source", "campaign", "last_source", "last_campaign", "status")
NOTES = (
    "Nguồn đơn lấy theo link đã khớp; link tạo trước khi có theo dõi nguồn thì dùng nguồn đầu tiên của khách.",
    "unattributed: khách vào bot không kèm mã nguồn. Tìm trong Telegram / Zalo cũng rơi vào đây.",
    "clicks là lượt bấm Shopee báo về; TikTok Shop không báo lượt bấm.",
    "commission_vnd và cashback_vnd của đơn chưa chốt là số dự kiến, có thể giảm hoặc về 0.",
)


def _open(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    return conn


def public_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """Các con số trang chủ đang hiện: link thật sự đã tạo, đơn không bị huỷ / từ chối, khách đã nhận tiền."""
    one = lambda sql: int(conn.execute(sql).fetchone()[0] or 0)  # noqa: E731
    return {
        "users": one("SELECT COUNT(*) FROM telegram_users"),
        "links": one("SELECT COUNT(*) FROM link_requests WHERE link_status = 'created'"),
        "orders": one("SELECT COUNT(*) FROM cashback_entries WHERE status != 'cancelled' "
                      "AND conversion_id NOT LIKE '%:clawback:%' AND conversion_id NOT LIKE '%:ref'"),
        "paid_users": one("SELECT COUNT(DISTINCT telegram_user_id) FROM cashback_payouts WHERE status = 'paid_confirmed'"),
    }


def _order_status(row) -> str:
    if "CANCEL" in (row["order_status"] or "").upper():
        return "cancelled"
    if row["validation_status"] in ("REJECTED", "FRAUD") or row["entry_status"] == "cancelled":
        return "rejected"
    if row["entry_status"] == "available":
        return "in_wallet_or_paid"
    return "approved" if row["settlement_status"] == "SETTLED" else "waiting"


def _has(conn: sqlite3.Connection, table: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone() is not None


def report(db_path: str, days: int = 30, now: datetime | None = None, shown: dict[str, int] | None = None) -> dict:
    """`shown`: số web đang hiện (đệm 10 phút), để so với dữ liệu gốc."""
    moment = now or datetime.now(timezone.utc)
    since = ((moment + VN).date() - timedelta(days=days - 1)).isoformat()
    table: dict[tuple, dict[str, int]] = defaultdict(lambda: dict.fromkeys(NUMBERS, 0))

    with closing(_open(db_path)) as conn:
        conn.execute("BEGIN")  # mọi số của một báo cáo lấy từ cùng một ảnh chụp
        users = {r[0]: r[1] for r in conn.execute(
            "SELECT CAST(substr(key, 5) AS INTEGER), value FROM bot_state WHERE key LIKE 'src:%'")}
        links: dict[int, tuple[str, str]] = {}
        last = {}
        if _has(conn, "link_attribution"):
            links = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT link_id, first_code, last_code FROM link_attribution")}
            last = dict(conn.execute("SELECT telegram_user_id, last_code FROM user_attribution").fetchall())

        def add(day, platform, user, link, status, **numbers) -> None:
            if not day or day < since:
                return
            first, latest = links.get(link) or (users.get(user), users.get(user) if link else last.get(user, users.get(user)))
            row = table[(day, platform, *describe(first), *describe(latest), status)]
            for key, value in numbers.items():
                row[key] += int(value or 0)

        day = "date({}, '+7 hours')"
        for r in conn.execute(f"SELECT {day.format('created_at')} d, telegram_user_id u FROM telegram_users"):
            add(r["d"], "zalo" if r["u"] < 0 else "telegram", r["u"], None, "new_user", new_users=1)
        for r in conn.execute(f"SELECT {day.format('created_at')} d, id, platform, telegram_user_id u FROM link_requests "
                              "WHERE link_status = 'created'"):
            add(r["d"], r["platform"], r["u"], r["id"], "link", links=1)
        for r in conn.execute(f"SELECT {day.format('COALESCE(c.click_time, c.created_at)')} d, l.id, l.platform, "
                              "l.telegram_user_id u FROM shopee_clicks c JOIN link_requests l ON l.sub_id = c.sub_id"):
            add(r["d"], r["platform"], r["u"], r["id"], "click", clicks=1)
        for r in conn.execute(
                f"SELECT {day.format('COALESCE(c.purchase_time, c.created_at)')} d, c.*, e.status entry_status, "
                "e.commission_vnd entry_commission, e.cashback_vnd FROM shopee_conversions c "
                "LEFT JOIN cashback_entries e ON e.conversion_id = c.conversion_id WHERE c.matched_link_id IS NOT NULL"):
            commission = r["entry_commission"] if r["entry_commission"] is not None else r["net_commission_vnd"]
            add(r["d"], r["platform"], r["telegram_user_id"], r["matched_link_id"], _order_status(r), orders=1,
                commission_vnd=commission, cashback_vnd=r["cashback_vnd"])
        for r in conn.execute(
                f"SELECT {day.format('p.decided_at')} d, a.amount_vnd, p.telegram_user_id u, c.platform, c.matched_link_id l "
                "FROM payout_allocations a JOIN cashback_payouts p ON p.id = a.payout_id "
                "LEFT JOIN shopee_conversions c ON c.conversion_id = a.conversion_id WHERE p.status = 'paid_confirmed'"):
            add(r["d"], r["platform"] or "khac", r["u"], r["l"], "paid", paid_vnd=r["amount_vnd"])

        source = public_counts(conn)
        flow = money_flow.snapshot(conn)
        cost = conn.execute("SELECT value FROM bot_state WHERE key = 'ops_cost_monthly_vnd'").fetchone()

    customers = flow.customers
    rows = [dict(zip(KEYS, key), **numbers) for key, numbers in sorted(table.items(), reverse=True)]
    return {
        "generated_at": moment.astimezone(timezone.utc).isoformat(timespec="seconds"), "since": since, "days": days,
        "rows": rows,
        "totals": {
            **source,
            "received_vnd": flow.received_vnd,  # mọi kỳ đã khớp, gồm cả đơn ngoài bot
            "bot_commission_settled_vnd": flow.bot_commission_vnd,
            "commission_waiting_vnd": customers.unbilled_commission_vnd,
            "cashback_paid_vnd": customers.paid_vnd,
            "cashback_owed_vnd": customers.waiting_vnd + customers.in_wallet_vnd + customers.reserved_vnd,
            "contribution_vnd": flow.owner_vnd,  # tiền về − tiền hoàn của đơn trong kỳ, chưa trừ chi phí tháng
            "ops_cost_monthly_vnd": int(cost[0]) if cost and str(cost[0]).isdigit() else None,
        },
        "public_mismatch": {} if shown is None else {
            key: {"web": shown[key], "source": source[key]} for key in source if shown.get(key) != source[key]},
        "notes": list(NOTES),
    }


def to_csv(data: dict) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=(*KEYS, *NUMBERS))
    writer.writeheader()
    # Mã nguồn do link ngoài đặt: chặn ô bắt đầu bằng ký tự công thức khi mở bằng Excel.
    writer.writerows({k: "'" + v if isinstance(v, str) and v[:1] in "=+-@" else v for k, v in row.items()}
                     for row in data["rows"])
    return out.getvalue()

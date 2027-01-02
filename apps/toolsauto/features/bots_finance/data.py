"""Số liệu tiền của hai bot cho dashboard web (PLAN-211 đợt 1). Chỉ đọc.

- Cashbot: `storage/data/cashback.sqlite`, mở `mode=ro`, tính bằng đúng hàm bot đang dùng (`cashback.insights`,
  `money_flow`, `admin.handlers.reserve.resolve_policy`, `admin.panel.stored_rates`): không có công thức tiền thứ hai.
- AI Store: `storage/data/store.sqlite`, `StoreRepository` với kết nối `mode=ro` (`cashflow`, `stats` của bot).
- Không trả số tài khoản đầy đủ (chỉ 4 số cuối), khoá API, cookie. Không ghi gì vào hai DB.
"""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cashback import insights, membership, money_flow, platforms
from cashback.admin.common import SAMPLE_VND, TIERS
from cashback.admin.handlers.reserve import (
    ACCOUNT_KINDS,
    MAX_RESERVE_BPS,
    active_reserve,
    recent_commissions,
    resolve_policy,
    upcoming_reserves,
    upcoming_shares,
)
from cashback.admin.panel import stored_rates
from cashback.config import load_settings as load_cashbot_settings
from cashback.pricing import cashback_for
from store.config import load_settings as load_store_settings
from store.db import StoreRepository
from store.suppliers import label as supplier_label

ROOT = Path(__file__).resolve().parents[4]
ICT = insights.ICT
PERIOD_DAYS = {"7d": 7, "30d": 30}
PAYOUT_LABELS = {
    "requested": "Mới gửi", "under_review": "Đang xem", "approved_for_payment": "Đã duyệt, chờ chuyển",
    "processing": "Đang chuyển", "sent_unconfirmed": "Đã chuyển, chờ xác nhận", "paid_confirmed": "Đã nhận",
    "needs_review": "Cần xem lại", "rejected": "Từ chối", "cancelled": "Huỷ", "failed": "Lỗi", "returned": "Bị trả lại",
}
OPEN_PAYOUTS = ("requested", "under_review", "approved_for_payment", "processing", "sent_unconfirmed", "needs_review")
RANK_LABELS = {"BRONZE": "Đồng", "SILVER": "Bạc", "GOLD": "Vàng"}


def _path(env_key: str, default: str) -> str:
    path = Path((os.getenv(env_key) or default).strip())
    return str(path if path.is_absolute() else ROOT / path)


def cashbot_db() -> str:
    return _path("CASHBACK_DB_PATH", "./storage/data/cashback.sqlite")


def store_db() -> str:
    return _path("STORE_DB_PATH", "./storage/data/store.sqlite")


@contextmanager
def cashbot(path: str | None = None) -> Iterator[sqlite3.Connection]:
    with insights.open_readonly(path or cashbot_db()) as conn:
        yield conn


class ReadOnlyStore(StoreRepository):
    """Kho AI Store chỉ đọc: mọi hàm ghi của bot sẽ lỗi `attempt to write a readonly database`."""

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 15000")
        return conn


def cashbot_admin_id() -> int | None:
    """Admin ghi vào nhật ký cho thao tác từ web: admin Telegram đầu tiên của Cashbot (chủ bot)."""
    ids = sorted(load_cashbot_settings(dotenv_path=ROOT / ".env").admin_user_ids)
    return ids[0] if ids else None


def store(path: str | None = None) -> ReadOnlyStore:
    return ReadOnlyStore(path or store_db())


def store_admins() -> tuple[int, ...]:
    """Tài khoản admin AI Store: tiền tự nạp / tự mua không tính là của khách (như báo cáo trong bot)."""
    try:
        return tuple(load_store_settings(dotenv_path=ROOT / ".env").admin_ids)
    except Exception:  # thiếu cấu hình AI Store trên máy chạy dashboard: vẫn hiện số, không tách admin
        return ()


def store_writer(path: str | None = None) -> StoreRepository:
    """Kho AI Store ghi được: chỉ cho thao tác đợt 2 (mức tăng giá, bật/tắt món, tạo lô duyệt Telegram)."""
    return StoreRepository(path or store_db())


def store_discount_bps() -> int:
    """Chiết khấu đại lý FatCat bot đang dùng để tính giá lẻ (FATCAT_DISCOUNT_BPS). Không đoán khi thiếu cấu hình:
    đổi mức tăng sẽ tính lại giá mọi món theo số này."""
    return load_store_settings(dotenv_path=ROOT / ".env").fatcat_discount_bps


def store_admin_id() -> int | None:
    admins = sorted(store_admins())
    return admins[0] if admins else None


def mask(account_no: str | None) -> str:
    text = str(account_no or "")
    return f"••••{text[-4:]}" if text else ""


def _iso(stamp: str | None) -> str | None:
    moment = insights.parse_stamp(stamp)
    return moment.isoformat() if moment else None


# --- Tổng quan ----------------------------------------------------------------------------------------------------


def _money(m: insights.Money) -> dict:
    return {"orders": m.orders, "customers": m.customers, "gmv": m.gmv, "commission": m.net, "cashback": m.cashback,
            "reserve": m.reserve, "margin": m.margin, "cancelled_orders": m.cancelled_orders,
            "cancelled_commission": m.cancelled_net, "settled_commission": m.settled_net,
            "ops_cost": m.ops_cost, "profit": m.profit}


def cashbot_summary(conn: sqlite3.Connection, period: str, now: datetime,
                    platform: platforms.Platform | None = None) -> dict:
    """platform: doanh thu của một sàn. Nợ khách, quỹ chi trả luôn là của cả hai sàn (khách chỉ có một ví)."""
    period = period if period in insights.PERIODS else "30d"
    since, days = insights.period_bounds(conn, period, now)
    current = insights.money(conn, since, days, platform=platform)
    previous = None
    if period in PERIOD_DAYS:
        # money() đếm từ mốc tới nay: kỳ liền trước = (từ đầu kỳ trước tới nay) − (kỳ này).
        both = insights.money(conn, since - timedelta(days=days), days * 2, platform=platform)
        previous = {"commission": both.net - current.net, "cashback": both.cashback - current.cashback,
                    "orders": both.orders - current.orders}
    snap = money_flow.snapshot(conn)
    c = snap.customers
    return {
        "period": period,
        "period_label": insights.PERIODS[period],
        "since": since.isoformat(),
        "money": _money(current),
        "platform": platform.code if platform else "",
        "by_platform": [{"code": p.code, "name": p.name, **_money(insights.money(conn, since, days, platform=p))}
                        for p in platforms.ALL],
        "previous": previous,
        "days": [{"day": p.day, "commission": p.net, "margin": p.margin, "orders": p.orders}
                 for p in insights.daily(conn, max(since, now - timedelta(days=92)), now, platform)],
        "owed": {"waiting_shopee": c.waiting_shopee_vnd, "waiting_hold": c.waiting_hold_vnd,
                 "in_wallet": c.in_wallet_vnd, "owed_back": c.owed_back_vnd, "reserved": c.reserved_vnd,
                 "paid": c.paid_vnd, "open_requests": c.open_requests},
        "fund": {"verified": snap.fund.verified, "batches": snap.fund.batches,
                 "allocatable": snap.fund.allocatable_vnd},
        "settlements": [{"period": p.period, "status": p.status, "commission": p.commission_vnd,
                         "payout": p.payout_vnd, "received": p.received_vnd, "customer": p.customer_vnd,
                         "platform": p.platform.code}
                        for p in snap.periods],
    }


def store_days(period: str, now: datetime) -> int | None:
    if period in PERIOD_DAYS:
        return PERIOD_DAYS[period]
    if period == "month":
        return now.astimezone(ICT).day
    return None  # «Từ đầu»


def store_summary(repo: StoreRepository, period: str, now: datetime) -> dict:
    return repo.cashflow(days=store_days(period, now), admins=store_admins())


# --- Giao dịch ra vào ---------------------------------------------------------------------------------------------


def transactions(cash_conn: sqlite3.Connection | None, repo: StoreRepository | None, since: datetime) -> list[dict]:
    """Dòng tiền thật vào / ra của hai bot, mới trước. Tiền vào: Shopee trả kỳ, khách nạp AI Store. Tiền ra: chuyển
    khách rút (lúc tiền rời tài khoản: `sent_unconfirmed`), nạp vốn FatCat, chi phí ngoài bot."""
    stamp = since.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    iso = since.astimezone(timezone.utc).isoformat(timespec="seconds")
    rows: list[dict] = []
    if cash_conn is not None:
        for r in cash_conn.execute(
                "SELECT id, period, shopee_payment_ref, bank_received_vnd, shopee_payout_vnd, status, updated_at FROM settlement_batches "
                "WHERE COALESCE(bank_received_vnd, shopee_payout_vnd) IS NOT NULL AND updated_at >= ?", (stamp,)):
            amount = r["bank_received_vnd"] if r["bank_received_vnd"] is not None else r["shopee_payout_vnd"]
            source = platforms.of_ref(r["shopee_payment_ref"]).name
            rows.append({"at": _iso(r["updated_at"]), "bot": "cashbot", "dir": "in", "kind": "shopee",
                         "label": f"{source} trả kỳ {r['period']}" + ("" if r["bank_received_vnd"] is not None
                                                                    else " (Sàn báo, chưa xác nhận về TK)"),
                         "amount": int(amount), "party": source, "ref": f"Kỳ #{r['id']} · {r['status']}"})
        for r in cash_conn.execute(
                """SELECT p.id, p.telegram_user_id, p.amount_vnd, p.bank_code, p.account_no, p.status, e.created_at,
                          u.username
                   FROM payout_events e JOIN cashback_payouts p ON p.id = e.payout_id
                   LEFT JOIN telegram_users u ON u.telegram_user_id = p.telegram_user_id
                   WHERE e.to_status = 'sent_unconfirmed' AND e.created_at >= ?""", (stamp,)):
            name = f"@{r['username']}" if r["username"] else f"#{r['telegram_user_id']}"
            rows.append({"at": _iso(r["created_at"]), "bot": "cashbot", "dir": "out", "kind": "payout",
                         "label": "Chuyển tiền khách rút", "amount": int(r["amount_vnd"]),
                         "party": f"{name} · {r['bank_code']} {mask(r['account_no'])}",
                         "ref": f"Rút #{r['id']} · {PAYOUT_LABELS.get(r['status'], r['status'])}"})
    if repo is not None:
        admins = set(store_admins())
        with repo._read() as conn:
            for r in conn.execute(
                    """SELECT t.id, t.user_id, COALESCE(t.credited, t.amount) AS amount, t.resolved_at, u.username,
                              u.first_name FROM topups t LEFT JOIN users u ON u.user_id = t.user_id
                       WHERE t.status = 'paid' AND t.resolved_at >= ?""", (iso,)):
                name = r["first_name"] or (f"@{r['username']}" if r["username"] else f"#{r['user_id']}")
                rows.append({"at": r["resolved_at"], "bot": "store", "dir": "in", "kind": "topup",
                             "label": "Khách nạp ví" + (" (admin tự nạp)" if r["user_id"] in admins else ""),
                             "amount": int(r["amount"]), "party": name, "ref": f"Nạp #{r['id']}"})
            for r in conn.execute("SELECT * FROM capital WHERE created_at >= ?", (iso,)):
                out = int(r["amount"]) > 0
                who = supplier_label(r["supplier"] if "supplier" in r.keys() else "fatcat")
                rows.append({"at": r["created_at"], "bot": "store", "dir": "out" if out else "in", "kind": "capital",
                             "label": f"Nạp vốn ví {who}" if out else "Rút vốn về", "amount": abs(int(r["amount"])),
                             "party": who, "ref": (r["note"] or f"Vốn #{r['id']}")[:80]})
            for r in conn.execute("SELECT id, amount, note, created_at FROM expenses WHERE created_at >= ?", (iso,)):
                rows.append({"at": r["created_at"], "bot": "store", "dir": "out", "kind": "expense",
                             "label": "Chi phí", "amount": int(r["amount"]), "party": "",
                             "ref": (r["note"] or f"Chi #{r['id']}")[:80]})
    return sorted(rows, key=lambda row: row["at"] or "", reverse=True)


# --- Ví khách, rút tiền -------------------------------------------------------------------------------------------


def _customer(c: insights.Customer) -> dict:
    return {"user_id": c.user_id, "label": c.label, "name": c.name, "channel": c.channel, "joined": _iso(c.joined),
            "last_active": _iso(c.last_active), "links": c.links, "orders": c.orders, "completed": c.completed,
            "cancelled": c.cancelled, "gmv": c.gmv, "commission": c.net, "cashback": c.cashback, "margin": c.margin,
            "wallet": c.wallet, "requested": c.requested, "paid": c.paid, "open_tickets": c.open_tickets,
            "blocked": c.blocked, "segment": c.segment, "flags": list(c.flags)}


def wallets(conn: sqlite3.Connection, now: datetime) -> list[dict]:
    return [_customer(c) for c in insights.customers(conn, now)]


def _payout(r: sqlite3.Row) -> dict:
    name = f"@{r['username']}" if r["username"] else f"#{r['telegram_user_id']}"
    return {"id": r["id"], "user_id": r["telegram_user_id"], "name": name, "amount": int(r["amount_vnd"]),
            "status": r["status"], "status_label": PAYOUT_LABELS.get(r["status"], r["status"]),
            "open": r["status"] in OPEN_PAYOUTS, "bank": f"{r['bank_code']} {mask(r['account_no'])}",
            "account_name": r["account_name"], "created_at": _iso(r["created_at"]), "decided_at": _iso(r["decided_at"])}


_PAYOUT_SQL = """SELECT p.*, u.username FROM cashback_payouts p
                 LEFT JOIN telegram_users u ON u.telegram_user_id = p.telegram_user_id"""


def payouts(conn: sqlite3.Connection, user_id: int | None = None) -> list[dict]:
    sql, args = (_PAYOUT_SQL + " WHERE p.telegram_user_id = ?", (user_id,)) if user_id else (_PAYOUT_SQL, ())
    return [_payout(r) for r in conn.execute(sql + " ORDER BY p.id DESC", args)]


def wallet_detail(conn: sqlite3.Connection, user_id: int, now: datetime) -> dict | None:
    found = next((c for c in insights.customers(conn, now) if c.user_id == user_id), None)
    if found is None:
        return None
    prof = insights.profile(conn, user_id)
    entries = [{"order": r["order_sn"] or r["conversion_id"], "item": r["item_name"], "commission": r["commission_vnd"],
                "cashback": r["cashback_vnd"], "status": r["status"], "label": insights.status_word(r["status"]),
                "purchase_time": _iso(r["purchase_time"]), "available_at": _iso(r["available_at"])}
               for r in conn.execute("SELECT * FROM cashback_entries WHERE telegram_user_id = ? "
                                     "ORDER BY COALESCE(purchase_time, created_at) DESC", (user_id,))]
    return {"customer": _customer(found), "bank": prof.bank, "bank_state": prof.bank_state, "entries": entries,
            "payouts": payouts(conn, user_id),
            "timeline": [{"at": _iso(e.at), "kind": e.kind, "text": e.text}
                         for e in insights.timeline(conn, user_id, limit=60)]}


# --- Hoa hồng ------------------------------------------------------------------------------------------------------


def _resolution(conn: sqlite3.Connection, now: datetime):
    """(cấu hình Cashbot, chính sách báo giá link mới lúc `now`) như `CashbackService._resolve_for`."""
    settings = load_cashbot_settings(dotenv_path=ROOT / ".env")
    columns = {r[1] for r in conn.execute("PRAGMA table_info(link_requests)")}
    v12 = settings.estimate_policy == "v1.2" and "estimate_policy" in columns
    resolution = resolve_policy(conn, now, v12=v12, default_share_bps=settings.cashback_rate_percent * 100,
                                fee_default=settings.estimate_fee_bps, tax_default=settings.estimate_tax_reserve_bps,
                                other_reserve_vnd=settings.estimate_other_reserve_vnd,
                                rounding_unit=settings.estimate_rounding_unit)
    return settings, resolution


def policy_defaults() -> dict[str, int]:
    """Mức khi chưa áp dụng lần nào (cấu hình .env), như AdminPanel dùng."""
    settings = load_cashbot_settings(dotenv_path=ROOT / ".env")
    return {"default_share_bps": settings.cashback_rate_percent * 100, "fee_default_bps": settings.estimate_fee_bps,
            "tax_default_bps": settings.estimate_tax_reserve_bps}


def policy_preview(conn: sqlite3.Connection, now: datetime, share_bps: int | None, tiers: dict[str, int],
                   fee_bps: int | None = None, tax_bps: int | None = None) -> dict:
    """Khách mỗi hạng nhận bao nhiêu trước / sau thay đổi: đơn mẫu và các link gần nhất, cùng công thức báo giá."""
    settings, resolution = _resolution(conn, now)
    rates = stored_rates(conn)
    after_rates = {code: int(tiers.get(code, rates[code])) for code in TIERS}
    share_after = resolution.share_bps if share_bps is None else int(share_bps)
    recent = recent_commissions(conn)

    def applied(rate_map: dict[str, int], share: int, code: str) -> int:
        return membership.share_bps(code, rate_map, share) if settings.membership_enabled else share

    rows = []
    for code in TIERS:
        before_bps, after_bps = applied(rates, resolution.share_bps, code), applied(after_rates, share_after, code)
        before_policy = replace(resolution, share_bps=before_bps)
        after_policy = replace(resolution, share_bps=after_bps,
                               fee_bps=resolution.fee_bps if fee_bps is None else int(fee_bps),
                               tax_reserve_bps=resolution.tax_reserve_bps if tax_bps is None else int(tax_bps))
        rows.append({
            "code": code, "label": RANK_LABELS.get(code, code), "before_bps": before_bps, "after_bps": after_bps,
            "capped": settings.membership_enabled and after_rates[code] > share_after,
            "sample_before": cashback_for(SAMPLE_VND, before_policy).cashback_vnd,
            "sample_after": cashback_for(SAMPLE_VND, after_policy).cashback_vnd,
            "recent_before": sum(cashback_for(c, before_policy).cashback_vnd for c in recent),
            "recent_after": sum(cashback_for(c, after_policy).cashback_vnd for c in recent),
        })
    return {"sample_vnd": SAMPLE_VND, "recent_links": len(recent), "recent_commission": sum(recent), "rows": rows,
            # v1.1 (chưa bật máy tính v1.2) không trừ dự phòng khi báo giá: đổi phí / thuế không đổi số khách nhận.
            "reserve_counts": resolution.pricing_version != "v1.1"}


def policy(conn: sqlite3.Connection, now: datetime) -> dict:
    """Tỷ lệ chia khách đang nhận, như lúc bot báo giá link mới (`CashbackService._resolve_for`)."""
    settings, resolution = _resolution(conn, now)
    rates = stored_rates(conn)
    counts = dict(conn.execute("SELECT rank_code, COUNT(*) FROM member_ranks GROUP BY rank_code").fetchall())
    ranks = []
    for code in TIERS:
        bps = membership.share_bps(code, rates, resolution.share_bps) if settings.membership_enabled else resolution.share_bps
        ranks.append({"code": code, "label": RANK_LABELS.get(code, code), "rate_bps": rates[code], "applied_bps": bps,
                      "members": int(counts.get(code, 0)), "per_100k": 100_000 * bps // 10_000})
    shares = [{"id": r["id"], "share_bps": r["share_bps"], "effective_at": _iso(r["effective_at"]),
               "created_at": _iso(r["created_at"])}
              for r in conn.execute("SELECT * FROM share_policies ORDER BY id DESC LIMIT 20")]
    reserves = [{"id": r["id"], "account_kind": r["account_kind"], "fee_bps": r["fee_bps"],
                 "tax_reserve_bps": r["tax_reserve_bps"], "effective_at": _iso(r["effective_at"])}
                for r in conn.execute("SELECT * FROM reserve_policies ORDER BY id DESC LIMIT 20")]
    return {"pricing_version": resolution.pricing_version, "label": resolution.label, "share_bps": resolution.share_bps,
            "fee_bps": resolution.fee_bps, "tax_reserve_bps": resolution.tax_reserve_bps,
            "membership_enabled": settings.membership_enabled, "ranks": ranks, "share_history": shares,
            "reserve_history": reserves, "thresholds": _thresholds(conn),
            "reserve": _reserve(conn, now, settings),
            "account_kinds": ACCOUNT_KINDS, "max_reserve_bps": MAX_RESERVE_BPS,
            "upcoming_reserves": [{"id": u.policy_id, "fee_bps": u.fee_bps, "tax_reserve_bps": u.tax_reserve_bps,
                                   "account_kind": u.account_kind, "effective_at": _iso(u.effective_at)}
                                  for u in upcoming_reserves(conn, now)],
            "upcoming_shares": [{"id": u.policy_id, "share_bps": u.share_bps, "effective_at": _iso(u.effective_at)}
                                for u in upcoming_shares(conn, now)]}


def _reserve(conn: sqlite3.Connection, now: datetime, settings) -> dict:
    active = active_reserve(conn, now, settings.estimate_fee_bps, settings.estimate_tax_reserve_bps)
    return {"fee_bps": active.fee_bps, "tax_reserve_bps": active.tax_reserve_bps, "account_kind": active.account_kind,
            "policy_id": active.policy_id, "effective_at": _iso(active.effective_at)}


def _thresholds(conn: sqlite3.Connection) -> list[dict]:
    """Điều kiện lên hạng (đọc, không tạo bảng: kết nối chỉ đọc)."""
    values = membership.thresholds(conn)
    return [{"key": key, "label": label, "unit": unit, "value": values[key], "default": default, "low": low, "high": high}
            for key, (label, unit, default, low, high) in membership.FIELDS.items()]


# --- AI Store ------------------------------------------------------------------------------------------------------


def store_detail(repo: StoreRepository) -> dict:
    admins = set(store_admins())
    with repo._read() as conn:
        products = [{"id": r["id"], "name": r["name"], "price": r["price"], "cost": r["upstream_cost"],
                     "stock": r["upstream_stock"], "active": bool(r["active"]),
                     "available": bool(r["upstream_available"]),
                     "margin": (r["price"] - r["upstream_cost"]) if r["upstream_cost"] is not None else None}
                    for r in conn.execute("SELECT * FROM products ORDER BY active DESC, name")]
        orders = [{"id": r["id"], "user_id": r["user_id"], "product": r["product_name"], "quantity": r["quantity"],
                   "total": r["total"], "refunded": r["refunded"], "status": r["status"], "source": r["source"],
                   "cost": (r["unit_cost"] or 0) * r["quantity"] if r["unit_cost"] is not None else None,
                   "admin": r["user_id"] in admins and not r["for_customer"], "created_at": r["created_at"]}
                  for r in conn.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 100")]
        topups = [{"id": r["id"], "user_id": r["user_id"], "amount": r["amount"], "credited": r["credited"],
                   "status": r["status"], "created_at": r["created_at"], "resolved_at": r["resolved_at"]}
                  for r in conn.execute("SELECT * FROM topups ORDER BY id DESC LIMIT 100")]
    return {"stats": repo.stats(admins=admins), "products": products, "orders": orders, "topups": topups}


def store_wallets(repo: StoreRepository) -> list[dict]:
    """Ví từng khách AI Store, nhiều tiền trước. Tiền vào / ra cộng từ sổ ví `ledger`, cùng nguồn với số dư."""
    admins = set(store_admins())
    with repo._read() as conn:
        rows = conn.execute(
            """SELECT u.user_id, u.username, u.first_name, u.balance, u.last_seen_at, u.blocked_at, u.ctv_bps,
                      COALESCE(SUM(CASE WHEN l.kind = 'topup' THEN l.delta END), 0) AS topup,
                      COALESCE(-SUM(CASE WHEN l.kind IN ('order', 'refund') THEN l.delta END), 0) AS spent,
                      COALESCE(SUM(CASE WHEN l.kind = 'adjust' THEN l.delta END), 0) AS adjusted,
                      MAX(l.created_at) AS last_move
               FROM users u LEFT JOIN ledger l ON l.user_id = u.user_id
               GROUP BY u.user_id ORDER BY u.balance DESC, last_move DESC""").fetchall()
    return [{"user_id": r["user_id"], "label": f"@{r['username']}" if r["username"] else (r["first_name"] or str(r["user_id"])),
             "name": r["first_name"] or "", "balance": r["balance"], "topup": r["topup"], "spent": r["spent"],
             "adjusted": r["adjusted"], "last_move": r["last_move"], "last_seen": r["last_seen_at"],
             "blocked": bool(r["blocked_at"]), "ctv": bool(r["ctv_bps"]), "admin": r["user_id"] in admins}
            for r in rows]


def store_wallet(repo: StoreRepository, user_id: int) -> dict | None:
    """Một ví và 100 lần tiền vào / ra gần nhất."""
    customer = next((w for w in store_wallets(repo) if w["user_id"] == user_id), None)
    if customer is None:
        return None
    with repo._read() as conn:
        moves = [{"id": r["id"], "delta": r["delta"], "after": r["balance_after"], "kind": r["kind"],
                  # Mã nạp ghi chú bằng mã ngân hàng / «admin:<id>»: chỉ đơn, hoàn và chỉnh tay mới có chữ đọc được.
                  "note": "" if r["kind"] == "topup" else (r["note"] or ""), "at": r["created_at"]}
                 for r in conn.execute("SELECT * FROM ledger WHERE user_id = ? ORDER BY id DESC LIMIT 100", (user_id,))]
    return {"customer": customer, "moves": moves}

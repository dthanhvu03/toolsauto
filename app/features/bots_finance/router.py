"""API dashboard tiền hai bot (PLAN-211 đợt 1). Chỉ đọc; nằm sau cookie đăng nhập của dashboard (middleware app/main.py).

Lỗi đọc một bot (DB khoá, thiếu file) không làm hỏng bot kia: trả `errors` để giao diện báo.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query

from app.features.bots_finance import data
from cashback_bot import insights

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/bots/api", tags=["bots-finance"])
SORTS = {"wallet", "cashback", "commission", "margin", "orders", "recent", "paid"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _fail(errors: list[str], who: str, exc: Exception) -> None:
    logger.warning("[Bots] đọc %s lỗi: %s", who, exc)
    errors.append(f"{who}: {type(exc).__name__}")


@router.get("/summary")
def summary(period: str = "30d"):
    period = period if period in insights.PERIODS else "30d"
    now, errors = _now(), []
    cash = store = None
    try:
        with data.cashbot() as conn:
            cash = data.cashbot_summary(conn, period, now)
    except (sqlite3.Error, OSError) as exc:
        _fail(errors, "Cashbot", exc)
    try:
        store = data.store_summary(data.store(), period, now)
    except (sqlite3.Error, OSError) as exc:
        _fail(errors, "AI Store", exc)
    return {"period": period, "periods": insights.PERIODS, "cashbot": cash, "store": store, "errors": errors}


@router.get("/transactions")
def transactions(days: int = Query(30, ge=1, le=3650), bot: str = "", direction: str = "",
                 page: int = Query(1, ge=1), per_page: int = Query(50, ge=1, le=200)):
    now, errors = _now(), []
    since = now - timedelta(days=days)
    rows: list[dict] = []
    if bot in ("", "cashbot"):
        try:
            with data.cashbot() as conn:
                rows += data.transactions(conn, None, since)
        except (sqlite3.Error, OSError) as exc:
            _fail(errors, "Cashbot", exc)
    if bot in ("", "store"):
        try:
            rows += data.transactions(None, data.store(), since)
        except (sqlite3.Error, OSError) as exc:
            _fail(errors, "AI Store", exc)
    rows.sort(key=lambda r: r["at"] or "", reverse=True)
    if direction in ("in", "out"):
        rows = [r for r in rows if r["dir"] == direction]
    totals = {"in": sum(r["amount"] for r in rows if r["dir"] == "in"),
              "out": sum(r["amount"] for r in rows if r["dir"] == "out")}
    pages = max(1, -(-len(rows) // per_page))
    page = min(page, pages)
    return {"days": days, "total": len(rows), "totals": totals, "page": page, "pages": pages,
            "rows": rows[(page - 1) * per_page: page * per_page], "errors": errors}


@router.get("/wallets")
def wallets(q: str = "", sort: str = "wallet", only_money: bool = True,
            page: int = Query(1, ge=1), per_page: int = Query(50, ge=1, le=200)):
    now = _now()
    with data.cashbot() as conn:
        rows = data.wallets(conn, now)
    if only_money:
        rows = [r for r in rows if r["cashback"] or r["wallet"] or r["requested"] or r["paid"]]
    words = q.strip().lower().lstrip("@#")
    if words:
        rows = [r for r in rows if words in str(r["user_id"]) or words in (r["label"] or "").lower()]
    sort = sort if sort in SORTS else "wallet"
    key = (lambda r: r["last_active"] or "") if sort == "recent" else (lambda r: r[sort] or 0)
    rows.sort(key=key, reverse=True)
    totals = {k: sum(r[k] for r in rows) for k in ("wallet", "cashback", "commission", "margin", "requested", "paid")}
    pages = max(1, -(-len(rows) // per_page))
    page = min(page, pages)
    return {"total": len(rows), "totals": totals, "page": page, "pages": pages,
            "rows": rows[(page - 1) * per_page: page * per_page]}


@router.get("/wallets/{user_id}")
def wallet(user_id: int):
    with data.cashbot() as conn:
        found = data.wallet_detail(conn, user_id, _now())
    if found is None:
        raise HTTPException(404, "Không có khách này")
    return found


@router.get("/payouts")
def payouts():
    with data.cashbot() as conn:
        rows = data.payouts(conn)
    by_status: dict[str, dict] = {}
    for r in rows:
        group = by_status.setdefault(r["status"], {"status": r["status"], "label": r["status_label"], "count": 0,
                                                   "amount": 0, "open": r["open"]})
        group["count"] += 1
        group["amount"] += r["amount"]
    return {"rows": rows, "groups": list(by_status.values())}


@router.get("/policy")
def policy():
    with data.cashbot() as conn:
        return data.policy(conn, _now())


@router.get("/store")
def store():
    return data.store_detail(data.store())

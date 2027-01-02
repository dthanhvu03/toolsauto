"""API khách hàng và dòng tiền cashback (PLAN-089), tìm mã (PLAN-091). Chỉ đọc DB của bot cashback (`mode=ro`).

Số liệu tính ở apps/cashback/insights.py, cùng nguồn với màn /admin Telegram. Nằm sau cookie đăng nhập của
console (middleware trong apps/toolsauto/main.py). Không hiện số tài khoản đầy đủ, không xuất file.
"""

import os
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException

from cashback import insights

router = APIRouter(prefix="/cashback", tags=["cashback"])

ROOT = Path(__file__).resolve().parents[4]
EPOCH = datetime(2000, 1, 1, tzinfo=timezone.utc)
SORTS = {"margin": "Biên", "orders": "Đơn", "wallet": "Ví", "recent": "Gần đây", "new": "Mới vào"}
USERS_PER_PAGE = 50


def _db_path() -> str:
    raw = (os.getenv("CASHBACK_DB_PATH") or "./storage/data/cashback.sqlite").strip()
    path = Path(raw)
    return str(path if path.is_absolute() else ROOT / path)


def _sync_interval() -> int:
    try:
        return int(os.getenv("SHOPEE_AUTO_SYNC_INTERVAL_MINUTES") or 120)
    except ValueError:
        return 120




def _iso(stamp: str | None) -> str | None:
    moment = insights.parse_stamp(stamp)
    return None if moment is None else moment.isoformat()


def _customer_json(c: insights.Customer) -> dict:
    return {**asdict(c), "label": c.label, "margin": c.margin, "joined": _iso(c.joined), "last_active": _iso(c.last_active)}


@router.get("/api/overview")
def overview_json(period: str = "30d") -> dict:
    period = period if period in insights.PERIODS else "30d"
    now = datetime.now(timezone.utc)
    with insights.open_readonly(_db_path()) as conn:
        view = insights.overview(conn, period, now, _sync_interval())
        goals = insights.goals(conn, now, _sync_interval())
    m, b = view.money, view.breakeven
    return {
        "period": period,
        "money": {"orders": m.orders, "gmv": m.gmv, "net": m.net, "margin": m.margin},
        "goals": {
            "month": goals.month, "day": goals.day, "days_in_month": goals.days_in_month, "placed": goals.placed,
            "activation_size": goals.activation_size, "activation_waiting": goals.activation_waiting,
            "rows": [{**asdict(r), "status": r.status} for r in goals.rows],
            "milestones": [{"label": label, "ok": bool(ok)} for label, ok in goals.milestones],
            "guards": [asdict(c) for c in goals.guards],
        },
        "growth": asdict(view.growth), "funnel": asdict(view.funnel), "timing": asdict(view.timing),
        "concentration": asdict(view.concentration),
        "channels": {k: {"customers": v[0], "orders": v[1], "net": v[2]} for k, v in view.channels.items()},
        "categories": [asdict(r) for r in view.categories], "shops": [asdict(r) for r in view.shops],
        "cohorts": [{"week": c.week, "size": c.size, "next": c.next_text, "week4": c.week4_text} for c in view.cohorts],
        "checks": [asdict(c) for c in view.checks],
        "breakeven": {**asdict(b), "current_percent": b.current.share_percent if b.current else None},
    }


@router.get("/api/users")
def users_json(q: str = "", channel: str = "", segment: str = "", sort: str = "margin", page: int = 1) -> dict:
    with insights.open_readonly(_db_path()) as conn:
        people = insights.customers(conn, datetime.now(timezone.utc))
    needle = q.strip().lower()
    chosen = insights.sort_customers([
        c for c in people
        if (not channel or c.channel == channel) and (not segment or c.segment == segment)
        and (not needle or needle in c.label.lower() or needle in str(c.user_id))
    ], sort if sort in SORTS else "margin")
    page = min(max(1, page), max(1, (len(chosen) + USERS_PER_PAGE - 1) // USERS_PER_PAGE))
    start = (page - 1) * USERS_PER_PAGE
    return {
        "total": len(people), "matched": len(chosen), "page": page, "per_page": USERS_PER_PAGE,
        "counts": {key: sum(1 for c in people if c.segment == key) for key in insights.SEGMENTS},
        "people": [_customer_json(c) for c in chosen[start : start + USERS_PER_PAGE]],
    }


@router.get("/api/users/{user_id}")
def user_json(user_id: int) -> dict:
    now = datetime.now(timezone.utc)
    with insights.open_readonly(_db_path()) as conn:
        found = next((c for c in insights.customers(conn, now) if c.user_id == user_id), None)
        if found is None:
            raise HTTPException(status_code=404, detail="Không thấy khách này")
        lifetime = insights.money(conn, EPOCH, max(1, (now - EPOCH).days), user_id)
        recent = insights.money(conn, now - timedelta(days=30), 30, user_id)
        prof = insights.profile(conn, user_id)
        events = insights.timeline(conn, user_id, limit=80)
    return {
        **_customer_json(found),
        "recent": {"gmv": recent.gmv, "net": recent.net},
        "settled": {"net": lifetime.settled_net, "margin": lifetime.settled_margin},
        "lost": {"net": lifetime.cancelled_net, "orders": lifetime.cancelled_orders},
        "profile": asdict(prof),
        "events": [{"at": _iso(e.at), "kind": e.kind, "text": e.text} for e in events],
    }


@router.get("/api/search")
def search_json(q: str = "") -> dict:
    with insights.open_readonly(_db_path()) as conn:
        hits = insights.search(conn, q) if q.strip() else []
    return {"hits": [asdict(h) for h in hits], "limit": insights.SEARCH_LIMIT}


@router.get("/api/links/{link_id}")
def link_json(link_id: int) -> dict:
    with insights.open_readonly(_db_path()) as conn:
        d = insights.link_detail(conn, link_id)
    if d is None:
        raise HTTPException(status_code=404, detail="Không thấy link này")
    return {
        **asdict(d), "created_at": _iso(d.created_at), "last_click": _iso(d.last_click),
        "orders": [{"order_sn": o.order_sn, "status": o.status, "reported": o.net if o.booked is None else o.booked,
                    "cashback": o.cashback, "owner": o.owner, "purchase_time": _iso(o.purchase_time),
                    "complete_time": _iso(o.complete_time)} for o in d.orders],
        "tickets": [{"id": tid, "status": status} for tid, status in d.tickets],
    }

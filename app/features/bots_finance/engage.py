"""Hỗ trợ, tin giới thiệu, deal hời, nhắc mùa sale trên web (PLAN-211 đợt 2, nhóm 6). Không đụng tiền: làm thẳng.

Mỗi thao tác đi qua đúng lớp admin Telegram đang dùng (`DealsAdmin`, `EngagementAdmin`, `AnnounceAdmin`) hoặc hàm
nền của nó (`support.transition`, `support.admin_reply`, `SupportAdmin._tell_customer`), nên cùng luật, cùng hàng chờ gửi
khách và cùng 📊 Lịch sử (`admin_change_audit`, thêm `via: web`). Ticket ghi nhật ký riêng của ticket như Telegram.
"""

from __future__ import annotations

import html
import json
import re
import sqlite3
from datetime import datetime, timezone

from cashback_bot import deals, engagement, price_watch, sale_calendar, support, upsell, voucher, watchlist
from cashback_bot.admin.handlers.announce import ANNOUNCEMENTS, AnnounceAdmin, recipients, sent_count
from cashback_bot.admin.handlers.deals import DealsAdmin
from cashback_bot.admin.handlers.engagement import STAGES, EngagementAdmin
from cashback_bot.admin.handlers.support import ACTION_WORDS, GROUPS, STATUS_BUTTONS, SupportAdmin
from cashback_bot.db import TrackingRepository
from cashback_bot.messages import DORMANT_OPENER
from cashback_bot.sale_calendar import TIER_LABELS

_TAG = re.compile(r"<[^>]+>")
TICKETS_PER_LIST = 30

# Công tắc web → nút Telegram tương ứng (cùng hàm route, cùng nhật ký).
SWITCHES = {
    "deals": ("deals", "c:dl:on", "c:dl:off"),
    "deals_infer": ("deals", "c:dl:infer:on", "c:dl:infer:off"),
    "deals_xtra_note": ("deals", "c:dl:xn:on", "c:dl:xn:off"),
    "deals_saving_rank": ("deals", "c:dl:sv:on", "c:dl:sv:off"),
    "sale": ("sale", "c:eg:on", "c:eg:off"),
    "nudge": ("sale", "c:eg:nudge:on", "c:eg:nudge:off"),
    "price_drop": ("sale", "c:eg:drop:on", "c:eg:drop:off"),
    "watchlist": ("sale", "c:eg:pw:on", "c:eg:pw:off"),
    "voucher": ("sale", "c:eg:vc:on", "c:eg:vc:off"),
    "voucher_customers": ("sale", "c:eg:vc:all", "c:eg:vc:test"),
}


def plain(text: str) -> str:
    """HTML Telegram → chữ thường (giữ xuống dòng) để web hiện đúng nội dung khách nhận."""
    return html.unescape(_TAG.sub("", text.replace("<br>", "\n")))


def web_audit(db_path: str):
    """Như `AdminPanel._log_setting`, thêm `via: web` để 📊 Lịch sử phân biệt."""
    def write(admin_id: int, action: str, before: dict | None, after: dict | None, now: datetime) -> None:
        stamp = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with TrackingRepository(db_path).connect() as conn:
            conn.execute(
                "INSERT INTO admin_change_audit (admin_user_id, action, draft_id, before_json, after_json, result, "
                "created_at) VALUES (?, ?, NULL, ?, ?, 'applied', ?)",
                (admin_id, action, None if before is None else json.dumps(before, ensure_ascii=False),
                 json.dumps({**(after or {}), "via": "web"}, ensure_ascii=False), stamp))
    return write


# --- Hỗ trợ ---------------------------------------------------------------------------------------------------------


def _ticket_row(conn: sqlite3.Connection, t: support.Ticket) -> dict:
    user = conn.execute("SELECT username FROM telegram_users WHERE telegram_user_id = ?",
                        (t.telegram_user_id,)).fetchone()
    return {"id": t.id, "user_id": t.telegram_user_id, "username": user[0] if user and user[0] else None,
            "category": support.CATEGORIES.get(t.category, t.category), "status": t.status,
            "status_label": support.STATUS_LABELS.get(t.status, t.status), "message": t.message,
            "resolution": t.resolution, "created_at": t.created_at, "updated_at": t.updated_at}


def support_overview(conn: sqlite3.Connection, group: str) -> dict:
    counts = support.counts(conn)
    groups = [{"key": key, "label": plain(label), "count": sum(counts[s] for s in statuses)}
              for key, (label, statuses) in GROUPS.items()]
    statuses = GROUPS.get(group, GROUPS["new"])[1]
    tickets = [_ticket_row(conn, t) for t in support.by_status(conn, statuses, limit=TICKETS_PER_LIST)]
    return {"groups": groups, "tickets": tickets}


def support_detail(repo: TrackingRepository, ticket_id: int) -> dict | None:
    with repo.connect() as conn:
        ticket = support.get(conn, ticket_id)
        if ticket is None:
            return None
        row = _ticket_row(conn, ticket)
        facts = [plain(line) for line in SupportAdmin(repo, {})._facts(conn, ticket)]
        history = [{"at": e["created_at"], "actor": "Khách" if str(e["actor"]).startswith("user") else "Admin",
                    "action": ACTION_WORDS.get(e["action"], e["action"]),
                    "change": (f"{support.STATUS_LABELS.get(e['from_status'], e['from_status'])} → "
                               f"{support.STATUS_LABELS.get(e['to_status'], e['to_status'])}") if e["action"] == "status" else "",
                    "note": e["note"]} for e in support.events(conn, ticket_id)]
    targets = [{"status": s, "label": plain(label), "needs_reason": s in support.NEEDS_REASON}
               for s, label in STATUS_BUTTONS.items() if s in support.TRANSITIONS[ticket.status]]
    return {**row, "facts": facts, "history": history, "targets": targets, "can_reply": ticket.status != "CLOSED"}


def support_status(repo: TrackingRepository, ticket_id: int, admin_id: int, target: str, note: str | None,
                   now: datetime) -> None:
    note = (note or "").strip() or None
    with repo.connect() as conn:
        ticket = support.transition(conn, ticket_id, admin_id, target, note, now)
    if target in {"RESOLVED", "REJECTED", "WAITING_CUSTOMER", "WAITING_SHOPEE"}:  # như SupportAdmin._apply
        body = f"Trạng thái: {support.STATUS_LABELS[target]}" + (f"\n{html.escape(note)}" if note else "")
        SupportAdmin(repo, {})._tell_customer(ticket, body, now)


def support_reply(repo: TrackingRepository, ticket_id: int, admin_id: int, text: str, now: datetime) -> None:
    with repo.connect() as conn:
        ticket, reply = support.admin_reply(conn, ticket_id, admin_id, text, now)
    SupportAdmin(repo, {})._tell_customer(ticket, html.escape(reply), now)


# --- Công tắc ---------------------------------------------------------------------------------------------------------


def switch(repo: TrackingRepository, audit, admin_id: int, key: str, on: bool, now: datetime) -> None:
    screen, data_on, data_off = SWITCHES[key]
    handler = DealsAdmin(repo, audit=audit) if screen == "deals" else EngagementAdmin(repo, audit=audit)
    handler.route(admin_id, data_on if on else data_off, now)


def switches(repo: TrackingRepository) -> dict[str, bool]:
    return {
        "deals": deals.enabled(repo), "deals_infer": deals.infer_enabled(repo),
        "deals_xtra_note": upsell.xtra_note_enabled(repo), "deals_saving_rank": upsell.saving_rank_enabled(repo),
        "sale": engagement.enabled(repo), "nudge": engagement.nudge_enabled(repo),
        "price_drop": price_watch.enabled(repo), "watchlist": watchlist.enabled(repo),
        "voucher": voucher.enabled(repo), "voucher_customers": voucher.to_customers(repo),
    }


# --- Deal hời ---------------------------------------------------------------------------------------------------------


def deals_view(repo: TrackingRepository, now: datetime) -> dict:
    with repo.connect() as conn:
        people = deals.subscribers(conn, now)
        guessed = deals.inferred(conn, now)
        sent = conn.execute("SELECT COUNT(*), COUNT(DISTINCT chat_id) FROM admin_notifications "
                            "WHERE event_type = 'DEALS' AND created_at >= ?", (deals._today_start(now),)).fetchone()
    current, _latest = deals.current_deals(repo, now, deals.FEED_FRESH)
    removed = deals.removed_items(repo)
    items = [{"item_id": d["item_id"], "category": deals.CATEGORIES[key][0], "name": d["name"], "price": d["price"],
              "usual": d["usual"], "drop_pct": round((d["usual"] - d["price"]) * 100 / d["usual"]),
              "rating": d["rating"], "cashback": d["cashback"], "removed": False}
             for key, rows in current.items() for d in rows]
    items += [{"item_id": d["item_id"], "category": "", "name": d["name"], "price": d.get("price"), "usual": d.get("usual"),
               "drop_pct": None, "rating": d.get("rating"), "cashback": d.get("cashback"), "removed": True}
              for d in deals.pool(repo).values() if d["item_id"] in removed]
    per_cat = [{"label": deals.CATEGORIES[k][0], "count": sum(k in cats for cats in people.values())} for k in deals.CATEGORIES]
    return {"subscribers": len(people), "inferred": len(guessed), "per_category": [c for c in per_cat if c["count"]],
            "scan": plain(DealsAdmin(repo)._scan_line()), "sent_today": sent[0], "sent_people": sent[1], "items": items}


def deal_item(repo: TrackingRepository, audit, admin_id: int, item_id: int, removed: bool, now: datetime) -> None:
    DealsAdmin(repo, audit=audit).route(admin_id, f"c:dl:{'rm' if removed else 'back'}:{item_id}", now)


# --- Nhắc mùa sale ----------------------------------------------------------------------------------------------------


def sale_view(repo: TrackingRepository, now: datetime) -> dict:
    with repo.connect() as conn:
        people = engagement.recipients(conn)
        sleepy = len(engagement.dormant_users(conn, now) & set(people))
        nudged = engagement.nudge_stats(conn, now)
        watching, watch_sent = watchlist.stats(conn, now)
        coupons = voucher.stats(conn, now)
    slots = []
    for slot in sale_calendar.upcoming(now):
        state = engagement.status(repo, slot)
        slots.append({"id": slot.id, "label": slot.event.label, "tier": TIER_LABELS[slot.event.tier],
                      "stage": STAGES[slot.stage], "at": slot.at.isoformat(), "status": state,
                      "status_label": plain(engagement.STATUS_LABELS[state]),
                      "can_change": now < slot.at and state not in ("sent", "missed"),
                      "text": plain(engagement.text_for(slot))})
    return {"recipients": len(people), "dormant": sleepy, "dormant_opener": plain(DORMANT_OPENER),
            "nudge": {"total": nudged[0], "sent": nudged[1]}, "price_drop": plain(price_watch.last_result_text(repo)),
            "watch": {"items": watching, "sent": watch_sent},
            "voucher": {"bound": voucher.channel(repo) is not None, "on": coupons["on"], "posts": coupons["posts"],
                        "sent": coupons["sent"]},
            "slots": slots}


def slot_action(repo: TrackingRepository, audit, admin_id: int, slot_id: str, action: str, now: datetime) -> str:
    """approve / skip / undo một lượt nhắc sale. Trả trạng thái mới. Lượt đã qua giờ: ValueError."""
    slot = sale_calendar.find(slot_id)
    if slot is None:
        raise LookupError(slot_id)
    current = engagement.record(repo, slot.id)
    if current.get("status") in ("sent", "missed") or now >= slot.at:
        raise ValueError("Lượt này đã qua giờ gửi, không đổi được nữa.")
    code = {"approve": "ok", "skip": "skip", "undo": "undo"}[action]
    EngagementAdmin(repo, audit=audit).route(admin_id, f"c:eg:{code}:{slot.id}", now)
    return engagement.status(repo, slot)


# --- Tin giới thiệu ---------------------------------------------------------------------------------------------------


def announcements(repo: TrackingRepository, now: datetime) -> list[dict]:
    rows = []
    with repo.connect() as conn:
        for key, (title, text, keyboard) in ANNOUNCEMENTS.items():
            people = recipients(conn, now, key)
            done = {int(r[0]) for r in conn.execute(
                "SELECT chat_id FROM admin_notifications WHERE event_key LIKE ?", (f"announce:{key}:%",))}
            waiting = [u for u in people if u not in done]
            rows.append({"key": key, "title": title, "text": plain(text),
                         "buttons": [t for row in keyboard for t, _d in row], "sent": sent_count(conn, key),
                         "waiting": len(waiting), "telegram": sum(u > 0 for u in waiting),
                         "zalo": sum(u < 0 for u in waiting)})
    return rows


def send_announcement(repo: TrackingRepository, audit, admin_id: int, key: str, now: datetime) -> dict:
    """Như nút «✅ Gửi N khách»: mỗi khách nhận một lần, gửi lại chỉ tới khách chưa nhận."""
    if key not in ANNOUNCEMENTS:
        raise LookupError(key)
    admin = AnnounceAdmin(repo, audit=audit)
    queued, total = admin._send(key, now)
    audit(admin_id, "announce", {}, {"id": key, "queued": queued, "total": total}, now)
    return {"queued": queued, "total": total}

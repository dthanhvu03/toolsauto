"""Tin Telegram cho Threads Growth (PLAN-158): bài chờ duyệt có nút, báo cuối vòng, báo checkpoint.

Nút ``gr:ok:<id>`` / ``gr:no:<id>`` / ``gr:ab:<id>`` / ``gr:on`` / ``gr:off`` — xử lý ở
``apps/toolsauto/features/telegram_bot/event_router.py`` → ``growth.actions``.
"""

from __future__ import annotations

import html
import logging
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from toolsauto import config
from toolsauto.core.notifier import TelegramNotifier

logger = logging.getLogger(__name__)

BOT_LABEL = {"cashbot": "Cashbot", "ai_store": "AI Store"}

_notifier: Optional[TelegramNotifier] = None


def _client() -> Optional[TelegramNotifier]:
    global _notifier
    if _notifier is None and config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
        _notifier = TelegramNotifier(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHAT_ID)
    return _notifier


def send(text: str, buttons: Optional[list] = None) -> bool:
    client = _client()
    if client is None:
        logger.info("growth.notify: chưa cấu hình Telegram — bỏ qua")
        return False
    try:
        return client.send_with_buttons(text, buttons) if buttons else client.send(text)
    except Exception as exc:  # Telegram lỗi không được làm hỏng vòng worker
        logger.warning("growth.notify: gửi Telegram lỗi: %s", exc)
        return False


def post_buttons(post: Dict[str, Any]) -> list:
    other = "B" if post["variant"] == "A" else "A"
    return [[
        {"text": "✅ Đăng", "callback_data": f"gr:ok:{post['id']}"},
        {"text": "🚫 Bỏ", "callback_data": f"gr:no:{post['id']}"},
        {"text": f"🔄 Sang {other}", "callback_data": f"gr:ab:{post['id']}"},
    ]]


def pending_text(post: Dict[str, Any]) -> str:
    e = html.escape
    content = post["content"] if len(post["content"]) <= 400 else post["content"][:400] + "…"
    return (
        f"🧵 <b>Kéo khách — chờ duyệt #{post['id']}</b>\n"
        f"{BOT_LABEL.get(post['target_bot'], post['target_bot'])} · biến thể {post['variant']}"
        f" · điểm {post['relevance_score']}\n"
        f"👤 @{e(post['author'])} — <a href=\"{e(post['post_url'])}\">mở bài</a>\n\n"
        f"{e(content)}\n\n"
        f"💬 <i>{e(post['suggested_reply'])}</i>"
    )


def notify_pending(post: Dict[str, Any]) -> bool:
    return send(pending_text(post), post_buttons(post))


def cycle_text(report: Dict[str, Any]) -> str:
    e = html.escape
    head = [f"đã reply {report.get('posted', 0)} bài"]
    if report.get("own_posts"):
        head.append(f"đăng {len(report['own_posts'])} bài riêng")
    if report.get("followups"):
        head.append(f"trả lời lại {len(report['followups'])} người")
    dms = [d for d in report.get("dms", []) if d.get("action") in ("reply", "handoff")]
    if dms:
        head.append(f"nhắn riêng {len(dms)} người")
    parts = [
        f"🧵 <b>Kéo khách — {' · '.join(head)}</b>"
        + (f" · lỗi {report['failed']}" if report.get("failed") else ""),
        f"Vòng này quét {report.get('scanned', 0)} bài · nhận {report.get('ingested', 0)} bài mới",
    ]
    for it in report.get("posted_items", []):
        link = it.get("reply_url") or it.get("post_url")
        parts.append(
            f"\n• {BOT_LABEL.get(it['bot'], it['bot'])} {it['variant']} → @{e(it['author'])} "
            f"(<a href=\"{e(link)}\">xem</a>)\n  <i>{e(it['text'][:160])}</i>"
        )
    for it in report.get("own_posts", []):
        link = f' (<a href="{e(it["url"])}">xem</a>)' if it.get("url") else ""
        label = "nhắc sale" if it.get("kind") == "sale" else "deal"
        parts.append(f"\n📝 Bài riêng — {label}{link}\n  <i>{e(it['text'][:200])}</i>")
    for it in report.get("followups", []):
        parts.append(
            f"\n💬 @{e(it['author'])}: «{e(it['comment'][:100])}»\n  → <i>{e(it['text'][:160])}</i>"
            f" (<a href=\"{e(it['url'])}\">xem</a>)"
        )
    for it in dms:
        mark = "🙋 chuyển anh" if it["action"] == "handoff" else f"🔥{it.get('hot', 0)}"
        parts.append(
            f"\n✉️ @{e(it['handle'])} ({mark}): «{e((it.get('theirs') or '')[:100])}»"
            + (f"\n  → <i>{e(it['reply'][:160])}</i>" if it.get("reply") else "")
        )
    if report.get("rewritten"):
        parts.append(f"\n✍️ AI viết lại {report['rewritten']} bài đang dùng câu mẫu")
    if report.get("customers"):
        parts.append("\n" + customers_line(report["customers"]))
    if report.get("quota_note"):
        parts.append(f"\n⏳ {e(report['quota_note'])}")
    if report.get("no_reply_dropped"):
        parts.append(f"🚪 Đã bỏ {report['no_reply_dropped']} bài không mở được ô trả lời (khoá bình luận hoặc đã xoá)")
    if report.get("errors"):
        counts = Counter(report["errors"])
        parts.append("⚠️ " + e("; ".join(f"{why} (×{n})" if n > 1 else why for why, n in counts.items())[:300]))
    return "\n".join(parts)


def checkpoint_text(reason: str) -> str:
    return (
        "⚠️ <b>Kéo khách đã TỰ TẮT</b>\n"
        f"Threads báo mất đăng nhập / checkpoint: {html.escape(reason[:300])}\n"
        "Vào web «Threads — Kéo khách» bấm «Đăng nhập Threads», xong rồi bật lại."
    )


def director_text(mode: str, evidence: Dict[str, Any], plan: Optional[Dict[str, Any]],
                  customers: Optional[Dict[str, Any]]) -> str:
    """Tin buổi tối của Muse điều hành (PLAN-279): số thật do code đếm, nhận xét và từ khoá do Muse."""
    e, muse = html.escape, evidence["muse"]
    lines = [f"🌙 <b>Threads hôm nay</b>{' · Muse chạy thử, chưa đăng' if mode == 'shadow' else ''}",
             f"Đã gửi {evidence['da_gui_24h']} câu · khách mới có mã Threads: {(customers or {}).get('last_24h', 0)}",
             f"Muse đọc {muse['doc']} bài, chọn {muse['chon']}, viết {muse['viet']} câu"]
    if plan is None:
        lines.append("Muse chưa trả lời được, mai vẫn dùng từ khoá cũ.")
    else:
        if plan["summary"]:
            lines.append(f"\n{e(plan['summary'])}")
        lines.append("\nTừ khoá mai: " + e(", ".join(k["q"] for k in plan["keywords"])))
    if mode == "shadow" and evidence["mau"]:
        lines.append("\nCâu Muse định viết:")
        lines += [f"• <a href=\"{e(m['post_url'])}\">@{e(m['author'])}</a>: «{e(m['content'][:110])}»\n  → <i>{e(m['reply'][:260])}</i>"
                  for m in evidence["mau"]]
    return "\n".join(lines)


_VN = timezone(timedelta(hours=7))


def vn_time(ts: Optional[str]) -> str:
    """'2026-11-06T01:03:18Z' → '06/11 08:03' (giờ Việt Nam)."""
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return str(ts or "")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_VN).strftime("%d/%m %H:%M")


def customers_line(customers: Optional[Dict[str, Any]]) -> str:
    if not customers:
        return ""
    line = (f"👥 Khách mới từ Threads: <b>{customers.get('total', 0)}</b>"
            f" (24h qua {customers.get('last_24h', 0)}, đã dùng bot {customers.get('active', 0)})")
    channels = customers.get("by_channel") or {}
    if channels:
        line += "\n   theo kênh: " + " · ".join(f"{html.escape(k)} {v['customers']}" for k, v in channels.items())
    return line


def summary_text(stats: Dict[str, Any], quota, enabled: bool, login_status: str,
                 customers: Optional[Dict[str, Any]] = None) -> str:
    rows: List[str] = [
        f"🧵 <b>Kéo khách</b> — {'🟢 đang bật' if enabled else '⚪ đang tắt'} · đăng nhập: {html.escape(login_status)}",
        f"Hạn mức: {quota.posted_last_hour}/giờ · {quota.posted_last_day}/24h"
        + ("" if quota.allowed else f" — chờ ({html.escape(quota.reason)})"),
        "",
    ]
    if customers:
        rows.insert(2, customers_line(customers))
    conv = (customers or {}).get("by_variant", {})
    for bot, variants in stats.items():
        for v, counts in variants.items():
            n = conv.get(bot, {}).get(v, {}).get("customers", 0)
            rows.append(
                f"{BOT_LABEL.get(bot, bot)} {v}: đã đăng {counts.get('posted', 0)} → khách {n}"
                f" · chờ {counts.get('pending', 0) + counts.get('approved', 0)} · lỗi {counts.get('failed', 0)}"
            )
    for c in (customers or {}).get("customers", [])[:5]:
        who = f"@{c['username']}" if c.get("username") else f"id {c['user_id']}"
        rows.append(f"• {BOT_LABEL.get(c['bot'], c['bot'])} {c.get('variant') or '?'} — {html.escape(who)}"
                    f" ({vn_time(c.get('joined_at'))}): {html.escape(c['activity'])}")
    return "\n".join(rows)


def toggle_buttons(enabled: bool) -> list:
    return [[{"text": "⚪ Tắt" if enabled else "🟢 Bật", "callback_data": "gr:off" if enabled else "gr:on"}]]


_DM_TITLE = {"handoff": "🙋 Khách cần anh xử lý", "handoff_more": "🙋 Khách (đang chờ anh) nhắn thêm",
             "failed": "⚠️ Agent gửi tin lỗi"}


def dm_handoff_text(ev: Dict[str, Any]) -> str:
    """PLAN-171: agent chuyển việc cho chủ bot — kèm link mở thẳng cuộc trò chuyện trên Threads."""
    e = html.escape
    url = f"https://www.threads.com/messages/t/{ev['thread_id']}/"
    lines = [f"{_DM_TITLE.get(ev['action'], '✉️ Tin nhắn riêng')} — @{e(ev['handle'])}",
             f"Khách: «{e((ev.get('theirs') or '')[:300])}»"]
    if ev.get("note"):
        lines.append(f"Ghi chú: {e(ev['note'][:300])}")
    if ev.get("reply"):
        lines.append(f"Agent đã nhắn: <i>{e(ev['reply'][:300])}</i>")
    lines.append(f'<a href="{e(url)}">Mở cuộc trò chuyện</a> · agent im cuộc này 24 giờ')
    return "\n".join(lines)


"""Lô thao tác tiền tạo trên dashboard web, chủ bot duyệt bằng MỘT nút Telegram (PLAN-211 đợt 2, nhóm 2).

Luồng:
1. Web (`app/features/bots_finance`) gọi `create_request`: kiểm từng yêu cầu rút, ghi một dòng `web_admin_requests`
   (trạng thái `pending`, hạn 30 phút, nonce), xếp một tin admin có nút «✅ Duyệt cả lô / ✖️ Huỷ» vào hàng đợi
   `admin_notifications` (bot gửi như mọi tin admin khác).
2. Admin bấm trong chat riêng (panel chỉ nhận callback của admin). `WebBatchAdmin.route` giành lô bằng một UPDATE
   có điều kiện (`pending` → `running`), rồi chạy từng món bằng đúng hàm của màn 👛 Ví khách (`WalletAdmin`):
   khoá tài chính, quỹ, hạn mức, tài khoản đã xác minh, trigger DB vẫn chặn như khi bấm trên Telegram; khách được nhắn
   như cũ. Món nào đổi trạng thái sau khi tạo lô (version khác) thì bỏ qua.
3. Kết quả từng món ghi vào `result_json`; web đọc lại để hiện.

Không có đường chuyển tiền tự động: «pay» là ghi việc chủ bot ĐÃ chuyển (có mã giao dịch ngân hàng).
"""

from __future__ import annotations

import html
import json
import re
import secrets
import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from cashback_bot import payouts
from cashback_bot.admin.handlers.reserve import stamp
from cashback_bot.admin.handlers.wallet import WalletAdmin
from cashback_bot.db import TrackingRepository
from cashback_bot.messages import BotReply
from cashback_bot.money import format_vnd
from cashback_bot.wallet import BANKS

SCHEMA = """
CREATE TABLE IF NOT EXISTS web_admin_requests (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    items_json TEXT NOT NULL,
    total_vnd INTEGER NOT NULL DEFAULT 0,
    admin_user_id INTEGER NOT NULL,
    nonce TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    result_json TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    decided_at TEXT,
    decided_by INTEGER
);
CREATE INDEX IF NOT EXISTS idx_web_admin_requests_status ON web_admin_requests(status, created_at);
"""
KINDS = {"pay": "Ghi đã chuyển khoản", "reject": "Từ chối yêu cầu rút"}
STATUS_LABELS = {
    "pending": "Chờ duyệt trên Telegram", "running": "Đang chạy", "done": "Đã xong", "cancelled": "Đã huỷ",
    "expired": "Hết hạn",
}
TTL = timedelta(minutes=30)
MAX_ITEMS = 30
REF_MAX = 120
REASON_MAX = 300
EVENT_TYPE = "WEB_BATCH_CONFIRM"
WEB_VERIFY_NOTE = "Admin xác nhận đúng tên người nhận trên web (lô #{id})"
_CB = re.compile(r"^c:wr:(ok|no):(\d{1,9}):([0-9a-f]{8})$")

AuditFn = Callable[[int, str, dict | None, dict | None, datetime], None]


class BatchError(ValueError):
    """Lô không hợp lệ: message tiếng Việt cho web hiện thẳng."""


def ensure(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


def _who(conn: sqlite3.Connection, user_id: int) -> str:
    row = conn.execute("SELECT username FROM telegram_users WHERE telegram_user_id = ?", (user_id,)).fetchone()
    return f"@{row['username']}" if row is not None and row["username"] else f"#{user_id}"


def _bank(row: sqlite3.Row) -> str:
    name = BANKS.get(row["bank_code"], ("", row["bank_code"]))[1] or row["bank_code"]
    return f"{name} ••••{(row['account_no'] or '')[-4:]}"


def _clean(value: object, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _check_items(conn: sqlite3.Connection, kind: str, raw: list[dict]) -> list[dict]:
    if kind not in KINDS:
        raise BatchError("Loại thao tác không hợp lệ.")
    if not raw:
        raise BatchError("Chưa chọn yêu cầu nào.")
    if len(raw) > MAX_ITEMS:
        raise BatchError(f"Tối đa {MAX_ITEMS} yêu cầu một lô.")
    items, seen = [], set()
    for entry in raw:
        payout_id = int(entry.get("id") or 0)
        if payout_id in seen:
            continue
        seen.add(payout_id)
        row = conn.execute("SELECT * FROM cashback_payouts WHERE id = ?", (payout_id,)).fetchone()
        if row is None:
            raise BatchError(f"Không có yêu cầu #{payout_id}.")
        if row["status"] not in payouts.OPEN:
            raise BatchError(f"Yêu cầu #{payout_id} không còn mở.")
        version = int(row["version"] or 1)
        if int(entry.get("version") or 0) != version:
            raise BatchError(f"Yêu cầu #{payout_id} vừa đổi trạng thái. Tải lại trang.")
        item = {"id": payout_id, "version": version, "user_id": int(row["telegram_user_id"]),
                "amount": int(row["amount_vnd"]), "status": row["status"], "bank": _bank(row),
                "who": _who(conn, int(row["telegram_user_id"]))}
        if kind == "pay":
            ref = _clean(entry.get("ref"), REF_MAX)
            if len(ref) < payouts.EVIDENCE_MIN:
                raise BatchError(f"Yêu cầu #{payout_id}: cần mã giao dịch ngân hàng (ít nhất {payouts.EVIDENCE_MIN} ký tự).")
            verified = payouts.bank_status(conn, item["user_id"], row["account_sha"]) == "VERIFIED"
            if not verified and not entry.get("verify"):
                raise BatchError(f"Yêu cầu #{payout_id}: tài khoản người nhận chưa xác nhận.")
            item.update(ref=ref, verify=not verified)
        else:
            reason = _clean(entry.get("reason"), REASON_MAX)
            if len(reason) < 3:
                raise BatchError(f"Yêu cầu #{payout_id}: cần lý do từ chối (khách sẽ thấy).")
            if row["status"] in payouts.MONEY_LEFT or payouts.ever_reached(conn, payout_id, payouts.MONEY_LEFT):
                raise BatchError(f"Yêu cầu #{payout_id} đã từng bắt đầu chuyển: không từ chối được.")
            item["reason"] = reason
        items.append(item)
    return items


def message_html(request_id: int, kind: str, items: list[dict], expires: datetime) -> str:
    total = sum(i["amount"] for i in items)
    lines = [f"🌐 <b>Lô #{request_id} từ dashboard web</b>: {KINDS[kind]}",
             f"{len(items)} yêu cầu · tổng <b>{format_vnd(total)}</b>", ""]
    for i in items:
        line = f"• #{i['id']} {html.escape(i['who'])} · <b>{format_vnd(i['amount'])}</b> · {html.escape(i['bank'])}"
        if kind == "pay":
            line += f"\n  mã GD <code>{html.escape(i['ref'])}</code>" + (" · xác nhận tài khoản" if i["verify"] else "")
        else:
            line += f"\n  lý do: {html.escape(i['reason'])}"
        lines.append(line)
    after = ("Bấm Duyệt: bot ghi đã trả cho từng yêu cầu và nhắn khách." if kind == "pay"
             else "Bấm Duyệt: bot từ chối từng yêu cầu, tiền trở lại ví và khách thấy lý do.")
    hhmm = expires.astimezone(timezone(timedelta(hours=7))).strftime("%H:%M")
    lines += ["", after, f"Hết hạn lúc {hhmm}."]
    return "\n".join(lines)


def create_request(repo: TrackingRepository, kind: str, raw_items: list[dict], admin_id: int, now: datetime) -> dict:
    """Ghi lô `pending` và xếp tin xác nhận cho admin. Lỗi dữ liệu: BatchError."""
    expires = now + TTL
    nonce = secrets.token_hex(4)
    with repo.connect() as conn:
        ensure(conn)
        items = _check_items(conn, kind, raw_items)
        cursor = conn.execute(
            "INSERT INTO web_admin_requests (kind, items_json, total_vnd, admin_user_id, nonce, status, created_at, "
            "expires_at) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?)",
            (kind, json.dumps(items, ensure_ascii=False), sum(i["amount"] for i in items), admin_id, nonce,
             stamp(now), stamp(expires)),
        )
        request_id = int(cursor.lastrowid)
    markup = {"inline_keyboard": [[
        {"text": "✅ Duyệt cả lô", "callback_data": f"c:wr:ok:{request_id}:{nonce}"},
        {"text": "✖️ Huỷ", "callback_data": f"c:wr:no:{request_id}:{nonce}"},
    ]]}
    repo.enqueue_admin_event(
        event_key=f"web_batch:{request_id}", event_type=EVENT_TYPE, chat_id=admin_id,
        message_html=message_html(request_id, kind, items, expires), reply_markup_json=json.dumps(markup),
    )
    return {"id": request_id, "items": len(items), "total": sum(i["amount"] for i in items), "expires_at": stamp(expires)}


def _expire(conn: sqlite3.Connection, now: datetime) -> None:
    conn.execute("UPDATE web_admin_requests SET status = 'expired' WHERE status = 'pending' AND expires_at <= ?",
                 (stamp(now),))


def load(conn: sqlite3.Connection, request_id: int, now: datetime) -> dict | None:
    ensure(conn)
    _expire(conn, now)
    row = conn.execute("SELECT * FROM web_admin_requests WHERE id = ?", (request_id,)).fetchone()
    return None if row is None else _public(row)


def recent(conn: sqlite3.Connection, now: datetime, limit: int = 10) -> list[dict]:
    ensure(conn)
    _expire(conn, now)
    rows = conn.execute("SELECT * FROM web_admin_requests ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_public(r) for r in rows]


def _public(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"], "kind": row["kind"], "kind_label": KINDS.get(row["kind"], row["kind"]),
        "status": row["status"], "status_label": STATUS_LABELS.get(row["status"], row["status"]),
        "items": json.loads(row["items_json"]), "total": row["total_vnd"], "created_at": row["created_at"],
        "expires_at": row["expires_at"], "decided_at": row["decided_at"],
        "results": json.loads(row["result_json"]) if row["result_json"] else [],
    }


class WebBatchAdmin:
    """Nút «c:wr:…» trên tin xác nhận. Chạy món bằng chính `WalletAdmin` (cùng khoá, cùng tin báo khách)."""

    def __init__(self, repo: TrackingRepository, audit: AuditFn | None = None):
        self.repo = repo
        self.audit = audit

    def route(self, admin_id: int, data: str, now: datetime) -> BotReply:
        found = _CB.fullmatch(data)
        if found is None:
            return BotReply("Nút này không còn hiệu lực.", inline_keyboard=())
        action, request_id, nonce = found.group(1), int(found.group(2)), found.group(3)
        target = "running" if action == "ok" else "cancelled"
        with self.repo.connect() as conn:
            ensure(conn)
            _expire(conn, now)
            claimed = conn.execute(
                "UPDATE web_admin_requests SET status = ?, decided_at = ?, decided_by = ? "
                "WHERE id = ? AND nonce = ? AND status = 'pending'",
                (target, stamp(now), admin_id, request_id, nonce),
            ).rowcount == 1
            row = conn.execute("SELECT * FROM web_admin_requests WHERE id = ?", (request_id,)).fetchone()
        if row is None:
            return BotReply("Không tìm thấy lô này.", inline_keyboard=())
        if not claimed:
            label = STATUS_LABELS.get(row["status"], row["status"])
            return BotReply(f"🌐 Lô #{request_id}: {label}. Nút không còn tác dụng.", inline_keyboard=())
        if action == "no":
            self._log(admin_id, "web_batch_cancelled", {"request": request_id}, {"status": "cancelled"}, now)
            return BotReply(f"🌐 Lô #{request_id}: đã huỷ. Không yêu cầu nào bị đổi.", inline_keyboard=())
        items = json.loads(row["items_json"])
        results = [self._run(admin_id, row["kind"], request_id, item, now) for item in items]
        with self.repo.connect() as conn:
            conn.execute("UPDATE web_admin_requests SET status = 'done', result_json = ? WHERE id = ?",
                         (json.dumps(results, ensure_ascii=False), request_id))
        ok = sum(1 for r in results if r["ok"])
        self._log(admin_id, "web_batch_done", {"request": request_id, "kind": row["kind"]},
                  {"ok": ok, "failed": len(results) - ok}, now)
        lines = [f"🌐 <b>Lô #{request_id}</b>: xong {ok}/{len(results)}", ""]
        lines += [f"{'✅' if r['ok'] else '⚠️'} #{r['id']} · {format_vnd(r['amount'])} · {html.escape(r['note'])}"
                  for r in results]
        return BotReply("\n".join(lines), inline_keyboard=((("👛 Ví khách", "c:menu:wallet"),),))

    def _log(self, admin_id: int, action: str, before: dict | None, after: dict | None, now: datetime) -> None:
        if self.audit is not None:
            self.audit(admin_id, action, before, after, now)

    def _run(self, admin_id: int, kind: str, request_id: int, item: dict, now: datetime) -> dict:
        result = {"id": item["id"], "amount": item["amount"], "ok": False, "note": ""}
        wallet = WalletAdmin(self.repo, audit=self.audit)
        row = wallet.wallet.payout(int(item["id"]))
        if row is None:
            result["note"] = "không còn yêu cầu này"
            return result
        if int(row["version"] or 1) != int(item["version"]):
            result["note"] = "đã đổi trạng thái sau khi tạo lô, bỏ qua"
            return result
        if kind == "pay":
            if item.get("verify") and not wallet._bank_verified(row):
                with self.repo.connect() as conn:
                    payouts.verify_bank(conn, int(row["telegram_user_id"]), row["account_sha"] or "", admin_id,
                                        "button", WEB_VERIFY_NOTE.format(id=request_id), now)
                self._log(admin_id, "bank_verified", None,
                          {"payout": item["id"], "last4": (row["account_no"] or "")[-4:], "via": "web"}, now)
            reply = wallet._mark_paid(admin_id, int(item["id"]), item["ref"], now)
            goal = (payouts.PAID,)
        else:
            rules = payouts.TRANSITIONS.get(row["status"], {})
            target = payouts.REJECTED if payouts.REJECTED in rules else payouts.CANCELLED
            if target not in rules:
                result["note"] = "trạng thái hiện tại không từ chối được"
                return result
            reply = wallet._apply(admin_id, int(item["id"]), int(row["version"] or 1), target, item["reason"], now)
            goal = (payouts.REJECTED, payouts.CANCELLED)
        after = wallet.wallet.payout(int(item["id"]))
        result["ok"] = after is not None and after["status"] in goal
        result["status"] = None if after is None else after["status"]
        result["note"] = "đã xong" if result["ok"] else _notice(reply.text)
        return result


def _notice(text: str) -> str:
    """Dòng ⚠️ của màn chi tiết Ví khách (lý do bị chặn), bỏ thẻ HTML."""
    for line in (text or "").splitlines():
        if "⚠️" in line:
            return re.sub(r"<[^>]+>", "", line).replace("⚠️", "").strip()[:200]
    return "không chuyển được trạng thái"

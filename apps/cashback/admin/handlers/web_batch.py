"""Lô thao tác tiền tạo trên dashboard web, chủ bot duyệt bằng MỘT nút Telegram (PLAN-211 đợt 2, nhóm 2).

Luồng:
1. Web (`apps/toolsauto/features/bots_finance`) gọi `create_request`: kiểm từng yêu cầu rút, ghi một dòng `web_admin_requests`
   (trạng thái `pending`, hạn 30 phút, nonce), xếp một tin admin có nút «✅ Duyệt cả lô / ✖️ Huỷ» vào hàng đợi
   `admin_notifications` (bot gửi như mọi tin admin khác).
2. Admin bấm trong chat riêng (panel chỉ nhận callback của admin). `WebBatchAdmin.route` giành lô bằng một UPDATE
   có điều kiện (`pending` → `running`), rồi chạy từng món bằng đúng hàm của màn 👛 Ví khách (`WalletAdmin`):
   khoá tài chính, quỹ, hạn mức, tài khoản đã xác minh, trigger DB vẫn chặn như khi bấm trên Telegram; khách được nhắn
   như cũ. Món nào đổi trạng thái sau khi tạo lô (version khác) thì bỏ qua.
3. Kết quả từng món ghi vào `result_json`; web đọc lại để hiện.

Không có đường chuyển tiền tự động: «pay» là ghi việc chủ bot ĐÃ chuyển (có mã giao dịch ngân hàng).

Lô «settlement» (nhóm 4): «Đã nhận đúng X» cho nhiều kỳ (`shopee_payout.confirm_bank`, số phải bằng số bot tính lại
lúc bấm) và đóng điều chỉnh (`SettlementEngine.resolve_adjustment`). Đối soát lại / đã xem chứng từ làm thẳng trên web.

Lô «policy» (nhóm 3): tỷ lệ chia chung, % theo hạng, điều kiện lên hạng, dự phòng phí / thuế, huỷ lịch đã hẹn. Bấm Duyệt thì bot tạo bản nháp đúng bảng
Telegram dùng (`share_drafts`, `admin_drafts`) rồi gọi hàm áp dụng của `PolicyAdmin` / `MembershipAdmin`: cùng
kiểm tra (thứ tự hạng, giới hạn 70%, phiên bản mới hơn), cùng nhật ký. Chỉ áp cho link mới; link đã gửi giữ số cũ.
"""

from __future__ import annotations

import html
import json
import logging
import re
import secrets
import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from typing import TYPE_CHECKING

from cashback import membership, payouts, shopee_payout
from cashback.admin.common import TIERS, stored_rates
from cashback.admin.handlers.membership import MembershipAdmin, show as show_threshold
from cashback.admin.handlers.policy import PolicyAdmin
from cashback.admin.handlers.history import policy_subject
from cashback.admin.handlers.settlement import STATUS_LABELS as PERIOD_LABELS
from cashback.admin.handlers.reserve import (
    ACCOUNT_KINDS,
    MAX_RESERVE_BPS,
    POLICY_TABLES,
    active_reserve,
    active_share,
    cancelled_ids,
    next_midnight,
    stamp,
)
from cashback.admin.handlers.wallet import WalletAdmin
from cashback.db import TrackingRepository
from cashback.messages import BotReply
from cashback.money import format_vnd
from cashback.pricing import MAX_SHARE_BPS
from cashback.settlement import REVERSED, EvidenceError, SettlementEngine
from cashback.wallet import BANKS

if TYPE_CHECKING:
    from cashback.admin.panel import AdminPanel

logger = logging.getLogger("cashback")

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
KINDS = {"pay": "Ghi đã chuyển khoản", "reject": "Từ chối yêu cầu rút", "policy": "Đổi tỷ lệ hoàn / hạng / dự phòng",
         "settlement": "Kỳ thanh toán"}
BANK_ERRORS = {
    "bank_already_confirmed": "kỳ này đã xác nhận tiền về rồi",
    "amount_changed": "số dự kiến đã đổi, xem lại kỳ",
    "duplicate_evidence": "mã chứng từ đã có bản cũ, bot không ghi đè",
    "no_batch": "không còn kỳ này",
}
POLICY_KINDS = {"share": "tỷ lệ chia", "reserve": "dự phòng"}
WHEN_LABELS = {"now": "ngay khi duyệt", "tomorrow": "từ 0 giờ ngày mai"}
STATUS_LABELS = {
    "pending": "Chờ duyệt trên Telegram", "running": "Đang chạy", "done": "Đã xong", "cancelled": "Đã huỷ",
    "expired": "Hết hạn",
}
TTL = timedelta(minutes=30)
# Lô «đang chạy» quá mức này coi như bot tắt giữa chừng: bấm lại nút Duyệt thì chạy nốt các món chưa có kết quả.
STALE_RUN = timedelta(minutes=5)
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


def pct(bps: int) -> str:
    return f"{bps / 100:g}%".replace(".", ",")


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


def _check_policy(conn: sqlite3.Connection, raw: list[dict], now: datetime, default_share_bps: int,
                  fee_default_bps: int = 0, tax_default_bps: int = 0) -> list[dict]:
    """Các thay đổi chính sách, kèm giá trị đang dùng. Bỏ dòng không đổi; kiểm thứ tự hạng và điều kiện như Telegram."""
    rates = stored_rates(conn)
    reserve_now = active_reserve(conn, now, fee_default_bps, tax_default_bps)
    membership.ensure_schema(conn)
    limits = membership.thresholds(conn)
    share_now = active_share(conn, now, default_share_bps).share_bps
    items, new_rates, new_limits = [], dict(rates), dict(limits)
    for index, entry in enumerate(raw, start=1):
        kind = entry.get("type")
        if kind == "share":
            bps = int(entry.get("bps") if entry.get("bps") is not None else -1)
            when = entry.get("when") if entry.get("when") in WHEN_LABELS else "now"
            if bps % 100 or not 0 <= bps <= MAX_SHARE_BPS:
                raise BatchError(f"Tỷ lệ chia chung phải là số nguyên từ 0 đến {MAX_SHARE_BPS // 100}%.")
            if bps != share_now:
                items.append({"id": index, "type": "share", "bps": bps, "before": share_now, "when": when,
                              "label": f"Tỷ lệ chia chung {pct(share_now)} → {pct(bps)} ({WHEN_LABELS[when]})"})
        elif kind == "tier":
            tier = str(entry.get("tier") or "")
            bps = int(entry.get("bps") if entry.get("bps") is not None else -1)
            if tier not in TIERS:
                raise BatchError("Hạng không hợp lệ.")
            if not 0 <= bps <= MAX_SHARE_BPS:
                raise BatchError(f"% hạng {TIERS[tier]} phải từ 0 đến {MAX_SHARE_BPS // 100}%.")
            new_rates[tier] = bps
            if bps != rates[tier]:
                items.append({"id": index, "type": "tier", "tier": tier, "bps": bps, "before": rates[tier],
                              "label": f"Hạng {TIERS[tier]} {pct(rates[tier])} → {pct(bps)}"})
        elif kind == "threshold":
            key = str(entry.get("key") or "")
            if key not in membership.FIELDS:
                raise BatchError("Điều kiện lên hạng không hợp lệ.")
            value = int(entry.get("value") if entry.get("value") is not None else -1)
            if not membership.valid(key, value):
                _label, unit, _default, low, high = membership.FIELDS[key]
                raise BatchError(f"{membership.FIELDS[key][0]}: từ {low:,} đến {high:,} {unit}.".replace(",", "."))
            new_limits[key] = value
            if value != limits[key]:
                items.append({"id": index, "type": "threshold", "key": key, "value": value, "before": limits[key],
                              "label": f"{membership.FIELDS[key][0]} {show_threshold(key, limits[key])} → "
                                       f"{show_threshold(key, value)}"})
        elif kind == "reserve":
            account = str(entry.get("account_kind") or reserve_now.account_kind or "")
            fee = int(entry.get("fee_bps") if entry.get("fee_bps") is not None else -1)
            tax = int(entry.get("tax_bps") if entry.get("tax_bps") is not None else -1)
            when = entry.get("when") if entry.get("when") in WHEN_LABELS else "now"
            if account not in ACCOUNT_KINDS:
                raise BatchError("Chọn loại tài khoản nhận tiền (cá nhân / cá nhân kinh doanh / hộ kinh doanh).")
            if not (0 <= fee <= MAX_RESERVE_BPS and 0 <= tax <= MAX_RESERVE_BPS):
                raise BatchError(f"Mỗi khoản dự phòng từ 0 đến {MAX_RESERVE_BPS // 100}%.")
            if (account, fee, tax) != (reserve_now.account_kind, reserve_now.fee_bps, reserve_now.tax_reserve_bps):
                items.append({"id": index, "type": "reserve", "account_kind": account, "fee_bps": fee, "tax_bps": tax,
                              "when": when,
                              "label": f"Dự phòng ({ACCOUNT_KINDS[account]}): phí {pct(reserve_now.fee_bps)} → {pct(fee)}, "
                                       f"thuế {pct(reserve_now.tax_reserve_bps)} → {pct(tax)} ({WHEN_LABELS[when]})"})
        elif kind == "cancel":
            policy_kind = str(entry.get("policy_kind") or "")
            policy_id = int(entry.get("policy_id") or 0)
            if policy_kind not in POLICY_KINDS:
                raise BatchError("Lịch hẹn không hợp lệ.")
            row = conn.execute(f"SELECT * FROM {POLICY_TABLES[policy_kind]} WHERE id = ?", (policy_id,)).fetchone()
            if row is None or policy_id in cancelled_ids(conn, policy_kind):
                raise BatchError(f"Không còn lịch hẹn #{policy_id}.")
            if str(row["effective_at"]) <= stamp(now):
                raise BatchError(f"Lịch #{policy_id} đã tới giờ hiệu lực, không huỷ được. Muốn đổi thì áp dụng mức mới.")
            items.append({"id": index, "type": "cancel", "policy_kind": policy_kind, "policy_id": policy_id,
                          "label": f"Huỷ lịch {POLICY_KINDS[policy_kind]} #{policy_id} ({policy_subject(policy_kind, row)})"})
        else:
            raise BatchError("Thay đổi không hợp lệ.")
    if [new_rates[t] for t in ("BRONZE", "SILVER", "GOLD")] != sorted(new_rates[t] for t in ("BRONZE", "SILVER", "GOLD")):
        raise BatchError("% hạng phải theo thứ tự Đồng ≤ Bạc ≤ Vàng.")
    if not membership.ordered(new_limits):
        raise BatchError("Điều kiện Vàng phải không thấp hơn Bạc (cả số đơn và tiền).")
    if not items:
        raise BatchError("Chưa có gì thay đổi so với đang áp dụng.")
    for item in items:
        item["amount"] = 0
    return items


def _check_settlement(conn: sqlite3.Connection, raw: list[dict]) -> list[dict]:
    items, seen = [], set()
    for index, entry in enumerate(raw, start=1):
        kind = entry.get("type")
        if kind == "bank":
            batch_id, amount = int(entry.get("batch_id") or 0), int(entry.get("amount") or 0)
            if ("bank", batch_id) in seen:
                continue
            seen.add(("bank", batch_id))
            batch = conn.execute("SELECT * FROM settlement_batches WHERE id = ?", (batch_id,)).fetchone()
            if batch is None or batch["status"] == REVERSED:
                raise BatchError(f"Không còn kỳ #{batch_id}.")
            if batch["bank_evidence_id"] is not None:
                raise BatchError(f"Kỳ {batch['period']} đã xác nhận tiền về rồi.")
            expected = shopee_payout.expected_payout(batch)
            if expected is None or expected <= 0 or expected != amount:
                raise BatchError(f"Kỳ {batch['period']}: số dự kiến đã đổi. Tải lại trang.")
            items.append({"id": index, "type": "bank", "batch_id": batch_id, "amount": amount,
                          "label": f"Kỳ {batch['period']} (#{batch_id}): tài khoản đã nhận đúng {format_vnd(amount)}"})
        elif kind == "adjust":
            adjustment_id = int(entry.get("adjustment_id") or 0)
            if ("adjust", adjustment_id) in seen:
                continue
            seen.add(("adjust", adjustment_id))
            row = conn.execute(
                "SELECT a.*, c.order_sn FROM settlement_adjustments a LEFT JOIN shopee_conversions c "
                "ON c.conversion_id = a.conversion_id WHERE a.id = ? AND a.status = 'OPEN'", (adjustment_id,)).fetchone()
            if row is None:
                raise BatchError(f"Điều chỉnh #{adjustment_id} đã được xử lý.")
            order = row["order_sn"] or row["conversion_id"]
            items.append({"id": index, "type": "adjust", "adjustment_id": adjustment_id, "amount": 0,
                          "label": f"Đóng điều chỉnh đơn {order}: {format_vnd(int(row['old_vnd']))} → "
                                   f"{format_vnd(int(row['new_vnd']))}"})
        else:
            raise BatchError("Thao tác không hợp lệ.")
    if not items:
        raise BatchError("Chưa chọn gì.")
    return items


def message_html(request_id: int, kind: str, items: list[dict], expires: datetime) -> str:
    hhmm = expires.astimezone(timezone(timedelta(hours=7))).strftime("%H:%M")
    if kind == "settlement":
        lines = [f"🌐 <b>Lô #{request_id} từ dashboard web</b>: {KINDS[kind]}", ""]
        lines += [f"• {html.escape(i['label'])}" for i in items]
        lines += ["", "Bấm Duyệt: bot ghi chứng từ tiền về / đóng điều chỉnh như trên màn 💳 Kỳ thanh toán. "
                  "Kỳ khớp thì tiền hoàn của khách trong kỳ vào ví ở lần cập nhật ví kế tiếp. Chỉ duyệt khi sao kê "
                  "đúng số.", f"Hết hạn lúc {hhmm}."]
        return "\n".join(lines)
    if kind == "policy":
        lines = [f"🌐 <b>Lô #{request_id} từ dashboard web</b>: {KINDS[kind]}", ""]
        lines += [f"• {html.escape(i['label'])}" for i in items]
        lines += ["", "Bấm Duyệt: bot áp dụng từng thay đổi như trên màn % hoàn / Hạng / Dự phòng. Chỉ áp cho link mới, "
                  "link đã gửi giữ số cũ. Điều kiện lên hạng dùng từ lần xét kế tiếp.", f"Hết hạn lúc {hhmm}."]
        return "\n".join(lines)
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
    lines += ["", after, f"Hết hạn lúc {hhmm}."]
    return "\n".join(lines)


def create_request(repo: TrackingRepository, kind: str, raw_items: list[dict], admin_id: int, now: datetime,
                   default_share_bps: int = 0, fee_default_bps: int = 0, tax_default_bps: int = 0) -> dict:
    """Ghi lô `pending` và xếp tin xác nhận cho admin. Lỗi dữ liệu: BatchError.

    `*_default_bps`: mức khi chưa áp dụng lần nào (cấu hình .env, như panel), chỉ lô «policy» dùng."""
    expires = now + TTL
    nonce = secrets.token_hex(4)
    with repo.connect() as conn:
        ensure(conn)
        if kind == "settlement":
            items = _check_settlement(conn, raw_items)
        elif kind == "policy":
            if not raw_items:
                raise BatchError("Chưa có gì thay đổi.")
            items = _check_policy(conn, raw_items, now, default_share_bps, fee_default_bps, tax_default_bps)
        else:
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

    def __init__(self, repo: TrackingRepository, audit: AuditFn | None = None, panel: AdminPanel | None = None):
        self.repo = repo
        self.audit = audit
        self.panel = panel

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
            resumed = not claimed and action == "ok" and conn.execute(
                "UPDATE web_admin_requests SET decided_at = ?, decided_by = ? "
                "WHERE id = ? AND nonce = ? AND status = 'running' AND decided_at <= ?",
                (stamp(now), admin_id, request_id, nonce, stamp(now - STALE_RUN)),
            ).rowcount == 1
            row = conn.execute("SELECT * FROM web_admin_requests WHERE id = ?", (request_id,)).fetchone()
        if row is None:
            return BotReply("Không tìm thấy lô này.", inline_keyboard=())
        if not (claimed or resumed):
            if row["status"] == "running" and row["nonce"] == nonce and action == "ok":
                minutes = int(STALE_RUN.total_seconds() // 60)
                return BotReply(f"🌐 Lô #{request_id}: Đang chạy. Quá {minutes} phút chưa có kết quả thì bấm chạy tiếp.",
                                inline_keyboard=((("🔄 Chạy tiếp", data),),))
            label = STATUS_LABELS.get(row["status"], row["status"])
            return BotReply(f"🌐 Lô #{request_id}: {label}. Nút không còn tác dụng.", inline_keyboard=())
        if action == "no":
            self._log(admin_id, "web_batch_cancelled", {"request": request_id}, {"status": "cancelled"}, now)
            return BotReply(f"🌐 Lô #{request_id}: đã huỷ. Không yêu cầu nào bị đổi.", inline_keyboard=())
        items = json.loads(row["items_json"])
        results = json.loads(row["result_json"]) if row["result_json"] else []
        seen = {r["id"] for r in results}
        for item in items:
            if item["id"] in seen:
                continue
            try:
                result = self._run(admin_id, row["kind"], request_id, item, now, resumed)
            except Exception:
                # Một món lỗi không được bỏ dở các món sau và để lô treo ở «đang chạy».
                logger.exception("[Cashback] lô web %s: món %s lỗi", request_id, item["id"])
                result = {"id": item["id"], "amount": item["amount"], "ok": False,
                          "note": "lỗi giữa chừng, mở lại xem trạng thái rồi làm lại",
                          "label": item.get("label") or f"#{item['id']} · {format_vnd(item['amount'])}"}
            results.append(result)
            try:
                with self.repo.connect() as conn:  # ghi ngay: bot tắt giữa lô thì lần sau biết món nào đã xong
                    conn.execute("UPDATE web_admin_requests SET result_json = ? WHERE id = ?",
                                 (json.dumps(results, ensure_ascii=False), request_id))
            except sqlite3.Error:
                logger.exception("[Cashback] lô web %s: chưa ghi được kết quả món %s", request_id, item["id"])
        with self.repo.connect() as conn:
            conn.execute("UPDATE web_admin_requests SET status = 'done', result_json = ? WHERE id = ?",
                         (json.dumps(results, ensure_ascii=False), request_id))
        ok = sum(1 for r in results if r["ok"])
        self._log(admin_id, "web_batch_done", {"request": request_id, "kind": row["kind"]},
                  {"ok": ok, "failed": len(results) - ok}, now)
        lines = [f"🌐 <b>Lô #{request_id}</b>: xong {ok}/{len(results)}", ""]
        lines += [f"{'✅' if r['ok'] else '⚠️'} {html.escape(r['label'])} · {html.escape(r['note'])}" for r in results]
        back = {"policy": (("💰 % hoàn", "c:menu:policy"),), "settlement": (("💳 Kỳ thanh toán", "c:sm:home"),)}.get(
            row["kind"], (("👛 Ví khách", "c:menu:wallet"),))
        return BotReply("\n".join(lines), inline_keyboard=(back,))

    def _log(self, admin_id: int, action: str, before: dict | None, after: dict | None, now: datetime) -> None:
        if self.audit is not None:
            self.audit(admin_id, action, before, after, now)

    def _run(self, admin_id: int, kind: str, request_id: int, item: dict, now: datetime,
             resumed: bool = False) -> dict:
        if kind == "policy":
            return self._run_policy(admin_id, item, now)
        if kind == "settlement":
            return self._run_settlement(admin_id, item)
        result = {"id": item["id"], "amount": item["amount"], "ok": False, "note": "",
                  "label": f"#{item['id']} · {format_vnd(item['amount'])}"}
        wallet = WalletAdmin(self.repo, audit=self.audit)
        row = wallet.wallet.payout(int(item["id"]))
        if row is None:
            result["note"] = "không còn yêu cầu này"
            return result
        if int(row["version"] or 1) != int(item["version"]):
            goals = (payouts.PAID,) if kind == "pay" else (payouts.REJECTED, payouts.CANCELLED)
            if resumed and row["status"] in goals:
                result.update(ok=True, status=row["status"], note="đã xong ở lượt trước")
                return result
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


    def _run_settlement(self, admin_id: int, item: dict) -> dict:
        """Đúng hàm nút «✅ Đã nhận đúng …» / «✅ Đóng điều chỉnh» của màn Kỳ thanh toán Shopee."""
        result = {"id": item["id"], "amount": item["amount"], "ok": False, "note": "", "label": item["label"]}
        if item["type"] == "bank":
            try:
                found = shopee_payout.confirm_bank(self.repo, int(item["batch_id"]), int(item["amount"]), admin_id)
            except EvidenceError as exc:
                result["note"] = BANK_ERRORS.get(exc.code, exc.code)
                return result
            result["ok"] = True
            result["note"] = "đã ghi, kỳ: " + PERIOD_LABELS.get(found.status, found.status)
            return result
        done = SettlementEngine(self.repo).resolve_adjustment(int(item["adjustment_id"]), f"admin:{admin_id}")
        result["ok"] = bool(done)
        result["note"] = "đã đóng" if done else "đã được xử lý trước đó"
        return result

    def _run_policy(self, admin_id: int, item: dict, now: datetime) -> dict:
        """Một thay đổi chính sách, qua đúng hàm áp dụng của màn Telegram (tạo bản nháp sẵn ở bước xem trước)."""
        result = {"id": item["id"], "amount": 0, "ok": False, "note": "", "label": item["label"]}
        if item["type"] == "cancel" and self.panel is not None:
            reply = PolicyAdmin(self.panel)._policy_cancel(admin_id, item["policy_kind"], int(item["policy_id"]), True, now)
            with self.panel._connect() as conn:
                result["ok"] = int(item["policy_id"]) in cancelled_ids(conn, item["policy_kind"])
            result["note"] = "đã huỷ lịch" if result["ok"] else _plain(reply.text)
            return result
        if item["type"] == "threshold":
            MembershipAdmin(self.repo, audit=self.audit)._save(admin_id, item["key"], int(item["value"]), now)
            with self.repo.connect() as conn:
                result["ok"] = membership.thresholds(conn)[item["key"]] == int(item["value"])
            result["note"] = "đã lưu" if result["ok"] else "chưa lưu (Vàng phải không thấp hơn Bạc)"
            return result
        if self.panel is None:
            result["note"] = "bot chưa nạp màn chính sách"
            return result
        policy = PolicyAdmin(self.panel)
        nonce = secrets.token_hex(4)
        expires = stamp(now + TTL)
        if item["type"] == "reserve":
            effective = None if item["when"] == "now" else stamp(next_midnight(now))
            with self.panel._connect() as conn:
                draft_id = int(conn.execute(
                    "INSERT INTO reserve_drafts (admin_user_id, step, account_kind, fee_bps, tax_reserve_bps, effective_at, "
                    "nonce, expires_at, created_at) VALUES (?, 'preview', ?, ?, ?, ?, ?, ?, ?)",
                    (admin_id, item["account_kind"], int(item["fee_bps"]), int(item["tax_bps"]), effective, nonce, expires,
                     stamp(now)),
                ).lastrowid)
            reply = policy._reserve_action(admin_id, draft_id, nonce, "ok", now)
            with self.panel._connect() as conn:
                result["ok"] = conn.execute("SELECT 1 FROM reserve_policies WHERE draft_id = ?", (draft_id,)).fetchone() is not None
            result["note"] = "đã áp dụng cho link mới" if result["ok"] else _plain(reply.text)
            return result
        if item["type"] == "share":
            effective = None if item["when"] == "now" else stamp(next_midnight(now))
            with self.panel._connect() as conn:
                draft_id = int(conn.execute(
                    "INSERT INTO share_drafts (admin_user_id, step, share_bps, effective_at, nonce, expires_at, created_at) "
                    "VALUES (?, 'preview', ?, ?, ?, ?, ?)",
                    (admin_id, int(item["bps"]), effective, nonce, expires, stamp(now)),
                ).lastrowid)
            reply = policy._share_action(admin_id, draft_id, nonce, "ok", now)
            with self.panel._connect() as conn:
                result["ok"] = conn.execute("SELECT 1 FROM share_policies WHERE draft_id = ?", (draft_id,)).fetchone() is not None
            result["note"] = "đã áp dụng cho link mới" if result["ok"] else _plain(reply.text)
            return result
        with self.panel._connect() as conn:
            rates = stored_rates(conn)
            rates[item["tier"]] = int(item["bps"])
            if [rates[t] for t in ("BRONZE", "SILVER", "GOLD")] != sorted(rates[t] for t in ("BRONZE", "SILVER", "GOLD")):
                result["note"] = "chưa lưu: % hạng phải theo thứ tự Đồng ≤ Bạc ≤ Vàng"
                return result
            base = conn.execute("SELECT COALESCE(MAX(version), 0) FROM policy_versions WHERE domain = 'membership_rates'"
                                ).fetchone()[0]
            draft_id = int(conn.execute(
                "INSERT INTO admin_drafts (admin_user_id, domain, tier, proposed_bps, base_version, status, nonce, "
                "expires_at, created_at) VALUES (?, 'membership_rates', ?, ?, ?, 'preview', ?, ?, ?)",
                (admin_id, item["tier"], int(item["bps"]), int(base), nonce, expires, stamp(now)),
            ).lastrowid)
        reply = policy._confirm(admin_id, draft_id, nonce, now)
        with self.panel._connect() as conn:
            result["ok"] = stored_rates(conn)[item["tier"]] == int(item["bps"])
        result["note"] = "đã lưu" if result["ok"] else _plain(reply.text)
        return result


def _plain(text: str) -> str:
    return re.sub(r"<[^>]+>", "", (text or "").splitlines()[0] if text else "").strip()[:200] or "không lưu được"


def _notice(text: str) -> str:
    """Dòng ⚠️ của màn chi tiết Ví khách (lý do bị chặn), bỏ thẻ HTML."""
    for line in (text or "").splitlines():
        if "⚠️" in line:
            return re.sub(r"<[^>]+>", "", line).replace("⚠️", "").strip()[:200]
    return "không chuyển được trạng thái"

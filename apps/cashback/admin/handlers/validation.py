"""Màn /admin → 🧾 Đơn & hoa hồng → 🧾 Duyệt hoa hồng (PLAN-074).

Chỉ xem, lọc, xem lịch sử và đánh dấu "đã kiểm tra cảnh báo" (có audit). Không sửa hoa hồng,
không gán APPROVED, không đụng ví hay chi trả.

Báo cáo đơn Shopee không có trường nào chứng minh «đã duyệt» (commission_validation.py). Đơn nằm trong một kỳ thanh
toán đã khớp (settlement_status = SETTLED) là bằng chứng chắc chắn Shopee đã duyệt và đã trả (ADR-062): màn này xếp
đơn đó vào «Shopee đã trả», không còn ở «chờ xác minh» hay «cần kiểm tra» (trừ khi Shopee gắn gian lận).
"""

from __future__ import annotations

import html
import re
import sqlite3
from collections.abc import Callable
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from cashback.admin.notify.admin_notify import change_value, short_order
from cashback.admin.ui.glossary import _ENTRY_ADMIN
from cashback.commission_validation import APPROVED, FRAUD, NEEDS_REVIEW, PENDING, REJECTED, UNKNOWN
from cashback.db import TrackingRepository
from cashback.messages import BotReply, buyer_name, source_text
from cashback.money import format_vnd
from cashback.platforms import SHOPEE, TIKTOK, Platform, of_conversion

ICT = ZoneInfo("Asia/Ho_Chi_Minh")
HOME = "c:cv:home"
BACK_ORDERS = (("◀️ Đơn & hoa hồng", "c:menu:orders"),)
BACK_TIKTOK = (("◀️ TikTok Shop", "c:tk:home"),)
BACK_HOME_ROW = (("◀️ Đơn Shopee", HOME),)
SECTION = "Đơn &amp; hoa hồng"
NO_APPROVAL_NOTE = "ⓘ Chưa có đơn nào nằm trong kỳ Shopee đã khớp."
SOURCE_NOTE = (
    "ⓘ Trạng thái duyệt suy ra từ báo cáo đơn Shopee (<b>suy luận</b>). Đơn nằm trong kỳ thanh toán đã khớp là "
    "chắc chắn Shopee đã duyệt và đã trả (💰 Tiền &amp; ví → 💳 Kỳ thanh toán). Màn này không mở ví hay chi trả."
)
SETTLED = "settlement_status = 'SETTLED'"
NOT_SETTLED = "COALESCE(settlement_status, '') != 'SETTLED'"
PAID_LABEL = "✅ Shopee đã trả"

_CONV = re.compile(r"^c:cv:(o|ack):([0-9A-Za-z:_-]{1,48})$")
_LIST = re.compile(r"^c:cv:l:(pending|approved|rejected|alert|seen|changed)$")

STATUS_LABELS = {
    UNKNOWN: "❔ Chưa xác định",
    PENDING: "⏳ Chờ Shopee duyệt",
    APPROVED: "✅ Shopee đã duyệt",
    REJECTED: "❌ Bị từ chối",
    FRAUD: "🚨 Gian lận",
    NEEDS_REVIEW: "🔎 Cần kiểm tra",
}
REASON_LABELS = {
    "awaiting_shopee_validation": "Shopee chưa duyệt hoa hồng",
    "completed_awaiting_validation": "đơn đã hoàn thành, hoa hồng chưa được xác nhận duyệt",
    "fraud_flag": "Shopee gắn cờ gian lận",
    "order_cancelled": "đơn bị huỷ",
    "fraud_status_conflict": "mã gian lận mâu thuẫn",
    "unmapped_status": "mã trạng thái Shopee chưa biết nghĩa",
    "commission_zero_unexplained": "hoa hồng về 0, không rõ lý do",
    "status_regression": "trạng thái lùi lại (dữ liệu cũ hoặc Shopee sửa)",
    "missing_fields": "báo cáo thiếu dữ liệu",
    "missing_commission": "báo cáo thiếu hoa hồng",
    "tiktok_pending": "TikTok chưa chốt đơn",
    "tiktok_settled_unverified": "TikTok đã chốt hoa hồng, chưa có nguồn đối soát tiền thật",
}
ORDER_LABELS = {
    "UNPAID": "Chưa thanh toán",
    "PAID": "Đã thanh toán",
    "COMPLETED": "Đã hoàn thành",
    # TikTok (RioHub status 1): đơn đã đặt, sàn chưa chốt (giao xong / hết hạn đổi trả).
    "PENDING": "Đang xử lý",
    "CANCEL": "Đã huỷ",
    "CANCELLED": "Đã huỷ",
    "CANCELED": "Đã huỷ",
}
LISTS = {
    "pending": ("📋 Chờ xác minh", f"validation_status IN ('{PENDING}', '{UNKNOWN}') AND {NOT_SETTLED}"),
    "approved": (PAID_LABEL, f"({SETTLED} OR validation_status = '{APPROVED}')"),
    "rejected": ("❌ Bị từ chối", f"validation_status = '{REJECTED}'"),
    # Cần kiểm tra = việc admin còn phải xem. Đã bấm ✔️ mà Shopee chưa đổi trạng thái thì sang «Đã xem, chờ Shopee».
    "alert": (
        "🚨 Gian lận / cần kiểm tra",
        f"((validation_status IN ('{FRAUD}', '{NEEDS_REVIEW}') AND COALESCE(review_status, '') != 'reviewed') "
        f"OR review_status = 'needs_review') AND ({NOT_SETTLED} OR validation_status = '{FRAUD}')",
    ),
    "seen": (
        "✔️ Đã xem, chờ Shopee",
        f"(validation_status IN ('{FRAUD}', '{NEEDS_REVIEW}') AND review_status = 'reviewed') AND {NOT_SETTLED}",
    ),
    "changed": (
        "🔄 Hoa hồng thay đổi",
        "conversion_id IN (SELECT conversion_id FROM shopee_conversion_changes WHERE field = 'net_commission_vnd')",
    ),
}
_BOT = "matched_link_id IS NOT NULL"

AuditFn = Callable[[int, str, dict | None, dict | None, datetime], None]


def _vn(stamp: str | None) -> str:
    if not stamp:
        return "-"
    try:
        moment = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return html.escape(stamp)
    return moment.astimezone(ICT).strftime("%H:%M %d/%m")


def _title(*path: str) -> str:
    return "⚙️ Quản trị › " + " › ".join(path[:-1] + (f"<b>{path[-1]}</b>",))


def _prefix(platform: Platform) -> str:
    return "c:tk:cv" if platform is TIKTOK else "c:cv"


def _section(platform: Platform) -> str:
    return f"Đơn {platform.name}"


def _back(platform: Platform) -> tuple:
    return ((f"◀️ {_section(platform)}", f"{_prefix(platform)}:home"),)


def _order_label(status: str | None) -> str:
    return ORDER_LABELS.get((status or "").upper(), "Chưa xác định")


class ValidationAdmin:
    """Mỗi sàn một màn (PLAN-280): Shopee ở `c:cv:…`, TikTok ở `c:tk:cv:…` (TikTokAdmin chuyển sang đây). Chi tiết một đơn
    dùng chung `c:cv:o:<mã>`: mã đơn đã nói sàn, chữ và nút quay lại theo sàn đó."""

    def __init__(self, repo: TrackingRepository, audit: AuditFn | None = None, platform: Platform = SHOPEE):
        self.repo = repo
        self.audit = audit
        self.platform = platform
        self.mine = f"matched_link_id IS NOT NULL AND {platform.entries()}"

    def _link(self, tail: str) -> str:
        return f"{_prefix(self.platform)}:{tail}"

    def route(self, admin_id: int, data: str, now: datetime) -> BotReply:
        if data == HOME:
            return self.home()
        if data == "c:cv:h":
            return self.history()
        listed = _LIST.fullmatch(data)
        if listed:
            return self.listing(listed.group(1))
        conv = _CONV.fullmatch(data)
        if conv and conv.group(1) == "o":
            return self.detail(conv.group(2))
        if conv and conv.group(1) == "ack":
            return self.acknowledge(admin_id, conv.group(2), now)
        return BotReply("Nút này không còn hiệu lực.", inline_keyboard=(BACK_HOME_ROW,))

    def _counts(self, conn: sqlite3.Connection) -> dict[str, int]:
        counts = {"total": int(conn.execute(f"SELECT COUNT(*) FROM shopee_conversions WHERE {self.mine}").fetchone()[0])}
        for key, (_label, where) in LISTS.items():
            counts[key] = int(conn.execute(f"SELECT COUNT(*) FROM shopee_conversions WHERE {self.mine} AND {where}").fetchone()[0])
        counts["fraud"] = int(
            conn.execute(f"SELECT COUNT(*) FROM shopee_conversions WHERE {self.mine} AND validation_status = '{FRAUD}'").fetchone()[0]
        )
        counts["review"] = int(
            conn.execute(
                f"SELECT COUNT(*) FROM shopee_conversions WHERE {self.mine} AND "
                f"((validation_status = '{NEEDS_REVIEW}' AND COALESCE(review_status, '') != 'reviewed') "
                f"OR review_status = 'needs_review') AND {NOT_SETTLED}"
            ).fetchone()[0]
        )
        return counts

    def home(self) -> BotReply:
        with self.repo.connect() as conn:
            counts = self._counts(conn)
            sync = self._last_sync(conn)
            recent = _recent_orders(conn, self.mine)
        name = self.platform.name
        rows = [
            ("Chờ xác minh", counts["pending"]),
            (f"{name} đã trả", counts["approved"]),
            ("Bị từ chối", counts["rejected"]),
            ("Gian lận", counts["fraud"]),
            ("Cần kiểm tra", counts["review"]),
            (f"Đã xem, chờ {name}", counts["seen"]),
            ("Hoa hồng đã đổi", counts["changed"]),
        ]
        table = "\n".join(f"{label:<19}{value:>4}" for label, value in rows)
        lines = [
            _title(SECTION, _section(self.platform)),
            "",
            f"Đơn {name} qua bot: <b>{counts['total']}</b> · Đồng bộ gần nhất: {sync}",
            f"<pre>{table}</pre>",
        ]
        if counts["approved"] == 0:
            lines.append(self.platform.named(NO_APPROVAL_NOTE))
        if recent:
            lines += ["", f"<b>Đơn mới</b> — {name} báo, khách nhận, phần của anh"]
            lines += recent
        note = SOURCE_NOTE if self.platform is SHOPEE else SOURCE_NOTE.replace(
            "💰 Tiền &amp; ví → 💳 Kỳ thanh toán", "🎵 TikTok Shop → 💳 Kỳ TikTok")
        lines += ["", self.platform.named(note)]
        keyboard = (
            ((f"📋 Chờ xác minh ({counts['pending']})", self._link("l:pending")), (f"{self.platform.named(PAID_LABEL)} ({counts['approved']})", self._link("l:approved"))),
            ((f"❌ Bị từ chối ({counts['rejected']})", self._link("l:rejected")), (f"🚨 Gian lận / cần kiểm tra ({counts['alert']})", self._link("l:alert"))),
            ((f"🔄 Hoa hồng thay đổi ({counts['changed']})", self._link("l:changed")), (f"✔️ Đã xem ({counts['seen']})", self._link("l:seen"))),
            (("🕘 Lịch sử", self._link("h")),),
            BACK_ORDERS if self.platform is SHOPEE else BACK_TIKTOK,
        )
        return BotReply("\n".join(lines), inline_keyboard=keyboard)

    def listing(self, key: str) -> BotReply:
        label, where = LISTS[key]
        with self.repo.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT conversion_id, order_sn, item_name, net_commission_vnd, validation_status, settlement_status
                FROM shopee_conversions WHERE {self.mine} AND {where}
                ORDER BY COALESCE(purchase_time, created_at) DESC LIMIT 10
                """
            ).fetchall()
            entries = _entries_by_id(conn, [row["conversion_id"] for row in rows])
        lines = [_title(SECTION, _section(self.platform), self.platform.named(label.split(" ", 1)[1])), ""]
        if not rows:
            lines.append(self.platform.named(NO_APPROVAL_NOTE) if key == "approved" else "Chưa có đơn nào trong mục này.")
        else:
            lines.append(f"Bấm một đơn để xem {self.platform.name} báo, khách nhận và phần của anh.")
            lines.append("«anh …đ» là số dự kiến, chưa phải tiền đã về tài khoản.")
        buttons = []
        for row in rows:
            icon = "✅" if row["settlement_status"] == "SETTLED" else STATUS_LABELS.get(row["validation_status"], "❔").split(" ", 1)[0]
            name = buyer_name(row["item_name"] or row["order_sn"] or "-")[:22]
            amount = _button_amount(row, entries.get(row["conversion_id"]))
            buttons.append(((f"{icon} {name} · {amount}", f"c:cv:o:{row['conversion_id']}"),))
        return BotReply("\n".join(lines), inline_keyboard=(*buttons, _back(self.platform)))

    def _last_sync(self, conn: sqlite3.Connection) -> str:
        """Lần kéo đơn gần nhất của đúng sàn này."""
        if self.platform is TIKTOK:
            row = conn.execute("SELECT value FROM bot_state WHERE key = 'tiktok_sync_last_ok'").fetchone()
            return "chưa đồng bộ" if row is None else (
                datetime.fromtimestamp(float(row[0]), timezone.utc).astimezone(ICT).strftime("%H:%M %d/%m"))
        last = conn.execute("SELECT status, completed_at FROM shopee_sync_runs ORDER BY id DESC LIMIT 1").fetchone()
        return "chưa đồng bộ" if last is None else f"{_vn(last['completed_at'])} ({html.escape(str(last['status']))})"

    def detail(self, conversion_id: str, notice: str = "") -> BotReply:
        with self.repo.connect() as conn:
            row = conn.execute(
                f"""
                SELECT c.*, u.username FROM shopee_conversions c
                LEFT JOIN telegram_users u ON u.telegram_user_id = c.telegram_user_id
                WHERE c.conversion_id = ? AND c.{_BOT}
                """,
                (conversion_id,),
            ).fetchone()
        if row is None:
            return BotReply("Không tìm thấy đơn qua bot này.", inline_keyboard=(BACK_HOME_ROW,))
        first, current = row["first_commission_vnd"], row["net_commission_vnd"]
        diff = "-" if first is None or current is None else format_vnd(int(current) - int(first))
        if first is not None and current is not None and current > first:
            diff = "+" + diff
        who = f"@{html.escape(row['username'])}" if row["username"] else f"<code>{row['telegram_user_id']}</code>"
        reason = REASON_LABELS.get(row["validation_reason"] or "", row["validation_reason"] or "-")
        platform = of_conversion(conversion_id)
        reason = platform.named(reason)
        market, source = platform.name, platform.source
        lines = [_title(SECTION, _section(platform), "Chi tiết đơn"), ""]
        settled = row["settlement_status"] == "SETTLED"
        if notice:
            lines += [notice, ""]
        with self.repo.connect() as conn:
            entry = conn.execute(
                "SELECT commission_vnd, cashback_vnd, fee_vnd, tax_vnd, status FROM cashback_entries WHERE conversion_id = ?",
                (conversion_id,),
            ).fetchone()
        lines += [
            f"🛍️ {html.escape(buyer_name(row['item_name'] or '-'))}" + (" · 🎵 TikTok Shop" if platform is TIKTOK else ""),
            f"• Mã đơn: <code>{html.escape(short_order(row['order_sn']))}</code> · Sub ID: <code>{html.escape(row['sub_id'] or '-')}</code>",
            f"• Người được ghi nhận: {who}",
            "",
            *(platform.named(line) for line in _split_lines(entry, current, settled)),
            "",
            f"• Trạng thái đơn: <b>{_order_label(row['order_status'])}</b>",
            (f"• Duyệt hoa hồng: <b>{platform.named(PAID_LABEL)}</b> (đơn nằm trong kỳ thanh toán đã khớp)" if settled else
             f"• Duyệt hoa hồng: <b>{platform.named(STATUS_LABELS.get(row['validation_status'], row['validation_status']))}</b> · "
             f"{html.escape(reason)}"),
            f"• Tiền {market} đã trả: <b>{'đã trả, kỳ đã khớp' if settled else 'chưa'}</b>"
            + ("" if settled else " (đơn chưa nằm trong kỳ thanh toán đã khớp)"),
            f"• Hoa hồng ban đầu: {_money(first)} · hiện tại: <b>{_money(current)}</b> · chênh: {diff}",
            f"• Đồng bộ gần nhất: {_vn(row['updated_at'])} · nguồn: {source} · độ tin cậy: suy luận",
        ]
        if row["review_status"] == "needs_review":
            lines.append("• 🔎 <b>Có cảnh báo chưa kiểm tra</b>")
        elif row["review_status"] == "reviewed":
            lines.append(f"• ✔️ Admin đã kiểm tra lúc {_vn(row['reviewed_at'])}")
        changes = self.repo.conversion_changes(conversion_id, limit=8)
        lines += ["", "🕘 <b>Lịch sử thay đổi</b>"]
        lines += [platform.named(_change_line(change)) for change in changes] or [
            "Chưa có thay đổi nào sau lần ghi nhận đầu."]
        keyboard = []
        if row["review_status"] == "needs_review":
            keyboard.append((("✔️ Đã kiểm tra cảnh báo", f"c:cv:ack:{conversion_id}"),))
        keyboard.append(_back(platform))
        return BotReply("\n".join(lines), inline_keyboard=tuple(keyboard))

    def acknowledge(self, admin_id: int, conversion_id: str, now: datetime) -> BotReply:
        """Chỉ đánh dấu đã xem cảnh báo. Không đổi hoa hồng, trạng thái duyệt hay quyền rút."""
        stamp = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if not self.repo.mark_conversion_reviewed(conversion_id, admin_id, stamp):
            return self.detail(conversion_id, "Không có cảnh báo nào đang chờ ở đơn này.")
        if self.audit is not None:
            self.audit(admin_id, "commission_review_ack", {"conversion": conversion_id, "review": "needs_review"},
                       {"conversion": conversion_id, "review": "reviewed"}, now)
        return self.detail(conversion_id, "✔️ Đã ghi nhận bạn đã kiểm tra cảnh báo.")

    def history(self) -> BotReply:
        with self.repo.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT h.*, c.order_sn FROM shopee_conversion_changes h
                JOIN shopee_conversions c ON c.conversion_id = h.conversion_id
                WHERE c.matched_link_id IS NOT NULL AND {self.platform.entries('c.conversion_id')}
                ORDER BY h.id DESC LIMIT 15
                """
            ).fetchall()
        lines = [_title(SECTION, _section(self.platform), "Lịch sử"), ""]
        if not rows:
            lines.append("Chưa có thay đổi nào được ghi nhận.")
        for row in rows:
            lines.append(f"<code>{html.escape(short_order(row['order_sn']))}</code> "
                         + self.platform.named(_change_line(row)))
        return BotReply("\n".join(lines), inline_keyboard=(_back(self.platform),))


def _money(value) -> str:
    return "-" if value is None else format_vnd(int(value))


def _recent_orders(conn: sqlite3.Connection, mine: str) -> list[str]:
    """Năm đơn mới nhất của một sàn, ngay trên màn Duyệt hoa hồng. Không bắt anh bấm thêm một bộ lọc."""
    rows = conn.execute(
        f"""
        SELECT c.conversion_id, c.item_name, c.net_commission_vnd, e.commission_vnd, e.cashback_vnd, e.fee_vnd, e.tax_vnd
        FROM shopee_conversions c
        LEFT JOIN cashback_entries e ON e.conversion_id = c.conversion_id
        WHERE c.conversion_id IN (SELECT conversion_id FROM shopee_conversions WHERE {mine})
        ORDER BY COALESCE(c.purchase_time, c.created_at) DESC LIMIT 5
        """
    ).fetchall()
    lines = []
    for row in rows:
        name = html.escape(buyer_name(row["item_name"] or "-")[:32])
        if row["cashback_vnd"] is None:
            lines.append(source_text(f"• {name} · Shopee báo {_money(row['net_commission_vnd'])} · chưa ghi sổ",
                                     row["conversion_id"]))
            continue
        owner = int(row["commission_vnd"]) - int(row["cashback_vnd"]) - int(row["fee_vnd"] or 0) - int(row["tax_vnd"] or 0)
        lines.append(
            f"• {name}\n"
            f"  {source_text('Shopee', row['conversion_id'])} báo <b>{format_vnd(int(row['commission_vnd']))}</b> · "
            f"khách <b>{format_vnd(int(row['cashback_vnd']))}</b> · anh <b>{format_vnd(owner)}</b>"
        )
    return lines


def _entries_by_id(conn: sqlite3.Connection, ids: list[str]) -> dict:
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    rows = conn.execute(
        f"SELECT conversion_id, commission_vnd, cashback_vnd, fee_vnd, tax_vnd, status "
        f"FROM cashback_entries WHERE conversion_id IN ({marks})",
        ids,
    ).fetchall()
    return {row["conversion_id"]: row for row in rows}


def _owner_vnd(entry) -> int | None:
    if entry is None or entry["commission_vnd"] is None or entry["cashback_vnd"] is None:
        return None
    return int(entry["commission_vnd"]) - int(entry["cashback_vnd"]) - int(entry["fee_vnd"] or 0) - int(entry["tax_vnd"] or 0)


def _button_amount(row, entry) -> str:
    owner = _owner_vnd(entry)
    if owner is None:
        return "HH " + _money(row["net_commission_vnd"])
    return "anh " + format_vnd(owner)


def _split_lines(entry, net, settled: bool) -> list[str]:
    """Ba số anh cần đọc: Shopee báo, khách nhận, phần của anh. Sổ là số đã ghi, không tính lại."""
    lines = ["💰 <b>Chia tiền</b>"]
    if entry is None or entry["cashback_vnd"] is None:
        lines.append(f"• Shopee báo: <b>{_money(net)}</b>")
        lines.append("• Chưa ghi sổ phần khách và phần anh.")
        return lines
    booked = int(entry["commission_vnd"])
    cashback = int(entry["cashback_vnd"])
    fee = int(entry["fee_vnd"] or 0)
    tax = int(entry["tax_vnd"] or 0)
    owner = booked - cashback - fee - tax
    state = _ENTRY_ADMIN.get(entry["status"], entry["status"] or "-")
    lines.append(f"• Shopee báo: <b>{format_vnd(booked)}</b>")
    if net is not None and int(net) != booked:
        lines.append(f"• Shopee đang báo: <b>{format_vnd(int(net))}</b> (khác số đã ghi sổ)")
    lines.append(f"• Khách nhận: <b>{format_vnd(cashback)}</b> · {html.escape(state)}")
    lines.append(f"• Dự phòng phí: {format_vnd(fee)} · thuế: {format_vnd(tax)}")
    lines.append(f"• Phần của anh: <b>{format_vnd(owner)}</b>")
    if settled:
        lines.append("• Kỳ này đã về tài khoản.")
    else:
        lines.append("• Chưa về tài khoản. Đây là số dự kiến khi Shopee trả kỳ.")
    return lines


_FIELD_LABELS = {
    "net_commission_vnd": "hoa hồng",
    "order_status": "trạng thái đơn",
    "validation_status": "duyệt",
    "fraud_flag": "cờ gian lận",
    "attribution": "Sub ID trỏ link khác (giữ người cũ)",
}


def _change_line(row) -> str:
    field = row["field"]
    old, new = change_value(field, row["old_value"]), change_value(field, row["new_value"])
    if field == "validation_status":
        old = STATUS_LABELS.get(row["old_value"], old)
        new = STATUS_LABELS.get(row["new_value"], new)
    mark = "⚠️ " if row["significant"] else ""
    return f"• {_vn(row['detected_at'])} · {mark}{_FIELD_LABELS.get(field, field)}: {old} → <b>{new}</b>"

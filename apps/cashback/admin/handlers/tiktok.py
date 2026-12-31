"""/admin → 🎵 TikTok Shop: khu riêng của sàn TikTok (PLAN-280): tiền, đơn, kỳ thanh toán, đồng bộ, ai dùng được.

Chế độ ở `bot_state.tiktok_mode`: off (tắt) · admin (chỉ admin thử, mặc định) · all (mở cho khách).
Giai đoạn A tạo link và báo giá. Giai đoạn B (PLAN-095, tiktok_sync.py) kéo đơn mỗi 2 giờ, ghi sổ và báo đơn như Shopee;
đơn TikTok đã trả vào ví qua kỳ thanh toán (PLAN-225, tiktok_payout.py).
Callback: c:tk:home · c:tk:cv:… (đơn TikTok, màn validation) · c:tk:pay (kỳ TikTok) · c:tk:mode · c:tk:m:<chế độ> · c:tk:m:all:ok (mở cho khách cần xác nhận) · c:tk:a:<chế độ> (link mở thẳng app, PLAN-283).
Ghi 📊 Lịch sử action `tiktok_mode`, `tiktok_app_link`.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from cashback import insights, tiktok_app
from cashback.admin.handlers.validation import ValidationAdmin
from cashback.db import TrackingRepository
from cashback.messages import BotReply
from cashback.money import format_vnd
from cashback.platforms import TIKTOK
from cashback.settlement import ref_tail

ICT = ZoneInfo("Asia/Ho_Chi_Minh")
MODE_KEY = "tiktok_mode"
MODES = {"off": "⚪ Tắt", "admin": "🧪 Chỉ admin thử", "all": "🟢 Mở cho khách"}
DEFAULT_MODE = "admin"
HOME = "c:tk:home"
PAY = "c:tk:pay"
MODE = "c:tk:mode"
ORDERS_PREFIX = "c:tk:cv:"
ORDERS = ORDERS_PREFIX + "home"
# Bốn đơn đầu: TikTok trả sau 4–7 ngày kể từ lúc mua. Quá mốc này thì đáng xem lại trên TikTok / RioHub.
LATE_DAYS = 21
_MODE = re.compile(r"^c:tk:m:(off|admin|all)(:ok)?$")
_APP = re.compile(r"^c:tk:a:(off|admin|all)$")
BACK = (("◀️ Đơn & hoa hồng", "c:menu:orders"), ("◀️ Thêm", "c:menu:more"))
NAV = ((("◀️ Tổng quan", "c:menu:home"),),)

AuditFn = Callable[[int, str, dict | None, dict | None, datetime], None]


def current_mode(repo: TrackingRepository) -> str:
    mode = repo.get_state(MODE_KEY)
    return mode if mode in MODES else DEFAULT_MODE


def open_for(repo: TrackingRepository, user_id: int, admin_ids: frozenset[int]) -> bool:
    mode = current_mode(repo)
    return mode == "all" or (mode == "admin" and user_id in admin_ids)


def _sync_line(repo: TrackingRepository, now: datetime) -> str:
    error = repo.get_state("tiktok_sync_last_error") or ""
    try:
        last = float(repo.get_state("tiktok_sync_last_ok") or 0)
        counts = json.loads(repo.get_state("tiktok_sync_last_count") or "{}")
    except ValueError:
        last, counts = 0.0, {}
    if not last and not error:
        return "chưa chạy lần nào"
    text = "chưa thành công lần nào" if not last else (
        datetime.fromtimestamp(last, timezone.utc).astimezone(ICT).strftime("%H:%M %d/%m")
        + f" · {counts.get('rows', 0)} dòng, {counts.get('matched_new', 0)} đơn mới qua link bot"
    )
    return text + (f" · 🔴 lỗi gần nhất: {error}" if error else "")


def _money_line(label: str, m: insights.Money) -> str:
    if not m.orders:
        return f"• {label}: chưa có đơn"
    return (f"• {label}: {m.orders} đơn · TikTok báo {format_vnd(m.net)} · khách {format_vnd(m.cashback)} · "
            f"dự phòng phí, thuế {format_vnd(m.reserve)} · anh <b>{format_vnd(m.margin)}</b>")


def history_line(before: dict, after: dict) -> str:
    old = MODES.get(str(before.get("mode")), "-")
    new = MODES.get(str(after.get("mode")), "-")
    return f"TikTok Shop: {old} → {new}"


def app_history_line(before: dict, after: dict) -> str:
    old, new = (tiktok_app.MODES.get(str(x.get("mode")), "-") for x in (before, after))
    return f"TikTok, link mở thẳng app: {old} → {new}"


class TikTokAdmin:
    def __init__(self, repo: TrackingRepository, configured: bool, audit: AuditFn | None = None):
        self.repo = repo
        self.configured = configured
        self.audit = audit

    def route(self, admin_id: int, data: str, now: datetime) -> BotReply:
        if data == HOME:
            return self._home(now)
        if data == PAY:
            return self._payouts()
        if data == MODE:
            return self._mode(now)
        if data.startswith(ORDERS_PREFIX):
            return ValidationAdmin(self.repo, audit=self.audit, platform=TIKTOK).route(
                admin_id, "c:cv:" + data.removeprefix(ORDERS_PREFIX), now)
        if (found := _MODE.fullmatch(data)) is not None:
            mode, confirmed = found.group(1), bool(found.group(2))
            if mode == "all" and not self.configured:
                return self._mode(now, "🔴 Chưa có khoá RioHub trong .env nên chưa mở cho khách được.")
            if mode == "all" and not confirmed and current_mode(self.repo) != "all":
                return self._confirm_open()
            return self._set(admin_id, mode, now)
        if (found := _APP.fullmatch(data)) is not None:
            return self._set_app(admin_id, found.group(1), now)
        return BotReply("Nút này không còn hiệu lực.", inline_keyboard=NAV)

    def _home(self, now: datetime, notice: str = "") -> BotReply:
        """Mọi thứ của TikTok Shop ở một chỗ: tiền, đơn, kỳ, đồng bộ. Không cộng số Shopee."""
        late = (now - timedelta(days=LATE_DAYS)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.repo.connect() as conn:
            month = insights.money(conn, now - timedelta(days=30), 30, platform=TIKTOK)
            total = insights.money(conn, insights.EPOCH, 1, platform=TIKTOK)
            waiting, waiting_late, paid, cancelled, outside = conn.execute(
                """
                SELECT COALESCE(SUM(bot AND order_status != 'CANCELLED' AND NOT settled), 0),
                       COALESCE(SUM(bot AND order_status != 'CANCELLED' AND NOT settled AND purchase_time < ?), 0),
                       COALESCE(SUM(bot AND settled), 0),
                       COALESCE(SUM(bot AND order_status = 'CANCELLED'), 0),
                       COALESCE(SUM(NOT bot), 0)
                FROM (SELECT order_status, purchase_time, matched_link_id IS NOT NULL AS bot,
                             COALESCE(settlement_status, '') = 'SETTLED' AS settled
                      FROM shopee_conversions WHERE platform = 'tiktok')
                """, (late,)).fetchone()
            unpaid = [b for b in self._batches(conn) if b["bank_evidence_id"] is None and b["shopee_payout_vnd"] is not None]
        lines = ["⚙️ Quản trị › <b>🎵 TikTok Shop</b>", ""]
        if notice:
            lines += [notice, ""]
        todo = []
        if unpaid:
            todo.append(f"💳 {len(unpaid)} kỳ chờ anh xác nhận tiền về: "
                        f"<b>{format_vnd(sum(b['shopee_payout_vnd'] for b in unpaid))}</b>")
        if waiting_late:
            todo.append(f"⏰ {waiting_late} đơn mua quá {LATE_DAYS} ngày mà TikTok chưa trả")
        if todo:
            lines += ["📌 <b>Cần làm</b>", *(f"• {t}" for t in todo), ""]
        lines += [
            "💰 <b>Tiền từ đơn TikTok</b> (chưa tính đơn huỷ)",
            _money_line("30 ngày", month),
            _money_line("Từ đầu", total),
            "",
            "📦 <b>Đơn qua link bot</b>",
            f"• Chờ TikTok trả: <b>{waiting}</b> · đã trả: <b>{paid}</b> · huỷ: <b>{cancelled}</b>",
        ]
        if outside:
            lines.append(f"• Ngoài link bot: {outside} (không tính ở trên)")
        lines += [
            "",
            "🔄 Đồng bộ đơn (mỗi 2 giờ): " + _sync_line(self.repo, now),
            f"⚙️ Ai dùng được: <b>{MODES[current_mode(self.repo)]}</b>"
            + ("" if self.configured else " · 🔴 chưa có RIOHUB_API_KEY / RIOHUB_CREATOR_USERNAME"),
        ]
        return BotReply("\n".join(lines), inline_keyboard=(
            (("🧾 Đơn TikTok", ORDERS), ("💳 Kỳ TikTok", PAY)),
            (("⚙️ Ai dùng được", MODE),),
            BACK,
        ))

    def _mode(self, now: datetime, notice: str = "") -> BotReply:
        mode, app = current_mode(self.repo), tiktok_app.mode(self.repo)
        since = (now - timedelta(days=7)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.repo.connect() as conn:
            total, week = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(created_at >= ?), 0) FROM link_requests "
                "WHERE platform = 'tiktok' AND link_status = 'created'",
                (since,),
            ).fetchone()
            opened = conn.execute("SELECT COUNT(*) FROM bot_state WHERE key LIKE ?", (tiktok_app.LINK_PREFIX + "%",)).fetchone()[0]
            refused = conn.execute(
                "SELECT COUNT(*) FROM link_requests WHERE reject_reason LIKE 'tiktok%' AND created_at >= ?", (since,)
            ).fetchone()[0]
        lines = ["⚙️ Quản trị › 🎵 TikTok Shop › <b>Ai dùng được</b>", ""]
        if notice:
            lines += [notice, ""]
        lines += [
            "RioHub: " + ("✅ đã có khoá trong .env" if self.configured else "🔴 chưa có RIOHUB_API_KEY / RIOHUB_CREATOR_USERNAME"),
            f"Chế độ: <b>{MODES[mode]}</b>",
            f"Link mở thẳng app: <b>{tiktok_app.MODES[app]}</b>",
            f"Link TikTok đã tạo: {total} (7 ngày: {week}) · mở thẳng app: {opened} · bị từ chối 7 ngày: {refused}",
        ]
        rows = [((("• " if key == mode else "") + label, f"c:tk:m:{key}"),) for key, label in MODES.items()]
        rows += [((("• " if key == app else "") + f"📲 Mở app: {label}", f"c:tk:a:{key}"),) for key, label in tiktok_app.MODES.items()]
        return BotReply("\n".join(lines), inline_keyboard=(*rows, (("◀️ TikTok Shop", HOME),)))

    @staticmethod
    def _batches(conn) -> list:
        """Kỳ TikTok, chờ xác nhận trước."""
        return conn.execute(
            f"SELECT * FROM settlement_batches WHERE {TIKTOK.batches()} AND status != 'REVERSED' "
            "ORDER BY bank_evidence_id IS NOT NULL, id DESC LIMIT 20").fetchall()

    def _payouts(self) -> BotReply:
        """Kỳ TikTok chờ xác nhận trước, rồi kỳ đã xong. Bấm vào mở màn kỳ dùng chung với Shopee."""
        with self.repo.connect() as conn:
            batches = self._batches(conn)
            waiting = conn.execute(
                "SELECT COUNT(*) FROM shopee_conversions WHERE platform = 'tiktok' AND order_status = 'PENDING'"
            ).fetchone()[0]
        lines = ["⚙️ Quản trị › 🎵 TikTok Shop › <b>💳 Kỳ TikTok</b>", ""]
        if not batches:
            lines.append("Chưa có kỳ nào. RioHub báo đơn đã trả thì bot lập kỳ và nhắn anh.")
        todo = [b for b in batches if b["bank_evidence_id"] is None and b["shopee_payout_vnd"] is not None]
        if todo:
            lines += [f"Chờ anh xác nhận: {len(todo)} kỳ · <b>{format_vnd(sum(b['shopee_payout_vnd'] for b in todo))}</b>",
                      "Bấm vào kỳ, đúng số tiền đã về thì bấm «✅ Đã nhận đúng …»."]
        lines += [f"Đơn đang chờ TikTok trả: {waiting}", "", "ⓘ Mỗi kỳ là các đơn TikTok trả trong một ngày."]
        rows = [((f"{'⏳' if b['bank_evidence_id'] is None else '✅'} {ref_tail(b['shopee_payment_ref'])} · "
                  f"{format_vnd(int(b['shopee_payout_vnd'] or 0))}", f"c:sm:b:{b['id']}"),) for b in batches]
        return BotReply("\n".join(lines), inline_keyboard=(*rows, (("◀️ TikTok Shop", HOME),)))

    def _confirm_open(self) -> BotReply:
        return BotReply(
            "⚙️ Quản trị › 🎵 TikTok Shop › <b>Mở cho khách?</b>\n\n"
            "Mọi khách dán link TikTok Shop sẽ nhận link mua và số hoàn dự kiến.\n"
            "Đơn mua qua link được đồng bộ mỗi 2 giờ, ghi sổ và báo khách.\n"
            "⚠️ Nên có xác nhận bằng văn bản của RioHub cho phép dùng làm bot hoàn tiền trước khi mở.",
            inline_keyboard=((("✅ Mở cho khách", "c:tk:m:all:ok"),), (("◀️ Quay lại", MODE),)),
        )

    def _set_app(self, admin_id: int, mode: str, now: datetime) -> BotReply:
        before = tiktok_app.mode(self.repo)
        if before != mode:
            self.repo.set_state(tiktok_app.MODE_KEY, mode)
            if self.audit is not None:
                self.audit(admin_id, "tiktok_app_link", {"mode": before}, {"mode": mode}, now)
        return self._mode(now, f"✅ Link mở thẳng app: {tiktok_app.MODES[mode]}.")

    def _set(self, admin_id: int, mode: str, now: datetime) -> BotReply:
        before = current_mode(self.repo)
        if before != mode:
            self.repo.set_state(MODE_KEY, mode)
            if self.audit is not None:
                self.audit(admin_id, "tiktok_mode", {"mode": before}, {"mode": mode}, now)
        return self._mode(now, f"✅ Chế độ TikTok Shop: {MODES[mode]}.")

"""Hằng số và nút bấm dùng chung cho các màn của bot."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from store import messages as msg

logger = logging.getLogger("store")
LOCK_PATH = "/tmp/store_bot.lock"
QUICK_QUANTITIES = (2, 3, 5, 10)  # mua 1 có nút riêng
BEST_SELLERS = 3
PRICE_PAGE = 10  # số chỗ giá lệch mỗi màn
FILL_PAGE = 8  # số cặp gợi ý ghép nguồn mỗi màn (giữ tin dưới 4096 ký tự)
QUICK_TOPUPS = (50_000, 100_000, 200_000, 500_000, 1_000_000)
RETRY_EVERY_SEC = 10  # FatCat khuyên gọi lại cùng request_id sau khoảng 10 giây
RETRY_AFTER_SEC = 40  # đơn mới để luồng mua xử lý trước, quá mốc này luồng nền mới gọi lại
STUCK_ALERT_SEC = 15 * 60
WORKING_CHECK_SEC = 180  # đơn nguồn làm tay: hỏi lại mỗi 3 phút, mỗi lượt tối đa ngần này đơn (MITA cho 30 lượt / phút)
WORKING_PER_ROUND = 10
WORKING_LATE_SEC = 24 * 3600
ASK_OK_SEC = 24 * 3600  # shop xác nhận còn hàng: khách mua được trong chừng này (cleanup_state dọn cùng mốc)
ASK_GAP_SEC = 30 * 60  # đã hỏi / vừa báo hết: chờ chừng này mới hỏi lại được
EDIT_FIELDS = {"en": "name", "ed": "description", "ew": "contact_note"}  # nút a:<mã>:<món> → cột được sửa
ANNOUNCE_GAP_SEC = 24 * 3600  # mỗi món tự báo «hàng mới» tối đa 1 lần / ngày (cleanup_state dọn mốc cùng thời hạn)
BROADCAST_DELAY_SEC = 0.05  # ~20 tin/giây, dưới giới hạn 30 tin/giây của Telegram
MARKUP_DAYS = 30  # xem trước dòng tăng giá theo số món bán trong 30 ngày qua
CTV_REQUEST_GAP_SEC = 24 * 3600  # link ?start=ctv: mỗi khách 1 yêu cầu / ngày
CALLBACK_GAP_SEC = 24 * 3600  # /supportadmin: mỗi khách 1 lần/ngày
WAITING_FUNDS_CHECK_SEC = 30  # có đơn chờ ví: đọc số dư FatCat mỗi 30 giây (GET, không trừ tiền)
TOPUP_REUSE_SEC = msg.TOPUP_VALID_MIN * 60  # bấm QR lại cùng món / cùng số tiền khi mã còn hạn → dùng lại mã cũ
TOPUP_MANUAL_EXPIRE_SEC = msg.TOPUP_MANUAL_HOURS * 3600  # shop xác nhận tay: giữ mã và nút ✅ đủ lâu để admin bấm
TOPUP_EXPIRE_SEC = msg.TOPUP_VALID_MIN * 60  # mã nạp tự huỷ sau 5 phút (chủ bot chọn 13/11: khách trả thường < 5 phút)
WAITING_REFUND_SEC = 6 * 3600  # đơn chờ ví quá 6 giờ (admin chưa nạp) → tự hoàn về ví khách
MAX_TOPUP_VND = 50_000_000
SEND_RETRY_SEC = 2
RETRY_BUDGET_SEC = 60  # mỗi vòng nền gọi lại FatCat tối đa ~60 giây (mỗi lượt có thể chờ 40 giây)
CLEANUP_EVERY_SEC = 3600
# Mã nạp đã cộng tiền mà bước sau đó (báo khách, tự mua) chưa xong (PLAN-261):
LOST_TOPUP_WAIT_SEC = 180       # chờ bấy lâu rồi mới coi là bị dừng giữa chừng (bước đó bình thường dưới 1 phút)
LOST_TOPUP_AUTO_SEC = 30 * 60   # trong khoảng này thì tự làm nốt; lâu hơn chỉ báo admin
LOST_TOPUP_STALE_SEC = 24 * 3600
ORDER_PAGE = 8  # số đơn mỗi trang ở «Đơn của shop»
COPY_MAX_CHARS = 3_900  # Telegram nhận tối đa 4.096 ký tự một tin; dài hơn thì gửi file
PRODUCT_PAGE = 10  # số món mỗi trang trong danh sách quản lý
MARKUP_GONE = "Món này không phải hàng lấy từ nguồn đang bán."
PURCHASE_STALE_SEC = 5 * 60  # lệnh mua nguồn thêm tối đa ~100 giây; quá 5 phút là tiến trình đã chết giữa chừng


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def button(text: str, data: str, icon_id: str | None = None, style: str | None = None) -> dict:
    """icon_id: logo hãng (custom_emoji_id) hiện trước chữ trên nút. style: danger (đỏ) / success (xanh lá) / primary."""
    result = {"text": text, "callback_data": data}
    if style:
        result["style"] = style
    if icon_id:
        result["icon_custom_emoji_id"] = icon_id
    return result


def keyboard(*rows: list[dict]) -> dict:
    return {"inline_keyboard": [row for row in rows if row]}


def main_menu(is_admin: bool) -> dict:
    """Bàn phím menu dưới ô chat (reply keyboard), không mất khi cuộn tin cũ. Không bật `is_persistent`: ẩn rồi thì
    giữ ẩn (bấm biểu tượng ⌨️ cạnh ô nhập để mở lại) — chủ bot không muốn menu tự bật lên mỗi lần đóng bàn phím."""
    rows = [
        [{"text": msg.MENU_SHOP}],
        [{"text": msg.MENU_ORDERS}, {"text": msg.MENU_ACCOUNT}],
        [{"text": msg.MENU_SUPPORT}],
    ]
    if is_admin:
        rows[-1].append({"text": msg.MENU_ADMIN})
    return {"keyboard": rows, "resize_keyboard": True, "input_field_placeholder": msg.MENU_PLACEHOLDER}

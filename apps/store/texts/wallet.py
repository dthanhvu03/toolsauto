"""Khách: tài khoản, nạp tiền."""

from __future__ import annotations

from store.db import ApiKey, Order, Topup, User
from store.texts.common import esc, nice_name, percent, vnd
from store.texts.shop import BUY_NOTE


def account(user: User, key: ApiKey | None, api_url: str, next_tier: tuple[int, int] | None = None) -> str:
    lines = [
        "👤 <b>Ví & tài khoản</b>\n",
        f"💼 Số dư: <b>{vnd(user.balance)}</b>",
        "Có sẵn tiền trong ví thì bấm mua là nhận hàng ngay, khỏi quét QR.\n",
        f"Tên: {esc(user.label)} · ID: <code>{user.user_id}</code>",
        f"🔔 Báo hàng mới: {'Tắt' if user.notify_off else 'Bật'}",
    ]
    if user.ctv_bps:
        lines.append(f"🤝 Cộng tác viên: giảm <b>{percent(user.ctv_bps)}</b> khi mua trong bot (một số món có giá CTV riêng)")
        if next_tier:
            lines.append(f"📈 Mua thêm {vnd(next_tier[0])} trong 30 ngày để lên mức giảm <b>{percent(next_tier[1])}</b>")
    if key:
        lines += ["", f"🔑 Khóa API: <code>{esc(key.prefix)}…</code> · giảm {percent(key.discount_bps)}"]
        if api_url:
            lines.append(f"Địa chỉ API: {esc(api_url)}")
    return "\n".join(lines)


def topup_menu(min_amount: int) -> str:
    return (f"💰 <b>Nạp tiền</b>\n\nBấm số tiền bên dưới hoặc gõ số tiền muốn nạp, "
            f"ví dụ <code>150k</code> (tối thiểu {vnd(min_amount)}):")


def ask_topup_amount(min_amount: int) -> str:
    return f"✍️ Gõ số tiền muốn nạp, ví dụ <code>150k</code> hoặc <code>150000</code> (tối thiểu {vnd(min_amount)})."


TOPUP_MANUAL_HOURS = 12  # khi shop xác nhận tay (hết hạn mức SePay)
TOPUP_VALID_MIN = 5  # mã nạp tự huỷ sau bấy nhiêu phút (bot.TOPUP_EXPIRE_SEC / TOPUP_REUSE_SEC lấy từ đây)


def topup_instructions(topup: Topup, bank_name: str, account_no: str, owner: str, auto: bool,
                       product_name: str | None = None, contact_only: bool = False,
                       debt_order: Order | None = None, read_first: bool = False) -> str:
    """`read_first`: ví trống bấm «Mua 1» là ra thẳng màn này, không qua màn xác nhận, nên lời nhắc phải có ở đây."""
    if debt_order is not None:
        head = (f"📱 <b>Thanh toán {vnd(topup.amount)}</b>\n"
                f"🧾 Đơn {debt_order.ref} · {esc(nice_name(debt_order.product_name))}")
        when = ("Tiền vào khoảng 1 phút là bot tự ghi đơn đã thanh toán." if auto
                else "Shop xác nhận tiền xong là bot tự ghi đơn đã thanh toán.")
    elif product_name:
        head = f"📱 <b>Thanh toán {vnd(topup.amount)}</b>\n📦 {esc(nice_name(product_name))} × {topup.intent_quantity}"
        when = ("Tiền vào là bot tự gửi hàng trong khoảng 1 phút." if auto
                else "Shop xác nhận tiền (thường vài phút, ban đêm có thể lâu hơn) xong là bot tự gửi hàng, "
                     "không cần bấm gì thêm.")
        if read_first:
            head += f"\n\n<blockquote>{BUY_NOTE}</blockquote>"
        if contact_only:
            when = (("Tiền vào khoảng 1 phút là bot gửi mã đơn" if auto else "Shop xác nhận tiền xong là bot gửi mã đơn")
                    + ", bạn nhắn shop kèm mã đó để được làm.")
    else:
        head = f"💳 <b>Nạp {vnd(topup.amount)}</b>"
        when = ("Tiền vào là bot tự cộng trong khoảng 1 phút." if auto
                else "Shop kiểm tra và cộng tiền (thường vài phút, ban đêm có thể lâu hơn).")
    bank_line = f"🏦 {esc(bank_name)}\n" if bank_name else ""
    return (
        f"{head}\n\n"
        "Quét QR bằng app ngân hàng, hoặc chuyển khoản tay:\n"
        f"{bank_line}"
        f"Số tài khoản: <code>{esc(account_no)}</code>\n"
        f"Chủ tài khoản: {esc(owner)}\n"
        f"Số tiền: <code>{topup.amount}</code>\n"
        f"Nội dung: <code>{topup.code}</code>\n\n"
        f"⚠️ Ghi đúng nội dung <b>{topup.code}</b>. Mã dùng trong <b>{f'{TOPUP_VALID_MIN} phút' if auto else f'{TOPUP_MANUAL_HOURS} giờ'}</b>.\n"
        f"{when}"
    )


def topup_pending_exists(topup: Topup, product_name: str | None) -> str:
    what = f"📦 {esc(nice_name(product_name))} × {topup.intent_quantity}\n" if product_name else ""
    return (
        "⏳ <b>Bạn đang có 1 mã thanh toán chờ xác nhận</b>\n\n"
        f"{what}💰 {vnd(topup.amount)} · nội dung <code>{topup.code}</code>\n\n"
        "Mỗi lần chỉ dùng 1 mã: thanh toán mã này và đợi xác nhận rồi mới tạo mã khác.\n"
        "⚠️ Đã chuyển khoản rồi thì <b>đừng huỷ</b>, chỉ cần đợi shop xác nhận. "
        "Chưa chuyển và muốn đổi món / số tiền thì bấm ❌ Huỷ mã này."
    )


def topup_expired(topup: Topup, product_name: str | None) -> str:
    what = f"📦 {esc(nice_name(product_name))} × {topup.intent_quantity}\n" if product_name else ""
    return (
        f"⌛ <b>Mã thanh toán đã hết hạn</b>\n\n"
        f"{what}💰 {vnd(topup.amount)} · nội dung <code>{topup.code}</code>\n\n"
        "Chưa chuyển khoản: bấm 🔁 Lấy mã mới bên dưới.\n"
        "Lỡ chuyển rồi: tiền vẫn được cộng vào ví, bạn dùng số dư để mua (bot không tự gửi hàng cho mã đã hết hạn)."
    )


TOPUP_CANCELLED_BY_USER = "✅ Đã huỷ mã thanh toán. Giờ bạn tạo mã mới được rồi."


TOPUP_UNAVAILABLE = "💰 Shop chưa cài tài khoản nhận tiền. Nhắn admin để nạp."


def topup_credited(amount: int, balance: int) -> str:
    return f"✅ Đã cộng <b>{vnd(amount)}</b> vào tài khoản.\n💼 Số dư: <b>{vnd(balance)}</b>"


def balance_adjusted(delta: int, balance: int, note: str) -> str:
    verb = "cộng" if delta > 0 else "trừ"
    reason = f"\nLý do: {esc(note)}" if note else ""
    return f"💼 Admin đã {verb} {vnd(abs(delta))}.{reason}\nSố dư: <b>{vnd(balance)}</b>"

"""Khách: đặt mua, nhận hàng, đơn hàng; đơn shop làm trực tiếp và mua hộ khách."""

from __future__ import annotations

import re

from store.customer_input import EMAIL
from store.db import MADE, UNPAID, Order, Product, User
from store.texts.common import (
    INLINE_ITEM_MAX_CHARS,
    INLINE_ITEMS_MAX_CHARS,
    button_icon,
    ctv_tag,
    esc,
    icon,
    local_time,
    nice_name,
    user_link,
    vnd,
    warranty,
)
from store.texts.shop import BUY_NOTE, BY_HAND, bulk_price, contact_note


def order_unpaid(order: Order, telegram: str, zalo: str, balance: int) -> str:
    """PLAN-264, đơn trả sau: shop đã nhận làm (unpaid) hoặc đã làm xong (made), khách chưa trả."""
    made = order.status == MADE
    lines = [f"✅ <b>Đơn {order.ref} đã làm xong</b>" if made else f"🤝 <b>Shop đã nhận đơn {order.ref}</b>", "",
             f"🧾 Mã đơn: <code>{order.ref}</code> · {local_time(order.created_at)}",
             f"{icon(order.product_name)} {esc(nice_name(order.product_name))} × {order.quantity}",
             f"💳 {'Còn phải trả' if made else 'Trả sau khi shop làm xong'}: <b>{vnd(order.total)}</b>",
             f"💼 Số dư của bạn: {vnd(balance)}", ""]
    if made:
        lines.append("👉 Bấm <b>Thanh toán</b> bên dưới để trả đơn này.")
    else:
        lines.append(f"👉 Nhắn shop kèm mã đơn <b>{order.ref}</b> để shop làm cho bạn. Chưa cần chuyển tiền; "
                     "muốn trả trước cũng được.")
    if telegram:
        lines.append(f"Telegram: {esc(telegram)}")
    if zalo:
        lines.append(f"Zalo: {esc(zalo)}")
    return "\n".join([*lines, "", "Xem lại ở 🧾 Đơn hàng."])


def pay_debt_button(order: Order, balance: int) -> str:
    missing = order.total - balance
    return f"✅ Trả {vnd(order.total)} từ ví" if missing <= 0 else f"📱 Thanh toán QR {vnd(missing)}"


def order_debt_paid(order: Order) -> str:
    what = f"{icon(order.product_name)} {esc(nice_name(order.product_name))} × {order.quantity} · {vnd(order.total)}"
    tail = "Cảm ơn bạn đã mua hàng." if order.status == "done" else "Shop đang làm, xong bot sẽ báo bạn."
    return (f"✅ <b>Đã thanh toán đơn {order.ref}</b>\n\n{what}\n💼 Số dư: {vnd(order.balance_after or 0)}\n\n{tail}")


def admin_debt_paid(order: Order, user: User | None) -> str:
    who = user_link(user) if user else "khách"
    tail = "Đơn đã xong." if order.status == "done" else "Khách trả trước khi anh làm xong: đơn vẫn chờ anh làm."
    return f"💳 {who} đã trả đơn <b>{order.ref}</b> · {esc(order.product_name)} · {vnd(order.total)}\n{tail}"


def order_shop(order: Order, telegram: str, zalo: str) -> str:
    """Khách đã trả, chờ shop làm."""
    lines = [f"✅ <b>Đã thanh toán đơn {order.ref}</b>", "",
             f"🧾 Mã đơn: <code>{order.ref}</code> · {local_time(order.created_at)}",
             f"{icon(order.product_name)} {esc(nice_name(order.product_name))} × {order.quantity} · {vnd(order.total)}", "",
             f"👉 Nhắn shop kèm mã đơn <b>{order.ref}</b> để shop làm cho bạn."]
    if telegram:
        lines.append(f"Telegram: {esc(telegram)}")
    if zalo:
        lines.append(f"Zalo: {esc(zalo)}")
    return "\n".join([*lines, "", "Xem lại mã đơn ở 🧾 Đơn hàng. Shop làm xong bot sẽ báo bạn."])


def order_shop_closed(order: Order) -> str:
    what = f"{icon(order.product_name)} {esc(nice_name(order.product_name))} × {order.quantity}"
    if order.status == "done":
        return f"✅ <b>Đơn {order.ref} đã xong</b>\n\n{what}\nCảm ơn bạn đã mua hàng."
    if not order.refunded:  # đơn trả sau: khách chưa trả đồng nào
        return f"↩️ <b>Shop đã huỷ đơn {order.ref}</b>\n\n{what}\nBạn chưa bị trừ tiền."
    return (f"↩️ <b>Shop đã huỷ đơn {order.ref}</b>\n\n{what}\nĐã hoàn {vnd(order.refunded)} vào số dư.\n"
            f"💼 Số dư: {vnd(order.balance_after or 0)}\n\n"
            "Tiền dùng mua món khác được, hoặc bấm ☎️ Hỗ trợ nếu muốn hoàn về ngân hàng.")


def admin_shop_order(order: Order, user: User | None, cost: int = 0) -> str:
    state = {"shop": "🤝 <b>Khách đã trả, chờ anh làm</b>", "done": "✅ <b>Đã làm xong, đã thu tiền</b>",
             UNPAID: "🤝 <b>Khách đặt làm, TRẢ SAU: chờ anh làm</b>",
             MADE: "💳 <b>Đã làm xong, CHỜ KHÁCH TRẢ</b>"}.get(
        order.status, f"↩️ <b>Đã huỷ, hoàn {vnd(order.refunded)} vào ví khách</b>" if order.refunded
        else f"↩️ <b>Đã đóng, không thu tiền</b> ({esc(order.note or 'huỷ')})")
    who = (user_link(user) if user else "khách") + ctv_tag(order.ctv_bps)
    return (f"{state}\n\n🧾 Đơn <b>{order.ref}</b> · {local_time(order.created_at)}\n"
            f"👤 {who} (<code>{order.user_id}</code>)\n"
            f"📦 {esc(order.product_name)} × {order.quantity} · {vnd(order.total)}"
            + (f"\n🧾 Đã ghi khoản chi {vnd(cost)} · lãi <b>{vnd(order.total - cost)}</b>"
               if cost and order.status == "done" else ""))


def admin_shop_refund_confirm(order: Order) -> str:
    return (f"↩️ Huỷ đơn <b>{order.ref}</b> ({esc(order.product_name)}) và hoàn <b>{vnd(order.total)}</b> "
            "vào ví khách trong bot?")


def admin_shop_orders(orders: list[Order]) -> str:
    return ("🤝 <b>Đơn chờ anh làm</b>\n\n"
            + ("Đơn đã trả chờ làm, đơn trả sau chờ làm, và đơn làm xong chờ khách trả. Bấm một đơn để xem và chốt:"
               if orders else "Không có đơn nào đang chờ."))


def admin_debt_write_off_confirm(order: Order) -> str:
    return (f"🚫 Đóng đơn <b>{order.ref}</b> ({esc(order.product_name)}) vì khách không trả <b>{vnd(order.total)}</b>?\n"
            "Đơn không tính doanh thu; giá gốc đã ghi vẫn giữ trong khoản chi (thành lỗ).")


def admin_unpaid_cancel_confirm(order: Order) -> str:
    return f"↩️ Huỷ đơn trả sau <b>{order.ref}</b> ({esc(order.product_name)})? Khách chưa trả tiền nên không có gì để hoàn."


def ask_customer_input(product: Product, wrong: bool = False) -> str:
    what, sample = (("email", "ten@gmail.com") if product.needs == EMAIL
                    else ("số điện thoại đăng ký tài khoản", "0912345678"))
    return (("❌ Chưa đúng. " if wrong else "") + f"✍️ Gõ <b>{what}</b> cần nâng cấp, ví dụ <code>{sample}</code>\n\n"
            f"{icon(product.name)} {esc(nice_name(product.name))}\n"
            f"Shop gửi {'email' if product.needs == EMAIL else 'số'} này cho nguồn hàng để nâng cấp. "
            "<b>Đừng gửi mật khẩu.</b> Gõ /huy để thôi.")


def confirm_buy(product: Product, quantity: int, balance: int, coupon_note: str = "",
                given: str | None = None, extra: int = 0) -> str:
    """`extra`: đơn lẻ trả bằng QR. Chỉ hiện tổng và giá mua nhiều, không hiện phép nhân (sẽ không khớp tổng)."""
    total = product.price * quantity + extra
    kind = " (giá CTV)" if product.list_price else " 🔥 khuyến mãi" if product.regular_price else ""
    each = "" if extra else f" × {vnd(product.price)}{kind}"
    after = balance - total
    if after >= 0:
        tail = f"Trừ vào ví. Số dư sau khi mua: {vnd(after)}"
    elif balance > 0:
        tail = f"Ví có {vnd(balance)}, cần trả thêm <b>{vnd(-after)}</b>. Bấm 📱 Thanh toán QR bên dưới."
    else:
        tail = "Bấm 📱 Thanh toán QR bên dưới, quét mã bằng app ngân hàng là xong."
    guarantee = warranty(product.name)
    guarantee_line = f"🛡️ Bảo hành: {guarantee}\n" if guarantee else ""
    return (
        "🧾 <b>Xác nhận mua</b>\n\n"
        f"{icon(product.name)} {esc(nice_name(product.name))}\n"
        f"Số lượng: <b>{quantity}</b>{each}\n"
        f"Tổng: <b>{vnd(total)}</b>\n"
        + (f"💡 {bulk_price(product)}\n" if extra else "")
        + (f"{coupon_note}\n" if coupon_note else "")
        + (f"👤 Nâng cấp cho: <b>{esc(given)}</b>\nSoát kỹ giúp shop, sai là nguồn không hoàn tiền. {BY_HAND}\n" if given else "") +
        f"{guarantee_line}\n{tail}"
        + (f"\n\n{contact_note(product)}" if product.contact_only
           else f"\n\n<blockquote>{BUY_NOTE}</blockquote>" if product.description else "")
    )


def ask_quantity(product: Product, max_quantity: int) -> str:
    return (f"✍️ Gõ số lượng muốn mua <b>{esc(nice_name(product.name))}</b> "
            f"(1–{min(product.stock, max_quantity)}). Gõ /huy để thôi.")


def order_done(order: Order) -> str:
    head = "♻️ Đơn này đã mua trước đó" if order.replayed else "✅ <b>Mua thành công</b>"
    partial = ""
    if order.refunded:
        partial = (f"⚠️ Nguồn chỉ giao {len(order.items)}/{order.quantity} món, "
                   f"đã hoàn {vnd(order.refunded)} cho phần thiếu.\n")
    return (
        f"{head}\n\n"
        f"{code_line(order)}"
        f"🕒 {local_time(order.created_at)}\n"
        f"{icon(order.product_name)} {esc(nice_name(order.product_name))} × {len(order.items) if order.refunded else order.quantity}\n"
        f"💸 Đã trừ: {vnd(order.total - order.refunded)}\n"
        f"{partial}"
        f"💼 Số dư còn: {vnd(order.balance_after or 0)}\n\n"
        "Hàng ở tin bên dưới. Xem lại bất cứ lúc nào ở 🧾 Đơn hàng."
    )


def order_waiting(order: Order) -> str:
    if order.customer_input:
        return (f"⏳ <b>Đã nhận đơn {order.ref}</b>, đang nâng cấp\n\n"
                f"{icon(order.product_name)} {esc(nice_name(order.product_name))} · {vnd(order.total)}\n"
                f"👤 Cho: <b>{esc(order.customer_input)}</b>\n\n{BY_HAND} Không cần bấm mua lại.")
    return (
        f"⏳ <b>Đã nhận đơn {order.ref}</b>, đang lấy hàng…\n\n"
        f"{icon(order.product_name)} {esc(nice_name(order.product_name))} × {order.quantity} · {vnd(order.total)}\n\n"
        "Thường chỉ vài giây; nguồn chậm thì 1–2 phút. Hàng về bot gửi ngay, không cần bấm mua lại."
    )


ORDER_SLOW_TOAST = ("Đơn đang chậm do hệ thống gặp sự cố. Shop đang kiểm tra, sẽ giao hàng hoặc hoàn tiền. "
                    "Bạn không cần mua lại.")


def order_slow(order: Order) -> str:
    """Đơn chưa rõ nguồn đã giao chưa: báo khách để khỏi mua thêm lần nữa trong lúc chờ shop."""
    return (
        f"⏳ <b>Đơn {order.ref} đang chậm</b> do hệ thống gặp sự cố\n\n"
        f"{icon(order.product_name)} {esc(nice_name(order.product_name))} × {order.quantity} · đã trả {vnd(order.total)}\n\n"
        "Tiền của bạn vẫn an toàn. Shop đang kiểm tra, sẽ giao hàng hoặc hoàn tiền vào ví. Bạn không cần mua lại."
    )


def order_waiting_funds(order: Order) -> str:
    return (
        f"⏳ <b>Đã nhận đơn {order.ref}</b>, shop đang nhập hàng\n\n"
        f"{icon(order.product_name)} {esc(nice_name(order.product_name))} × {order.quantity} · đã trả {vnd(order.total)}\n\n"
        "Bạn đợi shop một chút nhé: nhập hàng xong là bot gửi ngay vào đây, không cần bấm mua lại. "
        "Không muốn chờ thì bấm ↩️ Huỷ đơn, tiền về lại ví."
    )


def order_failed(order: Order) -> str:
    if order.note == "khách huỷ khi chờ nhập hàng":
        why = "Đã huỷ đơn theo yêu cầu. Tiền dùng mua món khác được, hoặc bấm ☎️ Hỗ trợ nếu muốn hoàn về ngân hàng."
    elif order.note == "tự hoàn sau 6 giờ chờ nhập hàng":
        why = ("Xin lỗi bạn, shop chưa nhập kịp hàng nên bot tự huỷ đơn sau 6 giờ. Tiền dùng mua lại / món khác được, "
               "hoặc bấm ☎️ Hỗ trợ nếu muốn hoàn về ngân hàng.")
    elif (order.note or "").startswith("FatCat 402"):
        # Ví nguồn của shop thiếu tiền — không phải hết hàng; thử lại ngay cũng hỏng tiếp.
        why = ("Shop đang nhập thêm hàng cho món này nên chưa giao được. Tiền đã nằm trong ví của bạn: "
               "dùng mua món khác, quay lại sau, hoặc bấm ☎️ Hỗ trợ nếu muốn hoàn về ngân hàng.")
    else:
        why = ("Món này đang tạm thiếu hàng, bạn thử lại sau ít phút hoặc chọn món khác. "
               "Muốn hoàn về ngân hàng thì bấm ☎️ Hỗ trợ.")
    return (
        f"❌ <b>Đơn {order.ref} chưa lấy được hàng</b>\n\n"
        f"{icon(order.product_name)} {esc(nice_name(order.product_name))} × {order.quantity}\n"
        f"↩️ Đã hoàn {vnd(order.refunded)} vào số dư.\n"
        f"💼 Số dư: {vnd(order.balance_after or 0)}\n\n{why}"
    )


def code_line(order: Order) -> str:
    """Mã đơn của shop, bấm là chép được. Mã bên nguồn không đưa cho khách."""
    return f"🔖 Mã đơn: <code>{order.ref}</code>\n"


def order_items(order: Order) -> str:
    # Hàng giữ đúng nguyên văn nguồn trả về, không thêm bớt.
    body = "\n".join(f"<code>{esc(item)}</code>" for item in order.items)
    guarantee = warranty(order.product_name)
    promise = f"🛡️ Bảo hành: {guarantee}\n" if guarantee else ""
    return f"{icon(order.product_name)} <b>{esc(nice_name(order.product_name))}</b>\n{code_line(order)}{promise}\n{body}"


_LOGIN_RE = re.compile(r"đăng nhập|log\s?in\b|\blog\b", re.I)
_USAGE_RE = re.compile(r"hướng dẫn|định dạng|bước 1|redeem|kích hoạt|mua xong|khi mua|sẽ nhận được|ấn vào|dán link|website", re.I)


def guide_button(product: Product | None) -> str | None:
    """Chữ trên nút hướng dẫn dưới tin giao hàng; mô tả món không có gì để hướng dẫn thì không hiện nút."""
    text = product.description if product else ""
    if _LOGIN_RE.search(text):
        return "📖 Cách đăng nhập"
    return "📖 Cách sử dụng" if _USAGE_RE.search(text) else None


def order_guide(order: Order, product: Product) -> str:
    text = product.description.strip()
    if len(text) > 3000:  # giới hạn tin Telegram 4096 ký tự, chừa chỗ cho ký tự được mã hoá
        text = text[:3000].rstrip() + "…"
    return (f"{guide_button(product)} · đơn {order.ref}\n{icon(order.product_name)} <b>{esc(nice_name(order.product_name))}</b>\n\n"
            f"{esc(text)}\n\nChưa vào được thì bấm ☎️ Hỗ trợ, gửi kèm mã đơn.")


# ---------- mua hộ khách (PLAN-295), chỉ admin ----------

FOR_CUSTOMER_MAX = 80
FOR_CUSTOMER_NONAME = "Khách lẻ"


def for_customer_button(order: Order) -> str:
    if not order.for_customer:
        return "🤝 Mua hộ khách"
    name = order.for_customer
    return f"🤝 Khách: {name[:24].rstrip() + '…' if len(name) > 25 else name}"


def ask_for_customer(order: Order) -> str:
    return (f"🤝 <b>Đơn {order.ref} mua hộ ai?</b>\n\nGõ tên hoặc số Zalo của khách, ví dụ <code>Lan 0909123456</code>. "
            "Gõ /huy để thôi.")


def for_customer_saved(order: Order) -> str:
    tail = ("📋 Tin bên dưới để gửi khách: bấm vào là chép cả tin." if order.items
            else "Đơn chưa có hàng. Hàng về, bấm nút này ở tin giao hàng để lấy tin gửi khách.")
    return (f"🤝 Đơn <b>{order.ref}</b> mua hộ <b>{esc(order.for_customer)}</b>, đã tính là đơn của khách.\n{tail}")


def for_customer_orders(order: Order, count: int) -> str:
    return f"🤝 <b>{esc(order.for_customer)}</b>: {count} đơn mua hộ gần nhất. Bấm để xem:"


def for_customer_dropped(order: Order) -> str:
    return f"↩️ Đơn <b>{order.ref}</b> tính lại là anh tự mua."


def for_customer_text(order: Order, product: Product | None) -> str:
    """Tin chữ thường để dán sang Zalo. Không nhắc tới bot; hàng giữ nguyên văn."""
    count = len(order.items)
    lines = [f"📦 {nice_name(order.product_name)}" + (f" × {count}" if count > 1 else ""), f"🔖 Mã đơn: {order.ref}"]
    guarantee = warranty(order.product_name)
    if guarantee:
        lines.append(f"🛡️ Bảo hành: {guarantee}")
    text = "\n".join(lines) + "\n\n" + "\n".join(order.items)
    if guide_button(product):
        text += f"\n\n📖 Cách dùng:\n{product.description.strip()}"
    return text + "\n\nCần hỗ trợ thì nhắn shop kèm mã đơn nhé."


def items_fit_inline(order: Order) -> bool:
    return (len(order_items(order)) <= INLINE_ITEMS_MAX_CHARS
            and all(len(item) <= INLINE_ITEM_MAX_CHARS for item in order.items))


def orders_list(orders: list[Order]) -> str:
    if not orders:
        return "🧾 Bạn chưa có đơn nào.\n\nMua xong, hàng và mã đơn luôn nằm ở đây để xem lại."
    return "🧾 <b>Đơn hàng gần đây</b>\n\nBấm một đơn để nhận lại hàng:"


def order_button(order: Order, mine: bool = False) -> str:
    """mine: màn của khách, tên món viết dễ đọc; màn admin giữ tên gốc."""
    state = {"shop": " · ⏳ chờ shop làm", UNPAID: " · ⏳ chờ shop làm · chưa trả",
             MADE: " · 💳 chờ thanh toán"}.get(order.status, "")
    return f"{button_icon(order.product_name)}{order.ref}{state} · {nice_name(order.product_name) if mine else order.product_name} × {order.quantity} · {vnd(order.total)}"

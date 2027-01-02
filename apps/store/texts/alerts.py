"""Tin báo cho admin: đơn mới, nạp tiền, nguồn hàng có vấn đề, gửi thông báo."""

from __future__ import annotations

from datetime import datetime

from store.db import ICT, Order, Product, Topup, User
from store.suppliers import FATCAT
from store.suppliers import label as supplier_label
from store.texts.common import ctv_tag, esc, local_time, user_link, vnd


def admin_new_user(user: User, total: int, source: str | None = None) -> str:
    """Tin admin khi có khách lần đầu nhắn bot. Im lặng, cùng kiểu bot hoàn tiền."""
    when = datetime.now(ICT).strftime("%H:%M · %d/%m")
    lines = [
        f"🆕 <b>Người dùng mới</b> · {esc(user.label)}",
        "",
        f"👥 Tổng: <b>{total}</b> người dùng",
    ]
    if source:
        lines.append(f"📍 Nguồn: <b>{esc(source)}</b>")
    lines.append(f"🕓 {when}")
    lines.append(f"<blockquote expandable>User <code>{user.user_id}</code></blockquote>")
    return "\n".join(lines)


def admin_topup(topup: Topup, user: User | None, auto: bool, product_name: str | None = None) -> str:
    who = esc(user.label) if user else str(topup.user_id)
    hint = "\nSePay sẽ tự cộng khi tiền vào; chỉ bấm khi đã tự kiểm tra." if auto else ""
    purpose = (f"Để mua: {esc(product_name)} × {topup.intent_quantity} (bấm ✅ là bot tự mua + giao hàng)\n"
               if product_name else "")
    return (
        f"💳 <b>Yêu cầu nạp #{topup.id}</b>\n\n"
        f"Khách: {who} (<code>{topup.user_id}</code>){ctv_tag(user.ctv_bps) if user else ''}\n"
        f"Số tiền: <b>{vnd(topup.amount)}</b>\n"
        f"{purpose}"
        f"Nội dung: <code>{topup.code}</code>\n"
        f"Lúc: {local_time(topup.created_at)}{hint}"
    )


def admin_topup_button(topup: Topup) -> str:
    return f"#{topup.id} · {vnd(topup.amount)} · {topup.code}"


def admin_sale(order: Order, user: User | None, cost: int | None = None, balance: int | None = None,
               waiting: tuple[int, int] = (0, 0), source: str = "FatCat", reserve: bool = False) -> str:
    """Tin báo admin mỗi đơn đã giao. Hàng FatCat: kèm vốn đã trừ ví FatCat, lãi, và số cần nạp —
    nạp lại đúng vốn đơn này (lãi nằm ở tài khoản ngân hàng, không qua FatCat); có đơn chờ ví thì nạp phần thiếu."""
    who = esc(user.label) if user else str(order.user_id)
    via = " qua API" if order.source == "api" else ""
    code = f" · {order.ref}" + (f" · mã nguồn {esc(order.upstream_order_id)}" if order.upstream_order_id else "")
    who += ctv_tag(order.ctv_bps)
    via += f" · 🎟 {order.coupon} −{vnd(order.coupon_off)}" if order.coupon else ""
    head = f"🛒 {who} mua {esc(order.product_name)} × {order.quantity} · {vnd(order.total)}{via}{code}"
    if not cost:
        return head
    paid = order.total - order.refunded
    if reserve:  # PLAN-267: ví nguồn đã trừ từ lúc mua dự trữ, không có gì để nạp lại cho đơn này
        return f"{head}\n🧺 Giao từ hàng dự trữ · vốn {vnd(cost)} · lãi <b>{vnd(paid - cost)}</b>"
    lines = [f"🐱 Vốn {source} đã trừ: {vnd(cost)} · lãi <b>{vnd(paid - cost)}</b> (về tài khoản ngân hàng)"]
    count, need = waiting
    if count and balance is not None and need > balance:
        lines.append(f"💳 <b>Cần nạp {source}: {vnd(need - balance)}</b> — {count} đơn đang chờ ví")
    else:
        lines.append(f"💳 Nạp lại {source}: <b>{vnd(cost)}</b> (đúng vốn đơn này)")
    if balance is not None:
        lines[-1] += f" · ví còn {vnd(balance)}"
    return head + "\n" + "\n".join(lines)


def topup_outcome(topup: Topup, *, balance_after_credit: int | None = None,
                   balance_now: int | None = None, product_name: str | None = None,
                   product_total: int | None = None, buy_note: str | None = None) -> str:
    """Kết quả một mã nạp, ghi vào tin «Yêu cầu nạp» của admin khi mã đã xong.

    Khi đã cộng tiền, ghi cả ví trước, số vừa vào và ví sau. Có món định mua thì ghi giá món
    và ví còn sau khi bot tự mua — số vừa chuyển có thể nhỏ hơn giá vì ví đã có sẵn tiền.
    """
    by = topup.resolved_by or ""
    if topup.status == "paid":
        who = "SePay tự cộng" if by == "sepay" else "Admin xác nhận"
        credited = topup.credited or 0
        lines = [f"✅ <b>Đã cộng {vnd(credited)}</b> · {who}"]
        if balance_after_credit is not None:
            lines.append(f"Ví trước khi cộng: {vnd(balance_after_credit - credited)}")
            lines.append(f"Ví sau khi cộng: {vnd(balance_after_credit)}")
        if product_name:
            price = f" · giá {vnd(product_total)}" if product_total is not None else ""
            lines.append(f"Món định mua: {esc(product_name)} × {topup.intent_quantity}{price}")
            if balance_now is not None:
                if buy_note == "Mua thành công!":
                    lines.append(f"Bot đã mua · ví còn {vnd(balance_now)}")
                elif buy_note:
                    lines.append(f"{esc(buy_note)} · ví còn {vnd(balance_now)}")
                else:
                    lines.append(f"Ví còn {vnd(balance_now)}")
        return "\n".join(lines)
    if topup.status == "cancelled":
        if by == "user":
            return "❌ <b>Khách tự huỷ</b> · lỡ tiền vẫn về thì bot vẫn cộng vào ví (không tự mua)"
        if by == "expired":
            return "⌛ <b>Hết hạn</b> · lỡ tiền vẫn về thì bot vẫn cộng vào ví (không tự mua)"
        return "❌ <b>Admin đã huỷ</b>"
    return "⏳ Đang chờ"


def admin_after_credit_failed(topup: Topup) -> str:
    want = f" để mua món #{topup.intent_product_id} × {topup.intent_quantity}" if topup.intent_product_id else ""
    return (f"⚠️ SePay đã cộng {vnd(topup.credited or topup.amount)} (nạp #{topup.id}{want}) cho khách "
            f"<code>{topup.user_id}</code> nhưng bước báo khách / tự mua bị lỗi. Tiền đang trong ví khách — "
            "nhắn khách bấm mua lại, xem log store-api.")


def admin_delivery_failed(order: Order) -> str:
    return (f"⚠️ Gửi hàng đơn {order.ref} ({esc(order.product_name)}) cho khách <code>{order.user_id}</code> lỗi "
            "2 lần (Telegram). Đơn đã xong, khách lấy lại ở 🧾 Đơn hàng → bấm đơn.")


def admin_sold_out(product: Product) -> str:
    return f"⚠️ <b>{esc(product.name)}</b> vừa hết hàng."


def admin_sepay_full(limit: int, back: str) -> str:
    return (f"⏸ <b>SePay đã đủ {limit} giao dịch kỳ này</b>\nTừ giờ bot không tự cộng tiền: anh xem app ngân hàng rồi bấm "
            f"✅ ở tin «Yêu cầu nạp». Tự cộng lại từ {back}.")


def admin_sepay_manual(topup, amount: int, content: str) -> str:
    if topup is None:
        match = "Không khớp mã nạp nào đang chờ (nếu anh đã bấm ✅ cho khoản này thì bỏ qua)."
    elif topup.status == "paid":
        match = f"Mã nạp #{topup.id} đã cộng tiền rồi, đừng cộng lại trước khi xem sao kê."
    elif topup.amount != amount:
        match = f"Khớp mã nạp #{topup.id} nhưng mã đó là {vnd(topup.amount)}, lệch tiền. Anh cộng tay đúng số."
    else:
        match = f"Khớp mã nạp #{topup.id}. Đúng thì bấm ✅."
    return (f"💳 <b>Tiền vào {vnd(amount)}</b> · hết hạn mức SePay, chưa tự cộng\n{match}\n"
            f"Nội dung: <code>{esc(content)}</code>")


def admin_unmatched_transfer(amount: int, content: str) -> str:
    return f"❓ Tiền vào {vnd(amount)} không khớp mã nạp nào.\nNội dung: <code>{esc(content)}</code>"


def admin_name_amount_mismatch(topup, amount: int, content: str) -> str:
    return (f"❓ Tiền vào {vnd(amount)} trùng tên mã nạp #{topup.id} (khách <code>{topup.user_id}</code>) nhưng mã đó là "
            f"{vnd(topup.amount)}. Bot không tự cộng — anh xem sao kê, đúng khách thì cộng tay.\n"
            f"Nội dung: <code>{esc(content)}</code>")


def admin_unreadable_transfer(raw, content: str) -> str:
    return ("❓ SePay báo tiền vào nhưng số tiền không đọc được: "
            f"<code>{esc(str(raw)[:60])}</code>. Bot không tự cộng — anh xem sao kê rồi cộng tay.\n"
            f"Nội dung: <code>{esc(content)}</code>")


def admin_upstream_rejected(order: Order, status_code: int | None, message: str, supplier: str = FATCAT) -> str:
    hint = ""
    if supplier != FATCAT:
        if status_code in (401, 403):
            hint = f"\n\n👉 Khoá {supplier_label(supplier)} sai hoặc bị tắt: kiểm tra .env."
    elif status_code == 402:
        hint = "\n\n👉 Ví FatCat không đủ tiền: nạp thêm ở bot FatCat."
    elif status_code == 401:
        hint = "\n\n👉 Khóa FatCat sai hoặc bị tắt: kiểm tra FATCAT_API_KEY."
    return (
        f"⚠️ {supplier_label(supplier)} từ chối đơn {order.ref} ({status_code}): {esc(message)}\n"
        f"📦 {esc(order.product_name)} × {order.quantity} · đã hoàn {vnd(order.refunded)} cho khách.{hint}"
    )


def admin_low_funds(balance: int, products: list[Product]) -> str:
    names = "\n".join(f"• {esc(p.name)} (vốn {vnd(p.cost or 0)})" for p in products)
    return (
        f"🐱 <b>Ví FatCat còn {vnd(balance)}</b> — không đủ nhập {len(products)} món:\n"
        f"{names}\n\nKhách vẫn đặt được; đơn sẽ chờ tới khi anh nạp. 👉 Nạp thêm ở bot FatCat.\n"
        "ⓘ Không cần đóng shop: đóng thì khách mới vào không mua được."
    )


def admin_waiting_funds(order: Order, user: User | None, balance: int | None, count: int, need: int,
                        source: str = "FatCat") -> str:
    who = (esc(user.label) if user else f"khách {order.user_id}") + ctv_tag(order.ctv_bps)
    place = "bot FatCat" if source == "FatCat" else source
    funds = vnd(balance) if balance is not None else "?"
    short = max(need - (balance or 0), 0)
    return (
        f"🔔 <b>Khách đã trả, chờ anh nạp ví {source}</b>\n\n"
        f"🧾 Đơn {order.ref} · {who}\n📦 {esc(order.product_name)} × {order.quantity} · {vnd(order.total)}\n\n"
        f"🐱 Ví {source}: {funds} · {count} đơn đang chờ cần {vnd(need)}"
        + (f" → <b>cần nạp {vnd(short)}</b>" if short else "")
        + f"\n👉 Nạp ở {place}; nạp xong khoảng 30 giây là bot tự lấy hàng và gửi khách."
    )


def admin_waiting_expired(order: Order, source: str = "FatCat") -> str:
    return (f"↩️ Đơn {order.ref} ({esc(order.product_name)} × {order.quantity}) chờ nạp ví {source} quá 6 giờ → "
            f"bot đã tự hoàn {vnd(order.refunded)} vào ví khách <code>{order.user_id}</code>.")


def admin_waiting_cancelled(order: Order, user: User) -> str:
    return f"↩️ {esc(user.label)} huỷ đơn {order.ref} ({esc(order.product_name)}) khi chờ nạp ví, đã hoàn {vnd(order.refunded)}."


def admin_upstream_stuck(order: Order) -> str:
    return (
        f"⏳ Đơn {order.ref} ({esc(order.product_name)} × {order.quantity}) chờ FatCat đã lâu.\n"
        "Bot vẫn gọi lại cùng mã đơn (không bị trừ tiền hai lần). Nếu kéo dài, nhắn hỗ trợ FatCat."
    )


# ---------- nguồn thêm (PLAN-230) ----------

def admin_extra_stuck(order: Order, who: str) -> str:
    return (f"⏳ Đơn {order.ref} ({esc(order.product_name)} × {order.quantity}) chờ {who} đã lâu.\n"
            "Bot chưa gửi lệnh mua nên chưa mất tiền nguồn; thường do không đọc được ví hoặc nguồn mất kết nối. "
            "Bot vẫn thử tiếp.")


def _call_facts(call: dict) -> str:
    before, after = call.get("before"), call.get("after")
    if before is None:
        return "Ví nguồn lúc gửi lệnh: chưa đọc được."
    if after is None:
        return f"Ví trước khi mua: {vnd(before)} · sau khi mua: chưa đọc được."
    moved = (f"<b>đã trừ {vnd(before - after)}</b>" if after < before
             else "<b>chưa trừ tiền</b>" if after == before else "ví tăng trong lúc mua")
    found = " · ".join(f"<code>#{esc(code)}</code> −{vnd(amount)}" for code, amount in call.get("orders") or [])
    return (f"Ví trước khi mua: {vnd(before)} · sau: {vnd(after)} → {moved}\n"
            + (f"Đơn mới bên nguồn: {found}" if found else "Lịch sử ví nguồn: không có đơn mới."))


def admin_working_late(order: Order, who: str) -> str:
    given = f"👤 Khách đưa: <code>{esc(order.customer_input)}</code>\n" if order.customer_input else ""
    return (f"⏰ <b>Đơn {order.ref}: {who} nhận đã hơn 24 giờ mà chưa làm xong</b>\n\n"
            f"📦 {esc(order.product_name)} · khách đã trả {vnd(order.total)}\n{given}"
            f"🔖 Mã đơn bên {who}: <code>{esc(order.upstream_order_id or '-')}</code>\n\n"
            f"{who} đã trừ tiền ví shop. Anh nhắn {who} kèm mã đơn để giục. Bot vẫn tự hỏi tiếp, xong là giao khách.\n"
            f"Muốn hoàn tiền khách thì đòi lại tiền bên {who} trước.")


def admin_unclear(order: Order, call: dict, who: str) -> str:
    return (
        f"❓ <b>Đơn {order.ref}: chưa rõ {who} đã giao chưa</b>\n\n"
        f"📦 {esc(order.product_name)} × {order.quantity} · khách đã trả {vnd(order.total)}\n"
        f"{_call_facts(call)}\n"
        f"Lý do dừng: {esc(call.get('message') or 'không rõ')}"
        + (f" (mã {call['status']})" if call.get("status") else "")
        + f"\n\nAnh mở lịch sử đơn trên {who} để xem:\n"
        "• Có đơn → bấm 📦, dán hàng vào, bot giao cho khách.\n"
        "• Không có đơn → bấm 🔁 mua lại, hoặc ↩️ hoàn tiền khách.\n"
        "Bot không tự mua lại đơn này để khỏi mất tiền hai lần."
    )


def ask_supply(order: Order) -> str:
    return (f"📦 Gửi hàng của đơn {order.ref}: đúng <b>{order.quantity}</b> dòng, mỗi dòng một món "
            "(dán vào đây hoặc gửi file .txt). Đủ số là bot giao cho khách ngay.\nGõ /huy để thôi.")


def admin_rebuy_confirm(order: Order, call: dict) -> str:
    return (f"🔁 <b>Mua lại đơn {order.ref}?</b>\n\n{_call_facts(call)}\n\n"
            "Nếu lệnh trước đã tới nguồn thì lần này sẽ mất tiền thêm một lần nữa. Chỉ bấm khi anh đã xem lịch sử đơn "
            "bên nguồn và không thấy đơn này.")


def admin_supplier_refund_confirm(order: Order, call: dict | None) -> str:
    facts = _call_facts(call) if call is not None else "Bot chưa gửi lệnh mua cho đơn này."
    return (f"↩️ <b>Hoàn {vnd(order.total)} vào ví khách, đơn {order.ref}?</b>\n\n{facts}\n\n"
            "Hoàn rồi thì khách không nhận hàng của đơn này nữa.")


def admin_callback_request(user: User, product: Product | None = None) -> str:
    return (f"🆘 {user_link(user)} (<code>{user.user_id}</code>) nhờ admin nhắn tin "
            + (f"để mua <b>{esc(product.name)}</b> ({vnd(product.price)}).\n" if product else "hỗ trợ.\n") +
            f"Số dư khách: {vnd(user.balance)}. Bấm tên để mở chat.")


def admin_broadcast_done(name: str, sent: int, blocked: int, what: str = "hàng mới") -> str:
    tail = f", {blocked} khách đã chặn bot" if blocked else ""
    return f"📣 Đã báo {what} <b>{esc(name)}</b> cho {sent} khách{tail}."


NOTICE_MAX = 1000


def admin_notice(text: str, channel_url: str | None) -> str:
    """Tin gửi khách: lời admin, rồi link kênh để Telegram hiện thẻ kênh."""
    lines = ["<b>Thông báo từ Admin:</b>", esc(text).strip()]
    if channel_url:
        lines += ["", "Kênh thông báo:", esc(channel_url)]
    return "\n".join(lines)


def ask_admin_notice() -> str:
    return (
        "📢 <b>Thông báo cho khách</b>\n\n"
        "Gõ nội dung. Bot gửi đúng chữ đó cho mọi khách đang bật nhận tin, "
        f"tối đa {NOTICE_MAX} ký tự.\nGõ /huy để thôi."
    )


def admin_notice_confirm(body: str, channel_url: str | None, recipients: int) -> str:
    return admin_notice(body, channel_url) + f"\n\nGửi cho <b>{recipients}</b> khách?"


def admin_notice_done(sent: int, blocked: int) -> str:
    tail = f", {blocked} khách đã chặn bot" if blocked else ""
    return f"📢 Đã gửi thông báo cho {sent} khách{tail}."

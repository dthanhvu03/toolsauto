"""Câu chữ bot bán hàng. Mọi chuỗi do người dùng/admin nhập đều đi qua esc() trước khi vào HTML."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import datetime

from store_bot.db import ICT, ApiKey, Order, Product, StoreError, Topup, User
from store_bot.pricing import Markup, PriceRow, Projection

BOT_COMMANDS = [
    ("start", "🚀 Khởi động bot"),
    ("menu", "📍 Mở menu chính"),
    ("support", "☎️ Liên hệ hỗ trợ"),
    ("supportadmin", "🆘 Nhờ admin nhắn cho tôi (1 lần/ngày)"),
    ("huy", "Huỷ thao tác đang làm"),
]

# Bàn phím cố định dưới ô chat: khách không rành công nghệ chỉ cần bấm, không phải gõ lệnh.
MENU_SHOP = "🛒 Mua sản phẩm"
MENU_PROFILE = "👤 Hồ sơ"
MENU_ORDERS = "📦 Đơn hàng của tôi"
MENU_WALLET = "🎁 Ví"
MENU_SUPPORT = "☎️ Hỗ trợ"
MENU_ADMIN = "⚙️ Quản lý shop"
MENU_PLACEHOLDER = "📍 Vui lòng chọn menu:"
ADMIN_COMMANDS = BOT_COMMANDS + [("admin", "Quản lý shop")]

# Tin quá dài thì gửi hàng dạng file .txt (giới hạn tin Telegram 4096 ký tự).
INLINE_ITEMS_MAX_CHARS = 3500


# ---------- icon theo hãng ----------
# Tên sản phẩm chứa từ khoá → emoji thường (luôn hiện). Logo thật của hãng là emoji tuỳ chỉnh: admin gắn ở
# ⚙️ Quản lý shop → 🎨 Logo hãng (tài khoản tạo bot phải có Telegram Premium), lưu state `icon:<hãng>`,
# bot nạp vào CUSTOM_ICONS. Kênh và tin gửi hàng loạt luôn dùng emoji thường (Telegram không cho logo ở kênh).

@dataclass(frozen=True)
class Brand:
    key: str
    label: str
    keywords: tuple[str, ...]
    emoji: str


BRANDS = (
    Brand("chatgpt", "ChatGPT", ("chatgpt", "chat gpt", "openai", "gpt"), "🤖"),
    Brand("gemini", "Gemini", ("gemini",), "✨"),
    Brand("capcut", "CapCut", ("capcut",), "🎬"),
    Brand("canva", "Canva", ("canva",), "🎨"),
    Brand("office", "Microsoft 365", ("office", "microsoft", "copilot"), "💼"),
    Brand("duolingo", "Duolingo", ("duolingo",), "🦉"),
    Brand("muse", "Muse AI", ("muse",), "🧠"),
    Brand("claude", "Claude", ("claude",), "🔶"),
    Brand("grok", "Grok", ("grok",), "⚡"),
    Brand("perplexity", "Perplexity", ("perplexity",), "🔎"),
    Brand("cursor", "Cursor", ("cursor",), "💻"),
    Brand("youtube", "YouTube", ("youtube",), "▶️"),
    Brand("netflix", "Netflix", ("netflix",), "🍿"),
    Brand("spotify", "Spotify", ("spotify",), "🎧"),
    Brand("adobe", "Adobe", ("adobe", "photoshop"), "🅰️"),
    Brand("google", "Google One", ("google one", "google drive"), "☁️"),
)
DEFAULT_ICON = "📦"
CUSTOM_ICONS: dict[str, str] = {}  # key hãng → custom_emoji_id
CUSTOM_EMOJI_RE = re.compile(r'<tg-emoji emoji-id="\d+">(.*?)</tg-emoji>')


def brand_of(name: str) -> Brand | None:
    lowered = name.lower()
    return next((b for b in BRANDS if any(k in lowered for k in b.keywords)), None)


def icon_id(name: str) -> str | None:
    """custom_emoji_id logo hãng cho nút bấm (None = chưa gắn logo)."""
    brand = brand_of(name)
    return CUSTOM_ICONS.get(brand.key) if brand else None


def icon(name: str, rich: bool = True) -> str:
    """Icon đặt trước tên sản phẩm trong tin HTML. rich=False: chỉ emoji thường (kênh, gửi hàng loạt)."""
    brand = brand_of(name)
    if brand is None:
        return DEFAULT_ICON
    custom = CUSTOM_ICONS.get(brand.key) if rich else None
    return f'<tg-emoji emoji-id="{custom}">{brand.emoji}</tg-emoji>' if custom else brand.emoji


def button_icon(name: str) -> str:
    """Tiền tố chữ trên nút: nút có logo thật (icon_custom_emoji_id) thì không lặp emoji."""
    return "" if icon_id(name) else icon(name, rich=False) + " "


def esc(text: object) -> str:
    return html.escape(str(text if text is not None else ""), quote=False)


def vnd(amount: int) -> str:
    return f"{amount:,}".replace(",", ".") + "đ"


def percent(bps: int) -> str:
    value = bps / 100
    return (f"{value:.2f}".rstrip("0").rstrip(".")) + "%"


def local_time(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone(ICT).strftime("%H:%M %d/%m/%Y")
    except ValueError:
        return iso


_AMOUNT_RE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*(k|nghìn|nghin|tr|triệu|trieu|m)?$")


def parse_amount(text: str) -> int | None:
    """100000 · 100.000 · 100k · 1tr · 1.5tr → số đồng. Sai định dạng trả None."""
    raw = (text or "").strip().lower().replace(" ", "").removesuffix("đ").removesuffix("vnd")
    match = _AMOUNT_RE.match(raw)
    if not match:
        return None
    number, unit = match.groups()
    if unit is None:
        digits = number.replace(".", "").replace(",", "")
        return int(digits) if digits.isdigit() else None
    value = float(number.replace(",", "."))
    multiplier = 1_000 if unit in {"k", "nghìn", "nghin"} else 1_000_000
    return int(round(value * multiplier))


def error_text(exc: StoreError) -> str:
    info = exc.info
    return {
        "product_not_found": "Sản phẩm không còn tồn tại.",
        "product_inactive": "Sản phẩm đang tạm ngừng bán.",
        "product_blocked": "Sản phẩm này không mở cho khóa của bạn.",
        "out_of_stock": f"Không đủ hàng: chỉ còn {info.get('available', 0)}.",
        "shop_closed": "Shop đang tạm nghỉ, chưa nhận đơn. Thử lại khi shop mở cửa.",
        "vendor_reserved": "Shop đang xử lý một đơn thanh toán. Vui lòng thử lại sau; ví chưa bị trừ.",
        "insufficient_balance": (
            f"Số dư không đủ: cần {vnd(info.get('need', 0))}, bạn có {vnd(info.get('balance', 0))}."
        ),
        "bad_quantity": "Số lượng không hợp lệ.",
        "bad_price": "Giá phải lớn hơn 0.",
        "bad_amount": "Số tiền không hợp lệ.",
        "user_not_found": "Không tìm thấy người này. Họ cần bấm /start bot trước.",
        "topup_not_found": "Không tìm thấy yêu cầu nạp.",
    }.get(exc.code, f"Lỗi: {exc.code}")


# ---------- khách ----------

def home(shop_name: str, user: User, closed: str | None = None) -> str:
    banner = f"{closed}\n\n" if closed else ""
    return (
        f"🏪 <b>{esc(shop_name)}</b>\n\n{banner}"
        f"Xin chào {esc(user.first_name or user.label)}!\n"
        f"💼 Số dư: <b>{vnd(user.balance)}</b>\n\n"
        "Chọn 🛒 Mua hàng để xem sản phẩm. Không cần nạp trước: chọn món, quét QR là bot gửi hàng ngay."
    )


WAKE_BUTTON = "🔔 Báo tôi khi shop mở"
WAKE_SAVED = "Đã ghi! Shop mở lại là bot nhắn bạn ngay 🔔"
WAKE_OPEN = "🟢 <b>Shop đã mở lại!</b>\nBạn đặt mua được rồi: chọn món → quét QR → bot gửi hàng ngay."


def shop_closed(status) -> str:
    """Câu báo khách khi shop đang nghỉ (status: hours.Status đang đóng)."""
    when = f"mở lại lúc <b>{status.reopen}</b>" if status.reopen else "sẽ mở lại sớm"
    return (f"🌙 <b>Shop đang tạm nghỉ</b>, {when}. Bạn vẫn xem món và nạp ví được; "
            "đặt mua khi shop mở lại nhé.")


def shop_list(products: list[Product], closed: str | None = None) -> str:
    if not products:
        return "🛒 Shop chưa có sản phẩm nào đang bán."
    banner = f"{closed}\n\n" if closed else ""
    return (f"🛒 <b>Sản phẩm</b>\n\n{banner}Không cần nạp trước: chọn món → quét QR → bot gửi hàng ngay.\n\n"
            "Chọn một sản phẩm để xem và mua:")


# Ký hiệu bảo hành trong tên món FatCat → câu khách đọc hiểu. Không khớp ký hiệu nào thì không hiện dòng bảo hành.
_WARRANTY_RULES = (
    (re.compile(r"\bKBH\b|\(NW\)|không bảo hành", re.I), lambda m: "không có"),
    (re.compile(r"\bBHF\b|\(FW\)", re.I), lambda m: "suốt thời hạn gói (điều kiện xem mô tả)"),
    (re.compile(r"\bBH\s*(\d+)\s*D\b", re.I), lambda m: f"{m.group(1)} ngày"),
    (re.compile(r"\bBH\s*(\d+)\s*p\b", re.I), lambda m: f"chỉ {m.group(1)} phút sau khi nhận"),
    (re.compile(r"dùng trong\s*(\d+)\s*p", re.I),
     lambda m: f"chỉ khi dùng ngay trong {m.group(1)} phút sau khi nhận"),
)


def warranty(name: str) -> str | None:
    for pattern, text in _WARRANTY_RULES:
        found = pattern.search(name or "")
        if found:
            return text(found)
    return None


def product_button(product: Product, restocking: bool = False) -> str:
    stock = f"còn {product.stock}" if product.stock else "hết hàng"
    if restocking:
        stock += " · ⏳ giao sau ít phút"
    return f"{button_icon(product.name)}{product.name} · {vnd(product.price)} · {stock}"


# FatCat gắn cuối thẻ món. Không ghi vào mô tả trong kho: lần đồng bộ sau ghi đè cột description.
BUY_NOTE = "⚠️ Lưu ý: Đọc kĩ mô tả, chỉ mua khi bạn thật sự hiểu cách cài (có thể nhờ AI hướng dẫn)."


def buy_note(description: str) -> str:
    if "đọc kĩ mô tả" in (description or "").casefold():
        return ""
    return BUY_NOTE


def product_detail(product: Product, balance: int, restocking: bool = False, closed: str | None = None) -> str:
    lines = [f"{icon(product.name)} <b>{esc(product.name)}</b>"]
    if product.description:
        lines += ["", esc(product.description)]
    lines += ["", f"💰 Giá: <b>{vnd(product.price)}</b>"]
    guarantee = warranty(product.name)
    if guarantee:
        lines.append(f"🛡️ Bảo hành: <b>{guarantee}</b>")
    lines.append(f"🗄️ Còn: <b>{product.stock}</b>")
    lines.append(f"💼 Số dư của bạn: {vnd(balance)}")
    if closed:
        lines += ["", closed]
    elif restocking:
        lines += ["", RESTOCKING_NOTE]
    if not closed:
        if not product.stock:
            lines += ["", "Hiện đã hết hàng. Theo dõi kênh để biết khi có hàng mới."]
        else:
            lines += ["", "Bấm số lượng bên dưới hoặc gõ số lượng muốn mua:"]
    note = buy_note(product.description)
    if note:
        lines += ["", note]
    return "\n".join(lines)


RESTOCKING_NOTE = ("⏳ Shop đang nhập thêm hàng món này. Bạn vẫn đặt bình thường: bot giữ đơn và gửi hàng ngay khi "
                   "shop nhập xong (thường ít phút). Không muốn chờ thì bấm huỷ đơn, tiền về lại ví.")


def confirm_buy(product: Product, quantity: int, balance: int, restocking: bool = False) -> str:
    total = product.price * quantity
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
        f"{icon(product.name)} {esc(product.name)}\n"
        f"Số lượng: <b>{quantity}</b> × {vnd(product.price)}\n"
        f"Tổng: <b>{vnd(total)}</b>\n"
        f"{guarantee_line}\n{tail}"
        + (f"\n\n{RESTOCKING_NOTE}" if restocking else "")
        + (f"\n\n{note}" if (note := buy_note(product.description)) else "")
    )


def ask_quantity(product: Product, max_quantity: int) -> str:
    return (f"✍️ Gõ số lượng muốn mua <b>{esc(product.name)}</b> "
            f"(1–{min(product.stock, max_quantity)}). Gõ /huy để thôi.")


def order_done(order: Order) -> str:
    head = "♻️ Đơn này đã mua trước đó" if order.replayed else "✅ <b>Mua thành công</b>"
    partial = ""
    if order.refunded:
        partial = (f"⚠️ Nguồn chỉ giao {len(order.items)}/{order.quantity} món, "
                   f"đã hoàn {vnd(order.refunded)} cho phần thiếu.\n")
    return (
        f"{head}\n\n"
        f"🧾 Đơn #{order.id} · {local_time(order.created_at)}\n"
        f"{code_line(order)}"
        f"{icon(order.product_name)} {esc(order.product_name)} × {len(order.items) if order.refunded else order.quantity}\n"
        f"💸 Đã trừ: {vnd(order.total - order.refunded)}\n"
        f"{partial}"
        f"💼 Số dư còn: {vnd(order.balance_after or 0)}\n\n"
        "Hàng ở tin bên dưới. Xem lại bất cứ lúc nào ở 🧾 Đơn hàng."
    )


def order_waiting(order: Order) -> str:
    return (
        f"⏳ <b>Đã nhận đơn #{order.id}</b>, đang lấy hàng…\n\n"
        f"{icon(order.product_name)} {esc(order.product_name)} × {order.quantity} · {vnd(order.total)}\n\n"
        "Thường chỉ vài giây; nguồn chậm thì 1–2 phút. Hàng về bot gửi ngay, không cần bấm mua lại."
    )


def order_waiting_funds(order: Order) -> str:
    return (
        f"⏳ <b>Đã nhận đơn #{order.id}</b>, shop đang nhập hàng\n\n"
        f"{icon(order.product_name)} {esc(order.product_name)} × {order.quantity} · đã trả {vnd(order.total)}\n\n"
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
        f"❌ <b>Đơn #{order.id} chưa lấy được hàng</b>\n\n"
        f"{icon(order.product_name)} {esc(order.product_name)} × {order.quantity}\n"
        f"↩️ Đã hoàn {vnd(order.refunded)} vào số dư.\n"
        f"💼 Số dư: {vnd(order.balance_after or 0)}\n\n{why}"
    )


def code_line(order: Order) -> str:
    """Mã hàng = mã đơn nguồn trả về, nguyên văn; khách đưa mã này khi khiếu nại."""
    return f"🔖 Mã hàng: <code>{esc(order.upstream_order_id)}</code>\n" if order.upstream_order_id else ""


def order_items(order: Order) -> str:
    # Hàng giữ đúng nguyên văn nguồn trả về, không thêm bớt.
    body = "\n".join(f"<code>{esc(item)}</code>" for item in order.items)
    return f"{icon(order.product_name)} <b>Đơn #{order.id}</b> · {esc(order.product_name)}\n{code_line(order)}\n{body}"


def items_fit_inline(order: Order) -> bool:
    return len(order_items(order)) <= INLINE_ITEMS_MAX_CHARS


def orders_list(orders: list[Order]) -> str:
    if not orders:
        return "🧾 Bạn chưa có đơn nào."
    return "🧾 <b>Đơn hàng gần đây</b>\n\nBấm một đơn để nhận lại hàng:"


def order_button(order: Order) -> str:
    code = f" · {order.upstream_order_id}" if order.upstream_order_id else ""
    return f"{button_icon(order.product_name)}#{order.id}{code} · {order.product_name} × {order.quantity} · {vnd(order.total)}"


def account(user: User, key: ApiKey | None, api_url: str) -> str:
    lines = [
        "👤 <b>Tài khoản</b>\n",
        f"ID: <code>{user.user_id}</code>",
        f"Tên: {esc(user.label)}",
        f"💼 Số dư: <b>{vnd(user.balance)}</b>",
        f"🔔 Báo hàng mới: {'Tắt' if user.notify_off else 'Bật'}",
    ]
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


TOPUP_VALID_MIN = 5  # mã nạp tự huỷ sau bấy nhiêu phút (bot.TOPUP_EXPIRE_SEC / TOPUP_REUSE_SEC lấy từ đây)


def topup_instructions(topup: Topup, bank_name: str, account_no: str, owner: str, auto: bool,
                       product_name: str | None = None) -> str:
    if product_name:
        head = f"📱 <b>Thanh toán {vnd(topup.amount)}</b>\n📦 {esc(product_name)} × {topup.intent_quantity}"
        when = ("Tiền vào là bot tự gửi hàng trong khoảng 1 phút." if auto
                else "Shop xác nhận tiền (thường vài phút, ban đêm có thể lâu hơn) xong là bot tự gửi hàng, "
                     "không cần bấm gì thêm.")
    else:
        head = f"💳 <b>Nạp {vnd(topup.amount)}</b>"
        when = ("Tiền vào là bot tự cộng trong khoảng 1 phút." if auto
                else "Shop kiểm tra và cộng tiền (thường vài phút, ban đêm có thể lâu hơn).")
    bank_line = f"🏦 {esc(bank_name)}\n" if bank_name else ""
    return (
        "Quét mã QR bằng app ngân hàng (app tự điền sẵn mọi thứ), hoặc chuyển khoản tay:\n\n"
        f"{head}\n\n"
        f"{bank_line}"
        f"Số tài khoản: <code>{esc(account_no)}</code>\n"
        f"Chủ tài khoản: {esc(owner)}\n"
        f"Số tiền: <code>{topup.amount}</code>\n"
        f"Nội dung: <code>{topup.code}</code>\n\n"
        f"⚠️ Ghi đúng nội dung <b>{topup.code}</b>, sai nội dung bot không nhận ra được.\n"
        f"⏳ Mã có hiệu lực <b>{TOPUP_VALID_MIN} phút</b>.\n"
        f"{when}"
    )


def topup_pending_exists(topup: Topup, product_name: str | None) -> str:
    what = f"📦 {esc(product_name)} × {topup.intent_quantity}\n" if product_name else ""
    return (
        "⏳ <b>Bạn đang có 1 mã thanh toán chờ xác nhận</b>\n\n"
        f"{what}💰 {vnd(topup.amount)} · nội dung <code>{topup.code}</code>\n\n"
        "Mỗi lần chỉ dùng 1 mã: thanh toán mã này và đợi xác nhận rồi mới tạo mã khác.\n"
        "⚠️ Đã chuyển khoản rồi thì <b>đừng huỷ</b>, chỉ cần đợi shop xác nhận. "
        "Chưa chuyển và muốn đổi món / số tiền thì bấm ❌ Huỷ mã này."
    )


def topup_expired(topup: Topup, product_name: str | None) -> str:
    what = f"📦 {esc(product_name)} × {topup.intent_quantity}\n" if product_name else ""
    again = "bấm mua lại món này" if product_name else "bấm 💰 Nạp tiền"
    return (
        f"⌛ <b>Mã thanh toán đã hết hạn</b> (quá {TOPUP_VALID_MIN} phút)\n\n"
        f"{what}💰 {vnd(topup.amount)} · nội dung <code>{topup.code}</code>\n\n"
        f"Chưa chuyển khoản: {again} để lấy mã mới.\n"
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


# ---------- kênh ----------

def restock_announcement(product: Product, added: int) -> str:
    return (
        "🆕 <b>HÀNG MỚI VỀ!</b>\n\n"
        f"{icon(product.name, rich=False)} <b>{esc(product.name)}</b>\n"
        f"➕ Thêm: <b>{added}</b>\n"
        f"🗄️ Tồn kho hiện tại: <b>{product.stock}</b>\n"
        f"💰 Giá: <b>{vnd(product.price)}</b>"
    )


# ---------- admin ----------

def admin_hours(window, status) -> str:
    """Màn 🌙 Giờ nghỉ của admin. window: hours.Window | None · status: hours.Status."""
    if status.manual:
        now = "⏸ <b>Đang ĐÓNG tay</b> — khách không đặt mua được tới khi anh bấm Mở lại."
    elif status.closed:
        now = f"🌙 <b>Đang trong giờ nghỉ</b>, tự mở lại lúc {status.reopen}."
    else:
        now = "✅ <b>Đang mở bán</b>."
    hours = (f"Giờ nghỉ hằng ngày: <b>{window.label}</b> (giờ VN)" if window
             else "Chưa đặt giờ nghỉ hằng ngày.")
    return (
        f"🌙 <b>Giờ nghỉ của shop</b>\n\n{now}\n{hours}\n\n"
        "Lúc nghỉ: khách vẫn xem món và nạp ví, nhưng <b>không đặt mua / tạo QR mua</b>; API đại lý trả lỗi "
        "<code>shop_closed</code>; tạm không báo «hàng mới về». QR tạo trước giờ nghỉ mà tiền về thì bot vẫn tự mua."
    )


ASK_HOURS = ("✍️ Gõ khung giờ nghỉ hằng ngày (giờ VN), ví dụ <code>23:30-07:30</code> hoặc <code>23h-7h</code>. "
             "Gõ /huy để thôi.")


def admin_home(stats: dict[str, int], upstream_balance: int | None = None, *, shop_line: str = "",
               waiting: tuple[int, int] = (0, 0), low_funds: int = 0) -> str:
    """Trang đầu Quản lý shop: trạng thái mở cửa, số hôm nay (của khách, đã trừ khoản chi) và việc cần xử lý."""
    revenue, profit = stats["revenue_today"], stats["profit_today"]
    today = "\n".join([
        _line("Đơn", str(stats["orders_today"])),
        _line("Doanh thu", _num(revenue)),
        _line("Lãi ròng", _signed(profit) if profit < 0 else _num(profit)),
        _line("Biên", _pct(profit, revenue)),
    ])
    todo = []
    if stats["pending_topups"]:
        todo.append(f"💳 <b>{stats['pending_topups']}</b> yêu cầu nạp chờ duyệt → Khách & đại lý")
    count, need = waiting
    if count:
        short = max(need - (upstream_balance or 0), 0)
        todo.append(f"⏳ <b>{count}</b> đơn chờ ví FatCat (vốn {vnd(need)}) — "
                    + (f"<b>nạp thêm đúng {vnd(short)}</b> là đủ giao" if short else "ví đã đủ, bot đang lấy hàng"))
    if low_funds:
        todo.append(f"🐱 Ví FatCat không đủ nhập <b>{low_funds}</b> món — khách mua sẽ phải chờ")
    if stats["pending_orders"] > count:
        todo.append(f"🔄 {stats['pending_orders'] - count} đơn đang chờ FatCat giao")
    wallet = f"\n🐱 Ví FatCat: <b>{vnd(upstream_balance)}</b>" if upstream_balance is not None else ""
    return (
        "⚙️ <b>QUẢN LÝ SHOP</b>\n"
        + (f"{shop_line}\n" if shop_line else "")
        + f"\n<b>Hôm nay</b> <i>(đồng)</i>\n<pre>{today}</pre>{wallet}\n\n"
        + "<b>Cần xử lý</b>\n"
        + ("\n".join(todo) if todo else "✅ Không có việc gì đang chờ.")
    )


def admin_finance_hub(stats: dict[str, int], capital: int) -> str:
    rows = "\n".join([
        _line("Lãi ròng 7 ngày", _signed(stats["profit_7d"]) if stats["profit_7d"] < 0 else _num(stats["profit_7d"])),
        _line("Lãi ròng từ đầu", _signed(stats["profit_all"]) if stats["profit_all"] < 0 else _num(stats["profit_all"])),
        _line("Ví khách (phải trả)", _num(stats["balances"])),
        _line("Vốn FatCat đã ghi", _num(capital)),
    ])
    return ("💰 <b>TÀI CHÍNH</b>\n\n<pre>" + rows + "</pre>\n"
            "💵 <b>Dòng tiền</b>: báo cáo theo kỳ · 📊 <b>Thống kê</b>: tóm tắt nhanh · 💸 giao dịch ví khách\n"
            "➖ / 🧾 khoản chi ngoài bot (bù khách…) · 🏦 / 📒 tiền nạp ví FatCat")


def admin_goods_hub(products: list[Product], upstream_balance: int | None, synced: str | None) -> str:
    selling = [p for p in products if p.on_sale]
    out = [p for p in selling if p.stock <= 0]
    lines = [
        _line("Đang bán", f"{len(selling)} món"),
        _line("Hết hàng", f"{len(out)} món"),
        _line("Ẩn / FatCat khoá", f"{len(products) - len(selling)} món"),
    ]
    if upstream_balance is not None:
        lines.append(_line("Ví FatCat", _num(upstream_balance)))
    return ("📦 <b>HÀNG HOÁ</b>\n\n<pre>" + "\n".join(lines) + "</pre>"
            + (f"\n<i>Đồng bộ FatCat lần cuối: {local_time(synced)}</i>" if synced else ""))


def admin_customers_hub(stats: dict[str, int], sources: list[tuple[str, int]], keys: int) -> str:
    lines = [
        _line("Khách", str(stats["users"])),
        _line("Đã mua", str(stats["buyers"])),
        _line("Ví khách (phải trả)", _num(stats["balances"])),
        _line("Nạp chờ duyệt", str(stats["pending_topups"])),
        _line("Khóa API đại lý", str(keys)),
    ]
    src = f"\n📍 Khách mới 7 ngày: {' · '.join(f'{c} {n}' for c, n in sources)}" if sources else ""
    return "👥 <b>KHÁCH & ĐẠI LÝ</b>\n\n<pre>" + "\n".join(lines) + "</pre>" + src


def admin_stats(stats: dict[str, int], upstream_balance: int | None = None,
                sources: list[tuple[str, int]] | None = None) -> str:
    blocks = []
    for key, title in (("today", "Hôm nay"), ("7d", "7 ngày"), ("all", "Từ đầu")):
        refunded = stats[f"refunded_{key}"]
        blocks.append(
            f"<b>{title}</b>\n"
            f"💰 Khách nạp vào: {vnd(stats[f'topup_{key}'])}\n"
            f"🛒 Bán: {stats[f'orders_{key}']} đơn · doanh thu {vnd(stats[f'revenue_{key}'])}\n"
            f"🐱 Giá vốn FatCat: {vnd(stats[f'cost_{key}'])}\n"
            + (f"💸 Chi ngoài (bù khách…): {vnd(stats[f'expense_{key}'])}\n" if stats.get(f"expense_{key}") else "")
            + f"📈 Lãi: <b>{vnd(stats[f'profit_{key}'])}</b>"
            f"{profit_margin(stats[f'profit_{key}'], stats[f'revenue_{key}'])}"
            + (f"\n↩️ Đã hoàn khách: {vnd(refunded)}" if refunded else "")
        )
    wallet = f"\n🐱 Ví FatCat còn: {vnd(upstream_balance)}" if upstream_balance is not None else ""
    waiting = f"\n⏳ Đơn đang chờ FatCat: {stats['pending_orders']}" if stats["pending_orders"] else ""
    return (
        "📊 <b>Thống kê dòng tiền</b>\n\n"
        + "\n\n".join(blocks)
        + "\n\n"
        f"👥 Khách: {stats['users']} (đã mua: {stats['buyers']})\n"
        f"💼 Số dư khách đang giữ: {vnd(stats['balances'])}"
        + (f"\n📍 Khách mới 7 ngày theo nguồn: {' · '.join(f'{c} {n}' for c, n in sources)}" if sources else "")
        + f"{wallet}{waiting}"
    )


def profit_margin(profit: int, revenue: int) -> str:
    """« (biên 12,5%)» — lãi chia doanh thu; chưa bán gì thì bỏ trống."""
    if revenue <= 0:
        return ""
    return f" (biên {profit * 100 / revenue:.1f}%)".replace(".", ",")


CASHFLOW_PERIODS = ((1, "Hôm nay"), (7, "7 ngày"), (30, "30 ngày"), (None, "Từ đầu"))
_UNIT_TITLE = {"day": "ngày", "week": "tuần", "month": "tháng"}
_RULE = "─" * 30
_NAME_WIDTH = 15


def _num(amount: int) -> str:
    return f"{amount:,}".replace(",", ".")


def _signed(amount: int) -> str:
    return ("+" if amount >= 0 else "−") + _num(abs(amount))


def _pct(profit: int, revenue: int) -> str:
    return f"{profit * 100 / revenue:.1f}%".replace(".", ",").replace("-", "−") if revenue > 0 else "–"


def _line(label: str, value: str, width: int = 30) -> str:
    return label + value.rjust(max(width - len(label), len(value) + 1))


def _table(rows: list[list[str]]) -> str:
    """Bảng chữ đơn cách: cột đầu căn trái, còn lại căn phải."""
    widths = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    return "\n".join(
        "  ".join(cell.ljust(widths[i]) if i == 0 else cell.rjust(widths[i]) for i, cell in enumerate(r))
        for r in rows
    )


def _change(current: int, previous: int) -> str:
    if previous <= 0:
        return "mới" if current > 0 else "="
    ratio = current / previous
    if ratio >= 2:  # tăng mạnh đọc theo lần: «▲ gấp 11», «▲ gấp 2,5» thay cho «▲ 1050%»
        return f"▲ gấp {ratio:.0f}" if ratio >= 10 else f"▲ gấp {ratio:.1f}".replace(".", ",")
    delta = (ratio - 1) * 100
    if abs(delta) < 0.5:
        return "="
    return f"{'▲' if delta > 0 else '▼'} {abs(delta):.0f}%"


def _dm(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}"


def _bucket_label(unit: str, key: str) -> str:
    if unit == "month":
        return f"{key[5:7]}/{key[:4]}"
    if unit == "week":
        first, last = key.split("|")
        return f"{_dm(first)}–{_dm(last)}"
    return _dm(key)


def cashflow_period_title(days: int | None) -> str:
    return dict(CASHFLOW_PERIODS)[days]


def admin_cashflow(cf: dict, upstream_balance: int | None = None, now: str = "") -> str:
    """Báo cáo 💵 Dòng tiền & biên lãi một kỳ, trình bày kiểu báo cáo tài chính: kết quả kinh doanh, dòng tiền,
    diễn biến, sản phẩm, số dư & nghĩa vụ. Số trong bảng tính bằng đồng."""
    t, prev, title = cf["total"], cf["previous"], cashflow_period_title(cf["days"])
    span = _dm(cf["to"]) + "/" + cf["to"][:4] if cf["from"] == cf["to"] else \
        f"{_dm(cf['from'])}/{cf['from'][:4]} – {_dm(cf['to'])}/{cf['to'][:4]}"
    parts = [f"💵 <b>DÒNG TIỀN & BIÊN LÃI · {title.upper()}</b>\n<i>{span}{' · lúc ' + now if now else ''}</i>"]

    avg = t["revenue"] // t["orders"] if t["orders"] else 0
    pnl = [
        _line("Doanh thu", _num(t["revenue"])),
        _line("Giá vốn FatCat", "−" + _num(t["cost"]) if t["cost"] else "0"),
        _RULE,
        _line("Lãi gộp", _signed(t["profit"]) if t["profit"] < 0 else _num(t["profit"])),
        _line("Biên lãi gộp", _pct(t["profit"], t["revenue"])),
    ]
    if t["expense"]:
        pnl += [
            _line("Chi ngoài (bù khách…)", "−" + _num(t["expense"])),
            _RULE,
            _line("Lãi ròng", _signed(t["net"])),
            _line("Biên lãi ròng", _pct(t["net"], t["revenue"])),
        ]
    pnl += [
        _line("Số đơn", str(t["orders"])),
        _line("Trung bình / đơn", _num(avg)),
    ]
    compare = ""
    if prev is not None:
        label = "hôm qua" if cf["days"] == 1 else f"{title} trước"
        if prev["revenue"] or prev["cash_in"]:
            compare = (f"\nSo với {label}: doanh thu <b>{_change(t['revenue'], prev['revenue'])}</b> · "
                       f"lãi <b>{_change(t['net'], prev['net'])}</b> · "
                       f"tiền vào <b>{_change(t['cash_in'], prev['cash_in'])}</b>")
        else:
            compare = f"\n<i>{label.capitalize()} chưa phát sinh — chưa có số để so sánh.</i>"
    parts.append("<b>Kết quả kinh doanh</b> <i>(đồng)</i>\n<pre>" + "\n".join(pnl) + "</pre>" + compare)

    flow = [
        _line("Khách chuyển khoản", _num(t["cash_in"])),
        _line("Chi vốn FatCat", "−" + _num(t["cost"]) if t["cost"] else "0"),
    ] + ([_line("Chi ngoài (bù khách…)", "−" + _num(t["expense"]))] if t["expense"] else []) + [
        _RULE,
        _line("Dòng tiền ròng", _signed(t["cash_in"] - t["cost"] - t["expense"])),
    ]
    adjust = (f"\n<i>Ngoài ra admin cộng/trừ tay {_signed(t['adjust'])}đ vào ví khách — không phải tiền thật.</i>"
              if t["adjust"] else "")
    parts.append("<b>Dòng tiền</b>\n<pre>" + "\n".join(flow) + "</pre>" + adjust)

    if cf["buckets"]:
        head = {"day": "Ngày", "week": "Tuần", "month": "Tháng"}[cf["unit"]]
        rows = [[head, "Tiền vào", "Lãi", "Biên"]] + [
            [_bucket_label(cf["unit"], b["key"]), _num(b["cash_in"]),
             _signed(b["net"]) if b["net"] < 0 else _num(b["net"]), _pct(b["net"], b["revenue"])]
            for b in cf["buckets"][:12]
        ]
        parts.append(f"<b>Diễn biến theo {_UNIT_TITLE[cf['unit']]}</b>\n<pre>{esc(_table(rows))}</pre>")

    if cf["top"]:
        rows = [["Sản phẩm", "SL", "Lãi", "Biên"]] + [
            [(p["name"][:_NAME_WIDTH - 1] + "…") if len(p["name"]) > _NAME_WIDTH else p["name"],
             str(p["sold"]), _num(p["profit"]), _pct(p["profit"], p["revenue"])]
            for p in cf["top"]
        ]
        parts.append(f"<b>Sản phẩm lãi nhất</b>\n<pre>{esc(_table(rows))}</pre>")

    admin = cf.get("admin")
    if admin and (admin["cash_in"] or admin["orders"] or admin["adjust"] or cf["admin_balance"]):
        rows = [
            _line("Anh tự nạp vào ví", _num(admin["cash_in"])),
            _line(f"Anh tự mua ({admin['orders']} đơn)", _num(admin["revenue"])),
            _line("  giá vốn FatCat", _num(admin["cost"])),
        ]
        if admin["adjust"]:
            rows.append(_line("Cộng/trừ tay ví admin", _signed(admin["adjust"])))
        parts.append("<b>Ví admin</b> <i>(tiền của anh — không tính vào khách)</i>\n<pre>" + "\n".join(rows) + "</pre>")

    used, capital = cf.get("capital_used", 0), cf.get("capital", 0)
    if upstream_balance is not None or capital:
        if cf.get("capital_count"):
            rows = [_line("Anh đã ghi nạp", _num(capital)), _line("Đã dùng mua hàng", "−" + _num(used)), _RULE,
                    _line("Lẽ ra còn", _signed(capital - used))]
            note = ""
            if upstream_balance is not None:
                diff = upstream_balance - (capital - used)
                rows += [_line("Số dư FatCat thực", _num(upstream_balance)), _line("Chênh lệch", _signed(diff))]
                if diff > 0:
                    note = (f"\n⚠️ FatCat còn nhiều hơn sổ {_num(diff)}đ — có lần nạp chưa ghi, hoặc FatCat hoàn tiền.")
                elif diff < 0:
                    note = (f"\n⚠️ FatCat còn ít hơn sổ {_num(-diff)}đ — kiểm tra lịch sử ví FatCat (bị trừ ngoài bot?) "
                            "hoặc ghi nạp thừa.")
                else:
                    note = "\n✅ Sổ vốn khớp số dư FatCat."
            parts.append("<b>Vốn FatCat</b> <i>(từ đầu)</i>\n<pre>" + "\n".join(rows) + "</pre>" + note)
        else:
            rows = [_line("Đã dùng mua hàng", _num(used))]
            if upstream_balance is not None:
                rows += [_line("Đang còn trong ví", _num(upstream_balance)), _RULE,
                         _line("Ước tính anh đã nạp", _num(used + upstream_balance))]
            parts.append("<b>Vốn FatCat</b> <i>(từ đầu)</i>\n<pre>" + "\n".join(rows) + "</pre>\n"
                         "<i>Chưa ghi lần nạp nào — bấm «🏦 Nạp vốn FatCat» ghi các lần anh đã nạp để bot đối chiếu.</i>")

    holdings = [_line("Ví khách (phải trả)", _num(cf["balances"]))]
    if cf.get("admin") is not None:
        holdings.append(_line("Ví admin (của anh)", _num(cf["admin_balance"])))
    if upstream_balance is not None:
        holdings.append(_line("Ví FatCat", _num(upstream_balance)))
    if cf["waiting_orders"]:
        holdings.append(_line(f"Vốn {cf['waiting_orders']} đơn chờ", _num(cf["waiting_cost"])))
        if upstream_balance is not None:
            holdings.append(_line("→ Nạp thêm đúng", _num(max(cf["waiting_cost"] - upstream_balance, 0))))
    warn = ("\n⚠️ <b>Ví FatCat không đủ vốn cho đơn đang chờ</b> — nạp thêm để bot tự giao."
            if cf["waiting_orders"] and upstream_balance is not None and upstream_balance < cf["waiting_cost"] else "")
    parts.append("<b>Số dư & nghĩa vụ</b> <i>(hiện tại)</i>\n<pre>" + "\n".join(holdings) + "</pre>\n"
                 "<i>Ví khách là tiền khách gửi trước — giữ lại, không tính là lãi.</i>" + warn)

    parts.append("<i>Biên = lãi ÷ doanh thu. Chỉ tính đơn đã giao, đã trừ phần hoàn; hàng tự nhập không có giá vốn. "
                 "Lãi trong «Diễn biến» là lãi ròng (đã trừ khoản chi ngoài). Tiền bù khách trả ngoài bot "
                 "→ bấm «➖ Ghi khoản chi».</i>")
    return "\n\n".join(parts)


ASK_EXPENSE = (
    "➖ <b>Ghi khoản chi ngoài bot</b>\n\n"
    "Gõ: <code>số tiền  lý do</code> — ví dụ <code>52k bù khách đơn #8 key lỗi</code>.\n"
    "Có <code>#số</code> thì gắn với đơn đó. Khoản này trừ vào lãi ròng và dòng tiền; "
    "không đụng ví khách. Gõ /huy để thôi."
)


def parse_expense(text: str) -> tuple[int, str, int | None] | None:
    """"52k bù khách đơn #8" → (52000, "bù khách đơn #8", 8). Thiếu lý do / số tiền sai → None."""
    amount_raw, _, note = (text or "").strip().partition(" ")
    amount = parse_amount(amount_raw)
    if not amount or amount <= 0 or not note.strip():
        return None
    order = re.search(r"#(\d+)", note)
    return amount, note.strip(), int(order.group(1)) if order else None


def admin_expenses(rows: list[dict]) -> str:
    if not rows:
        return "🧾 <b>Khoản chi ngoài bot</b>\n\nChưa ghi khoản nào."
    lines = [f"#{r['id']} · {local_time(r['created_at'])} · <b>−{vnd(r['amount'])}</b>\n   {esc(r['note'])}"
             for r in rows]
    return ("🧾 <b>Khoản chi ngoài bot</b> (mới nhất trước)\n\n" + "\n".join(lines)
            + "\n\n<i>Ghi nhầm thì bấm 🗑 để xoá — chỉ xoá dòng ghi chép, không đụng ví khách / đơn.</i>")


ASK_CAPITAL = (
    "🏦 <b>Ghi tiền nạp ví FatCat</b>\n\n"
    "Gõ: <code>số tiền  ghi chú</code> — ví dụ <code>200k nạp qua MB</code>.\n"
    "Rút tiền từ FatCat về thì thêm dấu trừ: <code>-50k rút về</code>.\n"
    "Từ nay bot <b>tự ghi</b> khi thấy số dư FatCat tăng / bị trừ ngoài đơn bot — chỉ cần ghi tay các lần "
    "trước đó. Gõ /huy để thôi."
)


def parse_capital(text: str) -> tuple[int, str] | None:
    """"200k nạp MB" → (200000, "nạp MB"); "-50k rút về" → (-50000, "rút về"). Số sai → None."""
    amount_raw, _, note = (text or "").strip().partition(" ")
    sign = -1 if amount_raw[:1] in "-−" and amount_raw else 1
    amount = parse_amount(amount_raw.lstrip("-−+"))
    if not amount:
        return None
    return sign * amount, note.strip()


def admin_auto_capital(row: dict, balance: int | None) -> str:
    """Tin báo admin: bot vừa tự ghi một dòng sổ vốn khi số dư FatCat lệch với đơn bot."""
    wallet = f"\nVí FatCat giờ: <b>{vnd(balance)}</b>" if balance is not None else ""
    if row["amount"] > 0:
        return (f"🏦 <b>Ví FatCat tăng +{vnd(row['amount'])}</b> ngoài đơn bot → đã tự ghi sổ vốn là <b>nạp vốn</b> "
                f"(#{row['id']}).{wallet}\n<i>Không phải anh nạp (vd FatCat hoàn tiền)? Bấm 🗑 để xoá.</i>")
    return (f"🐱 <b>FatCat trừ {vnd(-row['amount'])}</b> ngoài đơn bot (anh mua thẳng trên FatCat?) → đã tự ghi "
            f"sổ vốn (#{row['id']}).{wallet}\n"
            "<i>Nếu là hàng bù / thay cho khách → bấm «Là bù khách» để trừ vào lãi.</i>")


def admin_capital(rows: list[dict], total: int) -> str:
    if not rows:
        return "🏦 <b>Vốn nạp ví FatCat</b>\n\nChưa ghi lần nạp nào."
    lines = [f"{'🤖 ' if r['created_by'] == 'auto' else ''}#{r['id']} · {local_time(r['created_at'])} · "
             f"<b>{_signed(r['amount'])}đ</b>"
             + (f"\n   {esc(r['note'])}" if r["note"] else "") for r in rows]
    return (f"🏦 <b>Vốn nạp ví FatCat</b> — tổng đã ghi <b>{vnd(total)}</b>\n\n" + "\n".join(lines)
            + "\n\n<i>🤖 = bot tự ghi khi số dư FatCat lệch với đơn bot. Ghi nhầm thì bấm 🗑 — chỉ xoá dòng ghi chép.</i>")


_LEDGER_KIND = {"topup": "💰 Nạp", "order": "🛒 Mua", "refund": "↩️ Hoàn", "adjust": "💵 Admin"}


def admin_ledger(rows: list[dict]) -> str:
    if not rows:
        return "💸 <b>Giao dịch gần đây</b>\n\nChưa có giao dịch nào."
    lines = []
    for row in rows:
        who = f"@{row['username']}" if row["username"] else (row["first_name"] or str(row["user_id"]))
        sign = "+" if row["delta"] > 0 else "−"
        if row["kind"] == "topup":
            detail = "mã " + (row["ref"] or "").removeprefix("topup:")
        else:
            detail = row["note"] or row["ref"] or ""
        lines.append(
            f"{local_time(row['created_at'])[:11]} · {_LEDGER_KIND.get(row['kind'], row['kind'])} "
            f"<b>{sign}{vnd(abs(row['delta']))}</b> · {esc(who)}\n"
            f"   {esc(detail)[:60]} · còn {vnd(row['balance_after'])}"
        )
    return "💸 <b>Giao dịch gần đây</b>\n\n" + "\n".join(lines)


def admin_product(product: Product, base: int | None = None, rule: str = "") -> str:
    """base: giá lẻ FatCat; rule: mức tăng đang áp cho món (hàng FatCat)."""
    if not product.available:
        state = "⛔ FatCat đã ngừng bán món này cho khóa của bạn"
    else:
        state = "🟢 Đang bán" if product.active else "⏸ Đang ẩn"
    desc = f"\n{esc(product.description)}\n" if product.description else ""
    source = ""
    if product.upstream_id is not None:
        margin = product.price - (product.cost or 0)
        markup_note = f"💲 Giá lẻ FatCat {vnd(base)} · bạn tăng: <b>{rule}</b>\n" if base is not None else ""
        source = (f"🐱 Nguồn FatCat #{product.upstream_id} · giá vốn {vnd(product.cost or 0)} · "
                  f"lãi {vnd(margin)}/món\n{markup_note}Giá, tên, tồn kho tự cập nhật theo FatCat.\n")
    return (
        f"{icon(product.name)} <b>{esc(product.name)}</b> (#{product.id})\n{desc}\n"
        f"💰 Giá bán: {vnd(product.price)}\n"
        f"🗄️ Tồn kho: {product.stock}\n"
        f"{source}"
        f"{state}"
    )


# ---------- tăng giá bán ----------

PREVIEW_MAX_ROWS = 25  # giữ tin dưới giới hạn 4096 ký tự


def markup_label(markup: Markup | None) -> str:
    if markup is None:
        return "theo mức chung"
    if not markup.value:
        return "giữ giá lẻ FatCat"
    return "+" + (percent(markup.value) if markup.kind == "pct" else vnd(markup.value))


def markup_button(markup: Markup) -> str:
    return "Giá lẻ FatCat" if not markup.value else markup_label(markup)


def margin(price: int, cost: int) -> str:
    """Lãi trên giá bán, 1 số lẻ kiểu Việt: 10,9%."""
    return f"{(price - cost) * 100 / price:.1f}".replace(".", ",").replace(",0", "") + "%" if price else "0%"


def admin_markup(current: Markup, rows: list[PriceRow]) -> str:
    """Màn 💲 Tăng giá bán: mức đang dùng + bảng giá FatCat → giá đang bán của từng món."""
    own_count = sum(1 for r in rows if r.own)
    own = f"\n🔒 {own_count} món có giá riêng (giữ nguyên khi đổi mức chung)." if own_count else ""
    table = [price_line(r, current) for r in rows[:PREVIEW_MAX_ROWS]]
    if len(rows) > PREVIEW_MAX_ROWS:
        table.append(f"… và {len(rows) - PREVIEW_MAX_ROWS} món khác")
    return (
        "💲 <b>Tăng giá bán</b>\n\n"
        f"Đang dùng cho mọi món: <b>{markup_label(current)}</b>{own}\n\n"
        "📋 <b>Bảng giá đang bán</b> (giá FatCat → giá bạn bán · lãi/món)\n"
        + ("\n".join(table) or "Chưa có món FatCat nào.")
        + "\n\nGiá bán = giá lẻ FatCat + phần tăng. % làm tròn lên 1.000đ (món dưới 10.000đ: 100đ); "
        "số tiền thì cộng đúng. Không bán dưới giá vốn.\n"
        "Bấm một mức để <b>xem trước</b> giá và dòng tiền. Chưa đổi gì cho tới khi bấm ✅ Áp dụng."
    )


def price_line(row: PriceRow, current_global: Markup) -> str:
    rule = f"🔒 {markup_label(row.own)}" if row.own else markup_label(current_global)
    return (f"{icon(row.name)} {esc(row.name)}\n"
            f"   FatCat {vnd(row.base)} → <b>{vnd(row.price)}</b> ({rule}) · lãi {vnd(row.price - row.cost)}")


def admin_product_markup(row: PriceRow, current_global: Markup) -> str:
    using = markup_label(row.own) if row.own else f"theo mức chung ({markup_label(current_global)})"
    return (
        f"💲 <b>Giá riêng: {esc(row.name)}</b>\n\n"
        f"Vốn {vnd(row.cost)} · lẻ FatCat {vnd(row.base)} · đang bán <b>{vnd(row.price)}</b>\n"
        f"Đang dùng: <b>{using}</b>\n\n"
        "Bấm một mức để xem trước. Giá riêng giữ nguyên khi bạn đổi mức chung."
    )


def _preview_row(row: PriceRow, keep_own: bool) -> str:
    if row.new_price == row.price:
        sell = f"Bán <b>{vnd(row.price)}</b> (không đổi)"
    else:
        sell = f"Bán {vnd(row.price)} → <b>{vnd(row.new_price)}</b>"
    own = f"\n   🔒 giá riêng {markup_label(row.own)}, không đổi theo mức chung" if keep_own and row.own else ""
    return (
        f"{icon(row.name)} <b>{esc(row.name)}</b>\n"
        f"   Vốn {vnd(row.cost)} · lẻ FatCat {vnd(row.base)}\n"
        f"   {sell} · lãi <b>{vnd(row.new_price - row.cost)}</b>/món ({margin(row.new_price, row.cost)}){own}"
    )


def markup_preview(markup: Markup | None, rows: list[PriceRow], days: int, upstream_balance: int | None,
                   single: bool) -> str:
    title = f"Giá riêng {esc(rows[0].name)}" if single and rows else "Mọi món FatCat"
    lines = [f"💲 <b>Xem trước: {markup_label(markup)}</b> · {title}",
             "⚠️ <b>Chưa áp dụng.</b> Bấm ✅ Áp dụng để đổi giá cho khách.", ""]
    lines += [_preview_row(r, keep_own=not single) for r in rows[:PREVIEW_MAX_ROWS]]
    if len(rows) > PREVIEW_MAX_ROWS:
        lines.append(f"… và {len(rows) - PREVIEW_MAX_ROWS} món khác")
    if not rows:
        lines.append("Chưa có món FatCat nào đang mở bán.")
    lines += ["", *flow_lines(Projection.of(rows), rows, days, upstream_balance)]
    return "\n".join(lines)


def flow_lines(p: Projection, rows: list[PriceRow], days: int, upstream_balance: int | None) -> list[str]:
    new_cost = p.new_revenue - p.new_profit
    if p.sold:
        diff = p.new_profit - p.profit
        lines = [
            f"📊 <b>Dòng tiền nếu bán như {days} ngày qua</b> ({p.sold} món)",
            f"💰 Khách trả: {vnd(p.revenue)} → <b>{vnd(p.new_revenue)}</b>",
            f"🐱 Trả FatCat: {vnd(new_cost)}",
            f"📈 Lãi: {vnd(p.profit)} → <b>{vnd(p.new_profit)}</b> ({'+' if diff >= 0 else '-'}{vnd(abs(diff))})",
        ]
    else:
        lines = [f"📊 Chưa có đơn nào trong {days} ngày qua để ước tính dòng tiền. Mỗi món bán ra lãi như trên."]
    total_cost = sum(r.cost for r in rows)
    if rows:
        lines.append(f"📐 Lãi trung bình mỗi món: {margin(sum(r.new_price for r in rows), total_cost)} giá bán")
    if upstream_balance is not None and total_cost:
        covers = upstream_balance * sum(r.new_price for r in rows) // total_cost
        lines.append(f"👛 Ví FatCat {vnd(upstream_balance)} đủ giao ~{vnd(covers)} tiền hàng theo giá này")
    return lines


def markup_applied(markup: Markup | None, changed: int, name: str | None) -> str:
    target = f"<b>{esc(name)}</b>" if name else "mọi món FatCat"
    return (f"✅ Đã áp dụng <b>{markup_label(markup)}</b> cho {target}. Đổi giá {changed} món.\n"
            "Khách thấy giá mới ngay. Đồng bộ FatCat sau này vẫn giữ mức tăng này.")


ASK_MARKUP = (
    "✍️ Gõ mức tăng, ví dụ:\n"
    "<code>12%</code> hoặc <code>7,5%</code> (tăng theo %)\n"
    "<code>3k</code> hoặc <code>3000</code> (tăng số tiền mỗi món)\n"
    "<code>0</code> = giữ giá lẻ FatCat. Gõ /huy để thôi."
)


def admin_product_button(product: Product) -> str:
    mark = "" if product.on_sale else "⏸ "
    mark += "🐱 " if product.upstream_id is not None else ""
    return f"{mark}{button_icon(product.name)}{product.name} · {vnd(product.price)} · {product.stock}"


ASK_NEW_PRODUCT = (
    "➕ Gửi sản phẩm mới theo mẫu:\n<code>Tên | Giá | Mô tả</code>\n\n"
    "Ví dụ: <code>Link Gemini Pro 18 tháng | 19999 | Dùng trong 1 tiếng</code>\n"
    "Mô tả có thể bỏ trống. Gõ /huy để thôi."
)
ASK_EDIT_PRODUCT = "✏️ Gửi tên và mô tả mới:\n<code>Tên | Mô tả</code>\nGõ /huy để thôi."
ASK_PRICE = "💰 Gõ giá mới (ví dụ <code>155000</code> hoặc <code>155k</code>). Gõ /huy để thôi."
ASK_GRANT = "🔑 Gửi @username hoặc ID Telegram của người được cấp khóa (họ phải bấm /start bot trước)."
ASK_ADJUST = (
    "💵 Gửi theo mẫu:\n<code>@username số_tiền lý do</code>\n\n"
    "Cộng: <code>@abc 50000 hoàn đơn 12</code>\nTrừ: <code>@abc -20000 cộng nhầm</code>"
)
ASK_DISCOUNT = "% Gõ mức giảm mới, ví dụ <code>2</code> hoặc <code>2.5</code> (đơn vị %)."

ADMIN_ICONS = (
    "🎨 <b>Logo hãng</b>\n\n"
    "Bot tự gắn icon theo tên sản phẩm (CapCut 🎬, ChatGPT 🤖, Gemini ✨…). Muốn hiện <b>logo thật</b> của hãng: "
    "bấm tên hãng rồi gửi emoji logo đó (emoji động/tuỳ chỉnh trong bộ emoji Telegram).\n\n"
    "Cần: tài khoản tạo bot có <b>Telegram Premium</b>. Logo hiện trong bot; kênh vẫn dùng icon thường.\n"
    "✅ = đã gắn logo."
)


def admin_icon_button(brand: Brand) -> str:
    return f"{'✅' if brand.key in CUSTOM_ICONS else '➖'} {brand.emoji} {brand.label}"


def ask_icon(brand: Brand) -> str:
    return (
        f"🎨 <b>Logo {esc(brand.label)}</b>\n\n"
        f"Gửi vào đây <b>một emoji logo {esc(brand.label)}</b> (mở bảng emoji → bộ emoji có logo hãng → bấm chọn → gửi).\n"
        "Mẹo: thấy logo đó trong tin của bot/kênh khác thì bấm giữ vào emoji để thêm bộ đó.\n"
        "Gõ /huy để thôi."
    )


ICON_NOT_FOUND = "Tin này không có emoji tuỳ chỉnh nào. Gửi đúng emoji logo (cần Telegram Premium), hoặc gõ /huy."


def icon_saved(brand: Brand) -> str:
    return (
        f"✅ Đã gắn logo {icon(brand.label)} <b>{esc(brand.label)}</b>.\n\n"
        "Nhìn nút bên dưới: thấy logo thật là xong. Nếu chỉ thấy emoji thường thì tài khoản tạo bot "
        "chưa có Telegram Premium (bấm 🗑 Bỏ logo để quay về icon thường)."
    )


def ask_stock(product: Product) -> str:
    return (
        f"➕ <b>Nhập kho: {esc(product.name)}</b>\n\n"
        "Dán hàng vào đây, <b>mỗi dòng một món</b>. Gửi được nhiều tin liền nhau hoặc file .txt.\n"
        "Món trùng với hàng đã có sẽ tự bỏ qua. Nhập xong bấm nút bên dưới."
    )


def stock_progress(product: Product, added: int, dup: int, session_added: int) -> str:
    dup_text = f" (bỏ {dup} món trùng)" if dup else ""
    return (
        f"📥 Đã thêm <b>{added}</b>{dup_text}.\n"
        f"Lượt nhập này: {session_added} · Tồn kho: <b>{product.stock}</b>\n\n"
        "Dán tiếp hoặc bấm Xong."
    )


def key_granted(key: ApiKey, raw: str, api_url: str) -> str:
    url = esc(api_url) if api_url else "(chưa cài STORE_API_PUBLIC_URL)"
    return (
        f"✅ Đã cấp khóa cho {esc(key.user_label)}\n\n"
        f"<code>{esc(raw)}</code>\n\n"
        "⚠️ Gửi ngay cho họ và lưu lại: bot không lưu khóa thô nên sau này không xem lại được, "
        "mất thì phải cấp lại khóa mới.\n\n"
        f"Địa chỉ API: {url}\n"
        "Mở địa chỉ đó trên trình duyệt để xem hướng dẫn gọi.\n\n"
        "Mỗi lệnh mua (POST /api/v1/orders và POST /api/buy) phải kèm <code>request_id</code> riêng; gọi lại cùng request_id "
        "thì nhận lại đơn cũ, không trừ tiền lần hai.\n\n"
        f"Khóa bán được ngay mọi sản phẩm đang bán, giảm {percent(key.discount_bps)}. "
        "Muốn chặn họ bán sản phẩm nào thì vào 📦 Sản phẩm được bán tích chặn."
    )


def admin_key(key: ApiKey, blocked: int) -> str:
    used = local_time(key.last_used_at) if key.last_used_at else "chưa dùng"
    return (
        f"🔑 <b>{esc(key.user_label)}</b>\n\n"
        f"Khóa: <code>{esc(key.prefix)}…</code>\n"
        f"Giảm: {percent(key.discount_bps)}\n"
        f"Sản phẩm bị chặn: {blocked}\n"
        f"Cấp lúc: {local_time(key.created_at)}\n"
        f"Dùng gần nhất: {used}"
    )


def admin_key_button(key: ApiKey, blocked: int) -> str:
    tail = f" · chặn {blocked}" if blocked else ""
    return f"{key.user_label} · giảm {percent(key.discount_bps)}{tail}"


def admin_key_blocks(key: ApiKey) -> str:
    return (
        f"📦 <b>Sản phẩm được bán · {esc(key.user_label)}</b>\n\n"
        "✅ được bán · 🚫 bị chặn. Bấm để đổi."
    )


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
        f"Khách: {who} (<code>{topup.user_id}</code>)\n"
        f"Số tiền: <b>{vnd(topup.amount)}</b>\n"
        f"{purpose}"
        f"Nội dung: <code>{topup.code}</code>\n"
        f"Lúc: {local_time(topup.created_at)}{hint}"
    )


def admin_topup_button(topup: Topup) -> str:
    return f"#{topup.id} · {vnd(topup.amount)} · {topup.code}"


def admin_sale(order: Order, user: User | None, cost: int | None = None, balance: int | None = None,
               waiting: tuple[int, int] = (0, 0)) -> str:
    """Tin báo admin mỗi đơn đã giao. Hàng FatCat: kèm vốn đã trừ ví FatCat, lãi, và số cần nạp —
    nạp lại đúng vốn đơn này (lãi nằm ở tài khoản ngân hàng, không qua FatCat); có đơn chờ ví thì nạp phần thiếu."""
    who = esc(user.label) if user else str(order.user_id)
    via = " qua API" if order.source == "api" else ""
    code = f" · mã {esc(order.upstream_order_id)}" if order.upstream_order_id else ""
    head = f"🛒 {who} mua {esc(order.product_name)} × {order.quantity} · {vnd(order.total)}{via}{code}"
    if not cost:
        return head
    paid = order.total - order.refunded
    lines = [f"🐱 Vốn FatCat đã trừ: {vnd(cost)} · lãi <b>{vnd(paid - cost)}</b> (về tài khoản ngân hàng)"]
    count, need = waiting
    if count and balance is not None and need > balance:
        lines.append(f"💳 <b>Cần nạp FatCat: {vnd(need - balance)}</b> — {count} đơn đang chờ ví")
    else:
        lines.append(f"💳 Nạp lại FatCat: <b>{vnd(cost)}</b> (đúng vốn đơn này)")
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
            return f"⌛ <b>Hết hạn {TOPUP_VALID_MIN} phút</b> · lỡ tiền vẫn về thì bot vẫn cộng vào ví (không tự mua)"
        return "❌ <b>Admin đã huỷ</b>"
    return "⏳ Đang chờ"


def admin_after_credit_failed(topup: Topup) -> str:
    want = f" để mua món #{topup.intent_product_id} × {topup.intent_quantity}" if topup.intent_product_id else ""
    return (f"⚠️ SePay đã cộng {vnd(topup.credited or topup.amount)} (nạp #{topup.id}{want}) cho khách "
            f"<code>{topup.user_id}</code> nhưng bước báo khách / tự mua bị lỗi. Tiền đang trong ví khách — "
            "nhắn khách bấm mua lại, xem log store-api.")


def admin_delivery_failed(order: Order) -> str:
    return (f"⚠️ Gửi hàng đơn #{order.id} ({esc(order.product_name)}) cho khách <code>{order.user_id}</code> lỗi "
            "2 lần (Telegram). Đơn đã xong, khách lấy lại ở 🧾 Đơn hàng → bấm đơn.")


def admin_sold_out(product: Product) -> str:
    return f"⚠️ <b>{esc(product.name)}</b> vừa hết hàng."


def admin_unmatched_transfer(amount: int, content: str) -> str:
    return f"❓ Tiền vào {vnd(amount)} không khớp mã nạp nào.\nNội dung: <code>{esc(content)}</code>"


def admin_upstream_rejected(order: Order, status_code: int | None, message: str) -> str:
    hint = ""
    if status_code == 402:
        hint = "\n\n👉 Ví FatCat không đủ tiền: nạp thêm ở bot FatCat."
    elif status_code == 401:
        hint = "\n\n👉 Khóa FatCat sai hoặc bị tắt: kiểm tra FATCAT_API_KEY."
    return (
        f"⚠️ FatCat từ chối đơn #{order.id} ({status_code}): {esc(message)}\n"
        f"📦 {esc(order.product_name)} × {order.quantity} · đã hoàn {vnd(order.refunded)} cho khách.{hint}"
    )


def admin_low_funds(balance: int, products: list[Product]) -> str:
    names = "\n".join(f"• {esc(p.name)} (vốn {vnd(p.cost or 0)})" for p in products)
    return (
        f"🐱 <b>Ví FatCat còn {vnd(balance)}</b> — không đủ nhập {len(products)} món:\n"
        f"{names}\n\nKhách vẫn đặt được; đơn sẽ chờ tới khi anh nạp. 👉 Nạp thêm ở bot FatCat.\n"
        "ⓘ Không cần đóng shop: đóng thì khách mới vào không mua được."
    )


def admin_waiting_funds(order: Order, user: User | None, balance: int | None, count: int, need: int) -> str:
    who = esc(user.label) if user else f"khách {order.user_id}"
    funds = vnd(balance) if balance is not None else "?"
    short = max(need - (balance or 0), 0)
    return (
        f"🔔 <b>Khách đã trả, chờ anh nạp ví FatCat</b>\n\n"
        f"🧾 Đơn #{order.id} · {who}\n📦 {esc(order.product_name)} × {order.quantity} · {vnd(order.total)}\n\n"
        f"🐱 Ví FatCat: {funds} · {count} đơn đang chờ cần {vnd(need)}"
        + (f" → <b>cần nạp {vnd(short)}</b>" if short else "")
        + "\n👉 Nạp ở bot FatCat; nạp xong khoảng 30 giây là bot tự lấy hàng và gửi khách."
    )


def admin_waiting_expired(order: Order) -> str:
    return (f"↩️ Đơn #{order.id} ({esc(order.product_name)} × {order.quantity}) chờ nạp ví FatCat quá 6 giờ → "
            f"bot đã tự hoàn {vnd(order.refunded)} vào ví khách <code>{order.user_id}</code>.")


def admin_waiting_cancelled(order: Order, user: User) -> str:
    return f"↩️ {esc(user.label)} huỷ đơn #{order.id} ({esc(order.product_name)}) khi chờ nạp ví, đã hoàn {vnd(order.refunded)}."


def admin_upstream_stuck(order: Order) -> str:
    return (
        f"⏳ Đơn #{order.id} ({esc(order.product_name)} × {order.quantity}) chờ FatCat đã lâu.\n"
        "Bot vẫn gọi lại cùng mã đơn (không bị trừ tiền hai lần). Nếu kéo dài, nhắn hỗ trợ FatCat."
    )


def admin_sync_result(count: int, balance: int | None) -> str:
    wallet = f" · ví FatCat {vnd(balance)}" if balance is not None else ""
    return f"🔄 Đã đồng bộ {count} món từ FatCat{wallet}."


def welcome(shop_name: str, auto: bool) -> str:
    step4 = "Tiền vào là bot tự gửi hàng ngay." if auto else "Shop xác nhận tiền xong là bot tự gửi hàng."
    return (
        f"Chào mừng đến với <b>{esc(shop_name)}</b>!\n\n"
        "<b>Hướng dẫn nhanh</b>\n"
        f"1. Bấm nút \"{MENU_SHOP}\".\n"
        "2. Chọn sản phẩm và số lượng.\n"
        "3. Bấm 📱 Thanh toán QR, quét mã bằng app ngân hàng.\n"
        f"4. {step4}\n\n"
        "Nạp sẵn vào 🎁 Ví thì lần sau bấm mua là nhận hàng ngay."
    )


def wallet(user: User) -> str:
    return (
        "🎁 <b>Ví của bạn</b>\n\n"
        f"💰 Số dư: <b>{vnd(user.balance)}</b>\n\n"
        "Nạp tiền để thanh toán nhanh hơn: bấm mua là trừ ví, nhận hàng ngay."
    )


def support(telegram: str, zalo: str) -> str:
    lines = ["☎️ <b>Hỗ trợ khách hàng</b>", ""]
    if telegram:
        lines.append(f"Telegram: {esc(telegram)}")
    if zalo:
        lines.append(f"Zalo: {esc(zalo)}")
    if not telegram and not zalo:
        lines.append("Nhắn admin shop để được hỗ trợ.")
    lines += ["", "Vui lòng gửi kèm <b>mã đơn hàng</b> (ví dụ #12, xem ở 📦 Đơn hàng của tôi) để được hỗ trợ nhanh nhất."]
    return "\n".join(lines)


NOTIFY_OFF_DONE = "Đã tắt báo hàng mới. Bật lại ở 👤 Hồ sơ."
CALLBACK_DONE = ("✅ Đã báo admin. Admin sẽ nhắn bạn qua Telegram sớm nhất có thể.\n"
                 "Mỗi ngày nhờ được 1 lần; cần gấp thì nhắn thẳng liên hệ ở ☎️ Hỗ trợ.")
CALLBACK_ALREADY = "Hôm nay bạn đã nhờ admin rồi, admin sẽ nhắn bạn sớm. Cần gấp thì nhắn thẳng liên hệ ở ☎️ Hỗ trợ."


def admin_callback_request(user: User) -> str:
    if user.username:
        link = f'<a href="https://t.me/{esc(user.username)}">@{esc(user.username)}</a>'
    else:
        link = f'<a href="tg://user?id={user.user_id}">{esc(user.first_name or user.user_id)}</a>'
    return (f"🆘 {link} (<code>{user.user_id}</code>) nhờ admin nhắn tin hỗ trợ.\n"
            f"Số dư khách: {vnd(user.balance)}. Bấm tên để mở chat.")


def admin_broadcast_done(product: Product, sent: int, blocked: int) -> str:
    tail = f", {blocked} khách đã chặn bot" if blocked else ""
    return f"📣 Đã báo hàng mới <b>{esc(product.name)}</b> cho {sent} khách{tail}."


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

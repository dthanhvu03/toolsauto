"""Khách: trang chủ, danh sách món, chi tiết món, hỏi còn hàng, tìm món."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

from store import fill
from store.customer_input import EMAIL
from store.db import MADE, UNPAID, Order, Product, User
from store.pricing import SMALL_ORDER, Markup, PriceRow
from store.suppliers import icon as supplier_icon
from store.suppliers import label as supplier_label
from store.texts.common import (
    BUTTON_NAME_MAX,
    MENU_SHOP,
    Category,
    _loses_words,
    _plain,
    button_icon,
    esc,
    icon,
    ict_time,
    markup_label,
    nice_name,
    sellable,
    short_name,
    short_warranty,
    user_link,
    vnd,
    warranty,
)
from store.upsell import Report


def category_button(category: Category, products: list[Product]) -> str:
    """Nút nửa hàng ngang: chỉ tên nhóm và số món đang có."""
    ready = sum(1 for p in products if sellable(p))
    return f"{category.emoji} {category.label} · {ready or 'hết'}"


def category_list(category: Category, closed: str | None = None, ctv_bps: int = 0, sold_out: bool = False,
                  products: Iterable[Product] = (), slow: bool = False) -> str:
    """`products`: món đang hiện nút. Tên nào bị cắt trên nút thì ghi đủ ở đây, kẻo mấy món mail trông giống hệt nhau."""
    banner = f"\n\n{closed}" if closed else ""
    ask = "Các món đang hết hàng:" if sold_out else "Chọn món để xem và mua:"
    products = list(products)
    tags = twin_tags(products)
    full = [f"• {esc(nice_name(p.name))}{f' ({tags[p.id]})' if p.id in tags else ''}: <b>{price_tag(p)}</b>"
            for p in products if p.id in tags or _loses_words(p.name)]
    return (f"{category.emoji} <b>{esc(category.label)}</b>{banner}\n\n{ctv_note(ctv_bps)}"
            + ("\n".join(full) + "\n\n" if full else "") + ask + ("\n<i>⏳ giao sau ít phút</i>" if slow else ""))


# ---------- khách ----------

def home(shop_name: str, user: User, closed: str | None = None) -> str:
    banner = f"\n\n{closed}" if closed else ""
    money = f"\n💼 Số dư: <b>{vnd(user.balance)}</b>" if user.balance > 0 else ""
    return (f"🏪 <b>{esc(shop_name)}</b>\nXin chào {esc(user.first_name or user.label)}!{money}{banner}\n\n"
            "Chọn món → quét QR → nhận hàng ngay. Không cần nạp trước.")


WAKE_BUTTON = "🔔 Báo tôi khi shop mở"
WAKE_SAVED = "Đã ghi! Shop mở lại là bot nhắn bạn ngay 🔔"
WAKE_OPEN = "🟢 <b>Shop đã mở lại!</b>\nBạn đặt mua được rồi: chọn món → quét QR → bot gửi hàng ngay."


def shop_closed(status) -> str:
    """Câu báo khách khi shop đang nghỉ (status: hours.Status đang đóng)."""
    when = f"mở lại lúc <b>{status.reopen}</b>" if status.reopen else "sẽ mở lại sớm"
    return (f"🌙 <b>Shop đang tạm nghỉ</b>, {when}. Bạn vẫn xem món và nạp ví được; "
            "đặt mua khi shop mở lại nhé.")


def promo_off(product: Product) -> str:
    """«−20%» so với giá thường; giảm dưới 1% thì ghi số tiền."""
    regular = product.regular_price or product.price
    off = (regular - product.price) * 100 // regular
    return f"−{off}%" if off else f"−{vnd(regular - product.price)}"


def price_tag(product: Product) -> str:
    """Giá ngắn trên nút và danh sách. Món có giá mua lẻ riêng thì ghi «từ»."""
    return ("từ " if product.small_extra else "") + vnd(product.price)


def bulk_price(product: Product) -> str:
    return f"Từ {SMALL_ORDER} cái, hoặc trả bằng số dư ví: <b>{vnd(product.price)}</b>/cái"


def buyer_price(product: Product) -> str:
    if product.small_extra:
        plain = product.regular_price or product.list_price
        head = f"{_price_head(product)}\n" if plain else ""
        return f"{head}💰 Mua 1 cái: <b>{vnd(product.one_price)}</b>\n📦 {bulk_price(product)}"
    return _price_head(product)


def _price_head(product: Product) -> str:
    if product.regular_price:
        return (f"🔥 Khuyến mãi: <s>{vnd(product.regular_price)}</s> <b>{vnd(product.price)}</b> ({promo_off(product)})\n"
                f"⏰ Tới {ict_time(product.promo_until)}")
    if product.own_price:
        return f"🎁 Giá riêng của bạn: <b>{vnd(product.price)}</b> (giá thường {vnd(product.list_price)})"
    if product.list_price:
        return f"🤝 Giá CTV: <b>{vnd(product.price)}</b> (giá lẻ {vnd(product.list_price)})"
    return f"💰 Giá: <b>{vnd(product.price)}</b>"


def ctv_note(bps: int) -> str:
    return "🤝 Giá bên dưới là giá CTV của bạn.\n\n" if bps else ""


def shop_list(products: list[Product], closed: str | None = None, grouped: bool = False, ctv_bps: int = 0) -> str:
    if not products:
        return "🛒 Shop chưa có sản phẩm nào đang bán."
    banner = f"{closed}\n\n" if closed else ""
    return (f"🛒 <b>Mua hàng</b>\n\n{banner}{ctv_note(ctv_bps)}Chọn món → quét QR → nhận hàng ngay. Không cần nạp trước."
            + ("\n\n🔥 Món bán chạy và các nhóm:" if grouped else ""))
LOW_STOCK = 10  # còn ít hơn mới ghi số lượng lên nút


def twin_tags(products: Iterable[Product]) -> dict[int, str]:
    """{món: bảo hành viết gọn} cho các món đọc ra cùng một tên, kẻo khách thấy hai nút y hệt nhau mà khác giá."""
    names: dict[str, list[Product]] = {}
    for p in products:
        names.setdefault(short_name(p.name).casefold(), []).append(p)
    return {p.id: tag for same in names.values() if len(same) > 1 for p in same if (tag := short_warranty(p.name))}


def product_button(product: Product, restocking: bool = False, tag: str = "") -> str:
    """Tên cắt ngắn để giá luôn hiện trên điện thoại. `tag`: chữ phân biệt với món trùng tên, xem `twin_tags`."""
    name = short_name(product.name, BUTTON_NAME_MAX - (len(tag) + 1 if tag else 0), term=not tag)
    if tag:
        name += f" {tag}"
    fire, off = ("🔥 ", f" ({promo_off(product)})") if product.regular_price else ("", "")
    state = (" · 🤝 shop làm" if product.contact_only else " · hết hàng" if not product.stock
             else f" · còn {product.stock}" if product.stock < LOW_STOCK else "")
    return f"{fire}{button_icon(product.name)}{name} · {price_tag(product)}{off}{state}" + (" ⏳" if restocking else "")


DESCRIPTION_FOLD = 500  # mô tả dài hơn thì thu gọn, khách bấm để mở
# Đứng TRƯỚC mô tả và nhắc lại ở màn xác nhận: để cuối thẻ món thì khách không đọc, mua xong mới hỏi (02/01/2027).
BUY_NOTE = ("🟥 <b>LƯU Ý: ĐỌC KỸ MÔ TẢ TRƯỚC KHI MUA</b>\n"
            "Chỉ mua khi bạn <b>thật sự hiểu cách cài</b> (có thể nhờ AI hướng dẫn).")

READ_BUTTON = "⚠️ ĐỌC KỸ MÔ TẢ TRƯỚC KHI MUA"  # nút đỏ: Telegram không cho tô nền chữ, chỉ tô được nút
READ_ALERT = ("Bấm vào khung mô tả phía trên để đọc hết. Chỉ mua khi bạn thật sự hiểu cách cài "
              "(có thể nhờ AI hướng dẫn).")


def buy_note(description: str) -> str:
    """Khung nổi bật. Mô tả bị thu gọn thì chỉ cách mở."""
    tail = "\n👇 Bấm vào khung bên dưới để xem hết mô tả." if len(description) > DESCRIPTION_FOLD else ""
    return f"<blockquote>{BUY_NOTE}{tail}</blockquote>"


def description_block(description: str) -> str:
    text = esc(description)
    return f"<blockquote expandable>{text}</blockquote>" if len(description) > DESCRIPTION_FOLD else text


def product_detail(product: Product, balance: int, closed: str | None = None) -> str:
    """Giá, bảo hành, tồn đứng trước mô tả: khách thấy ngay, không phải kéo hết đoạn dài."""
    lines = [f"{icon(product.name)} <b>{esc(nice_name(product.name))}</b>", "", buyer_price(product)]
    guarantee = warranty(product.name)
    if guarantee:
        lines.append(f"🛡️ Bảo hành: <b>{guarantee}</b>")
    lines.append(f"🗄️ Còn: <b>{product.stock}</b>" if product.stock else "🗄️ <b>Đang hết hàng.</b>")
    if balance > 0:
        lines.append(f"💼 Số dư của bạn: {vnd(balance)}")
    if not product.stock and not closed:
        return "\n".join(lines)  # chưa mua được: bỏ phần hướng dẫn dài, để nút món thay và nút hẹn báo nằm ngay dưới
    if product.description:
        lines += ["", buy_note(product.description), "", description_block(product.description)]
    if product.needs:
        lines += ["", needs_note(product)]
    if closed:
        lines += ["", closed]
    return "\n".join(lines)


def buy_one_button(price: int, by_qr: bool) -> str:
    return f"📱 Mua 1 · quét QR {vnd(price)}" if by_qr else f"🛒 Mua 1 · {vnd(price)}"


CONTACT_BUTTON = "💬 Nhắn shop kèm mã đơn"
CONTACT_NOTE = ("🤝 Món này shop làm trực tiếp cho bạn. <b>Thanh toán trước</b>, bot gửi <b>mã đơn</b>, "
                "rồi bạn nhắn shop kèm mã đơn để được làm.")


CONTACT_NOTE_LATER = "🤝 Món này shop làm trực tiếp cho bạn. Liên hệ admin để đặt."
OPEN_LATER_BUTTON = "🤝 Mở đơn trả sau cho khách"


def contact_note(product: Product) -> str:
    """Lời dặn khách ở món shop làm trực tiếp: câu admin tự viết, chưa viết thì câu mặc định theo cách thu tiền."""
    if product.contact_note:
        return esc(product.contact_note)
    return CONTACT_NOTE_LATER if product.pay_later else CONTACT_NOTE


ASK_STOCK_BUTTON = "🙋 Hỏi shop còn hàng"
ASK_SENT = "Đã hỏi shop. Shop xác nhận là bot nhắn bạn ngay."
_ASK_LINES = {
    None: "👉 Bấm <b>Hỏi shop còn hàng</b> trước. Shop xác nhận còn thì bot gửi bạn nút mua.",
    "wait": "⏳ Đã hỏi shop, đang chờ xác nhận. Bot sẽ nhắn bạn ngay khi shop trả lời, chưa cần chuyển tiền.",
    "ok": "✅ <b>Shop đã xác nhận còn hàng.</b> Bạn bấm mua được rồi.",
    "no": "😔 Shop vừa báo món này đang hết hàng. Bạn hỏi lại sau nhé.",
}
ASK_OK_LATER = "✅ <b>Shop đã xác nhận còn hàng.</b> Bạn nhắn admin để đặt, shop làm xong bạn mới thanh toán."
ASK_CONTACT_BUTTON = "💬 Nhắn admin"
ASK_CONTACT_LINE = "👉 Bấm <b>Nhắn admin</b> để nói chuyện trực tiếp với shop về món này."


def ask_contact_text(product: Product) -> str:
    """Tin soạn sẵn trong ô chat với admin sau khi shop báo còn hàng."""
    return f"Chào shop, mình vừa hỏi món {product.name} ({vnd(product.price)}), shop báo còn hàng. Mình muốn trao đổi thêm."


def ask_stock_admin(product: Product, user: User, state: str) -> str:
    head = {"ok": "✅ <b>Đã báo khách: còn hàng</b>", "no": "❌ <b>Đã báo khách: hết hàng</b>"}.get(
        state, "🙋 <b>Khách hỏi còn hàng không</b>")
    tail = {"ok": "Khách có nút mua trong 24 giờ.", "no": "Khách chưa mua được."}.get(
        state, "Bấm «Còn hàng» thì khách mới thấy nút mua.")
    if product.pay_later:  # món trả sau: khách chỉ có nút nhắn admin, đơn do admin mở
        tail = {"ok": "Khách có nút nhắn anh. Chốt với khách xong bấm «Mở đơn trả sau» (trong 24 giờ).",
                "no": "Khách chưa đặt được."}.get(state, "Bấm «Còn hàng» thì khách mới thấy nút nhắn anh.")
    return (f"{head}\n\n📦 {esc(product.name)} · {vnd(product.price)}\n"
            f"👤 {user_link(user)} (<code>{user.user_id}</code>)\n\n{tail}")


def ask_stock_answer(product: Product, state: str) -> str:
    name = f"{icon(product.name)} <b>{esc(nice_name(product.name))}</b>"
    if state == "ok":
        tail = ("Shop làm xong bạn mới thanh toán." if product.pay_later
                else "Nút mua có hiệu lực trong 24 giờ.")
        return f"✅ <b>Shop xác nhận còn hàng</b>\n\n{name}\n{buyer_price(product)}\n\n{ASK_CONTACT_LINE}\n{tail}"
    return f"😔 <b>Món này đang hết hàng</b>\n\n{name}\n\nBạn chưa bị trừ tiền. Bạn xem món khác hoặc hỏi lại sau nhé."


def contact_detail(product: Product, balance: int, asked: str | None = None) -> str:
    """Món shop làm trực tiếp (PLAN-226): không số lượng, không tồn kho."""
    lines = [f"{icon(product.name)} <b>{esc(nice_name(product.name))}</b>"]
    if product.description:
        lines += ["", esc(product.description)]
    lines += ["", buyer_price(product)]
    guarantee = warranty(product.name)
    if guarantee:
        lines.append(f"🛡️ Bảo hành: <b>{guarantee}</b>")
    ask = ASK_OK_LATER if asked == "ok" and product.pay_later else _ASK_LINES[asked]
    if asked == "ok":
        ask += "\n" + ASK_CONTACT_LINE
    return "\n".join([*lines, f"💼 Số dư của bạn: {vnd(balance)}", "", ask, "", contact_note(product)])


def contact_text(order: Order) -> str:
    """Tin soạn sẵn trong ô chat với shop khi khách bấm nút liên hệ."""
    paid = "đặt" if order.status in (UNPAID, MADE) else "thanh toán"
    return f"Chào shop, mình đã {paid} đơn {order.ref}: {order.product_name} ({vnd(order.total)})."


BY_HAND = "Nguồn làm tay, thường 30 phút đến 24 giờ. Xong bot nhắn bạn ngay."


def needs_note(product: Product) -> str:
    """Dòng báo trước ở thẻ món nâng chính chủ (PLAN-284)."""
    what = "email" if product.needs == EMAIL else "số điện thoại đăng ký tài khoản"
    return f"👤 Nâng thẳng trên tài khoản của bạn: chỉ cần <b>{what}</b>, không cần mật khẩu.\n⏱ {BY_HAND}"


def price_line(row: PriceRow, current_global: Markup) -> str:
    rule = f"🔒 {markup_label(row.own)}" if row.own else markup_label(current_global, row.supplier)
    return (f"{icon(row.name)} {esc(row.name)}\n"
            f"   {supplier_label(row.supplier)} {vnd(row.base)} → <b>{vnd(row.price)}</b> ({rule}) · lãi {vnd(row.price - row.cost)}")


FIND_MAX = 20


# ---------- khách gõ tên món, hẹn báo có hàng (PLAN-293) ----------

SEARCH_MAX = 8
_FILLER = set("gia bao nhieu mua ban co khong ko k kh shop oi con hang cho minh em anh chi ad admin tai khoan acc tk cai goi nhe nha "
              "a ah voi la can muon hoi xin loai nao re nhat de duoc dc hok hk va the thi lay tim kiem xem i want buy have price "
              "do bot them nua roi chua day vay hanh lau".split())
_COMMON = {"pro", "plus", "thang", "ngay", "nam", "tai", "moi", "loai", "full", "slot", "link", "premium", "hang", "goc", "month"}


def _search_text(text: str) -> str:
    return re.sub(r"\b(chat|cap)\s+(gpt|cut)\b", r"\1\2", _plain(unicodedata.normalize("NFKC", text)))


def search(products: list[Product], text: str) -> tuple[list[Product], bool]:
    """Món khớp câu khách gõ, và khách có gõ đúng kiểu tên món không (mọi chữ đều khớp).
    Câu hỏi dài có nhắc tên món thì trả các món được nhắc, kèm False."""
    words = [w for w in re.findall(r"[a-z0-9$]+", _search_text(text)) if w not in _FILLER]
    shelves = {p.id: set(re.findall(r"[a-z0-9$]+", _search_text(f"{p.name} {nice_name(p.name)}"))) for p in products}

    def has(shelf: set[str], word: str) -> bool:
        return word in shelf or (len(word) >= 3 and any(s.startswith(word) for s in shelf))

    def matching(wanted: list[str]) -> list[Product]:
        found = [p for p in products if all(has(shelves[p.id], w) for w in wanted)]
        return sorted(found, key=lambda p: (not sellable(p), p.price, p.id))

    if not any(len(w) >= 2 and not w.isdigit() for w in words):
        return [], False
    if found := matching(words):
        return found, True
    known = [w for w in words if len(w) >= 3 and not w.isdigit() and w not in _COMMON and any(has(s, w) for s in shelves.values())]
    return (matching(known) or matching(known[:1]) if known else []), False  # không món nào đủ mọi chữ: theo chữ đầu tiên


def search_result(text: str, count: int) -> str:
    more = f", hiện {SEARCH_MAX} món đầu" if count > SEARCH_MAX else ""
    return f"🔎 <b>{count} món</b> khớp «{esc(text[:60])}»{more}. Bấm để xem và mua:"


WAIT_BUTTON, WAITING_BUTTON = "🔔 Báo tôi khi có hàng", "🔕 Bỏ hẹn báo món này"
WAIT_SAVED, WAIT_DROPPED = "Đã hẹn. Có hàng là bot nhắn bạn ngay.", "Đã bỏ hẹn báo món này."


def back_in_stock(product: Product) -> str:
    return f"🔔 <b>Món bạn hẹn đã có hàng</b>\n\n{icon(product.name)} <b>{esc(nice_name(product.name))}</b>\n{buyer_price(product)}\n🗄️ Còn: <b>{product.stock}</b>"


def find_products(products: list[Product], text: str) -> list[Product]:
    """Món có đủ mọi từ khách gõ (hoặc đúng số #id). Đang bán đứng trước, rồi giá tăng dần."""
    words = _plain(text).split()
    exact = text.strip().removeprefix("#")
    found = [p for p in products if words and (str(p.id) == exact or all(w in _plain(p.name) for w in words))]
    return sorted(found, key=lambda p: (not p.active, not sellable(p), p.price))


def found_product_button(product: Product) -> str:
    state = "ngừng" if not product.available else "ẩn" if not product.active else "hết" if not sellable(product) else "bán"
    mark = supplier_icon(product.supplier) if product.upstream_id is not None else "🤝"
    return f"{mark} {product.name[:34]} · {vnd(product.price)} · {state}"


def admin_found(text: str, count: int) -> str:
    more = f" Hiện {FIND_MAX} món đầu, gõ thêm chữ để lọc." if count > FIND_MAX else ""
    return f"🔎 «{esc(text[:60])}»: {count} món.{more}\n\nGõ tên khác để tìm tiếp."


def welcome(shop_name: str, auto: bool) -> str:
    last = "Tiền vào là bot gửi hàng ngay." if auto else "Shop xác nhận tiền xong là bot gửi hàng."
    return (f"Chào mừng bạn đến <b>{esc(shop_name)}</b>!\n\n"
            f"1. Bấm {MENU_SHOP}, chọn món.\n2. Quét QR bằng app ngân hàng.\n3. {last}")


def support(telegram: str, zalo: str) -> str:
    lines = ["☎️ <b>Hỗ trợ khách hàng</b>", ""]
    if telegram:
        lines.append(f"Telegram: {esc(telegram)}")
    if zalo:
        lines.append(f"Zalo: {esc(zalo)}")
    if not telegram and not zalo:
        lines.append("Nhắn admin shop để được hỗ trợ.")
    lines += ["", "Vui lòng gửi kèm <b>mã đơn hàng</b> (ví dụ AIS-AB12, xem ở 🧾 Đơn hàng) để được hỗ trợ nhanh nhất."]
    return "\n".join(lines)


NOTIFY_OFF_DONE = "Đã tắt báo hàng mới. Bật lại ở 👤 Ví & tài khoản."
CALLBACK_DONE = ("✅ Đã báo admin. Admin sẽ nhắn bạn qua Telegram sớm nhất có thể.\n"
                 "Mỗi ngày nhờ được 1 lần; cần gấp thì nhắn thẳng liên hệ ở ☎️ Hỗ trợ.")
CALLBACK_ALREADY = "Hôm nay bạn đã nhờ admin rồi, admin sẽ nhắn bạn sớm. Cần gấp thì nhắn thẳng liên hệ ở ☎️ Hỗ trợ."


# ---------- mời món giá trị (PLAN-292) ----------

def upsell_button(product: Product) -> str:
    """Tên cắt ngắn để giá luôn hiện trên điện thoại."""
    return f"💡 Xem thêm: {short_name(product.name, 24)} · {vnd(product.price)}"


def upsell_switch(on: bool) -> str:
    return "💡 Tắt mời món giá trị" if on else "💡 Bật mời món giá trị"


def upsell_report(r: Report) -> str:
    return (f"💡 <b>KẾT QUẢ MỜI MÓN GIÁ TRỊ SAU 14 NGÀY</b>\n\nĐã mời <b>{r.shown}</b> lần, {r.users} khách\n"
            f"Khách bấm xem: <b>{r.opened}</b>\nMua đúng món được mời trong 7 ngày: <b>{r.bought}</b> đơn, lãi <b>{vnd(r.profit)}</b>\n\n"
            f"Đơn từ 50.000đ: 14 ngày trước <b>{r.big_before}</b> → từ lúc bật <b>{r.big_after}</b>")


# ---------- món thay khi hết hàng (PLAN-291) ----------

def standin_opened(main: Product, product: Product) -> str:
    return (f"🔁 <b>Hết hàng, bot đã mở món thay</b>\n\n❌ {esc(main.name)} (#{main.id}) · {vnd(main.price)} · {supplier_label(main.supplier)}\n"
            f"✅ <b>{esc(product.name)}</b> (#{product.id}) · <b>{vnd(product.price)}</b> · {supplier_label(product.supplier)}\n"
            f"Lãi {vnd(product.price - (product.cost or 0))} · còn {product.stock} · {fill.warranty(product.name)}\n\n"
            "Món cũ có hàng lại thì bot tự cất món này.")


def standin_closed(product: Product) -> str:
    return f"↩️ Bot đã cất món thay <b>{esc(product.name)}</b> (#{product.id}) vì món cũ có hàng lại, hoặc chính nó đã hết."


def standin_decided(product: Product, keep: bool) -> str:
    return (f"📌 Giữ bán <b>{esc(product.name)}</b>, bot không tự cất nữa." if keep
            else f"🙈 Đã ẩn <b>{esc(product.name)}</b>, bot không tự mở lại nữa.")


def instead_button(product: Product) -> str:
    return "👉 " + product_button(product)

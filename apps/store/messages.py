"""Câu chữ bot bán hàng. Mọi chuỗi do người dùng/admin nhập đều đi qua esc() trước khi vào HTML."""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone

from store import fill, pricing
from store.customer_input import EMAIL
from store.db import ICT, MADE, MAX_OFF_BPS, UNPAID, ApiKey, Coupon, Order, Product, SoldOrder, StoreError, Topup, User
from store.pricing import FEE_FROM_VND, SMALL_ORDER, Markup, PriceRow, Projection
from store.suppliers import FATCAT
from store.suppliers import icon as supplier_icon
from store.suppliers import label as supplier_label
from store.upsell import Report

BOT_COMMANDS = [
    ("start", "🚀 Khởi động bot"),
    ("menu", "📍 Mở menu chính"),
    ("support", "☎️ Liên hệ hỗ trợ"),
    ("supportadmin", "🆘 Nhờ admin nhắn cho tôi (1 lần/ngày)"),
    ("huy", "Huỷ thao tác đang làm"),
]

# Bàn phím cố định dưới ô chat: khách không rành công nghệ chỉ cần bấm, không phải gõ lệnh.
# Nút ở đây và nút trong tin dùng CHUNG tên, khách khỏi phải nhớ hai bộ.
MENU_SHOP = "🛒 Mua hàng"
MENU_ORDERS = "🧾 Đơn hàng"
MENU_ACCOUNT = "👤 Ví & tài khoản"
MENU_SUPPORT = "☎️ Hỗ trợ"
MENU_ADMIN = "⚙️ Quản lý shop"
# Bàn phím cũ còn nằm trên máy khách tới lần /start sau: chữ cũ vẫn phải chạy.
MENU_OLD = {"🛒 Mua sản phẩm": MENU_SHOP, "📦 Đơn hàng của tôi": MENU_ORDERS, "👤 Hồ sơ": MENU_ACCOUNT, "🎁 Ví": MENU_ACCOUNT}
MENU_PLACEHOLDER = "📍 Vui lòng chọn menu:"
ADMIN_COMMANDS = BOT_COMMANDS + [("admin", "Quản lý shop")]

# Tin quá dài thì gửi hàng dạng file .txt (giới hạn tin Telegram 4096 ký tự).
INLINE_ITEMS_MAX_CHARS = 3500
# Một món dài (token / cookie đăng nhập, vd Muse 4B 1.590–4.747 ký tự) cũng gửi file: dán vào tin khó chép đủ.
# Hàng thường (tài khoản|mật khẩu, link) dài tối đa ~150 ký tự.
INLINE_ITEM_MAX_CHARS = 500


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


# ---------- danh mục (khách chọn nhóm trước rồi mới chọn món) ----------

@dataclass(frozen=True)
class Category:
    key: str  # nằm trong callback `cat:<key>`, đừng đổi
    label: str
    emoji: str
    keywords: tuple[str, ...] = ()


# Từ khoá nào đứng SỚM NHẤT trong tên thì quyết định nhóm («Muse AI 1B - Gmail» là Muse, «Gmail sẵn trial GPT» là
# mail). Thứ tự từ khoá trong nhóm cũng là thứ tự xếp món: cùng hãng đứng cạnh nhau.
CATEGORIES = (
    Category("gpt", "ChatGPT & Codex", "🤖", ("chatgpt", "openai", "gpt", "codex")),
    Category("claude", "Claude", "🔶", ("claude",)),
    Category("gemini", "Gemini", "✨", ("gemini", "google one")),
    Category("muse", "Muse AI", "🧠", ("muse",)),
    Category("ai", "Grok & AI khác", "⚡", ("grok", "cursor", "perplexity", "dola")),
    Category("api_claude", "API Claude", "🔌", ()),
    Category("api_codex", "API Codex", "🔌", ()),
    Category("api_ai", "API Grok, Cursor", "🔌", ()),
    Category("api_deepseek", "API DeepSeek", "🔌", ("deepseek",)),
    Category("design", "Thiết kế & ảnh", "🎨", ("canva", "adobe", "photoshop", "meitu", "xingtu", "wink", "openart")),
    Category("video", "Video & giọng nói", "🎬", ("capcut", "veo", "kling", "higgsfield", "heygen", "elevenlabs")),
    Category("office", "Office & phần mềm", "💼", ("office", "microsoft", "ms365", "copilot", "windows", "zoom", "autodesk",
                                                  "duolingo")),
    Category("vpn", "VPN & Proxy", "🛡", ("express", "hma", "nord", "proton", "surfshark", "vpn", "proxy")),
    Category("mail", "Gmail, Outlook", "📧", ("gmail", "outlook", "hotmail")),
    Category("fun", "Phim & nhạc", "🍿", ("netflix", "youtube", "spotify", "galaxy play", "fpt play", "vieon", "tv360")),
    Category("facebook", "Facebook, TikTok", "📘", ("page facebook", "page fb", "fanpage", "clone", "tiktok", "gpm")),
    Category("other", "Khác", DEFAULT_ICON),
)
# Credit API là khoá để gọi máy, không phải tài khoản đăng nhập: đứng nhóm riêng kẻo khách mua nhầm.
# API Muse ở lại nhóm Muse AI: chỉ có vài món, khách tìm Muse là vào đó.
_ONE_BRAND = {"gpt"}  # mọi từ khoá là cùng một hãng: xếp thẳng theo giá, không tách «ChatGPT» với «GPT»
_API_GROUP = {"claude": "api_claude", "gpt": "api_codex", "ai": "api_ai"}
GROUP_FROM = 9  # ít món hơn thì hiện thẳng danh sách, khỏi bắt khách bấm thêm một lần


def _placed(name: str) -> tuple[Category, int]:
    """(nhóm, thứ tự hãng trong nhóm) theo từ khoá đứng sớm nhất trong tên; không khớp → nhóm cuối."""
    lowered = re.sub(r"\bchat\s+gpt", "chatgpt", unicodedata.normalize("NFKC", name).lower())
    found = [(at, -len(word), number, rank) for number, c in enumerate(CATEGORIES) for rank, word in enumerate(c.keywords)
             if (at := lowered.find(word)) >= 0]
    if not found:
        return CATEGORIES[-1], 0
    _, _, number, rank = min(found)
    group = CATEGORIES[number]
    if group.key in _API_GROUP and re.search(r"\bapi\b", lowered):
        return next(c for c in CATEGORIES if c.key == _API_GROUP[group.key]), number * 100 + rank
    return group, 0 if group.key in _ONE_BRAND else rank


def _shelf_order(product: Product) -> tuple:
    """Còn hàng trước, cùng hãng cạnh nhau; nhóm API gói dài ngày trước; rồi giá tăng dần."""
    group, rank = _placed(product.name)
    days = 0
    if group.key.startswith("api_") and (term := re.search(r"(\d+) (ngày|tháng)", nice_name(product.name))):
        days = int(term[1]) * (30 if term[2] == "tháng" else 1)
    return not sellable(product), rank, -days, product.price


def category_of(name: str) -> Category:
    return _placed(name)[0]


def sellable(product: Product) -> bool:
    return product.contact_only or product.stock > 0


def by_category(products: list[Product]) -> list[tuple[Category, list[Product]]]:
    """Các nhóm có món, đúng thứ tự CATEGORIES; trong nhóm: còn hàng trước, cùng hãng đứng cạnh nhau, rồi giá tăng dần."""
    groups: dict[str, list[Product]] = {}
    for p in products:
        groups.setdefault(category_of(p.name).key, []).append(p)
    return [(c, sorted(groups[c.key], key=_shelf_order)) for c in CATEGORIES if c.key in groups]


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


def icon_id(name: str) -> str | None:
    """custom_emoji_id logo hãng cho nút bấm (None = chưa gắn logo)."""
    brand = brand_of(name)
    return CUSTOM_ICONS.get(brand.key) if brand else None


def icon(name: str, rich: bool = True) -> str:
    """Icon đặt trước tên sản phẩm trong tin HTML. rich=False: chỉ emoji thường (kênh, gửi hàng loạt)."""
    brand = brand_of(name)
    if brand is None:
        return category_of(name).emoji  # mail 📧, VPN 🛡…; không rõ nhóm → 📦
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
        "contact_only": "Món này shop làm trực tiếp, chỉ mua được trong bot.",
        "out_of_stock": f"Không đủ hàng: chỉ còn {info.get('available', 0)}.",
        "shop_closed": "Shop đang tạm nghỉ, chưa nhận đơn. Thử lại khi shop mở cửa.",
        "vendor_reserved": "Shop đang xử lý một đơn thanh toán. Vui lòng thử lại sau; ví chưa bị trừ.",
        "insufficient_balance": (
            f"Số dư không đủ: cần {vnd(info.get('need', 0))}, bạn có {vnd(info.get('balance', 0))}."
        ),
        "bad_quantity": "Số lượng không hợp lệ.",
        "need_input": "Món này cần email hoặc số điện thoại của bạn trước khi mua.",
        "bad_price": "Giá phải lớn hơn 0.",
        "bad_amount": "Số tiền không hợp lệ.",
        "user_not_found": "Không tìm thấy người này. Họ cần bấm /start bot trước.",
        "topup_not_found": "Không tìm thấy yêu cầu nạp.",
        "price_changed": PRICE_CHANGED,
        "coupon_bad": "Mã giảm giá không đúng.",
        "coupon_expired": "Mã giảm giá này đã hết hạn.",
        "coupon_other": "Mã giảm giá này chỉ dùng cho món khác.",
        "coupon_out": "Mã giảm giá này đã hết lượt.",
        "coupon_used": "Bạn đã dùng mã giảm giá này rồi.",
        "coupon_held": "Mã giảm giá đang giữ cho mã QR bạn chưa trả. Huỷ mã QR đó trước, hoặc trả tiền theo mã đó.",
        "coupon_no_gain": "Món này đang có giá tốt bằng hoặc hơn mã giảm giá, mã chưa bị trừ lượt.",
    }.get(exc.code, f"Lỗi: {exc.code}")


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


def ict_time(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(ICT).strftime("%H:%M ngày %d/%m")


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


# Ký hiệu bảo hành trong tên món FatCat → câu khách đọc hiểu. Không khớp ký hiệu nào thì không hiện dòng bảo hành.
_WARRANTY_RULES = (
    (re.compile(r"\bKBH\b|\(NW\)|không bảo hành", re.I), lambda m: "không có"),
    (re.compile(r"\bBHF\b|\(FW\)", re.I), lambda m: "suốt thời hạn gói (điều kiện xem mô tả)"),
    (re.compile(r"\bBH\s*(\d+)\s*D\b", re.I), lambda m: f"{m.group(1)} ngày"),
    (re.compile(r"\bBH\s*(\d+)\s*H\b", re.I), lambda m: f"{m.group(1)} giờ sau khi nhận"),
    (re.compile(r"\bBH\s*(\d+)\s*(ngày|tháng|năm)\b", re.I), lambda m: f"{m.group(1)} {m.group(2).lower()}"),
    (re.compile(r"\bBH\s*(\d+)\s*giờ\b", re.I), lambda m: f"{m.group(1)} giờ sau khi nhận"),
    (re.compile(r"\(W(\d+)D\)", re.I), lambda m: f"{m.group(1)} ngày"),
    (re.compile(r"\(W(\d+)H\)", re.I), lambda m: f"{m.group(1)} giờ sau khi nhận"),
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


# Mã bảo hành đã có dòng 🛡️ riêng trên thẻ món nên bỏ khỏi tên; chỉ bỏ đúng những mã `warranty` đọc được.
_CODE_IN_NAME = re.compile(r"[(<\[]\s*(?:FW|NW|BHF|KBH|W\d+[HD]|BH\s*\d+\s*[DHp])\s*[)>\]]|\b(?:BHF|KBH|BH\s*\d+\s*[DHp])\b", re.I)
_DAYS = re.compile(r"[(<]?\b(\d+(?:-\d+)?)\s*(?:D|Days?)\b[)>]?", re.I)
_MONTHS = re.compile(r"[(<]?\b(\d+)(?:M|TH)\b[)>]?(?!\s*(?:credit|token|context))", re.I)  # «10M Credit» là 10 triệu
BUTTON_NAME_MAX = 30
LOW_STOCK = 10  # còn ít hơn mới ghi số lượng lên nút


_SHOUT = 0.7  # từ tỉ lệ chữ HOA này trở lên thì viết lại cho dễ đọc
_UPPER = {"ai", "vpn", "api", "gpt", "hma", "cdk", "tk", "vip", "svip", "imap", "pop3", "graph", "us", "pc", "otp"}
_BRAND_CASE = {"chatgpt": "ChatGPT", "capcut": "CapCut", "ggpay": "GGPay", "elevenlabs": "ElevenLabs", "tiktok": "TikTok",
               "openart": "OpenArt", "heygen": "HeyGen", "youtube": "YouTube", "wink": "Wink", "androi": "Android",
               "vip": "VIP", "muse": "Muse", "slot": "Slot", "pro": "Pro", "team": "Team"}
_BRAND_WORD = re.compile(r"\b(?:" + "|".join(_BRAND_CASE) + r")\b", re.I)
_TITLE = {"muse", "canva", "claude", "gemini", "grok", "cursor", "zoom", "gmail", "hotmail", "outlook", "netflix", "slot", "key",
          "pro", "plus", "team", "business", "premium", "android", "windows", "office", "microsoft", "copilot", "facebook"}


def _calm(text: str) -> str:
    """«SLOT CANVA PRO 1 THÁNG» → «Slot Canva Pro 1 tháng». Tên viết bình thường thì giữ nguyên."""
    letters = [c for c in text if c.isalpha()]
    if not letters or sum(c.isupper() for c in letters) / len(letters) < _SHOUT:
        return text

    def word(match: re.Match) -> str:
        low = match[0].lower()
        if low in _UPPER or re.fullmatch(r"\d+[bkmt]|2fa", low):
            return low.upper()
        return _BRAND_CASE.get(low) or (low.capitalize() if low in _TITLE else low)

    calm = re.sub(r"\w+", word, text)
    return calm[:1].upper() + calm[1:]


def nice_name(name: str) -> str:
    """Tên món cho khách đọc: bỏ mã bảo hành và hình trang trí, 1M → 1 tháng, 7D → 7 ngày, bớt IN HOA. Màn admin giữ tên gốc."""
    plain = "".join(" " if unicodedata.category(c) in {"So", "Cf"} or c == "\ufe0f" else c for c in unicodedata.normalize("NFKC", name))
    text = _calm(_CODE_IN_NAME.sub(" ", plain))
    text = _MONTHS.sub(r"\1 tháng", _DAYS.sub(r"\1 ngày", text))
    text = _BRAND_WORD.sub(lambda m: _BRAND_CASE[m[0].lower()], text)
    text = re.sub(r"(\d\s*)(Tháng|Ngày|Năm)\b", lambda m: m[1] + m[2].lower(), text)
    text = re.sub(r"\(?\bBH\s*\d+\s*(?:ngày|giờ|tháng|năm)\b\)?", " ", text, flags=re.I)  # đã có dòng bảo hành riêng
    text = re.sub(r"\s+", " ", text).replace("( ", "(").replace(" )", ")").replace(" :", ": ").replace("  ", " ")
    return text.strip(" -–·|") or name


_CREDIT = re.compile(r"^(\d+[MB]) Credit API (.+?) (\d+ (?:ngày|tháng|năm))$")
_TERM = re.compile(r"(?:hạn )?(\d+(?:-\d+)? (?:ngày|tháng|năm)|vĩnh viễn|live \d+[–-]\d+T)$", re.I)
# Chỉ rút khi tên dài quá nút, từng bước một, dừng ngay khi vừa: phần ít giúp khách chọn món bỏ trước.
_SHORTER = (
    (re.compile(r"^(?:\(auto add\)|loại mới|hot\.|vip(?: \d+)?\.)\s*", re.I), ""),
    (re.compile(r"\s*[\[(](?:graph api|imap/pop3|imap/pop3/graph api|graph/imap/pop3|android/pc/ios|có 1080p|chưa redeem mã)[\])]", re.I), ""),
    (re.compile(r"^(Higgsfield) (\d+) video (.+?) (?:hạn )?(\d+ (?:ngày|tháng))$"), r"\1 \3 ×\2 \4"),
    (re.compile(r"\bhạn (?=\d)|\bTạo (?=\d)|\s*\bfviainboxes\.com|\s*\bbảo hành full$", re.I), ""),
    (re.compile(r"\+ (?:gg )?5tb(?: drive)?\b", re.I), "5TB"),
    (re.compile(r"\s*\|\s*(?!live)", re.I), " "), (re.compile(r"\s+[-·|]\s+"), " "),
    (re.compile(r"\bchat ?gpt\b", re.I), "GPT"), (re.compile(r"\bMicrosoft Office\b"), "Office"),
    (re.compile(r"\bAntigravity model new\b", re.I), "Antigravity"), (re.compile(r"\s*\bchính chủ\b|\s*\bBH Login$", re.I), ""),
)


def short_name(name: str, room: int = 0, term: bool = True) -> str:
    """Tên món trên nút. Dài quá `room` thì rút bớt chữ phụ rồi mới cắt giữa, luôn chừa lại thời hạn gói ở cuối.
    `term` = False: nút đã có chữ phân biệt khác, nhường chỗ cho phần đầu của tên."""
    room = room or BUTTON_NAME_MAX
    text = nice_name(name)
    credit = _CREDIT.match(text)
    if credit:  # cả họ món này chỉ khác nhau ở dung lượng và thời hạn: để hai thứ đó đứng cạnh nhau
        text = f"API {credit[2]} {credit[1]} · {credit[3]}"
    for pattern, new in _SHORTER:
        if len(text) <= room:
            return text
        text = pattern.sub(new, text).strip()
    if len(text) <= room:
        return text
    found = _TERM.search(text)
    if found and not term:
        text, found = text[:found.start()].strip(), None
        if len(text) <= room:
            return text
    tail = f"… {found[1].lower() if found[1][0].isupper() else found[1]}" if found else "…"
    head = text[:found.start()] if found else text
    cut = head[:room - len(tail)]
    if len(head) > len(cut) and " " in cut and not head[len(cut)].isspace():
        whole = cut[:cut.rindex(" ")]
        cut = whole if len(whole) >= len(cut) - 8 else cut  # đừng bỏ dở giữa chữ, trừ khi mất quá nhiều
    return re.sub(r"\s+\d+$", "", cut.rstrip(" -·|,.:(+")) + tail


def _loses_words(name: str) -> bool:
    """Tên trên nút bị rút bớt chữ (họ «Credit API» chỉ đổi cách viết, không mất gì)."""
    text = nice_name(name)
    return len(text) > BUTTON_NAME_MAX and not _CREDIT.match(text)


def short_warranty(name: str) -> str:
    """Bảo hành viết gọn cho nút: «BH 20 ngày», «BH full», «không BH»; tên không ghi thì rỗng."""
    value = fill.describe(name)["warranty"] or ""
    if value in {"fw", "bhf", "full"}:
        return "BH full"
    if value in {"kbh", "nw"}:
        return "không BH"
    number = re.search(r"(\d+)([hd])$", value)
    if number:
        return f"BH {number[1]} {'ngày' if number[2] == 'd' else 'giờ'}"
    words = re.search(r"\bBH\s*(\d+)\s*(ngày|giờ|tháng|năm)\b", name, re.I)
    return f"BH {words[1]} {words[2].lower()}" if words else ""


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


BY_HAND = "Nguồn làm tay, thường 30 phút đến 24 giờ. Xong bot nhắn bạn ngay."


def needs_note(product: Product) -> str:
    """Dòng báo trước ở thẻ món nâng chính chủ (PLAN-284)."""
    what = "email" if product.needs == EMAIL else "số điện thoại đăng ký tài khoản"
    return f"👤 Nâng thẳng trên tài khoản của bạn: chỉ cần <b>{what}</b>, không cần mật khẩu.\n⏱ {BY_HAND}"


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


# ---------- kênh ----------

def restock_announcement(product: Product, added: int) -> str:
    if product.contact_only:
        return (f"🆕 <b>{esc(product.name)}</b>\n{buyer_price(product)}\n"
                "🤝 Shop làm trực tiếp: hỏi shop còn hàng trong bot, shop xác nhận rồi mới thanh toán.")
    return (
        "🆕 <b>HÀNG MỚI VỀ!</b>\n\n"
        f"{icon(product.name, rich=False)} <b>{esc(product.name)}</b>\n"
        f"➕ Thêm: <b>{added}</b>\n"
        f"🗄️ Tồn kho hiện tại: <b>{product.stock}</b>\n"
        f"{buyer_price(product)}"
    )


def bulk_restock_announcement(products: list[Product]) -> str:
    return (f"🆕 <b>HÀNG MỚI VỀ: {len(products)} MÓN</b>\n\n"
            + _names([f"{esc(p.name)}: <b>{price_tag(p)}</b>" for p in products]))


# ---------- khuyến mãi có hạn (PLAN-268) ----------

PROMO_PRESETS = ("p1000", "p2000", "p3000", "p5000")
PROMO_HOURS = (3, 6, 12, 24, 72, 168)


def promo_hours(hours: int) -> str:
    return f"{hours} giờ" if hours < 24 else f"{hours // 24} ngày"


def promo_code_ok(code: str) -> bool:
    value = int(code[1:]) if re.fullmatch(r"[pg]\d{1,9}", code or "") else 0
    return 0 < value <= MAX_OFF_BPS if code[:1] == "p" else value > 0


def parse_promo(text: str) -> str | None:
    """"20%" → giảm 20% · "1500" / "1,5k" → giá khuyến mãi 1.500đ."""
    raw = (text or "").strip()
    if raw.endswith("%"):
        bps = parse_percent(raw, MAX_OFF_BPS)
        code = f"p{bps}" if bps else ""
    else:
        code = f"g{parse_amount(raw) or 0}"
    return code if promo_code_ok(code) else None


def promo_error(product: Product, price: int) -> str | None:
    """`product` theo giá thường. None = đặt được."""
    floor = ctv_floor(product)
    if price >= product.price:
        return f"Giá khuyến mãi phải thấp hơn giá đang bán ({vnd(product.price)})."
    if price <= floor:
        return f"Mức này bán không còn lãi: giá vốn {vnd(floor)}. Chọn mức giảm ít hơn."
    return None


def admin_promo(product: Product, promo: Product | None) -> str:
    """Màn chọn mức giảm. `product` theo giá thường, `promo` là món đang khuyến mãi (nếu có)."""
    floor = ctv_floor(product)
    text = (f"🔥 <b>KHUYẾN MÃI</b> · {icon(product.name)} {esc(product.name)}\n\n"
            f"Giá thường: <b>{vnd(product.price)}</b>" + (f" · vốn {vnd(floor)}" if floor else "") + "\n")
    if promo:
        text += (f"Đang chạy: <b>{vnd(promo.price)}</b> ({promo_off(promo)}), tới {ict_time(promo.promo_until)}.\n"
                 "Chọn mức mới bên dưới là thay đợt đang chạy.\n")
    return text + "\nChọn mức giảm:"


def ask_promo(product: Product) -> str:
    floor = ctv_floor(product)
    return (f"✍️ <b>{esc(product.name)}</b> đang bán {vnd(product.price)}.\n\n"
            "Gõ <b>giá khuyến mãi</b>, ví dụ <code>1500</code>, hoặc <b>phần trăm giảm</b>, ví dụ <code>20%</code>."
            + (f"\nPhải cao hơn giá vốn {vnd(floor)}." if floor else "") + " Gõ /huy để thôi.")


def admin_promo_time(product: Product, price: int) -> str:
    return f"🔥 {esc(product.name)}: {vnd(product.price)} → <b>{vnd(price)}</b>\n\nChạy trong bao lâu?"


def admin_promo_confirm(product: Product, price: int, hours: int, can_announce: bool, loses_stock: bool = False) -> str:
    """`loses_stock`: ở giá này nguồn dự phòng không còn đủ lãi tối thiểu nên món thành hết hàng."""
    floor = ctv_floor(product)
    return (f"🔥 <b>Xem lại khuyến mãi</b>\n\n{icon(product.name)} {esc(product.name)}\n"
            f"Giá: {vnd(product.price)} → <b>{vnd(price)}</b>\n"
            + (f"Lãi mỗi món: {vnd(product.price - floor)} → <b>{vnd(price - floor)}</b>\n" if floor else "")
            + f"Thời gian: <b>{promo_hours(hours)}</b> kể từ lúc bấm, hết giờ tự về giá thường.\n\n"
            + ("⚠️ Ở giá này món sẽ hiện <b>hết hàng</b>: nguồn chính đang hết, nguồn dự phòng không còn đủ lãi tối thiểu. "
               "Chọn mức giảm ít hơn, hoặc hạ lãi tối thiểu ở 🔁 Nguồn của món.\n\n" if loses_stock else "")
            + ("Chưa đổi gì cho tới khi anh bấm nút dưới." if can_announce else
               "Món đang hết hàng, đang ẩn hoặc shop đang nghỉ nên chưa báo khách được."))


def promo_announcement(product: Product) -> str:
    return (f"🔥 <b>KHUYẾN MÃI</b>\n\n{icon(product.name, rich=False)} <b>{esc(product.name)}</b>\n"
            f"<s>{vnd(product.regular_price)}</s> → <b>{vnd(product.price)}</b> ({promo_off(product)})\n"
            f"⏰ Tới {ict_time(product.promo_until)}"
            + ("" if product.contact_only else f"\n🗄️ Còn: <b>{product.stock}</b>"))


def promo_ended(products: list[Product]) -> str:
    if len(products) == 1:
        return f"⏰ Hết giờ khuyến mãi: {esc(products[0].name)}. Giá đã về <b>{vnd(products[0].price)}</b>."
    return (f"⏰ Hết giờ khuyến mãi {len(products)} món, giá đã về như thường:\n"
            + _names([f"{esc(p.name)}: <b>{vnd(p.price)}</b>" for p in products]))


def _names(lines: list[str], limit: int = 12) -> str:
    more = f"\n… và {len(lines) - limit} món nữa" if len(lines) > limit else ""
    return "\n".join(f"• {x}" for x in lines[:limit]) + more


# ---------- giảm nhiều món một lúc (PLAN-269) ----------

BULK_PRESETS = ("p500", "p1000", "p1500", "p2000", "p3000", "p5000")


def admin_promo_hub(running: list[Product]) -> str:
    text = "🔥 <b>KHUYẾN MÃI</b>\n\n"
    text += (f"Đang chạy {len(running)} món:\n" + _names(
        [f"{esc(p.name)}: {vnd(p.regular_price)} → <b>{vnd(p.price)}</b>, tới {ict_time(p.promo_until)}" for p in running])
        if running else "Chưa có món nào đang khuyến mãi.")
    return text + ("\n\nChọn phạm vi để giảm nhiều món một lúc. Muốn giảm một món: mở món đó → 🔥 Khuyến mãi.")


def ask_bulk_promo(scope: str) -> str:
    return f"✍️ Giảm bao nhiêu phần trăm cho <b>{esc(scope)}</b>? Ví dụ <code>12%</code>. Gõ /huy để thôi."


def admin_bulk_promo(scope: str, code: str, hours: int, rows: list[tuple[Product, int]], skipped: list[Product],
                     replaced: int) -> str:
    """`rows`: (món theo giá thường, giá khuyến mãi)."""
    text = (f"🔥 <b>Xem lại: giảm {percent(int(code[1:]))} · {esc(scope)}</b>\n"
            f"Thời gian: <b>{promo_hours(hours)}</b> kể từ lúc bấm, hết giờ tự về giá thường.\n\n")
    if rows:
        text += f"<b>{len(rows)} món được giảm:</b>\n" + _names(
            [f"{esc(p.name)}: {vnd(p.price)} → <b>{vnd(price)}</b>"
             + (f" · lãi {vnd(price - ctv_floor(p))}" if ctv_floor(p) else "") for p, price in rows], PREVIEW_MAX_ROWS)
    else:
        text += "Không món nào giảm được mức này mà còn lãi. Chọn mức thấp hơn."
    if skipped:
        text += (f"\n\n<b>{len(skipped)} món giữ giá thường</b> (giảm nữa là hết lãi, hoặc mất nguồn dự phòng):\n"
                 + _names([esc(p.name) for p in skipped], 8))
    if replaced:
        text += f"\n\n{replaced} món đang có khuyến mãi khác sẽ đổi sang đợt này."
    return text + ("\n\nChưa đổi gì cho tới khi anh bấm nút dưới." if rows else "")


def bulk_promo_announcement(products: list[Product]) -> str:
    ready = [p for p in products if sellable(p)]
    return (f"🔥 <b>KHUYẾN MÃI {len(ready)} MÓN</b>\n\n" + _names(
        [f"{esc(p.name)}: <s>{vnd(p.regular_price)}</s> <b>{price_tag(p)}</b> ({promo_off(p)})" for p in ready])
        + f"\n\n⏰ Tới {ict_time(ready[0].promo_until)}")


# ---------- mã giảm giá (PLAN-269) ----------

COUPON_RE = re.compile(r"[A-Z0-9]{3,16}")
COUPON_BUTTON = "🎟 Nhập mã giảm giá"
ASK_COUPON = "🎟 Gõ mã giảm giá của bạn. Gõ /huy để thôi."
COUPON_MAX_USES, COUPON_MAX_DAYS = 10_000, 365
ASK_NEW_COUPON = (
    "🎟 <b>TẠO MÃ GIẢM GIÁ</b>\n\nGõ một dòng: <code>MÃ mức_giảm số_lượt số_ngày</code>\n\n"
    "<code>TET10 10% 50 7</code> = giảm 10%, 50 lượt, dùng trong 7 ngày\n"
    "<code>CHAO5K 5k 100 30</code> = giảm 5.000đ cho cả đơn\n\n"
    "Mã gồm 3–16 chữ không dấu hoặc số. Mỗi khách dùng một mã được một lần. Gõ /huy để thôi."
)


def coupon_code(text: str) -> str:
    """Khách gõ thường, gõ có khoảng trắng cũng nhận. Sai dạng trả chuỗi không khớp mã nào."""
    code = re.sub(r"\s+", "", text or "").upper()
    return code if COUPON_RE.fullmatch(code) else "?"


def coupon_level_ok(level: str) -> bool:
    found = re.fullmatch(r"([pv])(\d{1,8})", level or "")
    return bool(found) and 0 < int(found[2]) <= (MAX_OFF_BPS if found[1] == "p" else 5_000_000)


def parse_coupon(text: str) -> tuple[str, str, int, int] | None:
    """"TET10 10% 50 7" → (mã, mức, số lượt, số ngày)."""
    parts = (text or "").split()
    if len(parts) != 4 or not COUPON_RE.fullmatch(parts[0].upper()) or not all(x.isdigit() and x.isascii() for x in parts[2:]):
        return None
    level = f"p{parse_percent(parts[1], MAX_OFF_BPS) or 0}" if parts[1].endswith("%") else f"v{parse_amount(parts[1]) or 0}"
    uses, days = int(parts[2]), int(parts[3])
    if not coupon_level_ok(level) or not 0 < uses <= COUPON_MAX_USES or not 0 < days <= COUPON_MAX_DAYS:
        return None
    return parts[0].upper(), level, uses, days


def coupon_level(level: str) -> str:
    return f"giảm {percent(int(level[1:]))}" if level[0] == "p" else f"giảm {vnd(int(level[1:]))} mỗi đơn"


def coupon_applied(code: str, off: int) -> str:
    return f"🎟 Mã <b>{esc(code)}</b>: đã giảm {vnd(off)}"


def coupon_state(coupon: Coupon) -> str:
    if coupon.live:
        return "🟢 đang dùng được"
    return "⏹ đã dừng" if coupon.stopped else "⌛ hết lượt" if coupon.used >= coupon.max_uses else "⌛ hết hạn"


def coupon_button(coupon: Coupon) -> str:
    return f"{coupon_state(coupon)[0]} {coupon.code} · {coupon_level(coupon.level)} · {coupon.used}/{coupon.max_uses}"


def admin_coupons(coupons: list[Coupon]) -> str:
    live = sum(c.live for c in coupons)
    return ("🎟 <b>MÃ GIẢM GIÁ</b>\n\n" + (f"{live} mã đang dùng được. Bấm một mã để xem hoặc dừng." if coupons else "Chưa có mã nào.")
            + "\n\nKhi có mã dùng được, khách thấy nút «🎟 Nhập mã giảm giá» ở màn xác nhận mua.")


def admin_coupon(coupon: Coupon, only: Product | None = None) -> str:
    scope = f"Chỉ dùng cho: <b>{esc(only.name)}</b>" if only else "Dùng cho mọi món"
    return (f"🎟 <b>{coupon.code}</b> · {coupon_level(coupon.level)}\n{coupon_state(coupon)}\n{scope}\n\n"
            f"Đã dùng: <b>{coupon.used}/{coupon.max_uses}</b> lượt (gồm mã QR đang chờ trả)\n"
            f"Đã giảm cho khách: <b>{vnd(coupon.given)}</b>\nHạn: {ict_time(coupon.until)}")


def source_costs(rows: list[tuple[Product, bool]], price: int | None = None) -> str:
    """Giá vốn từng nguồn của món, kèm lãi nếu bán giá `price` (PLAN-282)."""
    lines = []
    for product, _ in rows:
        cost = product.cost if product.cost is not None else product.shop_cost
        if cost is None:
            continue
        gain = "" if price is None else f" · lãi {vnd(price - cost)}" if price >= cost else " · ⚠️ vốn cao hơn giá này"
        who = supplier_label(product.supplier) if product.upstream_id is not None else "Shop"
        lines.append(f"• {who}: vốn <b>{vnd(cost)}</b>{gain} · còn {product.stock}")
    return "\n".join(lines) or "• Món này chưa ghi giá vốn"


def admin_quick_note(product: Product, rows: list[tuple[Product, bool]]) -> str:
    return f"\n\n👑 <b>Chỉ admin thấy</b>\n{source_costs(rows, product.price)}"


DEAR_SOURCE_NOTE = ("Bot lấy ở nguồn có vốn không cao hơn giá này. Các nguồn đó hết hàng thì khách thấy giá bằng vốn "
                    "nguồn còn lại, không bán lỗ.")


def admin_item_coupon_confirm(code: str, level: str, uses: int, days: int, product: Product, price: int,
                              sources: list[tuple[Product, bool]]) -> str:
    return (f"🎟 <b>Xem lại mã {code}</b>\n\nChỉ dùng cho: <b>{esc(product.name)}</b>\n"
            f"Mức: <b>{coupon_level(level)}</b>, mua 1 món: {vnd(product.regular_price or product.price)} → <b>{vnd(price)}</b>\n"
            f"Số lượt: <b>{uses}</b>, mỗi khách một lần\nHạn: <b>{days} ngày</b> kể từ lúc tạo\n\n"
            f"{source_costs(sources, price)}\n\n<i>{DEAR_SOURCE_NOTE}</i>")


ASK_COUPON_ITEM = "🎯 Mã này dùng cho món nào? Gõ tên món, ví dụ <code>500$ claude</code>. Gõ /huy để thôi."


# ---------- giá riêng cho một khách (PLAN-282) ----------

def _own_state(once: bool) -> str:
    return "cho 1 đơn" if once else "đến khi tắt"


def own_button(who: User | None, product: Product | None, price: int, once: bool) -> str:
    name = nice_name(product.name)[:22] if product else "món đã xoá"
    return f"{who.label if who else '?'} · {name} · {vnd(price)}" + (" · 1 đơn" if once else "")


def admin_own_list(product: Product | None, count: int, sources: list[tuple[Product, bool]]) -> str:
    if product is None:
        return ("🎁 <b>GIÁ RIÊNG CHO KHÁCH</b>\n\n" + (f"Đang có {count} giá riêng. Bấm để xem hoặc bỏ." if count else "Chưa có giá riêng nào.")
                + "\n\nMuốn đặt: gõ tên món ở nút bên dưới.")
    return (f"🎁 <b>GIÁ RIÊNG CHO KHÁCH</b>\n{esc(product.name)} · đang bán {vnd(product.regular_price or product.price)}\n\n"
            f"{source_costs(sources)}\n\n" + (f"Đang có {count} khách được giá riêng." if count else "Chưa có khách nào được giá riêng."))


def ask_own_who(product: Product) -> str:
    return (f"🎁 <b>{esc(product.name)}</b>\n\nCho khách nào? Bấm khách vừa vào bot bên dưới, hoặc gõ <code>@tênkhách</code> / ID Telegram. "
            "Khách phải từng mở bot. Gõ /huy để thôi.")


def ask_own_price(product: Product, who: User, sources: list[tuple[Product, bool]]) -> str:
    return (f"🎁 Giá riêng cho <b>{esc(who.label)}</b>\n{esc(product.name)} · đang bán {vnd(product.regular_price or product.price)}\n\n"
            f"{source_costs(sources)}\n\nGõ giá muốn bán cho khách này, ví dụ <code>175k</code>. Gõ /huy để thôi.")


def own_price_error(product: Product, price: int | None, sources: list[tuple[Product, bool]]) -> str | None:
    if not price or price <= 0:
        return "Chưa hiểu giá. Gõ ví dụ <code>175k</code> hoặc <code>175000</code>."
    if price >= (product.regular_price or product.price):
        return f"Giá riêng phải thấp hơn giá đang bán ({vnd(product.regular_price or product.price)})."
    costs = [c for c in ((p.cost if p.cost is not None else p.shop_cost) for p, _ in sources) if c is not None]
    if costs and price < min(costs):
        return f"Giá này dưới vốn của mọi nguồn (rẻ nhất {vnd(min(costs))}), bán là lỗ."
    return None


def admin_own_confirm(product: Product, who: User, price: int, sources: list[tuple[Product, bool]]) -> str:
    return (f"🎁 <b>Xem lại giá riêng</b>\n\nKhách: <b>{esc(who.label)}</b>\nMón: <b>{esc(product.name)}</b>\n"
            f"Giá: {vnd(product.regular_price or product.price)} → <b>{vnd(price)}</b>\n\n{source_costs(sources, price)}\n\n"
            f"<i>{DEAR_SOURCE_NOTE}</i>")


def admin_own(product: Product, who: User, price: int, once: bool, sources: list[tuple[Product, bool]]) -> str:
    return (f"🎁 <b>{esc(who.label)}</b> đang được giá riêng\n\n{esc(product.name)}: <b>{vnd(price)}</b> ({_own_state(once)})\n"
            f"Giá thường: {vnd(product.regular_price or product.price)}\n\n{source_costs(sources, price)}")


def own_price_told(product: Product, price: int, once: bool) -> str:
    return (f"🎁 Shop có giá riêng cho bạn:\n<b>{esc(nice_name(product.name))}</b>: "
            f"<s>{vnd(product.regular_price or product.price)}</s> <b>{vnd(price)}</b>"
            + ("\nÁp dụng cho 1 đơn." if once else "") + "\n\nBấm nút bên dưới để mua, không cần nhập mã.")


def admin_coupon_confirm(code: str, level: str, uses: int, days: int, at_cost: list[Product]) -> str:
    text = (f"🎟 <b>Xem lại mã {code}</b>\n\nMức: <b>{coupon_level(level)}</b>\nSố lượt: <b>{uses}</b>, mỗi khách một lần\n"
            f"Hạn: <b>{days} ngày</b> kể từ lúc tạo\n\nDùng cho mọi món trong bot. Không cộng dồn với khuyến mãi hay giá CTV: "
            "khách được giá thấp nhất.")
    if at_cost:
        text += (f"\n\n⚠️ {len(at_cost)} món bán đúng giá vốn (không lãi, không lỗ) khi khách mua 1 món bằng mã này:\n"
                 + _names([esc(p.name) for p in at_cost], 10))
    return text


COUPON_TAKEN = "Tên mã này đã có rồi (kể cả mã cũ đã dừng). Chọn tên khác."


# ---------- hạ giá bán lâu dài (PLAN-269) ----------

def ask_sell_price(row: PriceRow) -> str:
    return (f"✍️ <b>{esc(row.name)}</b> đang bán {vnd(row.price)}, vốn {vnd(row.cost)}.\n\n"
            f"Gõ giá muốn bán, ví dụ <code>{max(row.price * 9 // 1000 * 100, row.cost + row.fee + 100)}</code>. "
            f"{sell_price_floor(row)} Gõ /huy để thôi.")


def sell_price_floor(row: PriceRow) -> str:
    fee = f" (gồm {vnd(row.fee)} phí SePay)" if row.fee else ""
    if row.base > row.cost:
        return f"Thấp nhất là giá lẻ của nguồn: {vnd(row.base + row.fee)}{fee}. Muốn thấp hơn nữa thì dùng 🔥 Khuyến mãi."
    return f"Phải cao hơn {vnd(row.cost + row.fee)}{fee}." if row.fee else f"Phải cao hơn giá vốn {vnd(row.cost)}."


PRICE_CHANGED = "Giá món này vừa thay đổi, bạn xem lại rồi xác nhận nhé."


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


@dataclass(frozen=True)
class SupplierStat:
    """Số liệu một nguồn hàng. Mọi màn quản lý dùng chung, nguồn nào cũng hiện giống nhau."""
    code: str
    on: bool
    balance: int | None
    selling: int  # đang mở bán và còn hàng
    out: int  # đang mở bán nhưng nguồn hết hàng
    hidden: int  # đang ẩn, nguồn vẫn bán
    stopped: int  # nguồn ngừng bán
    waiting: tuple[int, int]  # (đơn chờ ví, vốn cần)
    orders: int  # mọi đơn đang chờ nguồn này
    low: int  # món còn hàng mà ví không đủ nhập một cái
    synced: str | None
    capital: int
    capital_count: int
    used: int
    sold30: int
    revenue30: int
    profit30: int

    @property
    def label(self) -> str:
        return supplier_label(self.code)

    @property
    def icon(self) -> str:
        return supplier_icon(self.code)

    @property
    def short(self) -> int:
        """Tiền cần nạp thêm để giao hết đơn đang chờ ví."""
        return max(self.waiting[1] - (self.balance or 0), 0) if self.waiting[0] else 0

    @property
    def expected(self) -> int:
        return self.capital - self.used


def _supplier_todo(x: SupplierStat) -> list[str]:
    lines = []
    count, need = x.waiting
    if count:
        lines.append(f"⏳ <b>{count}</b> đơn chờ ví {x.label} (vốn {vnd(need)}) — "
                     + (f"<b>nạp thêm đúng {vnd(x.short)}</b> là đủ giao" if x.short else "ví đã đủ, bot đang lấy hàng"))
    if x.orders > count:
        lines.append(f"🔄 {x.orders - count} đơn đang chờ {x.label} giao")
    if x.low:
        lines.append(f"{x.icon} Ví {x.label} không đủ nhập <b>{x.low}</b> món — khách mua sẽ phải chờ")
    return lines


def _wallet_lines(suppliers: list[SupplierStat]) -> str:
    return "\n".join(f"{x.icon} {x.label}: " + (
        f"ví <b>{'chưa đọc được' if x.balance is None else vnd(x.balance)}</b> · {x.selling} món còn hàng" if x.on
        else "⏸ đang tắt") for x in suppliers)


def admin_home(stats: dict[str, int], suppliers: list[SupplierStat] = (), *, shop_line: str = "",
               shop_orders: int = 0, unclear: int = 0) -> str:
    """Trang đầu Quản lý shop: trạng thái mở cửa, số hôm nay (của khách, đã trừ khoản chi), nguồn hàng, việc cần xử lý."""
    revenue, profit = stats["revenue_today"], stats["profit_today"]
    today = "\n".join([
        _line("Đơn", str(stats["orders_today"])),
        _line("Doanh thu", _num(revenue)),
        _line("Lãi ròng", _signed(profit) if profit < 0 else _num(profit)),
        _line("Biên", _pct(profit, revenue)),
    ])
    todo = []
    if unclear:
        todo.append(f"❓ <b>{unclear}</b> đơn chưa rõ nguồn đã giao chưa, cần anh quyết")
    if stats["pending_topups"]:
        todo.append(f"💳 <b>{stats['pending_topups']}</b> yêu cầu nạp chờ duyệt")
    if shop_orders:
        todo.append(f"🤝 <b>{shop_orders}</b> đơn khách đã trả, chờ anh làm")
    for x in suppliers:
        todo += _supplier_todo(x)
    return (
        "⚙️ <b>QUẢN LÝ SHOP</b>\n"
        + (f"{shop_line}\n" if shop_line else "")
        + "\n<b>Cần xử lý</b>\n"
        + ("\n".join(todo) if todo else "✅ Không có việc gì đang chờ.")
        + f"\n\n<b>Hôm nay</b> <i>(đồng)</i>\n<pre>{today}</pre>"
        + (f"\n<b>Nguồn hàng</b>\n{_wallet_lines(suppliers)}" if suppliers else "")
    )


def admin_finance_hub(stats: dict[str, int], suppliers: list[SupplierStat]) -> str:
    rows = [["", "Đơn", "Doanh thu", "Lãi ròng"]]
    for key, title in (("today", "Hôm nay"), ("7d", "7 ngày"), ("all", "Từ đầu")):
        profit = stats[f"profit_{key}"]
        rows.append([title, str(stats[f"orders_{key}"]), _num(stats[f"revenue_{key}"]),
                     _signed(profit) if profit < 0 else _num(profit)])
    wallets = [_line("Ví khách (phải trả)", _num(stats["balances"]))] + [
        _line(f"Ví {x.label}", _num(x.balance)) for x in suppliers if x.balance is not None]
    return ("💰 <b>TÀI CHÍNH</b> <i>(đồng)</i>\n\n<pre>" + _table(rows) + "</pre>\n"
            "<b>Đang giữ</b>\n<pre>" + "\n".join(wallets) + "</pre>\n"
            "💵 <b>Dòng tiền</b>: báo cáo đầy đủ theo kỳ, CTV và khách lẻ · 💸 giao dịch ví khách\n"
            "🏦 <b>Vốn & ví nguồn</b>: tiền nạp cho từng nguồn · ➖ / 🧾 khoản chi ngoài bot (bù khách…)")


def admin_goods_hub(suppliers: list[SupplierStat], own: list[Product]) -> str:
    rows = [["Nguồn", "Bán", "Hết", "Ẩn"]]
    rows += [[x.label, str(x.selling), str(x.out), str(x.hidden)] if x.on else [x.label, "tắt", "–", "–"] for x in suppliers]
    if own:
        selling = [p for p in own if p.on_sale]
        ready = sum(1 for p in selling if p.contact_only or p.stock > 0)
        rows.append(["Shop tự bán", str(ready), str(len(selling) - ready), str(len(own) - len(selling))])
    return ("📦 <b>HÀNG HOÁ</b>\n\n<pre>" + _table(rows) + "</pre>\n"
            "<i>Bán: đang mở và còn hàng · Hết: đang mở, hết hàng · Ẩn: khách không thấy.</i>\n\n"
            "Chọn nguồn để xem món, đặt giá, đồng bộ và ghi vốn.")


def admin_capital_hub(suppliers: list[SupplierStat]) -> str:
    blocks = []
    for x in suppliers:
        rows = [_line("Đã nạp", _num(x.capital)), _line("Đã mua hàng", _signed(-x.used) if x.used else "0"), _RULE,
                _line("Lẽ ra còn", _num(x.expected))]
        if x.balance is not None:
            rows.append(_line("Ví thật", _num(x.balance)))
            rows.append(_line("Lệch", _signed(x.balance - x.expected)))
        blocks.append(f"{x.icon} <b>{x.label}</b>{'' if x.on else ' · ⏸ đang tắt'}\n<pre>" + "\n".join(rows) + "</pre>")
    return ("🏦 <b>VỐN & VÍ NGUỒN</b> <i>(đồng, từ đầu)</i>\n\n" + "\n".join(blocks)
            + "\n<i>Anh nạp ví nguồn nào, bot tự ghi vào sổ nguồn đó.</i>")


def admin_customers_hub(stats: dict[str, int], sources: list[tuple[str, int]], keys: int, ctv: int = 0) -> str:
    lines = [
        _line("Khách", str(stats["users"])),
        _line("Đã mua", str(stats["buyers"])),
        _line("Ví khách (phải trả)", _num(stats["balances"])),
        _line("Nạp chờ duyệt", str(stats["pending_topups"])),
        _line("Cộng tác viên", str(ctv)),
        _line("Khóa API đại lý", str(keys)),
    ]
    src = f"\n📍 Khách mới 7 ngày: {' · '.join(f'{c} {n}' for c, n in sources)}" if sources else ""
    return "👥 <b>KHÁCH</b>\n\n<pre>" + "\n".join(lines) + "</pre>" + src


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


def _capital_block(x: SupplierStat) -> str:
    """Đối chiếu vốn đã nạp vào ví một nguồn với vốn đã dùng và số dư thật."""
    title = f"<b>Vốn {x.label}</b> <i>(từ đầu)</i>\n<pre>"
    if not x.capital_count:
        rows = [_line("Đã dùng mua hàng", _num(x.used))]
        if x.balance is not None:
            rows += [_line("Đang còn trong ví", _num(x.balance)), _RULE, _line("Ước tính anh đã nạp", _num(x.used + x.balance))]
        return (title + "\n".join(rows) + "</pre>\n<i>Chưa ghi lần nạp nào — vào 🏦 Vốn & ví nguồn ghi các lần anh đã nạp "
                "để bot đối chiếu.</i>")
    rows = [_line("Anh đã ghi nạp", _num(x.capital)), _line("Đã dùng mua hàng", "−" + _num(x.used) if x.used else "0"), _RULE,
            _line("Lẽ ra còn", _signed(x.expected))]
    note = ""
    if x.balance is not None:
        diff = x.balance - x.expected
        rows += [_line(f"Số dư {x.label} thực", _num(x.balance)), _line("Chênh lệch", _signed(diff))]
        if diff > 0:
            note = f"\n⚠️ {x.label} còn nhiều hơn sổ {_num(diff)}đ — có lần nạp chưa ghi, hoặc {x.label} hoàn tiền."
        elif diff < 0:
            note = (f"\n⚠️ {x.label} còn ít hơn sổ {_num(-diff)}đ — kiểm tra lịch sử ví {x.label} (bị trừ ngoài bot?) "
                    "hoặc ghi nạp thừa.")
        else:
            note = f"\n✅ Sổ vốn khớp số dư {x.label}."
    return title + "\n".join(rows) + "</pre>" + note


def ctv_tag(bps: int) -> str:
    return f" · 🤝 CTV −{percent(bps)}" if bps else ""


def confirm_delete(what: str, detail: str, effect: str) -> str:
    return f"🗑 <b>Xoá {what}?</b>\n\n{detail}\n\n⚠️ {effect} Xoá rồi không lấy lại được, phải ghi lại bằng tay."


def _capital_effect(row: dict) -> str:
    return ("Đây là dòng bot tự ghi theo số dư thật của ví nguồn: xoá là sổ vốn bị lệch." if row["created_by"] == "auto"
            else "Tổng vốn đã nạp sẽ tính lại, không đụng tiền thật trong ví.")


def ask_delete_capital(row: dict) -> str:
    return confirm_delete(f"dòng vốn #{row['id']}", f"Ví {supplier_label(row['supplier'])} · {local_time(row['created_at'])} · "
                          f"<b>{vnd(row['amount'])}</b>\n{esc(row['note'])}", _capital_effect(row))


def ask_delete_expense(row: dict) -> str:
    return confirm_delete(f"khoản chi #{row['id']}", f"{local_time(row['created_at'])} · <b>−{vnd(row['amount'])}</b>\n{esc(row['note'])}",
                          "Lãi ròng sẽ tăng lại đúng số này.")


_ORDER_STATE = {"done": "đã giao", "partial": "giao một phần", "pending": "đang lấy hàng", "shop": "chờ anh làm", "failed": "đã hoàn tiền"}


ORDER_GROUP_LABELS = {"a": "Tất cả", "d": "✅ Đã giao", "w": "⏳ Đang chờ", "f": "↩️ Hoàn / huỷ"}
_ORDER_MARK = {"done": "✅", "partial": "✅", "failed": "↩️"}


def _sold_state(order: Order) -> str:
    if order.status == "failed" and not order.refunded:
        return "đã huỷ, không thu tiền"
    if order.status == "pending" and order.waiting_funds:
        return "chờ nạp ví nguồn"
    return {UNPAID: "chờ anh làm, khách trả sau", MADE: "đã làm xong, chờ khách trả"}.get(
        order.status) or _ORDER_STATE.get(order.status, esc(order.status))


def _profit(amount: int) -> str:
    return f"lời {vnd(amount)}" if amount >= 0 else f"lỗ {vnd(-amount)}"


def admin_sold_orders(rows: list[SoldOrder], counts: dict[str, int], group: str, page: int, pages: int,
                      admins: tuple[int, ...] = (), user: User | None = None) -> str:
    """🧾 Đơn của shop: đơn của mọi khách (hoặc một khách), mới trước."""
    head = f"🧾 <b>ĐƠN CỦA {esc(user.label)}</b>" if user else "🧾 <b>ĐƠN CỦA SHOP</b>"
    head += f"\n{ORDER_GROUP_LABELS[group]}: <b>{counts[group]}</b> đơn" + (f" · trang {page + 1}/{pages}" if pages > 1 else "")
    if not rows:
        return head + "\n\nChưa có đơn nào ở mục này."
    blocks = []
    for r in rows:
        o = r.order
        tail = f" · {_profit(r.profit)}" if r.profit is not None else "" if o.status in ("done", "partial") else f" · {_sold_state(o)}"
        who = (f"🤝 {esc(o.for_customer)}" if o.for_customer else
               esc(r.user.label if r.user else o.user_id) + (" (admin)" if o.user_id in admins else ""))
        blocks.append(f"{_ORDER_MARK.get(o.status, '⏳')} <b>{o.ref}</b> · {local_time(o.created_at)[:11]} · <b>{vnd(o.total)}</b>{tail}\n"
                      f"   {esc(o.product_name)} × {o.quantity} · {who}")
    return head + "\n\n" + "\n".join(blocks) + "\n\nBấm mã đơn để xem chi tiết:"


def admin_sold_order(row: SoldOrder, admin: bool = False) -> str:
    """Chi tiết một đơn cho admin. Không hiện nội dung hàng đã giao."""
    o = row.order
    who = (user_link(row.user) if row.user else "khách") + ctv_tag(o.ctv_bps)
    who += f" · 🤝 mua hộ <b>{esc(o.for_customer)}</b>" if o.for_customer else " · admin tự mua" if admin else ""
    origin = "shop tự bán" if row.supplier is None else supplier_label(row.supplier)
    extra = o.total - o.unit_price * o.quantity  # PLAN-289
    lines = [
        f"🧾 <b>Đơn {o.ref}</b> · #{o.id} · {_ORDER_MARK.get(o.status, '⏳')} {_sold_state(o)}", "",
        f"🕒 {local_time(o.created_at)}" + (" · qua API đại lý" if o.source == "api" else ""),
        f"👤 {who} (<code>{o.user_id}</code>)",
        f"📦 {esc(o.product_name)}",
        f"💵 {vnd(o.unit_price)} × {o.quantity}{f' + {vnd(extra)} mua lẻ' if extra else ''} = <b>{vnd(o.total)}</b>",
    ]
    if o.coupon:
        lines.append(f"🎟 Mã {esc(o.coupon)}: đã giảm {vnd(o.coupon_off)}")
    if o.refunded:
        lines.append(f"↩️ Đã hoàn {vnd(o.refunded)} vào ví khách")
    lines.append(f"🏭 Nguồn: {esc(origin)}" + (" · lấy từ kho dự trữ" if row.from_reserve else ""))
    if o.customer_input:
        lines.append(f"👤 Nâng cấp cho: <code>{esc(o.customer_input)}</code>")
    if o.upstream_order_id:
        lines.append(f"🔖 Mã nguồn: <code>{esc(o.upstream_order_id)}</code>")
    if row.profit is not None:
        lines.append(f"📊 Vốn {vnd(row.spent)} · <b>{_profit(row.profit)}</b>")
    elif o.status in ("done", "partial"):
        lines.append("📊 Đơn này chưa ghi vốn nên chưa tính được lời")
    if o.note:
        lines.append(f"📝 {esc(o.note)}")
    return "\n".join(lines)


ASK_FIND_ORDER = ("🔎 <b>TÌM ĐƠN</b>\n\nGõ mã đơn, ví dụ <code>AIS-7K3F</code> (gõ <code>7k3f</code> cũng được). "
                  "Số đơn cũ như <code>#97</code>, mã bên nguồn, tên hoặc Zalo khách anh mua hộ cũng tìm ra. Gõ /huy để thôi.")


def admin_orders_found(text: str, count: int) -> str:
    return (f"🔎 Có {count} đơn khớp «{esc(text[:40])}». Bấm để xem:" if count
            else f"🔎 Không có đơn nào khớp «{esc(text[:40])}». Gõ lại mã khác, hoặc /huy để thôi.")


def admin_ctv_orders(user: User, orders: list[Order]) -> str:
    """Đơn gần nhất của một CTV, kèm mã bên nguồn để tra khi cần bảo hành."""
    if not orders:
        return f"🧾 <b>Đơn của {esc(user.label)}</b>\n\nChưa có đơn nào."
    blocks = []
    for o in orders:
        code = f" · mã nguồn <code>{esc(o.upstream_order_id)}</code>" if o.upstream_order_id else ""
        blocks.append(f"<b>{o.ref}</b> · {local_time(o.created_at)} · {_ORDER_STATE.get(o.status, esc(o.status))}\n"
                      f"{esc(o.product_name)} × {o.quantity} · <b>{vnd(o.total)}</b>{ctv_tag(o.ctv_bps) or ' · giá lẻ'}{code}")
    return f"🧾 <b>Đơn của {esc(user.label)}</b> ({len(orders)} đơn gần nhất)\n\n" + "\n\n".join(blocks)


def admin_cashflow(cf: dict, now: str = "") -> str:
    """Báo cáo 💵 Dòng tiền & biên lãi một kỳ, trình bày kiểu báo cáo tài chính: kết quả kinh doanh, dòng tiền,
    diễn biến, sản phẩm, số dư & nghĩa vụ. Số trong bảng tính bằng đồng."""
    t, prev, title = cf["total"], cf["previous"], cashflow_period_title(cf["days"])
    span = _dm(cf["to"]) + "/" + cf["to"][:4] if cf["from"] == cf["to"] else \
        f"{_dm(cf['from'])}/{cf['from'][:4]} – {_dm(cf['to'])}/{cf['to'][:4]}"
    parts = [f"💵 <b>DÒNG TIỀN & BIÊN LÃI · {title.upper()}</b>\n<i>{span}{' · lúc ' + now if now else ''}</i>"]

    avg = t["revenue"] // t["orders"] if t["orders"] else 0
    pnl = [
        _line("Doanh thu", _num(t["revenue"])),
        _line("Giá vốn hàng", "−" + _num(t["cost"]) if t["cost"] else "0"),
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
        cash, cash_before = t["cash_in"] + t["handed"], prev["cash_in"] + prev["handed"]
        if prev["revenue"] or cash_before:
            compare = (f"\nSo với {label}: doanh thu <b>{_change(t['revenue'], prev['revenue'])}</b> · "
                       f"lãi <b>{_change(t['net'], prev['net'])}</b> · "
                       f"tiền vào <b>{_change(cash, cash_before)}</b>")
        else:
            compare = f"\n<i>{label.capitalize()} chưa phát sinh — chưa có số để so sánh.</i>"
    parts.append("<b>Kết quả kinh doanh</b> <i>(đồng)</i>\n<pre>" + "\n".join(pnl) + "</pre>" + compare
                 + (f"\n<i>Đã hoàn {vnd(cf['refunded'])} vào ví khách, không tính vào doanh thu.</i>" if cf["refunded"] else ""))

    if cf["ctv"]["orders"]:
        rows = [["", "Đơn", "Doanh thu", "Lãi", "Biên"]] + [
            [who, str(x["orders"]), _num(x["revenue"]), _signed(x["profit"]) if x["profit"] < 0 else _num(x["profit"]),
             _pct(x["profit"], x["revenue"])] for who, x in (("CTV", cf["ctv"]), ("Khách lẻ", cf["retail"]))]
        parts.append(f"<b>CTV và khách lẻ</b>\n<pre>{esc(_table(rows))}</pre>")

    flow = [
        _line("Khách chuyển khoản", _num(t["cash_in"])),
    ] + ([_line("Khách trả qua anh", _num(t["handed"]))] if t["handed"] else []) + [
        _line("Chi vốn hàng", "−" + _num(t["cost"]) if t["cost"] else "0"),
    ] + ([_line("Chi ngoài (bù khách…)", "−" + _num(t["expense"]))] if t["expense"] else []) + [
        _RULE,
        _line("Dòng tiền ròng", _signed(t["cash_in"] + t["handed"] - t["cost"] - t["expense"])),
    ]
    adjust = (f"\n<i>Ngoài ra admin cộng/trừ tay {_signed(t['adjust'])}đ vào ví khách — không phải tiền thật.</i>"
              if t["adjust"] else "")
    parts.append("<b>Dòng tiền</b>\n<pre>" + "\n".join(flow) + "</pre>" + adjust)

    if cf["buckets"]:
        head = {"day": "Ngày", "week": "Tuần", "month": "Tháng"}[cf["unit"]]
        rows = [[head, "Tiền vào", "Lãi", "Biên"]] + [
            [_bucket_label(cf["unit"], b["key"]), _num(b["cash_in"] + b["handed"]),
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
            _line("  giá vốn", _num(admin["cost"])),
        ]
        if admin["adjust"]:
            rows.append(_line("Cộng/trừ tay ví admin", _signed(admin["adjust"])))
        parts.append("<b>Ví admin</b> <i>(tiền của anh — không tính vào khách)</i>\n<pre>" + "\n".join(rows) + "</pre>")

    suppliers = cf.get("suppliers") or []
    parts += [_capital_block(x) for x in suppliers if x.balance is not None or x.capital]

    holdings = [_line("Ví khách (phải trả)", _num(cf["balances"]))]
    if cf.get("admin") is not None:
        holdings.append(_line("Ví admin (của anh)", _num(cf["admin_balance"])))
    warn = ""
    for x in suppliers:
        if x.balance is not None:
            holdings.append(_line(f"Ví {x.label}", _num(x.balance)))
        if x.waiting[0]:
            holdings.append(_line(f"  vốn {x.waiting[0]} đơn chờ", _num(x.waiting[1])))
            if x.balance is not None:
                holdings.append(_line("  → nạp thêm đúng", _num(x.short)))
        if x.short and x.balance is not None:
            warn += f"\n⚠️ <b>Ví {x.label} không đủ vốn cho đơn đang chờ</b> — nạp thêm để bot tự giao."
    parts.append("<b>Số dư & nghĩa vụ</b> <i>(hiện tại)</i>\n<pre>" + "\n".join(holdings) + "</pre>\n"
                 "<i>Ví khách là tiền khách gửi trước — giữ lại, không tính là lãi.</i>" + warn)

    parts.append("<i>Biên = lãi ÷ doanh thu. Chỉ tính đơn đã giao, đã trừ phần hoàn; hàng tự nhập không có giá vốn. "
                 "Lãi trong «Diễn biến» là lãi ròng (đã trừ khoản chi ngoài). Tiền bù khách trả ngoài bot "
                 "→ bấm «➖ Ghi khoản chi».</i>")
    return "\n\n".join(parts)


ASK_EXPENSE = (
    "➖ <b>Ghi khoản chi ngoài bot</b>\n\n"
    "Gõ: <code>số tiền  lý do</code> — ví dụ <code>52k bù khách đơn AIS-7K3F key lỗi</code>.\n"
    "Có mã đơn (hoặc <code>#số</code>) thì gắn với đơn đó. Khoản này trừ vào lãi ròng và dòng tiền; "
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


def ask_capital(who: str = "FatCat") -> str:
    return ASK_CAPITAL.replace("FatCat", who)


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


def admin_auto_capital(row: dict, balance: int | None, who: str = "FatCat") -> str:
    """Tin báo admin: bot vừa tự ghi một dòng sổ vốn khi số dư ví nguồn lệch với đơn bot."""
    wallet = f"\nVí {who} giờ: <b>{vnd(balance)}</b>" if balance is not None else ""
    if row["amount"] > 0:
        return (f"🏦 <b>Ví {who} tăng +{vnd(row['amount'])}</b> ngoài đơn bot → đã tự ghi sổ vốn là <b>nạp vốn</b> "
                f"(#{row['id']}).{wallet}\n<i>Không phải anh nạp (vd {who} hoàn tiền)? Bấm 🗑 để xoá.</i>")
    return (f"🐱 <b>{who} trừ {vnd(-row['amount'])}</b> ngoài đơn bot (anh mua thẳng trên {who}?) → đã tự ghi "
            f"sổ vốn (#{row['id']}).{wallet}\n"
            "<i>Nếu là hàng bù / thay cho khách → bấm «Là bù khách» để trừ vào lãi.</i>")


def admin_capital(rows: list[dict], total: int, who: str = "FatCat") -> str:
    if not rows:
        return f"🏦 <b>Vốn nạp ví {who}</b>\n\nChưa ghi lần nạp nào."
    lines = [f"{'🤖 ' if r['created_by'] == 'auto' else ''}#{r['id']} · {local_time(r['created_at'])} · "
             f"<b>{_signed(r['amount'])}đ</b>"
             + (f"\n   {esc(r['note'])}" if r["note"] else "") for r in rows]
    return (f"🏦 <b>Vốn nạp ví {who}</b> — tổng đã ghi <b>{vnd(total)}</b>\n\n" + "\n".join(lines)
            + f"\n\n<i>🤖 = bot tự ghi khi số dư {who} lệch với đơn bot. Ghi nhầm thì bấm 🗑 — chỉ xoá dòng ghi chép.</i>")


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


def admin_product(product: Product, base: int | None = None, rule: str = "", why: str = "") -> str:
    """base: giá lẻ FatCat; rule: mức tăng đang áp cho món (hàng FatCat)."""
    if not product.available:
        state = ("⛔ FatCat đã ngừng bán món này cho khóa của bạn" if product.supplier == FATCAT
                 else f"⛔ Nguồn {supplier_label(product.supplier)} đang tắt hoặc đã ngừng bán món này")
    else:
        state = "🟢 Đang bán" if product.active else f"⏸ Đang ẩn: {esc(why)}" if why else "⏸ Đang ẩn"
    text = product.description
    if len(text) > 220:  # màn quản lý chỉ cần nhận ra món; khách vẫn thấy đủ
        text = text[:220].rstrip() + "…"
    desc = f"\n<i>{esc(text)}</i>\n" if text else ""
    source = ""
    if product.upstream_id is not None:
        margin = product.price - (product.cost or 0)
        markup_note = f"💲 Giá lẻ FatCat {vnd(base)} · bạn tăng: <b>{rule}</b>\n" if base is not None else ""
        source = (f"🐱 Nguồn FatCat #{product.upstream_id} · giá vốn {vnd(product.cost or 0)} · "
                  f"lãi {vnd(margin)}/món\n{markup_note}Giá, tên, tồn kho tự cập nhật theo FatCat.\n")
        if product.supplier != FATCAT:
            who = supplier_label(product.supplier)
            source = (f"{supplier_icon(product.supplier)} Nguồn {who} · mã {esc(product.upstream_ref)} · giá vốn {vnd(product.cost or 0)} · "
                      f"lãi {vnd(margin)}/món\n"
                      + (f"💲 Mức tăng: <b>{rule}</b>\n" if rule else "") + f"Giá vốn, tồn kho tự cập nhật theo {who}; tên và mô tả anh sửa được.\n")
    return (
        f"{icon(product.name)} <b>{esc(product.name)}</b> (#{product.id})\n{desc}\n"
        + (f"🔥 Khuyến mãi: <s>{vnd(product.regular_price)}</s> <b>{vnd(product.price)}</b> ({promo_off(product)}) tới "
           f"{ict_time(product.promo_until)}\n" if product.regular_price else f"💰 Giá bán: {vnd(product.price)}\n")
        + (f"🤝 Shop làm trực tiếp · {'🕓 làm trước, khách trả sau' if product.pay_later else '💳 khách trả trước rồi mới làm'}"
           f". Khách thấy:\n<i>{contact_note(product)}</i>\n"
           + (f"🏷 Giá gốc: {vnd(product.shop_cost)} · lãi {vnd(product.price - product.shop_cost)}/món\n"
              if product.shop_cost else "🏷 Giá gốc: chưa ghi\n") if product.contact_only
           else f"🗄️ Tồn kho: {product.stock}\n") +
        f"{source}"
        f"{state}"
    )


# ---------- tăng giá bán ----------

PREVIEW_MAX_ROWS = 25  # giữ tin dưới giới hạn 4096 ký tự


def markup_label(markup: Markup | None, supplier: str = FATCAT) -> str:
    if markup is None:
        return "theo mức chung"
    if not markup.value:
        return "giữ giá lẻ FatCat" if supplier == FATCAT else "chưa đặt giá, bằng vốn"
    return "+" + (percent(markup.value) if markup.kind == "pct" else vnd(markup.value))


def markup_button(markup: Markup) -> str:
    return "Giá lẻ FatCat" if not markup.value else markup_label(markup)


def margin(price: int, cost: int) -> str:
    """Lãi trên giá bán, 1 số lẻ kiểu Việt: 10,9%."""
    return f"{(price - cost) * 100 / price:.1f}".replace(".", ",").replace(",0", "") + "%" if price else "0%"


def fee_note(fee: int) -> str:
    return f" + {vnd(fee)} phí SePay" if fee else ""


def fee_changed(fee: int, changed: int) -> str:
    return (f"✅ Đã cộng {vnd(fee)} phí SePay vào giá món ({changed} món đổi giá). Món giá nhập dưới "
            f"{vnd(FEE_FROM_VND)} giữ giá cũ; món lãi dưới {vnd(fee)} thì đơn dưới {SMALL_ORDER} cái trả QR cộng "
            f"{vnd(fee)} một lần, khách chỉ thấy giá. Từ giờ bot tự cộng tiền mọi lượt, không "
            "dừng ở 50 giao dịch.\nCần bật trên my.sepay.vn: webhook và «Cho phép vượt gói»." if fee else
            f"✅ Đã bỏ phí SePay khỏi giá ({changed} món đổi giá). Bot lại dừng tự cộng khi đủ hạn mức SePay trong tháng.")


def admin_markup(current: Markup, rows: list[PriceRow], supplier: str = FATCAT, fee: int = 0) -> str:
    """Màn 💲 Giá bán của một nguồn: mức đang dùng + bảng giá nguồn → giá đang bán của từng món."""
    own_count = sum(1 for r in rows if r.own)
    own = f"\n🔒 {own_count} món có giá riêng (giữ nguyên khi đổi mức chung)." if own_count else ""
    table = [price_line(r, current) for r in rows[:PREVIEW_MAX_ROWS]]
    if len(rows) > PREVIEW_MAX_ROWS:
        table.append(f"… và {len(rows) - PREVIEW_MAX_ROWS} món khác")
    who = supplier_label(supplier)
    base = f"giá lẻ {who}" if supplier == FATCAT else f"giá vốn {who}"
    return (
        f"💲 <b>GIÁ BÁN · {supplier_icon(supplier)} {who}</b>\n\n"
        f"Đang dùng cho mọi món: <b>{markup_label(current, supplier)}{fee_note(fee)}</b>{own}\n\n"
        f"📋 <b>Bảng giá</b> (giá {who} → giá bạn bán · lãi/món)\n"
        + ("\n".join(table) or f"Chưa có món {who} nào.")
        + f"\n\nGiá bán = {base} + phần tăng{fee_note(fee)}{' (món giá nhập dưới 5.000đ không cộng; lãi trên chưa trừ phí này)' if fee else ''}. % làm tròn lên 1.000đ (món dưới 10.000đ: 100đ); "
        "số tiền thì cộng đúng. Không bán dưới giá vốn.\n"
        "Bấm một mức để <b>xem trước</b> giá và dòng tiền. Chưa đổi gì cho tới khi bấm ✅ Áp dụng."
    )


def price_line(row: PriceRow, current_global: Markup) -> str:
    rule = f"🔒 {markup_label(row.own)}" if row.own else markup_label(current_global, row.supplier)
    return (f"{icon(row.name)} {esc(row.name)}\n"
            f"   {supplier_label(row.supplier)} {vnd(row.base)} → <b>{vnd(row.price)}</b> ({rule}) · lãi {vnd(row.price - row.cost)}")


def _retail(row: PriceRow) -> str:
    return f"lẻ FatCat {vnd(row.base)} · " if row.supplier == FATCAT else ""


def admin_product_markup(row: PriceRow, current_global: Markup) -> str:
    using = markup_label(row.own) if row.own else f"theo mức chung ({markup_label(current_global, row.supplier)})"
    return (
        f"💲 <b>Giá riêng: {esc(row.name)}</b>\n\n"
        f"Vốn {vnd(row.cost)} · {_retail(row)}đang bán <b>{vnd(row.price)}</b>\n"
        f"Đang dùng: <b>{using}</b>\n\n"
        "Các nút trên cùng hạ giá so với giá đang bán; các nút + đặt lại mức cộng thêm vào vốn.\n"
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
        f"   Vốn {vnd(row.cost)}" + (f" · lẻ FatCat {vnd(row.base)}" if row.supplier == FATCAT else "") + "\n"
        f"   {sell} · lãi <b>{vnd(row.new_price - row.cost)}</b>/món ({margin(row.new_price, row.cost)}){own}"
    )


def markup_preview(markup: Markup | None, rows: list[PriceRow], days: int, upstream_balance: int | None,
                   single: bool, supplier: str = FATCAT) -> str:
    title = f"Giá riêng {esc(rows[0].name)}" if single and rows else f"Mọi món {supplier_label(supplier)}"
    lines = [f"💲 <b>Xem trước: {markup_label(markup)}</b> · {title}",
             "⚠️ <b>Chưa áp dụng.</b> Bấm ✅ Áp dụng để đổi giá cho khách.", ""]
    lines += [_preview_row(r, keep_own=not single) for r in rows[:PREVIEW_MAX_ROWS]]
    if len(rows) > PREVIEW_MAX_ROWS:
        lines.append(f"… và {len(rows) - PREVIEW_MAX_ROWS} món khác")
    if not rows:
        lines.append(f"Chưa có món {supplier_label(supplier)} nào đang mở bán.")
    lines += ["", *flow_lines(Projection.of(rows), rows, days, upstream_balance, supplier_label(supplier))]
    return "\n".join(lines)


def flow_lines(p: Projection, rows: list[PriceRow], days: int, upstream_balance: int | None,
               who: str = "FatCat") -> list[str]:
    new_cost = p.new_revenue - p.new_profit
    if p.sold:
        diff = p.new_profit - p.profit
        lines = [
            f"📊 <b>Dòng tiền nếu bán như {days} ngày qua</b> ({p.sold} món)",
            f"💰 Khách trả: {vnd(p.revenue)} → <b>{vnd(p.new_revenue)}</b>",
            f"📦 Trả {who}: {vnd(new_cost)}",
            f"📈 Lãi: {vnd(p.profit)} → <b>{vnd(p.new_profit)}</b> ({'+' if diff >= 0 else '-'}{vnd(abs(diff))})",
        ]
    else:
        lines = [f"📊 Chưa có đơn nào trong {days} ngày qua để ước tính dòng tiền. Mỗi món bán ra lãi như trên."]
    total_cost = sum(r.cost for r in rows)
    if rows:
        lines.append(f"📐 Lãi trung bình mỗi món: {margin(sum(r.new_price for r in rows), total_cost)} giá bán")
    if upstream_balance is not None and total_cost:
        covers = upstream_balance * sum(r.new_price for r in rows) // total_cost
        lines.append(f"👛 Ví {who} {vnd(upstream_balance)} đủ giao ~{vnd(covers)} tiền hàng theo giá này")
    return lines


def markup_applied(markup: Markup | None, changed: int, name: str | None, supplier: str = FATCAT) -> str:
    target = f"<b>{esc(name)}</b>" if name else f"mọi món {supplier_label(supplier)}"
    return (f"✅ Đã áp dụng <b>{markup_label(markup, supplier)}</b> cho {target}. Đổi giá {changed} món.\n"
            "Khách thấy giá mới ngay. Các lần đồng bộ sau vẫn giữ mức tăng này.")


def ask_markup(supplier: str = FATCAT) -> str:
    return ASK_MARKUP if supplier == FATCAT else ASK_MARKUP.replace("= giữ giá lẻ FatCat", "= bán bằng giá vốn")


ASK_MARKUP = (
    "✍️ Gõ mức tăng, ví dụ:\n"
    "<code>12%</code> hoặc <code>7,5%</code> (tăng theo %)\n"
    "<code>3k</code> hoặc <code>3000</code> (tăng số tiền mỗi món)\n"
    "<code>0</code> = giữ giá lẻ FatCat. Gõ /huy để thôi."
)


def admin_product_button(product: Product) -> str:
    mark = "" if product.on_sale else "⏸ "
    mark += f"{supplier_icon(product.supplier)} " if product.upstream_id is not None else ""
    return f"{mark}{button_icon(product.name)}{product.name} · {vnd(product.price)} · {'💬' if product.contact_only else product.stock}"


ASK_NEW_PRODUCT = (
    "➕ Gửi sản phẩm mới theo mẫu:\n<code>Tên | Giá | Mô tả</code>\n\n"
    "Ví dụ: <code>Link Gemini Pro 18 tháng | 19999 | Dùng trong 1 tiếng</code>\n"
    "Mô tả có thể bỏ trống. Gõ /huy để thôi."
)
EDIT_LABELS = {"name": "Tên", "description": "Mô tả", "contact_note": "Lời dặn khách"}
EDIT_MAX = {"name": 150, "description": 3_000, "contact_note": 600}  # màn sửa hiện đủ nội dung trong một tin 4096 ký tự


def edit_value(product: Product, field: str) -> str:
    """Nội dung đang có (chữ thường, không thẻ HTML). Lời dặn chưa sửa thì là câu mặc định."""
    if field == "contact_note" and not product.contact_note:
        return re.sub(r"</?b>", "", CONTACT_NOTE)
    return getattr(product, field)


def _edit_current(product: Product, field: str) -> str:
    value = edit_value(product, field)
    if len(value) > EDIT_MAX[field]:
        value = value[:EDIT_MAX[field]] + "…"
    return f"<pre>{esc(value)}</pre>" if value else "<i>(đang trống)</i>"


def ask_edit_text(product: Product, field: str) -> str:
    what = EDIT_LABELS[field]
    clear = "\n• Xoá trắng mô tả: gửi dấu <code>-</code>" if field == "description" else (
        "\n• Về câu mặc định: gửi dấu <code>-</code>" if field == "contact_note" else "")
    return (f"✏️ <b>{what} hiện tại</b> (chạm để chép)\n{_edit_current(product, field)}\n"
            f"• Sửa vài chữ: gửi <code>chữ cũ =&gt; chữ mới</code>, mỗi dòng một chỗ\n"
            f"• Thay hết: gửi nguyên {what.lower()} mới{clear}\n"
            "Gõ /huy để thôi.")


def edit_text_done(product: Product, field: str) -> str:
    return f"✅ Đã lưu. <b>{EDIT_LABELS[field]} bây giờ</b>:\n{_edit_current(product, field)}"


def apply_edit(current: str, text: str, field: str) -> tuple[str, str | None]:
    """Nội dung mới của tên / mô tả từ tin admin gõ. Mọi dòng có «=>» là sửa từng chỗ, còn lại là thay hết.
    Trả (nội dung, lỗi HTML); có lỗi thì không lưu gì."""
    lines = [line for line in text.splitlines() if line.strip()]
    if lines and all("=>" in line for line in lines):
        value = current
        for line in lines:
            old, _, new = (part.strip() for part in line.partition("=>"))
            if not old or old not in value:
                return current, (f"Không thấy «{esc(old[:200])}» trong {EDIT_LABELS[field].lower()}, chưa sửa gì. "
                                 "Anh chép đúng chữ cũ (cả hoa, thường) rồi gửi lại.")
            value = value.replace(old, new)
    else:
        value = "" if field != "name" and text.strip() == "-" else text
    value = value.strip()
    if field == "name":
        value = " ".join(value.split())
        if not value:
            return current, "Tên không được để trống. Anh gửi lại tên."
    if len(value) > EDIT_MAX[field]:
        return current, f"{EDIT_LABELS[field]} dài quá {EDIT_MAX[field]} ký tự (đang {len(value)}). Anh gửi bản ngắn hơn."
    return value, None
ASK_PRICE = "💰 Gõ giá mới (ví dụ <code>155000</code> hoặc <code>155k</code>). Gõ /huy để thôi."
ASK_SHOP_COST = ("🏷 Gõ giá gốc của món (ví dụ <code>310k</code>; <code>0</code> là không ghi). Mỗi đơn làm xong, "
                 "bot tự ghi số này vào khoản chi. Gõ /huy để thôi.")
ASK_GRANT = "🔑 Gửi @username hoặc ID Telegram của người được cấp khóa (họ phải bấm /start bot trước)."
# ---------- cộng tác viên (PLAN-231) ----------

CTV_PRESETS = (200, 300, 500)  # từ 7% món FatCat gần như hết lãi; cần thì gõ mức khác
CTV_MAX_BPS = 5_000
CTV_ASK_WHO = ("🤝 <b>Thêm cộng tác viên</b>\n\nGửi @username hoặc ID Telegram của họ (họ phải bấm /start bot trước). "
               "Gõ /huy để thôi.")
CTV_ASK_LEVEL = f"✍️ Gõ mức giảm (%), ví dụ <code>4</code> hoặc <code>3,5</code>. Tối đa {CTV_MAX_BPS // 100}%. Gõ /huy để thôi."
CTV_REQUEST_SENT = ("🤝 <b>Đã gửi yêu cầu làm cộng tác viên</b>\n\nShop duyệt xong, bot nhắn bạn ngay và mọi giá trong "
                    "🛒 Mua hàng tự đổi sang giá CTV.")
CTV_REQUEST_WAIT = "🤝 Yêu cầu làm cộng tác viên của bạn đã tới shop rồi, bạn chờ shop duyệt nhé."
CTV_REJECTED = "🤝 Shop chưa nhận thêm cộng tác viên lúc này. Bạn vẫn mua theo giá lẻ bình thường."
CTV_ENDED = "🤝 Mức giá cộng tác viên của bạn đã dừng. Từ giờ bạn mua theo giá lẻ."


def parse_percent(text: str, max_bps: int = CTV_MAX_BPS) -> int | None:
    """"4" · "3,5%" → bps. Sai, bằng 0 hoặc quá mức trả None."""
    found = re.fullmatch(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%?", (text or "").strip())
    bps = round(float(found[1].replace(",", ".")) * 100) if found else 0
    return bps if 0 < bps <= max_bps else None


def ctv_welcome(bps: int) -> str:
    return (f"🤝 <b>Bạn đã là cộng tác viên</b>\n\nBạn được giảm <b>{percent(bps)}</b> khi mua trong bot, một số món có giá CTV riêng. "
            "Bấm 🛒 Mua hàng, giá đang hiện đã là giá CTV.")


def _buyer_lines(stats: dict[str, int]) -> str:
    return "<pre>" + "\n".join([
        _line("Đơn", str(stats["orders"])), _line("Món", str(stats["items"])),
        _line("Doanh thu", _num(stats["revenue"])), _line("Lãi của shop", _num(stats["profit"]))]) + "</pre>"


def admin_ctv_request(user: User, stats: dict[str, int]) -> str:
    return (f"🤝 <b>{esc(user.label)}</b> xin làm cộng tác viên\nTên: {esc(user.first_name or '–')} · ID <code>{user.user_id}</code>\n\n"
            f"30 ngày qua (đồng)\n{_buyer_lines(stats)}\nBấm một mức giảm để duyệt:")


# Mốc tự nâng: doanh thu 30 ngày → mức giảm.
CTV_MAX_TIERS = 5


def tier_for(tiers: list[tuple[int, int]], revenue: int) -> int:
    """Mức giảm (bps) của mốc cao nhất đã đạt; 0 = chưa đạt mốc nào."""
    return max((bps for need, bps in tiers if revenue >= need), default=0)


def next_tier(tiers: list[tuple[int, int]], revenue: int, current: int) -> tuple[int, int] | None:
    """(còn thiếu bao nhiêu tiền, mức sẽ lên) của mốc gần nhất cao hơn mức đang có."""
    return next(((need - revenue, bps) for need, bps in sorted(tiers) if revenue < need and bps > current), None)


def parse_tier(text: str) -> tuple[int, int] | None:
    """"500k 5%" → (500000, 500)."""
    parts = (text or "").split()
    if len(parts) != 2:
        return None
    amount, bps = parse_amount(parts[0]), parse_percent(parts[1])
    return (amount, bps) if amount and bps else None


ASK_CTV_TIER = ("✍️ Gõ <b>doanh thu 30 ngày</b> rồi <b>mức giảm</b>, ví dụ <code>500k 5%</code>.\n"
                "Gõ lại số tiền của mốc đã có là đổi mức của mốc đó. Gõ /huy để thôi.")
CTV_TIER_ORDER = "Mốc doanh thu cao hơn phải có mức giảm cao hơn. Xem lại các mốc đang có."


def tier_button(tier: tuple[int, int]) -> str:
    return f"🗑 Xoá mốc {vnd(tier[0])} → {percent(tier[1])}"


def admin_ctv_tiers(tiers: list[tuple[int, int]], at_cost: list[tuple[int, int]]) -> str:
    """`at_cost`: (mức giảm, số món đang bán sẽ chạm giá vốn ở mức đó)."""
    body = "\n".join(f"• Mua từ <b>{vnd(need)}</b> → giảm <b>{percent(bps)}</b>" for need, bps in tiers) \
        if tiers else "Chưa có mốc nào, bot không tự nâng ai."
    warn = "".join(f"\n⚠️ Ở mức {percent(bps)} có {count} món bán bằng giá vốn, shop không có lãi." for bps, count in at_cost if count)
    return (f"📈 <b>MỐC TỰ NÂNG CTV</b>\n\n{body}{warn}\n\n"
            "Tính theo đơn đã giao trong 30 ngày gần nhất, đã trừ tiền hoàn. CTV đạt mốc là bot tự nâng, báo họ và báo anh. "
            "Bot chỉ nâng, không tự hạ: muốn hạ thì anh bấm mức trong thẻ của CTV đó.")


def ctv_raised(bps: int) -> str:
    return (f"🎉 <b>Bạn vừa lên mức giảm {percent(bps)}</b>\n\nCảm ơn bạn đã mua đều trong 30 ngày qua. "
            "Giá trong 🛒 Mua hàng đã đổi theo mức mới.")


def admin_ctv_raised(user: User, before: int, bps: int, revenue: int) -> str:
    return (f"📈 CTV <b>{esc(user.label)}</b> đạt mốc: mua {vnd(revenue)} trong 30 ngày, "
            f"bot đã nâng {percent(before)} → <b>{percent(bps)}</b>.")


def admin_ctv_list(rows: list[tuple[User, dict[str, int]]], link: str) -> str:
    head = f"🤝 <b>CỘNG TÁC VIÊN</b> ({len(rows)})\n\nCTV mua ngay trong bot, giá tự giảm theo mức anh đặt, không bao giờ dưới giá vốn."
    return head + f"\n\nGửi link này cho người muốn làm CTV, họ bấm vào là yêu cầu tới anh duyệt:\n<code>{esc(link)}</code>"


CTV_PRODUCT_PRESETS = ("p200", "p300", "p500", "p1000")


def ctv_floor(product: Product) -> int:
    return max(product.cost or 0, product.shop_cost or 0)


def ctv_rule_label(code: str | None) -> str:
    rule = pricing.decode(code)
    if rule is None:
        return "theo mức từng người"
    if not rule.value:
        return "không giảm"
    return f"giảm {percent(rule.value) if rule.kind == 'pct' else vnd(rule.value)}"


def parse_ctv_rule(text: str, product: Product) -> str | None:
    """"8%" → giảm 8% · "340k" → giá CTV 340.000đ, lưu thành số tiền giảm để giá lẻ đổi thì giá CTV đổi theo.
    Trả None khi không hiểu, cao hơn giá lẻ, hoặc dưới giá vốn."""
    raw = (text or "").strip()
    if raw.endswith("%"):
        if re.fullmatch(r"0+([.,]0+)?\s*%", raw):
            return "p0"
        bps = parse_percent(raw)
        return f"p{bps}" if bps else None
    price = parse_amount(raw)
    if price is None or not max(ctv_floor(product), 1) <= price <= product.price:
        return None
    return f"v{product.price - price}" if price < product.price else "p0"


def ask_ctv_price(product: Product) -> str:
    floor = ctv_floor(product)
    return (f"✍️ <b>{esc(product.name)}</b>\n\nGõ giá CTV, ví dụ <code>{product.price * 95 // 100}</code>, "
            "hoặc mức giảm, ví dụ <code>8%</code> (<code>0%</code> = không giảm món này).\n"
            f"Giá lẻ {vnd(product.price)}" + (f" · giá vốn {vnd(floor)}, không đặt thấp hơn được" if floor else "")
            + ". Gõ /huy để thôi.")


def admin_ctv_products(total: int, own: int, page: int, pages: int) -> str:
    return (f"💲 <b>GIÁ CTV TỪNG MÓN</b> · {total} món đang bán" + (f" · trang {page + 1}/{pages}" if pages > 1 else "")
            + f"\n\n🔒 = có giá CTV riêng ({own} món), áp cho mọi CTV. Món còn lại giảm theo mức từng người.\n"
              "Bấm một món để đặt:")


def ctv_product_button(product: Product, price: int) -> str:
    # cắt ở giữa: đuôi tên là ký hiệu bảo hành (BHF / KBH), mất nó thì ba món Claude trông y hệt nhau
    name = product.name if len(product.name) <= 32 else product.name[:20].rstrip() + "…" + product.name[-10:].lstrip()
    tail = f"{vnd(product.price)} → {vnd(price)}" if product.ctv_rule else vnd(product.price)
    return f"{'🔒 ' if product.ctv_rule else ''}{button_icon(product.name)}{name} · {tail}"


def admin_ctv_product(product: Product, prices: list[tuple[str, int]]) -> str:
    """`prices`: (ai, giá CTV). Món có giá riêng chỉ có một dòng vì mọi CTV mua cùng giá."""
    floor = ctv_floor(product)
    lines = [_line("Giá lẻ", _num(product.price))] + ([_line("Giá vốn", _num(floor))] if floor else [])
    text = (f"🤝 <b>GIÁ CTV</b> · {icon(product.name)} {esc(product.name)}\n\nĐang dùng: <b>{ctv_rule_label(product.ctv_rule)}</b>\n\n"
            "<i>(đồng)</i>\n<pre>" + "\n".join(lines) + "</pre>\n"
            + "\n".join(f"• {who}: <b>{vnd(price)}</b>" + (f" · lãi {vnd(price - floor)}" if floor else "") for who, price in prices))
    if floor and any(price <= floor for _, price in prices):
        text += "\n\n⚠️ Ở mức này món bán bằng giá vốn, shop không có lãi."
    return text


def ctv_button(user: User, stats: dict[str, int]) -> str:
    return f"{user.label} · −{percent(user.ctv_bps)} · 30 ngày {vnd(stats['revenue'])}"


def admin_ctv(user: User, stats: dict[str, int], floored: list[Product], auto: str = "") -> str:
    state = f"Đang giảm <b>{percent(user.ctv_bps)}</b>, trừ món có giá CTV riêng" if user.ctv_bps else "Chưa là cộng tác viên"
    text = (f"🤝 <b>{esc(user.label)}</b>\nTên: {esc(user.first_name or '–')} · ID <code>{user.user_id}</code>\n{state}{auto}\n\n"
            f"<b>Mua 30 ngày qua</b> <i>(đồng)</i>\n{_buyer_lines(stats)}")
    if floored:
        names = "\n".join(f"• {esc(p.name)}: {vnd(p.price)}" for p in floored[:8])
        more = f"\n… và {len(floored) - 8} món nữa" if len(floored) > 8 else ""
        text += f"\n⚠️ <b>Ở mức này các món sau bán bằng giá vốn, shop không có lãi:</b>\n{names}{more}"
    return text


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
        f"Lượt nhập này: {session_added} · "
        + (f"Dự trữ: <b>{product.reserve}</b>\n\n" if product.upstream_id is not None else f"Tồn kho: <b>{product.stock}</b>\n\n") +
        "Dán tiếp hoặc bấm Xong."
    )


def reserve_age(oldest: str) -> str:
    """Món dự trữ cũ nhất nhập bao lâu trước; nói tuổi vì hạn bảo hành của nguồn tính từ lúc mua."""
    minutes = max(int((datetime.now(timezone.utc) - datetime.fromisoformat(oldest)).total_seconds() // 60), 0)
    return f"{minutes} phút" if minutes < 60 else f"{minutes // 60} giờ" if minutes < 48 * 60 else f"{minutes // 1440} ngày"


def reserve_line(count: int, oldest: str | None) -> str:
    """Dòng hàng dự trữ ở màn món của admin."""
    if not count or not oldest:
        return ""
    return (f"\n🧺 Dự trữ: <b>{count}</b> món, món cũ nhất nhập {reserve_age(oldest)} trước. "
            "Mỗi đơn bot ngẫu nhiên giao dự trữ hoặc lấy ở nguồn; hết dự trữ thì luôn lấy ở nguồn.")


def reserve_overview(items: list[dict]) -> str:
    """Màn tổng hàng dự trữ trong /admin: mỗi món còn mấy, cũ nhất bao lâu — xem nhanh không cần mở từng món."""
    if not items:
        return ("🧺 <b>HÀNG DỰ TRỮ</b>\n\nChưa có món nào có hàng dự trữ. Dự trữ là hàng mua sẵn bỏ vào thư mục; "
                "mỗi đơn bot ngẫu nhiên giao dự trữ hoặc lấy ở nguồn.")
    by: dict[str, tuple[int, str]] = {}
    for it in items:
        name, added = it["name"], it["added_at"]
        cur = by.get(name)
        by[name] = (cur[0] + 1, min(cur[1], added)) if cur else (1, added)
    lines = [f"🧺 <b>HÀNG DỰ TRỮ</b> · tổng <b>{len(items)}</b> tài khoản, {len(by)} món\n"]
    for name, (count, oldest) in sorted(by.items(), key=lambda kv: (-kv[1][0], kv[0])):
        lines.append(f"• <b>{count}</b> · {esc(name)} · cũ nhất {reserve_age(oldest)}")
    return "\n".join(lines)


def reserve_imported(product: Product, file: str, added: int, skipped: int) -> str:
    dup = f" (bỏ {skipped} món trùng hoặc đã giao)" if skipped else ""
    return (f"🧺 Đã nhập <b>{added}</b> món dự trữ{dup}: {esc(product.name)}\n"
            f"Dự trữ còn: <b>{product.reserve}</b>\nFile: <code>{esc(file)}</code>")


def reserve_refused(file: str, reason: str) -> str:
    return (f"⚠️ Chưa nhập được file dự trữ <code>{esc(file)}</code>: {esc(reason)}.\n\n"
            "File nằm ở thư mục <b>CAN-XEM</b>, chưa có tài khoản nào được bán. Mở file xem đúng là hàng của món nào, rồi tạo "
            "thư mục tên là số của món trong bot (ví dụ <code>39</code>, cạnh thư mục CAN-XEM) và bỏ file vào đó.")


def reserve_stopped(items: list[tuple[Product, int]]) -> str:
    return "🗑 Đã ngừng bán tài khoản anh bỏ vào <b>LOI-NGUNG-BAN</b>:\n" + "\n".join(
        f"• {esc(p.name)}: {n} cái, dự trữ còn {p.reserve}" for p, n in items)


def reserve_expired(product: Product, count: int, warranty: int) -> str:
    return (f"⏰ <b>{count}</b> món dự trữ của {esc(product.name)} đã nhập quá {warranty} giờ, hết hạn bảo hành của nguồn. "
            "Bot vẫn đang bán. Hàng lỗi từ giờ shop tự chịu; không muốn bán tiếp thì gỡ ở nút dưới, "
            "hoặc kéo từng file sang <b>LOI-NGUNG-BAN</b>.")


def reserve_dead(items: list[tuple[Product, int]]) -> str:
    return "🧪 Kiểm tra trước khi giao, bot đã ngừng bán acc hỏng:\n" + "\n".join(
        f"• {esc(p.name)}: {n} cái, dự trữ còn {p.reserve}" for p, n in items)


def reserve_unchecked(count: int) -> str:
    return (f"⚠️ Không kiểm tra được {count} acc Muse trước khi giao, bot vẫn bán như thường. "
            "Anh xem lại proxy <code>MUSE_CHECK_PROXY</code>.")


def reserve_empty(product: Product) -> str:
    return f"🧺 Hàng dự trữ của <b>{esc(product.name)}</b> vừa hết. Đơn sau bot lấy ở nguồn."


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


PRODUCT_FILTERS = {"s": "Đang bán", "o": "Hết hàng", "h": "Đang ẩn", "x": "Nguồn ngừng"}


def supplier_button(x: SupplierStat) -> str:
    return f"{x.icon} {x.label}" + ("" if x.on else " · ⏸ tắt")


FIND_MAX = 20
ASK_FIND = "🔎 Gõ tên món (không cần dấu), ví dụ <code>canva</code> hoặc <code>claude 30</code>. Gõ /huy để thôi."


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


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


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


def admin_sales_hub(running: int, coupons: int, restock_dm: bool) -> str:
    return ("🔥 <b>KHUYẾN MÃI & BÁO KHÁCH</b>\n\n"
            f"Món đang giảm giá: <b>{running}</b>\nMã giảm giá đang chạy: <b>{coupons}</b>\n"
            f"Tự báo khách khi có hàng mới: <b>{'Bật' if restock_dm else 'Tắt'}</b>")


def admin_settings(shop_line: str, keys: int, upsell_on: bool = True) -> str:
    return (f"⚙️ <b>CÀI ĐẶT</b>\n\n{shop_line}\nKhóa API đại lý: <b>{keys}</b>\n"
            f"💡 Mời món giá trị dưới tin giao hàng: <b>{'đang bật' if upsell_on else 'đang tắt'}</b>")


def list_product_button(product: Product, selected: str, why: str = "") -> str:
    """Một dòng gọn trong danh sách: tên · giá · tồn. Món chưa có lãi thì nhắc đặt giá."""
    stock = "🤝 shop làm" if product.contact_only else "hết" if product.stock <= 0 else f"còn {product.stock}"
    price = vnd(product.price)
    if product.upstream_id is not None and product.price <= (product.cost or 0):
        price = f"vốn {vnd(product.cost or 0)} · chưa đặt giá"
    if selected == "h" and why:
        return f"{button_icon(product.name)}{product.name[:30]} · {why}"
    return f"{button_icon(product.name)}{product.name[:34]} · {price}" + ("" if selected == "x" else f" · {stock}")


def admin_product_list(title: str, counts: dict[str, int], selected: str, page: int, pages: int) -> str:
    return (f"📋 <b>{title}</b> · {PRODUCT_FILTERS[selected].lower()} ({counts[selected]})"
            + (f" · trang {page + 1}/{pages}" if pages > 1 else "")
            + ("\n\nBấm một món để xem giá, ẩn / mở bán." if counts[selected] else "\n\nKhông có món nào ở mục này."))


def admin_supplier(x: SupplierStat) -> str:
    head = f"{x.icon} <b>NGUỒN {x.label.upper()}</b> · " + ("🟢 đang chạy" if x.on else "⏸ đang tắt")
    if not x.on:
        return (head + (f"\n\nVí: {vnd(x.balance)}" if x.balance is not None else "")
                + "\n\nKhi bật, bot đọc danh sách món và số dư ví. Món mới về ở trạng thái ẩn: anh đặt giá rồi mở từng món "
                "muốn bán. Các nguồn khác không bị ảnh hưởng."
                + ("\n\n" + "\n".join(_supplier_todo(x)) if x.orders else ""))
    goods = [_line("Còn hàng", f"{x.selling} món"), _line("Hết hàng", f"{x.out} món"), _line("Đang ẩn", f"{x.hidden} món")]
    money = [_line("Số dư ví", _num(x.balance) if x.balance is not None else "chưa đọc"),
             _line("Đã nạp", _num(x.capital)), _line("Đã mua hàng", _num(x.used))]
    sales = [_line("Đã bán", f"{x.sold30} món"), _line("Doanh thu", _num(x.revenue30)),
             _line("Lãi", _signed(x.profit30) if x.profit30 < 0 else _num(x.profit30)),
             _line("Biên", _pct(x.profit30, x.revenue30))]
    todo = _supplier_todo(x)
    return (f"{head}\n\n<b>Món đang mở bán</b>\n<pre>" + "\n".join(goods) + "</pre>\n<b>Ví & vốn</b> <i>(đồng)</i>\n<pre>"
            + "\n".join(money) + "</pre>\n<b>30 ngày qua</b> <i>(đồng)</i>\n<pre>" + "\n".join(sales) + "</pre>"
            + ("\n" + "\n".join(todo) if todo else "")
            + (f"\n<i>Đồng bộ lần cuối: {local_time(x.synced)}</i>" if x.synced else ""))


def admin_sync_all(results: list[tuple[str, str | None]]) -> str:
    return "🔄 <b>Đồng bộ nguồn hàng</b>\n\n" + "\n".join(
        f"{supplier_icon(code)} {supplier_label(code)}: " + ("✅ xong" if error is None else f"⚠️ {esc(error)}")
        for code, error in results)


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


def user_link(user: User) -> str:
    if user.username:
        return f'<a href="https://t.me/{esc(user.username)}">@{esc(user.username)}</a>'
    return f'<a href="tg://user?id={user.user_id}">{esc(user.first_name or user.user_id)}</a>'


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


# ---------- một món, nhiều nguồn (PLAN-258) ----------

ASK_FILL_MARGIN = ("💵 Gửi <b>lãi tối thiểu</b> mỗi món khi bot lấy hàng ở nguồn dự phòng (vd <code>3000</code>, "
                   "<code>5k</code>).\nGửi <code>md</code> để về mặc định: 2.000đ hoặc 5% giá bán, lấy số lớn hơn.")


def _fill_source_line(product: Product, usable: bool, main: Product) -> str:
    cost = product.cost or 0
    state = "✅" if usable else "⛔"
    role = "chính" if product.id == main.id else "dự phòng"
    return (f"{state} {supplier_icon(product.supplier)} <b>{supplier_label(product.supplier)}</b> ({role}) · vốn {vnd(cost)}"
            f" · lãi {vnd(main.price - cost)} · còn {product.stock}\n   <i>{esc(product.name)}</i> · {fill.warranty(product.name)}")


def admin_fill(main: Product, sources: list[tuple[Product, bool]], margin: int, own_margin: bool) -> str:
    lines = [_fill_source_line(p, ok, main) for p, ok in sources]
    rule = f"{vnd(margin)} (đặt riêng)" if own_margin else f"{vnd(margin)} (mặc định 2.000đ hoặc 5%)"
    return (f"🔁 <b>NGUỒN CỦA MÓN</b>\n{icon(main.name)} <b>{esc(main.name)}</b> · giá bán {vnd(main.price)}\n\n"
            + "\n".join(lines)
            + f"\n\n💵 Lãi tối thiểu ở nguồn dự phòng: <b>{rule}</b>\n"
            "<i>Khách mua: bot lấy ở nguồn ✅ rẻ nhất; nguồn đó hết thì nguồn khác lên thay. Giá bán giữ nguyên.\n"
            "⛔ = đang hết hàng, nguồn tắt, hoặc lãi dưới mức tối thiểu.</i>")


def admin_fill_pairs(pairs: list[tuple[Product, Product]]) -> str:
    if not pairs:
        return ("🔁 <b>GHÉP NGUỒN</b>\n\nChưa có gợi ý mới. Bot so tên, số lượng và thời hạn của món ở các nguồn; "
                "món nào giống nhau sẽ hiện ở đây để anh duyệt.")
    blocks = []
    for n, (main, other) in enumerate(pairs, 1):
        cost = other.cost or 0
        blocks.append(
            f"<b>{n}.</b> {supplier_icon(main.supplier)} {esc(main.name)} · bán {vnd(main.price)} · vốn {vnd(main.cost or 0)}"
            f" · {fill.warranty(main.name)}\n"
            f"   ⤷ {supplier_icon(other.supplier)} {supplier_label(other.supplier)}: {esc(other.name)} · vốn {vnd(cost)}"
            f" · còn {other.stock} · {fill.warranty(other.name)}")
    return ("🔁 <b>GỢI Ý GHÉP NGUỒN</b>\nMón dưới (⤷) làm nguồn dự phòng cho món trên: hết hàng hoặc rẻ hơn thì bot lấy ở đó, "
            "khách vẫn trả giá cũ.\n<i>Xem kỹ bảo hành và thời hạn trước khi duyệt.</i>\n\n" + "\n\n".join(blocks))


# ---------- món ẩn bán được ngay ----------

UNOPENED_MAX = 15  # một tin không quá dài; món còn lại nằm ở tin sau


def admin_unopened(items: list[tuple[Product, Product | None]]) -> str:
    """items: (món đang ẩn, món đang bán để ghép dự phòng nếu là cùng một món)."""
    lines = []
    for product, main in items:
        todo = f"ghép dự phòng cho «{esc(main.name)}»" if main else "mở bán riêng"
        lines.append(f"{supplier_icon(product.supplier)} <b>{esc(product.name)}</b> (#{product.id})\n   bán {vnd(product.price)} · "
                     f"lãi {vnd(product.price - (product.cost or 0))} · còn {product.stock} · {fill.warranty(product.name)}\n   → {todo}")
    return (f"🆕 <b>{len(items)} MÓN ĐANG ẨN, BÁN ĐƯỢC NGAY</b>\nBấm một lần là bot làm hết theo dòng →. Mỗi món chỉ báo một lần.\n\n"
            + "\n\n".join(lines))


def admin_unopened_done(opened: int, paired: int, left: int) -> str:
    parts = [f"mở bán {opened} món"] if opened else []
    parts += [f"ghép dự phòng {paired} món"] if paired else []
    return ("✅ Đã " + ", ".join(parts) + "." if parts else "Không còn món nào mở được.") + (
        f"\n{left} món vừa hết hàng, đổi giá hoặc đã có người xử lý nên bỏ qua." if left else "")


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


# ---------- soát giá (PLAN-259) ----------

_ISSUE_TEXT = {
    "dao": "🔴 Gói lớn rẻ hơn gói nhỏ",
    "trung": "🟠 Cùng một món, nhiều dòng giá",
    "gan": "🟡 Gói lớn gần bằng giá gói nhỏ",
}


def admin_price_issues(issues) -> str:
    if not issues:
        return "✅ <b>SOÁT GIÁ</b>\n\nGiá các món đang bán hợp lý: gói lớn đắt hơn gói nhỏ, không món nào hiện trùng."
    blocks = []
    for n, issue in enumerate(issues, 1):
        lines = "\n".join(f"   • #{x.id} {esc(x.name)} · <b>{vnd(x.price)}</b>" for x in issue.items)
        blocks.append(f"<b>{n}.</b> {_ISSUE_TEXT[issue.kind]}\n{lines}")
    return ("⚠️ <b>SOÁT GIÁ</b> · " + f"{len(issues)} chỗ lệch\n<i>Chỉ xét món đang bán, còn hàng. Bấm món để đổi giá, ẩn, "
            "hoặc ghép nguồn.</i>\n\n" + "\n\n".join(blocks))


def admin_price_alert(count: int) -> str:
    return (f"⚠️ <b>Giá lệch</b>: {count} chỗ trong shop (gói lớn rẻ hơn gói nhỏ, hoặc một món hiện nhiều giá). "
            "Bấm để xem và sửa.")

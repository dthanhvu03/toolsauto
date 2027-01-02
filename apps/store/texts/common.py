"""Dùng chung: menu, hãng và danh mục, cách viết tiền / giờ / tên món, đọc số khách gõ."""

from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime

from store import fill
from store.db import ICT, Product, StoreError, User
from store.pricing import Markup
from store.suppliers import FATCAT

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


def ict_time(iso: str) -> str:
    return datetime.fromisoformat(iso).astimezone(ICT).strftime("%H:%M ngày %d/%m")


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


PRICE_CHANGED = "Giá món này vừa thay đổi, bạn xem lại rồi xác nhận nhé."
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


def ctv_tag(bps: int) -> str:
    return f" · 🤝 CTV −{percent(bps)}" if bps else ""


# ---------- tăng giá bán ----------

PREVIEW_MAX_ROWS = 25  # giữ tin dưới giới hạn 4096 ký tự


def markup_label(markup: Markup | None, supplier: str = FATCAT) -> str:
    if markup is None:
        return "theo mức chung"
    if not markup.value:
        return "giữ giá lẻ FatCat" if supplier == FATCAT else "chưa đặt giá, bằng vốn"
    return "+" + (percent(markup.value) if markup.kind == "pct" else vnd(markup.value))
CTV_MAX_BPS = 5_000


def parse_percent(text: str, max_bps: int = CTV_MAX_BPS) -> int | None:
    """"4" · "3,5%" → bps. Sai, bằng 0 hoặc quá mức trả None."""
    found = re.fullmatch(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*%?", (text or "").strip())
    bps = round(float(found[1].replace(",", ".")) * 100) if found else 0
    return bps if 0 < bps <= max_bps else None


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def user_link(user: User) -> str:
    if user.username:
        return f'<a href="https://t.me/{esc(user.username)}">@{esc(user.username)}</a>'
    return f'<a href="tg://user?id={user.user_id}">{esc(user.first_name or user.user_id)}</a>'

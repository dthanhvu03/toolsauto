"""Câu chữ thông báo đẩy của «báo mã» (chủ bot 25/12/2026: sửa lại thông báo đẩy trên app).

Bài kênh nguồn viết kiểu tán gẫu («Rẻ», «lụm», «CANH LẸ MẤY MÃ 12H MN ƠI»), để nguyên thì khách nhìn màn hình khoá không biết
là gì. Ở đây tách hai loại: **mã giảm** (tiêu đề là mức giảm, nội dung là điều kiện và các mã còn lại) và **món giá rẻ** (tiêu
đề là tên món + giá). Chỉ sắp lại chữ có trong bài, không thêm hay đoán số liệu; không đọc được thì giữ câu gốc đã dọn.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

TITLE_MAX, BODY_MAX, MORE_LINES = 64, 220, 3
SAMPLE_ORDER = 400_000  # đơn mẫu để chọn mã nêu ở tiêu đề (cùng số với web, lib/vouchers.ts)
TAP_CODE = "Chạm để lưu mã, lượt dùng có hạn."
TAP_ITEM = "Giá rẻ vừa lên. Chạm để xem món."

_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u203C\u2049\u2190-\u21FF\u2300-\u27BF\u2B00-\u2BFF\uFE0F\u200D]")
_BULLET = re.compile(r"^[\s►▶•▪◆◼●*+\-–—\u25A0-\u25FF]+")
_LINK_REST = re.compile(r"^(?:https?://)?(?:[\w-]+\.)*[a-z]{2,}/(?=\w*\d)\w{6,}$", re.I)  # «vn/9AQbZuerw3»: mẩu link bị cắt
_FILLER = re.compile(r"^(?:(?:nhanh tay|đang|back|các|thêm|vội|lẹ|típ|tiếp|canh lẹ|mấy)\s+)+(?=mã\b)", re.I)
_TAIL = re.compile(r"\s+(?:(?:này\s+)?(?:nè|nha|nhé|nhá)(?:\s+(?:mn|mng|mọi người|chị em|cả nhà)\b.*)?|(?:mn|mng)(?:\s+ơi\b.*)?)$", re.I)
# «Lỗi» ở kênh nguồn là shop để nhầm giá thấp; để nguyên thì khách tưởng món bị hỏng.
_CHEAP = re.compile(r"^(?:(?:(?:giá\s+)?rẻ|sập giá|lỗi(?:\s+giá)?|lụm|lượm|lẹ|vội|nhanh)(?:\s*[—–\-:]\s*|\s+))+", re.I)
_PAREN = re.compile(r"\s*\([^)]*\)?")
_MONEY = r"\d[\d.,]*\s?(?:K|TR\d*|đ)(?![^\W\d_])"
_CAP = re.compile(rf"(?:tối đa|max)\s*({_MONEY})", re.I)
_MIN = re.compile(rf"(?<!\w)(?:đơn(?:\s+từ)?|từ)\s*({_MONEY})", re.I)
_PAIR = re.compile(rf"({_MONEY})\s*/\s*({_MONEY})", re.I)
_PCT = re.compile(r"(?<!\d)(\d{1,2})\s?%")
_OFFER = re.compile(r"\d\s?%|(?<!\w)(?:mã|voucher|giảm|xtra|free\s?ship|fs|cào xu)(?!\w)", re.I)
_CODE = re.compile(r"^([A-Z][A-Z0-9]{5,19})(?:\s*,\s*[A-Z][A-Z0-9]{5,19})*\s+(?=(?:mã|giảm)\b)")  # mã nhập tay
_LIST = re.compile(r"(?<!\w)(?:áp\s*list|list áp)", re.I)
_ITEMS = re.compile(r"mua\s+(?:từ\s+)?(\d)\s*(?:sp|món|sản phẩm)", re.I)
_PICKY = re.compile(r"lọc\s*(?:user|acc|tài khoản|tk)", re.I)
_OTHER_SHOP = re.compile(r"^(?:mã\s+|deal\s+)?(?:lazada|tiktok)\b(?!.*shopee)", re.I)  # từ mục này trở xuống không phải mã Shopee
_HOURS = re.compile(r"(?<!\w)(\d{1,2})h(?!\w)", re.I)
_LEAD_HOURS = re.compile(r"^\d{1,2}h(?:\s*,\s*\d{1,2}h)*\s*:?\s*", re.I)
_PRICE = re.compile(r"(?<!\w)\d[\d.,x]*\s?(?:K|TR\d*|đ)?(?!\w)", re.I)
_VAGUE = re.compile(r"(?<!\w)(?:rẻ|lỗi|giá|lụm|lượm|lẹ|vội|nè|đây|nhanh|hot|ngon|kìa|bào|sập|sốc|deal|típ|tiếp|món|còn|chỉ)(?!\w)", re.I)
_SCOPES = ((r"acc mới|người mới|khách mới", "tài khoản mới"), (r"acc cũ", "tài khoản cũ"), (r"s?vip", "Shopee VIP"), (r"thiết yếu", "hàng thiết yếu"), (r"thời trang", "thời trang"), (r"bách h(?:oá|óa|oa)", "bách hoá"),
           (r"công nghệ|điện tử", "điện tử"), (r"làm đẹp|mỹ phẩm", "làm đẹp"), (r"free\s?ship|fs|mpvc", "freeship"), (r"xtra", "Xtra"),
           (r"mxh", "Facebook, Instagram"), (r"fb|facebook", "Facebook"), (r"instagram|ig", "Instagram"))
_SCOPES_RE = tuple((re.compile(rf"(?<!\w)(?:{p}|shopee{p})(?!\w)", re.I), name) for p, name in _SCOPES)


@dataclass(frozen=True)
class Offer:
    text: str      # «50% tối đa 500K»
    low: str       # «đơn từ 0đ, mua 2 món» hoặc «»
    scope: str
    code: str      # mã nhập tay
    hour: int | None
    score: float


@dataclass(frozen=True)
class Copy:
    title: str
    body: str
    kind: str      # "ma" | "mon"
    clear: bool    # False: câu chung chung, hai bài khác nhau có thể trùng chữ


def tidy(text: str) -> str:
    text = " ".join(_BULLET.sub("", _EMOJI.sub(" ", text)).split()).strip(" :")
    if text and text == text.upper() and any(c.isalpha() for c in text):
        text = text.lower()
    text = re.sub(r"\bshopee\b", "Shopee", text, flags=re.I)
    text = re.sub(r"\b(s?vip|fb)\b", lambda m: m.group(1).upper(), text, flags=re.I)
    text = re.sub(r"(?<=\d)\s?(k|tr)(?=\d*\b)", lambda m: m.group(1).upper(), text, flags=re.I)
    text = re.sub(r"(?<=\d)Đ(?!\w)", "đ", text)
    text = re.sub(r"(?<=\d)H\b", "h", text)
    return text[:1].upper() + text[1:]


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0].rstrip(" ,·—-+(") + "…"


def _vnd(raw: str) -> float:
    m = re.match(r"([\d.,]+)\s?(k|tr|đ)(\d*)", raw, re.I)
    if not m:
        return 0
    unit = m.group(2).lower()
    if unit == "đ":
        return float(re.sub(r"\D", "", m.group(1)) or 0)
    base = float(m.group(1).replace(",", ".").rstrip(".") if m.group(1).count(".") + m.group(1).count(",") <= 1 else 0)
    return base * 1000 if unit == "k" else base * 1_000_000 + (int(m.group(3)[0]) * 100_000 if m.group(3) else 0)


def _hour(text: str, at: datetime | None) -> int | None:
    """Khung giờ gần nhất tính từ lúc đăng; bài ghi «12h,15h,18h» lúc 13h thì là 15h."""
    hours = [int(h) for h in _HOURS.findall(_PAREN.sub("", text)) if int(h) < 24]
    if not hours:
        return None
    now = at.astimezone(timezone(timedelta(hours=7))).hour if at else 0
    return next((h for h in hours if h >= now), hours[0])


def _scope(text: str) -> str:
    if _PICKY.search(text) and not re.search(r"không lọc", text, re.I):
        return "tài khoản được chọn"
    text = _PAREN.sub("", text)
    return next((name for pattern, name in _SCOPES_RE if pattern.search(text)), "")


def _offers(row: str, under: str, at: datetime | None, listed: bool = False) -> list[Offer]:
    """Các mã rõ mức giảm trong một dòng. «giảm 50% tối đa 500K/0đ, 25% tối đa 200K/0đ» là hai mã."""
    code = _CODE.match(row)
    clean = _LEAD_HOURS.sub("", _PAREN.sub("", row[code.end():] if code else row))
    scope, out, pct = _scope(row) or _scope(under), [], ""
    items = _ITEMS.search(row)
    listed = listed or bool(_LIST.search(row))
    for part in re.split(r",\s+(?!tối đa|max)|\s\+\s", clean):
        found, pair, cap = _PCT.search(part), _PAIR.search(part), _CAP.search(part)
        low = _MIN.search(part)
        back = bool(re.search(r"hoàn\s+(?:xu\s+)?\d", part, re.I))
        if found:
            pct = found.group(1)
        elif re.search(r"giảm", part, re.I):
            pct = ""  # «giảm 30% tối đa 60K, giảm 49K/239K»: mã sau giảm thẳng tiền
        if found and not (cap or pair):
            continue
        if not found and not pair:
            continue
        top = cap.group(1) if cap else pair.group(1)
        floor = pair.group(2) if pair else low.group(1) if low else ""
        percent = int(found.group(1)) if found else int(pct or 0)
        text = f"{'hoàn xu ' if back else ''}{percent}% tối đa {top}" if percent else f"giảm {top}"
        saving = min(SAMPLE_ORDER * percent / 100, _vnd(top)) if percent else _vnd(top)
        if back or (floor and _vnd(floor) > SAMPLE_ORDER):
            saving = 0
        if scope or listed or items or code:
            saving /= 2
        terms = [f"đơn từ {floor}" if floor else "", f"mua từ {items.group(1)} món" if items else "", "theo danh sách" if listed else ""]
        out.append(Offer(text, ", ".join(t for t in terms if t), scope, code.group(1) if code else "", _hour(row, at), saving))
    return out


def _more(offer: Offer, lead: Offer) -> str:
    name = f"{offer.code}: " if offer.code else ""
    text = name + (offer.text if name else offer.text[:1].upper() + offer.text[1:]) + (f", {offer.low}" if offer.low else "")
    return text + (f" · {offer.scope}" if offer.scope and offer.scope != lead.scope else "")


def _codes(rows: list[str], at: datetime | None) -> Copy | None:
    """Bài có mã rõ mức giảm: tiêu đề là mã đáng dùng nhất, mỗi mã còn lại một dòng. Bài một câu thì giữ câu đó."""
    offers, under = [], rows[0]
    for i, row in enumerate(rows):
        if i and _OTHER_SHOP.match(row):
            break
        found = _offers(row, under, at, listed=i + 1 < len(rows) and bool(_LIST.match(rows[i + 1])))
        offers += found
        if not found and i and not _PCT.search(row):
            under = row  # «SHOPEE VIP», «HÀNG THIẾT YẾU»: tiêu đề mục cho các dòng sau
    offers = list(dict.fromkeys(offers))
    if not offers or (len(rows) == 1 and len(offers) == 1 and not offers[0].code and not _PAIR.search(rows[0])):
        return None
    lead = max(offers, key=lambda o: o.score)
    # Giờ ở tiêu đề bài chỉ dùng khi không dòng mã nào tự ghi giờ: bài «săn mã 12h» vẫn có mã dùng được ngay.
    hour = lead.hour if any(o.hour is not None for o in offers) else _hour(rows[0], at)
    name = f"{'' if lead.text.startswith(('giảm', 'hoàn')) else 'mã '}{lead.text}"
    title = (f"⏰ {hour}h: {name}" if hour is not None else f"🎟 {name[:1].upper()}{name[1:]}") + (f" · {lead.scope}" if lead.scope else "")
    lines = [f"{lead.code + ': ' if lead.code else ''}{lead.low}"] if lead.low else [f"Nhập {lead.code}"] if lead.code else []
    rest = [_more(o, lead) for o in offers if o is not lead]
    lines += rest[:MORE_LINES] + ([f"và {len(rest) - MORE_LINES} mã khác"] if len(rest) > MORE_LINES else [])
    body = "\n".join(line[:1].upper() + line[1:] for line in lines)
    return Copy(_cut(title, TITLE_MAX), _cut(body, BODY_MAX) if body else TAP_CODE, "ma", True)


def compose(item: dict) -> Copy:
    """Bài relay → câu chữ cho màn hình khoá."""
    at = datetime.strptime(item["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if item.get("at") else None
    # Nhãn link («🔗 Lưu mã») không phải nội dung: bỏ.
    rows = [tidy("".join(p["t"] for p in line if "href" not in p)) for line in item["lines"]]
    rows = [r for r in rows if any(c.isalnum() for c in r) and not _LINK_REST.match(r)]
    if not rows:
        return Copy("🎟 Có mã Shopee mới", "Chạm để xem và lưu mã.", "ma", False)
    if any(_OFFER.search(r) for r in rows):
        found = _codes(rows, at)
        if found:
            return found
        head = _TAIL.sub("", _FILLER.sub("", rows[0])) or rows[0]
        terms = [re.sub(r"\s+tại$", "", _TAIL.sub("", r)) for r in rows[1:] if re.search(r"\d\s?(?:%|K\b|TR|đ)", r)][:MORE_LINES]
        icon = "⏰" if _HOURS.search(head) else "🎟"
        return Copy(f"{icon} {_cut(head[:1].upper() + head[1:], TITLE_MAX)}", _cut("\n".join(terms), BODY_MAX) or TAP_CODE, "ma", True)
    return _items(rows)


def _items(rows: list[str]) -> Copy:
    head = _TAIL.sub("", _CHEAP.sub("", rows[0] + " ").strip())
    others = [r for r in rows[1:] if _PRICE.search(r) and re.search(r"\d\s?(?:K|TR|đ)", r)]
    if not re.search(r"[^\W\d_]{2,}", _VAGUE.sub(" ", _PRICE.sub(" ", head))) and "deal" not in head.lower():
        price = re.search(r"\d[\d.,]*\s?(?:K|TR\d*)(?!\w)", head)  # «Rẻ», «Lụm», «1K»: bài chỉ có ảnh
        return Copy(f"🛒 Món giá {price.group(0)} vừa lên" if price else "🛒 Món giá rẻ vừa lên", "Chạm để xem món.", "mon", False)
    timed = _HOURS.search(head)
    title = f"{'⏰' if timed else '🛒'} {_cut(head[:1].upper() + head[1:], TITLE_MAX)}"
    if others:
        body = ", ".join(others[:MORE_LINES]) + (f" và {len(others) - MORE_LINES} món khác" if len(others) > MORE_LINES else "")
        return Copy(title, _cut(body, BODY_MAX), "mon", True)
    return Copy(title, "Chạm để xem trước món và giờ mở bán." if timed else TAP_ITEM, "mon", True)


def tag_of(item: dict, copy: Copy) -> str:
    """Hai kênh nguồn đăng cùng một mã thì tin sau thay tin trước trên máy khách, không chồng hai tin giống hệt."""
    return f"bao-ma-{zlib.crc32((copy.title + copy.body).encode()):08x}" if copy.clear else f"bao-ma-{item['id']}"

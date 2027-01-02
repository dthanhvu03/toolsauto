"""Một món, nhiều nguồn (PLAN-258).

Khách thấy một món với một giá bán (giá của món chính). Món của nguồn khác được admin gắn vào làm nguồn dự phòng
(`products.fill_for` = id món chính). Lúc khách mua, bot lấy ở nguồn rẻ nhất đang dùng được; nguồn đó hết thì nguồn
khác tự lên thay. Giá bán không đổi theo nguồn. Nguồn dự phòng bảo hành ngắn hơn món chính thì không dùng (`covers`).

Nguồn dự phòng chỉ được dùng khi còn lãi ít nhất `floor` so với giá bán (mặc định 2.000đ hoặc 5%, lấy số lớn hơn;
admin đặt riêng từng món được). Món chính giữ quy tắc giá như trước.

File này chỉ có phép tính, không đọc DB và không gọi mạng.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from store.suppliers import FATCAT, IDEMPOTENT

MIN_MARGIN_VND = 2_000
MIN_MARGIN_BPS = 500  # 5%
FULL_WARRANTY = 10**6  # giờ: bảo hành trọn gói
MARGIN_KEY = "fill_margin:{}"  # state: lãi tối thiểu riêng của món chính (đồng)


def floor(price: int, override: int | None = None) -> int:
    """Lãi tối thiểu mỗi món khi lấy ở nguồn dự phòng."""
    if override is not None:
        return max(int(override), 0)
    return max(MIN_MARGIN_VND, -(-price * MIN_MARGIN_BPS // 10_000))


@dataclass(frozen=True)
class Source:
    product_id: int
    supplier: str
    cost: int | None
    stock: int
    available: bool
    max_quantity: int | None
    backup: bool  # False = món chính


def usable(src: Source, price: int, margin: int, quantity: int, on: set[str]) -> bool:
    """Nguồn bán được `quantity` món cho món có giá `price` không. Ví nguồn xét riêng (thiếu ví vẫn bán, đơn chờ nạp)."""
    if not src.available or src.stock < quantity or (src.supplier != FATCAT and src.supplier not in on):
        return False
    if src.max_quantity and quantity > src.max_quantity:
        return False
    if src.backup:
        return src.cost is not None and src.cost + margin <= price
    return True


def rank(src: Source, quantity: int, funds: int | None) -> tuple:
    """Nhỏ trước: ví đủ, giá vốn thấp, nguồn có mã chống mua trùng, còn nhiều hàng, món chính trước dự phòng."""
    short = funds is not None and src.cost is not None and funds < src.cost * quantity
    safe = src.supplier == FATCAT or src.supplier in IDEMPOTENT
    return (short, src.cost if src.cost is not None else 0, not safe, -src.stock, src.backup, src.product_id)


def pick(sources: list[Source], price: int, margin: int, quantity: int, on: set[str],
         funds: dict[str, int | None], skip: set[int] = frozenset()) -> Source | None:
    ok = [s for s in sources if s.product_id not in skip and usable(s, price, margin, quantity, on)]
    return min(ok, key=lambda s: rank(s, quantity, funds.get(s.supplier)), default=None)


def shown_stock(sources: list[Source], price: int, margin: int, on: set[str]) -> int:
    """Số khách thấy: nhiều nhất một nguồn giao được. Một đơn chỉ lấy ở một nguồn nên không cộng các nguồn."""
    return max((s.stock for s in sources if usable(s, price, margin, 1, on)), default=0)


# ---------- gợi ý ghép món giữa các nguồn ----------

_DURATION = re.compile(r"(\d+)\s*(d|day|days|ngay|m|month|thang|y|year|nam)\b")
_WARRANTY = re.compile(r"\b(fw|bhf|full|kbh|nw|w\d+[hd]|bh\s*\d+\s*[hd])\b")
_AMOUNT = re.compile(r"\b(\d+(?:[.,]\d+)?\s*(?:k|b|m)?\$?|\d+\$)(?=\s|$)")
_DROP = {"acc", "cap", "tk", "tai", "khoan", "goi", "ban", "chinh", "chu", "slot", "link", "ai", "the", "token",
         "tokens", "credits", "credit", "pro", "plus", "vip", "ca", "nhan", "bh", "bhf", "kbh", "fw", "nw",
         "1", "va", "cho", "moi", "duoi"}
_UNIT_DAYS = {"d": 1, "day": 1, "days": 1, "ngay": 1, "m": 30, "month": 30, "thang": 30, "y": 365, "year": 365, "nam": 365}


def _plain(name: str) -> str:
    text = unicodedata.normalize("NFD", name.lower().replace("đ", "d"))
    text = re.sub(r"(\d+)\s*-\s*(\d+)(\s*[a-z])", r"\2\3", text)  # «28-30D», «14-28D»: lấy số sau
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = re.sub(r"[()\[\]|,+·_/-]", " ", text)
    text = re.sub(r"(\d+)\s*(?:billion|ty)\b", r"\1b", text)  # «2 Billion Token», «2 Tỷ Token» = 2B
    # «10M Credit» là 10 triệu, không phải 10 tháng: đổi sang nghìn để không lẫn với thời hạn.
    text = re.sub(r"(\d+)\s*m(?=\s*(?:credit|token))", r"\g<1>000k", text)
    return re.sub(r"\bchat\s+gpt\b", "chatgpt", text)


def describe(name: str) -> dict:
    """Đặc điểm để so hai món: chữ chính, số lượng (1B, 45K, 100$), thời hạn (ngày), bảo hành."""
    text = _plain(name)
    warranty = _WARRANTY.search(text)
    text = _WARRANTY.sub(" ", text)  # «W25D», «BH 6H» là hạn bảo hành, không phải hạn gói
    days = None
    for number, unit in _DURATION.findall(text):
        days = int(number) * _UNIT_DAYS[unit]
    rest = _DURATION.sub(" ", text)
    amounts = {a.replace(" ", "").replace(",", ".") for a in _AMOUNT.findall(rest)}
    words = {w for w in re.findall(r"[a-z][a-z0-9]*", rest) if w not in _DROP and len(w) > 1}
    return {"words": words, "amounts": amounts - {"1"}, "days": days,
            "warranty": re.sub(r"\s+", "", warranty.group(1)) if warranty else None}


# Hạng gói: ChatGPT Go và ChatGPT Plus chung chữ chính nhưng là hai món khác hẳn.
_TIERS = {"go", "plus", "team", "business", "max", "ultra", "super"}


def _tiers(name: str) -> set[str]:
    return _TIERS & set(re.findall(r"[a-z]+", _plain(name)))


@lru_cache(maxsize=50_000)
def same_goods(a: str, b: str) -> bool:
    """Hai tên có phải cùng một món không: chung chữ chính, cùng số lượng, cùng thời hạn. Bảo hành để admin xem."""
    return describe(a)["amounts"] == describe(b)["amounts"] and _same_kind(a, b)


def _size(amounts: set[str]) -> tuple[str, float] | None:
    """{"31b"} -> ("token", 31 tỷ); {"100$"} -> ("$", 100); {"300"} -> ("", 300). Không đúng một con số thì None."""
    found = re.fullmatch(r"(\d+(?:\.\d+)?)([kmb]?)(\$?)", next(iter(amounts))) if len(amounts) == 1 else None
    if found is None or not (number := float(found.group(1)) * {"": 1, "k": 1e3, "m": 1e6, "b": 1e9}[found.group(2)]):
        return None
    return found.group(3) or ("token" if found.group(2) else ""), number


NEAR_MAX = 5.0  # gói lệch quá bấy nhiêu lần thì không mời thay


@lru_cache(maxsize=50_000)
def size_gap(a: str, b: str) -> float | None:
    """Hai gói cùng món, cùng thời hạn mà khác dung lượng thì lệch bao nhiêu lần (30B và 31B: 1,03). Không so được: None."""
    x, y = _size(describe(a)["amounts"]), _size(describe(b)["amounts"])
    if x is None or y is None or x[0] != y[0] or not _same_kind(a, b):
        return None
    gap = max(x[1], y[1]) / min(x[1], y[1])
    return gap if gap <= NEAR_MAX else None


def _same_kind(a: str, b: str) -> bool:
    """Cùng chữ chính, cùng hạng gói, cùng thời hạn; chưa xét dung lượng."""
    x, y = describe(a), describe(b)
    if not x["words"] or not y["words"]:
        return False
    if (left := _tiers(a)) and (right := _tiers(b)) and not left & right:
        return False
    if (x["days"] or 30) != (y["days"] or 30) and (x["days"] or y["days"]):
        return False
    shared = x["words"] & y["words"]
    return bool(shared) and len(shared) / len(x["words"] | y["words"]) >= 0.5


def warranty_hours(name: str) -> int:
    """Số giờ bảo hành theo tên món. Không ghi thì coi như không có: không hứa thay nguồn."""
    value = describe(name)["warranty"]
    if value in {"fw", "bhf", "full"}:
        return FULL_WARRANTY
    number = re.search(r"(\d+)([hd])$", value or "")
    return int(number.group(1)) * (24 if number.group(2) == "d" else 1) if number else 0


def covers(main: str, backup: str) -> bool:
    """Khách mua món chính theo bảo hành ghi trên món chính, nên nguồn dự phòng không được bảo hành ngắn hơn."""
    return warranty_hours(backup) >= warranty_hours(main)


def warranty(name: str) -> str:
    """Nhãn bảo hành đọc được, để admin so trước khi duyệt."""
    value = describe(name)["warranty"]
    if value in {"fw", "bhf", "full"}:
        return "bảo hành full"
    if value in {"kbh", "nw"}:
        return "không bảo hành"
    return f"bảo hành {value.upper()}" if value else "không ghi bảo hành"

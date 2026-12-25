"""Soát giá các món khách đang thấy (PLAN-259). Chỉ phát hiện và báo admin, không tự đổi giá.

Món được xếp theo dòng hàng (chữ chính trong tên, vd «muse») và dung lượng: số lượng (1B, 45K, 100$) hoặc thời hạn
(ngày). Trong một dòng hàng:
- «dao»: gói lớn hơn mà rẻ hơn gói nhỏ (vd Muse 2B 4.400đ, Muse 4B 2.900đ).
- «gan»: gói lớn gấp từ 2 lần mà gói nhỏ đã bằng 90% giá gói lớn (vd 1B 2.700đ, 4B 2.900đ).
- «trung»: cùng dung lượng mà hiện nhiều dòng (vd Muse 1B 2.200đ và 2.700đ).
Chỉ xét món đang bán và còn hàng: món hết hàng khách không mua được nên chưa cần sửa.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from itertools import combinations

from store import fill

NEAR = 0.9  # gói nhỏ bằng từ 90% giá gói lớn thì coi là lệch
MIN_STEP = 2  # gói lớn phải gấp ít nhất bấy nhiêu lần gói nhỏ mới xét «gan»
_UNITS = {"": 1, "k": 1e3, "m": 1e6, "b": 1e9}


@dataclass(frozen=True)
class Item:
    id: int
    name: str
    price: int


@dataclass(frozen=True)
class Issue:
    kind: str  # dao · gan · trung
    items: tuple[Item, ...]


def size(name: str) -> tuple[tuple, float] | None:
    """(dòng hàng, dung lượng) của một món; None khi tên không cho biết dung lượng."""
    info = fill.describe(name)
    if not info["words"]:
        return None
    if len(info["amounts"]) == 1:
        amount = next(iter(info["amounts"]))
        match = re.fullmatch(r"([\d.]+)([kmb]?)\$?", amount)
        if match:  # 100$ và 10M token là hai thước đo khác nhau, không so với nhau
            # Credit cùng số lượng mà khác hạn dùng (1 ngày / 1 tháng) cũng là hai món khác nhau.
            return (frozenset(info["words"]), "usd" if amount.endswith("$") else "amount", info["days"]), float(match.group(1)) * _UNITS[match.group(2)]
    if not info["amounts"] and info["days"]:
        return (frozenset(info["words"]), "days"), float(info["days"])
    return None


def check(items: list[Item]) -> list[Issue]:
    families: dict[tuple, list[tuple[float, Item]]] = {}
    for item in items:
        found = size(item.name)
        if found:
            families.setdefault(found[0], []).append((found[1], item))
    issues: list[Issue] = []
    for rows in families.values():
        rows.sort(key=lambda r: (r[0], r[1].price))
        for (qa, a), (qb, b) in combinations(rows, 2):
            if qa == qb:
                continue
            if b.price < a.price:
                issues.append(Issue("dao", (a, b)))
            elif qb >= MIN_STEP * qa and a.price >= NEAR * b.price:
                issues.append(Issue("gan", (a, b)))
        by_size: dict[float, list[Item]] = {}
        for q, item in rows:
            by_size.setdefault(q, []).append(item)
        issues += [Issue("trung", tuple(same)) for same in by_size.values() if len(same) > 1]
    order = {"dao": 0, "trung": 1, "gan": 2}
    return sorted(issues, key=lambda i: (order[i.kind], i.items[0].name))


def signature(issues: list[Issue]) -> str:
    """Dấu của danh sách lỗi: đổi thì mới báo admin lại."""
    raw = "|".join(f"{i.kind}:" + ",".join(f"{x.id}={x.price}" for x in i.items) for i in issues)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]

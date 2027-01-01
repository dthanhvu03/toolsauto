"""Món «nâng chính chủ» (PLAN-284): nguồn làm trên tài khoản của khách nên cần email hoặc số điện thoại trước khi mua.

Chỉ nhận đúng hai loại đó. Không bao giờ hỏi hay nhận mật khẩu: món nguồn đòi mật khẩu thì bot không bán.
Khách nhập xong thì giữ ở state `cinput:<khách>:<món>` tới lúc mua; mua xong chuyển vào đơn (`orders.customer_input`).
"""

from __future__ import annotations

import re

EMAIL, PHONE = "email", "phone"
LABELS = {EMAIL: "Email", PHONE: "Số điện thoại"}
_EMAIL = re.compile(r"[a-z0-9._%+\-]{1,64}@[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9\-]*[a-z0-9])?)*\.[a-z]{2,24}")
_PHONE = re.compile(r"(?:\+?84|0)([35789]\d{8})")


def key(user_id: int, product_id: int) -> str:
    return f"cinput:{user_id}:{product_id}"


def clean(kind: str, text: str) -> str | None:
    """Email / số điện thoại đã chuẩn hoá; có gì thừa (mật khẩu, hai địa chỉ…) thì None để hỏi lại."""
    value = text.strip()
    if kind == EMAIL:
        value = value.lower()
        return value if len(value) <= 120 and _EMAIL.fullmatch(value) else None
    if kind == PHONE:
        found = _PHONE.fullmatch(re.sub(r"[\s.\-()]", "", value))
        return f"0{found[1]}" if found else None
    return None


def label(kind: str | None) -> str:
    return LABELS.get(kind or "", "Thông tin")

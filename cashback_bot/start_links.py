"""Mã trong link mở Cashbot `t.me/<bot>?start=<mã>` từ web chondogiadung (PLAN-206 mục 2).

Một chỗ ghép (web Python, JS trang Flash qua `templates`) và một chỗ đọc (bot), để đổi quy ước ở đây là hai bên cùng
đổi. Telegram chỉ nhận chữ, số, gạch dưới, tối đa 64 ký tự.

- `web`: mở bot từ menu web (nguồn khách «web»).
- `w_<shop>_<item>`: món Shopee (PLAN-205 Đợt 2): bot tạo link như khi khách tự dán.
- `tt_<product>`: món TikTok Shop (PLAN-205 §9).
- `f_<giờ mở unix>_<shop>_<item>`: nhắc giờ Flash Sale (PLAN-205 Đợt 4, `flash_remind`).
"""

from __future__ import annotations

import re

WEB = "web"
DEAL = "w_{shop}_{item}"
TIKTOK = "tt_{product}"
REMIND = "f_{start}_{shop}_{item}"

DEAL_RE = re.compile(r"w_(\d{1,12})_(\d{1,15})")
TIKTOK_RE = re.compile(r"tt_(\d{6,25})")
REMIND_RE = re.compile(r"f_(\d{10})_(\d{1,12})_(\d{1,15})")


def url(bot: str, code: str) -> str:
    """Link mở bot với mã; chưa cấu hình bot thì chuỗi rỗng."""
    return f"{bot}?start={code}" if bot else ""


def web(bot: str) -> str:
    return url(bot, WEB)


def deal(bot: str, shop_id: int, item_id: int) -> str:
    return url(bot, DEAL.format(shop=shop_id, item=item_id))


def tiktok(bot: str, product_id: str | int) -> str:
    return url(bot, TIKTOK.format(product=product_id))


def remind(bot: str, start: int, shop_id: int, item_id: int) -> str:
    return url(bot, REMIND.format(start=start, shop=shop_id, item=item_id))


def templates(bot: str) -> dict[str, str]:
    """Mẫu cho JS: thay `{shop}`, `{item}`, `{start}`, `{product}` bằng số của món (ô dán link trang chủ, PLAN-207)."""
    return {"deal": url(bot, DEAL), "remind": url(bot, REMIND), "tiktok": url(bot, TIKTOK), "web": web(bot)} if bot else {}

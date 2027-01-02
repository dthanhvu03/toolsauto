"""Tên shop, tên miền, tên bot, link Zalo: khai MỘT lần trong ``.env``, mọi app đọc từ đây (PLAN-297).

Chưa khai thì dùng tên mẫu để app vẫn chạy được. Biến môi trường thắng ``.env``; tên biến cũ vẫn đọc được.
Web Next.js đọc cùng các biến này lúc build (``apps/web/next.config.ts``).
"""

from __future__ import annotations

import html
import os
import re
import unicodedata
from pathlib import Path

from dotenv import dotenv_values

_ENV = {**dotenv_values(Path(__file__).resolve().parents[1] / ".env"), **os.environ}


def _first(*keys: str, default: str = "") -> str:
    """Giá trị đầu tiên đã khai trong các tên biến (tên mới đứng trước, tên cũ đứng sau)."""
    for key in keys:
        value = (_ENV.get(key) or "").strip()
        if value:
            return value
    return default


def zalo_url(raw: str | None, default: str = "") -> str:
    """Link Zalo: trống hoặc link lạ thì lấy mặc định, «off» tắt."""
    value = (raw or "").strip()
    if value.lower() == "off":
        return ""
    return value if value.startswith("https://zalo.me/") and '"' not in value else default


def page_codes(raw: str) -> dict[str, str]:
    """`tod:Tin Ở Đây, al:An Linh` → {"tod": "Tin Ở Đây", "al": "An Linh"}; mục viết sai thì bỏ qua."""
    pairs = (item.partition(":") for item in raw.split(","))
    return {code.strip().lower(): name.strip() for code, _, name in pairs if code.strip() and name.strip()}


def plain(text: str) -> str:
    """Chữ thường, không dấu: dùng để dò tên trong câu đã bỏ dấu."""
    folded = unicodedata.normalize("NFKD", text.lower().replace("đ", "d"))
    return " ".join("".join(c for c in folded if not unicodedata.combining(c)).split())


SHOP_NAME = _first("STORE_SHOP_NAME", default="AI Store")
SHOP_NAME_HTML = html.escape(SHOP_NAME)  # chèn vào tin Telegram (HTML)
STORE_BOT = _first("STORE_BOT_USERNAME", default="your_store_bot").lstrip("@")
CASHBACK_BOT = _first("CASHBACK_BOT_USERNAME", "STORE_CASHBOT_USERNAME", default="your_cashback_bot").lstrip("@")
CASHBACK_ZALO_URL = zalo_url(_first("CASHBACK_ZALO_URL", "STORE_CASHBOT_ZALO_URL"))
CASHBACK_ZALO_NAME = _first("CASHBACK_ZALO_NAME", default="Bot hoàn tiền")
SITE_NAME = _first("SITE_NAME", "STORE_SITE_NAME", default="Săn Deal")
SITE_NAME_HTML = html.escape(SITE_NAME)
SITE_DOMAIN = re.sub(r"^https?://|/.*$", "", _first("SITE_DOMAIN", default="example.com").lower())
SITE_URL = f"https://{SITE_DOMAIN}"
SITE_HOSTS = frozenset({SITE_DOMAIN, f"www.{SITE_DOMAIN}"})
# Mã trong link bài đăng (?start=tod_c12) → tên trang, dùng cho báo cáo nguồn khách
PAGE_CODES = page_codes(_first("CASHBACK_PAGE_CODES"))

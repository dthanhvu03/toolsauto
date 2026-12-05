"""Trang HTML công khai. Sửa chữ và kiểu ở file HTML, không sửa api_server."""

from __future__ import annotations

from html import escape
from pathlib import Path

from store_bot.config import Settings, telegram_url

_DIR = Path(__file__).resolve().parent


def _page(filename: str, **values: str) -> str:
    text = (_DIR / filename).read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace(f"__{key}__", value)
    leftover = [
        token for token in ("__SHOP_NAME__", "__GUIDE_URL__", "__API_ORIGIN__", "__AI_BOT_URL__", "__CASHBOT_URL__")
        if token in text
    ]
    if leftover:
        raise RuntimeError(f"{filename} còn chỗ trống: {', '.join(leftover)}")
    return text


def guide_html(settings: Settings) -> str:
    """Trang đại lý mở trên trình duyệt. Không khóa, không số dư, không webhook."""
    base = escape((settings.api_public_url or "").rstrip("/"))
    return _page(
        "guide.html",
        SHOP_NAME=escape(settings.shop_name or "API"),
        API_ORIGIN=base or "https://địa-chỉ-kèm-khóa",
    )


def landing_html(settings: Settings) -> str:
    """Hai cửa công khai. Không giá, không tỷ lệ hoàn, không mã mời nội bộ."""
    origin = (settings.api_public_url or "").rstrip("/")
    return _page(
        "landing.html",
        SHOP_NAME=escape(settings.shop_name or "Cửa hàng"),
        GUIDE_URL=escape(f"{origin}/huong-dan"),
        AI_BOT_URL=escape(telegram_url(settings.bot_username)),
        CASHBOT_URL=escape(telegram_url(settings.cashbot_username)),
    )

"""Trang /ai-store (PLAN-233): danh mục món AI Store đọc thẳng từ DB bot, đúng danh sách khách đang thấy trong bot.

Chỉ hiện giá lẻ, bảo hành, còn / hết hàng. Không hiện giá vốn, nguồn hàng, giá CTV, số tồn chính xác.
Thanh toán vẫn trong bot: nút mua mở bot ở đúng món (?start=buy_<món>).
"""

from __future__ import annotations

import json
from html import escape

from store import messages as msg
from store.config import Settings, telegram_url
from store.db import Product
from store.pricing import SMALL_ORDER
from store.site import _canonical, _icon, _vnd
from store.site.info import _render, _section, _steps

TITLE = "AI Store: tài khoản AI giá tốt"
LEAD = "ChatGPT, Claude, Gemini, Muse AI và nhiều món khác. Xem giá ở đây, mua và nhận hàng tự động trong bot Telegram."
CAT_ICONS = {"gpt": "sparkles", "claude": "sparkles", "gemini": "sparkles", "muse": "sparkles", "api_claude": "smartphone", "api_codex": "smartphone", "api_ai": "smartphone", "api_deepseek": "smartphone", "design": "sparkles", "video": "clapperboard",
             "ai": "zap", "facebook": "facebook", "mail": "message-circle", "vpn": "shield-check", "office": "landmark",
             "fun": "star"}
DESC_MAX = 600  # mô tả dài (hướng dẫn đăng nhập…) cắt bớt; đủ trong bot


def _state(product: Product) -> tuple[str, str]:
    if product.contact_only:
        return "ask", "Hỏi shop còn hàng"
    return ("in", "Còn hàng") if product.stock > 0 else ("out", "Hết hàng")


def _card(product: Product, bot: str) -> str:
    state, label = _state(product)
    guarantee = msg.warranty(product.name)
    desc = (f"Từ {SMALL_ORDER} cái: {_vnd(product.price)}/cái. " if product.small_extra else "") + product.description.strip()
    if len(desc) > DESC_MAX:
        desc = desc[:DESC_MAX].rstrip() + "…"
    more = (f'<details><summary>{_icon("chevron-down")}Mô tả</summary><p>{escape(desc)}</p></details>' if desc else "")
    link = f"{bot}?start=buy_{product.id}" if bot else ""
    action = "Hỏi shop trong bot" if state == "ask" else "Mua trong bot" if state == "in" else "Xem trong bot"
    button = (f'<a class="btn {"main" if state != "out" else "ghost"}" href="{escape(link)}" target="_blank" '
              f'rel="noopener" data-ai="{product.id}">{_icon("send")}<span>{action}</span></a>' if link else "")
    was = f"<s>{_vnd(product.regular_price)}</s> " if product.regular_price else ""
    return (f'<article class="ai-card {state}"><h3>{escape(product.name)}</h3>'
            f'<div class="ai-meta">{was}<b>{_vnd(product.one_price)}</b><span class="ai-st">{label}</span></div>'
            + (f'<p class="ai-bh">{_icon("shield-check")}Bảo hành: {escape(guarantee)}</p>' if guarantee else "")
            + more + button + "</article>")


def _schema(products: list[Product], settings: Settings) -> str:
    """Danh sách món đang mua được. Trang cũ này không có ảnh món nên không khai Product (Google bắt buộc có image)."""
    url = _canonical(settings) + "ai-store"
    shown = [p for p in products if p.contact_only or p.stock > 0]
    data = json.dumps({"@context": "https://schema.org", "@type": "ItemList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": p.name, "url": f"{url}#mon-{p.id}"} for i, p in enumerate(shown)]},
        ensure_ascii=False)
    return '<script type="application/ld+json">' + data.replace("</", "<\\/") + "</script>"


def ai_store_html(settings: Settings, products: list[Product]) -> str:
    bot = telegram_url(settings.bot_username)
    groups = msg.by_category(products)
    chips = "".join(f'<a class="chip" href="#nhom-{c.key}">{_icon(CAT_ICONS.get(c.key, "layout-grid"))}'
                    f'{escape(c.label)}<small>{len(items)}</small></a>' for c, items in groups)
    sections = "".join(
        f'<section class="ai-group" id="nhom-{c.key}"><h2>{_icon(CAT_ICONS.get(c.key, "layout-grid"))}{escape(c.label)}</h2>'
        '<div class="ai-grid">' + "".join(f'<div id="mon-{p.id}">{_card(p, bot)}</div>' for p in items) + "</div></section>"
        for c, items in groups)
    empty = "" if products else '<p class="hint">Shop đang cập nhật món, bạn quay lại sau nhé.</p>'
    how = _section("Mua thế nào?", "circle-help", _steps([
        ("store", "Chọn món", "Xem giá và bảo hành ở đây, bấm «Mua trong bot»."),
        ("wallet", "Thanh toán trong bot", "Trả bằng số dư ví hoặc quét mã QR ngân hàng, đúng số tiền của đơn."),
        ("package-check", "Nhận hàng", "Món tự động gửi ngay trong bot. Món ghi «Hỏi shop» thì shop xác nhận còn hàng trước, rồi bạn mới trả tiền."),
    ]))
    note = ('<p class="hint">Giá là giá lẻ hiện tại trong bot và có thể đổi theo nguồn hàng. '
            "Cộng tác viên xem giá riêng trong bot.</p>")
    body = (f'<nav class="chips ai-chips" aria-label="Nhóm món">{chips}</nav>' if chips else "") + empty + sections + note + how
    return _render(settings, "ai-store", TITLE, LEAD, body).replace("</head>", _schema(products, settings) + "</head>", 1)

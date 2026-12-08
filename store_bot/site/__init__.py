"""Trang HTML công khai. Sửa chữ và kiểu ở file HTML, không sửa api_server."""

from __future__ import annotations

import json
import re
from datetime import datetime
from html import escape
from pathlib import Path

from store_bot.config import Settings, telegram_url
from store_bot.site.deals import CATEGORIES, ICT, DealFeed, SiteDeal
from store_bot.site.flash import FlashFeed, FlashItem, FlashSlot, buy_link

_DIR = Path(__file__).resolve().parent
_TOKEN = re.compile(r"__[A-Z][A-Z_]*[A-Z]__")


def _page(filename: str, **values: str) -> str:
    """Điền `__KHOA__` trong một lượt: chữ trong giá trị (tên món…) không bị quét lại."""
    text = (_DIR / filename).read_text(encoding="utf-8")
    missing = sorted({token[2:-2] for token in _TOKEN.findall(text)} - values.keys())
    if missing:
        raise RuntimeError(f"{filename} còn chỗ trống: {', '.join(missing)}")
    return _TOKEN.sub(lambda match: values[match.group(0)[2:-2]], text)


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


def _num(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def _vnd(value: int) -> str:
    return _num(value) + "đ"


def _canonical(settings: Settings) -> str:
    hosts = sorted(settings.site_hosts, key=lambda h: (h.startswith("www."), h))
    return f"https://{hosts[0]}/" if hosts else "/"


def _emoji(cat: str) -> str:
    return CATEGORIES[cat].split(" ", 1)[0]


# Số ảnh đầu tải ngay; số thẻ flash server dựng sẵn (phần còn lại JS dựng từ dữ liệu JSON khi cần).
EAGER = 4
FIRST_PAGE = 40


def _img(src: str, alt: str, eager: bool) -> str:
    """Ảnh thẻ; vài ảnh đầu tải ngay (ưu tiên cao) để màn hình đầu không trống."""
    load = 'loading="eager" fetchpriority="high"' if eager else 'loading="lazy"'
    return (f'<img src="{escape(src)}" alt="{alt}" {load} decoding="async" width="300" height="300" '
            f'referrerpolicy="no-referrer" onerror="this.remove()">')


def _card(deal: SiteDeal, cashbot: str, hidden: bool, eager: bool = False) -> str:
    """Thẻ một món. Nút chính mở Cashbot đúng món (`?start=w_<shop>_<item>`), nút phụ mua thẳng (affiliate)."""
    rating = f"{deal.rating:.1f}".replace(".", ",")
    bot_url = f"{cashbot}?start=w_{deal.shop_id}_{deal.item_id}" if cashbot else deal.buy_url
    name = escape(deal.name)
    picture = _img(deal.thumb, name, eager) if deal.image else ""
    low = '<span class="low">Thấp nhất 30 ngày</span>' if deal.lowest_30d else ""
    cash_label = f"Mua có hoàn ~{_vnd(deal.cashback)}" if deal.cashback > 0 else "Mua qua bot hoàn tiền"
    save = _vnd(deal.usual - deal.price)
    shop = f' · {escape(deal.shop)}' if deal.shop else ""
    return (
        f'<article class="deal" id="d{deal.item_id}" data-id="{deal.item_id}" data-cat="{deal.cat}" '
        f'data-drop="{deal.drop_percent}" data-price="{deal.price}" data-cash="{deal.cashback}" data-name="{name}"'
        f'{" hidden" if hidden else ""}>'
        f'<a class="pic" href="{escape(bot_url)}" target="_blank" rel="noopener" tabindex="-1" aria-hidden="true">'
        f'<span class="ph">{_emoji(deal.cat)}</span>{picture}'
        f'<span class="drop">-{deal.drop_percent}%</span>{low}</a>'
        f'<div class="body"><h3 title="{name}">{name}</h3>'
        f'<div class="prices"><strong>{_vnd(deal.price)}</strong><s>{_vnd(deal.usual)}</s></div>'
        f'<p class="save">Rẻ hơn thường ngày {save}</p>'
        f'<p class="meta">★ {rating} · Đã bán {_num(deal.sold_30d)}/tháng{shop}</p>'
        f'<div class="cta"><a class="btn cash" href="{escape(bot_url)}" target="_blank" rel="noopener">{cash_label}</a>'
        f'<a class="btn buy" href="{escape(deal.buy_url)}" target="_blank" rel="nofollow sponsored noopener">'
        f"Mua ngay</a></div>"
        f'<button class="share" type="button">Chia sẻ cho bạn bè</button></div>'
        "</article>"
    )


def _chips(feed: DealFeed, cat: str) -> str:
    counts = {key: 0 for key in CATEGORIES}
    for deal in feed.deals:
        counts[deal.cat] += 1
    items = [("", "🌿 Tất cả", len(feed.deals))] + [(key, label, counts[key]) for key, label in CATEGORIES.items()]
    return "".join(
        f'<a class="chip{" empty" if not count else ""}" href="{"?cat=" + key if key else "/"}" data-cat="{key}" '
        f'aria-current="{str(key == cat).lower()}">{escape(label)}<small>{count}</small></a>'
        for key, label, count in items
    )


def _structured(feed: DealFeed, canonical: str) -> str:
    """JSON-LD ItemList cho Google (20 món đầu). `<` được mã hoá để không thoát khỏi thẻ script."""
    items = []
    for position, deal in enumerate(feed.deals[:20], start=1):
        product = {"@type": "Product", "name": deal.name,
                   "offers": {"@type": "Offer", "price": deal.price, "priceCurrency": "VND", "url": deal.buy_url,
                              "availability": "https://schema.org/InStock"}}
        if deal.image:
            product["image"] = deal.image
        items.append({"@type": "ListItem", "position": position, "url": f"{canonical}#d{deal.item_id}",
                      "item": product})
    data = {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": items}
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def _css() -> str:
    return (_DIR / "site.css").read_text(encoding="utf-8")


def _js() -> str:
    return (_DIR / "site.js").read_text(encoding="utf-8")


def _countdown(until: int) -> str:
    return f'<span class="clock" data-until="{until}">--:--:--</span>'


def _focus_slot(feed: FlashFeed, now: datetime) -> FlashSlot | None:
    """Khung đang diễn ra; chưa có thì khung sắp tới gần nhất."""
    return feed.slots[0] if feed.slots else None


def _slot_state(slot: FlashSlot, now: datetime) -> str:
    return "live" if slot.start <= now.timestamp() else "soon"


def _flash_banner(flash: FlashFeed | None, now: datetime) -> str:
    slot = _focus_slot(flash, now) if flash else None
    if slot is None or not slot.items:
        return ""
    live = _slot_state(slot, now) == "live"
    when = (f"Đang diễn ra · còn {_countdown(slot.end)}" if live and slot.end else "Đang diễn ra" if live
            else f"Bắt đầu sau {_countdown(slot.start)}")
    return (f'<a class="flashbar" href="/flash-sale"><span class="bolt">⚡</span><div><b>Flash Sale khung {slot.label()} · '
            f'{len(slot.items)} món</b><p>{when}</p></div><span class="go">Xem ngay</span></a>')


def deals_html(settings: Settings, feed: DealFeed, cat: str | None = None, flash: FlashFeed | None = None,
               now: datetime | None = None) -> str:
    """Trang chủ săn deal (PLAN-205). `cat` lạ coi như Tất cả."""
    chosen = cat if cat in CATEGORIES else ""
    cashbot = telegram_url(settings.cashbot_username)
    cashbot_web = f"{cashbot}?start=web" if cashbot else ""
    cards = "".join(_card(d, cashbot, bool(chosen) and d.cat != chosen, n < EAGER) for n, d in enumerate(feed.deals))
    visible = sum(1 for d in feed.deals if not chosen or d.cat == chosen)
    updated = (f"Cập nhật {feed.updated.astimezone(ICT):%H:%M %d/%m}" if feed.updated
               else "Deal mới lên lúc 7:00 sáng")
    count = len(feed.deals)
    description = (f"{count} món Shopee đang rẻ nhất 30 ngày, rẻ hơn giá thường ngày từ 10%. "
                   "Cập nhật mỗi giờ, có hoàn tiền qua bot." if count else
                   "Deal Shopee rẻ thật, so với lịch sử giá 30 ngày. Cập nhật mỗi giờ, có hoàn tiền qua bot.")
    canonical = _canonical(settings)
    cover = next((d.image for d in feed.deals if d.image), "")
    og_image = f'<meta property="og:image" content="{escape(cover)}">' if cover else ""
    return _page(
        "deals.html",
        BASE_CSS=_css(),
        BASE_JS=_js(),
        FLASH_BANNER=_flash_banner(flash, now or (flash.loaded if flash else None) or datetime.now(ICT)),
        SITE_NAME=escape(settings.site_name),
        DESCRIPTION=escape(description),
        CANONICAL=escape(canonical),
        OG_IMAGE=og_image,
        STRUCTURED=_structured(feed, canonical),
        COUNT=str(count),
        UPDATED=escape(updated),
        CHIPS=_chips(feed, chosen),
        CARDS=cards,
        NOTHING_HIDDEN="" if visible == 0 else " hidden",
        CASHBOT_URL=escape(cashbot_web),
    )


def _flash_card(item: FlashItem, settings: Settings, cashbot: str, remind: bool = False, eager: bool = False) -> str:
    name = escape(item.name)
    buy = escape(buy_link(item, settings.affiliate_id))
    bot = escape(f"{cashbot}?start=w_{item.shop_id}_{item.item_id}") if cashbot else ""
    picture = _img(item.thumb, name, eager) if item.image else ""
    old = f"<s>{_vnd(item.original)}</s>" if item.original > item.price else ""
    drop = f'<span class="drop">-{item.percent}%</span>' if item.percent else ""
    qty = f'<span class="qty">SL {_num(item.amount)}</span>' if item.amount else ""
    botlink = f'<a class="botlink" href="{bot}" target="_blank" rel="noopener">Hoàn qua bot</a>' if bot else ""
    if remind and cashbot:
        # Khung sắp mở: bot Cashbot nhắc trước giờ mở (`?start=f_<giờ>_<shop>_<item>`, PLAN-205 Đợt 4).
        alarm = escape(f"{cashbot}?start=f_{item.start}_{item.shop_id}_{item.item_id}")
        botlink = (f'<a class="btn remind" href="{alarm}" target="_blank" rel="noopener">🔔 Nhắc tôi</a>'
                   + botlink)
    return (
        f'<article class="deal" data-id="{item.item_id}" data-price="{item.price}" data-drop="{item.percent}" '
        f'data-qty="{item.amount}" data-name="{name}">'
        f'<div class="pic"><span class="ph">⚡</span><a class="pic-link" href="{buy}" target="_blank" '
        f'rel="nofollow sponsored noopener" tabindex="-1" aria-hidden="true">{picture}</a>{drop}{qty}'
        f'<button class="fav" type="button" aria-label="Lưu vào Yêu thích" aria-pressed="false">♥</button></div>'
        f'<div class="body"><h3 title="{name}">{name}</h3>'
        f'<div class="prices"><strong>{_vnd(item.price)}</strong>{old}</div>'
        f'<div class="cta"><a class="btn cash" href="{buy}" target="_blank" rel="nofollow sponsored noopener">'
        f"Mua ngay</a>{botlink}</div></div></article>"
    )


def _flash_data(items: tuple[FlashItem, ...], settings: Settings, cashbot: str, remind: bool) -> str:
    """Dữ liệu gọn của cả khung cho JS dựng thẻ khi lọc / xem thêm: DOM chỉ giữ thẻ đang hiện (vài chục thay vì 400)."""
    rows = [[i.item_id, i.shop_id, i.name, i.thumb if i.image else "", i.price,
             i.original if i.original > i.price else 0, i.percent, i.amount, i.start, buy_link(i, settings.affiliate_id)]
            for i in items]
    data = {"bot": cashbot, "remind": remind, "items": rows}
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def _slot_chip(slot: FlashSlot, chosen: FlashSlot, now: datetime) -> str:
    state = "Đang diễn ra" if _slot_state(slot, now) == "live" else f"Sắp mở · {slot.day()}"
    live = " live" if _slot_state(slot, now) == "live" else ""
    return (f'<a class="slot{live}" href="/flash-sale?slot={slot.start}" '
            f'aria-current="{str(slot is chosen).lower()}"><b>{slot.label()}</b><small>{state}</small></a>')


def flash_html(settings: Settings, feed: FlashFeed, slot: str | None = None, now: datetime | None = None) -> str:
    """Trang Flash Sale (PLAN-205 Đợt 3). `slot` = epoch giây của khung; lạ thì lấy khung đang diễn ra / sắp tới.
    Mốc giờ mặc định là lúc gom dữ liệu (`feed.loaded`), cùng mốc đã dùng để bỏ khung đã qua."""
    moment = now or feed.loaded or datetime.now(ICT)
    chosen = next((s for s in feed.slots if str(s.start) == (slot or "")), None) or _focus_slot(feed, moment)
    cashbot = telegram_url(settings.cashbot_username)
    items = chosen.items if chosen else ()
    if chosen is None:
        headline, status = "Flash Sale đang được cập nhật", "Dữ liệu cập nhật khoảng mỗi giờ"
    elif _slot_state(chosen, moment) == "live":
        headline = f"Flash Sale khung {chosen.label()} đang diễn ra"
        status = f"Còn {_countdown(chosen.end)}" if chosen.end else "Đang diễn ra"
    else:
        headline = f"Flash Sale khung {chosen.label()} ngày {chosen.day()} sắp mở bán"
        status = f"Bắt đầu sau {_countdown(chosen.start)} · bấm 🔔 để bot nhắc trước 5 phút"
    remind = chosen is not None and _slot_state(chosen, moment) == "soon"
    cover = next((i.image for i in items if i.image), "")
    description = (f"{len(items)} món Flash Sale Shopee khung {chosen.label()} ngày {chosen.day()}, xếp theo % giảm sâu "
                   "nhất. Lọc dưới 9K, dưới 29K, giảm từ 50%." if chosen else
                   "Món Flash Sale Shopee theo từng khung giờ, xếp theo % giảm sâu nhất.")
    return _page(
        "flash.html",
        BASE_CSS=_css(),
        BASE_JS=_js(),
        SITE_NAME=escape(settings.site_name),
        DESCRIPTION=escape(description),
        CANONICAL=escape(_canonical(settings) + "flash-sale"),
        OG_IMAGE=f'<meta property="og:image" content="{escape(cover)}">' if cover else "",
        HEADLINE=escape(headline),
        STATUS=status,
        COUNT=str(len(items)),
        SLOTS="".join(_slot_chip(s, chosen, moment) for s in feed.slots),
        CARDS="".join(_flash_card(i, settings, cashbot, remind, n < EAGER) for n, i in enumerate(items[:FIRST_PAGE])),
        DATA=_flash_data(items, settings, cashbot, remind),
        NOTHING_HIDDEN=" hidden" if items else "",
        EMPTY_TITLE="Chưa có món Flash Sale" if not feed.slots else "Khung này chưa có món",
        CASHBOT_URL=escape(f"{cashbot}?start=web" if cashbot else ""),
    )

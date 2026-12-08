"""Trang HTML công khai. Sửa chữ và kiểu ở file HTML, không sửa api_server."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from datetime import datetime
from html import escape
from pathlib import Path

from cashback_bot import start_links
from cashback_bot.pricing import PolicyResolution
from store_bot.config import Settings, telegram_url
from store_bot.site.cashback import cash_vnd
from store_bot.site.deals import CATEGORIES, ICT, DealFeed, SiteDeal
from store_bot.site.flash import FlashFeed, FlashItem, FlashSlot, buy_link
from store_bot.site.flash_prices import FlashPrice
from store_bot.site.tiktok import TikTokFeed, TikTokItem

logger = logging.getLogger("store_bot")
_DIR = Path(__file__).resolve().parent
_TOKEN = re.compile(r"__[A-Z][A-Z_]*[A-Z]__")


def _page(filename: str, **values: str) -> str:
    """Điền `__KHOA__` trong một lượt: chữ trong giá trị (tên món…) không bị quét lại."""
    text = (_DIR / filename).read_text(encoding="utf-8")
    missing = sorted({token[2:-2] for token in _TOKEN.findall(text)} - values.keys())
    if missing:
        # Mẫu HTML đọc từ đĩa mỗi lượt, mã Python chỉ đổi khi restart: mẫu mới có chỗ trống mà mã cũ chưa điền thì để
        # rỗng và ghi log, không trả 500 cả trang (08/12: /flash-sale lỗi 500 trong lúc chờ restart, PLAN-206).
        logger.error("[Site] %s còn chỗ trống chưa điền: %s", filename, ", ".join(missing))
    return _TOKEN.sub(lambda match: values.get(match.group(0)[2:-2], ""), text)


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


def _short(value: int) -> str:
    """Số gọn cho lượt bán: 1.770.313 → «1,7tr», 909.925 → «909k»."""
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}".rstrip("0").rstrip(".").replace(".", ",") + "tr"
    return f"{value // 1000}k" if value >= 10_000 else _num(value)


def _vnd(value: int) -> str:
    return _num(value) + "đ"


def _canonical(settings: Settings) -> str:
    hosts = sorted(settings.site_hosts, key=lambda h: (h.startswith("www."), h))
    return f"https://{hosts[0]}/" if hosts else "/"


def _emoji(cat: str) -> str:
    return CATEGORIES[cat].split(" ", 1)[0]


ICONS = (
    '<svg aria-hidden="true" width="0" height="0" style="position:absolute" xmlns="http://www.w3.org/2000/svg"><defs>'
    '<symbol id="i-leaf" viewBox="0 0 24 24"><path d="M5 19c0-8 5-14 15-15-1 10-7 15-15 15Z"/><path d="M5 19 13 11"/></symbol>'
    '<symbol id="i-search" viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></symbol>'
    '<symbol id="i-moon" viewBox="0 0 24 24"><path d="M20.5 15.2A9 9 0 0 1 8.8 3.5a9 9 0 1 0 11.7 11.7Z"/></symbol>'
    '<symbol id="i-sun" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11'
    'L19 19M5 19l1.5-1.5m11-11L19 5"/></symbol>'
    '<symbol id="i-bell" viewBox="0 0 24 24"><path d="M6 8a6 6 0 0 1 12 0c0 7 3 8 3 8H3s3-1 3-8m4.3 12a2 2 0 0 0 3.4 0"/></symbol>'
    '<symbol id="i-tag" viewBox="0 0 24 24"><path d="M3 12V4a1 1 0 0 1 1-1h8l9 9-9 9Z"/><circle cx="8" cy="8" r="1.5"/></symbol>'
    '<symbol id="i-bolt" viewBox="0 0 24 24"><path d="M13 2 4 14h7l-1 8 9-12h-7Z"/></symbol>'
    '<symbol id="i-music" viewBox="0 0 24 24"><path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>'
    '</symbol>'
    '<symbol id="i-gift" viewBox="0 0 24 24"><rect x="3" y="8" width="18" height="5" rx="1"/><path d="M5 13v8h14v-8M12 8v13M12 8'
    'S10.5 3 8 3.5 7 8 12 8Zm0 0s1.5-5 4-4.5S17 8 12 8Z"/></symbol>'
    '</defs></svg>'
)

# Trang của web: (đường dẫn, khoá, biểu tượng, nhãn tab dưới, nhãn menu trên). Tab «Hoàn tiền» mở Cashbot.
PAGES = (("/", "deal", "tag", "Shopee", "Deal Shopee"), ("/flash-sale", "flash", "bolt", "Flash Sale", "⚡ Flash Sale"),
         ("/tiktok", "tiktok", "music", "TikTok", "TikTok Shop"))


def _shell(settings: Settings, active: str) -> dict[str, str]:
    """Phần khung dùng chung: bộ biểu tượng, thanh trên (menu máy tính) và thanh tab dưới (điện thoại)."""
    cashbot = telegram_url(settings.cashbot_username)
    bot = escape(start_links.web(cashbot))
    current = lambda key: ' aria-current="page"' if key == active else ""
    nav = "".join(f'<a href="{path}"{current(key)}>{label}</a>' for path, key, _, _, label in PAGES)
    nav += (f'<a href="{bot}" target="_blank" rel="noopener">Hoàn tiền</a>' if bot else "") + '<a href="/ai-store">AI Store</a>'
    tabs = "".join(f'<a href="{path}"{current(key)}><svg><use href="#i-{icon}"/></svg>{label}</a>'
                   for path, key, icon, label, _ in PAGES)
    tabs += (f'<a href="{bot}" target="_blank" rel="noopener"><svg><use href="#i-gift"/></svg>Hoàn tiền</a>' if bot
             else '<a href="/ai-store"><svg><use href="#i-gift"/></svg>AI Store</a>')
    header = (f'<header><div class="head"><a class="brand" href="/"><span class="mark"><svg><use href="#i-leaf"/></svg></span>'
              f'{escape(settings.site_name)}</a><nav class="nav" aria-label="Điều hướng">{nav}</nav>'
              '<button class="theme" id="theme" type="button" aria-label="Đổi giao diện sáng tối"><svg class="moon"><use '
              'href="#i-moon"/></svg><svg class="sun"><use href="#i-sun"/></svg></button></div></header>')
    return {"ICONS": ICONS, "HEADER": header, "TABBAR": f'<nav class="tabbar" aria-label="Chuyển trang">{tabs}</nav>',
            "BASE_CSS": _css(), "BASE_JS": _js()}


# Số ảnh đầu tải ngay; số thẻ flash server dựng sẵn (phần còn lại JS dựng từ dữ liệu JSON khi cần).
EAGER = 4
FIRST_PAGE = 40


def _img(src: str, alt: str, eager: bool) -> str:
    """Ảnh thẻ; vài ảnh đầu tải ngay (ưu tiên cao) để màn hình đầu không trống."""
    load = 'loading="eager" fetchpriority="high"' if eager else 'loading="lazy"'
    return (f'<img src="{escape(src)}" alt="{alt}" {load} decoding="async" width="300" height="300" '
            f'referrerpolicy="no-referrer" onerror="this.remove()">')


def _reference(deal: SiteDeal) -> str:
    """Nhãn giá tham khảo kèm giờ bot soát với Shopee (PLAN-206, chủ bot: «hiển thị giá tham khảo»)."""
    return f"Giá tham khảo {(deal.checked or deal.seen).astimezone(ICT):%H:%M}"


def _card(deal: SiteDeal, cashbot: str, hidden: bool, eager: bool = False) -> str:
    """Thẻ một món. Nút chính mở Cashbot đúng món (`?start=w_<shop>_<item>`), nút phụ mua thẳng (affiliate)."""
    rating = f"{deal.rating:.1f}".replace(".", ",")
    bot_url = start_links.deal(cashbot, deal.shop_id, deal.item_id) or deal.buy_url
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
        f'<div class="prices"><strong>{_vnd(deal.price)}</strong><s>{_vnd(deal.usual)}</s>'
        f'<span class="ref">{_reference(deal)}</span></div>'
        f'<p class="save">Rẻ hơn thường ngày {save}</p>'
        f'<p class="meta">★ {rating} · Đã bán {_num(deal.sold_30d)}/tháng{shop}</p>'
        f'<div class="cta"><a class="btn cash" href="{escape(bot_url)}" target="_blank" rel="noopener">{cash_label}</a>'
        f'<a class="btn buy" href="{escape(deal.buy_url)}" target="_blank" rel="nofollow sponsored noopener">'
        f"Mua ngay</a></div>"
        f'<button class="share" type="button">Chia sẻ cho bạn bè</button></div>'
        "</article>"
    )


def _chips(feed: DealFeed, cat: str) -> str:
    return _chip_row([d.cat for d in feed.deals], cat, "/")


def _chip_row(cats: list[str], cat: str, base: str) -> str:
    """Danh mục kèm số món; `base` là trang của chip «Tất cả»."""
    counts = {key: cats.count(key) for key in CATEGORIES}
    items = [("", "🌿 Tất cả", len(cats))] + [(key, label, counts[key]) for key, label in CATEGORIES.items()]
    return "".join(
        f'<a class="chip{" empty" if not count else ""}" href="{base + "?cat=" + key if key else base}" data-cat="{key}" '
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
    cashbot_web = start_links.web(cashbot)
    cards = "".join(_card(d, cashbot, bool(chosen) and d.cat != chosen, n < EAGER) for n, d in enumerate(feed.deals))
    visible = sum(1 for d in feed.deals if not chosen or d.cat == chosen)
    updated = (f"Giá tham khảo · soát {feed.updated.astimezone(ICT):%H:%M %d/%m}" if feed.updated
               else "Deal mới lên lúc 7:00 sáng")
    count = len(feed.deals)
    description = (f"{count} món Shopee rẻ hơn giá thường ngày từ 10%. "
                   "Món mới mỗi giờ, giá soát với Shopee 15 phút một lần, có hoàn tiền qua bot." if count else
                   "Deal Shopee rẻ thật, so với lịch sử giá 30 ngày. Món mới mỗi giờ, có hoàn tiền qua bot.")
    canonical = _canonical(settings)
    cover = next((d.image for d in feed.deals if d.image), "")
    og_image = f'<meta property="og:image" content="{escape(cover)}">' if cover else ""
    return _page(
        "deals.html",
        **_shell(settings, "deal"),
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


def _flash_at(quote: FlashPrice) -> str:
    return datetime.fromtimestamp(quote.at, ICT).strftime("%H:%M")


def _flash_price(quote: FlashPrice | None) -> str:
    """Giá Flash đã soát qua ChoCode (PLAN-206 mức A); chưa soát thì nhắn xem trên Shopee như cũ."""
    if quote is None:
        return '<p class="meta">Giá Flash xem trên Shopee</p>'
    if not quote.in_stock:
        return f'<p class="meta">Hết suất lúc {_flash_at(quote)}</p>'
    was = f"<s>{_vnd(quote.strike)}</s>" if quote.strike > quote.price else ""
    return (f'<div class="prices"><strong>{_vnd(quote.price)}</strong>{was}'
            f'<span class="ref">Giá lúc {_flash_at(quote)}</span></div>')


def _flash_card(item: FlashItem, settings: Settings, cashbot: str, remind: bool = False, eager: bool = False,
                pct: int = 0, quote: FlashPrice | None = None) -> str:
    """`pct`: % hoàn trên giá trị đơn (PLAN-205 §11), 0 = chưa biết. `quote`: giá Flash đã soát (khung đang diễn ra)."""
    name = escape(item.name)
    buy = escape(buy_link(item, settings.affiliate_id))
    bot = escape(start_links.deal(cashbot, item.shop_id, item.item_id))
    picture = _img(item.thumb, name, eager) if item.image else ""
    if remind and cashbot:
        # Khung sắp mở: nút chính hẹn bot Cashbot nhắc trước giờ mở (`?start=f_<giờ>_<shop>_<item>`, PLAN-205 Đợt 4);
        # mua trước giờ là mua giá thường nên nút mở Shopee chỉ là «Xem trước».
        alarm = escape(start_links.remind(cashbot, item.start, item.shop_id, item.item_id))
        actions = (f'<a class="btn cash" href="{alarm}" target="_blank" rel="noopener">🔔 Nhắc tôi</a>'
                   f'<a class="btn buy" href="{buy}" target="_blank" rel="nofollow sponsored noopener">Xem trước</a>')
    elif bot:
        # Khung đang diễn ra: mua qua bot (có hoàn) là nút chính, mua thẳng Shopee là nút phụ.
        label = f"Mua có hoàn ~{pct}%" if pct else "Mua có hoàn"
        actions = (f'<a class="btn cash" href="{bot}" target="_blank" rel="noopener">{label}</a>'
                   f'<a class="btn buy" href="{buy}" target="_blank" rel="nofollow sponsored noopener">Mua ngay</a>')
    else:
        actions = f'<a class="btn cash" href="{buy}" target="_blank" rel="nofollow sponsored noopener">Mua ngay</a>'
    badge = f'<span class="drop back">Hoàn ~{pct}%</span>' if pct else ""
    return (
        f'<article class="deal" data-id="{item.item_id}" data-slot="{item.start}" data-name="{name}">'
        f'<div class="pic"><span class="ph">⚡</span><a class="pic-link" href="{buy}" target="_blank" '
        f'rel="nofollow sponsored noopener" tabindex="-1" aria-hidden="true">{picture}</a>{badge}'
        f'<button class="fav" type="button" aria-label="Lưu vào Yêu thích" aria-pressed="false">♥</button></div>'
        f'<div class="body"><h3 title="{name}">{name}</h3>'
        f'{_flash_price(quote)}'
        f'<div class="cta">{actions}</div></div></article>'
    )


def _flash_data(items: tuple[FlashItem, ...], settings: Settings, cashbot: str, remind: bool,
                pcts: dict[int, int], quotes: dict[int, FlashPrice] | None = None) -> str:
    """Dữ liệu gọn của cả khung cho JS dựng thẻ khi lọc / xem thêm: DOM chỉ giữ thẻ đang hiện (vài chục thay vì 400)."""
    # Không gửi giá / % / SL: từ 08/12 nguồn trả số xáo cho máy chủ mình, chủ bot quyết ẩn (PLAN-205 §10).
    # Giá ChoCode (PLAN-206) thì gửi được: [giá, giá gạch, còn hàng 1/0, giờ soát]; chưa soát = 0.
    quotes = quotes or {}
    rows = [[i.item_id, i.shop_id, i.name, i.thumb if i.image else "", i.start, buy_link(i, settings.affiliate_id),
             pcts.get(i.item_id, 0),
             *([q.price, q.strike, int(q.in_stock), _flash_at(q)] if (q := quotes.get(i.item_id)) else [0, 0, 1, ""])]
            for i in items]
    data = {"links": start_links.templates(cashbot), "remind": remind, "items": rows}
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


def _slot_chip(slot: FlashSlot, chosen: FlashSlot, now: datetime) -> str:
    state = "Đang diễn ra" if _slot_state(slot, now) == "live" else f"Sắp mở · {slot.day()}"
    live = " live" if _slot_state(slot, now) == "live" else ""
    return (f'<a class="slot{live}" href="/flash-sale?slot={slot.start}" '
            f'aria-current="{str(slot is chosen).lower()}"><b>{slot.label()}</b><small>{state}</small></a>')


def flash_html(settings: Settings, feed: FlashFeed, slot: str | None = None, now: datetime | None = None,
               cash_pct: Callable[[FlashItem], int] | None = None,
               price_of: Callable[[FlashItem], FlashPrice | None] | None = None) -> str:
    """Trang Flash Sale (PLAN-205 Đợt 3). `slot` = epoch giây của khung; lạ thì lấy khung đang diễn ra / sắp tới.
    Mốc giờ mặc định là lúc gom dữ liệu (`feed.loaded`), cùng mốc đã dùng để bỏ khung đã qua."""
    moment = now or feed.loaded or datetime.now(ICT)
    chosen = next((s for s in feed.slots if str(s.start) == (slot or "")), None) or _focus_slot(feed, moment)
    cashbot = telegram_url(settings.cashbot_username)
    items = chosen.items if chosen else ()
    # % hoàn từng món (món chưa tra được = 0); món có hoàn cao lên trước, còn lại giữ thứ tự nguồn.
    pcts = {i.item_id: cash_pct(i) for i in items} if cash_pct else {}
    quotes = {i.item_id: q for i in items if price_of and (q := price_of(i))}
    # Hết suất (đã soát) xuống cuối.
    items = tuple(sorted(items, key=lambda i: (i.item_id in quotes and not quotes[i.item_id].in_stock,
                                               -pcts.get(i.item_id, 0))))
    if chosen is None:
        headline, status = "Flash Sale đang được cập nhật", "Dữ liệu cập nhật khoảng 10 phút một lần"
    elif _slot_state(chosen, moment) == "live":
        headline = f"Flash Sale khung {chosen.label()} đang diễn ra"
        status = f"Còn {_countdown(chosen.end)}" if chosen.end else "Đang diễn ra"
    else:
        headline = f"Flash Sale khung {chosen.label()} ngày {chosen.day()} sắp mở bán"
        status = f"Bắt đầu sau {_countdown(chosen.start)} · bấm 🔔 để bot nhắc trước 5 phút"
    remind = chosen is not None and _slot_state(chosen, moment) == "soon"
    cover = next((i.image for i in items if i.image), "")
    description = (f"{len(items)} món Flash Sale Shopee khung {chosen.label()} ngày {chosen.day()}. Hẹn bot nhắc trước giờ "
                   "mở bán, mua qua bot được hoàn tiền." if chosen else
                   "Món Flash Sale Shopee theo từng khung giờ. Hẹn bot nhắc trước giờ mở bán.")
    return _page(
        "flash.html",
        **_shell(settings, "flash"),
        SITE_NAME=escape(settings.site_name),
        DESCRIPTION=escape(description),
        CANONICAL=escape(_canonical(settings) + "flash-sale"),
        OG_IMAGE=f'<meta property="og:image" content="{escape(cover)}">' if cover else "",
        HEADLINE=escape(headline),
        STATUS=status,
        COUNT=str(len(items)),
        UPDATED=escape(f"Cập nhật {feed.loaded.astimezone(ICT):%H:%M %d/%m}" if feed.loaded else "Đang tải dữ liệu"),
        SLOTS="".join(_slot_chip(s, chosen, moment) for s in feed.slots),
        CARDS="".join(_flash_card(i, settings, cashbot, remind, n < EAGER, pcts.get(i.item_id, 0),
                                  quotes.get(i.item_id))
                      for n, i in enumerate(items[:FIRST_PAGE])),
        DATA=_flash_data(items, settings, cashbot, remind, pcts, quotes),
        NOTHING_HIDDEN=" hidden" if items else "",
        EMPTY_TITLE="Chưa có món Flash Sale" if not feed.slots else "Khung này chưa có món",
        CASHBOT_URL=escape(start_links.web(cashbot)),
    )


def _tiktok_card(item: TikTokItem, cashbot: str, hidden: bool, eager: bool, cash: int = 0) -> str:
    """Thẻ TikTok: nút chính mở Cashbot đúng món (`?start=tt_<id>`), bot gửi link riêng có hoàn tiền; nút phụ
    «Mua ngay» qua `/tiktok/mua/<id>` (link affiliate của chủ bot, không hoàn), như thẻ Shopee."""
    name = escape(item.name)
    bot = escape(start_links.tiktok(cashbot, item.product_id))
    price = (f"<strong>{_vnd(item.price)}</strong>" if item.ceiling <= item.price
             else f"<strong><small>từ </small>{_vnd(item.price)}</strong>")
    score = f"{item.score:.1f}".replace(".", ",")
    shop = f" · {escape(item.shop)}" if item.shop else ""
    # Số tiền nằm ở nhãn trên ảnh; nút giữ ngắn để không xuống dòng ở lưới 2 cột.
    button = (f'<a class="btn cash" href="{bot}" target="_blank" rel="noopener">Mua có hoàn</a>' if bot else "")
    badge = f'<span class="drop back">Hoàn ~{_vnd(cash)}</span>' if cash else ""
    return (
        f'<article class="deal" id="t{item.product_id}" data-id="{item.product_id}" data-cat="{item.cat}" '
        f'data-price="{item.price}" data-sold="{item.sold}" data-cash="{cash}" data-name="{name}"{" hidden" if hidden else ""}>'
        f'<a class="pic" href="{bot}" target="_blank" rel="noopener" tabindex="-1" aria-hidden="true">'
        f'<span class="ph">{_emoji(item.cat)}</span>{_img(item.image, name, eager)}{badge}</a>'
        f'<div class="body"><h3 title="{name}">{name}</h3><div class="prices">{price}</div>'
        f'<p class="meta">★ {score} · Đã bán {_short(item.sold)}{shop}</p>'
        f'<div class="cta">{button}<a class="btn buy" href="/tiktok/mua/{item.product_id}" target="_blank" '
        f'rel="nofollow sponsored noopener">Mua ngay</a></div></div></article>'
    )


def tiktok_html(settings: Settings, feed: TikTokFeed, cat: str | None = None,
                policy: PolicyResolution | None = None) -> str:
    """Trang TikTok Shop (PLAN-205 §9): món bán chạy, đánh giá tốt, mua qua Cashbot để được hoàn."""
    chosen = cat if cat in CATEGORIES else ""
    cashbot = telegram_url(settings.cashbot_username)
    cards = "".join(_tiktok_card(i, cashbot, bool(chosen) and i.cat != chosen, n < EAGER, cash_vnd(i.commission, policy))
                    for n, i in enumerate(feed.items))
    visible = sum(1 for i in feed.items if not chosen or i.cat == chosen)
    updated = (f"Cập nhật {datetime.fromtimestamp(feed.loaded, ICT):%H:%M %d/%m}" if feed.loaded
               else "Đang cập nhật danh sách")
    cover = next((i.image for i in feed.items if i.image), "")
    return _page(
        "tiktok.html",
        **_shell(settings, "tiktok"),
        SITE_NAME=escape(settings.site_name),
        CANONICAL=escape(_canonical(settings) + "tiktok"),
        OG_IMAGE=f'<meta property="og:image" content="{escape(cover)}">' if cover else "",
        COUNT=str(len(feed.items)),
        UPDATED=escape(updated),
        CHIPS=_chip_row([i.cat for i in feed.items], chosen, "/tiktok"),
        CARDS=cards,
        NOTHING_HIDDEN="" if visible == 0 else " hidden",
        CASHBOT_URL=escape(start_links.web(cashbot)),
    )

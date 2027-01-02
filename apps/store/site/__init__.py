"""Trang HTML công khai. Sửa chữ và kiểu ở file HTML (`ui/`, PLAN-207), không sửa api_server."""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Callable
from datetime import date, datetime
from html import escape
from pathlib import Path

import brand
from cashback import offers, start_links
from cashback.outfit_catalog import BODIES, KINDS, OCCASIONS, STYLES
from cashback.affiliate import build_an_redir
from cashback.pricing import PolicyResolution
from cashback.deals import SEASONAL
from cashback.messages import buyer_name
from cashback.wallet import DEFAULT_MIN_WITHDRAW
from store.config import Settings, telegram_url
from store.site.cashback import cash_vnd
from store.site.deals import CATEGORIES, ICT, DealFeed, ShelfItem, SiteDeal
from store.site.flash import FlashFeed, FlashItem, FlashSlot, buy_link
from store.site.outfits import Outfit, OutfitItem
from store.site.flash_prices import FlashPrice
from store.site.proof import Proof
from store.site.buyer_reviews import Review
from store.site.cheaper import Alt
from store.site.shop_vouchers import ShopVoucher
from store.site.tet import TetPlan, plan as tet_plan
from store.site.tiktok import TikTokFeed, TikTokItem, product_url

logger = logging.getLogger("store")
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
    text = apply_offers(text)
    return _TOKEN.sub(lambda match: values.get(match.group(0)[2:-2], ""), text)


_OFFER = re.compile(r'(<b data-offer="(fb|ig)">)[^<]*')


def apply_offers(text: str) -> str:
    """Điền mức mã giảm từ một nguồn (`cashback.offers`, PLAN-223). Số ghi sẵn trong mẫu chỉ là dự phòng."""
    return _OFFER.sub(lambda m: f"{m.group(1)}{offers.CURRENT[m.group(2)].percent}%", text)


def guide_html(settings: Settings) -> str:
    """Trang đại lý mở trên trình duyệt. Không khóa, không số dư, không webhook."""
    base = escape((settings.api_public_url or "").rstrip("/"))
    return _page(
        "guide.html",
        SHOP_NAME=escape(settings.shop_name or "API"),
        API_ORIGIN=base or "https://địa-chỉ-kèm-khóa",
    )


def landing_html(settings: Settings, ga: bool = False) -> str:
    """Hai cửa công khai. Không giá, không tỷ lệ hoàn, không mã mời nội bộ. `ga`: bản /ai-store trên web (PLAN-216)."""
    origin = (settings.api_public_url or "").rstrip("/")
    return _page(
        "landing.html",
        GA=_ga(settings) if ga else "",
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


# --- Khung chung (PLAN-207): biểu tượng Lucide thật, không emoji -------------------------------------------------------

UI = "ui/"
# Biểu tượng danh mục (Lucide); nhãn danh mục lấy từ bot, bỏ emoji đầu nhãn.
CAT_ICONS = {"nu": "shopping-bag", "nam": "shirt", "dep": "sparkles", "be": "baby", "nha": "sofa", "dien": "smartphone",
             "thethao": "dumbbell", "anvat": "shopping-basket", "thucung": "paw-print", "dochoi": "toy-brick",
             "tet": "gift", "tetnu": "shopping-bag", "tetnam": "shirt", "tetdc": "house"}


def _icon(name: str, cls: str = "") -> str:
    extra = f" {cls}" if cls else ""
    return f'<svg class="ic{extra}" aria-hidden="true"><use href="#i-{name}"/></svg>'


def _cat_label(cat: str) -> str:
    return CATEGORIES[cat].split(" ", 1)[-1]


def _cat_icon(cat: str) -> str:
    return CAT_ICONS.get(cat, "layout-grid")


def _shopee_product(shop_id: int, item_id: int) -> str:
    return f"https://shopee.vn/product/{shop_id}/{item_id}"


# Menu chính (PLAN-224): theo việc khách cần làm, cùng 4 mục trên thanh trên và thanh dưới. (đường dẫn, khoá, biểu tượng, nhãn)
MENU = (("/", "shop", "shopping-bag", "Săn deal"), ("/ma-giam-gia", "ma-giam-gia", "ticket-percent", "Mã giảm giá"),
        ("/hoan-tien", "hoan-tien", "wallet", "Hoàn tiền"), ("/ai-store", "ai-store", "store", "AI Store"),
        ("/tra-cuu", "tra-cuu", "search", "Tra cứu đơn"))  # PLAN-233: AI Store lên menu chính
# Các trang mua hàng: tab phụ dưới thanh trên, chỉ hiện khi đang ở một trong các trang này.
PAGES = (("/", "home", "trending-down", "Deal hôm nay"), ("/flash-sale", "flash", "zap", "Flash Sale"),
         ("/tiktok", "tiktok", "clapperboard", "TikTok"))


# Trong mùa Tết thêm trang trưng bày Tết cuối hàng tab (chủ bot 10/12/2026).
TET_PAGE = ("/tet", "tet", "gift", "Sắm Tết")


# PLAN-216: thẻ Google tag GA4 chính thức. Chạy trước gtag.js:
# - giữ History.replaceState gốc (window.nativeReplace): bộ lọc đổi URL qua bản gốc, gtag không thấy → mỗi lượt xem 1 page_view;
# - đo lượt bấm sang sàn: `marketplace_outbound_click` chỉ mang tên sàn, không gửi URL mua / tham số affiliate.
#   Bắt ở pha capture, không chặn mặc định: link vẫn mở như cũ (tab mới hoặc chuyển trang; gtag gửi bằng beacon).
_GA_JS = (
    "window.nativeReplace=History.prototype.replaceState;window.dataLayer=window.dataLayer||[];"
    "function gtag(){dataLayer.push(arguments)}gtag('js',new Date());gtag('config','GA_ID');"
    "(()=>{const market=a=>{let u;try{u=new URL(a.href,location.href)}catch(e){return''}const h=u.hostname.toLowerCase();"
    "if(h==='shopee.vn'||h.endsWith('.shopee.vn')||h==='shope.ee')return'shopee';"
    "if(h==='tiktok.com'||h.endsWith('.tiktok.com'))return'tiktok';"
    "return u.origin===location.origin&&u.pathname.startsWith('/tiktok/mua/')?'tiktok':''};"
    "const track=e=>{if(e.type==='auxclick'&&e.button!==1)return;const a=e.target.closest&&e.target.closest('a[href]');"
    "if(!a)return;const m=market(a);if(m)gtag('event','marketplace_outbound_click',{marketplace:m})};"
    "addEventListener('click',track,true);addEventListener('auxclick',track,true);"
    # PLAN-219: sự kiện phễu. Chỉ tên sự kiện và kênh, không URL, không mã món.
    "let pasted=false;const ch=()=>(window.botChannel&&botChannel())||'telegram';"
    "const paste=()=>{if(!pasted){pasted=true;gtag('event','link_paste',{channel:ch()})}};"
    "const funnel=e=>{if(e.type==='auxclick'&&e.button!==1)return;const t=e.target;if(!t||!t.closest)return;"
    "if(t.closest('a[data-bot]'))gtag('event','buy_via_bot',{channel:ch()});"
    "else if(t.closest('#go'))gtag('event','check_click',{channel:ch()});"
    "else if(t.closest('#paste,.mg-pastebtn'))paste();"
    "else{const q=t.closest('.mgq');if(q)gtag('event','voucher_get',{channel:q.dataset.kenh==='ig'?'instagram':'facebook'})}};"
    "addEventListener('click',funnel,true);addEventListener('auxclick',funnel,true);"
    "addEventListener('paste',e=>{const t=e.target;if(t&&(t.id==='link'||t.classList&&t.classList.contains('mg-link')))paste()},true)"
    "})();"
)


def _ga(settings: Settings) -> str:
    """Đoạn <head> GA4; rỗng khi tắt (STORE_SITE_GA4_ID rỗng). ID đã kiểm dạng G-XXXX trong config."""
    gid = settings.site_ga4_id
    if not gid:
        return ""
    return (f"<script>{_GA_JS.replace('GA_ID', gid)}</script>"
            f'<script async src="https://www.googletagmanager.com/gtag/js?id={gid}"></script>')


def _shell(settings: Settings, active: str, now: datetime | None = None) -> dict[str, str]:
    """Phần khung dùng chung: biểu tượng, thanh trên, thanh tab dưới (điện thoại), chân trang, chọn kênh bot.
    `SEASON`: lớp của <body>, «tet-season» trong mùa Tết (store_bot/site/tet.py) để CSS thêm hoa mai."""
    cashbot = telegram_url(settings.cashbot_username)
    season = tet_plan((now or datetime.now(ICT)).astimezone(ICT).date()) is not None
    pages = PAGES + (TET_PAGE,) if season else PAGES
    shopping = active in {"tet", *(key for _, key, _, _ in PAGES)}

    def link(page: tuple[str, str, str, str]) -> str:
        path, key, icon, label = page
        # «Săn deal» sáng ở mọi trang mua hàng; chỉ tab đúng trang mới là aria-current="page".
        current = ' aria-current="true"' if key == "shop" and shopping else ' aria-current="page"' if key == active else ""
        return f'<a href="{path}"{current}>{_icon(icon)}<span>{label}</span></a>'

    nav = "".join(map(link, MENU))
    subnav = (f'<nav class="subnav" aria-label="Săn deal"><div>{"".join(map(link, pages))}</div></nav>' if shopping else "")
    header = (f'<header><div class="head"><a class="brand" href="/"><span class="mark">{_icon("leaf")}</span>'
              f'<span>{escape(settings.site_name)}</span></a><nav class="nav" aria-label="Điều hướng">{nav}</nav>'
              '<button class="theme" id="theme" type="button" aria-label="Đổi giao diện sáng tối">'
              f'{_icon("moon", "moon")}{_icon("sun", "sun")}</button></div>{subnav}</header>')
    tg = escape(start_links.web(cashbot))
    zalo = escape(settings.cashbot_zalo_url)
    bots = (f'<a href="{tg}" target="_blank" rel="noopener">{_icon("send")}Bot Telegram</a>' if tg else "") + (
        f'<a href="{zalo}" target="_blank" rel="noopener">{_icon("message-circle")}Bot Zalo</a>' if zalo else "")
    group = lambda title, body: f'<nav aria-label="{title}"><b>{title}</b>{body}</nav>'  # noqa: E731
    plain = lambda rows: "".join(f'<a href="{path}">{_icon(icon)}{label}</a>' for path, _, icon, label in rows)  # noqa: E731
    columns = (group("Săn deal", plain(pages)) + group("Tiền của bạn", plain([m for m in MENU[1:] if m[1] != "ai-store"])) + group(
        "Hỗ trợ", f'<a href="/tin-cay">{_icon("shield-check")}Có đáng tin không?</a>{bots}'
                  f'<a href="/ai-store">{_icon("store")}AI Store</a>'))
    footer = (f'<footer><div class="foot"><div><b>{escape(settings.site_name)}</b><p>Săn món rẻ thật trên Shopee, TikTok '
              'Shop và nhận tiền hoàn qua bot. Giá theo lần soát gần nhất, Shopee / TikTok có thể đổi giá bất cứ lúc '
              f'nào.</p></div><div class="fcols">{columns}</div></div></footer>')
    links = {**start_links.templates(cashbot), "zalo": settings.cashbot_zalo_url}
    return {"ICONS": _icons(), "HEADER": header, "TABBAR": f'<nav class="tabbar" aria-label="Chuyển trang">{nav}</nav>',
            "FOOTER": footer, "CHANNEL": _channel(settings), "BOT_LINKS": _json(links),
            "BASE_CSS": _read("app.css"), "BASE_JS": _read("app.js").replace("__ZALO_BOT_NAME__", escape(brand.CASHBACK_ZALO_NAME)),
            "ZALO_BOT_NAME": escape(brand.CASHBACK_ZALO_NAME),
            "SEASON": "tet-season" if season else "", "GA": _ga(settings), "MG_FAB": _MG_FAB, "MG_SHEET": _mg_sheet()}


# Nút nổi «Lấy mã giảm» ở mọi trang (PLAN-215): trang có sẵn ô lấy mã thì app.js cuộn tới ô, trang không có thì mở bảng
# MG_SHEET (chứa đúng voucher_box.html). Chỉ đặt MG_SHEET ở trang chưa có ô, vì ô dùng id cố định (#mg, #mg-out...).
_MG_FAB = ('<button class="mg-fab" id="mg-fab" type="button" aria-label="Lấy mã giảm Shopee Facebook, Instagram">'
           '<svg class="ic" aria-hidden="true"><use href="#i-ticket-percent"/></svg><span>Lấy mã giảm</span></button>')


def _mg_sheet() -> str:
    return ('<dialog class="rv-sheet mg-sheet" id="mg-sheet" aria-labelledby="mg-sheet-title">'
            '<span class="rv-grip" aria-hidden="true"></span><div class="rv-top"><p class="mg-sheet-title" '
            'id="mg-sheet-title">Lấy mã giảm Shopee</p><button class="rv-close" type="button" aria-label="Đóng">'
            '<svg class="ic" aria-hidden="true"><use href="#i-x"/></svg></button></div>'
            f'<div class="mg-sheet-body">{apply_offers(_read("voucher_box.html"))}</div></dialog>')


def _channel(settings: Settings) -> str:
    """Chọn nhận link qua Telegram / Zalo; JS nhớ lựa chọn trên máy. Không có Zalo thì không hiện."""
    if not settings.cashbot_zalo_url:
        return ""
    return ('<div class="channel" role="radiogroup" aria-label="Nhận link mua qua"><span>Nhận link qua</span>'
            f'<button type="button" role="radio" data-ch="telegram" aria-checked="true">{_icon("send")}Telegram</button>'
            f'<button type="button" role="radio" data-ch="zalo" aria-checked="false">{_icon("message-circle")}Zalo</button>'
            '</div>')


def _read(name: str) -> str:
    return (_DIR / UI / name).read_text(encoding="utf-8")


def _icons() -> str:
    return _read("icons.svg")


def _json(data: object) -> str:
    """JSON nhúng trong thẻ script: mã hoá `<` để không thoát khỏi thẻ."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")


# Số ảnh đầu tải ngay; số thẻ flash server dựng sẵn (phần còn lại JS dựng từ dữ liệu JSON khi cần).
EAGER = 4
MIN_REVIEWS = 5  # ít hơn 5 đánh giá thì % 4–5★ chưa nói lên gì
FIRST_PAGE = 40
STRIP = 12


def _img(src: str, alt: str, eager: bool) -> str:
    """Ảnh thẻ; vài ảnh đầu tải ngay (ưu tiên cao) để màn hình đầu không trống."""
    load = 'loading="eager" fetchpriority="high"' if eager else 'loading="lazy"'
    return (f'<img src="{escape(src)}" alt="{alt}" {load} decoding="async" width="300" height="300" '
            f'referrerpolicy="no-referrer" onerror="this.remove()">')


# Chủ bot 10/12/2026: «bỏ cái mua hoàn tiền, cứ cho user mua qua link aff của mình, chỉ giới thiệu mua qua bot sẽ được
# hoàn tiền». Nút chính mở thẳng link affiliate; dòng phụ nhỏ mời mua qua bot để được hoàn.
MAIN_LABEL = "Mua ngay"
DEAL_SUB_ID = "WEBDEALS"  # link affiliate dựng trên web cho món chưa có link rút gọn (đúng 8 ký tự)


def _aff(product: str, affiliate_id: str, sub_id: str) -> str:
    """Link affiliate an_redir của chủ bot; thiếu / sai affiliate_id thì link món sạch."""
    try:
        return build_an_redir(product, affiliate_id, sub_id)
    except ValueError:
        return product


def _cta(bot: str, product: str, direct: str, cash: str = "") -> str:
    """Nút chính «Mua qua bot» kèm số hoàn dự kiến (`cash`: «~3,5k», «~5%», rỗng khi chưa biết số); dòng phụ «Mua ngay,
    không hoàn» mở link affiliate (PLAN-218: đường có hoàn tiền là đường dễ nhất, đảo lại quyết định 10/12/2026).
    `data-link`: link món để chép khi khách chọn Zalo (Zalo không nhận tham số). Không có bot thì chỉ còn «Mua ngay»."""
    if not bot:
        return (f'<div class="cta"><a class="btn main" href="{escape(direct)}" target="_blank" '
                f'rel="nofollow sponsored noopener">{_icon("shopping-cart")}<span>{MAIN_LABEL}</span></a></div>')
    second = f"được hoàn {cash}" if cash else "để được hoàn tiền"
    main = (f'<a class="btn main via-bot" href="{escape(bot)}" target="_blank" rel="noopener" data-bot '
            f'data-link="{escape(product)}">{_icon("wallet")}<span class="vb"><span>Mua qua bot</span>'
            f'<span>{second}</span></span></a>')
    # Dòng phụ luôn một dòng: phần dưới nút cao như nhau ở mọi thẻ (chủ bot 10/12/2026: nút thẳng hàng).
    sub = (f'<a class="direct" href="{escape(direct)}" target="_blank" rel="nofollow sponsored noopener">'
           f'{_icon("shopping-cart")}<span>{MAIN_LABEL}, không hoàn</span></a>')
    return f'<div class="cta">{main}{sub}</div>'


# --- Deal Shopee ---------------------------------------------------------------------------------------------------------


def _reference(deal: SiteDeal) -> str:
    """Nhãn giá tham khảo kèm giờ bot soát với Shopee (PLAN-206, chủ bot: «hiển thị giá tham khảo»)."""
    return f"Giá tham khảo {(deal.checked or deal.seen).astimezone(ICT):%H:%M}"


def _k(value: int) -> str:
    return f"{value // 1000}K" if value >= 1000 and value % 1000 == 0 else _vnd(value)


def _kk(value: int) -> str:
    """Số tiền gọn cho nhãn: 14.599 → «14,6K», 165.509 → «166K», 950 → «950đ»."""
    if value >= 100_000:
        return f"{round(value / 1000)}K"
    if value >= 1000:
        return f"{value / 1000:.1f}".replace(".0", "").replace(".", ",") + "K"
    return _vnd(value)


def _voucher(voucher: ShopVoucher | None, price: int) -> str:
    """Mã thật của shop (qua cầu nối shopee-mcp), một dòng dạng vé: số bớt cho đúng món này + nút chép mã. Điều kiện
    (đơn tối thiểu, mức tối đa) đã được soát cho giá món, nên chỉ để ở chú thích khi rê chuột."""
    if voucher is None:
        return ""
    off = f"−{voucher.percent}%" + (f" tối đa {_k(voucher.cap)}" if voucher.cap else "") if voucher.percent else f"−{_k(voucher.value)}"
    floor = f", đơn từ {_k(voucher.min_spend)}" if voucher.min_spend else ""
    code = escape(voucher.code)
    return (f'<div class="vc" title="Mã shop {off}{floor}. Mỗi tài khoản dùng theo điều kiện của shop.">'
            f'<span>{_icon("ticket-percent")}Mã shop <b>−{_kk(voucher.saving(price))}</b></span>'
            f'<button class="vc-copy" type="button" data-code="{code}" aria-label="Chép mã {code}">{code}{_icon("copy")}</button></div>')


def _compact(value: int) -> str:
    """Số gọn cho dòng sao trên thẻ hẹp: 5.217 → «5,2k», 19.237 → «19k»."""
    if value >= 10_000:
        return _short(value)
    return f"{value / 1000:.1f}".replace(".0", "").replace(".", ",") + "k" if value >= 1000 else str(value)


def _sold(sold: int, shop: str = "") -> str:
    title = f' title="{escape(shop)}"' if shop else ""
    return f'<p class="meta"{title}>Bán {_compact(sold)}/tháng</p>'


def _quote(quote: str, star: int, author: str) -> str:
    """Lời một người đã mua (4–5 sao nguyên văn trên Shopee), bong bóng thoại có chữ cái đầu tên."""
    name = author or "Người mua"
    initial = escape((name.strip("*_ .")[:1] or "N").upper())
    return (f'<figure class="said"><span class="said-who" aria-hidden="true">{initial}</span>'
            f'<blockquote><q>{escape(quote)}</q>'
            f'<figcaption>{escape(name)} · đã mua, {star} sao</figcaption></blockquote></figure>')


def _more(link: str, where: str) -> str:
    return (f'<a class="rv-more" href="{escape(link)}" target="_blank" rel="nofollow sponsored noopener">'
            f'Xem tất cả đánh giá trên {where}{_icon("external-link")}</a>')


def review_fragment(review: Review | None, link: str) -> str:
    """Ruột bảng «Đánh giá người mua» (PLAN-213, phương án A chủ bot chọn 10/12/2026: bảng trượt từ dưới lên). Dùng
    chung cho bản dựng sẵn trong thẻ và /danh-gia/<shop>/<item>: % chấm 4–5 sao + số đánh giá theo sao, nhãn khen
    nhiều, tối đa MAX_QUOTES lời người mua có chữ, link xem tất cả trên Shopee."""
    more = _more(link, "Shopee")
    if review is None:
        return f'<p class="rv-none">Chưa tải được đánh giá lúc này, bạn xem trực tiếp trên Shopee nha.</p>{more}'
    total = review.total
    if not total:
        return f'<p class="rv-none">Món này chưa có đánh giá nào.</p>{more}'
    top = max(review.stars) or 1
    bars = "".join(f'<li><span>{star}{_icon("star", "star")}</span><i><b style="width:{count * 100 // top}%"></b></i>'
                   f'<small>{_compact(count)}</small></li>'
                   for star, count in zip(range(5, 0, -1), reversed(review.stars)))
    big = (f'<p class="rv-big">{review.happy}%</p><p class="rv-sub">người mua chấm 4–5 sao<br>{_num(total)} đánh giá</p>'
           if total >= MIN_REVIEWS else f'<p class="rv-big">{_num(total)}</p><p class="rv-sub">đánh giá, còn ít để kết luận</p>')
    chips = ('<div class="rv-chips">' + "".join(f"<span>{escape(name)} · {_short(count)}</span>" for name, count in review.tags)
             + "</div>" if review.tags else "")
    quotes = review.quotes or (((review.quote, review.quote_star, review.author),) if review.quote else ())
    said = (f'<h4 class="rv-h">Người mua chấm 4–5 sao nói gì <small>({len(quotes)})</small></h4>' + "".join(_quote(*q) for q in quotes)
            if quotes else "")
    return f'<div class="rv-sum"><div>{big}</div><ul class="rv-bars">{bars}</ul></div>{chips}{said}{more}'


def review_link(shop_id: int, item_id: int, affiliate_id: str) -> str:
    """Link «Xem tất cả đánh giá trên Shopee» của /danh-gia/: link affiliate đúng món."""
    return _aff(_shopee_product(shop_id, item_id), affiliate_id, DEAL_SUB_ID)


def _rating_button(rating: float, count: int = 0, url: str = "", ready: str = "") -> str:
    """Dòng sao là nút mở bảng đánh giá (app.js dựng bảng, lấy tên / giá / nút mua của thẻ). `ready`: ruột bảng dựng sẵn
    (đánh giá đã có trong đệm, TikTok); không có thì app.js đọc `url` (/danh-gia/<shop>/<item>) khi khách bấm."""
    score = f"{rating:.1f}".replace(".", ",")
    stars = f'{_icon("star", "star")}<b>{score}</b>' if rating else _icon("message-circle")
    # số gọn: thẻ hẹp ~150px; có sao mà chưa có số lượt thì «4,8 Đánh giá» (đủ nghĩa, không bị cắt chữ)
    label = f"{_compact(count)} đánh giá" if count else ("Đánh giá" if rating else "Xem đánh giá")
    data = f' data-rv="{escape(url)}"' if url else ""
    pre = f'<template class="rv-pre">{ready}</template>' if ready else ""
    return (f'<button class="rv-open" type="button"{data} aria-haspopup="dialog">{stars}<span>{label}</span>'
            f'{_icon("chevron-right")}</button>{pre}')


def _shop_rating(shop_id: int, item_id: int, rating: float, link: str, review: Review | None = None) -> str:
    return _rating_button(rating, review.total if review else 0, f"/danh-gia/{shop_id}/{item_id}",
                          review_fragment(review, link) if review else "")


def _cheaper(alts: list[Alt] | None, affiliate_id: str) -> str:
    """So với mẫu giống ở shop khác (ChoCode tìm theo ảnh, đã lọc món đáng tin).

    Đặt DƯỚI nút mua, chữ nhỏ: giữa thẻ mà mời xem món khác thì khách phân vân, bỏ cả hai. Đã so mà không có món nào
    rẻ hơn thì nói thẳng (khách yên tâm mình không mua hớ); có thì là một dòng mở ra, cho người kỹ giá."""
    if alts is None:  # chưa so: giữ chỗ cùng chiều cao để nút mua các thẻ cùng hàng thẳng nhau
        return '<p class="alt-ok alt-none" aria-hidden="true"></p>'
    if not alts:
        return f'<p class="alt-ok">{_icon("badge-check")}<span>Chưa thấy mẫu rẻ hơn</span></p>'
    rows = []
    for alt in alts:
        name = escape(alt.name)
        link = _aff(_shopee_product(alt.shop_id, alt.item_id), affiliate_id, DEAL_SUB_ID)
        star = f"{alt.star:.1f}".replace(".", ",")
        picture = _img(alt.thumb, name, False) if alt.thumb else ""
        rows.append(f'<li><a href="{escape(link)}" target="_blank" rel="nofollow sponsored noopener">'
                    f'<span class="alt-pic">{picture}</span><span class="alt-txt"><span class="alt-name">{name}</span>'
                    f'<span class="alt-meta"><b>~{_vnd(alt.price)}</b> {_icon("star", "star")}{star} · Bán {_short(alt.sold)}'
                    f'</span></span>{_icon("chevron-right")}</a></li>')
    return (f'<details class="alt"><summary><span>Mẫu giống từ <b>~{round(alts[0].price / 1000)}K</b></span>'
            f'{_icon("chevron-down")}</summary><ul>{"".join(rows)}</ul>'
            '<p class="alt-note">Shop khác, chất lượng có thể khác. Bấm để bot báo giá và tiền hoàn trước khi mua.</p>'
            '</details>')


def _card(deal: SiteDeal, cashbot: str, hidden: bool, eager: bool = False, voucher: ShopVoucher | None = None,
          review: Review | None = None, alts: list[Alt] | None = None, affiliate_id: str = "") -> str:
    """Thẻ deal, xếp theo đúng thứ tự khách nghĩ khi lướt: món gì → giá có hời → mình được thêm gì → có đáng tin →
    mua. Nút chính «Mua qua bot» đúng món (`?start=w_<shop>_<item>`) kèm số hoàn dự kiến; dòng phụ «Mua ngay, không hoàn»
    mở link affiliate (link rút gọn Cashbot đã làm, chưa có thì an_redir). PLAN-218 đảo thứ bậc của 10/12/2026.

    - Mỗi cái lợi một nhãn riêng (mã shop): nhiều cái lợi nhỏ đứng riêng thấy «được» hơn gộp một số. Mức giảm đã
      có ở nhãn −% trên ảnh và giá gạch, không lặp thêm.
    - Dòng sao là nút mở bảng đánh giá người mua (bấm mới hiện); dưới là lượt bán."""
    bot_url = start_links.deal(cashbot, deal.shop_id, deal.item_id)
    name = escape(deal.name)
    picture = _img(deal.thumb, name, eager) if deal.image else ""
    low = f'<span class="low">{_icon("flame")}Thấp nhất 30 ngày</span>' if deal.lowest_30d else ""
    product = _shopee_product(deal.shop_id, deal.item_id)
    direct = deal.buy_url if deal.buy_url != product else _aff(product, affiliate_id, DEAL_SUB_ID)
    cash = f"~{_kk(deal.cashback)}" if 0 < deal.cashback < deal.price else ""
    return (
        f'<article class="card" id="d{deal.item_id}" data-id="{deal.item_id}" data-cat="{_cat_group(deal.cat)}" '
        f'data-drop="{deal.drop_percent}" data-price="{deal.price}" data-cash="{deal.cashback}" data-sold="{deal.sold_30d}" '
        f'data-name="{name}"{" hidden" if hidden else ""}>'
        f'<div class="pic"><a class="pic-link" href="{escape(direct)}" target="_blank" rel="nofollow sponsored noopener" '
        f'tabindex="-1" aria-hidden="true"><span class="ph">{_icon(_cat_icon(deal.cat))}</span>{picture}</a>'
        f'<span class="off">-{deal.drop_percent}%</span>{low}'
        f'<button class="share" type="button" aria-label="Chia sẻ món này">{_icon("share-2")}</button></div>'
        f'<div class="body"><h3 title="{name}">{name}</h3>'
        f'<div class="prices"><strong>{_vnd(deal.price)}</strong><s>{_vnd(deal.usual)}</s></div>'
        f'<p class="ref">{_icon("clock")}{_reference(deal)}</p>'
        f'{_voucher(voucher, deal.price)}'
        f'{_shop_rating(deal.shop_id, deal.item_id, deal.rating, direct, review)}{_sold(deal.sold_30d, deal.shop)}'
        f'{_cta(bot_url, product, direct, cash)}'
        f'{_cheaper(alts, affiliate_id)}'
        "</div></article>"
    )


def _cat_group(cat: str) -> str:
    """Trang chủ, TikTok: các danh mục Tết gộp thành một «Sắm Tết» (PLAN-224). Trang /tet mới tách từng danh mục."""
    return "tet" if cat in SEASONAL else cat


def _chip_row(cats: list[str], cat: str, base: str) -> str:
    """Danh mục kèm biểu tượng và số món; `base` là trang của chip «Tất cả»."""
    cats = [_cat_group(c) for c in cats]
    counts = {key: cats.count(key) for key in CATEGORIES}
    # Nhóm Tết: có món thì đứng đầu, chưa có món (ngoài mùa) thì ẩn.
    keys = [k for k in CATEGORIES if k in SEASONAL and counts[k]] + [k for k in CATEGORIES if k not in SEASONAL]
    items = [("", "layout-grid", "Tất cả", len(cats))] + [
        (key, _cat_icon(key), _cat_label(key), counts[key]) for key in keys]
    return "".join(
        f'<a class="chip{" empty" if not count else ""}" href="{base + "?cat=" + key if key else base}" data-cat="{key}" '
        f'aria-current="{str(key == cat).lower()}">{_icon(icon)}{escape(label)}<small>{count}</small></a>'
        for key, icon, label, count in items
    )


BUDGETS = (100, 200, 500)  # nghìn đồng: lọc «Dưới …» trên trang chủ (JS, ?gia=)


def _budget_row(season: bool) -> str:
    """Lọc theo ngân sách; mùa Tết gọi là «Quà Tết» vì khách mua quà biếu thường tìm theo số tiền."""
    label = f'{_icon("gift")}Quà Tết' if season else f'{_icon("wallet")}Ngân sách'
    buttons = ['<button class="filter" type="button" data-max="0" aria-pressed="true">Mọi giá</button>'] + [
        f'<button class="filter" type="button" data-max="{k * 1000}" aria-pressed="false">Dưới {k}k</button>'
        for k in BUDGETS]
    return f'<div class="budget" role="group" aria-label="Lọc theo giá"><span>{label}</span>{"".join(buttons)}</div>'


def _structured(feed: DealFeed, canonical: str) -> str:
    """JSON-LD ItemList cho Google (20 món đầu có ảnh). `<` được mã hoá để không thoát khỏi thẻ script."""
    items = []
    for position, deal in enumerate([d for d in feed.deals if d.image.startswith("https://")][:20], start=1):
        product = {"@type": "Product", "name": deal.name, "image": deal.image,
                   "offers": {"@type": "Offer", "price": deal.price, "priceCurrency": "VND", "url": deal.buy_url,
                              "availability": "https://schema.org/InStock"}}
        items.append({"@type": "ListItem", "position": position, "url": f"{canonical}#d{deal.item_id}",
                      "item": product})
    data = {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": items}
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def _countdown(until: int, now: float | None = None) -> str:
    """Số còn lại in sẵn từ máy chủ (PLAN-218: không JS / trang trong bộ đệm 60s vẫn không hiện «--:--:--»); JS đếm
    tiếp từ `data-until`."""
    left = max(0, int(until - (time.time() if now is None else now)))
    return f'<span class="clock" data-until="{until}">{left // 3600:02d}:{left % 3600 // 60:02d}:{left % 60:02d}</span>'


def _focus_slot(feed: FlashFeed, now: datetime) -> FlashSlot | None:
    """Khung đang diễn ra; chưa có thì khung sắp tới gần nhất."""
    return feed.slots[0] if feed.slots else None


def _slot_state(slot: FlashSlot, now: datetime) -> str:
    return "live" if slot.start <= now.timestamp() else "soon"


# --- Dải ngang trang chủ: Flash đang diễn ra, TikTok bán chạy ----------------------------------------------------------


def _mini(href: str, product: str, image: str, name: str, price: str, badge: str, label: str, bot: bool) -> str:
    """Thẻ nhỏ trong dải ngang: cả thẻ là một nút vào bot (hoặc mở món khi chưa có bot)."""
    attrs = f' data-bot data-link="{escape(product)}"' if bot else ""
    rel = "noopener" if bot else "nofollow sponsored noopener"
    pic = _img(image, name, False) if image else ""
    return (f'<a class="mini" href="{escape(href)}" target="_blank" rel="{rel}"{attrs}><span class="pic">'
            f'<span class="ph">{_icon("shopping-cart")}</span>{pic}{badge}</span><span class="mbody">'
            f'<span class="mname">{name}</span>{price}<span class="mgo">{label}{_icon("chevron-right")}</span>'
            '</span></a>')


def _flash_strip(settings: Settings, flash: FlashFeed | None, now: datetime,
                 price_of: Callable[[FlashItem], FlashPrice | None] | None,
                 cash_pct: Callable[[FlashItem], int] | None) -> str:
    slot = _focus_slot(flash, now) if flash else None
    if slot is None or not slot.items:
        return ""
    live = _slot_state(slot, now) == "live"
    cashbot = telegram_url(settings.cashbot_username)
    quotes = {i.item_id: q for i in slot.items if price_of and (q := price_of(i))}

    def rank(item: FlashItem) -> tuple:
        quote = quotes.get(item.item_id)
        if quote and quote.in_stock and quote.strike > quote.price:
            return (0, -(quote.strike - quote.price))  # tiết kiệm nhiều tiền nhất trước, món 1.000đ không lên đầu
        return (1 if quote and quote.in_stock else 2, 0)

    cards = []
    for item in sorted(slot.items, key=rank)[:STRIP]:
        name = escape(item.name)
        quote = quotes.get(item.item_id)
        if quote and quote.in_stock:
            was = f"<s>{_vnd(quote.strike)}</s>" if quote.strike > quote.price else ""
            price = f'<span class="mprice"><strong>{_vnd(quote.price)}</strong>{was}</span>'
            off = round((quote.strike - quote.price) * 100 / quote.strike) if quote.strike > quote.price else 0
            badge = f'<span class="off">-{off}%</span>' if off > 0 else ""
        else:
            price = '<span class="mprice"><em>Giá Flash trên Shopee</em></span>'
            badge = ""
        if live:
            href, label = buy_link(item, settings.affiliate_id), MAIN_LABEL
        else:
            href = start_links.remind(cashbot, item.start, item.shop_id, item.item_id) or buy_link(item, settings.affiliate_id)
            label = "Nhắc tôi"
        cards.append(_mini(href, item.product_url, item.thumb if item.image else "", name, price, badge, label,
                           bool(cashbot) and not live))
    when = (f'Còn {_countdown(slot.end)}' if live and slot.end else "Đang diễn ra" if live
            else f'Mở sau {_countdown(slot.start)}')
    title = "Flash Sale đang diễn ra" if live else f"Flash Sale {slot.label()} · {slot.day()}"
    return (f'<section class="strip flashy" aria-labelledby="flash-title"><div class="shead"><h2 id="flash-title">'
            f'{_icon("zap")}{title}</h2><span class="when">{_icon("timer")}{when}</span>'
            f'<a class="all" href="/flash-sale">{len(slot.items)} món{_icon("arrow-right")}</a></div>'
            f'<div class="rail">{"".join(cards)}</div></section>')


def _pricey_strip(settings: Settings, feed: DealFeed) -> str:
    """«Đang đội giá, khoan mua» (ý 6): món bán chạy mà giá hôm nay cao hơn thường ngày. Lấy link qua bot thì bot theo
    dõi giá món đó (`cashback.price_watch`: giảm từ 15% trong 30 ngày thì có thể nhắn khách)."""
    if not feed.pricey:
        return ""
    cashbot = telegram_url(settings.cashbot_username)
    cards = []
    for item in feed.pricey[:STRIP]:
        name = escape(item.name)
        badge = f'<span class="tag up">{_icon("trending-up")}+{item.up_percent}%</span>'
        price = (f'<span class="mprice"><strong>{_vnd(item.price)}</strong>'
                 f'<em>thường ngày {_vnd(item.usual)}</em></span>')
        bot = start_links.deal(cashbot, item.shop_id, item.item_id)
        cards.append(_mini(bot or item.product_url, item.product_url, item.image, name, price, badge,
                           "Báo khi giảm giá" if bot else "Xem món", bool(bot)))
    note = ("Món bán chạy nhưng giá hôm nay cao hơn giá thường ngày (giá giữa của 30 ngày). Lấy link qua bot: "
            "giá giảm từ 15% trong 30 ngày thì bot có thể nhắn bạn.")
    return (f'<section class="strip pricey" aria-labelledby="up-title"><div class="shead"><h2 id="up-title">'
            f'{_icon("trending-up")}Đang đội giá, khoan mua</h2><p class="sub">{escape(note)}</p></div>'
            f'<div class="rail">{"".join(cards)}</div></section>')


def _tiktok_strip(settings: Settings, tiktok: TikTokFeed | None, policy: PolicyResolution | None) -> str:
    if tiktok is None or not tiktok.items:
        return ""
    cards = []
    for item in sorted(tiktok.items, key=lambda i: -i.sold)[:STRIP]:
        name = escape(item.name)
        price = f'<span class="mprice"><strong>{_vnd(item.price)}</strong><em>Bán {_short(item.sold)}</em></span>'
        cards.append(_mini(f"/tiktok/mua/{item.product_id}", product_url(item.product_id), item.image, name, price,
                           "", MAIN_LABEL, False))
    return (f'<section class="strip" aria-labelledby="tt-title"><div class="shead"><h2 id="tt-title">'
            f'{_icon("clapperboard")}TikTok Shop bán chạy</h2><a class="all" href="/tiktok">{len(tiktok.items)} món'
            f'{_icon("arrow-right")}</a></div><div class="rail">{"".join(cards)}</div></section>')


SALE_AHEAD = 3  # ngày báo trước ngày sale đôi (12.12, 11.11…)


def _sale_banner(now: datetime) -> str:
    """Ngày sale đôi của Shopee (ngày = tháng): báo trước SALE_AHEAD ngày, đếm ngược đến 0:00; đúng ngày thì nhắc dán link."""
    today = now.astimezone(ICT).date()
    target = date(today.year, today.month, today.month)
    days = (target - today).days
    if not 0 <= days <= SALE_AHEAD:
        return ""
    name = f"{target.day}.{target.month}"
    start = int(datetime(target.year, target.month, target.day, tzinfo=ICT).timestamp())
    if days == 0:
        head, body = f"Sale {name} đang diễn ra", "Dán link món vào bot trước khi đặt để đơn có hoàn tiền, kể cả khi dùng mã giảm giá."
        clock = ""
    else:
        # Ghi thứ mở sale, không ghi «còn N ngày»: đồng hồ bên cạnh đếm giờ, lịch bên dưới đếm ngày lịch («Còn 2 ngày»);
        # hai cách đếm đặt cạnh nhau từng ra «còn hơn 1 ngày» trên «Còn 2 ngày» (chủ bot 10/12/2026: sửa cho thống nhất).
        head = (f"Sale {name} mở lúc 0:00 đêm nay" if days == 1 else
                f"Sale {name} mở lúc 0:00 {WEEKDAYS[target.weekday()]} ({target.day}/{target.month})")
        body = ("Thêm món muốn mua vào giỏ từ giờ; đến lúc mua, dán link vào bot rồi mua bằng link bot gửi để đơn có "
                "hoàn tiền.")
        clock = f'<span class="when">{_icon("timer")}{_countdown(start)}</span>'
    return (f'<section class="sale" aria-label="{escape(head)}"><div><h2>{_icon("flame")}{escape(head)}</h2>'
            f'<p>{escape(body)}</p></div>{clock}</section>')


WEEKDAYS = ("thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu", "thứ Bảy", "Chủ nhật")


def _dm(day: date) -> str:
    return f"{day.day}/{day.month}"


def _until(days: int) -> str:
    return "Hôm nay" if days == 0 else "Ngày mai" if days == 1 else f"Còn {days} ngày"


def _tet_strip(tet: TetPlan | None) -> str:
    """Dải mỏng đầu trang: còn bao nhiêu ngày tới Tết, nên đặt trước ngày nào; bấm xuống lịch sale."""
    if tet is None:
        return ""
    ship = ("Hàng đặt bây giờ có thể về sau Tết" if tet.ship_late
            else f"Đặt trước <b>{_dm(tet.order_by)}</b> để kịp nhận hàng")
    return (f'<a class="tet-strip" href="#lich-sale">{_icon("gift")}<span>Còn <b>{tet.days_left} ngày</b> tới Tết '
            f'{escape(tet.name)}<i>·</i>{ship}</span>{_icon("chevron-down")}</a>')


def _tet_calendar(tet: TetPlan | None, cashbot: str) -> str:
    """Lịch săn sale tới Tết (cùng lịch Cashbot nhắc khách, `cashback.sale_calendar`) và nút nhận nhắc qua bot."""
    if tet is None:
        return ""
    days = []
    for sale in tet.sales:
        until = (sale.day - tet.today).days
        when = "Hàng có thể về sau Tết" if sale.late else _until(until)
        days.append(f'<li class="{sale.tier}{" late" if sale.late else ""}{" next" if sale is tet.sales[0] else ""}">'
                    f'<b>{escape(sale.label)}</b><small>{escape(sale.note)}</small><span>{escape(when)}</span></li>')
    days.append(f'<li class="tet-day"><b>{_dm(tet.tet)}</b><small>Mùng 1 Tết {escape(tet.name)}</small>'
                f'<span>{_until(tet.days_left)}</span></li>')
    head = ("Sát Tết các đơn vị giao hàng nghỉ dần: hàng đặt bây giờ có thể về sau Tết." if tet.ship_late else
            f"Sale mở lúc 0:00. Nên đặt trước {_dm(tet.order_by)}: sát Tết các đơn vị giao hàng nghỉ dần.")
    gifts = "".join(f'<a href="/?gia={k}#deals-title">Dưới {k}k</a>' for k in BUDGETS)
    gifts = (f'<p class="tet-gifts">{_icon("gift")}<span>Tìm quà Tết theo ngân sách:</span>{gifts}'
             f'<a class="shelf-link" href="/tet">Góc sắm Tết{_icon("chevron-right")}</a></p>')
    bot = escape(start_links.web(cashbot))
    handle = escape("@" + cashbot.rstrip("/").rsplit("/", 1)[-1]) if cashbot else ""  # PLAN-218: một tên bot trên web
    act = (f'<div class="tet-act"><p>{_icon("bell-ring")}<span>Đã dùng {handle} thì tối hôm trước mỗi đợt sale bot nhắn '
           'bạn, kèm cách mua để đơn có hoàn tiền. Tắt nhắc bằng lệnh /thongbao trong bot.</span></p>'
           f'<a class="go" href="{bot}" target="_blank" rel="noopener">{_icon("send")}Nhận nhắc qua {handle}</a></div>'
           if bot else "")
    return (f'<section class="section tet" id="lich-sale" aria-labelledby="tet-title"><div class="shead">'
            f'<h2 id="tet-title">{_icon("calendar-days")}Lịch săn sale tới Tết</h2><p class="sub">{escape(head)}</p></div>'
            f'<ol class="tet-days">{"".join(days)}</ol>{gifts}{act}</section>')


def _example(feed: DealFeed, min_withdraw: int, handle: str = "") -> str:
    """Khung «Ví dụ tin bot trả lời» cạnh ô dán link (PLAN-219): dựng theo đúng mẫu thẻ link của bot
    (`cashback.messages._render_card`: tên, giá tham khảo, hoàn dự kiến, nhắc xoá giỏ, nút mua) bằng món thật hôm nay.
    Chọn món có % hoàn ở giữa (không lấy món hoàn cao nhất: ví dụ ở trần dễ tạo kỳ vọng sai). Ghi rõ là ví dụ."""
    rated = [d for d in feed.deals if d.cashback > 0 and d.price > 0]
    if not rated:
        return f'<p class="rate">Rút từ <b>{_vnd(min_withdraw)}</b> về tài khoản ngân hàng.</p>'
    pct = lambda d: d.cashback * 100 / d.price  # noqa: E731
    pcts = sorted(max(1, round(pct(d))) for d in rated)
    typical = sorted(rated, key=pct)[len(rated) // 2]
    span = f"~{pcts[0]}%" if pcts[0] == pcts[-1] else f"~{pcts[0]}–{pcts[-1]}%"
    who = f"<b>{escape(handle)}</b>" if handle else "<b>Bot</b>"
    return (f'<div class="botmsg" aria-label="Ví dụ tin bot trả lời"><p class="bm-head">{_icon("send")}{who}'
            f'<small>Ví dụ tin bot trả lời</small></p><div class="bm-bubble">'
            f'<p>🛍️ <b>{escape(buyer_name(typical.name))}</b></p><p>🏷️ Giá tham khảo: {_vnd(typical.price)}</p>'
            f'<p>💰 <b>Hoàn dự kiến: khoảng {_vnd(typical.cashback)}</b></p>'
            '<p class="bm-warn">⚠️ Món đã có trong giỏ: xoá khỏi giỏ trước rồi mới bấm link.</p>'
            '<span class="bm-btn">🛒 Mua trên Shopee</span></div>'
            '<p class="bm-note">Bạn nhận tin như vậy trong vài giây. Không nạp tiền, không cần tài khoản web, không cần OTP.</p>'
            + (f'<p class="bm-note">{_icon("badge-check")}<span>Bot chính chủ: {who}. Kiểm tra đúng tên trước khi dán link.'
               '</span></p>' if handle else "")
            + f'<p class="rate">{_icon("wallet")}<span>Món này hoàn ~{max(1, round(pct(typical)))}% giá; deal trong trang '
            f'hoàn {span} · rút từ <b>{_vnd(min_withdraw)}</b> về ngân hàng</span></p></div>')


def _num(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def _proof(proof: Proof | None) -> str:
    """Số đếm thật từ DB Cashbot (PLAN-208), đặt trong hero: số to, có biểu tượng, đếm lên khi hiện. Không đọc được thì ẩn."""
    if proof is None or proof.users <= 0:
        return ""
    items = [("users-round", proof.users, "người đã dùng bot", False),
             ("link-2", proof.links, "link mua đã tạo", False),
             ("package-check", proof.orders, "đơn hợp lệ đã ghi nhận", False)]
    if proof.paid_users > 0:  # số khách, không hiện số tiền (chủ bot 10/12)
        items.append(("hand-coins", proof.paid_users, "khách đã nhận tiền hoàn về tài khoản", True))
    cells = "".join(
        f'<div class="stat{" paid" if paid else ""}"><i>{_icon(icon)}</i><b data-count="{value}" data-unit="">'
        f'{_num(value)}</b><span>{label}</span></div>' for icon, value, label, paid in items)
    return (f'<div class="stats" role="group" aria-label="Số liệu thật của bot">{cells}</div>'
            f'<p class="live"><span class="dot" aria-hidden="true"></span>Số thật từ bot · cập nhật 10 phút/lần</p>')


def _unique(deals: list[SiteDeal]) -> list[SiteDeal]:
    """Bỏ món trùng tên (shop đăng nhiều link cùng một món): giữ món đứng trước (hoàn nhiều hơn)."""
    seen: set[str] = set()
    kept = []
    for deal in deals:
        key = " ".join(deal.name.lower().split())
        if key not in seen:
            seen.add(key)
            kept.append(deal)
    return kept


def deals_html(settings: Settings, feed: DealFeed, cat: str | None = None, flash: FlashFeed | None = None,
               now: datetime | None = None, tiktok: TikTokFeed | None = None, policy: PolicyResolution | None = None,
               price_of: Callable[[FlashItem], FlashPrice | None] | None = None,
               cash_pct: Callable[[FlashItem], int] | None = None, proof: Proof | None = None,
               voucher_of: Callable[[SiteDeal], ShopVoucher | None] | None = None,
               review_of: Callable[[SiteDeal], Review | None] | None = None,
               cheaper_of: Callable[[SiteDeal], list[Alt] | None] | None = None) -> str:
    """Trang chủ theo việc của khách (PLAN-207): dán link kiểm tra hoàn → Flash đang diễn ra → deal giảm thật →
    TikTok bán chạy → cách nhận tiền. `cat` lạ coi như Tất cả."""
    chosen = _cat_group(cat) if cat in CATEGORIES else ""
    cashbot = telegram_url(settings.cashbot_username)
    # Mặc định «Hoàn nhiều nhất» (PLAN-208): món 1.000đ hoàn vài chục đồng không đứng đầu trông như mồi câu.
    ordered = _unique(sorted(feed.deals, key=lambda d: (-d.cashback, d.price)))
    cards = "".join(_card(d, cashbot, bool(chosen) and _cat_group(d.cat) != chosen, n < EAGER, voucher_of(d) if voucher_of else None,
                          review_of(d) if review_of else None, cheaper_of(d) if cheaper_of else None,
                          settings.affiliate_id)
                    for n, d in enumerate(ordered))
    visible = sum(1 for d in ordered if not chosen or _cat_group(d.cat) == chosen)
    updated = (f"Giá tham khảo · soát {feed.updated.astimezone(ICT):%H:%M %d/%m}" if feed.updated
               else "Deal mới lên lúc 7:00 sáng")
    count = len(ordered)
    description = (f"Dán link Shopee, TikTok Shop để nhận tiền hoàn qua bot. {count} món Shopee rẻ hơn giá thường ngày "
                   "từ 10%, Flash Sale theo khung giờ, giá soát với Shopee." if count else
                   "Dán link Shopee, TikTok Shop để nhận tiền hoàn qua bot. Deal rẻ thật, Flash Sale theo khung giờ.")
    canonical = _canonical(settings)
    cover = next((d.image for d in feed.deals if d.image), "")
    moment = now or (flash.loaded if flash else None) or datetime.now(ICT)
    min_withdraw = proof.min_withdraw if proof else DEFAULT_MIN_WITHDRAW
    tet = tet_plan((now or datetime.now(ICT)).astimezone(ICT).date())
    return _page(
        UI + "home.html",
        **_shell(settings, "home", now),
        SITE_NAME=escape(settings.site_name),
        DESCRIPTION=escape(description),
        CANONICAL=escape(canonical),
        OG_IMAGE=f'<meta property="og:image" content="{escape(cover)}">' if cover else "",
        STRUCTURED=_structured(feed, canonical),
        FLASH_STRIP=_flash_strip(settings, flash, moment, price_of, cash_pct),
        EXAMPLE=_example(feed, min_withdraw, "@" + settings.cashbot_username if settings.cashbot_username else ""),
        MIN_WITHDRAW=_vnd(min_withdraw),
        PROOF=_proof(proof),
        SALE=_sale_banner(now or datetime.now(ICT)),
        TET_STRIP=_tet_strip(tet),
        TET_CALENDAR=_tet_calendar(tet, cashbot),
        TIKTOK_STRIP=_tiktok_strip(settings, tiktok, policy),
        PRICEY_STRIP=_pricey_strip(settings, feed),
        COUNT=str(count),
        UPDATED=escape(updated),
        CHIPS=_chip_row([d.cat for d in ordered], chosen, "/"),
        BUDGET=_budget_row(tet is not None),
        EYEBROW="Sắm Tết có hoàn tiền · Shopee · TikTok Shop" if tet else "Hoàn tiền Shopee · TikTok Shop",
        CARDS=cards,
        NOTHING_HIDDEN="" if visible == 0 else " hidden",
    )


# --- Flash Sale ----------------------------------------------------------------------------------------------------------


def _flash_at(quote: FlashPrice) -> str:
    return datetime.fromtimestamp(quote.at, ICT).strftime("%H:%M")


def _flash_price(quote: FlashPrice | None) -> str:
    """Giá Flash đã soát qua ChoCode (PLAN-206 mức A); chưa soát thì nhắn xem trên Shopee như cũ."""
    if quote is None:
        return f'<p class="ref">{_icon("circle-help")}Giá Flash xem trên Shopee</p>'
    if not quote.in_stock:
        return f'<p class="ref sold">{_icon("x")}Hết suất lúc {_flash_at(quote)}</p>'
    was = f"<s>{_vnd(quote.strike)}</s>" if quote.strike > quote.price else ""
    return (f'<div class="prices"><strong>{_vnd(quote.price)}</strong>{was}</div>'
            f'<p class="ref">{_icon("clock")}Giá lúc {_flash_at(quote)}</p>')


def _flash_card(item: FlashItem, settings: Settings, cashbot: str, remind: bool = False, eager: bool = False,
                pct: int = 0, quote: FlashPrice | None = None) -> str:
    """`pct`: % hoàn trên giá trị đơn (PLAN-205 §11), 0 = chưa biết. `quote`: giá Flash đã soát (khung đang diễn ra).
    Mẫu JS dựng thẻ (ui/flash.html, hàm card) phải cùng cấu trúc."""
    name = escape(item.name)
    buy = buy_link(item, settings.affiliate_id)
    bot = start_links.deal(cashbot, item.shop_id, item.item_id)
    picture = _img(item.thumb, name, eager) if item.image else ""
    if remind and cashbot:
        # Khung sắp mở: nút chính hẹn bot Cashbot nhắc trước giờ mở (`?start=f_<giờ>_<shop>_<item>`, PLAN-205 Đợt 4);
        # mua trước giờ là mua giá thường nên dòng phụ chỉ là «Xem trước». Nhắc giờ chỉ có trên Telegram.
        alarm = escape(start_links.remind(cashbot, item.start, item.shop_id, item.item_id))
        cta = (f'<div class="cta"><a class="btn main" href="{alarm}" target="_blank" rel="noopener">'
               f'{_icon("bell-ring")}<span>Nhắc tôi trước giờ mở</span></a><a class="direct" href="{escape(buy)}" '
               f'target="_blank" rel="nofollow sponsored noopener">Xem trước trên Shopee{_icon("external-link")}</a></div>')
    else:
        cta = _cta(bot, item.product_url, buy, f"~{pct}%" if pct else "")
    off = (round((quote.strike - quote.price) * 100 / quote.strike)
           if quote and quote.in_stock and quote.strike > quote.price else 0)
    badges = f'<span class="off">-{off}%</span>' if off else ""
    return (
        f'<article class="card" data-id="{item.item_id}" data-slot="{item.start}" data-name="{name}">'
        f'<div class="pic"><a class="pic-link" href="{escape(buy)}" target="_blank" rel="nofollow sponsored noopener" '
        f'tabindex="-1" aria-hidden="true"><span class="ph">{_icon("zap")}</span>{picture}</a>'
        f'{badges}'
        f'<button class="fav" type="button" aria-label="Lưu vào Yêu thích" aria-pressed="false">{_icon("heart")}</button></div>'
        f'<div class="body"><h3 title="{name}">{name}</h3>{_flash_price(quote)}'
        f'{_shop_rating(item.shop_id, item.item_id, 0, buy)}{cta}</div></article>'
    )


def _flash_data(items: tuple[FlashItem, ...], settings: Settings, cashbot: str, remind: bool,
                pcts: dict[int, int], quotes: dict[int, FlashPrice] | None = None) -> str:
    """Dữ liệu gọn của cả khung cho JS dựng thẻ khi lọc / xem thêm: DOM chỉ giữ thẻ đang hiện (vài chục thay vì 400)."""
    # Không gửi giá / % / SL AddLiveTag (nguồn xáo số, PLAN-205 §10). Giá ChoCode (PLAN-206) thì gửi được:
    # [giá, giá gạch, còn hàng 1/0, giờ soát]; chưa soát = 0.
    quotes = quotes or {}
    rows = [[i.item_id, i.shop_id, i.name, i.thumb if i.image else "", i.start, buy_link(i, settings.affiliate_id),
             pcts.get(i.item_id, 0),
             *([q.price, q.strike, int(q.in_stock), _flash_at(q)] if (q := quotes.get(i.item_id)) else [0, 0, 1, ""])]
            for i in items]
    return _json({"links": start_links.templates(cashbot), "remind": remind, "items": rows})


def _slot_chip(slot: FlashSlot, chosen: FlashSlot, now: datetime) -> str:
    live = _slot_state(slot, now) == "live"
    state = "Đang diễn ra" if live else f"Sắp mở · {slot.day()}"
    return (f'<a class="slot{" live" if live else ""}" href="/flash-sale?slot={slot.start}" '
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
        headline = f"Flash Sale {chosen.label()} đang diễn ra"
        status = f"Còn {_countdown(chosen.end)}" if chosen.end else "Đang diễn ra"
    else:
        headline = f"Flash Sale {chosen.label()} ngày {chosen.day()} sắp mở"
        status = f"Mở sau {_countdown(chosen.start)}"
    remind = chosen is not None and _slot_state(chosen, moment) == "soon"
    cover = next((i.image for i in items if i.image), "")
    description = (f"{len(items)} món Flash Sale Shopee khung {chosen.label()} ngày {chosen.day()}. Hẹn bot nhắc trước giờ "
                   "mở bán, mua qua bot được hoàn tiền." if chosen else
                   "Món Flash Sale Shopee theo từng khung giờ. Hẹn bot nhắc trước giờ mở bán.")
    return _page(
        UI + "flash.html",
        VOUCHER=_read("voucher_box.html"),  # ô lấy mã giảm FB/IG trên web (PLAN-214)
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
    )


# --- TikTok Shop ---------------------------------------------------------------------------------------------------------


def _tiktok_reviews(item: TikTokItem, link: str) -> str:
    """Nút sao thẻ TikTok mở cùng bảng đánh giá. RioHub chỉ trả điểm trung bình và tổng số đánh giá (không có số theo
    sao hay lời người mua), nên ruột bảng dựng sẵn từ dữ liệu đã lưu, không gọi thêm."""
    score = f"{item.score:.1f}".replace(".", ",")
    body = (f'<div class="rv-sum"><div><p class="rv-big">{score}{_icon("star", "star")}</p>'
            f'<p class="rv-sub">trung bình<br>{_num(item.reviews)} đánh giá</p></div>'
            '<p class="rv-note">TikTok chỉ cho xem điểm trung bình; lời người mua xem trực tiếp trên TikTok.</p></div>'
            if item.reviews else '<p class="rv-none">Món này chưa có đánh giá nào.</p>')
    return _rating_button(item.score, item.reviews, ready=body + _more(link, "TikTok"))


def _tiktok_card(item: TikTokItem, cashbot: str, hidden: bool, eager: bool, cash: int = 0) -> str:
    """Thẻ TikTok: nút chính mua qua Cashbot đúng món (`?start=tt_<id>`) để được hoàn; dòng phụ «Mua ngay, không hoàn» qua
    `/tiktok/mua/<id>` (link affiliate của chủ bot), như thẻ Shopee (PLAN-218)."""
    name = escape(item.name)
    bot = start_links.tiktok(cashbot, item.product_id)
    price = (f"<strong>{_vnd(item.price)}</strong>" if item.ceiling <= item.price
             else f"<strong><small>từ </small>{_vnd(item.price)}</strong>")
    shop = f" · {escape(item.shop)}" if item.shop else ""
    direct = f"/tiktok/mua/{item.product_id}"
    return (
        f'<article class="card" id="t{item.product_id}" data-id="{item.product_id}" data-cat="{_cat_group(item.cat)}" '
        f'data-price="{item.price}" data-sold="{item.sold}" data-cash="{cash}" data-name="{name}"{" hidden" if hidden else ""}>'
        f'<div class="pic"><a class="pic-link" href="{escape(direct)}" target="_blank" rel="nofollow sponsored noopener" '
        f'tabindex="-1" aria-hidden="true"><span class="ph">{_icon(_cat_icon(item.cat))}</span>'
        f'{_img(item.image, name, eager)}</a></div>'
        f'<div class="body"><h3 title="{name}">{name}</h3><div class="prices">{price}</div>'
        f'{_tiktok_reviews(item, direct)}<p class="meta">Đã bán {_short(item.sold)}{shop}</p>'
        f'{_cta(bot, product_url(item.product_id), direct, f"~{_kk(cash)}" if cash else "")}</div></article>'
    )


def tiktok_html(settings: Settings, feed: TikTokFeed, cat: str | None = None,
                policy: PolicyResolution | None = None, min_withdraw: int = DEFAULT_MIN_WITHDRAW) -> str:
    """Trang TikTok Shop (PLAN-205 §9): món bán chạy, đánh giá tốt, mua qua Cashbot để được hoàn."""
    chosen = _cat_group(cat) if cat in CATEGORIES else ""
    cashbot = telegram_url(settings.cashbot_username)
    cards = "".join(_tiktok_card(i, cashbot, bool(chosen) and _cat_group(i.cat) != chosen, n < EAGER, cash_vnd(i.commission, policy))
                    for n, i in enumerate(feed.items))
    visible = sum(1 for i in feed.items if not chosen or _cat_group(i.cat) == chosen)
    updated = (f"Cập nhật {datetime.fromtimestamp(feed.loaded, ICT):%H:%M %d/%m}" if feed.loaded
               else "Đang cập nhật danh sách")
    cover = next((i.image for i in feed.items if i.image), "")
    return _page(
        UI + "tiktok.html",
        **_shell(settings, "tiktok"),
        SITE_NAME=escape(settings.site_name),
        CANONICAL=escape(_canonical(settings) + "tiktok"),
        MIN_WITHDRAW=_vnd(min_withdraw),
        OG_IMAGE=f'<meta property="og:image" content="{escape(cover)}">' if cover else "",
        COUNT=str(len(feed.items)),
        UPDATED=escape(updated),
        CHIPS=_chip_row([i.cat for i in feed.items], chosen, "/tiktok"),
        CARDS=cards,
        NOTHING_HIDDEN="" if visible == 0 else " hidden",
    )


# --- Góc sắm Tết (/tet): trưng bày đồ Tết, không cần đang giảm giá ------------------------------------------------------

TET_SUB_ID = "WEBSAMTT"  # nút «Mua thẳng» của /tet, xem riêng trong báo cáo Shopee như WEBFLASH (đúng 8 ký tự)
SHELF_SORTS = (("mix", "Nổi bật"), ("sold", "Bán chạy nhất"), ("cheap", "Đang rẻ hơn thường ngày"), ("price", "Giá thấp nhất"),
               ("priceDesc", "Giá cao nhất"), ("rating", "Đánh giá cao nhất"))


def _shelf_direct(item: ShelfItem, affiliate_id: str) -> str:
    try:
        return build_an_redir(item.product_url, affiliate_id, TET_SUB_ID)
    except ValueError:
        return item.product_url


def _shelf_card(item: ShelfItem, settings: Settings, cashbot: str, eager: bool) -> str:
    """Thẻ trưng bày: món gì → giá (kèm giá thường ngày khi khác hẳn) → đánh giá, lượt bán → mua qua bot có hoàn.
    Nhãn trên ảnh chỉ khi giá hôm nay lệch thường ngày từ 5%: rẻ hơn (xanh) hay đang cao hơn (navy), không giấu."""
    bot_url = start_links.deal(cashbot, item.shop_id, item.item_id)
    direct = _shelf_direct(item, settings.affiliate_id)
    name = escape(item.name)
    change = item.change_percent
    badge = (f'<span class="off">{change}%</span>' if change <= -5 else
             f'<span class="tag up">{_icon("trending-up")}Đang cao hơn {change}%</span>' if change >= 10 else "")
    low = f'<span class="low">{_icon("flame")}Thấp nhất 30 ngày</span>' if item.lowest_30d and change <= -5 else ""
    usual = f"<s>{_vnd(item.usual)}</s>" if change <= -5 else ""
    kw = escape(item.kw[:1].upper() + item.kw[1:]) if item.kw else ""
    corner = f'<p class="kw">{kw}</p>' if kw else ""
    return (
        f'<article class="card" id="t{item.item_id}" data-cat="{item.cat}" data-kw="{kw}" data-price="{item.price}" '
        f'data-sold="{item.sold_30d}" data-rating="{item.rating}" data-change="{change}" data-name="{name}">'
        f'<div class="pic"><a class="pic-link" href="{escape(direct)}" target="_blank" rel="nofollow sponsored noopener" '
        f'tabindex="-1" aria-hidden="true"><span class="ph">{_icon(_cat_icon(item.cat))}</span>'
        f'{_img(item.thumb, name, eager)}</a>{badge}{low}'
        f'<button class="share" type="button" aria-label="Chia sẻ món này">{_icon("share-2")}</button></div>'
        f'<div class="body">{corner}<h3 title="{name}">{name}</h3>'
        f'<div class="prices"><strong>{_vnd(item.price)}</strong>{usual}</div>'
        f'{_shop_rating(item.shop_id, item.item_id, item.rating, direct)}{_sold(item.sold_30d, item.shop)}'
        f'{_cta(bot_url, item.product_url, direct)}'
        "</div></article>"
    )


def _mixed(items: tuple[ShelfItem, ...]) -> list[ShelfItem]:
    """Thứ tự «Nổi bật»: lần lượt món bán chạy nhất của từng góc, để màn đầu có đủ quà, mứt, lì xì, áo dài thay vì
    toàn món bán quanh năm. `items` đã xếp bán chạy trước."""
    corners: dict[tuple[str, str], list[ShelfItem]] = {}
    for item in items:
        corners.setdefault((item.cat, item.kw), []).append(item)
    # PLAN-218: góc Tết thật (quà, lì xì, bánh mứt, trang trí) xoay trước, quần áo Tết sau, dọn nhà đón Tết cuối cùng,
    # để màn đầu trang Tết không mở bằng túi rác, cây lau nhà.
    rank = {"tet": 0, "tetnu": 1, "tetnam": 1, "tetdc": 2}
    queues, mixed = sorted(corners.values(), key=lambda q: rank.get(q[0].cat, 1)), []
    while any(queues):
        for queue in queues:
            if queue:
                mixed.append(queue.pop(0))
    return mixed


def _shelf_chips(items: tuple[ShelfItem, ...], cat: str) -> str:
    """Ba danh mục Tết (cùng nhãn bot) kèm số món; danh mục chưa có món vẫn hiện, mờ."""
    keys = [k for k in CATEGORIES if k in SEASONAL]
    rows = [("", "layout-grid", "Tất cả", len(items))] + [
        (k, _cat_icon(k), _cat_label(k), sum(1 for i in items if i.cat == k)) for k in keys]
    return "".join(
        f'<a class="chip{" empty" if not count else ""}" href="{"/tet?cat=" + key if key else "/tet"}" data-cat="{key}" '
        f'aria-current="{str(key == cat).lower()}">{_icon(icon)}{escape(label)}<small>{count}</small></a>'
        for key, icon, label, count in rows)


def _shelf_corners(items: tuple[ShelfItem, ...]) -> str:
    """«Góc» trong từng danh mục: từ khoá tìm ra món (hộp quà tết, áo dài nữ…), nhiều món trước. JS chỉ hiện góc của
    danh mục đang chọn."""
    counts: dict[tuple[str, str], int] = {}
    for item in items:
        if item.kw:
            key = (item.cat, item.kw[:1].upper() + item.kw[1:])
            counts[key] = counts.get(key, 0) + 1
    ordered = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0][1]))
    return "".join(f'<button class="filter" type="button" data-cat="{cat}" data-kw="{escape(kw)}" aria-pressed="false" '
                   f'hidden>{escape(kw)} <small>{n}</small></button>' for (cat, kw), n in ordered)


def _shelf_structured(items: tuple[ShelfItem, ...], canonical: str) -> str:
    rows = []
    for position, item in enumerate([i for i in items if i.image.startswith("https://")][:20], start=1):
        product = {"@type": "Product", "name": item.name, "image": item.image,
                   "offers": {"@type": "Offer", "price": item.price, "priceCurrency": "VND",
                              "url": item.product_url, "availability": "https://schema.org/InStock"}}
        rows.append({"@type": "ListItem", "position": position, "url": f"{canonical}#t{item.item_id}", "item": product})
    data = {"@context": "https://schema.org", "@type": "ItemList", "itemListElement": rows}
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def tet_html(settings: Settings, feed: DealFeed, cat: str | None = None, now: datetime | None = None,
             min_withdraw: int = DEFAULT_MIN_WITHDRAW, outfit_count: int = 0) -> str:
    """Góc sắm Tết (chủ bot 10/12/2026: «không gian để trưng bày tết không cần món giảm giá»): món Tết bán chạy, đánh giá
    tốt, còn hàng từ lượt quét Cashbot (`cashback.deals.showcase`). Ngoài mùa Tết kho tự cạn, trang hiện lời hẹn."""
    moment = (now or datetime.now(ICT)).astimezone(ICT)
    tet = tet_plan(moment.date())
    items = feed.shelf if tet else ()
    chosen = cat if cat in SEASONAL else ""
    cashbot = telegram_url(settings.cashbot_username)
    cards = "".join(_shelf_card(i, settings, cashbot, n < EAGER) for n, i in enumerate(_mixed(items)))
    visible = sum(1 for i in items if not chosen or i.cat == chosen)
    seen = max((i.seen for i in items), default=None)
    updated = f"Giá tham khảo lúc {seen.astimezone(ICT):%H:%M %d/%m}" if seen else "Món mới lên lúc 7:00 sáng"
    if tet:
        ship = "hàng có thể về sau Tết" if tet.ship_late else f"đặt trước {_dm(tet.order_by)}"
        countdown = f'<span class="stat">{_icon("calendar-days")}Còn <b>{tet.days_left}</b> ngày tới Tết · {ship}</span>'
        title = f"Góc sắm Tết {tet.name}"
    else:
        countdown, title = "", "Góc sắm Tết"
    canonical = _canonical(settings) + "tet"
    cover = next((i.image for i in items), "")
    return _page(
        UI + "tet.html",
        VOUCHER=_read("voucher_box.html"),  # ô lấy mã giảm FB/IG trên web (PLAN-214)
        **_shell(settings, "tet", now),
        SITE_NAME=escape(settings.site_name),
        TITLE=escape(title),
        CANONICAL=escape(canonical),
        OG_IMAGE=f'<meta property="og:image" content="{escape(cover)}">' if cover else "",
        STRUCTURED=_shelf_structured(items, canonical),
        COUNT=str(len(items)),
        UPDATED=escape(updated),
        COUNTDOWN=countdown,
        TEASER=_outfit_teaser(outfit_count if tet else 0),
        CHIPS=_shelf_chips(items, chosen),
        CORNERS=_shelf_corners(items),
        BUDGET=_budget_row(True),
        SORTS="".join(f'<option value="{k}">{label}</option>' for k, label in SHELF_SORTS),
        CARDS=cards,
        MIN_WITHDRAW=_vnd(min_withdraw),
        NOTHING_HIDDEN="" if visible == 0 else " hidden",
        NOTHING_TEXT=("Bot đang gom đồ Tết, món mới lên mỗi giờ từ 7:00 đến 21:00." if tet else
                      "Góc sắm Tết mở lại khoảng 75 ngày trước Tết. Trong lúc chờ, xem deal rẻ thật ở trang chủ."),
    )


# --- Tết này mặc gì? (/tet/mac-gi, PLAN-212): outfit Pinterest + món Shopee, chọn theo thông số khách ------------------

OUTFIT_SUB_ID = "WEBMACGI"  # «Mua thẳng» trên /tet/mac-gi (đúng 8 ký tự)


def _choice_row(name: str, label: str, options: dict[str, str], multi: bool = False) -> str:
    """Hàng nút chọn (JS giữ lựa chọn); `multi`: chọn nhiều."""
    buttons = "".join(f'<button class="filter" type="button" data-v="{key}" aria-pressed="false">{escape(text)}</button>'
                      for key, text in options.items())
    return (f'<div class="pick" data-name="{name}"{" data-multi" if multi else ""} role="group" '
            f'aria-label="{escape(label)}"><span>{escape(label)}</span>{buttons}</div>')


def _outfit_item(item: OutfitItem, settings: Settings, cashbot: str, main: bool) -> str:
    bot = start_links.deal(cashbot, item.shop_id, item.item_id)
    try:
        direct = build_an_redir(item.product_url, settings.affiliate_id, OUTFIT_SUB_ID)
    except ValueError:
        direct = item.product_url
    name = escape(item.name)
    href = escape(direct)
    rating = f"{item.rating:.1f}".replace(".", ",")
    if not main:
        return (f'<a class="alt" href="{href}" target="_blank" rel="nofollow sponsored noopener" title="{name}">'
                f'{_img(item.thumb, name, False) if item.image else ""}<b>{_vnd(item.price)}</b></a>')
    return (f'<div class="oi"><a class="oi-pic" href="{href}" target="_blank" rel="nofollow sponsored noopener" '
            f'tabindex="-1" aria-hidden="true">{_img(item.thumb, name, False) if item.image else ""}</a><div class="oi-body">'
            f'<span class="oi-name" title="{name}">{name}</span><span class="oi-meta"><b>{_vnd(item.price)}</b>'
            f' · {_icon("star", "star")}{rating} · Bán {_compact(item.sold_30d)}/tháng</span>'
            f'{_shop_rating(item.shop_id, item.item_id, 0, direct)}{_cta(bot, item.product_url, direct)}</div></div>')


def _outfit_card(outfit: Outfit, settings: Settings, cashbot: str, eager: bool) -> str:
    pieces = []
    for piece in outfit.pieces:
        alts = "".join(_outfit_item(i, settings, cashbot, False) for i in piece.items[1:])
        pieces.append(f'<li><p class="pk"><b>{escape(KINDS.get(piece.kind, ""))}</b> {escape(piece.name)}</p>'
                      f'{_outfit_item(piece.items[0], settings, cashbot, True)}'
                      f'{f"<div class=alts><small>Món khác</small>{alts}</div>" if alts else ""}</li>')
    tags = [STYLES.get(outfit.style, "")] + [OCCASIONS[o] for o in outfit.occasions]
    chips = "".join(f"<span>{escape(t)}</span>" for t in tags if t)
    alt = escape(outfit.title or "Outfit Tết")
    return (
        f'<article class="outfit" id="o{outfit.pin}" data-gender="{outfit.gender}" data-style="{outfit.style}" '
        f'data-occasions="{" ".join(outfit.occasions)}" data-bodies="{" ".join(outfit.bodies)}" '
        f'data-colors="{escape("|".join(outfit.colors))}" data-total="{outfit.total}">'
        f'<div class="look"><img src="{escape(outfit.image)}" alt="{alt}" loading="{"eager" if eager else "lazy"}" '
        f'decoding="async" referrerpolicy="no-referrer" onerror="this.remove()">'
        f'<a class="credit" href="{escape(outfit.url)}" target="_blank" rel="noopener nofollow">Ảnh: Pinterest'
        f'{_icon("external-link")}</a></div>'
        f'<div class="obody"><div class="otags">{chips}</div>'
        f'{f"<p class=osum>{escape(outfit.summary)}</p>" if outfit.summary else ""}'
        f'<p class="why" hidden></p>'
        f'<p class="ototal">Cả bộ khoảng <b>{_vnd(outfit.total)}</b></p>'
        f'<ul class="pieces">{"".join(pieces)}</ul></div></article>'
    )


def outfits_html(settings: Settings, outfits: tuple[Outfit, ...], now: datetime | None = None) -> str:
    """Trang «Tết này mặc gì?»: khách nhập thông số (chỉ trên máy khách), JS tính size, mệnh, chấm điểm outfit."""
    cashbot = telegram_url(settings.cashbot_username)
    moment = (now or datetime.now(ICT)).astimezone(ICT)
    tet = tet_plan(moment.date())
    budgets = {"0": "Mọi giá", "300000": "Dưới 300k", "500000": "Dưới 500k", "1000000": "Dưới 1 triệu",
               "2000000": "Dưới 2 triệu"}
    form = "".join((
        _choice_row("gender", "Bạn là", {"nu": "Nữ", "nam": "Nam"}),
        _choice_row("occasion", "Mặc đi", dict(OCCASIONS)),
        _choice_row("style", "Thích kiểu", dict(STYLES)),
        _choice_row("body", "Dáng người", dict(BODIES)),
        _choice_row("budget", "Cả bộ", budgets),
    ))
    cover = next((o.image for o in outfits), "")
    return _page(
        UI + "outfits.html",
        **_shell(settings, "tet", now),
        SITE_NAME=escape(settings.site_name),
        TITLE=escape(f"Tết {tet.name} mặc gì?" if tet else "Tết này mặc gì?"),
        CANONICAL=escape(_canonical(settings) + "tet/mac-gi"),
        OG_IMAGE=f'<meta property="og:image" content="{escape(cover)}">' if cover else "",
        COUNT=str(len(outfits)),
        FORM=form,
        CARDS="".join(_outfit_card(o, settings, cashbot, n < 2) for n, o in enumerate(outfits)),
        NOTHING_HIDDEN="" if not outfits else " hidden",
    )


def _outfit_teaser(count: int) -> str:
    """Lối vào «Tết này mặc gì?» trên /tet (chỉ khi đã có outfit)."""
    if not count:
        return ""
    return (f'<a class="teaser" href="/tet/mac-gi">{_icon("sparkles")}<span><b>Tết này mặc gì?</b> Nhập chiều cao, cân nặng'
            f', dịp mặc: xem {count} bộ hợp bạn, kèm size và màu hợp mệnh</span>{_icon("chevron-right")}</a>')

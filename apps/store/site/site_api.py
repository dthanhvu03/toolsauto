"""JSON chỉ đọc cho web Next.js (PLAN-234 giai đoạn 1): /api/site/home và /api/site/ai-store.

Cùng nguồn dữ liệu với trang Python hiện tại (deal_source, ProofSource, repo.list_products), không ghi gì.
Không đưa ra giá vốn, nguồn hàng, giá CTV, số tồn chính xác (như /ai-store); không đưa tổng tiền đã trả khách
(chủ bot 10/12/2026: chỉ hiện số khách).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from datetime import datetime

from cashback import offers, start_links
from cashback.order_lookup import STATUSES
from store import messages as msg
from store.config import Settings, telegram_url
from store.db import Product
from store.pricing import SMALL_ORDER
from cashback.deals import SEASONAL
from cashback.pricing import PolicyResolution
from store.site import (DEAL_SUB_ID, _aff, _cat_group, _focus_slot, _mixed, _shelf_direct, _shopee_product, _slot_state,
                            _unique)
from store.site.cashback import cash_vnd
from store.site.deals import CATEGORIES, ICT, DealFeed, ShelfItem, SiteDeal
from store.site.flash import FlashFeed, FlashItem, buy_link
from store.site.flash_prices import FlashPrice
from store.site.tet import plan as tet_plan
from store.site.tiktok import TikTokFeed
from store.site.buyer_reviews import Review
from store.site.cheaper import Alt
from store.site.proof import Proof, Trust
from store.site.shop_vouchers import ShopVoucher

VERSION = 1
DESC_MAX = 3000  # bằng EDIT_MAX của mô tả trong bot
TOP_SUB_ID = "WEBTOPRT"  # nút «Mua trên Shopee» của khu Đánh giá cao (PLAN-241), xem riêng trong báo cáo Shopee (8 ký tự)


def slugify(text: str) -> str:
    """Tên tiếng Việt → đoạn URL: bỏ dấu, «đ» → «d», chữ thường, gạch nối, tối đa 80 ký tự."""
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:80].rstrip("-") or "mon"


def _plain(label: str) -> str:
    """«👗 Thời trang nữ» → «Thời trang nữ»: web mới dùng biểu tượng nét, không dùng emoji."""
    head, _, rest = label.partition(" ")
    return rest if rest and not any(ch.isalnum() for ch in head) else label


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment else None


def _deal(deal: SiteDeal, cashbot: str, affiliate_id: str) -> dict:
    product = _shopee_product(deal.shop_id, deal.item_id)
    direct = deal.buy_url if deal.buy_url != product else _aff(product, affiliate_id, DEAL_SUB_ID)
    cashback = deal.cashback if 0 < deal.cashback < deal.price else 0
    return {
        "id": deal.item_id, "shop_id": deal.shop_id, "slug": f"{slugify(deal.name)}-{deal.item_id}",
        "name": deal.name, "cat": deal.cat, "group": _cat_group(deal.cat),
        "price": deal.price, "usual": deal.usual, "drop": deal.drop_percent, "lowest_30d": deal.lowest_30d,
        "cashback": cashback, "rating": deal.rating, "sold_30d": deal.sold_30d, "shop": deal.shop,
        "image": deal.image, "thumb": deal.thumb,
        "buy_url": direct,  # mua thẳng (link affiliate của shop), không hoàn cho khách
        "cashback_url": start_links.deal(cashbot, deal.shop_id, deal.item_id) if cashbot else "",
        "checked": _iso(deal.checked),
    }


def home_json(settings: Settings, feed: DealFeed, proof: Proof | None) -> dict:
    """Deal hôm nay (thứ tự như trang chủ Python: hoàn nhiều nhất trước, bỏ trùng tên), nhóm, số liệu tin cậy."""
    cashbot = telegram_url(settings.cashbot_username)
    deals = [_deal(d, cashbot, settings.affiliate_id)
             for d in _unique(sorted(feed.deals, key=lambda d: (-d.cashback, d.price)))]
    groups: dict[str, int] = {}
    for deal in deals:
        groups[deal["group"]] = groups.get(deal["group"], 0) + 1
    # PLAN-241: ngành chưa có deal nhưng có món đánh giá cao vẫn có trang /danh-muc. `top`: số món đánh giá cao,
    # `top_thumb`: ảnh món bán chạy nhất của ngành cho hàng «Đánh giá cao theo ngành hàng» ở trang chủ.
    top_count: dict[str, int] = {}
    top_thumb: dict[str, str] = {}
    for item in feed.top:  # đã xếp bán chạy trước
        top_count[item.cat] = top_count.get(item.cat, 0) + 1
        top_thumb.setdefault(item.cat, item.thumb)
    categories = [{"key": key, "slug": slugify(_plain(label)), "label": _plain(label), "count": groups.get(key, 0),
                   "top": top_count.get(key, 0), "top_thumb": top_thumb.get(key, "")}
                  for key, label in CATEGORIES.items() if key in groups or key in top_count]
    return {
        "version": VERSION, "updated": _iso(feed.updated), "deals": deals, "categories": categories,
        "proof": ({"users": proof.users, "orders": proof.orders, "paid_users": proof.paid_users,
                   "min_withdraw": proof.min_withdraw} if proof else None),
        "cashbot_url": cashbot,
    }


def _state(product: Product) -> str:
    if product.contact_only:
        return "ask"
    return "in" if product.stock > 0 else "out"


def _product(product: Product, bot: str, group: str = "") -> dict:
    description = product.description.strip()
    if product.small_extra:  # `price` là giá mua lẻ 1 cái (PLAN-289)
        description = f"Từ {SMALL_ORDER} cái: {msg.vnd(product.price)}/cái.\n{description}".strip()
    return {
        "id": product.id, "slug": f"{slugify(product.name)}-{product.id}", "name": msg.nice_name(product.name), "group": group,
        "price": product.one_price, "state": _state(product), "warranty": msg.warranty(product.name) or "",
        "description": description[:DESC_MAX],
        "bot_url": f"{bot}?start=buy_{product.id}" if bot else "",
    }


HOT_MAX = 8


def ai_store_json(settings: Settings, products: list[Product], sold: dict[int, int] | None = None) -> dict:
    """Món AI Store theo nhóm, đúng thứ tự khách thấy trong bot. `sold`: {món: số bán 30 ngày} → `hot`: id món bán chạy
    còn hàng, nhiều trước (chỉ thứ tự, không đưa con số ra web)."""
    bot = telegram_url(settings.bot_username)
    return {
        "version": VERSION,
        "groups": [{"key": cat.key, "label": cat.label, "items": [_product(p, bot, cat.key) for p in items]}
                   for cat, items in msg.by_category(products)],
        "hot": [p.id for p in sorted((p for p in products if (sold or {}).get(p.id) and msg.sellable(p)),
                                     key=lambda p: (-sold[p.id], p.price))[:HOT_MAX]],
        "bot_url": bot,
    }


def _review(review: Review | None) -> dict | None:
    if review is None or not review.total:
        return None
    quotes = review.quotes or (((review.quote, review.quote_star, review.author),) if review.quote else ())
    return {"total": review.total, "happy": review.happy, "stars": list(review.stars),
            "tags": [{"name": name, "count": count} for name, count in review.tags],
            "quotes": [{"text": text, "star": star} for text, star, _author in quotes]}  # không đưa tên người viết


def _voucher(voucher: ShopVoucher | None, price: int) -> dict | None:
    if voucher is None:
        return None
    return {"code": voucher.code, "saving": voucher.saving(price), "percent": voucher.percent, "value": voucher.value,
            "cap": voucher.cap, "min_spend": voucher.min_spend, "end": voucher.end}


def _alt(alt: Alt, affiliate_id: str) -> dict:
    return {"name": alt.name, "price": alt.price, "star": alt.star, "sold": alt.sold, "thumb": alt.thumb,
            "url": _aff(_shopee_product(alt.shop_id, alt.item_id), affiliate_id, DEAL_SUB_ID)}


def deal_json(settings: Settings, feed: DealFeed, item_id: int, review: Review | None, voucher: ShopVoucher | None,
              alts: list[Alt] | None) -> dict | None:
    """Một deal còn trong danh sách hôm nay + đánh giá / mã shop / mẫu giống ĐÃ CÓ trong đệm (không gọi thêm nguồn ngoài).
    Không còn trong danh sách → None (trang Next báo deal đã hết, kèm món cùng nhóm)."""
    cashbot = telegram_url(settings.cashbot_username)
    deals = _unique(sorted(feed.deals, key=lambda d: (-d.cashback, d.price)))
    found = next((d for d in deals if d.item_id == item_id), None)
    if found is None:
        return None
    group = _cat_group(found.cat)
    related = [_deal(d, cashbot, settings.affiliate_id) for d in deals if d.item_id != item_id and _cat_group(d.cat) == group][:8]
    return {"version": VERSION, "deal": _deal(found, cashbot, settings.affiliate_id), "review": _review(review),
            "voucher": _voucher(voucher, found.price),
            "alts": None if alts is None else [_alt(a, settings.affiliate_id) for a in alts],
            "category": {"key": group, "slug": slugify(_plain(CATEGORIES.get(group, group))), "label": _plain(CATEGORIES.get(group, group))},
            "related": related, "updated": _iso(feed.updated)}


WAIT = "Thường 3–7 ngày sau khi đơn hoàn thành, có đơn lâu hơn, tuỳ lịch trả hoa hồng của sàn."
NOT_PROMISE = "Số hoàn bot báo là dự kiến, không phải cam kết. Số thật theo hoa hồng sàn trả cho đơn."


def info_json(settings: Settings, proof: Proof | None, trust: Trust | None, min_withdraw: int) -> dict:
    """Số liệu + câu chữ dùng chung cho /hoan-tien, /tin-cay, /tra-cuu (cùng nguồn với trang Python, PLAN-223)."""
    cashbot = telegram_url(settings.cashbot_username)
    return {
        "version": VERSION, "min_withdraw": min_withdraw, "wait": WAIT, "not_promise": NOT_PROMISE,
        "statuses": [{"key": s.key, "label": s.label, "next": s.next_step, "eta": s.eta} for s in STATUSES.values()],
        "proof": ({"users": proof.users, "links": proof.links, "orders": proof.orders, "paid_users": proof.paid_users}
                  if proof else None),
        "trust": ({"paid_users": trust.paid_users, "payouts": trust.payouts,
                   "last_paid": trust.last_paid.date().isoformat() if trust.last_paid else None,
                   "median_seconds": trust.median_seconds, "max_seconds": trust.max_seconds} if trust and trust.payouts else None),
        "contact": [{"label": label, "value": value} for label, value in (
            ("Đơn vị vận hành", settings.site_operator), ("Email", settings.site_email),
            ("Điện thoại", settings.site_phone)) if value],
        "offers": {"both": offers.BOTH, "fb": f"{offers.FB.percent}%", "ig": f"{offers.IG.percent}%",
                   "caps": [f"{o.label} {o.cap_text}" for o in offers.CURRENT.values() if o.cap_text]},
        "links": {"bot": start_links.web(cashbot) if cashbot else "",
                  "support": start_links.url(cashbot, start_links.SUPPORT) if cashbot else "",
                  "lookup": start_links.url(cashbot, start_links.LOOKUP) if cashbot else ""},
    }


# --- Giai đoạn 3b: Flash Sale, TikTok, Sắm Tết ---------------------------------------------------------------------------
# Như trang Python: KHÔNG đưa giá / % / SL AddLiveTag của Flash (nguồn xáo số, PLAN-205 §10); chỉ giá đã soát
# (cầu nối / ChoCode, PLAN-206) và % hoàn.


def _quote(quote: FlashPrice | None) -> dict | None:
    if quote is None:
        return None
    return {"price": quote.price, "strike": quote.strike, "in_stock": quote.in_stock,
            "at": datetime.fromtimestamp(quote.at, ICT).strftime("%H:%M")}


def flash_json(settings: Settings, feed: FlashFeed, slot: str | None, cash_pct: Callable[[FlashItem], int],
               price_of: Callable[[FlashItem], FlashPrice | None], offset: int = 0, limit: int = 48,
               now: datetime | None = None) -> dict:
    moment = now or feed.loaded or datetime.now(ICT)
    chosen = next((s for s in feed.slots if str(s.start) == (slot or "")), None) or _focus_slot(feed, moment)
    cashbot = telegram_url(settings.cashbot_username)
    items = chosen.items if chosen else ()
    pcts = {i.item_id: cash_pct(i) for i in items}
    quotes = {i.item_id: q for i in items if (q := price_of(i))}
    items = tuple(sorted(items, key=lambda i: (i.item_id in quotes and not quotes[i.item_id].in_stock, -pcts.get(i.item_id, 0))))
    soon = chosen is not None and _slot_state(chosen, moment) == "soon"
    page = items[max(offset, 0):max(offset, 0) + max(1, min(limit, 96))]
    return {
        "version": VERSION, "updated": _iso(feed.loaded),
        "slots": [{"start": s.start, "end": s.end, "label": s.label(), "day": s.day(), "live": _slot_state(s, moment) == "live",
                   "count": len(s.items)} for s in feed.slots],
        "slot": ({"start": chosen.start, "end": chosen.end, "label": chosen.label(), "day": chosen.day(),
                  "live": not soon} if chosen else None),
        "total": len(items), "offset": offset,
        "items": [{"id": i.item_id, "shop_id": i.shop_id, "name": i.name, "thumb": i.thumb if i.image else "",
                   "cash_pct": pcts.get(i.item_id, 0), "quote": _quote(quotes.get(i.item_id)),
                   "buy_url": buy_link(i, settings.affiliate_id),
                   "cashback_url": start_links.deal(cashbot, i.shop_id, i.item_id) if cashbot else "",
                   "remind_url": start_links.remind(cashbot, i.start, i.shop_id, i.item_id) if cashbot and soon else ""}
                  for i in page],
    }


def tiktok_json(settings: Settings, feed: TikTokFeed, policy: PolicyResolution | None) -> dict:
    cashbot = telegram_url(settings.cashbot_username)
    items = [{"id": i.product_id, "group": _cat_group(i.cat), "name": i.name, "image": i.image, "price": i.price,
              "ceiling": i.ceiling, "sold": i.sold, "score": i.score, "reviews": i.reviews, "shop": i.shop,
              "cashback": cash_vnd(i.commission, policy),
              "buy_url": f"/tiktok/mua/{i.product_id}",  # Python đổi sang link affiliate RioHub lúc bấm
              "cashback_url": start_links.tiktok(cashbot, i.product_id) if cashbot else ""} for i in feed.items]
    groups: dict[str, int] = {}
    for item in items:
        groups[item["group"]] = groups.get(item["group"], 0) + 1
    return {"version": VERSION, "updated": _iso(datetime.fromtimestamp(feed.loaded, ICT)) if feed.loaded else None,
            "items": items, "categories": [{"key": k, "label": _plain(label), "count": groups[k]}
                                           for k, label in CATEGORIES.items() if k in groups]}


def _shelf_json(item: ShelfItem, cashbot: str, direct: str) -> dict:
    """Thẻ trưng bày (Tết, Đánh giá cao): giá hôm nay so thường ngày, sao, bán 30 ngày, mua thẳng / mua qua bot."""
    return {"id": item.item_id, "shop_id": item.shop_id, "name": item.name, "cat": item.cat, "kw": item.kw,
            "price": item.price, "usual": item.usual, "change": item.change_percent, "lowest_30d": item.lowest_30d,
            "rating": item.rating, "sold_30d": item.sold_30d, "shop": item.shop, "thumb": item.thumb, "buy_url": direct,
            "cashback_url": start_links.deal(cashbot, item.shop_id, item.item_id) if cashbot else ""}


def top_category(cat: str) -> str | None:
    """Mã ngành quanh năm từ mã hoặc slug («be», «me-be»); ngành lạ / theo mùa → None."""
    key = next((k for k, label in CATEGORIES.items() if cat in (k, slugify(_plain(label)))), None)
    return key if key and key not in SEASONAL else None


def top_json(settings: Settings, feed: DealFeed, key: str) -> dict:
    """PLAN-241: món đánh giá cao của một ngành (`top_category`), xen kẽ theo góc (từ khoá) như trang Tết; góc kèm số món."""
    cashbot = telegram_url(settings.cashbot_username)
    items = _mixed(tuple(i for i in feed.top if i.cat == key))
    corners: dict[str, int] = {}
    for item in sorted(items, key=lambda i: -i.sold_30d):
        if item.kw:
            corners[item.kw] = corners.get(item.kw, 0) + 1
    return {
        "version": VERSION, "updated": _iso(max((i.seen for i in items), default=None)),
        "category": {"key": key, "slug": slugify(_plain(CATEGORIES[key])), "label": _plain(CATEGORIES[key])},
        "corners": [{"kw": kw, "count": n} for kw, n in corners.items()],
        "items": [_shelf_json(i, cashbot, _aff(i.product_url, settings.affiliate_id, TOP_SUB_ID)) for i in items],
    }


def gu_json(settings: Settings, feed: DealFeed, slug: str) -> dict:
    """PLAN-246: món của một gu cho trang «Chọn gu», bán chạy trước."""
    cashbot, items = telegram_url(settings.cashbot_username), feed.gus.get(slug, ())
    return {"version": VERSION, "updated": _iso(max((i.seen for i in items), default=None)), "gu": slug,
            "items": [_shelf_json(i, cashbot, _aff(i.product_url, settings.affiliate_id, TOP_SUB_ID)) for i in items]}


def tet_json(settings: Settings, feed: DealFeed, now: datetime | None = None) -> dict:
    moment = (now or datetime.now(ICT)).astimezone(ICT)
    tet = tet_plan(moment.date())
    items = _mixed(feed.shelf) if tet else []
    cashbot = telegram_url(settings.cashbot_username)
    seen = max((i.seen for i in items), default=None)
    counts: dict[str, int] = {}
    for item in items:
        counts[item.cat] = counts.get(item.cat, 0) + 1
    return {
        "version": VERSION, "updated": _iso(seen),
        "tet": ({"name": tet.name, "date": tet.tet.isoformat(), "days_left": tet.days_left, "order_by": tet.order_by.isoformat(),
                 "ship_late": tet.ship_late,
                 "sales": [{"day": s.day.isoformat(), "label": s.label, "note": s.note, "tier": s.tier, "late": s.late}
                           for s in tet.sales]} if tet else None),
        "categories": [{"key": k, "label": _plain(CATEGORIES[k]), "count": counts.get(k, 0)} for k in CATEGORIES if k in SEASONAL],
        "items": [_shelf_json(i, cashbot, _shelf_direct(i, settings.affiliate_id)) for i in items],
    }

"""API cho đại lý. Hai cửa:

- `/api/products`, `/api/balance`, `/api/buy`, `/api/orders`: cùng đường dẫn và tên trường với FatCat.
- `/api/v1/…`: cửa cũ, giữ nguyên.

Cả hai trừ ví của chính người cầm khóa. Cả hai lệnh mua đều bắt buộc `request_id`; gọi lại cùng mã không trừ tiền lần hai.
Nguồn chậm thì `/api/buy` trả 202, `fulfillment` là `pending`.

Kèm webhook SePay (`POST /webhooks/sepay`) khi có STORE_SEPAY_WEBHOOK_KEY.
Chạy: python -m store.api_server
"""

from __future__ import annotations

import hmac
from decimal import Decimal, InvalidOperation
import json
import logging
import re
import sqlite3
import time
from concurrent.futures import Executor, ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from cashback.gu_scan import GUS
from cashback import metrics, order_lookup, start_links
from cashback.affipad import AffiPadClient
from cashback.deals import SEASONAL
from cashback.shopee_resolve import ResolveError, resolve_to_product
from cashback.shopee_shortener import shorten_shopee_url
from cashback.wallet import DEFAULT_MIN_WITHDRAW
from store import messages as msg
from store import sepay as sepay_quota
from store.bot import StoreBot
from store.screens.common import button, keyboard
from store.config import ConfigError, Settings, default_dotenv, load_settings, telegram_url
from store.db import ApiKey, Order, StoreError, StoreRepository, reseller_price
from store.fulfill import Fulfiller
from store.site import (deals_html, flash_html, guide_html, outfits_html, review_fragment, review_link,
                            tet_html, tiktok_html)
from store.site.cashback import PRODUCT_DATA_URL, FlashCommission, PolicySource, cash_percent, product_data_quote
from store.site.deals import CATEGORIES, DealSource
from store.site.outfits import OutfitSource
from store.site.flash import EMPTY as FLASH_EMPTY
from store.site.flash import FlashSource
from store.site.flash_bridge import BridgeFlash, bridge_fetch
from store.site.flash_prices import FlashPrices, chocode_quote
from store.site.ai_store import ai_store_html
from store.site.site_api import (ai_store_json, deal_json, flash_json, gu_json, home_json, info_json, tet_json,
                                     tiktok_json, top_category, top_json)
from store.site.info import (cashback_html, lookup_html, lookup_json, robots_txt, sitemap_xml, trust_html,
                                 voucher_html)
from store.site.proof import ProofSource, read_trust
from store.site.buyer_reviews import BRIDGE_GAP, CHOCODE_GAP, BuyerReviews, Source, bridge_reviews, chocode_reviews
from store.site.cheaper import Cheaper, Want, chocode_cheaper
from store.site.shop_vouchers import USED_MAX, ShopVouchers, bridge_vouchers
from store.site.videos import KINDS as VIDEO_KINDS
from store.site.videos import VideoSource, video_json
from store.site.videos import count_key as video_count_key
from store.site.tiktok import RioHubSearch, TikTokLinks, TikTokSource
from store.site.guard import SECURITY_HEADERS, PageCache, RateLimiter, client_ip
from store.site.meta_links import MetaLinks
from store.telegram_api import TelegramApi
from store.suppliers import extra_suppliers
from store.upstream import FatCatClient

logger = logging.getLogger("store")

# Nút «Mua ngay» thẻ TikTok: /tiktok/mua/<product_id> → link affiliate RioHub.
TIKTOK_BUY = re.compile(r"/tiktok/mua/(\d{1,25})")
# Trang công khai: thêm gạch chéo cuối thì chuyển về đường dẫn gốc (PLAN-223).
PAGES = {"/flash-sale", "/tiktok", "/tet", "/ai-store", "/ma-giam-gia", "/hoan-tien", "/tin-cay", "/tra-cuu"}
REVIEWS = re.compile(r"/danh-gia/(\d{1,15})/(\d{1,15})")

ERROR_STATUS = {
    "bad_quantity": 400,
    "insufficient_balance": 402,
    "product_blocked": 403,
    "contact_only": 403,
    "product_not_found": 404,
    "product_inactive": 409,
    "out_of_stock": 409,
    "shop_closed": 503,  # giờ nghỉ / admin đóng shop: thử lại sau
}

# Mã HTTP theo tài liệu FatCat. 409 của họ là "giá vừa đổi, không trừ tiền",
# nên hết hàng và ngừng bán không được trả 409.
PARTNER_STATUS = {
    "bad_quantity": 400,
    "out_of_stock": 400,
    "shop_closed": 400,
    "product_not_found": 404,
    "product_inactive": 404,
    "product_blocked": 404,
    "contact_only": 404,
    "insufficient_balance": 402,
    "vendor_reserved": 429,
}


class OrderRequest(BaseModel):
    product_id: int
    quantity: int = Field(default=1, ge=1)
    # Bắt buộc: mạng chập đại lý gọi lại cùng request_id thì nhận lại đơn cũ, không bị trừ tiền 2 lần.
    request_id: str = Field(min_length=1, max_length=64)


_MAX_TRANSFER_VND = 10**12  # lớn hơn mức này chắc chắn là dữ liệu hỏng (vd «1e999»)


def _whole_vnd(raw) -> int | None:
    """Số tiền SePay gửi: số nguyên, hoặc chuỗi kiểu «100000» / «100000.00». Không đọc được hoặc có phần lẻ → None."""
    if raw is None or raw == "" or isinstance(raw, bool):
        return 0
    try:
        value = Decimal(str(raw).strip())
    except (InvalidOperation, ValueError):
        return None
    if not value.is_finite() or abs(value) > _MAX_TRANSFER_VND or value != value.to_integral_value():
        return None
    return int(value)


def _order_json(order: Order) -> dict:
    return {
        "order_id": order.id,
        "code": order.code,
        "product_id": order.product_id,
        "product_name": order.product_name,
        "quantity": order.quantity,
        "unit_price": order.unit_price,
        "total": order.total,
        "items": order.items,
        "balance": order.balance_after,
        "created_at": order.created_at,
        "replayed": order.replayed,
        "status": order.status,
        "refunded": order.refunded,
    }


def _epoch(value: str) -> int:
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return int(stamp.timestamp())


def _request_id(order: Order) -> str | None:
    ref = order.client_ref or ""
    return ref[4:] if ref.startswith("api:") else (ref or None)


def _partner_order(order: Order) -> dict:
    """Một đơn theo dạng FatCat. pending = đã trừ tiền, hàng chưa đủ."""
    delivered = len(order.items)
    missing = order.quantity - delivered
    if order.status == "pending":
        fulfillment = "pending"
    elif delivered and missing == 0:
        fulfillment = "complete"
    elif delivered and missing > 0:
        fulfillment = "partial"
    else:
        fulfillment = "rejected"
    body = {
        "id": order.code,  # số thứ tự và mã bên nguồn không đưa ra
        "request_id": _request_id(order),
        "product_id": order.product_id,
        "product": order.product_name,
        "quantity": order.quantity,
        "price": order.total,
        "items": order.items,
        "delivered": delivered,
        "fulfillment": fulfillment,
    }
    if order.refunded:
        body["refunded"] = order.refunded
        body["missing"] = missing
    return body


def _partner_list_order(order: Order) -> dict:
    """Cùng fulfillment với POST /api/buy. Đơn giao thiếu không được ghi là đã trả đủ."""
    if order.status == "pending":
        status = "pending"
    elif order.status == "failed":
        status = "failed"
    elif order.status == "partial":
        status = "partial"
    else:
        status = "paid"
    body = _partner_order(order)
    delivered = len(order.items)
    body["status"] = status
    body["created_at"] = _epoch(order.created_at)
    body["missing"] = order.quantity - delivered
    body.setdefault("refunded", order.refunded or 0)
    return body


def _partner_error(exc: StoreError) -> JSONResponse:
    if exc.code == "insufficient_balance":
        need = int(exc.info.get("need") or 0)
        balance = int(exc.info.get("balance") or 0)
        return JSONResponse(status_code=402, content={
            "error": True, "message": "Số dư không đủ.", "need": need, "missing": max(need - balance, 0),
        })
    messages = {
        "out_of_stock": "Không đủ hàng.",
        "shop_closed": "Shop đang tạm nghỉ, chưa nhận đơn.",
        "product_not_found": "Sản phẩm không tồn tại hoặc khóa này không được bán.",
        "product_inactive": "Sản phẩm không tồn tại hoặc khóa này không được bán.",
        "product_blocked": "Sản phẩm không tồn tại hoặc khóa này không được bán.",
        "contact_only": "Sản phẩm không tồn tại hoặc khóa này không được bán.",
        "bad_quantity": "Số lượng không hợp lệ.",
        "vendor_reserved": "Shop đang bận, thử lại sau.",
    }
    return JSONResponse(
        status_code=PARTNER_STATUS.get(exc.code, 400),
        content={"error": True, "message": messages.get(exc.code, msg.error_text(exc))},
    )


def _request_host(request: Request) -> str:
    return (request.headers.get("host") or "").split(":")[0].strip().lower()


def create_app(settings: Settings, repo: StoreRepository, telegram: TelegramApi,
               fulfiller: Fulfiller | None = None, executor: Executor | None = None,
               deals: DealSource | None = None, flash: FlashSource | None = None,
               pages: PageCache | None = None, limiter: RateLimiter | None = None,
               tiktok: TikTokSource | None = None, flash_cash: FlashCommission | None = None,
               buy_links: TikTokLinks | None = None, flash_prices: FlashPrices | None = None,
               flash_bridge: BridgeFlash | None = None, shop_vouchers: ShopVouchers | None = None,
               buyer_reviews: BuyerReviews | None = None, cheaper: Cheaper | None = None,
               meta: MetaLinks | None = None, videos: VideoSource | None = None) -> FastAPI:
    # Không mở /docs và /openapi.json: hai trang đó liệt kê cả đường nạp tiền.
    app = FastAPI(title=f"{settings.shop_name} API", docs_url=None, redoc_url=None, openapi_url=None)

    deal_source = deals or DealSource(settings.deals_db_path)
    outfit_source = OutfitSource(settings.deals_db_path)  # «Tết này mặc gì?» (PLAN-212), cùng DB Cashbot
    # Nguồn Flash Sale chỉ tạo ở main(): app dựng trong test không gọi mạng.
    flash_source = flash
    # TikTok (RioHub) cũng chỉ tạo ở main(); không có thì trang /tiktok báo đang cập nhật.
    tiktok_source = tiktok or TikTokSource(None, cache_path=None)
    tiktok_links = buy_links or TikTokLinks(None, cache_path=None)
    # Giá Flash ChoCode (PLAN-206 mức A) cũng chỉ tạo ở main(): không có thì thẻ Flash ẩn giá như cũ.
    flash_price = flash_prices or FlashPrices(None, cache_path=None)
    bridge_price = flash_bridge or BridgeFlash(None, cache_path=None)
    vouchers = shop_vouchers or ShopVouchers(None, cache_path=None)
    reviews = buyer_reviews or BuyerReviews([], cache_path=None)
    alternatives = cheaper or Cheaper(None, cache_path=None)
    meta_links = meta or MetaLinks(None, settings.affiliate_id, cache_path=None)  # mã giảm FB/IG trên web (PLAN-214)

    video_source = videos or VideoSource(None)  # món trong video

    def flash_quote(item):
        # Giá Flash hai nguồn: trang Flash qua cầu nối (giá Shopee hiện cho người mua) trước, ChoCode phủ phần còn lại.
        return bridge_price.get(item.item_id, item.start) or flash_price.get(item.item_id, item.start)
    # Số hoàn (PLAN-205 §11): chính sách Cashbot ghi trong kho deal; hoa hồng Flash tra product-data, tạo ở main().
    policies = PolicySource(settings.deals_db_path)
    proofs = ProofSource(settings.deals_db_path)

    def _min_withdraw() -> int:
        proof = proofs.get()
        return proof.min_withdraw if proof else DEFAULT_MIN_WITHDRAW
    flash_commission = flash_cash or FlashCommission(None, cache_path=None)

    def flash_pct(item) -> int:
        found = flash_commission.lookup(item.item_id)
        return cash_percent(found[0], found[1], policies.get()) if found else 0

    page_cache = pages or PageCache()
    site_limiter = limiter or RateLimiter()

    def _site_page(page: str, status: int = 200, cache: bool = True) -> HTMLResponse:
        headers = {**SECURITY_HEADERS, **({"Cache-Control": "public, max-age=60"} if cache else {})}
        return HTMLResponse(page, status_code=status, headers=headers)

    def _on_site() -> set[tuple[int, int]]:
        """(shop, item) của mọi món Shopee đang bày: deal, giá đang cao, góc Tết, Flash Sale, outfit Tết."""
        feed = deal_source.feed()
        shown = {(d.shop_id, d.item_id) for d in (*feed.deals, *feed.pricey, *feed.shelf)}
        flash_feed = flash_source.feed(False) if flash_source else None
        if flash_feed is not None:
            shown |= {(i.shop_id, i.item_id) for slot in flash_feed.slots for i in slot.items}
        shown |= {(i.shop_id, i.item_id) for look in outfit_source.get() for piece in look.pieces for i in piece.items}
        return shown

    META_STATUS = {"ok": 200, "bad_link": 400, "limit": 429, "full": 429, "busy": 503, "off": 503, "fail": 502}

    async def _meta_link(request: Request, ip: str) -> JSONResponse:
        """Mã giảm FB/IG ngay trên web (PLAN-214): link KHÔNG hoàn tiền; chống spam trong MetaLinks."""
        headers = {**SECURITY_HEADERS, "Cache-Control": "no-store", "X-Robots-Tag": "noindex"}
        cashbot = telegram_url(settings.cashbot_username)

        def reply(status: int, code: str, **extra) -> JSONResponse:
            return JSONResponse({"ok": code == "ok", "code": code, "bot": start_links.web(cashbot), **extra},
                                status_code=status, headers=headers)
        if request.method != "POST":
            return reply(405, "method")
        # Chỉ trang của mình gọi được (trình duyệt luôn gửi Origin với fetch POST); script ngoài còn bị giới hạn IP.
        if (urlparse(request.headers.get("origin") or "").hostname or "") not in settings.site_hosts:
            return reply(403, "origin")
        if "application/json" not in (request.headers.get("content-type") or ""):
            return reply(415, "bad_link")
        body = await request.body()
        if len(body) > 2048:
            return reply(413, "bad_link")
        try:
            data = json.loads(body)
        except ValueError:
            return reply(400, "bad_link")
        if not isinstance(data, dict) or data.get("hp"):  # ô bẫy: người thật không thấy ô này
            return reply(400, "bad_link")
        result = await run_in_threadpool(meta_links.make, ip, str(data.get("link") or ""), str(data.get("kenh") or ""))
        extra = {"url": result.url, "voucher": result.voucher} if result.status == "ok" else {}
        if result.item_id:
            extra["bot"] = start_links.deal(cashbot, result.shop_id, result.item_id)
        return reply(META_STATUS.get(result.status, 502), result.status, **extra)

    lookup_limiter = RateLimiter(10, 600)

    def _find_order(code: str):
        uri = Path(settings.deals_db_path).resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5)
        try:
            return order_lookup.lookup(conn, code)
        finally:
            conn.close()

    async def _lookup(request: Request, ip: str) -> JSONResponse:
        """Tra cứu đơn bằng mã riêng (PLAN-223). Không ghi mã vào log, không cho lưu đệm."""
        headers = {**SECURITY_HEADERS, "Cache-Control": "no-store", "X-Robots-Tag": "noindex"}
        if (urlparse(request.headers.get("origin") or "").hostname or "") not in settings.site_hosts:
            return JSONResponse({"ok": False}, status_code=403, headers=headers)
        if not lookup_limiter.allow(ip):
            return JSONResponse({"ok": False}, status_code=429, headers=headers)
        body = await request.body()
        try:
            code = json.loads(body).get("code") if len(body) <= 256 else None
        except (ValueError, AttributeError):
            code = None
        if not isinstance(code, str):
            return JSONResponse({"ok": False}, status_code=400, headers=headers)
        try:
            found = await run_in_threadpool(_find_order, code)
        except sqlite3.Error as exc:
            logger.warning("[Site] tra cứu đơn lỗi: %s", type(exc).__name__)
            return JSONResponse({"ok": False}, status_code=503, headers=headers)
        return JSONResponse(lookup_json(found, settings), status_code=200 if found else 404, headers=headers)

    campaign_limiter = RateLimiter(30, 600)

    async def _save_campaign(request: Request, ip: str) -> JSONResponse:
        """Web báo mã nguồn phiên → UTM (PLAN-260), gửi bằng sendBeacon lúc khách bấm sang bot. Không có dữ liệu cá nhân."""
        headers = {**SECURITY_HEADERS, "Cache-Control": "no-store", "X-Robots-Tag": "noindex"}
        if (urlparse(request.headers.get("origin") or "").hostname or "") not in settings.site_hosts:
            return JSONResponse({"ok": False}, status_code=403, headers=headers)
        if not campaign_limiter.allow(ip):
            return JSONResponse({"ok": False}, status_code=429, headers=headers)
        body = await request.body()
        try:
            data = json.loads(body) if len(body) <= 512 else None
        except ValueError:
            data = None
        if not isinstance(data, dict) or not isinstance(data.get("code"), str):
            return JSONResponse({"ok": False}, status_code=400, headers=headers)
        saved = await run_in_threadpool(repo.save_campaign, data["code"], data)
        return JSONResponse({"ok": True, "saved": saved}, headers=headers)

    async def _count_video(request: Request, ip: str) -> JSONResponse:
        """Web báo khách mở trang video (`xem`) hoặc bấm nút mua (`mua`). Chỉ đếm video có thật."""
        headers = {**SECURITY_HEADERS, "Cache-Control": "no-store", "X-Robots-Tag": "noindex"}
        if (urlparse(request.headers.get("origin") or "").hostname or "") not in settings.site_hosts:
            return JSONResponse({"ok": False}, status_code=403, headers=headers)
        if not campaign_limiter.allow(ip):
            return JSONResponse({"ok": False}, status_code=429, headers=headers)
        body = await request.body()
        try:
            data = json.loads(body) if len(body) <= 128 else None
        except ValueError:
            data = None
        if (not isinstance(data, dict) or data.get("viec") not in VIDEO_KINDS or not isinstance(data.get("so"), int)
                or not video_source.get(data["so"])):
            return JSONResponse({"ok": False}, status_code=400, headers=headers)
        await run_in_threadpool(repo.bump_state, video_count_key(data["so"], data["viec"]))
        return JSONResponse({"ok": True}, headers=headers)

    def _trust_page() -> str:
        try:
            trust = read_trust(settings.deals_db_path)
        except (sqlite3.Error, OSError, ValueError) as exc:
            logger.warning("[Site] không đọc được số liệu chi trả: %s", type(exc).__name__)
            trust = None
        return trust_html(settings, proofs.get(), trust, _min_withdraw())

    @app.middleware("http")
    async def _public_site(request: Request, call_next):
        if _request_host(request) not in settings.site_hosts:
            return await call_next(request)
        ip = client_ip(request.headers, request.client.host if request.client else None)
        if not site_limiter.allow(ip):
            response = _site_page("Bạn mở trang nhanh quá, thử lại sau 1 phút nha.", 429, cache=False)
            response.headers["Retry-After"] = "60"
            return response
        path = request.url.path
        if request.method in ("GET", "HEAD"):
            # Một địa chỉ cho mỗi trang: bỏ www và gạch chéo cuối, giữ nguyên tham số (utm…).
            host = _request_host(request)
            bare = host.removeprefix("www.")
            clean = path.rstrip("/") if path.rstrip("/") in PAGES else path
            if (host != bare and bare in settings.site_hosts) or clean != path:
                query = f"?{request.url.query}" if request.url.query else ""
                target = f"https://{bare}{clean}" if host != bare and bare in settings.site_hosts else clean
                return RedirectResponse(target + query, status_code=301)
        if path == "/ma-giam":
            return await _meta_link(request, ip)
        if path == "/":
            # Tham số chuẩn hoá trước khi làm khoá cache: giá trị lạ không tạo thêm bản dựng (chống làm đầy cache).
            cat = request.query_params.get("cat")
            cat = cat if cat in CATEGORIES else ""

            def build_home() -> str:
                # Trang chủ PLAN-207: dải Flash (giá ChoCode, % hoàn) và dải TikTok bán chạy dưới ô dán link.
                flash_feed = flash_source.feed(False) if flash_source else None
                if flash_feed is not None:
                    flash_commission.want(flash_feed)
                    flash_price.want(flash_feed)
                    bridge_price.want(flash_feed)
                deal_feed = deal_source.feed()
                vouchers.want(d.shop_id for d in deal_feed.deals)  # mã shop thật qua cầu nối, đọc nền từng shop
                reviews.want((d.shop_id, d.item_id) for d in deal_feed.deals)  # «Người mua nói gì», đọc nền từng món
                alternatives.want(Want(d.shop_id, d.item_id, d.name, d.price, d.image) for d in deal_feed.deals)
                return deals_html(settings, deal_feed, cat, flash_feed, tiktok=tiktok_source.feed(),
                                  policy=policies.get(), cash_pct=flash_pct,
                                  price_of=flash_quote, proof=proofs.get(),
                                  voucher_of=lambda d: vouchers.best_for(d.shop_id, d.price),
                                  review_of=lambda d: reviews.get(d.item_id),
                                  cheaper_of=lambda d: alternatives.get(d.item_id, d.price, d.name))

            return _site_page(await run_in_threadpool(page_cache.get, f"/?cat={cat}", build_home))
        if path == "/flash-sale":
            flash_feed = await run_in_threadpool(flash_source.feed) if flash_source else FLASH_EMPTY
            slot = request.query_params.get("slot") or ""
            slot = slot if slot in {str(s.start) for s in flash_feed.slots} else ""
            flash_commission.want(flash_feed)
            flash_price.want(flash_feed)
            bridge_price.want(flash_feed)
            page = await run_in_threadpool(page_cache.get, f"/flash-sale?slot={slot}",
                                           lambda: flash_html(settings, flash_feed, slot or None, cash_pct=flash_pct,
                                                              price_of=flash_quote))
            return _site_page(page)
        if path == "/tiktok":
            cat = request.query_params.get("cat")
            cat = cat if cat in CATEGORIES else ""
            feed = tiktok_source.feed()
            return _site_page(await run_in_threadpool(page_cache.get, f"/tiktok?cat={cat}",
                                                      lambda: tiktok_html(settings, feed, cat, policies.get(), _min_withdraw())))
        if path == "/tet":
            # Góc sắm Tết (chủ bot 10/12/2026): trưng bày đồ Tết từ kho Cashbot, không cần đang giảm giá.
            cat = request.query_params.get("cat")
            cat = cat if cat in SEASONAL else ""
            feed = deal_source.feed()
            count = len(outfit_source.get())
            return _site_page(await run_in_threadpool(page_cache.get, f"/tet?cat={cat}",
                                                      lambda: tet_html(settings, feed, cat, min_withdraw=_min_withdraw(),
                                                                       outfit_count=count)))
        if path in ("/tet/mac-gi", "/tet/mac-gi/"):
            looks = await run_in_threadpool(outfit_source.get)
            return _site_page(await run_in_threadpool(page_cache.get, "/tet/mac-gi", lambda: outfits_html(settings, looks)))
        if found := REVIEWS.fullmatch(path):
            # Ô «Xem đánh giá» (chủ bot 10/12/2026): chỉ món đang bày trên web, để người ngoài không dùng web đọc hộ
            # đánh giá món bất kỳ (lượt ChoCode dùng chung với Cashbot).
            shop_id, item_id = int(found.group(1)), int(found.group(2))
            if (shop_id, item_id) not in await run_in_threadpool(_on_site):
                return _site_page("Không có món này.", 404, cache=False)
            ok, review = await run_in_threadpool(reviews.lookup, shop_id, item_id)
            response = _site_page(review_fragment(review, review_link(shop_id, item_id, settings.affiliate_id)),
                                  cache=ok)
            response.headers["X-Robots-Tag"] = "noindex"
            return response
        if found := TIKTOK_BUY.fullmatch(path):
            product_id = found.group(1)
            listed = product_id in {item.product_id for item in tiktok_source.feed().items}
            if not listed and len(product_id) < 10:  # mã món TikTok thật dài 10–25 số
                return _site_page("Không có món này.", 404, cache=False)
            link = await run_in_threadpool(tiktok_links.get, product_id, listed)
            return RedirectResponse(link, status_code=302,
                                    headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})
        if path == "/ma-giam-gia":
            return _site_page(await run_in_threadpool(page_cache.get, path, lambda: voucher_html(settings)))
        if path == "/hoan-tien":
            return _site_page(await run_in_threadpool(page_cache.get, path, lambda: cashback_html(settings, _min_withdraw())))
        if path == "/tin-cay":
            return _site_page(await run_in_threadpool(page_cache.get, path, _trust_page))
        if path == "/nguon" and request.method == "POST":
            return await _save_campaign(request, ip)
        if path == "/video-dem" and request.method == "POST":
            return await _count_video(request, ip)
        if path == "/tra-cuu":
            if request.method == "POST":
                return await _lookup(request, ip)
            return _site_page(await run_in_threadpool(page_cache.get, path, lambda: lookup_html(settings)))
        if path == "/sitemap.xml":
            return Response(sitemap_xml(settings), media_type="application/xml")
        if path == "/robots.txt":
            return Response(robots_txt(settings), media_type="text/plain")
        if path == "/ai-store":  # PLAN-233: danh mục món thật, cùng danh sách khách thấy trong bot
            return _site_page(await run_in_threadpool(
                page_cache.get, path, lambda: ai_store_html(settings, repo.list_products())))
        if path == "/huong-dan":
            guide = (settings.api_public_url or "").rstrip("/") + "/huong-dan"
            return RedirectResponse(guide, status_code=302)
        return _site_page("Không có trang này.", 404, cache=False)

    notifier = StoreBot(settings, repo, telegram, bot_username="", fulfiller=fulfiller, executor=executor)
    # Việc chạy sau khi đã trả lời SePay (gửi Telegram, tự mua): SePay chỉ chờ 30 giây, mỗi tin Telegram ~0,2–0,7s.
    background = executor or ThreadPoolExecutor(max_workers=2, thread_name_prefix="sepay")

    @app.exception_handler(StoreError)
    def _store_error(_: Request, exc: StoreError) -> JSONResponse:
        return JSONResponse(
            status_code=ERROR_STATUS.get(exc.code, 400),
            content={"error": exc.code, "message": msg.error_text(exc), **exc.info},
        )

    @app.exception_handler(HTTPException)
    def _http_error(request: Request, exc: HTTPException) -> JSONResponse:
        path = request.url.path
        if path.startswith("/api/") and not path.startswith("/api/v1"):
            detail = exc.detail if isinstance(exc.detail, str) else "Không được phép."
            return JSONResponse(status_code=exc.status_code, content={"error": True, "message": detail})
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    def current_key(x_api_key: str | None = Header(default=None),
                    authorization: str | None = Header(default=None)) -> ApiKey:
        raw = x_api_key or ""
        if not raw and authorization and authorization.lower().startswith("bearer "):
            raw = authorization[7:].strip()
        key = repo.key_for_raw(raw.strip())
        if key is None:
            raise HTTPException(status_code=401, detail="Khóa API sai hoặc đã bị thu hồi.")
        return key

    def _sell(key: ApiKey, product_id: int, quantity: int, request_id: str | None) -> Order:
        if quantity > settings.max_order_quantity:
            raise StoreError("bad_quantity", max=settings.max_order_quantity)
        ref = f"api:{request_id}" if request_id else None
        status = notifier.shop_status()
        if status.closed and not (ref and repo.has_order_ref(key.user_id, ref)):
            raise StoreError("shop_closed", reopen=status.reopen)
        order = notifier.buy_checked(
            key.user_id, product_id, quantity,
            client_ref=ref, discount_bps=key.discount_bps, source="api", api_key_id=key.id,
        )
        if order.status == "pending" and order.waiting_funds:
            if not order.replayed:
                notifier.on_waiting_funds(order, repo.get_user(key.user_id), None, None)
        elif order.status == "pending":
            replayed = order.replayed
            order, result, newly = notifier.fulfiller.attempt(order.id)
            if replayed and order is not None:
                order = replace(order, replayed=True)
            if newly:
                try:
                    notifier.report_resolved(order, result, None, None)
                except Exception:
                    logger.exception("[Store] báo admin đơn API lỗi")
        elif not order.replayed:
            try:
                notifier.after_sale(order, repo.get_user(key.user_id))
            except Exception:
                logger.exception("[Store] báo admin đơn API lỗi")
        return order

    @app.get("/", response_class=HTMLResponse)
    @app.get("/huong-dan", response_class=HTMLResponse)
    def dealer_guide() -> str:
        return guide_html(settings)

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.get("/api/v1/metrics")
    def cashback_metrics(days: int = 30, format: str = "json", authorization: str | None = Header(default=None)):
        """Số liệu đối soát chỉ đọc cho Muse (PLAN-223): không thông tin cá nhân. Chưa đặt khoá thì coi như không có."""
        if not settings.metrics_token:
            raise HTTPException(404)
        if not hmac.compare_digest((authorization or "").encode(), f"Bearer {settings.metrics_token}".encode()):
            raise HTTPException(401)
        if not 1 <= days <= 365 or format not in ("json", "csv"):
            raise HTTPException(400)
        proof = proofs.get()
        shown = proof and {"users": proof.users, "links": proof.links, "orders": proof.orders, "paid_users": proof.paid_users}
        try:
            data = metrics.report(settings.deals_db_path, days, shown=shown)
        except (sqlite3.Error, OSError) as exc:
            logger.warning("[Metrics] không đọc được số liệu: %s", type(exc).__name__)
            raise HTTPException(503) from exc
        if data["public_mismatch"]:
            logger.warning("[Metrics] số web lệch dữ liệu gốc: %s", data["public_mismatch"])
        headers = {"Cache-Control": "no-store"}
        if format == "csv":
            return Response(metrics.to_csv(data), media_type="text/csv; charset=utf-8", headers=headers)
        return JSONResponse(data, headers=headers)

    @app.get("/api/v1/me")
    def me(key: ApiKey = Depends(current_key)) -> dict:
        user = repo.get_user(key.user_id)
        return {
            "user_id": key.user_id,
            "name": key.user_label,
            "balance": user.balance if user else 0,
            "discount_percent": key.discount_bps / 100,
        }

    # PLAN-234: JSON chỉ đọc cho web Next.js; cùng bộ đệm 60 giây với trang Python, không ghi gì.
    @app.get("/api/site/home")
    async def site_home() -> Response:
        def build() -> str:
            feed = deal_source.feed()
            # Như trang chủ Python: xếp hàng đọc nền mã shop / đánh giá / mẫu giống (đệm cho trang chi tiết deal).
            vouchers.want(d.shop_id for d in feed.deals)
            reviews.want((d.shop_id, d.item_id) for d in feed.deals)
            alternatives.want(Want(d.shop_id, d.item_id, d.name, d.price, d.image) for d in feed.deals)
            return json.dumps(home_json(settings, feed, proofs.get()), ensure_ascii=False)

        return Response(await run_in_threadpool(page_cache.get, "api:/api/site/home", build), media_type="application/json")

    @app.get("/api/site/deal/{item_id}")
    async def site_deal(item_id: int) -> Response:
        def build() -> str:
            feed = deal_source.feed()
            deal = next((d for d in feed.deals if d.item_id == item_id), None)
            data = deal_json(settings, feed, item_id, reviews.get(item_id) if deal else None,
                             vouchers.best_for(deal.shop_id, deal.price) if deal else None,
                             alternatives.get(item_id, deal.price, deal.name) if deal else None)
            return json.dumps(data, ensure_ascii=False)

        body = await run_in_threadpool(page_cache.get, f"api:/api/site/deal/{item_id}", build)
        return Response(body, status_code=404 if body == "null" else 200, media_type="application/json")

    @app.get("/api/site/shop-vouchers")
    def site_shop_vouchers(shop: int, price: int = 0) -> dict:
        """PLAN-240: mã shop cho «dán link tìm voucher». Chỉ đọc bộ đệm; shop chưa có / quá hạn thì xếp lên đầu hàng
        đọc nền (không gọi cầu nối Shopee ngay lúc khách hỏi)."""
        if not 0 < shop < 10**12:
            return {"status": "bad", "vouchers": []}
        price = max(0, min(price, 10**10))
        vouchers.ask(shop)
        now = time.time()
        rows = [v for v in vouchers.get(shop) if v.end > now and v.used < USED_MAX]
        rows.sort(key=lambda v: (-(v.saving(price) if price else 0), v.min_spend))
        return {"status": vouchers.status(shop), "vouchers": [
            {"code": v.code, "percent": v.percent, "value": v.value, "cap": v.cap, "min_spend": v.min_spend,
             "end": v.end, "used": v.used, "saving": v.saving(price) if price else 0} for v in rows[:12]]}

    @app.get("/api/site/flash")
    async def site_flash(slot: str = "", offset: int = 0, limit: int = 48) -> Response:
        feed = await run_in_threadpool(flash_source.feed) if flash_source else FLASH_EMPTY
        slot = slot if slot in {str(s.start) for s in feed.slots} else ""
        offset, limit = max(0, min(offset, 5000)), max(1, min(limit, 96))
        # Như trang /flash-sale Python: xếp hàng tra % hoàn và giá Flash (cầu nối / ChoCode) cho khung.
        flash_commission.want(feed)
        flash_price.want(feed)
        bridge_price.want(feed)
        body = await run_in_threadpool(page_cache.get, f"api:/api/site/flash?{slot}:{offset}:{limit}", lambda: json.dumps(
            flash_json(settings, feed, slot or None, flash_pct, flash_quote, offset, limit), ensure_ascii=False))
        return Response(body, media_type="application/json")

    @app.get("/api/site/tiktok")
    async def site_tiktok() -> Response:
        feed = tiktok_source.feed()
        body = await run_in_threadpool(page_cache.get, "api:/api/site/tiktok", lambda: json.dumps(
            tiktok_json(settings, feed, policies.get()), ensure_ascii=False))
        return Response(body, media_type="application/json")

    @app.get("/api/site/tet")
    async def site_tet() -> Response:
        body = await run_in_threadpool(page_cache.get, "api:/api/site/tet", lambda: json.dumps(
            tet_json(settings, deal_source.feed()), ensure_ascii=False))
        return Response(body, media_type="application/json")

    # PLAN-241: món đánh giá cao của một ngành (mã hoặc slug), cùng kho deal, không gọi thêm nguồn.
    @app.get("/api/site/top")
    async def site_top(cat: str = "") -> Response:
        key = top_category(cat.strip()[:60])
        if key is None:  # trước bộ đệm: tên ngành lạ không tạo thêm khoá đệm
            return Response('{"error":"not_found"}', status_code=404, media_type="application/json")
        body = await run_in_threadpool(page_cache.get, f"api:/api/site/top?{key}", lambda: json.dumps(
            top_json(settings, deal_source.feed(), key), ensure_ascii=False))
        return Response(body, media_type="application/json")

    # PLAN-246: món của một gu (trang «Chọn gu»), bot quét sẵn.
    @app.get("/api/site/gu")
    async def site_gu(gu: str = "") -> Response:
        if gu not in GUS:  # trước bộ đệm: tên lạ không tạo thêm khoá đệm
            return Response('{"error":"not_found"}', status_code=404, media_type="application/json")
        body = await run_in_threadpool(page_cache.get, f"api:/api/site/gu?{gu}", lambda: json.dumps(
            gu_json(settings, deal_source.feed(), gu), ensure_ascii=False))
        return Response(body, media_type="application/json")

    # món trong một video đã đăng.
    @app.get("/api/site/video/{video_id}")
    async def site_video(video_id: int) -> Response:
        raw = await run_in_threadpool(video_source.get, video_id)
        if raw is None:
            return Response('{"error":"not_found"}', status_code=404, media_type="application/json")
        return Response(json.dumps(video_json(raw, policies.get()), ensure_ascii=False), media_type="application/json")

    @app.get("/api/site/info")
    async def site_info() -> Response:
        def build() -> str:
            try:
                trust = read_trust(settings.deals_db_path)
            except (sqlite3.Error, OSError, ValueError) as exc:
                logger.warning("[Site] không đọc được số liệu chi trả: %s", type(exc).__name__)
                trust = None
            return json.dumps(info_json(settings, proofs.get(), trust, _min_withdraw()), ensure_ascii=False)

        return Response(await run_in_threadpool(page_cache.get, "api:/api/site/info", build), media_type="application/json")

    @app.get("/api/site/ai-store")
    async def site_ai_store() -> Response:
        def build() -> str:
            sold = {pid: items for pid, (items, _, _) in repo.sales_by_product(30, exclude=settings.admin_ids).items()}
            return json.dumps(ai_store_json(settings, repo.list_products(), sold), ensure_ascii=False)

        return Response(await run_in_threadpool(page_cache.get, "api:/api/site/ai-store", build),
                        media_type="application/json")

    @app.get("/api/v1/products")
    def products(key: ApiKey = Depends(current_key)) -> dict:
        blocked = repo.blocked_products(key.id)
        return {"products": [
            {
                "id": p.id,
                "name": p.name,
                "description": p.description,
                "price": max(reseller_price(p, key.discount_bps), p.cost or 0),
                "list_price": p.regular_price or p.price,
                "stock": p.stock,
                "max_quantity": min(p.max_quantity or settings.max_order_quantity, settings.max_order_quantity),
            }
            for p in repo.list_products()
            if p.id not in blocked and not p.contact_only and not p.needs
        ]}

    @app.post("/api/v1/orders")
    def create_order(body: OrderRequest, key: ApiKey = Depends(current_key)):
        order = _sell(key, body.product_id, body.quantity, body.request_id)
        if order.status == "pending":
            return JSONResponse(status_code=202, content=_order_json(order))
        if order.status == "failed":
            return JSONResponse(status_code=409, content={
                "error": "fulfillment_failed",
                "message": "Nguồn tạm thiếu hàng, đã hoàn tiền vào số dư. Thử lại sau.",
                **_order_json(order),
            })
        return _order_json(order)

    @app.get("/ping")
    def ping() -> dict:
        return {"ok": True, "ts": int(time.time())}

    @app.get("/api/products")
    def partner_products(key: ApiKey = Depends(current_key)) -> dict:
        blocked = repo.blocked_products(key.id)
        rows = []
        for product in repo.list_products():
            if product.id in blocked or product.contact_only or product.needs:
                continue
            price = max(reseller_price(product, key.discount_bps), product.cost or 0)
            rows.append({
                "id": product.id,
                "name": product.name,
                "price_vnd": price,
                "stock": product.stock,
                "max_quantity": min(product.max_quantity or settings.max_order_quantity, settings.max_order_quantity),
                "description": product.description,
            })
        return {"products": rows}

    @app.get("/api/balance")
    def partner_balance(key: ApiKey = Depends(current_key)) -> dict:
        user = repo.get_user(key.user_id)
        return {"balance_vnd": user.balance if user else 0}

    @app.post("/api/buy")
    async def partner_buy(request: Request, key: ApiKey = Depends(current_key)):
        try:
            payload = await request.json()
        except ValueError:
            return JSONResponse(status_code=400, content={"error": True, "message": "JSON không hợp lệ."})
        if not isinstance(payload, dict):
            return JSONResponse(status_code=400, content={"error": True, "message": "Tham số sai."})
        product_id, quantity, request_id = payload.get("product_id"), payload.get("quantity"), payload.get("request_id")
        if (isinstance(product_id, bool) or not isinstance(product_id, int)
                or isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1):
            return JSONResponse(status_code=400, content={"error": True, "message": "Tham số sai."})
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 64:
            return JSONResponse(status_code=400, content={"error": True, "message": "request_id không hợp lệ."})
        try:
            order = _sell(key, product_id, quantity, request_id.strip())
        except StoreError as exc:
            return _partner_error(exc)
        if order.status == "failed":
            # Hoàn đủ, không có account: không báo partial. Gọi lại cùng request_id vẫn lỗi này, không trừ thêm.
            return JSONResponse(status_code=400, content={
                "error": True, "message": "Nguồn từ chối đơn, tiền đã hoàn vào số dư.",
            })
        body = {"order": _partner_order(order)}
        if order.replayed:
            body["duplicate"] = True
        return JSONResponse(status_code=202 if order.status == "pending" else 200, content=body)

    @app.get("/api/orders")
    def partner_orders(request: Request, key: ApiKey = Depends(current_key)):
        raw_limit = request.query_params.get("limit", "50")
        try:
            limit = int(raw_limit)
        except ValueError:
            limit = 0
        if not 1 <= limit <= 200:
            return JSONResponse(status_code=400, content={"error": True, "message": "limit từ 1 đến 200."})
        return {"orders": [_partner_list_order(order) for order in repo.list_source_orders(key.user_id, "api", limit)]}

    @app.get("/api/v1/orders/{order_id}")
    def get_order(order_id: int, key: ApiKey = Depends(current_key)) -> dict:
        order = repo.get_order(order_id, key.user_id)
        if order is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy đơn.")
        return _order_json(order)

    @app.post("/webhooks/sepay")
    async def sepay(request: Request) -> dict:
        expected = settings.sepay_webhook_key
        given = request.headers.get("authorization") or ""
        if not expected or not hmac.compare_digest(given.encode(), f"Apikey {expected}".encode()):
            raise HTTPException(status_code=401, detail="unauthorized")
        try:
            payload = await request.json()
        except ValueError:
            raise HTTPException(status_code=400, detail="bad json") from None
        # Phần dưới gọi SQLite + Telegram (chặn tới 35 giây/tin): chạy ở luồng riêng để không đứng cả server API.
        return await run_in_threadpool(_credit_transfer, payload)

    def _credit_transfer(payload: dict) -> dict:
        if not isinstance(payload, dict) or payload.get("transferType") != "in":
            return {"success": True}
        content = str(payload.get("content") or payload.get("description") or "")
        amount = _whole_vnd(payload.get("transferAmount"))
        transfer_id = str(payload.get("id") or "").strip()
        over = False
        if transfer_id:
            newly_seen = repo.note_sepay(f"sepay:{transfer_id}")
            count = sepay_quota.used(settings, repo)
            most = sepay_quota.limit(settings, repo)
            over = most is not None and count > most
            if newly_seen and count == most:
                back = sepay_quota.next_cycle(datetime.now(timezone.utc), settings.sepay_reset_day)
                background.submit(notifier.notify_admins, msg.admin_sepay_full(count, f"{back:%d/%m}"))
        if amount is None:
            # Số tiền không đọc được: trước PLAN-261 chỗ này văng lỗi 500 và SePay gửi lại mãi. Không tự cộng.
            logger.warning("[Store] SePay: số tiền không đọc được (%r) — chuyển admin xử lý tay",
                           payload.get("transferAmount"))
            background.submit(notifier.notify_admins,
                              msg.admin_unreadable_transfer(payload.get("transferAmount"), content))
            return {"success": True}
        if not transfer_id:
            # Without SePay's id every such transfer would share "sepay:None" and later ones would be dropped
            # silently as duplicates — never auto-credit; the admin handles it by hand.
            if amount > 0:
                logger.warning("[Store] SePay: giao dịch thiếu id, %s đ — chuyển admin xử lý tay", amount)
                background.submit(notifier.notify_admins, msg.admin_unmatched_transfer(amount, content))
            return {"success": True}
        bank_ref = f"sepay:{transfer_id}"
        if amount <= 0 or repo.bank_ref_seen(bank_ref):
            return {"success": True}
        topup = repo.find_topup_in_text(content)
        if over:  # hết hạn mức kỳ này: chủ bot muốn tự xác nhận, bot chỉ báo và đưa nút
            waiting = topup is not None and topup.amount == amount and (
                topup.status == "pending" or topup.resolved_by in ("user", "expired"))
            background.submit(notifier.notify_admins, msg.admin_sepay_manual(topup, amount, content),
                              keyboard([button("✅ Đã nhận tiền", f"a:tc:{topup.id}")]) if waiting else None)
            return {"success": True}
        newly = False
        if topup is not None and topup.by_name and topup.amount != amount:
            # Mã là tên người, khách khác trùng tên chuyển nhầm nội dung mặc định của ngân hàng cũng khớp: số tiền lệch
            # thì không tự cộng (PLAN-271).
            logger.warning("[Store] SePay: mã nạp #%s khớp tên nhưng lệch tiền — chuyển admin", topup.id)
            background.submit(notifier.notify_admins, msg.admin_name_amount_mismatch(topup, amount, content))
            return {"success": True}
        if topup is not None:
            topup, balance, newly = repo.confirm_topup(topup.id, "sepay", credited=amount, bank_ref=bank_ref)
        if not newly:  # không có mã / mã đã trả / admin đã huỷ → anh xử lý tay
            background.submit(notifier.notify_admins, msg.admin_unmatched_transfer(amount, content))
            return {"success": True}
        # Tiền đã ghi DB: trả lời SePay NGAY, báo khách / tự mua / báo admin chạy sau (trước đây làm xong mới trả lời,
        # đo thật ~6,9 giây). SePay gửi lại cũng không cộng nữa (bank_ref).
        background.submit(_after_credit, topup, balance, amount)
        return {"success": True}

    def _after_credit(topup, balance: int, amount: int) -> None:
        try:
            notifier.on_topup_credited(topup, balance)
        except Exception:
            logger.exception("[Store] SePay: xử lý sau khi cộng nạp #%s lỗi", topup.id)
            notifier.notify_admins(msg.admin_after_credit_failed(topup))
        # Có chuông: đây là tin duy nhất báo admin tiền đã về (tin «Yêu cầu nạp» chỉ được sửa, không kêu).
        notifier.notify_admins(f"💳 SePay: nạp #{topup.id} {topup.code} +{msg.vnd(amount)}")

    return app


def _affipad_sign(settings: Settings):
    """Ký mã giảm FB/IG (PLAN-214); None khi Cashbot chưa bật AffiPad."""
    if not (settings.affipad_api_key and settings.affipad_tool_id):
        return None
    client = AffiPadClient(settings.affipad_api_key, settings.affipad_tool_id)
    return lambda url, preset: client.sign_tracking_only(url, preset=preset, deadline=time.monotonic() + 12)


def _shorten(url: str, sub_id: str) -> str | None:
    """Rút gọn qua cầu nối shopee-mcp như Cashbot; quá 6 giây thì web ký thẳng an_redir."""
    return shorten_shopee_url(url, sub_id=sub_id, timeout=6.0, deadline=time.monotonic() + 6.0)


def _resolve_ids(short_url: str) -> tuple[int, int] | None:
    """Link rút gọn Shopee → (shop, item); chặn SSRF trong resolve_to_product."""
    try:
        found = resolve_to_product(short_url, deadline=time.monotonic() + 8)
    except ResolveError:
        return None
    return found.shop_id, found.item_id


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [StoreAPI] %(levelname)s %(message)s")
    try:
        settings = load_settings(dotenv_path=default_dotenv())
    except ConfigError as exc:
        logger.error("%s", exc)
        raise SystemExit(2) from exc
    repo = StoreRepository(settings.db_path)
    repo.migrate()
    client = FatCatClient(settings.fatcat_api_url, settings.fatcat_api_key) if settings.fatcat_api_key else None
    app = create_app(settings, repo, TelegramApi(settings.bot_token),
                     Fulfiller(repo, client, settings.fatcat_discount_bps, extra_suppliers(settings)), flash=FlashSource(),
                     tiktok=TikTokSource(RioHubSearch(settings.riohub_api_key, settings.riohub_creator)
                                         if settings.riohub_api_key and settings.riohub_creator else None),
                     flash_prices=(FlashPrices(chocode_quote(settings.chocode_api_key))
                                   if settings.chocode_api_key else None),
                     flash_bridge=BridgeFlash(bridge_fetch(settings.flash_bridge_url)) if settings.flash_bridge_url else None,
                     shop_vouchers=(ShopVouchers(bridge_vouchers(settings.flash_bridge_url))
                                    if settings.flash_bridge_url else None),
                     buyer_reviews=BuyerReviews(
                         ([Source("chocode", chocode_reviews(settings.chocode_api_key), CHOCODE_GAP)]
                          if settings.chocode_api_key else [])
                         + ([Source("bridge", bridge_reviews(settings.flash_bridge_url), BRIDGE_GAP)]
                            if settings.flash_bridge_url else [])),
                     cheaper=Cheaper(chocode_cheaper(settings.chocode_api_key) if settings.chocode_api_key else None),
                     videos=VideoSource(),
                     meta=MetaLinks(_affipad_sign(settings), settings.affiliate_id, resolve=_resolve_ids,
                                    shorten=_shorten),
                     buy_links=(TikTokLinks.from_keys(settings.riohub_api_key, settings.riohub_creator)
                                if settings.riohub_api_key and settings.riohub_creator else None),
                     flash_cash=FlashCommission(product_data_quote(settings.addlivetag_api_key, PRODUCT_DATA_URL,
                                                                   settings.product_max_age_hours)
                                                if settings.addlivetag_api_key else None))
    uvicorn.run(app, host=settings.api_host, port=settings.api_port, log_level="info")


if __name__ == "__main__":
    main()

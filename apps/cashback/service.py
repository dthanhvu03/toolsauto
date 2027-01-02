"""Nhận link, kiểm tra Product Data, tạo một sub_id, lưu tracking."""

from __future__ import annotations

import inspect
import json
import logging
import re
import sqlite3
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import lru_cache
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import TYPE_CHECKING

from cashback import admin_tiktok, attribution, chat_ai, flash_remind, order_lookup, start_links
from cashback import similar
from cashback.admin.handlers import tamly
from cashback.admin_policy import AdminPanel
from cashback.affiliate import build_an_redir, build_food_redir, new_sub_id
from cashback.affipad import AffiPadClient, is_meta_signed, pick_tracking_preset
from cashback.alt_shopee_link import HttpAltShopeeLinkClient, NullAltShopeeLinkClient
from cashback.config import Settings
from cashback.native_shopee_quote import NativeProductQuote, NativeQuoteError, NativeShopeeQuoteClient
from cashback.shopee_shortener import shorten_shopee_url
from cashback.customer_desk import CustomerDesk
from cashback import deals, membership, order_notify, payouts, policy_snapshot, referral, shop_voucher, tg_login, tiktok_app, voucher, watchlist
from cashback.pricing import EstimatePolicy, PolicyResolution, cashback_for, estimate_cashback, quote_displayed_vnd
from cashback.db import FOOD_PLATFORM, LinkRow, TrackingRepository, enqueue_event
from cashback.messages import (
    GUIDE_KEYBOARD,
    CLOSED,
    CLOSED_ALERT,
    DIEUKIEN,
    THREADS_WELCOME,
    STALE_BUTTON,
    GENERIC_FAIL,
    GUIDE_PAGE_KEYBOARD,
    HUONGDAN,
    RANK_BUTTON,
    NOT_FOUND,
    SHORT_LINK_UNREADABLE,
    STALE,
    TIKTOK_NO_INFO,
    TIKTOK_NOT_OPEN,
    TIKTOK_NOT_PROMOTABLE,
    TIKTOK_WORKING,
    DEALS_OFF_NOTICE,
    deal_categories_reply,
    with_tiktok,
    TIP,
    TIPS_KEYBOARD,
    WALLET_CLOSED_ALERT,
    BotReply,
    bank_pick_reply,
    bank_prompt_reply,
    entry_notice,
    INVITE_RESULTS,
    hang_message,
    invite_notice,
    invite_page,
    rank_card_line,
    rank_down_notice,
    rank_keep_notice,
    rank_up_notice,
    home_reply,
    how_to_calc,
    food_link_reply,
    invalid_link_reply,
    page_reply,
    rate_limited_reply,
    CHOICE_EXPIRED,
    CHOICE_NOT_YOURS,
    channel_buy_reply,
    channel_choice_reply,
    render_success,
    render_success_v12,
    tip_reply,
    wallet_reply,
    withdraw_confirm_reply,
    withdraw_done_reply,
    withdraw_error_reply,
    source_text,
)
from cashback.price_watch import PriceHistoryClient
from cashback.product_data import ProductDataClient, ProductDataError, RECENT_PRICE_HOURS, old_quote_from_payload, product_ids, quote_from_payload
from cashback.riohub_client import RioHubClient, RioHubError, commission_rate_bps, price_range_vnd, product_title
from cashback.shopee_resolve import ResolveError, from_target, resolve_to_product
from cashback.shopee_url import ShopeeTarget, food_url, is_shopee_food_link, parse_shopee_target
from cashback.tiktok_url import parse_tiktok_target
from cashback.wallet import BANKS, BankAccount, Split, Transition, Wallet, parse_bank_text

logger = logging.getLogger("cashback")

if TYPE_CHECKING:
    from cashback.admin_notify import AdminNotifier


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def _row_get(row, key: str):
    try:
        return row[key]
    except (KeyError, IndexError):
        return None


def _command_name(text: str) -> str | None:
    token = text.split(maxsplit=1)[0] if text else ""
    if not token.startswith("/"):
        return None
    return token.split("@", 1)[0].lower()


def start_source(text: str) -> str | None:
    """Mã nguồn trong link `t.me/<bot>?start=<mã>` (PLAN-153): live, video, bio… — chữ thường, số, gạch dưới."""
    parts = (text or "").split()
    if len(parts) != 2 or _command_name(parts[0]) != "/start":
        return None
    code = parts[1].lower()
    if web_deal_url(text) or flash_remind.parse_start(text) or start_links.LOGIN_RE.fullmatch(code) \
            or code in (start_links.SUPPORT, start_links.LOOKUP):
        return "web"
    return code if re.fullmatch(r"[a-z0-9_]{1,32}", code) else None


def web_deal_url(text: str) -> str | None:
    """PLAN-205: nút món trên chondogiadung.id.vn mở bot đúng món → link sản phẩm như khi khách tự dán.
    Shopee `?start=w_<shop>_<item>` (Đợt 2); TikTok Shop `?start=tt_<product>` (§9, sản phẩm từ RioHub)."""
    parts = (text or "").split()
    if len(parts) != 2 or _command_name(parts[0]) != "/start":
        return None
    if found := start_links.DEAL_RE.fullmatch(parts[1]):
        return f"https://shopee.vn/product/{found.group(1)}/{found.group(2)}"
    if short := start_links.short_url(parts[1]):
        return short  # link rút gọn dán ở ô trang chủ: bot tự mở như khách dán
    found = start_links.TIKTOK_RE.fullmatch(parts[1])
    return f"https://shop.tiktok.com/view/product/{found.group(1)}" if found else None


@lru_cache(maxsize=128)
def _takes_deadline(function) -> bool:
    """Adapt injected legacy fakes explicitly; never catch a real call's TypeError."""
    parameters = inspect.signature(function).parameters
    return "deadline" in parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in parameters.values())


def _with_deadline(method, *args, deadline: float, **kwargs):
    function = getattr(method, "__func__", method)
    if _takes_deadline(function):
        return method(*args, deadline=deadline, **kwargs)
    return method(*args, **kwargs)


def dated_price(quote, source: str) -> str | None:
    """Ngày của giá để ghi cho khách khi đó là giá cũ; giá mới thì None."""
    return quote.last_update.strftime("%d/%m/%Y") if source in {RECENT_PRICE_SOURCE, OLD_PRICE_SOURCE} else None


_NOT_FOUND_CODES = {"not_found"}
# AddLiveTag có lúc không lấy được giá mới nên trả bản cũ kèm cảnh báo («stale»); hỏi lại sau thì có giá thật (01/01/2027).
STALE_RETRY_SEC = (1.5, 3.0)
STALE_RETRY_KEEP_SEC = 8.0  # chừa lại để tạo link và gắn mã
# Chia ngân sách 20 giây: AddLiveTag thường trả trong 1 giây; treo thì bỏ sớm để còn giờ hỏi Shopee.
PRODUCT_DATA_CALL_SEC = 8.0
NATIVE_FALLBACK_SEC = 6.0
# Hai nguồn này là giá cũ: nơi hiện phải ghi ngày của giá (``dated_price``).
RECENT_PRICE_SOURCE = "product_data_recent"
OLD_PRICE_SOURCE = "product_data_old"
NATIVE_FALLBACK_DAILY_MAX = 100  # dùng phiên affiliate của chủ bot nên có trần
# Đơn cũ hơn mức này lần đầu bot thấy thì không báo "có đơn mới" (tránh nhắn dồn đơn cũ).
NEW_ORDER_NOTICE_WINDOW = timedelta(days=7)
# Việc tạo link TikTok chạy ở luồng nền: ghi vào bot_state trước khi chạy, xong (thẻ đã vào hàng đợi) thì xoá.
# Bot tắt giữa chừng thì lúc khởi động làm tiếp. Quá 30 phút thì bỏ: tin «đang tạo» đã dặn khách gửi lại sau 1 phút.
TIKTOK_JOB_PREFIX = "tiktok_job:"
TIKTOK_RESUME_WITHIN = timedelta(minutes=30)


class CashbackService:
    def __init__(
        self,
        settings: Settings,
        repo: TrackingRepository,
        client: ProductDataClient,
        admin_notifier: "AdminNotifier | None" = None,
        riohub: RioHubClient | None = None,
        native_client: NativeShopeeQuoteClient | None = None,
    ):
        self.settings = settings
        self.repo = repo
        self.client = client
        self.native_client = native_client if native_client is not None else (
            NativeShopeeQuoteClient()
            if settings.product_quote_primary == "native" or settings.product_quote_native_fallback else None
        )
        self._native_used = ("", 0)  # (ngày, số lượt hỏi Shopee dự phòng)
        self.admin_notifier = admin_notifier
        # PLAN-085: link TikTok Shop qua RioHub; None khi .env chưa có khoá.
        tiktok_configured = bool(settings.riohub_api_key and settings.riohub_creator_username)
        self.riohub = riohub if riohub is not None else (
            RioHubClient(settings.riohub_api_key, settings.riohub_creator_username) if tiktok_configured else None
        )
        # Tạo link TikTok chạy nền (rà soát P3). Test thay bằng hàm chạy ngay; tiến trình bot đặt after_deferred để đẩy
        # tin vừa vào hàng đợi đi luôn (Telegram: flush_pending, Zalo: dispatcher.flush).
        self._tiktok_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="tiktok-link")
        self.tiktok_runner: Callable[[Callable[[], None]], object] = self._tiktok_pool.submit
        self.after_deferred: Callable[[], object] | None = None
        # 🔎 Mẫu giống rẻ hơn (ChoCode tìm theo ảnh, cùng luật với web): chỉ có khi .env có khoá ChoCode.
        chocode_key = getattr(settings, "chocode_api_key", None)
        self.similar: similar.Finder | None = similar.Finder(similar.chocode_cheaper(chocode_key)) if chocode_key else None
        self.tamly_generate: Callable[[str], tuple] | None = None  # PLAN-170: test thay AI giả; None = AI thật
        self.chat_generate: Callable[[str], tuple] | None = None  # PLAN-172 T2: test thay AI giả; None = 9Router
        self.chat_ai_enabled = False  # chỉ tiến trình bot thật (poller / zalo_bot) bật — test không gọi 9Router thật
        # PLAN-174: ký Meta FB lên an_redir; None khi tắt / thiếu cấu hình. Test gắn client giả.
        self.affipad: AffiPadClient | None = None
        if settings.affipad_fb_voucher_enabled and settings.affipad_api_key and settings.affipad_tool_id:
            self.affipad = AffiPadClient(settings.affipad_api_key, settings.affipad_tool_id)
        # PLAN-177: fallback shopee-link.php — mặc định tắt; test gắn mock. Live chỉ sau Owner Gate A.
        self.alt_shopee_link = (
            HttpAltShopeeLinkClient(settings.api_key, settings.alt_shopee_link_url)
            if settings.alt_shopee_link_fallback
            else NullAltShopeeLinkClient()
        )
        # Báo giảm giá món khách từng xem (price_watch): cùng khoá AddLiveTag với báo giá. Chỉ bot Telegram chạy lượt.
        self.price_history = PriceHistoryClient(settings.api_key)
        self.wallet = Wallet(repo)
        notify_cfg = order_notify.NotifyConfig(
            settings.customer_notifications_enabled, settings.customer_notification_test_ids
        )
        self.desk = CustomerDesk(repo, admin_notifier, terms_required=settings.terms_required, orders_live=notify_cfg)
        # PLAN-079: sự kiện thông báo đơn sinh trong transaction ghi đơn. Mốc kích hoạt = lúc bắt đầu chế độ hiện tại.
        order_notify.sync_activation(repo, notify_cfg, datetime.now(timezone.utc))
        repo.conversion_hooks[:] = [order_notify.make_hook(notify_cfg)]
        policy = self._estimate_policy() if self._v12_ready() else None
        calculator = "V1.2" if policy else "V1.1, chưa bật V1.2"
        self.admin_panel = AdminPanel(
            settings.db_path,
            settings.admin_user_ids,
            settings.cashback_rate_percent,
            calculator_label=calculator,
            membership_on=settings.membership_enabled,
            fee_default_bps=settings.estimate_fee_bps,
            tax_default_bps=settings.estimate_tax_reserve_bps,
            estimate_policy=policy,
            admin_notifier=admin_notifier,
            other_reserve_vnd=settings.estimate_other_reserve_vnd,
            rounding_unit=settings.estimate_rounding_unit,
            customer_notifications_enabled=settings.customer_notifications_enabled,
            customer_notification_test_ids=settings.customer_notification_test_ids,
            auto_sync=settings.auto_sync,
            tiktok_configured=tiktok_configured,
        )
        self._snapshots_on = False
        self._backfill_snapshots()
        self._seed_membership()

    def _seed_membership(self) -> None:
        """PLAN-154: lần đầu bật hạng, khách đã có lên Vàng (giữ 70%). Khách mới sau đó mặc định Đồng."""
        try:
            with self.repo.connect() as conn:
                membership.ensure_schema(conn)
                referral.ensure_schema(conn)
                attribution.ensure_schema(conn)
                order_lookup.ensure_schema(conn)
                if not self.settings.membership_enabled:
                    return
                seeded = membership.seed_existing(conn, datetime.now(timezone.utc))
        except sqlite3.Error:
            logger.exception("[Cashback] xếp hạng khách cũ thất bại")
            return
        if seeded:
            logger.info("[Cashback] hạng thành viên: %s khách cũ lên Vàng", seeded)
        self._promote(datetime.now(timezone.utc))

    def _policy_defaults(self) -> policy_snapshot.PolicyDefaults:
        return policy_snapshot.PolicyDefaults(
            share_bps=self.settings.cashback_rate_percent * 100,
            fee_bps=self.settings.estimate_fee_bps,
            tax_reserve_bps=self.settings.estimate_tax_reserve_bps,
            other_reserve_vnd=self.settings.estimate_other_reserve_vnd,
            rounding_unit=self.settings.estimate_rounding_unit,
        )

    def _backfill_snapshots(self) -> None:
        """Link cũ chưa có snapshot (PLAN-076): ghi một lần lúc khởi động. Lỗi thì lần tính ví dựng tạm, không ghi."""
        try:
            with self.repo.connect() as conn:
                self._snapshots_on = _has_table(conn, "link_policy_snapshots")
                if not self._snapshots_on:
                    return
                counts = policy_snapshot.backfill(conn, self._policy_defaults())
        except sqlite3.Error:
            logger.exception("[Cashback] dựng snapshot chính sách link cũ thất bại")
            return
        if any(counts.values()):
            logger.info("[Cashback] snapshot chính sách link cũ backfilled=%s unresolved=%s", *counts.values())

    def allowed(self, telegram_user_id: int) -> bool:
        if telegram_user_id in self.settings.allowed_telegram_ids:
            return True
        return self.settings.customer_access_enabled

    def handle_update(self, update: dict) -> tuple[int, BotReply] | None:
        callback = update.get("callback_query")
        if isinstance(callback, dict):
            raw_id = update.get("update_id")
            return self._handle_callback(callback, raw_id if isinstance(raw_id, int) else None)
        post = update.get("channel_post") or update.get("edited_channel_post")
        if isinstance(post, dict):
            # Tin AddLiveTag trong kênh báo mã (PLAN-104): không trả lời trong kênh.
            voucher.handle_post(self.repo, post, "edited_channel_post" in update, datetime.now(timezone.utc),
                                self.settings.affiliate_id, self.settings.admin_user_ids)
            return None
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        sender = message.get("from") or {}
        if chat.get("type") != "private" or sender.get("is_bot"):
            return None
        user_id = sender.get("id")
        if not isinstance(user_id, int):
            return None
        text = message.get("text") or ""
        update_id = update.get("update_id")
        if not isinstance(update_id, int):
            return None
        message_id = message.get("message_id")
        reply = self.handle_text(
            user_id,
            sender.get("username"),
            text,
            update_id,
            message_id=message_id if isinstance(message_id, int) else None,
        )
        return user_id, reply

    def _handle_callback(self, callback: dict, update_id: int | None = None) -> tuple[int, BotReply] | None:
        sender = callback.get("from") or {}
        message = callback.get("message") or {}
        chat = message.get("chat") or {}
        user_id = sender.get("id")
        query_id = callback.get("id")
        message_id = message.get("message_id")
        if not isinstance(user_id, int) or not isinstance(query_id, str):
            return None
        data = str(callback.get("data") or "")
        if data.startswith("u:"):
            chat_id = chat.get("id")
            reply = self._customer_callback(
                user_id, data, str(chat.get("type") or ""), chat_id if isinstance(chat_id, int) else None, query_id,
                update_id,
            )
        else:
            reply = self.admin_panel.handle_callback(
                user_id,
                data,
                str(chat.get("type") or ""),
                datetime.now(timezone.utc),
            )
        # Bấm một món trong tin deal: thẻ link là tin mới, không sửa đè danh sách deal (khách còn bấm món khác).
        # 🖼 Tạo ảnh: ảnh và bài viết là tin mới, màn chỉnh mục hiển thị ở lại để tạo tiếp.
        # 🔔 Báo khi giảm giá: màn theo dõi là tin mới, thẻ link ở lại để khách còn bấm mua.
        # 🛡️ Lưu ý: trang lưu ý là tin mới, thẻ link ở lại để khách bấm mua.
        keep = data.startswith(("u:dl:", "u:ch:", watchlist.ADD, shop_voucher.VOUCHER_CALLBACK_PREFIX, similar.CALLBACK,
                                TIP + ":")) \
            or data in ("c:pb:go", TIP)
        return user_id, replace(
            reply,
            callback_query_id=query_id,
            edit_message_id=message_id if isinstance(message_id, int) and not keep else None,
        )

    def _customer_callback(
        self, user_id: int, data: str, chat_type: str, chat_id: int | None = None, query_id: str | None = None,
        update_id: int | None = None,
    ) -> BotReply:
        if chat_type != "private":
            return BotReply("")
        if not self.allowed(user_id):
            return BotReply("", toast=CLOSED_ALERT, show_alert=True)
        if not data.startswith("u:w:bk:"):
            self._set_bank_waiting(user_id, None)
        if data.startswith("u:ch:"):
            self.desk.clear(user_id)
            return self._channel_click(user_id, data, update_id)
        if data.startswith(shop_voucher.VOUCHER_CALLBACK_PREFIX):
            self.desk.clear(user_id)
            return shop_voucher.action(self.repo, user_id, data, getattr(self.settings, "affiliate_id", None))
        if data.startswith(similar.CALLBACK):
            self.desk.clear(user_id)
            return self._similar(user_id, data.removeprefix(similar.CALLBACK))
        if data.startswith("u:pw:"):
            self.desk.clear(user_id)
            return watchlist.action(self.repo, user_id, data, datetime.now(timezone.utc))
        watchlist.clear_waiting(self.repo, user_id)
        if data.startswith(tg_login.CALLBACK):
            with self.repo.connect() as conn:
                return tg_login.decide(conn, data, user_id, datetime.now(timezone.utc))
        if data.startswith("u:vc:"):
            self.desk.clear(user_id)
            return voucher.action(self.repo, user_id, data, datetime.now(timezone.utc))
        desk = self.desk.callback(user_id, chat_id, data, datetime.now(timezone.utc))
        if desk is not None:
            return desk
        self.desk.clear(user_id)
        if data == TIP or data.startswith(TIP + ":"):
            return tip_reply(data)
        if data.startswith(("u:dc:", "u:dl:", deals.FEED)):
            return self._deal_action(user_id, data)
        if data.startswith(flash_remind.CANCEL):
            return flash_remind.cancel(self.repo, user_id, data)
        if data.startswith("u:w:"):
            return self._wallet_action(user_id, data.removeprefix("u:w:"), query_id)
        page = self._page(data.removeprefix("u:p:"), user_id) if data.startswith("u:p:") else None
        if page is None:
            return BotReply("", toast=STALE_BUTTON)
        return page

    def tiktok_open(self) -> bool:
        """TikTok Shop đã mở cho mọi khách (🎵 chế độ «all») và có khoá RioHub: trang chung nhắc cả hai sàn."""
        return self.riohub is not None and admin_tiktok.current_mode(self.repo) == "all"

    def _deal_action(self, user_id: int, data: str) -> BotReply:
        """Deal hời (deals.py): chọn danh mục; bấm một món thì tạo link như khi khách tự dán link."""
        labels = {key: label for key, (label, _keywords) in deals.CATEGORIES.items()}
        if data == deals.FEED or data.startswith(deals.FEED + ":"):
            now = datetime.now(timezone.utc)
            only = data.removeprefix(deals.FEED + ":") if data != deals.FEED else None
            text, keyboard = deals.feed_for(self.repo, user_id, only, now)
            return BotReply(text, inline_keyboard=tuple(tuple((b["text"], b.get("url") or b.get("callback_data", "")) for b in row)
                                                        for row in keyboard))
        if data == "u:dc:home":
            return deal_categories_reply(labels, deals.user_categories(self.repo, user_id))
        if data == "u:dc:off":
            # Khách được gửi theo gu bot đoán bấm «Không nhận deal»: lưu lựa chọn rỗng, không gửi nữa.
            self.repo.set_state(f"{deals.CATS_PREFIX}{user_id}", "")
            return deal_categories_reply(labels, [], DEALS_OFF_NOTICE)
        if data.startswith("u:dc:t:") and data.removeprefix("u:dc:t:") in labels:
            selected, notice = deals.toggle_category(self.repo, user_id, data.removeprefix("u:dc:t:"))
            return deal_categories_reply(labels, selected, notice)
        parts = data.split(":")
        if len(parts) == 4 and parts[1] == "dl" and parts[2].isdigit() and parts[3].isdigit():
            return self.handle_text(user_id, None, f"https://shopee.vn/product/{parts[2]}/{parts[3]}")
        return BotReply("", toast=STALE_BUTTON)

    def _page(self, name: str, user_id: int | None = None) -> BotReply | None:
        """Trang thông tin dùng chung cho lệnh gõ tay và nút u:p:*."""
        page = self._page_body(name, user_id)
        if page is not None and name in ("home", "guide", "calc", "tips") and self.tiktok_open():
            return replace(page, text=with_tiktok(page.text))
        return page

    def _page_body(self, name: str, user_id: int | None = None) -> BotReply | None:
        wallet = self.wallet.settings()
        if name == "home":
            return home_reply(show_rank=self.settings.membership_enabled, show_wallet=True, show_deals=deals.enabled(self.repo),
                              wallet_open=wallet.enabled, show_voucher=voucher.ready(self.repo),
                              show_invite=self.settings.referral_enabled)
        if name == "guide":
            return BotReply(HUONGDAN, inline_keyboard=GUIDE_PAGE_KEYBOARD)
        if name == "rules":
            return self.desk.rules_page(user_id, datetime.now(timezone.utc))
        if name == "tips":
            return BotReply(DIEUKIEN, inline_keyboard=TIPS_KEYBOARD)
        if name == "support" and user_id is not None:
            return self.desk.support_page(user_id)
        if name == "orders" and user_id is not None:
            return self.desk.orders_page(user_id)
        if name == "notify" and user_id is not None:
            return self.desk.notify_page(user_id)
        if name == "calc":
            if wallet.enabled:
                return page_reply(how_to_calc(self._v12_ready(), wallet.hold_days, wallet.min_withdraw_vnd))
            return page_reply(how_to_calc(self._v12_ready()))
        if name == "rank":
            if self.settings.membership_enabled and user_id is not None:
                with self.repo.connect() as conn:
                    now = datetime.now(timezone.utc)
                    return page_reply(hang_message(membership.progress(conn, user_id, now), membership.thresholds(conn)))
            return page_reply(hang_message())
        if name == "wallet" and user_id is not None:
            page = self._wallet_page(user_id)
            if self.settings.membership_enabled and page.inline_keyboard:
                # 🏅 Hạng thành viên chuyển từ trang chủ vào Ví (trang chủ gọn 2026-11-13), đặt trên nút ◀️ Trang chủ.
                rows = page.inline_keyboard
                page = replace(page, inline_keyboard=(*rows[:-1], (RANK_BUTTON,), rows[-1]))
            return page
        if name == "invite" and user_id is not None and self.settings.referral_enabled:
            with self.repo.connect() as conn:
                stats = referral.stats(conn, user_id, datetime.now(timezone.utc))
            return page_reply(invite_page(stats, self.settings.bot_username, referral.SHARE_BPS // 100,
                                          referral.TERM.days // 30))
        return None

    # --- Ví (PLAN-066) -------------------------------------------------------

    def _wallet_page(self, user_id: int, notice: str = "") -> BotReply:
        settings = self.wallet.settings()
        with self.repo.connect() as conn:
            limits = payouts.active_limits(conn)
        if not settings.enabled:
            # Ví xem trước: chưa mở rút thì vẫn cho khách xem tiền hoàn đang chờ (chủ bot duyệt 2026-10-28).
            # Vẫn hiện hạn mức: điều khoản V3 dẫn khách sang 👛 Ví để xem mức đang áp dụng.
            return wallet_reply(settings, self.wallet.balance(user_id), self.wallet.entries(user_id), None, None,
                                notice=notice, limits=limits, preview=True)
        return wallet_reply(
            settings,
            self.wallet.balance(user_id),
            self.wallet.entries(user_id),
            self.wallet.bank(user_id),
            self.wallet.open_request(user_id),
            notice=notice,
            limits=limits,
            request_vnd=self.wallet.request_amount(user_id, datetime.now(timezone.utc)),
        )

    def _wallet_action(self, user_id: int, action: str, query_id: str | None = None) -> BotReply:
        if not self.wallet.settings().enabled:
            return BotReply("", toast=WALLET_CLOSED_ALERT, show_alert=True)
        if action == "bank":
            return bank_pick_reply(BANKS)
        if action.startswith("bk:"):
            code = action.removeprefix("bk:")
            if code not in BANKS:
                return bank_pick_reply(BANKS, notice="Ngân hàng này chưa hỗ trợ.")
            self._set_bank_waiting(user_id, code)
            return bank_prompt_reply(BANKS[code][1])
        if action == "out":
            bank = self.wallet.bank(user_id)
            balance = self.wallet.balance(user_id).withdrawable_vnd
            if bank is None:
                return withdraw_error_reply("no_bank")
            if self.wallet.open_request(user_id) is not None:
                return withdraw_error_reply("pending_exists")
            minimum = self.wallet.settings().min_withdraw_vnd
            if balance < minimum or balance <= 0:
                return withdraw_error_reply("below_min")
            # B6: số dư lớn hơn hạn mức thì rút phần được phép, phần còn lại rút lần sau.
            now = datetime.now(timezone.utc)
            amount = self.wallet.request_amount(user_id, now)
            if amount < minimum:
                with self.repo.connect() as conn:
                    return withdraw_error_reply(payouts.check_limits(conn, user_id, minimum, now) or "over_daily_limit")
            return withdraw_confirm_reply(amount, bank, balance)
        if action == "out:ok":
            # Telegram gửi lại cùng callback: cùng khoá, không tạo yêu cầu thứ hai (PLAN-078).
            key = None if query_id is None else f"cb:{user_id}:{query_id}"
            payout, code = self.withdraw(user_id, key)
            return withdraw_error_reply(code) if payout is None else withdraw_done_reply(payout)
        return BotReply("", toast=STALE_BUTTON)

    def withdraw(self, user_id: int, key: str | None, amount: int | None = None):
        """Tạo yêu cầu rút rồi báo admin. Dùng chung cho nút trong bot và trang Rút tiền trên web.
        Trả như `Wallet.request_payout`; gửi lại cùng khoá thì trả yêu cầu cũ, không báo admin lần hai."""
        payout, code = self.wallet.request_payout(user_id, datetime.now(timezone.utc), amount, idempotency_key=key)
        if payout is not None and code != "duplicate" and self.admin_notifier:
            user = self.repo.get_user(user_id)
            self.admin_notifier.notify_payout_request(payout, None if user is None else user["username"])
        return payout, code

    def _bank_waiting(self, user_id: int) -> str | None:
        """Mã ngân hàng khách đã bấm chọn và bot đang chờ số tài khoản; None: không chờ."""
        value = self.repo.get_state(f"wallet_bank_waiting:{user_id}")
        return value if value in BANKS else None

    def _set_bank_waiting(self, user_id: int, bank_code: str | None) -> None:
        key = f"wallet_bank_waiting:{user_id}"
        if bank_code is not None:
            self.repo.set_state(key, bank_code)
        elif self.repo.get_state(key) not in (None, "0"):
            self.repo.set_state(key, "0")

    def _consume_bank(self, user_id: int, bank_code: str, text: str, now: datetime) -> BotReply:
        parsed = parse_bank_text(text, bank_code)
        if not isinstance(parsed, BankAccount):
            return bank_prompt_reply(BANKS[bank_code][1], parsed)
        self.wallet.save_bank(user_id, parsed, now)
        self._set_bank_waiting(user_id, None)
        return self._wallet_page(user_id, notice=f"✅ Đã lưu tài khoản {parsed.masked} · {parsed.account_name}.")

    def refresh_wallet(self, now: datetime | None = None) -> None:
        """Gọi sau mỗi lần đồng bộ Shopee: cập nhật sổ, ví bật thì báo khách đơn đổi trạng thái."""
        moment = now or datetime.now(timezone.utc)
        settings = self.wallet.settings()
        recent = (moment - NEW_ORDER_NOTICE_WINDOW).strftime("%Y-%m-%dT%H:%M:%SZ")

        def announce(conn, item) -> None:
            # Cùng giao dịch với dòng sổ (PLAN-261): trước đây tin xếp hàng SAU khi sổ đã commit, tiến trình dừng
            # giữa hai bước thì khách không bao giờ được báo (lượt sau không còn thấy đổi trạng thái).
            if (item.previous == "available" and item.status == "cancelled" or item.status == "clawback") \
                    and self.admin_notifier:
                self.admin_notifier.notify_wallet_clawback(item, conn=conn)
            if not settings.enabled:
                return
            if item.previous is None and (item.status == "cancelled" or (item.purchase_time or "") < recent):
                return
            if item.cashback_vnd <= 0 and item.status != "cancelled":
                return
            # PLAN-172 T5: tiền vừa vào ví → nút lấy link mời (trước chỉ có dòng chữ /moiban → 0 lượt gắn mã).
            invite_markup = None
            if item.status == "available" and self.settings.referral_enabled:
                invite_markup = json.dumps(
                    {"inline_keyboard": [[{"text": "🤝 Lấy link mời bạn", "callback_data": "u:p:invite"}]]},
                    ensure_ascii=False,
                )
            self.repo.enqueue_admin_event(
                event_key=f"wallet:{item.conversion_id}:{item.status}",
                event_type="WALLET_ENTRY",
                chat_id=item.telegram_user_id,
                message_html=source_text(entry_notice(
                    item.status, item.item_name, item.cashback_vnd, item.available_at, settings.hold_days,
                    item.estimated_vnd,
                    invite_pct=referral.SHARE_BPS // 100 if self.settings.referral_enabled else None,
                ), item.conversion_id),
                reply_markup_json=invite_markup,
                conn=conn,
            )

        try:
            self.wallet.refresh(moment, self._real_cashback, announce)
        except Exception as exc:
            # Cả lượt hỏng: sổ của mọi khách đứng lại. Trước PLAN-261 chỗ gọi chỉ ghi log nên không ai biết.
            self._alert_refresh_failure(moment, [], f"{type(exc).__name__}: {exc}"[:200])
            raise
        if self.wallet.refresh_failures:
            self._alert_refresh_failure(moment, self.wallet.refresh_failures, None)
        self._referral_sync(moment)
        self._promote(moment)

    def _alert_refresh_failure(self, moment: datetime, skipped: list[tuple[str, str]], fatal: str | None) -> None:
        if not self.admin_notifier:
            return
        try:
            self.admin_notifier.notify_wallet_refresh_failed(moment.strftime("%Y-%m-%d"), skipped, fatal)
        except Exception:
            logger.exception("[Cashback] không báo được admin lỗi cập nhật sổ")

    def _referral_sync(self, moment: datetime) -> None:
        """PLAN-155: dòng thưởng mời bạn theo đơn của người được mời; báo người mời, báo admin khoản bị trừ."""
        if not self.settings.referral_enabled:
            return
        try:
            with self.repo.connect() as conn:
                blocked = referral.block_same_bank(conn, moment)
                notices = referral.sync(conn, moment)
                for item in notices:
                    enqueue_event(conn, event_key=f"ref:{item.kind}:{item.conversion_id}:{item.reward_vnd}",
                                  event_type="REFERRAL", chat_id=item.user_id,
                                  message_html=invite_notice(item.kind, item.reward_vnd),
                                  audience="customer", category="wallet")
                # Thưởng đang giữ cho yêu cầu rút mà vừa bị huỷ / trừ: chuyển cần kiểm tra ngay trong lượt này.
                payouts.flag_cancelled_reservations(conn, moment)
        except sqlite3.Error:
            logger.exception("[Cashback] cập nhật thưởng mời bạn thất bại")
            return
        for invitee, referrer in blocked:
            logger.warning("[Cashback] mời bạn: khoá lượt mời %s ← %s (trùng tài khoản ngân hàng)", invitee, referrer)
            if self.settings.admin_chat_id is not None:
                self.repo.enqueue_admin_event(
                    event_key=f"ref:block:{invitee}", event_type="REFERRAL_BLOCK", chat_id=self.settings.admin_chat_id,
                    message_html=f"⚠️ <b>Mời bạn: khoá lượt mời</b>\n\nNgười mời <code>{referrer}</code> và người được mời "
                                 f"<code>{invitee}</code> từng khai cùng tài khoản ngân hàng. Mọi thưởng của lượt "
                                 "mời này đã huỷ.")
        for item in notices:
            if self.admin_notifier and (item.kind == "clawback" or (item.kind == "cancelled"
                                                                     and item.previous == "available")):
                self.admin_notifier.notify_wallet_clawback(Transition(
                    item.conversion_id, item.user_id, item.previous, "clawback" if item.kind == "clawback" else "cancelled",
                    referral.ITEM_NAME, -item.reward_vnd, None, None))

    def accept_invite(self, user_id: int, code: str, now: datetime) -> str:
        """Gắn mã mời cho khách mới (bot và web). Gắn được thì báo người mời. Trả kết quả của `referral.attach`."""
        with self.repo.connect() as conn:
            result = referral.attach(conn, user_id, code, now)
            referrer = referral.referrer_of(conn, user_id) if result == "ok" else None
            if referrer is not None:
                enqueue_event(conn, event_key=f"ref:join:{user_id}", event_type="REFERRAL", chat_id=referrer,
                              message_html="🤝 Có thêm một người bạn dùng mã mời của bạn. Bạn sẽ được thưởng khi "
                                           "họ mua qua bot. Xem ở 🤝 Mời bạn.",
                              audience="customer", category="wallet")
        return result

    def _invite_code(self, user_id: int, code: str, text: str, now: datetime) -> BotReply:
        """Khách gửi mã mời (`/start ref_MÃ` hoặc `ref MÃ`)."""
        notice = INVITE_RESULTS[self.accept_invite(user_id, code, now)]
        if _command_name(text) == "/start":
            home = self._page("home", user_id)
            return replace(home, text=f"{notice}\n\n{home.text}")
        return BotReply(notice)

    def _record_touch(self, user_id: int, code: str) -> None:
        """Ghi nguồn lần đầu / lần cuối. Lỗi ghi nguồn không được làm hỏng tin của khách."""
        try:
            with self.repo.connect() as conn:
                attribution.record(conn, user_id, code, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        except sqlite3.Error:
            logger.exception("[Cashback] ghi nguồn khách thất bại")

    def _promote(self, moment: datetime) -> None:
        """PLAN-154: xét tháng, lên hạng, nhắc giữ hạng (lúc khởi động và sau mỗi lần cập nhật ví); báo khách."""
        if not self.settings.membership_enabled:
            return
        day = moment.astimezone(membership.ICT).strftime("%Y-%m-%d")
        try:
            with self.repo.connect() as conn:
                changes = membership.tick(conn, moment)
                for item in changes:
                    if item.kind == "up":
                        text = rank_up_notice(item.to_code)
                    elif item.kind == "down":
                        text = rank_down_notice(item.to_code)
                    else:
                        text = rank_keep_notice(item.to_code, item.need_orders, item.need_vnd)
                    enqueue_event(conn, event_key=f"rank:{item.kind}:{item.user_id}:{item.to_code}:{day}",
                                  event_type=membership.EVENT_TYPE, chat_id=item.user_id, message_html=text,
                                  audience="customer", category="wallet")
                    logger.info("[Cashback] hạng khách %s: %s %s → %s", item.user_id, item.kind, item.from_code,
                                item.to_code)
        except sqlite3.Error:
            logger.exception("[Cashback] xét hạng thất bại")

    def _real_cashback(self, commission_vnd: int, row) -> Split:
        """Tiền hoàn cho hoa hồng thật, theo snapshot chính sách của link (PLAN-076, ADR-053).

        Không đọc lại chính sách theo giờ hay theo .env hiện tại. Link không dựng lại được snapshot
        (unresolved) giữ cách tính trước PLAN-076 và hiện ở màn Lịch sử để admin xem.
        """
        link_id = _row_get(row, "matched_link_id")
        found = None
        if link_id is not None and self._snapshots_on:
            with self.repo.connect() as conn:
                found = policy_snapshot.for_link(conn, int(link_id), self._policy_defaults())
        if found is None or found.policy is None:
            return self._legacy_cashback(commission_vnd, row)
        quote = cashback_for(commission_vnd, found.policy)
        return Split(
            quote.cashback_vnd,
            found.label,
            quote.fee_reserve_vnd,
            quote.tax_reserve_vnd + quote.other_reserve_vnd,
        )

    def _legacy_cashback(self, commission_vnd: int, row) -> Split:
        """Cách tính trước PLAN-076, chỉ cho link không có snapshot dùng được."""
        created = datetime.strptime(row["link_created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        reserve = self.admin_panel.active_reserve(created)
        policy = replace(
            self._estimate_policy(),
            service_fee_bps=reserve.fee_bps,
            tax_risk_reserve_bps=reserve.tax_reserve_bps,
        )
        if row["estimate_policy"]:
            policy = replace(policy, cashback_share_bps=self.admin_panel.active_share(created).share_bps)
            result = estimate_cashback(commission_vnd, policy, reliable=True)
            return Split(
                result.estimated_cashback_vnd,
                str(row["estimate_policy"]),
                result.fee_reserve_vnd,
                result.tax_risk_reserve_vnd + result.other_reserve_vnd,
            )
        rate = row["cashback_rate_percent"] or self.settings.cashback_rate_percent
        costs = estimate_cashback(commission_vnd, policy, reliable=True)
        return Split(
            quote_displayed_vnd(commission_vnd, int(rate)),
            f"v1.1:{rate}",
            costs.fee_reserve_vnd,
            costs.tax_risk_reserve_vnd,
        )

    def handle_text(
        self,
        telegram_user_id: int,
        username: str | None,
        text: str,
        update_id: int | None = None,
        now: datetime | None = None,
        message_id: int | None = None,
        admin_ok: bool = True,
    ) -> BotReply:
        """``admin_ok=False`` (kênh web, PLAN-261): không mở trang admin và không coi chữ gõ là lệnh admin, kể cả
        khi người gõ là admin — phiên web là mã giữ 30 ngày trong trình duyệt, yếu hơn phiên Telegram."""
        text, campaign = attribution.split_start(text)  # phần `__<nguồn>_<chiến dịch>` web nối vào mã (PLAN-223)
        is_new = self.repo.upsert_user(telegram_user_id, username if isinstance(username, str) else None)
        touch = campaign or start_source(text)
        source = touch if is_new else None
        if touch:
            self._record_touch(telegram_user_id, touch)
        if source:
            self.repo.set_state(f"src:{telegram_user_id}", source)
        if is_new and self.admin_notifier:
            self.admin_notifier.notify_new_user(
                telegram_user_id, username if isinstance(username, str) else None, source=source)
        if update_id is not None:
            previous = self.repo.get_by_update_id(update_id)
            if previous is not None:
                if previous.reject_reason == "food_link":
                    return self._food_reply(text, previous.sub_id)
                return self._render_existing(previous)

        stripped = (text or "").strip()
        command = _command_name(stripped)
        moment = now or datetime.now(timezone.utc)
        if command == "/admin" and admin_ok:
            return self.admin_panel.menu(telegram_user_id, moment)
        if admin_ok and self.admin_panel.is_admin(telegram_user_id):
            if (ask := tamly.TAMLY_COMMAND.fullmatch(stripped)) is not None:
                return self._tamly(telegram_user_id, (ask.group(1) or "").strip(), moment)
            consumed = self.admin_panel.consume_text(telegram_user_id, stripped, moment, message_id=message_id)
            if consumed is not None:
                return consumed

        if not self.allowed(telegram_user_id):
            return BotReply(CLOSED)

        code = referral.parse(stripped) if self.settings.referral_enabled else None
        if code is not None:
            return self._invite_code(telegram_user_id, code, stripped, moment)
        pages = {
            "/huongdan": "guide", "/dieukien": "rules", "/cachtinh": "calc", "/hang": "rank", "/vi": "wallet",
            "/hotro": "support", "/donhang": "orders", "/thongbao": "notify",
        }
        if self.settings.referral_enabled:
            pages["/moiban"] = "invite"
        if command:
            self._set_bank_waiting(telegram_user_id, None)
            self.desk.clear(telegram_user_id)
            watchlist.clear_waiting(self.repo, telegram_user_id)
        if command in pages:
            return self._page(pages[command], telegram_user_id)
        if command == "/tracuu" or (command == "/start" and stripped.endswith(f" {start_links.LOOKUP}")):
            return self.desk.lookup_page(telegram_user_id, moment)
        if command == "/start" and stripped.endswith(f" {start_links.SUPPORT}"):
            return self._page("support", telegram_user_id)
        if command == "/deal" and deals.enabled(self.repo):
            return self._deal_action(telegram_user_id, deals.FEED)
        if command == "/theodoi" and watchlist.enabled(self.repo):
            return watchlist.action(self.repo, telegram_user_id, watchlist.LIST, moment)
        if command == "/magiam" and voucher.ready(self.repo):
            return voucher.list_reply(self.repo, telegram_user_id, moment)
        if command == "/start" and admin_ok and telegram_user_id > 0 \
                and (login := start_links.LOGIN_RE.fullmatch(stripped.split()[-1])):
            with self.repo.connect() as conn:  # chỉ app Telegram thật mới duyệt được, không phải phiên web
                return tg_login.open_request(conn, login.group(1), telegram_user_id, moment)
        if command == "/start" and (flash := flash_remind.parse_start(stripped)):
            # 🔔 Nhắc tôi trên trang Flash Sale: hẹn nhắc rồi trả thẻ link của món như khi khách tự dán link.
            slot, shop, item = flash
            notice = flash_remind.add(self.repo, telegram_user_id, slot, shop, item, moment)
            card = self.handle_text(telegram_user_id, username, f"https://shopee.vn/product/{shop}/{item}",
                                    update_id=update_id, now=now, message_id=message_id)
            keyboard = tuple(card.inline_keyboard or ()) + flash_remind.cancel_keyboard(slot, item)
            return replace(card, text=f"{notice}\n\n{card.text}", inline_keyboard=keyboard)
        if command == "/start" and (product_url := web_deal_url(stripped)):
            # Bấm món trên web: tạo link như khi khách tự dán link (cùng đường với nút u:dl: của tin deal).
            return self.handle_text(telegram_user_id, username, product_url, update_id=update_id, now=now,
                                    message_id=message_id)
        if command == "/start" and source and source.startswith("threads_"):
            home = self._page("home")
            return replace(home, text=f"{THREADS_WELCOME}\n\n{home.text}")
        if command:
            return self._page("home")
        tiktok_url = parse_tiktok_target(stripped)
        is_link = parse_shopee_target(stripped) is not None or tiktok_url is not None
        # Đang chờ gõ giờ kiểm giá (PLAN-103): tin không phải link là giờ; dán link thì bỏ chờ, tạo link như thường.
        watch_id = None if is_link else watchlist.waiting(self.repo, telegram_user_id, moment)
        if watch_id is not None:
            return watchlist.consume_times(self.repo, telegram_user_id, watch_id, stripped, moment)
        if is_link:
            watchlist.clear_waiting(self.repo, telegram_user_id)
        only_link = is_link and len(stripped.split()) == 1
        if not only_link:
            # Đang chờ nội dung yêu cầu hỗ trợ: mọi tin (kể cả kèm link) là nội dung ticket.
            desk = self.desk.consume_text(telegram_user_id, username, stripped, now or datetime.now(timezone.utc), update_id)
            if desk is not None:
                return desk
        else:
            self.desk.clear(telegram_user_id)
        waiting_bank = self._bank_waiting(telegram_user_id)
        if waiting_bank and is_link:
            # Đang khai ngân hàng mà dán link sản phẩm: khách muốn mua, bỏ chờ và tạo link như thường.
            self._set_bank_waiting(telegram_user_id, None)
        elif waiting_bank and self.wallet.settings().enabled:
            return self._consume_bank(telegram_user_id, waiting_bank, stripped, now or datetime.now(timezone.utc))
        target = parse_shopee_target(stripped)
        moment = now or datetime.now(timezone.utc)
        # Chỉ link mới tính suất: tin chat (ok, cảm ơn…) không làm khách bị khoá «gửi nhiều link» (rà Zalo 2026-10-28).
        if is_link and not self._within_rate_limit(telegram_user_id, moment):
            return rate_limited_reply(self.settings.user_cooldown_sec)
        if target is None and tiktok_url is not None:
            return self._tiktok_link(update_id, telegram_user_id, tiktok_url, moment)
        if target is None:
            # Tin không phải link sản phẩm: không lưu nội dung (PLAN-077, dữ liệu tối thiểu), chỉ lưu độ dài.
            if is_shopee_food_link(stripped):
                return self._food_link(update_id, telegram_user_id, stripped)
            self._reject(update_id, telegram_user_id, f"[không phải link · {len(stripped)} ký tự]", "invalid_link")
            if self._chat_ai_ready(telegram_user_id, stripped, moment):
                return self._chat_ai(update_id, telegram_user_id, stripped, moment)
            return self._invalid_link(stripped)
        gate = self.desk.terms_gate(telegram_user_id, moment)
        if gate is not None:
            return gate
        deadline = time.monotonic() + float(self.settings.product_quote_deadline_sec)
        payload = None
        quote_target = target
        state: dict = {}
        try:
            quote, quote_target, quote_source = self.quote_link(target, moment, deadline, state, allow_old=True)
        except ProductDataError as exc:
            payload, quote_target = state.get("payload"), state.get("target", target)
            # Ghi kèm câu AddLiveTag trả (status / message) để lần sau biết vì sao lỗi.
            said = {k: str(payload.get(k))[:160] for k in ("status", "message", "error", "warning") if k in payload} \
                if isinstance(payload, dict) else {}
            logger.info("[Cashback] product data rejected code=%s item=%s short=%s api=%s",
                        exc.code, target.item_id, target.short_url, said)
            # PLAN-177: Product Data chết → vẫn tạo link unquoted (không bịa số).
            if self.settings.product_quote_allow_degraded and not exc.code.startswith("resolve_"):
                degraded = self._degraded_unquoted_link(
                    update_id, telegram_user_id, quote_target, moment, deadline, reason=exc.code,
                )
                if degraded is not None:
                    if (self.admin_notifier
                            and not self._rejected_recently(telegram_user_id, target.original_url, exc.code, moment)
                            and exc.code in {"timeout", "transport", "http_error", "invalid_json", "api_status"}):
                        self.admin_notifier.notify_request_failed(
                            error_type=f"product_data_{exc.code}",
                            update_id=update_id,
                            telegram_user_id=telegram_user_id,
                            status="REQUEST_FAILED",
                        )
                    return degraded
            repeat = self._rejected_recently(telegram_user_id, target.original_url, exc.code, moment)
            self._reject(update_id, telegram_user_id, target.original_url, exc.code)
            # Khách gửi lại đúng link vừa lỗi: không báo admin lần nữa.
            if (self.admin_notifier and not repeat
                    and exc.code in {"timeout", "transport", "http_error", "invalid_json", "api_status"}):
                self.admin_notifier.notify_request_failed(
                    error_type=f"product_data_{exc.code}",
                    update_id=update_id,
                    telegram_user_id=telegram_user_id,
                    status="REQUEST_FAILED",
                )
            if exc.code in _NOT_FOUND_CODES:
                return BotReply(NOT_FOUND)
            if exc.code == "api_status" and target.short_url:
                return BotReply(SHORT_LINK_UNREADABLE)
            return BotReply(STALE)

        resolution = self._resolve_or_reject(update_id, telegram_user_id, target.original_url, moment)
        if resolution is None:
            return BotReply(GENERIC_FAIL)
        # Báo theo hoa hồng chắc chắn. Link mua tạo khi khách bấm mã FB hoặc IG, không ký ở bước này.
        priced = cashback_for(quote.sure_commission_vnd, resolution)
        cashback = priced.cashback_vnd
        v12 = resolution.pricing_version == "v1.2"
        # Phần hoa hồng chưa chắc (vượt mức bot tính) → «có thể cao hơn» trên thẻ.
        extra = cashback_for(quote.commission_vnd, resolution).cashback_vnd - cashback
        return self._offer_channel_choice(
            extra_vnd=extra,
            capped=bool(quote.is_capped),
            update_id=update_id,
            telegram_user_id=telegram_user_id,
            original_url=target.original_url[:500],
            product_url=quote.product_url,
            name=quote.name[:300],
            price_vnd=quote.price_vnd,
            cashback_vnd=cashback,
            commission_vnd=quote.sure_commission_vnd,
            resolution=resolution,
            moment=moment,
            item_id=quote.item_id,
            shop_id=quote.shop_id,
            api_status=quote.api_status,
            data_source=quote.data_source,
            v12=v12,
            priced=priced,
            quote_source=quote_source,
            quoted=True,
            price_day=dated_price(quote, quote_source),
            extra_fields={
                "product_last_update": quote.last_update.strftime("%Y-%m-%d %H:%M:%S") if quote.last_update else None,
                "cat_name": quote.category,
                "shop_name": quote.shop_name,
                "seller_commission_vnd": quote.seller_commission_vnd,
                "shopee_commission_vnd": quote.shopee_commission_vnd,
                "commission_rate_bps": quote.commission_rate_bps,
                "is_xtra": quote.is_xtra,
                "is_capped": quote.is_capped,
            },
            quote_note=(
                f"price_basis={quote.price_basis} price_min_vnd={quote.price_min_vnd} "
                f"price_max_vnd={quote.price_max_vnd} fetched_at={quote.fetched_at.isoformat()} "
                "source_updated_at=unknown"
                if isinstance(quote, NativeProductQuote) else None
            ),
        )

    def quote_link(self, target: ShopeeTarget, moment: datetime, deadline: float, state: dict | None = None,
                   *, allow_old: bool = False):
        """Báo giá một link Shopee như lúc khách gửi link. Trả (quote, quote_target, quote_source); lỗi thì ProductDataError.
        Dùng chung cho bot và /kiem-tra trên web (PLAN-235). `state` nhận payload / quote_target để ghi log khi lỗi.
        Mặc định: AddLiveTag → giá AddLiveTag giữ trong 24 giờ → Shopee trực tiếp → hỏi lại AddLiveTag → giá cũ hơn
        (chỉ khi `allow_old`). Giá cũ thì người gọi phải ghi ngày (`dated_price`). PRIMARY=native thì hỏi Shopee trước."""
        state = {} if state is None else state
        state["target"] = target
        if self.settings.product_quote_primary == "native":
            quote = self._quote_native(target, moment, deadline, state)
            if quote is not None:
                return quote, state["target"], "native_shopee"
        try:
            return self._quote_product_data(moment, deadline, state), state["target"], "product_data"
        except ProductDataError as error:
            failed = error
        if failed.code in {"stale", "too_old"}:
            quote = self._old_price(moment, state, RECENT_PRICE_HOURS)
            if quote is not None:
                return quote, state["target"], RECENT_PRICE_SOURCE
        logger.info("[Cashback] AddLiveTag không có giá mới code=%s, thử nguồn dự phòng", failed.code)
        if self._native_fallback_ready(moment) and time.monotonic() < deadline:
            try:
                quote = self._quote_native(target, moment, min(deadline, time.monotonic() + NATIVE_FALLBACK_SEC), state)
            except ProductDataError:  # link rút gọn không mở ra được sản phẩm
                quote = None
            if quote is not None:
                return quote, state["target"], "native_shopee"
        for wait in STALE_RETRY_SEC if failed.code == "stale" else ():
            if time.monotonic() + wait >= deadline - STALE_RETRY_KEEP_SEC:
                break
            time.sleep(wait)
            try:
                return self._quote_product_data(moment, deadline, state), state["target"], "product_data"
            except ProductDataError as error:
                if error.code != "stale":
                    break
        if allow_old and failed.code in {"stale", "too_old"}:
            quote = self._old_price(moment, state)
            if quote is not None:
                return quote, state["target"], OLD_PRICE_SOURCE
        raise failed

    def _old_price(self, moment: datetime, state: dict, *max_hours: int):
        try:
            quote = old_quote_from_payload(state.get("payload"), moment, *max_hours)
            self._same_item(quote, state["target"])
            return quote
        except ProductDataError:
            return None

    @staticmethod
    def _same_item(quote, target: ShopeeTarget) -> None:
        if target.item_id is not None and (quote.item_id, quote.shop_id) != (target.item_id, target.shop_id):
            raise ProductDataError("identity_mismatch")

    def _native_fallback_ready(self, moment: datetime) -> bool:
        if (not self.settings.product_quote_native_fallback or self.native_client is None
                or self.settings.product_quote_primary == "native"):
            return False
        day = moment.strftime("%Y-%m-%d")
        used = self._native_used[1] if self._native_used[0] == day else 0
        if used >= NATIVE_FALLBACK_DAILY_MAX:
            return False
        self._native_used = (day, used + 1)
        return True

    def _quote_native(self, target: ShopeeTarget, moment: datetime, deadline: float, state: dict):
        """Giá và hoa hồng thẳng từ Shopee. None khi cầu nối không trả được; link không mở ra sản phẩm thì ProductDataError."""
        ids = product_ids(state.get("payload")) if target.item_id is None else None
        if ids:  # AddLiveTag đã mở link rút gọn rồi: khỏi mở lại (bớt khoảng 1,4 giây)
            target = replace(target, shop_id=ids[0], item_id=ids[1], short_url=None)
        resolved = from_target(target)
        if resolved is None:
            try:
                resolved = resolve_to_product(target.short_url or target.original_url, deadline=deadline)
            except ResolveError as error:
                raise ProductDataError("resolve_" + error.code) from None
        quote_target = replace(target, shop_id=resolved.shop_id, item_id=resolved.item_id, short_url=None)
        state["target"] = quote_target
        try:
            if self.native_client is None:
                raise NativeQuoteError("unconfigured")
            quote = self.native_client.fetch_quote(quote_target, now=moment, deadline=deadline)
            if (quote.shop_id, quote.item_id) != (quote_target.shop_id, quote_target.item_id):
                raise NativeQuoteError("identity_mismatch")
            return quote
        except NativeQuoteError as error:
            logger.info("[Cashback] native quote rejected code=%s", error.code)
            return None

    def _quote_product_data(self, moment: datetime, deadline: float, state: dict):
        target = state["target"]
        if time.monotonic() >= deadline:
            raise ProductDataError("timeout")
        call_end = min(deadline, time.monotonic() + PRODUCT_DATA_CALL_SEC)
        payload = _with_deadline(self.client.fetch, target, deadline=call_end)
        state["payload"] = payload
        if time.monotonic() >= deadline:
            raise ProductDataError("timeout")
        quote = quote_from_payload(payload, moment, self.settings.product_max_age_hours)
        self._same_item(quote, target)
        return quote

    def _resolve_or_reject(self, update_id: int | None, telegram_user_id: int, original_url: str,
                           moment: datetime) -> PolicyResolution | None:
        """Chính sách báo giá lúc `moment`; đọc DB lỗi thì ghi link bị từ chối, báo admin, trả None."""
        try:
            return self._resolve_for(telegram_user_id, moment)
        except sqlite3.Error:
            logger.exception("[Cashback] đọc mức dự phòng thất bại")
            self._reject(update_id, telegram_user_id, original_url, "reserve_read_failed")
            if self.admin_notifier:
                self.admin_notifier.notify_request_failed(
                    error_type="reserve_read_failed",
                    update_id=update_id,
                    telegram_user_id=telegram_user_id,
                    status="REQUEST_FAILED",
                )
            return None

    def _build_affiliate_url(
        self, product_url: str, sub_id: str, deadline: float, *, item_id: int | None = None,
        preset: str | None = None,
    ) -> tuple[str, str]:
        """an_redir (+ bridge short / AffiPad / alt shopee-link trong ngân sách). Trả (url, link_source).

        AffiPad bật (PLAN-174): short/alt chỉ là input ký; ký fail → giữ an_redir dài.
        AffiPad tắt: dùng bridge short hoặc alt nếu có trong deadline.
        """
        an_redir = build_an_redir(product_url, self.settings.affiliate_id, sub_id)
        remaining = max(0.0, deadline - time.monotonic())
        if remaining <= 0:
            return an_redir, "an_redir"
        short = shorten_shopee_url(product_url, sub_id=sub_id, timeout=min(6.0, remaining), deadline=deadline)
        alt = None
        if not short and self.settings.alt_shopee_link_fallback:
            left = max(0.0, deadline - time.monotonic())
            if left > 0:
                alt = _with_deadline(
                    self.alt_shopee_link.create_short, product_url, sub_id,
                    timeout=min(5.0, left), deadline=deadline,
                )
        candidate = short or alt or an_redir
        candidate_source = "bridge_short" if short else ("alt_shopee_link" if alt else "an_redir")
        if self.affipad is not None and time.monotonic() < deadline:
            chosen = preset or pick_tracking_preset(self.settings.affipad_tracking_preset, salt=sub_id)
            signed = _with_deadline(
                self.affipad.sign_tracking_only, candidate, preset=chosen, deadline=deadline,
            )
            if signed:
                return signed, candidate_source
            logger.warning(
                "[Cashback] AffiPad sign fail item=%s preset=%s short=%s; dùng an_redir",
                item_id, chosen, bool(short),
            )
            return an_redir, "an_redir"
        return candidate, candidate_source

    def _degraded_unquoted_link(
        self, update_id: int | None, telegram_user_id: int, target, moment: datetime,
        deadline: float, *, reason: str,
    ) -> BotReply | None:
        """PLAN-177: Product Data lỗi → tạo link không số hoàn nếu resolve được shop/item."""
        resolved = from_target(target)
        if resolved is None and time.monotonic() >= deadline:
            return None
        if resolved is None and target.short_url:
            try:
                resolved = resolve_to_product(target.short_url, deadline=deadline)
            except ResolveError as exc:
                logger.info("[Cashback] degraded resolve fail code=%s reason=%s", exc.code, reason)
                return None
        if resolved is None:
            return None
        resolution = self._resolve_or_reject(update_id, telegram_user_id, target.original_url, moment)
        if resolution is None:
            return None
        v12 = resolution.pricing_version == "v1.2"
        logger.info("[Cashback] degraded unquoted choice item=%s reason=%s", resolved.item_id, reason)
        return self._offer_channel_choice(
            update_id=update_id,
            telegram_user_id=telegram_user_id,
            original_url=target.original_url[:500],
            product_url=resolved.product_url,
            name="Sản phẩm Shopee",
            price_vnd=None,
            cashback_vnd=None,
            commission_vnd=None,
            resolution=resolution,
            moment=moment,
            item_id=resolved.item_id,
            shop_id=resolved.shop_id,
            api_status="degraded",
            data_source="degraded_unquoted",
            v12=v12,
            priced=None,
            quote_source="degraded_unquoted",
            quoted=False,
        )

    def _save_link(self, fields: dict, update_id: int | None, telegram_user_id: int, resolution: PolicyResolution,
                   priced, moment: datetime, *, quote_source: str = "product_data",
                   link_source: str | None = None, quote_note: str | None = None) -> int:
        """Ghi link cùng snapshot chính sách và điều khoản. Lỗi DB thì báo admin, trả 0."""
        try:
            snap = self._snapshot_record(resolution, priced, quote_source=quote_source)
            if snap is not None and (link_source or quote_note):
                notes = " ".join(part for part in (snap.get("note"), f"link_source={link_source}" if link_source else None, quote_note) if part)
                snap = {**snap, "note": notes}
            return self.repo.insert_created(
                fields,
                snapshot=snap,
                terms=self.desk.link_terms(telegram_user_id, moment) if self._snapshots_on else None,
            )
        except sqlite3.IntegrityError:
            logger.error("[Cashback] db integrity item=%s", fields.get("item_id"))
            if self.admin_notifier:
                self.admin_notifier.notify_request_failed(
                    error_type="sqlite_integrity_error",
                    update_id=update_id,
                    telegram_user_id=telegram_user_id,
                    status="FAILED_DB_WRITE",
                )
            return 0
        except sqlite3.Error:
            logger.exception("[Cashback] db write failed")
            if self.admin_notifier:
                self.admin_notifier.notify_request_failed(
                    error_type="sqlite_write_error",
                    update_id=update_id,
                    telegram_user_id=telegram_user_id,
                    status="FAILED_DB_WRITE",
                )
            return 0

    def _tiktok_link(self, update_id: int | None, telegram_user_id: int, url: str, moment: datetime) -> BotReply:
        """PLAN-085 giai đoạn A: link TikTok Shop qua RioHub `/product-links`, báo giá cùng cách tính với Shopee."""
        if self.riohub is None or not admin_tiktok.open_for(self.repo, telegram_user_id, self.settings.admin_user_ids):
            self._reject(update_id, telegram_user_id, url, "tiktok_not_open")
            return BotReply(TIKTOK_NOT_OPEN)
        gate = self.desk.terms_gate(telegram_user_id, moment)
        if gate is not None:
            return gate
        try:
            sub_id = self._unique_sub_id()
        except ProductDataError:
            self._reject(update_id, telegram_user_id, url, "link_build_failed")
            return BotReply(GENERIC_FAIL)
        # Rà soát P3: RioHub có thể treo tới 60–90 giây (3 địa chỉ × 20 giây). Gọi ở luồng riêng để vòng nhận tin
        # không đứng; thẻ link đi qua hàng đợi chung (Telegram + Zalo) và được đẩy đi ngay khi xong.
        self.repo.set_state(TIKTOK_JOB_PREFIX + sub_id, json.dumps(
            {"update_id": update_id, "user": telegram_user_id, "url": url,
             "at": moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}))
        self.tiktok_runner(lambda: self._tiktok_deliver(update_id, telegram_user_id, url, sub_id, moment))
        return BotReply(TIKTOK_WORKING)

    def _chat_ai_ready(self, user_id: int, text: str, moment: datetime) -> bool:
        """PLAN-172 T2: tin chữ có nội dung, không dáng link, AI chưa tắt, khách chưa nhận câu AI trong COOLDOWN."""
        if not self.chat_ai_enabled or not chat_ai.worth_asking(text) or self.repo.get_state(chat_ai.OFF_KEY):
            return False
        last = self.repo.get_state(chat_ai.LAST_PREFIX + str(user_id))
        if last and moment - datetime.fromisoformat(last) < chat_ai.COOLDOWN:
            return False
        self.repo.set_state(chat_ai.LAST_PREFIX + str(user_id), moment.isoformat())
        return True

    def _chat_ai(self, update_id: int | None, user_id: int, text: str, moment: datetime) -> BotReply:
        """AI trả lời ở luồng nền (chung pool TikTok); câu trả lời đi qua hàng đợi tin như /tamly. Không lưu nội dung."""
        key = f"chat_ai:{user_id}:{update_id if update_id is not None else moment.strftime('%Y%m%dT%H%M%S%f')}"
        self.tiktok_runner(lambda: self._chat_ai_deliver(user_id, text, key))
        return BotReply(chat_ai.WORKING)

    def _chat_ai_deliver(self, user_id: int, text: str, key: str) -> None:
        try:
            wallet_open = bool(self.wallet.settings().enabled)
        except Exception:
            wallet_open = False
        answer = chat_ai.answer(text, wallet_open, generate=self.chat_generate)
        reply = BotReply(answer, inline_keyboard=GUIDE_KEYBOARD) if answer else self._invalid_link(text)
        markup = reply.markup()
        with self.repo.connect() as conn:
            enqueue_event(conn, event_key=key, event_type="CHAT_AI_ANSWER", chat_id=user_id, message_html=reply.text,
                          audience="customer", category="chat_ai", source_ref="chat_ai",
                          reply_markup_json=json.dumps(markup, ensure_ascii=False) if markup else None)
        if self.after_deferred is not None:
            try:
                self.after_deferred()
            except Exception:
                logger.exception("[Cashback] gửi trả lời chat AI ngay lỗi; vòng sau sẽ gửi")

    def _with_similar(self, card: BotReply, link_id: int | None) -> BotReply:
        """Thêm nút 🔎 Mẫu giống rẻ hơn dưới thẻ món Shopee (khi có khoá ChoCode)."""
        if self.similar is None or not link_id:
            return card
        return replace(card, inline_keyboard=(card.inline_keyboard or ()) + similar.card_row(link_id))

    def _similar(self, user_id: int, link_id: str) -> BotReply:
        """🔎 Mẫu giống rẻ hơn: giữ lượt rồi tìm ở luồng nền (ChoCode có thể mất 10–40 giây); kết quả đi qua hàng đợi tin
        như trả lời chat AI. Thẻ link ở lại để khách còn bấm mua."""
        item = similar.link_item(self.repo, user_id, link_id) if self.similar is not None else None
        if item is None:
            return BotReply("", toast=similar.NO_LINK)
        refused = self.similar.ask(user_id)
        if refused:
            return BotReply("", toast=refused)
        key = f"similar:{user_id}:{link_id}:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')}"
        self.tiktok_runner(lambda: self._similar_deliver(user_id, item, key))
        return BotReply("", toast=similar.WORKING)

    def _similar_deliver(self, user_id: int, item: similar.Item, key: str) -> None:
        def image() -> str:
            payload = self.client.fetch(ShopeeTarget("", item.item_id, item.shop_id, None))
            return deals.shopee_image((payload.get("productInfo") or {}).get("imageUrl"))

        try:
            alts = self.similar.find(item, image)
        except Exception:
            logger.exception("[Cashback] tìm mẫu giống rẻ hơn lỗi")
            alts = None
        reply = similar.result_reply(item.name, item.price, alts)
        markup = reply.markup()
        with self.repo.connect() as conn:
            enqueue_event(conn, event_key=key, event_type="SIMILAR_READY", chat_id=user_id, message_html=reply.text,
                          audience="customer", category="similar", source_ref=f"similar:{item.item_id}",
                          reply_markup_json=json.dumps(markup, ensure_ascii=False) if markup else None)
        if self.after_deferred is not None:
            try:
                self.after_deferred()
            except Exception:
                logger.exception("[Cashback] gửi kết quả mẫu rẻ hơn ngay lỗi; vòng sau sẽ gửi")

    def _tamly(self, admin_id: int, question: str, moment: datetime) -> BotReply:
        """PLAN-170 ``/tamly``: không câu hỏi → danh sách chủ đề; có → AI trả lời ở luồng nền (dùng chung pool link
        TikTok), kết quả đi qua hàng đợi tin như thẻ link TikTok."""
        if not question:
            return tamly.topics_reply()
        key = f"tamly:{admin_id}:{moment.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%S%f')}"
        self.tiktok_runner(lambda: self._tamly_deliver(admin_id, question, key))
        return BotReply(tamly.WORKING)

    def _tamly_deliver(self, admin_id: int, question: str, key: str) -> None:
        try:
            text = tamly.answer(question, generate=self.tamly_generate)
        except Exception:
            logger.exception("[Cashback] /tamly lỗi")
            text = tamly.AI_DOWN
        with self.repo.connect() as conn:
            enqueue_event(conn, event_key=key, event_type="TAMLY_ANSWER", chat_id=admin_id, message_html=text,
                          audience="customer", category="tamly", source_ref="tamly")
        if self.after_deferred is not None:
            try:
                self.after_deferred()
            except Exception:
                logger.exception("[Cashback] gửi trả lời /tamly ngay lỗi; vòng sau sẽ gửi")

    def _tiktok_deliver(self, update_id: int | None, telegram_user_id: int, url: str, sub_id: str,
                        moment: datetime) -> None:
        # Làm tiếp sau restart mà link đã lưu (tắt sau khi lưu, trước khi vào hàng đợi): gửi thẻ đã có, không gọi
        # RioHub lần hai.
        previous = None if update_id is None else self.repo.get_by_update_id(update_id)
        try:
            reply = (self._render_existing(previous) if previous is not None
                     else self._tiktok_build(update_id, telegram_user_id, url, sub_id, moment))
        except Exception:
            logger.exception("[Cashback] tạo link TikTok lỗi")
            reply = BotReply(GENERIC_FAIL)
        markup = reply.markup()
        with self.repo.connect() as conn:
            enqueue_event(
                conn, event_key=f"tiktok_link:{sub_id}", event_type="LINK_READY", chat_id=telegram_user_id,
                message_html=reply.text, audience="customer", category="link_ready",
                reply_markup_json=json.dumps(markup, ensure_ascii=False) if markup else None,
                source_ref=f"update:{update_id}",
            )
        self.repo.delete_state(TIKTOK_JOB_PREFIX + sub_id)
        if self.after_deferred is not None:
            try:
                self.after_deferred()
            except Exception:
                logger.exception("[Cashback] gửi thẻ link TikTok ngay lỗi; vòng sau sẽ gửi")

    def resume_tiktok_jobs(self, zalo: bool, now: datetime | None = None) -> int:
        """Lúc khởi động: làm tiếp việc tạo link TikTok dở dang của kênh mình (Zalo: khách ID âm).

        Mỗi tiến trình chỉ lấy khách kênh mình, để hai bot khởi động không cùng làm một việc. Thẻ đã vào hàng đợi
        (event_key tiktok_link:<sub_id>) thì chỉ dọn, không gửi lại."""
        moment = now or datetime.now(timezone.utc)
        since = (moment - TIKTOK_RESUME_WITHIN).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self.repo.connect() as conn:
            rows = conn.execute("SELECT key, value FROM bot_state WHERE key LIKE ?", (TIKTOK_JOB_PREFIX + "%",)).fetchall()
        resumed = 0
        for key, value in rows:
            try:
                job = json.loads(value)
                user, update_id, url, at = int(job["user"]), job.get("update_id"), str(job["url"]), str(job["at"])
                started = datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            except (TypeError, ValueError, KeyError):
                self.repo.delete_state(key)
                continue
            if (user < 0) != zalo:
                continue
            sub_id = key.removeprefix(TIKTOK_JOB_PREFIX)
            with self.repo.connect() as conn:
                done = conn.execute("SELECT 1 FROM admin_notifications WHERE event_key = ?",
                                    (f"tiktok_link:{sub_id}",)).fetchone()
            if done or at < since:
                if not done:
                    logger.warning("[Cashback] bỏ việc link TikTok dở quá %s phút sub_id=%s",
                                   int(TIKTOK_RESUME_WITHIN.total_seconds() // 60), sub_id)
                self.repo.delete_state(key)
                continue
            self.tiktok_runner(lambda u=update_id, c=user, link=url, s=sub_id, m=started:
                               self._tiktok_deliver(u, c, link, s, m))
            resumed += 1
        return resumed

    def _tiktok_build(self, update_id: int | None, telegram_user_id: int, url: str, sub_id: str,
                      moment: datetime) -> BotReply:
        try:
            made = self.riohub.create_product_link(url, sub_id)
        except RioHubError as exc:
            logger.info("[Cashback] riohub từ chối link kind=%s code=%s", exc.kind, exc.code or "-")
            self._reject(update_id, telegram_user_id, url, f"tiktok_{exc.kind}")
            if exc.kind == "not_promotable":
                return BotReply(TIKTOK_NOT_PROMOTABLE)
            if self.admin_notifier and exc.kind in {"auth", "creator", "bad_response", "network", "invalid"}:
                self.admin_notifier.notify_request_failed(
                    error_type=f"riohub_{exc.kind}",
                    update_id=update_id,
                    telegram_user_id=telegram_user_id,
                    status="REQUEST_FAILED",
                )
            return BotReply(GENERIC_FAIL)
        product = made.product or {}
        prices = price_range_vnd(product)
        rate_bps = commission_rate_bps(product)
        name = product_title(product)
        if not prices or rate_bps is None or not name:
            self._reject(update_id, telegram_user_id, url, "tiktok_no_product")
            return BotReply(TIKTOK_NO_INFO)
        price_vnd = prices[0]  # khoảng giá: báo theo mức thấp (PLAN-085 A4)
        commission_vnd = price_vnd * rate_bps // 10_000
        resolution = self._resolve_or_reject(update_id, telegram_user_id, url, moment)
        if resolution is None:
            return BotReply(GENERIC_FAIL)
        priced = cashback_for(commission_vnd, resolution)
        v12 = resolution.pricing_version == "v1.2"
        product_id = made.product_id or ""
        saved = self._save_link(
            {
                "telegram_update_id": update_id,
                "telegram_user_id": telegram_user_id,
                "sub_id": sub_id,
                "original_url": url[:500],
                "affiliate_url": made.affiliate_link,
                "item_id": int(product_id) if product_id.isdigit() else None,
                "shop_id": None,
                "product_name": name[:300],
                "price_vnd": price_vnd,
                "estimated_commission": commission_vnd,
                "estimated_cashback": priced.cashback_vnd,
                "cashback_rate_percent": resolution.rate_percent,
                "estimate_policy": resolution.label if v12 else None,
                "api_status": "riohub",
                "data_source": "riohub",
                "product_last_update": moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                "commission_rate_bps": rate_bps,
                "platform": "tiktok",
                "link_status": "created",
                "reject_reason": None,
            },
            update_id, telegram_user_id, resolution, priced, moment,
        )
        if not saved:
            return BotReply(GENERIC_FAIL)
        tiktok_app.prepare(self.repo, self.riohub, sub_id, product_id, telegram_user_id, self.settings.admin_user_ids)
        render = render_success_v12 if v12 else render_success
        return render(name, price_vnd, priced.cashback_vnd,
                      tiktok_app.buy_url(self.repo, sub_id, made.affiliate_link), tiktok=True,
                      rank_line=self._rank_line(telegram_user_id, commission_vnd, resolution, moment))

    def _first_link(self, user_id: int) -> bool:
        with self.repo.connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM link_requests WHERE telegram_user_id = ? AND link_status = 'created'",
                                (user_id,)).fetchone()[0] == 1

    def _invalid_link(self, text: str = "") -> BotReply:
        reply = invalid_link_reply(text)
        return replace(reply, text=with_tiktok(reply.text)) if self.tiktok_open() else reply

    def _v12_ready(self) -> bool:
        if self.settings.estimate_policy != "v1.2":
            return False
        if "estimate_policy" not in self.repo.column_names("link_requests"):
            logger.warning("[Cashback] policy v1.2 chưa có cột estimate_policy, giữ công thức V1.1")
            return False
        return True

    def _estimate_policy(self) -> EstimatePolicy:
        return EstimatePolicy(
            cashback_share_bps=self.settings.cashback_rate_percent * 100,
            service_fee_bps=self.settings.estimate_fee_bps,
            tax_risk_reserve_bps=self.settings.estimate_tax_reserve_bps,
            other_cost_reserve_vnd=self.settings.estimate_other_reserve_vnd,
            rounding_unit=self.settings.estimate_rounding_unit,
        )

    def _resolve_policy(self, now: datetime) -> PolicyResolution:
        """Một lần chọn chính sách cho link báo giá lúc `now`. Báo giá và snapshot dùng chung kết quả."""
        return self.admin_panel.resolve_policy(now, v12=self._v12_ready())

    def _resolve_for(self, user_id: int | None, now: datetime) -> PolicyResolution:
        """Chính sách cho link của một khách: tỷ lệ theo hạng (PLAN-154). user_id None: mức Đồng (thấp nhất).

        Hạng tắt thì như _resolve_policy. Tỷ lệ chia chung là trần, hạng không vượt.
        """
        base = self._resolve_policy(now)
        if not self.settings.membership_enabled:
            return base
        rank = membership.DEFAULT_RANK
        if user_id is not None:
            with self.repo.connect() as conn:
                rank = membership.rank_of(conn, user_id)
        return replace(base, share_bps=membership.share_bps(rank, self.admin_panel._safe_rates(), base.share_bps))

    def _rank_line(self, user_id: int, commission_vnd: int, resolution: PolicyResolution, now: datetime) -> str | None:
        """Dòng hạng trên thẻ link: tiền thêm nhờ hạng của món này (PLAN-154). Hạng tắt hoặc lỗi đọc thì không hiện."""
        if not self.settings.membership_enabled:
            return None
        try:
            with self.repo.connect() as conn:
                rank = membership.rank_of(conn, user_id)
            cap = self._resolve_policy(now).share_bps
        except sqlite3.Error:
            return None
        rates = self.admin_panel._safe_rates()

        def cash(code: str) -> int:
            share = membership.share_bps(code, rates, cap)
            return cashback_for(commission_vnd, replace(resolution, share_bps=share)).cashback_vnd

        mine = cashback_for(commission_vnd, resolution).cashback_vnd
        return rank_card_line(rank, mine - cash("BRONZE"), cash("GOLD") - mine)

    def _snapshot_record(self, resolution: PolicyResolution, priced, *, quote_source: str = "product_data") -> dict | None:
        return (
            policy_snapshot.record(resolution, priced, quote_source=quote_source)
            if self._snapshots_on
            else None
        )

    def _within_rate_limit(self, telegram_user_id: int, now: datetime) -> bool:
        return self.repo.consume_link_attempt(
            telegram_user_id,
            now,
            self.settings.user_rate_limit,
            self.settings.user_rate_window_sec,
            self.settings.user_cooldown_sec,
        )

    def _unique_sub_id(self) -> str:
        for _ in range(8):
            sub_id = new_sub_id()
            if not self.repo.sub_id_exists(sub_id):
                return sub_id
        raise ProductDataError("sub_id_exhausted")

    def _rejected_recently(self, telegram_user_id: int, original_url: str, reason: str, now: datetime) -> bool:
        """Cùng khách, cùng link, cùng lỗi trong 1 giờ qua (để không báo admin lặp)."""
        since = (now - timedelta(hours=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            with self.repo.connect() as conn:
                return conn.execute(
                    "SELECT 1 FROM link_requests WHERE telegram_user_id = ? AND original_url = ? AND reject_reason = ?"
                    " AND created_at >= ? LIMIT 1",
                    (telegram_user_id, (original_url or "")[:500] or "-", reason, since),
                ).fetchone() is not None
        except sqlite3.Error:
            return False

    def _last_created_same_item(self, telegram_user_id: int, item_id: int | None, shop_id: int | None) -> str | None:
        """Affiliate URL link created gần nhất nếu đúng cùng item (+ shop khi có). Không khớp → None."""
        if item_id is None:
            return None
        try:
            with self.repo.connect() as conn:
                row = conn.execute(
                    "SELECT item_id, shop_id, affiliate_url FROM link_requests "
                    "WHERE telegram_user_id = ? AND link_status = 'created' AND platform = 'shopee' "
                    "ORDER BY id DESC LIMIT 1",
                    (telegram_user_id,),
                ).fetchone()
        except sqlite3.Error:
            return None
        if row is None or row["item_id"] != item_id:
            return None
        if shop_id is not None and row["shop_id"] is not None and row["shop_id"] != shop_id:
            return None
        url = (row["affiliate_url"] or "").strip()
        return url or None

    def _reject(self, update_id: int | None, telegram_user_id: int, original_url: str, reason: str) -> None:
        try:
            self.repo.insert_rejected(
                {
                    "telegram_update_id": update_id,
                    "telegram_user_id": telegram_user_id,
                    "original_url": (original_url or "")[:500] or "-",
                    "reject_reason": reason,
                    "link_status": "rejected",
                }
            )
        except sqlite3.Error:
            logger.exception("[Cashback] reject log failed")

    def _food_link(self, update_id: int | None, telegram_user_id: int, text: str) -> BotReply:
        """Food chưa hoàn tiền: báo sắp có, vẫn gửi link đặt món gắn affiliate (chủ bot yêu cầu 29/10/2026).

        Mỗi lần một sub_id riêng gắn với khách, để đơn Food có sub_id thì làm căn cứ. Không lưu link Food: chỉ lưu độ
        dài tin; platform `shopeefood` để đơn trùng sub_id không tự thành tiền hoàn."""
        try:
            sub_id = self._unique_sub_id()
        except ProductDataError:
            sub_id = None
        try:
            self.repo.insert_rejected({
                "telegram_update_id": update_id, "telegram_user_id": telegram_user_id, "sub_id": sub_id,
                "original_url": f"[link ShopeeFood · {len(text)} ký tự]", "reject_reason": "food_link",
                "product_name": "ShopeeFood (chưa hoàn tiền)", "platform": FOOD_PLATFORM,
            })
        except sqlite3.Error:
            logger.exception("[Cashback] reject log failed")
            sub_id = None
        return self._food_reply(text, sub_id)

    def _food_reply(self, text: str, sub_id: str | None) -> BotReply:
        link = food_url(text)
        if not link or not sub_id:
            return food_link_reply()
        try:
            return food_link_reply(build_food_redir(link, self.settings.affiliate_id, sub_id))
        except ValueError:
            logger.warning("[Cashback] không ghép được link ShopeeFood")
            return food_link_reply()

    CHOICE_TTL_SEC = 30 * 60

    def _offer_channel_choice(
        self, *, update_id, telegram_user_id, original_url, product_url, name, price_vnd, cashback_vnd,
        commission_vnd, resolution, moment, item_id, shop_id, api_status, data_source, v12, priced,
        quote_source, quoted: bool, extra_fields: dict | None = None, quote_note: str | None = None,
        extra_vnd: int = 0, capped: bool = False, price_day: str | None = None,
    ) -> BotReply:
        """Lưu phiên chọn mã và gửi tin 1. Chưa tạo sub_id, chưa ký FB/IG."""
        fields = {
            "telegram_update_id": update_id,
            "telegram_user_id": telegram_user_id,
            "sub_id": None,
            "original_url": original_url,
            "affiliate_url": None,
            "item_id": item_id,
            "shop_id": shop_id,
            "product_name": name,
            "price_vnd": price_vnd,
            "estimated_commission": commission_vnd,
            "estimated_cashback": cashback_vnd,
            "cashback_rate_percent": resolution.rate_percent,
            "estimate_policy": resolution.label if v12 else None,
            "api_status": api_status,
            "data_source": data_source,
            "link_status": "choice",
            "reject_reason": None,
        }
        if extra_fields:
            fields.update(extra_fields)
        choice_id = self._save_link(
            fields, update_id, telegram_user_id, resolution, priced, moment,
            quote_source=quote_source, quote_note=quote_note,
        )
        if not choice_id:
            return BotReply(GENERIC_FAIL)
        payload = {
            "user_id": telegram_user_id,
            "product_url": product_url,
            "name": name,
            "price_vnd": price_vnd,
            "cashback_vnd": cashback_vnd,
            "item_id": item_id,
            "shop_id": shop_id,
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            # PLAN-261: mốc chính sách lúc báo giá. Bấm mã phải tính đúng mức khách đã thấy, kể cả khi chính sách
            # chia đổi giữa lúc báo và lúc bấm.
            "quoted_at": moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "quoted": quoted,
            # PLAN-261: dòng hạng thành viên (PLAN-154) — thẻ hai bước đã làm rơi mất, gửi lại thẻ vẫn phải hiện.
            "rank_line": self._rank_line(telegram_user_id, commission_vnd, resolution, moment)
            if quoted and commission_vnd else None,
            # PLAN-261: «có thể cao hơn» và dòng «Món giá cao» ở trang 🛡️ — gửi lại thẻ vẫn giữ.
            "extra_vnd": extra_vnd,
            "capped": capped,
            "v12": v12,
            "price_day": price_day,
        }
        self.repo.set_state(f"ch:{choice_id}", json.dumps(payload, ensure_ascii=False))
        card = channel_choice_reply(name, choice_id, price_vnd if quoted else None, cashback_vnd if quoted else None,
                                    rank_line=payload["rank_line"], extra_vnd=extra_vnd, capped=capped, v12=v12,
                                    price_day=price_day)
        return self._with_similar(card, choice_id) if quoted and price_vnd else card

    def _channel_click(self, user_id: int, data: str, update_id: int | None) -> BotReply:
        """Bấm mã FB hoặc IG: tạo một link cho đúng kênh, hoặc gửi lại link đã ký trong ngày."""
        parts = data.split(":")
        if len(parts) != 4 or parts[2] not in {"fb", "ig"} or not parts[3].isdigit():
            return BotReply("", toast=STALE_BUTTON)
        channel, choice_id = parts[2], int(parts[3])
        raw = self.repo.get_state(f"ch:{choice_id}")
        if not raw:
            return BotReply("", toast=STALE_BUTTON)
        try:
            payload = json.loads(raw)
            started = datetime.strptime(payload["created_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except (ValueError, KeyError, TypeError):
            return BotReply("", toast=STALE_BUTTON)
        if int(payload.get("user_id") or 0) != user_id:
            return BotReply("", toast=CHOICE_NOT_YOURS)
        if datetime.now(timezone.utc) - started > timedelta(seconds=self.CHOICE_TTL_SEC):
            return BotReply(CHOICE_EXPIRED)
        item_id = payload.get("item_id")
        shop_id = payload.get("shop_id")
        name = str(payload.get("name") or "Sản phẩm Shopee")
        product_url = str(payload.get("product_url") or "")
        if not product_url:
            return BotReply(GENERIC_FAIL)
        day = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%Y%m%d")
        sig_key = f"sig:{user_id}:{item_id}:{shop_id}:{channel}:{day}"
        existing = self.repo.get_state(sig_key)
        if existing:
            return channel_buy_reply(name, channel, existing, voucher=is_meta_signed(existing))
        moment = datetime.now(timezone.utc)
        deadline = time.monotonic() + 20
        try:
            sub_id = self._unique_sub_id()
            affiliate_url, link_source = self._build_affiliate_url(
                product_url, sub_id, deadline, item_id=item_id if isinstance(item_id, int) else None,
                preset="fb_reels" if channel == "fb" else "ig_reels",
            )
        except (ValueError, ProductDataError):
            logger.error("[Cashback] channel link failed item=%s channel=%s", item_id, channel)
            return BotReply(GENERIC_FAIL)
        try:
            quoted_at = datetime.strptime(payload["quoted_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except (ValueError, KeyError, TypeError):
            quoted_at = started  # phiên chọn mã tạo trước PLAN-261
        try:
            resolution = self._resolve_for(user_id, quoted_at)
        except sqlite3.Error:
            # Link chưa lưu thì đơn không gắn được cho khách: báo thử lại, không phát link.
            logger.exception("[Cashback] đọc mức dự phòng khi bấm mã thất bại")
            return BotReply(GENERIC_FAIL)
        priced = None
        commission = None
        with self.repo.connect() as conn:
            row = conn.execute(
                "SELECT estimated_commission, estimated_cashback, cashback_rate_percent, api_status, data_source, "
                "original_url, seller_commission_vnd, shopee_commission_vnd, commission_rate_bps, is_xtra "
                "FROM link_requests WHERE id = ? AND telegram_user_id = ?",
                (choice_id, user_id),
            ).fetchone()
        if row is not None and row["estimated_commission"] is not None:
            commission = int(row["estimated_commission"])
            priced = cashback_for(commission, resolution)
        saved = self._save_link(
            {
                "telegram_update_id": update_id,
                "telegram_user_id": user_id,
                "sub_id": sub_id,
                "original_url": (row["original_url"] if row else product_url)[:500],
                "affiliate_url": affiliate_url,
                "item_id": item_id if isinstance(item_id, int) else None,
                "shop_id": shop_id if isinstance(shop_id, int) else None,
                "product_name": name[:300],
                "price_vnd": payload.get("price_vnd"),
                "estimated_commission": commission,
                "estimated_cashback": None if row is None else row["estimated_cashback"],
                "cashback_rate_percent": resolution.rate_percent,
                "estimate_policy": resolution.label if resolution.pricing_version == "v1.2" else None,
                "api_status": None if row is None else row["api_status"],
                "data_source": None if row is None else row["data_source"],
                # PLAN-261: phần chia hoa hồng của dòng báo giá — tin báo admin cần để hiện «từ shop / từ Shopee».
                **({} if row is None else {key: row[key] for key in (
                    "seller_commission_vnd", "shopee_commission_vnd", "commission_rate_bps", "is_xtra")}),
                "link_status": "created",
                "reject_reason": None,
                "platform": "shopee",
            },
            update_id, user_id, resolution, priced, moment,
            quote_source="channel_choice",
            link_source=link_source,
        )
        if not saved:
            return BotReply(GENERIC_FAIL)
        # Nhớ link trong ngày CHỈ sau khi đã lưu: ghi trước thì lần bấm sau phát lại link không có trong DB.
        self.repo.set_state(sig_key, affiliate_url)
        logger.info(
            "[Cashback] channel link user=%s item=%s channel=%s signed=%s",
            user_id, item_id, channel, is_meta_signed(affiliate_url),
        )
        return channel_buy_reply(name, channel, affiliate_url, voucher=is_meta_signed(affiliate_url))

    def _render_existing(self, row: LinkRow) -> BotReply:
        if row.link_status == "choice":
            raw = self.repo.get_state(f"ch:{row.id}")
            if not raw:
                return BotReply(STALE)
            try:
                payload = json.loads(raw)
            except ValueError:
                return BotReply(STALE)
            card = channel_choice_reply(
                str(payload.get("name") or row.product_name or "Sản phẩm Shopee"),
                row.id,
                payload.get("price_vnd"),
                payload.get("cashback_vnd"),
                rank_line=payload.get("rank_line"),
                extra_vnd=int(payload.get("extra_vnd") or 0),
                capped=bool(payload.get("capped")),
                v12=bool(payload.get("v12")),
                price_day=payload.get("price_day"),
            )
            return self._with_similar(card, row.id) if payload.get("price_vnd") else card
        if row.link_status == "created" and row.affiliate_url and row.product_name is not None:
            render = render_success_v12 if row.estimate_policy else render_success
            card = render(
                row.product_name,
                row.price_vnd or 0,
                row.estimated_cashback or 0,
                tiktok_app.buy_url(self.repo, row.sub_id, row.affiliate_url) if row.platform == "tiktok" else row.affiliate_url,
                tiktok=row.platform == "tiktok",
            )
            if row.platform == "shopee" and watchlist.enabled(self.repo):
                card = replace(card, inline_keyboard=watchlist.card_row(row.sub_id) + (card.inline_keyboard or ()))
            if row.platform == "shopee" and getattr(row, "shop_id", None):
                card = self._with_similar(card, row.id)
            if row.platform == "shopee" and shop_voucher.enabled(self.repo) and getattr(row, "shop_id", None):
                card = replace(card, inline_keyboard=(card.inline_keyboard or ()) + shop_voucher.card_row(row.shop_id, self.settings.affiliate_id))
            return card
        if row.reject_reason in _NOT_FOUND_CODES:
            return BotReply(NOT_FOUND)
        if row.reject_reason == "invalid_link":
            return self._invalid_link()
        if row.reject_reason == "food_link":
            return food_link_reply()
        # Link TikTok bị từ chối: trả đúng lý do như lần đầu (rà soát 2026-10-26).
        tiktok = {"tiktok_not_open": TIKTOK_NOT_OPEN, "tiktok_not_promotable": TIKTOK_NOT_PROMOTABLE,
                  "tiktok_no_product": TIKTOK_NO_INFO}
        if (row.reject_reason or "").startswith("tiktok_"):
            return BotReply(tiktok.get(row.reject_reason, GENERIC_FAIL))
        return BotReply(STALE)

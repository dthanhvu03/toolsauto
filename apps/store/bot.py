"""Bot Telegram bán hàng số: khách mua bằng số dư, admin quản lý sản phẩm, kho, nạp tiền, khóa API đại lý.

Chỉ nhận chat riêng. Màn hình mở từ nút thì sửa tại chỗ; màn hình mở từ tin gõ thì gửi tin mới.
Thao tác chờ gõ chữ (số lượng, số tiền, nhập kho…) lưu ở state `await:<user_id>`.
"""

from __future__ import annotations

import fcntl
import json
import logging
import re
import secrets
import threading
import time
from collections.abc import Iterable
from concurrent.futures import Executor, ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import requests

from cashback import vietqr
from store import cashbot_invite, chat_ai, customer_input, fill, hours
from store import messages as msg
from store import price_check, pricing, reserve, sepay, standin, upsell, waitlist, web_batch
from store.config import ConfigError, Settings, default_dotenv, load_settings
from store.db import (CAMPAIGN_CODE_RE, ICT, MADE, SHOP_OPEN_STATUSES, UNOPENED_TOLD, UNPAID, Order, Product, StoreError, StoreRepository, Topup, User, coupon_price, ctv_price, promo_price, without_promo,
                          for_ctv, for_own)
from store.live_check import BUDGET_SEC, MuseChecker
from store.pricing import Markup
from store.fulfill import Fulfiller
from store.telegram_api import TelegramApi
from store.stars import StarsCheckout, financial_update
from store.suppliers import FATCAT, LABELS, MARKUP_TARGETS, extra_suppliers, label
from store.suppliers import icon as supplier_icon
from store.upstream import BuyResult, FatCatClient, UpstreamError, retail_price
from toolsauto.core.ai.use_cases import AIPurpose, AIUseCases

logger = logging.getLogger("store")
LOCK_PATH = "/tmp/store_bot.lock"
QUICK_QUANTITIES = (2, 3, 5, 10)  # mua 1 có nút riêng
BEST_SELLERS = 3
PRICE_PAGE = 10  # số chỗ giá lệch mỗi màn
FILL_PAGE = 8  # số cặp gợi ý ghép nguồn mỗi màn (giữ tin dưới 4096 ký tự)
QUICK_TOPUPS = (50_000, 100_000, 200_000, 500_000, 1_000_000)
RETRY_EVERY_SEC = 10  # FatCat khuyên gọi lại cùng request_id sau khoảng 10 giây
RETRY_AFTER_SEC = 40  # đơn mới để luồng mua xử lý trước, quá mốc này luồng nền mới gọi lại
STUCK_ALERT_SEC = 15 * 60
WORKING_CHECK_SEC = 180  # đơn nguồn làm tay: hỏi lại mỗi 3 phút, mỗi lượt tối đa ngần này đơn (MITA cho 30 lượt / phút)
WORKING_PER_ROUND = 10
WORKING_LATE_SEC = 24 * 3600
ASK_OK_SEC = 24 * 3600  # shop xác nhận còn hàng: khách mua được trong chừng này (cleanup_state dọn cùng mốc)
ASK_GAP_SEC = 30 * 60  # đã hỏi / vừa báo hết: chờ chừng này mới hỏi lại được
EDIT_FIELDS = {"en": "name", "ed": "description", "ew": "contact_note"}  # nút a:<mã>:<món> → cột được sửa
ANNOUNCE_GAP_SEC = 24 * 3600  # mỗi món tự báo «hàng mới» tối đa 1 lần / ngày (cleanup_state dọn mốc cùng thời hạn)
BROADCAST_DELAY_SEC = 0.05  # ~20 tin/giây, dưới giới hạn 30 tin/giây của Telegram
MARKUP_DAYS = 30  # xem trước dòng tăng giá theo số món bán trong 30 ngày qua
CTV_REQUEST_GAP_SEC = 24 * 3600  # link ?start=ctv: mỗi khách 1 yêu cầu / ngày
CALLBACK_GAP_SEC = 24 * 3600  # /supportadmin: mỗi khách 1 lần/ngày
WAITING_FUNDS_CHECK_SEC = 30  # có đơn chờ ví: đọc số dư FatCat mỗi 30 giây (GET, không trừ tiền)
TOPUP_REUSE_SEC = msg.TOPUP_VALID_MIN * 60  # bấm QR lại cùng món / cùng số tiền khi mã còn hạn → dùng lại mã cũ
TOPUP_MANUAL_EXPIRE_SEC = msg.TOPUP_MANUAL_HOURS * 3600  # shop xác nhận tay: giữ mã và nút ✅ đủ lâu để admin bấm
TOPUP_EXPIRE_SEC = msg.TOPUP_VALID_MIN * 60  # mã nạp tự huỷ sau 5 phút (chủ bot chọn 13/11: khách trả thường < 5 phút)
WAITING_REFUND_SEC = 6 * 3600  # đơn chờ ví quá 6 giờ (admin chưa nạp) → tự hoàn về ví khách
MAX_TOPUP_VND = 50_000_000
SEND_RETRY_SEC = 2
RETRY_BUDGET_SEC = 60  # mỗi vòng nền gọi lại FatCat tối đa ~60 giây (mỗi lượt có thể chờ 40 giây)
CLEANUP_EVERY_SEC = 3600
# Mã nạp đã cộng tiền mà bước sau đó (báo khách, tự mua) chưa xong (PLAN-261):
LOST_TOPUP_WAIT_SEC = 180       # chờ bấy lâu rồi mới coi là bị dừng giữa chừng (bước đó bình thường dưới 1 phút)
LOST_TOPUP_AUTO_SEC = 30 * 60   # trong khoảng này thì tự làm nốt; lâu hơn chỉ báo admin
LOST_TOPUP_STALE_SEC = 24 * 3600
ORDER_PAGE = 8  # số đơn mỗi trang ở «Đơn của shop»
COPY_MAX_CHARS = 3_900  # Telegram nhận tối đa 4.096 ký tự một tin; dài hơn thì gửi file
PRODUCT_PAGE = 10  # số món mỗi trang trong danh sách quản lý
MARKUP_GONE = "Món này không phải hàng lấy từ nguồn đang bán."
PURCHASE_STALE_SEC = 5 * 60  # lệnh mua nguồn thêm tối đa ~100 giây; quá 5 phút là tiến trình đã chết giữa chừng


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def button(text: str, data: str, icon_id: str | None = None, style: str | None = None) -> dict:
    """icon_id: logo hãng (custom_emoji_id) hiện trước chữ trên nút. style: danger (đỏ) / success (xanh lá) / primary."""
    result = {"text": text, "callback_data": data}
    if style:
        result["style"] = style
    if icon_id:
        result["icon_custom_emoji_id"] = icon_id
    return result


def keyboard(*rows: list[dict]) -> dict:
    return {"inline_keyboard": [row for row in rows if row]}


def main_menu(is_admin: bool) -> dict:
    """Bàn phím menu dưới ô chat (reply keyboard), không mất khi cuộn tin cũ. Không bật `is_persistent`: ẩn rồi thì
    giữ ẩn (bấm biểu tượng ⌨️ cạnh ô nhập để mở lại) — chủ bot không muốn menu tự bật lên mỗi lần đóng bàn phím."""
    rows = [
        [{"text": msg.MENU_SHOP}],
        [{"text": msg.MENU_ORDERS}, {"text": msg.MENU_ACCOUNT}],
        [{"text": msg.MENU_SUPPORT}],
    ]
    if is_admin:
        rows[-1].append({"text": msg.MENU_ADMIN})
    return {"keyboard": rows, "resize_keyboard": True, "input_field_placeholder": msg.MENU_PLACEHOLDER}


class StoreBot:
    def __init__(self, settings: Settings, repo: StoreRepository, telegram: TelegramApi, bot_username: str,
                 fulfiller: Fulfiller | None = None, executor: Executor | None = None):
        self.settings = settings
        self.repo = repo
        self.tg = telegram
        self.bot_username = bot_username
        self.fulfiller = fulfiller or Fulfiller(repo, None)
        self.standin = standin.StandIn(repo)
        self.upsell = upsell.Upsell(repo)
        self._told: dict[int, set[int]] = {}  # {món: khách vừa được báo riêng}, khỏi nhắn trùng tin «hàng mới» chung
        # Gọi FatCat có thể mất tới 40 giây: chạy ở luồng riêng để vòng nhận tin không bị đứng.
        self.executor = executor or ThreadPoolExecutor(max_workers=4, thread_name_prefix="fulfill")
        # Nhắn «hàng mới về» cho từng khách chạy luồng RIÊNG: dùng chung 4 luồng lấy hàng thì vài đợt báo hàng
        # chiếm hết luồng, khách vừa trả tiền phải chờ báo xong mới được lấy hàng FatCat.
        self.broadcast_executor = executor or ThreadPoolExecutor(max_workers=1, thread_name_prefix="broadcast")
        # Nhiều món về cùng lúc thì gửi lần lượt, không chạy song song vượt giới hạn tốc độ Telegram.
        self._broadcast_lock = threading.Lock()
        self._working_checked, self._working_cursor = -float(WORKING_CHECK_SEC), 0
        self._restock_waiting: dict[int, int] = {}  # {số món: số hàng thêm} chờ báo khách, gộp chung một tin (PLAN-274)
        self._restock_lock = threading.Lock()
        self._funds_checked = 0.0
        self._reserve_told: set[reserve.Refused] = set()  # file dự trữ lỗi đã báo admin
        self.checker = MuseChecker(settings.muse_check_proxy) if settings.muse_check_proxy else None
        self._unchecked_told = float("-inf")  # lần gần nhất báo admin không kiểm được acc
        self._retry_cursor = 0  # id đơn gọi lại gần nhất: vòng sau đi tiếp từ đây, không đơn nào bị bỏ đói
        # Chat AI: tắt mặc định (test); main() bật. generate=None → AIUseCases (Xingchi + 9Router fallback).
        self.chat_ai_enabled = False
        self.chat_generate = None
        self.load_icons()
        self.stars = StarsCheckout(self)

    # ---------- tiện ích ----------

    def load_icons(self) -> None:
        """Nạp logo hãng admin đã gắn (state `icon:<hãng>`) cho messages dùng."""
        msg.CUSTOM_ICONS.clear()
        for brand in msg.BRANDS:
            emoji_id = self.repo.get_state(f"icon:{brand.key}")
            if emoji_id:
                msg.CUSTOM_ICONS[brand.key] = emoji_id

    def is_admin(self, user_id: int) -> bool:
        return user_id in self.settings.admin_ids

    def _show(self, chat_id: int, message_id: int | None, html: str, markup: dict | None = None) -> None:
        if message_id is None or not self.tg.edit_message_text(chat_id, message_id, html, markup):
            self.tg.send_message(chat_id, html, markup)

    def _await(self, user_id: int) -> dict | None:
        raw = self.repo.get_state(f"await:{user_id}")
        return json.loads(raw) if raw else None

    def _set_await(self, user_id: int, kind: str, **data) -> None:
        self.repo.set_state(f"await:{user_id}", json.dumps({"kind": kind, **data}))

    def _clear_await(self, user_id: int) -> None:
        self.repo.delete_state(f"await:{user_id}")

    def sepay_auto(self) -> bool:
        return sepay.auto(self.settings, self.repo)

    def notify_admins(self, html: str, markup: dict | None = None, quiet: bool = False) -> list[list[int]]:
        """Gửi tin cho mọi admin. Trả [[chat_id, message_id], …] của tin gửi được (để sửa lại về sau)."""
        sent = []
        for admin_id in self.settings.admin_ids:
            message_id = self.tg.send_message(admin_id, html, markup, disable_notification=quiet)
            if message_id:
                sent.append([admin_id, message_id])
        return sent

    def close_topup_notice(self, topup: Topup | None, *, balance_after_credit: int | None = None,
                           balance_now: int | None = None, buy_note: str | None = None) -> bool:
        """Mã nạp đã xong (cộng / huỷ / hết hạn): sửa tin «Yêu cầu nạp» của admin — ghi kết quả, bỏ nút ✅ ❌.
        Trả False nếu mã này không có tin lưu lại (mã cũ)."""
        raw = self.repo.get_state(f"topup_msg:{topup.id}") if topup else None
        if not raw:
            return False
        self.repo.delete_state(f"topup_msg:{topup.id}")
        product = self.repo.get_product(topup.intent_product_id) if topup.intent_product_id else None
        product_total = None
        if topup.intent_unit_price is not None and topup.intent_quantity:
            product_total = topup.intent_unit_price * topup.intent_quantity + topup.intent_extra
        html = (msg.admin_topup(topup, self.repo.get_user(topup.user_id), self.sepay_auto(),
                                product.name if product else None)
                + "\n\n" + msg.topup_outcome(topup, balance_after_credit=balance_after_credit,
                                             balance_now=balance_now,
                                             product_name=product.name if product else None,
                                             product_total=product_total, buy_note=buy_note))
        for chat_id, message_id in json.loads(raw):
            if self.tg.edit_message_text(chat_id, message_id, html):
                continue
            time.sleep(SEND_RETRY_SEC)
            if not self.tg.edit_message_text(chat_id, message_id, html):
                # Telegram treo / lỗi 2 lần: tin cũ còn nút ✅ ❌ như chưa xử lý → gửi tin mới ghi kết quả.
                logger.warning("[Store] sửa tin nạp #%s cho admin %s lỗi, gửi tin mới", topup.id, chat_id)
                self.tg.send_message(chat_id, html)
        return True

    def _buy_url(self, product_id: int) -> str:
        return f"https://t.me/{self.bot_username}?start=buy_{product_id}"

    # ---------- vào ----------

    def handle_update(self, update: dict) -> None:
        if "pre_checkout_query" in update:
            self.stars.precheckout(update["pre_checkout_query"])
        elif "callback_query" in update:
            self._on_callback(update["callback_query"])
        elif "message" in update:
            self._on_message(update["message"])

    def _source_label(self, source: str) -> str:
        """Mã nguồn web (u…) → tên chiến dịch dễ đọc cho tin admin; nguồn thường giữ nguyên."""
        found = self.repo.campaign(source) if CAMPAIGN_CODE_RE.fullmatch(source) else None
        if not found:
            return source
        return " / ".join(found[k] for k in ("utm_source", "utm_medium", "utm_campaign") if found.get(k))

    def _on_message(self, message: dict) -> None:
        chat = message.get("chat") or {}
        sender = message.get("from") or {}
        # Financial service messages are bound to the private recipient chat;
        # optional sender metadata must not cause a valid refund/receipt to be dropped.
        if chat.get("type") == "private" and type(chat.get("id")) is int and chat["id"] > 0:
            if "successful_payment" in message:
                self.stars.payment(message)
                return
            if "refunded_payment" in message:
                self.stars.refunded(message)
                return
        if chat.get("type") != "private" or not sender.get("id"):
            return
        is_new = self.repo.get_user(sender["id"]) is None
        user = self.repo.touch_user(sender["id"], sender.get("username"), sender.get("first_name"))
        chat_id = chat["id"]
        text = (message.get("text") or "").strip()
        announced = False

        def announce(source: str | None = None) -> None:
            nonlocal announced
            if announced or not is_new or self.is_admin(user.user_id):
                return
            announced = True
            try:
                self.notify_admins(msg.admin_new_user(user, self.repo.stats()["users"], source), quiet=True)
            except Exception:
                logger.exception("[Store] báo khách mới %s lỗi", user.user_id)

        if text.startswith("/"):
            command, _, arg = text.partition(" ")
            command = command.split("@")[0].lower()
            if command in {"/start", "/menu"}:
                self._clear_await(user.user_id)
                payload = arg.strip()
                product_id = None
                source = payload.lower()
                if payload.startswith("buy_"):
                    # Additive campaign link; legacy buy_<id> still records the channel source.
                    source = ""
                    match = re.fullmatch(r"buy_([0-9]+)(?:_([a-z0-9_]{1,32}))?", payload) if len(payload) <= 64 else None
                    if match:
                        candidate = int(match[1])
                        if 0 < candidate <= 2**63 - 1:  # SQLite INTEGER range; untrusted /start input.
                            product_id = candidate
                            source = match[2] or "kenh"
                if CAMPAIGN_CODE_RE.fullmatch(source):  # PLAN-260: link web mang mã nguồn UTM của phiên
                    self.repo.record_campaign_open(user.user_id, source, product_id)
                if is_new and re.fullmatch(r"[a-z0-9_]{1,32}", source):
                    self.repo.record_source(user.user_id, source)
                    announce(self._source_label(source))
                else:
                    announce()
                if source == "ctv" and not self.is_admin(user.user_id):
                    self.request_ctv(chat_id, user)
                    return
                if product_id is not None:
                    # Opening a link only shows the product; purchase/QR still require customer actions.
                    if not self.repo.get_state(f"menu_sent:{user.user_id}"):
                        self.send_welcome(chat_id, user)
                    self.show_product(chat_id, None, user, product_id)
                else:
                    self.send_welcome(chat_id, user)
                    if is_new:  # PLAN-172 T1: khách mới vào thẳng danh sách món (trước: trang chủ «Số dư 0đ», 46/76 bỏ đi)
                        self.show_shop(chat_id, None, user)
                    else:
                        self.show_home(chat_id, None, user)
                return
            announce()
            if command == "/stars":
                self.stars.own_orders(chat_id)
                return
            if command in {"/support", "/paysupport"}:
                self._clear_await(user.user_id)
                self.show_support(chat_id, None)
                return
            if command == "/supportadmin":
                self._clear_await(user.user_id)
                self.request_callback(chat_id, user)
                return
            if command == "/huy":
                self._clear_await(user.user_id)
                self.tg.send_message(chat_id, "Đã huỷ.", keyboard([button("🏠 Trang chủ", "home")]))
                return
            if command == "/admin" and self.is_admin(user.user_id):
                self._clear_await(user.user_id)
                self.show_admin(chat_id, None)
                return

        announce()
        menu = {
            msg.MENU_SHOP: lambda: self.show_shop(chat_id, None, user),
            msg.MENU_ACCOUNT: lambda: self.show_account(chat_id, None, user),
            msg.MENU_ORDERS: lambda: self.show_orders(chat_id, None, user),
            msg.MENU_SUPPORT: lambda: self.show_support(chat_id, None),
        }
        if self.is_admin(user.user_id):
            menu[msg.MENU_ADMIN] = lambda: self.show_admin(chat_id, None)
        menu_action = menu.get(msg.MENU_OLD.get(text, text))
        if menu_action is not None:
            self._clear_await(user.user_id)
            menu_action()
            return

        pending = self._await(user.user_id)
        if pending:
            document = message.get("document")
            if document and pending["kind"] == "stock" and self.is_admin(user.user_id):
                self._stock_from_document(chat_id, user, pending, document)
                return
            if document and pending["kind"] == "supply" and self.is_admin(user.user_id):
                data = self.tg.download_file(document["file_id"])
                if data is None:
                    self.tg.send_message(chat_id, "Không tải được file (tối đa 2 MB).")
                else:
                    self._supply_goods(chat_id, user, pending, data.decode("utf-8-sig", errors="replace"))
                return
            if pending["kind"] == "icon" and self.is_admin(user.user_id) and not text.startswith("/"):
                self._set_icon(chat_id, user, pending, message)
                return
            if text and not text.startswith("/"):
                self._on_input(chat_id, user, pending, text)
                return
        self._on_free_text(chat_id, user, text)

    def _on_free_text(self, chat_id: int, user: User, text: str) -> None:
        """Khách gõ chữ tự do: gõ tên món thì ra món; câu hỏi thì AI trả lời kèm nút món được nhắc; còn lại về trang chủ."""
        if not text or text.startswith("/"):
            self.show_home(chat_id, None, user)
            return
        found, exact = msg.search([p for p in self.shop_products(user) if not self.stars.selected(p.id)], text)
        if not exact and self._chat_ai_ready(user.user_id, text):
            self._chat_ai(chat_id, user, text, found)
        elif found:
            self._show_found(chat_id, text, found)
        else:
            self.show_home(chat_id, None, user)

    def _show_found(self, chat_id: int, text: str, found: list[Product]) -> None:
        self.tg.send_message(chat_id, msg.search_result(text, len(found)), keyboard(
            *self._product_rows(found[:msg.SEARCH_MAX]), [button("🛒 Mọi món", "shop"), button("🏠 Trang chủ", "home")]))

    def _chat_ai_ready(self, user_id: int, text: str) -> bool:
        """Tin chữ có nội dung, AI bật, chưa tắt tay, khách chưa nhận câu AI trong COOLDOWN."""
        if not self.chat_ai_enabled or not chat_ai.worth_asking(text) or self.repo.get_state(chat_ai.OFF_KEY):
            return False
        last = self.repo.get_state(chat_ai.LAST_PREFIX + str(user_id))
        if last:
            try:
                if datetime.now(timezone.utc) - datetime.fromisoformat(last) < chat_ai.COOLDOWN:
                    return False
            except ValueError:
                pass
        self.repo.set_state(chat_ai.LAST_PREFIX + str(user_id), datetime.now(timezone.utc).isoformat())
        return True

    def _chat_ai(self, chat_id: int, user: User, text: str, found: list[Product]) -> None:
        """Gửi WORKING ngay; AI chạy luồng fulfill để vòng poll không đứng."""
        self.tg.send_message(chat_id, chat_ai.WORKING, keyboard([button("🛒 Mua hàng", "shop"),
                                                                  button("🏠 Trang chủ", "home")]))
        self.executor.submit(self._chat_ai_deliver, chat_id, user, text, found)

    def _chat_ai_deliver(self, chat_id: int, user: User, text: str, found: list[Product]) -> None:
        try:
            catalog = [p.name for p in self.repo.list_products()[:12]]
        except Exception:
            catalog = []
        try:
            closed = self.closed_note()
        except Exception:
            closed = None
        answer = chat_ai.answer(
            text,
            shop_name=self.settings.shop_name,
            catalog=catalog,
            closed_note=closed,
            generate=self.chat_generate,
        )
        if answer:
            self.tg.send_message(chat_id, answer, keyboard(*self._product_rows(found[:3]), [button("🛒 Mua hàng", "shop"),
                                                                                            button("🏠 Trang chủ", "home")]))
        elif found:
            self._show_found(chat_id, text, found)
        else:
            self.show_home(chat_id, None, self.repo.get_user(user.user_id) or user)

    def _on_callback(self, query: dict) -> None:
        sender = query.get("from") or {}
        message = query.get("message") or {}
        data = query.get("data") or ""
        if not sender.get("id") or not message:
            return
        user = self.repo.touch_user(sender["id"], sender.get("username"), sender.get("first_name"))
        chat_id = message["chat"]["id"]
        message_id = message["message_id"]
        parts = data.split(":")
        answer: str | None = None
        alert = False
        try:
            if parts[0] in {"a", "spl", "ctvp", "uno", "sti", "kma", "cpn", "odl", "odv", "frc"} or data in {"ctv", "ctvn", "ctvt", "ctvta", "adm", "aups", "agf", "agp", "agc", "akm", "aset", "apf", "aof", "ap", "apn", "ak", "akn", "at", "aa", "as", "acf", "acf1", "acf7", "acf30", "acf0", "axn", "axl", "avn", "avl", "al", "aso", "async", "abt", "aic", "amk", "amp",
                                               "ahr", "ahc", "aho", "ahs", "ahx", "afg", "afy", "apc"}:
                if not self.is_admin(user.user_id):
                    answer = "Không có quyền."
                else:
                    answer = self._on_admin_callback(chat_id, message_id, user, data, parts)
            else:
                answer, alert = self._on_customer_callback(chat_id, message_id, user, data, parts)
        finally:
            self.tg.answer_callback(query.get("id", ""), answer, alert)

    # ---------- khách ----------

    def _on_customer_callback(self, chat_id: int, message_id: int, user: User, data: str,
                              parts: list[str]) -> tuple[str | None, bool]:
        if data == "rd":  # nút nhắc đọc mô tả: chỉ hiện lời nhắc, số lượng khách đang gõ dở vẫn giữ
            return msg.READ_ALERT, True
        self._clear_await(user.user_id)
        if data == "home":
            self.show_home(chat_id, message_id, user)
        elif data == "shop":
            self.show_shop(chat_id, message_id, user)
        elif parts[0] == "cat":
            self.show_category(chat_id, message_id, user, parts[1], sold_out=parts[2:] == ["o"])
        elif parts[0] == "p":
            self.show_product(chat_id, message_id, user, int(parts[1]))
        elif parts[0] == "wt":
            product = self.repo.get_product(int(parts[1]))
            if product is None or not product.active:
                return "Sản phẩm này hiện không bán.", True
            hoping = waitlist.toggle(self.repo, product.id, user.user_id)
            self.show_product(chat_id, message_id, user, product.id)
            return (msg.WAIT_SAVED if hoping else msg.WAIT_DROPPED), hoping
        elif parts[0] == "ask":
            return self.ask_stock(chat_id, message_id, user, int(parts[1]))
        elif parts[0] in {"pd", "pdc", "pdq"}:
            return self.pay_debt(chat_id, message_id, user, int(parts[1]), parts[0])
        elif parts[0] in {"xbuy", "xagree"}:
            if chat_id != user.user_id:
                return "Vui lòng thanh toán trong chat riêng với bot.", True
            expected = 3 if parts[0] == "xagree" else 2
            if len(parts) != expected or not parts[1].isdigit() or not 0 < int(parts[1]) <= 2**63 - 1:
                return "Yêu cầu thanh toán không hợp lệ.", True
            self.stars.invoice(user.user_id, int(parts[1]), consent=parts[2] if expected == 3 else None)
        elif parts[0] == "xs":
            self.stars.own_order(user.user_id, parts[1])
        elif parts[0] == "q":
            self.show_confirm(chat_id, message_id, user, int(parts[1]), int(parts[2]))
        elif parts[0] == "qx":
            product = self.repo.get_product(int(parts[1]))
            if product:
                self._set_await(user.user_id, "qty", pid=product.id)
                self._show(chat_id, message_id, msg.ask_quantity(product, self.settings.max_order_quantity),
                           keyboard([button("⬅️ Quay lại", f"p:{product.id}")]))
        elif parts[0] == "bc":
            return self.do_buy(chat_id, message_id, user, int(parts[1]), int(parts[2]), parts[3],
                               int(parts[4]) if len(parts) > 4 else None, parts[5] if len(parts) > 5 else None)
        elif parts[0] == "ci":
            product = self.product_for(user, int(parts[1]))
            if product is None or not product.on_sale or not product.needs or self.closed_note():
                self.show_product(chat_id, message_id, user, int(parts[1]))
            else:
                self.ask_customer_input(chat_id, message_id, user, product)
        elif parts[0] == "cpu":
            self._set_await(user.user_id, "coupon", pid=int(parts[1]), qty=int(parts[2]))
            self._show(chat_id, message_id, msg.ASK_COUPON, keyboard([button("⬅️ Quay lại", f"q:{parts[1]}:{parts[2]}")]))
        elif data == "top":
            self.show_topup_menu(chat_id, message_id, user)
        elif data == "sup":
            self.show_support(chat_id, message_id)
        elif parts[0] == "callme":
            self.request_callback(chat_id, user, int(parts[1]) if len(parts) > 1 else None)
        elif data == "wake":
            if not self.shop_status().closed:
                self.show_shop(chat_id, message_id, user)
                return "Shop đang mở, bạn đặt mua được rồi.", False
            self.repo.add_wake(user.user_id)
            return msg.WAKE_SAVED, True
        elif data == "noff":
            self.repo.set_notify(user.user_id, False)
            return msg.NOTIFY_OFF_DONE, True
        elif data == "ntog":
            self.repo.set_notify(user.user_id, user.notify_off)
            self.show_account(chat_id, message_id, self.repo.get_user(user.user_id))
        elif parts[0] == "bq":
            self.pay_by_qr(chat_id, message_id, user, int(parts[1]), int(parts[2]), parts[3] if len(parts) > 3 else None)
        elif parts[0] == "ta":
            self.create_topup(chat_id, user, int(parts[1]))
        elif parts[0] == "tv":
            topup = self.repo.get_topup(int(parts[1]))
            if topup is None or topup.user_id != user.user_id or topup.status != "pending":
                return "Mã này đã được xử lý hoặc đã huỷ.", True
            self.send_topup(chat_id, topup)
        elif parts[0] == "tu":
            topup = self.repo.get_topup(int(parts[1]))
            if topup is None or topup.user_id != user.user_id or not self.repo.cancel_topup(topup.id, "user"):
                return "Mã này đã được xử lý hoặc đã huỷ.", True
            self._show(chat_id, message_id, msg.TOPUP_CANCELLED_BY_USER, keyboard([button("🛒 Mua hàng", "shop")],
                                                                                    [button("🏠 Trang chủ", "home")]))
            self.close_topup_notice(self.repo.get_topup(topup.id))  # tin admin ghi «khách tự huỷ», bỏ nút
            return "Đã huỷ mã.", False
        elif data == "tx":
            self._set_await(user.user_id, "topup")
            self._show(chat_id, message_id, msg.ask_topup_amount(self.settings.min_topup_vnd),
                       keyboard([button("⬅️ Quay lại", "top")]))
        elif data in ("acc", "wal"):  # wal: nút Ví trên tin cũ
            self.show_account(chat_id, message_id, user)
        elif data == "ord":
            self.show_orders(chat_id, message_id, user)
        elif parts[0] == "ow":
            order = self.repo.cancel_waiting(int(parts[1]), user.user_id)
            if order is None:
                return "Đơn đã được lấy hàng hoặc đã huỷ trước đó.", True
            self._show(chat_id, message_id, msg.order_failed(order), keyboard([button("🛒 Sản phẩm", "shop")]))
            self.notify_admins(msg.admin_waiting_cancelled(order, user), quiet=True)
            return "Đã huỷ đơn, tiền đã về ví.", False
        elif parts[0] == "hd":  # hướng dẫn gửi thành tin mới, không sửa đè tin chứa hàng
            order = self.repo.get_order(int(parts[1]), user.user_id)
            product = self.repo.get_product(order.product_id) if order and order.items else None
            if product is None or msg.guide_button(product) is None:
                return "Chưa có hướng dẫn cho món này. Bấm ☎️ Hỗ trợ để hỏi shop.", True
            self.tg.send_message(chat_id, msg.order_guide(order, product), keyboard([button("☎️ Hỗ trợ", "sup")]))
        elif parts[0] == "up":  # nút mời món: mở thành tin mới, không sửa đè tin chứa hàng
            product_id = self.upsell.open(int(parts[1]), user.user_id)
            if product_id is None:
                return "Lời mời này không còn.", True
            self.show_product(chat_id, None, user, product_id)
        elif parts[0] == "o":
            order = self.repo.get_order(int(parts[1]), user.user_id)
            if order is None:
                return "Không tìm thấy đơn.", True
            if order.status == "shop":
                self.show_shop_order(chat_id, None, order)
                return None, False
            if order.status in (UNPAID, MADE):
                self.show_unpaid_order(chat_id, None, user, order)
                return None, False
            if order.status == "pending" and order.waiting_funds:
                return "Đơn đang chờ shop nhập hàng, có hàng bot gửi ngay.", True
            if order.status == "pending" and self.repo.unclear_call(order.id) is not None:
                return msg.ORDER_SLOW_TOAST, True
            if order.status == "pending" and order.customer_input:
                return "Nguồn đang nâng cấp cho bạn, thường 30 phút đến 24 giờ. Xong bot nhắn ngay.", True
            if order.status == "pending":
                return "Đơn đang lấy hàng, có hàng bot gửi ngay.", True
            if not order.items and not order.refunded:
                return f"Đơn {order.ref} đã đóng, bạn không bị trừ tiền.", True
            if not order.items:
                return f"Đơn {order.ref} không có hàng, đã hoàn {msg.vnd(order.refunded)}.", True
            self.send_items(chat_id, order)
        return None, False

    def show_home(self, chat_id: int, message_id: int | None, user: User) -> None:
        rows = [
            *self._product_rows(self._best_sellers(self.shop_products(user))),
            [button("🛒 Mua hàng", "shop")],
            [button("🧾 Đơn hàng", "ord"), button("👤 Ví & tài khoản", "acc")],
            [button("☎️ Hỗ trợ", "sup")],
        ]
        if self.is_admin(user.user_id):
            rows.append([button("⚙️ Quản lý shop", "adm")])
        self._show(chat_id, message_id, msg.home(self.settings.shop_name, user, self.closed_note()), keyboard(*rows))

    def send_welcome(self, chat_id: int, user: User) -> None:
        auto = self.sepay_auto()
        self.tg.send_message(chat_id, msg.welcome(self.settings.shop_name, auto), main_menu(self.is_admin(user.user_id)))
        self.repo.set_state(f"menu_sent:{user.user_id}", "1")

    def support_contacts(self) -> tuple[str, str]:
        telegram = self.settings.support_telegram
        if not telegram:
            admins = [self.repo.get_user(admin_id) for admin_id in sorted(self.settings.admin_ids)]
            telegram = next((f"@{a.username}" for a in admins if a and a.username), "")
        return telegram, self.settings.support_zalo

    def show_support(self, chat_id: int, message_id: int | None) -> None:
        self._show(chat_id, message_id, msg.support(*self.support_contacts()),
                   keyboard([button("🆘 Nhờ admin nhắn cho tôi", "callme")], [button("🏠 Trang chủ", "home")]))

    def show_shop_order(self, chat_id: int, message_id: int | None, order: Order) -> None:
        """Đơn khách đã trả, chờ shop làm (PLAN-226): mã đơn + nút mở chat với shop đã soạn sẵn mã."""
        telegram, zalo = self.support_contacts()
        name = telegram.removeprefix("https://t.me/").removeprefix("@").strip()
        chat = [{"text": msg.CONTACT_BUTTON, "url": f"https://t.me/{name}?text={quote(msg.contact_text(order))}"}] if name else []
        self._show(chat_id, message_id, msg.order_shop(order, telegram, zalo),
                   keyboard(chat, [button("🧾 Đơn hàng", "ord"), button("🏠 Trang chủ", "home")]))

    def _shop_order_rows(self, order: Order) -> list[list[dict]]:
        """Nút admin theo trạng thái đơn shop. Tin báo đơn mới và màn xem đơn dùng chung."""
        if order.status == "shop":
            return [[button("✅ Đã làm xong", f"a:od:{order.id}")],
                    [button("↩️ Huỷ, hoàn tiền vào ví", f"a:oq:{order.id}")]]
        if order.status == UNPAID:
            return [[button("✅ Đã làm xong, báo khách trả", f"a:od:{order.id}")],
                    [button("↩️ Huỷ đơn", f"a:oq:{order.id}")]]
        if order.status == MADE:
            return [[button("✅ Đã nhận tiền ngoài bot", f"a:op:{order.id}")],
                    [button("🔔 Nhắc khách trả", f"a:on:{order.id}")],
                    [button("🚫 Khách không trả, đóng đơn", f"a:ox:{order.id}")]]
        return []

    def show_admin_shop_order(self, chat_id: int, message_id: int | None, order: Order) -> None:
        self._show(chat_id, message_id, msg.admin_shop_order(
            order, self.repo.get_user(order.user_id), self.repo.order_expense(order.id)),
                   keyboard(*self._shop_order_rows(order), [button("⬅️ Đơn chờ shop", "aso")]))

    # ---------- đơn của shop (PLAN-270), chỉ đọc ----------
    # odl:<nhóm>:<trang>[:<khách>] danh sách · odv:<đơn>:<nhóm>:<trang>[:<khách>] chi tiết, phần đuôi là chỗ quay lại.

    def show_sold_orders(self, chat_id: int, message_id: int | None, group: str, page: int, user_id: int | None = None) -> None:
        group = group if group in msg.ORDER_GROUP_LABELS else "a"
        counts = self.repo.order_counts(user_id)
        pages = max((counts[group] + ORDER_PAGE - 1) // ORDER_PAGE, 1)
        page = min(max(page, 0), pages - 1)
        rows = self.repo.sold_orders(group, user_id, ORDER_PAGE, page * ORDER_PAGE)
        tail = f":{user_id}" if user_id is not None else ""
        picks = [button(r.order.ref, f"odv:{r.order.id}:{group}:{page}{tail}") for r in rows]
        tabs = [button(f"• {name} •" if key == group else f"{name} ({counts[key]})", f"odl:{key}:0{tail}")
                for key, name in msg.ORDER_GROUP_LABELS.items()]
        turn = [button("◀️ Mới hơn", f"odl:{group}:{page - 1}{tail}")] if page else []
        turn += [button("Cũ hơn ▶️", f"odl:{group}:{page + 1}{tail}")] if page < pages - 1 else []
        user = self.repo.get_user(user_id) if user_id is not None else None
        self._show(chat_id, message_id, msg.admin_sold_orders(rows, counts, group, page, pages, tuple(self.settings.admin_ids), user),
                   keyboard(picks[:4], picks[4:], turn, tabs[:2], tabs[2:],
                            [button("⬅️ Mọi khách", "odl:a:0")] if tail else [],
                            [button("🔎 Tìm đơn", "aof"), button("🔄 Làm mới", f"odl:{group}:{page}{tail}")],
                            [button("⬅️ Quản lý", "adm")]))

    def find_order(self, chat_id: int, user: User, text: str) -> None:
        """Mã shop, số đơn cũ hay mã nguồn đều được. Giữ chế độ tìm để gõ tiếp mã khác."""
        found = self.repo.find_orders(text)
        self._set_await(user.user_id, "findorder")
        if len(found) == 1:
            self.show_sold_order(chat_id, None, found[0].order.id, ["a", "0"])
            return
        self._show(chat_id, None, msg.admin_orders_found(text, len(found)), keyboard(
            *[[button(msg.order_button(r.order), f"odv:{r.order.id}:a:0")] for r in found],
            [button("⬅️ Đơn của shop", "odl:a:0")]))

    def show_sold_order(self, chat_id: int, message_id: int | None, order_id: int, back: list[str]) -> str | None:
        row = self.repo.sold_order(order_id)
        if row is None:
            return "Không tìm thấy đơn."
        order = row.order
        act = []
        if order.status in SHOP_OPEN_STATUSES:
            act = [button("🤝 Xử lý đơn này", f"a:oi:{order_id}")]
        elif order_id in self.repo.unclear_orders():
            act = [button("❓ Xử lý đơn này", f"a:uv:{order_id}")]
        mine = [button(msg.for_customer_button(order), f"frc:{order_id}")] if self.is_admin(order.user_id) else []
        self._show(chat_id, message_id, msg.admin_sold_order(row, self.is_admin(order.user_id)), keyboard(
            act, mine, self._same_customer_row(order, back),
            [button("⬅️ Danh sách đơn", "odl:" + ":".join(back))]))
        return None

    def _same_customer_row(self, order: Order, back: list[str]) -> list[dict]:
        """Đơn mua hộ: tìm theo tên khách, không theo ví admin. Khách không ghi tên thì không biết ai với ai."""
        if order.for_customer:
            return ([button("👤 Mọi đơn của khách này", f"frc:{order.id}:l")]
                    if order.for_customer != msg.FOR_CUSTOMER_NONAME else [])
        return [button("👤 Mọi đơn của khách này", f"odl:a:0:{order.user_id}")] if len(back) < 3 else []

    # ---------- mua hộ khách (PLAN-295) ----------
    # frc:<đơn> hỏi tên hoặc mở tin gửi khách · :s không ghi tên · :e đổi tên · :x bỏ đánh dấu · :l mọi đơn của khách
    # đó. Luôn gửi tin mới, không sửa đè tin đang chứa hàng.

    def _on_for_customer(self, chat_id: int, user: User, order_id: int, action: str) -> str | None:
        order = self.repo.get_order(order_id)
        if order is None:
            return "Không tìm thấy đơn."
        if not self.is_admin(order.user_id):
            return "Đơn này khách tự mua, đã tính cho khách rồi."
        if action == "x":
            self.repo.set_for_customer(order_id, None)
            self._show(chat_id, None, msg.for_customer_dropped(order),
                       keyboard([button("🤝 Mua hộ khách", f"frc:{order_id}")]))
        elif action == "l" and order.for_customer:
            found = self.repo.orders_for_same_customer(order.for_customer)
            self._show(chat_id, None, msg.for_customer_orders(order, len(found)), keyboard(
                *[[button(msg.order_button(r.order), f"odv:{r.order.id}:a:0")] for r in found],
                [button("⬅️ Đơn của shop", "odl:a:0")]))
        elif action == "s":
            self.save_for_customer(chat_id, user, order_id, msg.FOR_CUSTOMER_NONAME)
        elif action == "e" or not order.for_customer:
            self._set_await(user.user_id, "forcust", oid=order_id)
            self._show(chat_id, None, msg.ask_for_customer(order),
                       keyboard([] if order.for_customer else [button("Không ghi tên", f"frc:{order_id}:s")]))
        else:
            self._send_for_customer(chat_id, order)
        return None

    def save_for_customer(self, chat_id: int, user: User, order_id: int, name: str) -> None:
        name = " ".join(name.split())[:msg.FOR_CUSTOMER_MAX].strip()
        self._clear_await(user.user_id)
        self.repo.set_for_customer(order_id, name)
        logger.info("[Store] admin:%s ghi đơn %s là mua hộ khách", user.user_id, order_id)
        self._send_for_customer(chat_id, self.repo.get_order(order_id))

    def _send_for_customer(self, chat_id: int, order: Order) -> None:
        self._show(chat_id, None, msg.for_customer_saved(order), keyboard(
            [button("✏️ Đổi tên", f"frc:{order.id}:e"), button("↩️ Anh tự mua", f"frc:{order.id}:x")]))
        if not order.items:
            return
        text = msg.for_customer_text(order, self.repo.get_product(order.product_id))
        if len(text) <= COPY_MAX_CHARS:
            self.tg.send_message(chat_id, f"<pre>{msg.esc(text)}</pre>")
        else:
            self.tg.send_document(chat_id, f"don_{order.ref}.txt", text.encode("utf-8"), f"📋 Tin gửi khách, đơn {order.ref}")

    def _close_shop_order(self, chat_id: int, message_id: int, order_id: int, done: bool,
                          by: str) -> str:
        order, newly = self.repo.close_shop_order(order_id, done, by)
        if order is None:
            return "Không tìm thấy đơn."
        self.show_admin_shop_order(chat_id, message_id, order)
        if not newly:
            return "Đơn này đã chốt trước đó."
        if order.status == MADE:  # đơn trả sau vừa làm xong: gửi khách số phải trả kèm nút thanh toán
            sent = self.send_debt_notice(order)
            return "Đã báo khách thanh toán." if sent else "Đã lưu, nhưng không nhắn được cho khách (có thể khách đã chặn bot)."
        self.tg.send_message(order.user_id, msg.order_shop_closed(order), keyboard([button("🏠 Trang chủ", "home")]))
        if not done and not order.refunded:
            return "Đã huỷ đơn, bot đã báo khách."
        return "Đã chốt đơn, bot đã báo khách." if done else "Đã hoàn tiền vào ví khách."

    # ---------- đơn làm trước trả sau (PLAN-264) ----------

    def _unpaid_markup(self, order: Order, balance: int) -> dict:
        telegram, _ = self.support_contacts()
        name = telegram.removeprefix("https://t.me/").removeprefix("@").strip()
        chat = [{"text": msg.CONTACT_BUTTON, "url": f"https://t.me/{name}?text={quote(msg.contact_text(order))}"}] if name else []
        pay = button(f"💳 Thanh toán đơn {order.ref}" if order.status == MADE else "💳 Trả trước cũng được", f"pd:{order.id}")
        rows = [[pay], chat] if order.status == MADE else [chat, [pay]]
        return keyboard(*rows, [button("🧾 Đơn hàng", "ord"), button("🏠 Trang chủ", "home")])

    def show_unpaid_order(self, chat_id: int, message_id: int | None, user: User, order: Order) -> None:
        self._show(chat_id, message_id, msg.order_unpaid(order, *self.support_contacts(), user.balance),
                   self._unpaid_markup(order, user.balance))

    def send_debt_notice(self, order: Order) -> bool:
        """Nhắn khách đơn trả sau đang chờ thanh toán (lúc shop làm xong, hoặc admin bấm nhắc)."""
        user = self.repo.get_user(order.user_id)
        balance = user.balance if user else 0
        return bool(self.tg.send_message(order.user_id, msg.order_unpaid(order, *self.support_contacts(), balance),
                                         self._unpaid_markup(order, balance)))

    def open_pay_later(self, chat_id: int, message_id: int, product_id: int, user_id: int) -> str:
        """Admin mở đơn trả sau cho khách vừa hỏi hàng (đã chốt với khách qua chat). Không trừ ví khách."""
        target = self.repo.get_user(user_id)
        product = self.product_for(target, product_id) if target else None
        if product is None or not product.pay_later or self.asked(product_id, user_id) != "ok":
            return "Không mở được: món không còn ở chế độ trả sau, hoặc lần xác nhận còn hàng đã quá 24 giờ / đã mở đơn rồi."
        try:
            order = self.repo.open_unpaid_order(user_id, product_id)
        except StoreError as exc:
            return msg.error_text(exc)
        self.repo.delete_state(f"ask:{product_id}:{user_id}")  # mỗi lần xác nhận dùng cho một đơn
        self.show_admin_shop_order(chat_id, message_id, order)
        if order.replayed:
            return f"Khách đang có đơn {order.ref} chưa trả của món này."
        sent = self.send_debt_notice(order)
        return (f"Đã mở đơn {order.ref}, bot đã báo khách." if sent
                else f"Đã mở đơn {order.ref}, nhưng không nhắn được cho khách (có thể khách đã chặn bot).")

    def pay_debt(self, chat_id: int, message_id: int | None, user: User, order_id: int,
                 step: str) -> tuple[str | None, bool]:
        """pd: màn thanh toán · pdc: trừ ví · pdq: QR đúng số còn thiếu (tiền về là bot tự trả đơn)."""
        order = self.repo.get_order(order_id, user.user_id)
        if order is None:
            return "Không tìm thấy đơn.", True
        if order.status not in (UNPAID, MADE):
            return "Đơn này đã thanh toán hoặc đã đóng.", True
        missing = order.total - user.balance
        if step == "pdc" and missing <= 0:
            return self._settle_debt(chat_id, message_id, user, order_id)
        if step == "pdq" and missing > 0 and self.settings.bank is not None:
            self.create_topup(chat_id, user, missing, debt_order=order)
            return None, False
        first = ([button(msg.pay_debt_button(order, user.balance), f"pdc:{order.id}")] if missing <= 0
                 else [button(msg.pay_debt_button(order, user.balance), f"pdq:{order.id}")] if self.settings.bank is not None
                 else [button("💰 Nạp tiền", "top")])
        self._show(chat_id, message_id, msg.order_unpaid(order, *self.support_contacts(), user.balance),
                   keyboard(first, [button("🧾 Đơn hàng", "ord"), button("🏠 Trang chủ", "home")]))
        return None, False

    def _settle_debt(self, chat_id: int, message_id: int | None, user: User, order_id: int) -> tuple[str | None, bool]:
        try:
            order, newly = self.repo.pay_shop_debt(order_id, user.user_id)
        except StoreError as exc:
            return msg.error_text(exc), True
        if order is None or not newly:
            return "Đơn này đã thanh toán hoặc đã đóng.", True
        self._show(chat_id, message_id, msg.order_debt_paid(order), keyboard([button("🏠 Trang chủ", "home")]))
        self.notify_admins(msg.admin_debt_paid(order, user), keyboard(*self._shop_order_rows(order)))
        return f"Đã thanh toán đơn {order.ref}.", False

    def request_callback(self, chat_id: int, user: User, product_id: int | None = None) -> None:
        last = float(self.repo.get_state(f"callme:{user.user_id}") or 0)
        if time.time() - last < CALLBACK_GAP_SEC:
            self.tg.send_message(chat_id, msg.CALLBACK_ALREADY)
            return
        self.repo.set_state(f"callme:{user.user_id}", str(time.time()))
        self.notify_admins(msg.admin_callback_request(user, self.repo.get_product(product_id) if product_id else None))
        self.tg.send_message(chat_id, msg.CALLBACK_DONE)

    def request_ctv(self, chat_id: int, user: User) -> None:
        """Link ?start=ctv: khách xin làm cộng tác viên, admin bấm duyệt. Mỗi khách 1 yêu cầu / ngày."""
        shop = keyboard([button("🛒 Mua hàng", "shop")])
        if user.ctv_bps:
            self.tg.send_message(chat_id, msg.ctv_welcome(user.ctv_bps), shop)
            return
        if time.time() - float(self.repo.get_state(f"ctvreq:{user.user_id}") or 0) < CTV_REQUEST_GAP_SEC:
            self.tg.send_message(chat_id, msg.CTV_REQUEST_WAIT, shop)
            return
        self.repo.set_state(f"ctvreq:{user.user_id}", str(time.time()))
        self.notify_admins(msg.admin_ctv_request(user, self.repo.buyer_stats(user.user_id)), keyboard(
            *self._ctv_levels(user), [button("❌ Từ chối", f"a:cvn:{user.user_id}")]))
        self.tg.send_message(chat_id, msg.CTV_REQUEST_SENT, shop)

    def shop_products(self, user: User) -> list[Product]:
        own = self.repo.own_units(user.user_id)
        return [for_own(for_ctv(p, user.ctv_bps), own.get(p.id)) for p in self.repo.list_products()]

    def product_for(self, user: User, product_id: int) -> Product | None:
        product = self.repo.get_product(product_id)
        return for_own(for_ctv(product, user.ctv_bps), self.repo.own_units(user.user_id).get(product_id)) if product else None

    def show_shop(self, chat_id: int, message_id: int | None, user: User) -> None:
        products = self.shop_products(user)
        groups = msg.by_category(products)
        grouped = len(products) >= msg.GROUP_FROM and len(groups) > 1
        if grouped:
            ready = [(c, items) for c, items in groups if any(map(msg.sellable, items))]
            cats = [button(msg.category_button(c, items), f"cat:{c.key}")
                    for c, items in ready + [g for g in groups if g not in ready]]
            rows = self._product_rows(self._best_sellers(products)) + [cats[i:i + 2] for i in range(0, len(cats), 2)]
        else:
            rows = self._product_rows(sorted(products, key=lambda p: not msg.sellable(p)))
        closed = self.closed_note()
        if closed:
            rows.insert(0, [button(msg.WAKE_BUTTON, "wake")])
        rows.append([button("🏠 Trang chủ", "home")])
        self._show(chat_id, message_id, msg.shop_list(products, closed, grouped, user.ctv_bps), keyboard(*rows))

    def _best_sellers(self, products: list[Product]) -> list[Product]:
        """Món bán chạy 30 ngày qua (không tính admin tự mua), còn hàng: khách bấm một lần là tới thẻ món."""
        sales = self.repo.sales_by_product(30, exclude=self.settings.admin_ids)
        found = [p for p in products if p.id in sales and msg.sellable(p)]
        return sorted(found, key=lambda p: -sales[p.id][0])[:BEST_SELLERS]

    def show_category(self, chat_id: int, message_id: int | None, user: User, key: str, sold_out: bool = False) -> None:
        """Mặc định chỉ hiện món còn hàng; món hết nằm sau một nút riêng (`cat:<nhóm>:o`)."""
        found = next(((c, items) for c, items in msg.by_category(self.shop_products(user)) if c.key == key), None)
        if found is None:  # nút cũ, nhóm không còn món nào
            self.show_shop(chat_id, message_id, user)
            return
        category, items = found
        ready, out = [p for p in items if msg.sellable(p)], [p for p in items if not msg.sellable(p)]
        sold_out = bool(out) and (sold_out or not ready)
        closed = self.closed_note()
        shown = out if sold_out else ready
        funds = self._all_funds()
        slow = any(self.restocking(p, funds) for p in shown)
        self._show(chat_id, message_id, msg.category_list(category, closed, user.ctv_bps, sold_out, shown, slow), keyboard(
            [button(msg.WAKE_BUTTON, "wake")] if closed else [],
            *self._product_rows(shown),
            [button(f"🗄 Món đang hết ({len(out)})", f"cat:{key}:o")] if out and not sold_out else [],
            [button(f"⬅️ {category.label}", f"cat:{key}") if sold_out and ready else button("⬅️ Các nhóm", "shop"),
             button("🏠 Trang chủ", "home")]))

    def _back_to_list(self, product: Product) -> dict:
        """Nút lùi từ thẻ món: về nhóm của món khi shop đang chia nhóm, không thì về danh sách chung."""
        products = self.repo.list_products()
        if len(products) >= msg.GROUP_FROM and len(msg.by_category(products)) > 1:
            category = msg.category_of(product.name)
            return button(f"⬅️ {category.label}", f"cat:{category.key}")
        return button("⬅️ Mua hàng", "shop")

    def _product_rows(self, products: list[Product]) -> list[list[dict]]:
        funds, tags = self._all_funds(), msg.twin_tags(products)
        return [[button((f"{p.name} · {self.settings.stars_price_xtr} Stars" if self.stars.offer_ready(p.id)
                         else f"{p.name} · Stars tạm đóng") if self.stars.selected(p.id)
                        else msg.product_button(p, self.restocking(p, funds), tags.get(p.id, "")), f"p:{p.id}", msg.icon_id(p.name))]
                for p in products]

    def show_product(self, chat_id: int, message_id: int | None, user: User, product_id: int) -> None:
        if self.stars.selected(product_id):
            product = self.product_for(user, product_id)
            if product is None or not product.on_sale:
                self._show(chat_id, message_id, "Sản phẩm này hiện không bán.")
                return
            ready = self.stars.offer_ready(product_id) and not self.closed_note()
            text = msg.esc(product.name)
            if ready:
                text += f"\nThanh toán: {self.settings.stars_price_xtr} Stars / 1 sản phẩm."
                text += "\nĐiều kiện: " + msg.esc(self.settings.stars_terms_ref)
            else:
                text += "\nThanh toán Stars đang tạm đóng. Đơn đã trả tiền vẫn được xử lý; xem lại bằng /stars."
            rows = [[button("⭐ Thanh toán Stars", f"xbuy:{product_id}")]] if ready else []
            rows.append([button("⬅️ Sản phẩm", "shop")])
            self._show(chat_id, message_id, text, keyboard(*rows))
            return
        product = self.product_for(user, product_id)
        if product is None or not product.on_sale:
            self._show(chat_id, message_id, "Sản phẩm này hiện không bán.",
                       keyboard(self._instead_row(user, product) if product else [],
                                self._wait_row(user, product) if product and product.active else [], [button("🛒 Xem sản phẩm khác", "shop")]))
            return
        quick, quick_note = self._admin_quick(chat_id, user, product)
        closed = self.closed_note()
        if closed:  # nghỉ: xem được món, không có nút số lượng / không chờ gõ số
            self._show(chat_id, message_id, msg.product_detail(product, user.balance, closed=closed) + quick_note,
                       keyboard([button(msg.WAKE_BUTTON, "wake")], *quick,
                                [self._back_to_list(product), button("💰 Nạp tiền", "top")]))
            return
        self.repo.mark_step(user.user_id, "product", f"{product.id}@{_now_iso()}")
        if product.contact_only:
            asked = self.asked(product.id, user.user_id)
            first = (self._contact_buy_row(product) if asked == "ok"
                     else [button(msg.ASK_STOCK_BUTTON, f"ask:{product.id}")] if asked is None else [])
            self._show(chat_id, message_id, msg.contact_detail(product, user.balance, asked) + quick_note,
                       keyboard(self._ask_contact_row(product) if asked == "ok" else [], first, *quick,
                                [self._back_to_list(product)]))
            return
        limit = self._max_quantity(product)
        rows = [self._buy_one_row(user, product)] if limit >= 1 else []
        if rows and product.description:
            rows.insert(0, [button(msg.READ_BUTTON, "rd", style="danger")])
        if limit > 1:
            rows.append([button(f"×{q}", f"q:{product.id}:{q}") for q in QUICK_QUANTITIES if q <= limit]
                        + [button("✍️ Khác", f"qx:{product.id}")])
        if not product.stock:
            rows += [self._instead_row(user, product), self._wait_row(user, product)]
        rows += [*quick, [self._back_to_list(product), button("🏠 Trang chủ", "home")]]
        if limit >= 1:
            # Khách hay gõ thẳng số lượng thay vì bấm nút: nhận luôn. Gõ chữ khác thì coi như tìm món.
            self._set_await(user.user_id, "qty", pid=product.id, soft=True)
        self._show(chat_id, message_id, msg.product_detail(product, user.balance) + quick_note,
                   keyboard(*rows))

    def _wait_row(self, user: User, product: Product) -> list[dict]:
        hoping = waitlist.waiting(self.repo, product.id, user.user_id)
        return [button(msg.WAITING_BUTTON if hoping else msg.WAIT_BUTTON, f"wt:{product.id}")]

    def tell_waiters(self) -> None:
        """Món có hàng lại: nhắn riêng khách đã hẹn, mỗi khách một lần. Shop đang nghỉ thì để lúc mở."""
        self._told = {}
        if self.shop_status().closed:
            return
        for product_id, users in waitlist.by_product(self.repo).items():
            product = self.repo.get_product(product_id)
            if product is None or not standin.ready(product):
                continue
            for user_id in users:
                status, _ = self.tg.send_broadcast(user_id, msg.back_in_stock(product), keyboard([button("🛒 Mua ngay", f"p:{product_id}")]))
                if status == "retry":
                    continue  # mạng / 429: giữ hẹn, vòng sau gửi lại
                waitlist.drop(self.repo, product_id, user_id)
                self._told.setdefault(product_id, set()).add(user_id)
            logger.info("[Store] món #%s có lại, báo %s khách hẹn", product_id, len(self._told.get(product_id, ())))

    def _instead_row(self, user: User, product: Product) -> list[dict]:
        """Nút sang món thay, để khách xem món hết hàng có chỗ bấm tiếp."""
        other = standin.instead(product, self.shop_products(user))
        return [button(msg.instead_button(other), f"p:{other.id}")] if other else []

    def _admin_quick(self, chat_id: int, user: User, product: Product) -> tuple[list[list[dict]], str]:
        """(nút làm nhanh, giá vốn từng nguồn) gắn dưới thẻ món cho admin. Chỉ trong chat riêng: nhóm thì người khác thấy."""
        if not self.is_admin(user.user_id) or chat_id != user.user_id:
            return [], ""
        pid, upstream = product.id, product.upstream_id is not None
        fourth = (button("🔁 Nguồn hàng", f"a:fl:{pid}") if upstream
                  else button("🏷 Giá gốc", f"a:cg:{pid}") if product.contact_only else button("➕ Nhập kho", f"a:st:{pid}"))
        return [
            [button("💲 Đổi giá", f"a:mkh:{pid}" if upstream else f"a:pr:{pid}"), button("🎁 Giá riêng", f"a:gr:{pid}")],
            [button("🔥 Khuyến mãi", f"a:km:{pid}"), fourth],
            [button("⏸ Ẩn món", f"a:tg:{pid}"), button("⚙️ Quản lý món", f"a:p:{pid}")],
        ], msg.admin_quick_note(product, self.repo.fill_sources(pid))

    def _buy_one_row(self, user: User, product: Product) -> list[dict]:
        """Nút chính của thẻ món. Ví thiếu thì ra thẳng QR (chưa trừ đồng nào, khách trả mới tính là mua); đủ ví, hoặc
        đang có mã giảm giá để nhập, thì qua màn xác nhận."""
        priced = self._priced(user, product, 1)[0]
        price = priced.price + self._extra(user, priced, 1)
        if product.needs:  # phải qua bước nhập email / số điện thoại và màn soát lại
            return [button(msg.buy_one_button(price, False), f"ci:{product.id}", style="success")]
        by_qr = self.settings.bank is not None and user.balance < price and not self._has_coupon(product.id)
        return [button(msg.buy_one_button(price, by_qr), f"bq:{product.id}:1" if by_qr else f"q:{product.id}:1",
                       style="success")]

    def _has_coupon(self, product_id: int) -> bool:
        return any(c.usable_for(product_id) for c in self.repo.coupons())

    # ---------- hỏi còn hàng ở món shop làm trực tiếp ----------
    # state `ask:<món>:<khách>` = "<thời điểm>:<wait|ok|no>". Shop chưa xác nhận thì không có đường trả tiền nào.

    @staticmethod
    def _contact_buy_row(product: Product) -> list[dict]:
        """Món trả sau không có nút mua: khách nhắn admin, admin mở đơn (PLAN-264)."""
        return [] if product.pay_later else [button("🛒 Mua ngay", f"q:{product.id}:1")]

    def _ask_contact_row(self, product: Product) -> list[dict]:
        """Nút mở chat với admin (đã soạn sẵn tên món) sau khi shop báo còn hàng. Chưa cấu hình liên hệ thì không có."""
        telegram, _ = self.support_contacts()
        name = telegram.removeprefix("https://t.me/").removeprefix("@").strip()
        if not name:
            return []
        return [{"text": msg.ASK_CONTACT_BUTTON, "url": f"https://t.me/{name}?text={quote(msg.ask_contact_text(product))}"}]

    def asked(self, product_id: int, user_id: int) -> str | None:
        """wait / ok / no còn hiệu lực; None = chưa hỏi, hoặc đã tới lúc hỏi lại được."""
        at, _, state = (self.repo.get_state(f"ask:{product_id}:{user_id}") or "").partition(":")
        if not state or time.time() - float(at) > (ASK_OK_SEC if state == "ok" else ASK_GAP_SEC):
            return None
        return state

    def _needs_ask(self, product: Product | None, user: User) -> bool:
        return bool(product and product.contact_only and self.asked(product.id, user.user_id) != "ok")

    def ask_stock(self, chat_id: int, message_id: int, user: User, product_id: int) -> tuple[str | None, bool]:
        product = self.product_for(user, product_id)
        ready = product is not None and product.on_sale and product.contact_only and not self.closed_note()
        fresh = ready and self.asked(product_id, user.user_id) is None
        if fresh:
            sent = self.notify_admins(msg.ask_stock_admin(product, user, "wait"), keyboard(
                [button("✅ Còn hàng", f"a:hy:{product_id}:{user.user_id}"),
                 button("❌ Hết hàng", f"a:hn:{product_id}:{user.user_id}")]))
            if not sent:
                return "Chưa gửi được câu hỏi tới shop. Bạn thử lại hoặc bấm ☎️ Hỗ trợ.", True
            self.repo.set_state(f"ask:{product_id}:{user.user_id}", f"{time.time()}:wait")
        self.show_product(chat_id, message_id, user, product_id)
        return (msg.ASK_SENT, True) if fresh else (None, False)

    def _answer_stock(self, chat_id: int, message_id: int, product_id: int, user_id: int, state: str) -> str:
        """Admin trả lời còn / hết. Đổi ý được: tin giữ nút còn lại cho tới khi khách mua."""
        key = f"ask:{product_id}:{user_id}"
        target, old = self.repo.get_user(user_id), self.repo.get_state(key)
        product = self.product_for(target, product_id) if target else None
        if product is None or not product.contact_only or old is None:
            return "Câu hỏi này đã quá 24 giờ, hoặc khách đã mua rồi."
        other = button("❌ Đổi: hết hàng", f"a:hn:{product_id}:{user_id}") if state == "ok" else button(
            "✅ Đổi: còn hàng", f"a:hy:{product_id}:{user_id}")
        open_later = ([button(msg.OPEN_LATER_BUTTON, f"a:ho:{product_id}:{user_id}")]
                      if state == "ok" and product.pay_later else [])
        if old.partition(":")[2] == state:
            self._show(chat_id, message_id, msg.ask_stock_admin(product, target, state), keyboard(open_later, [other]))
            return "Đã báo khách trước đó rồi."
        if state == "ok" and not product.on_sale:
            return "Món này đang ẩn. Mở bán trước rồi bấm lại."
        self.repo.set_state(key, f"{time.time()}:{state}")
        self._show(chat_id, message_id, msg.ask_stock_admin(product, target, state), keyboard(open_later, [other]))
        sent = self.tg.send_message(user_id, msg.ask_stock_answer(product, state), keyboard(
            self._ask_contact_row(product) if state == "ok" else [],
            self._contact_buy_row(product) if state == "ok" else [],
            [button("🛒 Sản phẩm khác", "shop"), button("☎️ Hỗ trợ", "sup")]))
        return "Đã báo khách." if sent else "Đã lưu, nhưng không nhắn được cho khách (có thể khách đã chặn bot)."

    def _on_shop_debt(self, chat_id: int, message_id: int, order_id: int, action: str, by: str) -> str:
        """Admin xử lý đơn đã làm xong chưa thu: op đã nhận tiền ngoài bot · on nhắc khách · ox / oxy đóng đơn không thu."""
        order = self.repo.get_order(order_id)
        if order is None:
            return "Không tìm thấy đơn."
        if order.status != MADE:
            self.show_admin_shop_order(chat_id, message_id, order)
            return "Đơn này không còn chờ khách trả."
        if action == "on":
            return "Đã nhắc khách." if self.send_debt_notice(order) else "Không nhắn được cho khách (có thể khách đã chặn bot)."
        if action == "ox":
            self._show(chat_id, message_id, msg.admin_debt_write_off_confirm(order), keyboard(
                [button("🚫 Đúng, đóng đơn", f"a:oxy:{order_id}")], [button("⬅️ Không, quay lại", f"a:oi:{order_id}")]))
            return ""
        order, newly = self.repo.close_shop_debt(order_id, paid=action == "op", by=by)
        self.show_admin_shop_order(chat_id, message_id, order)
        if not newly:
            return "Đơn này đã chốt trước đó."
        if action == "op":
            self.tg.send_message(order.user_id, msg.order_shop_closed(order), keyboard([button("🏠 Trang chủ", "home")]))
            return "Đã ghi đơn đã thu tiền, bot đã báo khách."
        return "Đã đóng đơn, không tính doanh thu."

    def show_confirm(self, chat_id: int, message_id: int | None, user: User, product_id: int, quantity: int,
                     coupon: str | None = None) -> None:
        if self.stars.selected(product_id):
            self.show_product(chat_id, message_id, user, product_id)
            return
        product = self.product_for(user, product_id)
        if product is None or not product.on_sale:
            self._show(chat_id, message_id, "Sản phẩm này hiện không bán.", keyboard([button("🛒 Sản phẩm", "shop")]))
            return
        if self.closed_note() or self._needs_ask(product, user) or product.pay_later:
            self.show_product(chat_id, message_id, user, product_id)  # món trả sau: không có màn trả trước
            return
        limit = self._max_quantity(product)
        if not 1 <= quantity <= limit:
            self._show(chat_id, message_id, f"Mỗi lần mua được 1–{limit} món.",
                       keyboard([button("⬅️ Quay lại", f"p:{product.id}")]))
            return
        given = self.customer_input(user, product)
        if product.needs and given is None:
            self.ask_customer_input(chat_id, message_id, user, product)
            return
        self.repo.mark_step(user.user_id, "confirm", f"{product.id}@{_now_iso()}")
        nonce = secrets.token_hex(4)
        coupon_note = ""
        if coupon:
            try:
                product, off = self._priced(user, product, quantity, coupon)
                coupon_note = msg.coupon_applied(coupon, off)
            except StoreError as exc:
                coupon, coupon_note = None, f"❌ {msg.error_text(exc)}"
        if not coupon:
            product, _ = self._priced(user, product, quantity)
        tail = f":{coupon}" if coupon else ""
        extra = self._extra(user, product, quantity)
        missing = product.price * quantity + extra - user.balance
        if missing <= 0:
            first = [button("✅ Xác nhận mua", f"bc:{product.id}:{quantity}:{nonce}:{product.price}{tail}")]
        elif self.settings.bank is not None:
            first = [button(f"📱 Thanh toán QR {msg.vnd(missing)}", f"bq:{product.id}:{quantity}{tail}")]
        else:
            first = [button("💰 Nạp tiền", "top")]
        code_row = [button("✖️ Bỏ mã giảm giá", f"q:{product.id}:{quantity}")] if coupon else \
            [button(msg.COUPON_BUTTON, f"cpu:{product.id}:{quantity}")] if self._has_coupon(product.id) else []
        self._show(chat_id, message_id,
                   msg.confirm_buy(product, quantity, user.balance, coupon_note, given, extra),
                   keyboard(first, code_row,
                            [button(f"✏️ Đổi {customer_input.label(product.needs).lower()}", f"ci:{product.id}")] if given else [], [button("⬅️ Quay lại", f"p:{product.id}")]))

    # ---------- món nâng chính chủ: email / số điện thoại của khách (PLAN-284) ----------

    def customer_input(self, user: User, product: Product) -> str | None:
        """Thông tin khách đã đưa cho món này, chưa dùng cho đơn nào."""
        saved = self.repo.get_state(customer_input.key(user.user_id, product.id)) if product.needs else None
        return customer_input.clean(product.needs, saved) if saved else None

    def ask_customer_input(self, chat_id: int, message_id: int | None, user: User, product: Product, wrong: bool = False) -> None:
        self._set_await(user.user_id, "cinput", pid=product.id)
        self._show(chat_id, message_id, msg.ask_customer_input(product, wrong), keyboard([button("⬅️ Quay lại", f"p:{product.id}")]))

    def _on_customer_input(self, chat_id: int, user: User, product_id: int, text: str) -> None:
        product = self.product_for(user, product_id)
        if product is None or not product.on_sale or not product.needs:
            self._clear_await(user.user_id)
            self.show_product(chat_id, None, user, product_id)
            return
        value = customer_input.clean(product.needs, text)
        if value is None:
            self.ask_customer_input(chat_id, None, user, product, wrong=True)
            return
        self._clear_await(user.user_id)
        self.repo.set_state(customer_input.key(user.user_id, product_id), value)
        self.show_confirm(chat_id, None, user, product_id, 1)

    def _priced(self, user: User, product: Product, quantity: int, coupon: str | None = None) -> tuple[Product, int]:
        """(món với đúng giá sẽ thu cho đơn này, tổng tiền mã giảm). StoreError nếu khách không dùng được mã.
        Giá CTV có thể cao hơn giá trên thẻ món khi đơn phải lấy ở nguồn dự phòng đắt hơn."""
        if not coupon:
            try:
                unit, _ = self.repo.quote(user.user_id, product.id, quantity)
            except StoreError:
                return product, 0  # vừa hết hàng: bấm mua sẽ báo đúng lý do
            return (product if unit == product.price else replace(product, price=unit)), 0
        unit, full = self.repo.quote(user.user_id, product.id, quantity, coupon)
        return replace(product, price=unit, list_price=None, regular_price=None, promo_until=None), (full - unit) * quantity

    def _extra(self, user: User, product: Product, quantity: int) -> int:
        """Số cộng vào tổng đơn lẻ phải trả bằng QR (PLAN-289); ví đủ tiền hàng thì không cộng."""
        by_qr = self.settings.bank is not None and user.balance < product.price * quantity
        return product.extra_for(quantity) if by_qr else 0

    def pay_by_qr(self, chat_id: int, message_id: int | None, user: User, product_id: int, quantity: int,
                  coupon: str | None = None) -> None:
        """Mua thẳng: tạo mã QR đúng số tiền còn thiếu cho đơn này; tiền được xác nhận thì bot tự mua."""
        if self.stars.selected(product_id):
            self.show_product(chat_id, message_id, user, product_id)
            return
        product = self.product_for(user, product_id)
        if (product and product.upstream_id is not None and product.supplier == FATCAT
                and self.stars.ledger.vendor_reserved()):
            self._show(chat_id, message_id, msg.error_text(StoreError("vendor_reserved")))
            return
        if (product is None or not product.on_sale or self.closed_note() or self._needs_ask(product, user)
                or product.pay_later or not 1 <= quantity <= self._max_quantity(product)):
            self.show_product(chat_id, message_id, user, product_id)
            return
        if product.needs and self.customer_input(user, product) is None:
            self.ask_customer_input(chat_id, message_id, user, product)
            return
        try:
            product, _ = self._priced(user, product, quantity, coupon)
        except StoreError:  # mã vừa hết hạn / hết lượt: màn xác nhận nói rõ lý do và hiện giá không mã
            self.show_confirm(chat_id, message_id, user, product_id, quantity, coupon)
            return
        extra = self._extra(user, product, quantity)
        missing = product.price * quantity + extra - user.balance
        if missing <= 0:
            self.show_confirm(chat_id, message_id, user, product_id, quantity, coupon)
            return
        self.repo.mark_step(user.user_id, "confirm", f"{product.id}@{_now_iso()}")  # đi thẳng từ thẻ món: vẫn đếm phễu
        self.create_topup(chat_id, user, missing, product=product, quantity=quantity, coupon=coupon, extra=extra)

    def do_buy(self, chat_id: int, message_id: int, user: User, product_id: int, quantity: int,
               nonce: str, shown_price: int | None = None, coupon: str | None = None) -> tuple[str | None, bool]:
        """`shown_price`: giá 1 món trên màn xác nhận (nút cũ thì không có). Khách không bao giờ bị trừ quá giá đã thấy."""
        closed = self.closed_note()
        if closed:  # nút «Xác nhận mua» còn trên màn cũ từ trước giờ nghỉ
            self._show(chat_id, message_id, closed, keyboard([button("🏠 Trang chủ", "home")]))
            return "Shop đang tạm nghỉ.", True
        ref = f"tg:{nonce}"
        if self._needs_ask(self.repo.get_product(product_id), user) and not self.repo.has_order_ref(user.user_id, ref):
            self.show_product(chat_id, message_id, user, product_id)  # nút mua cũ, shop chưa xác nhận còn hàng
            return "Bạn hỏi shop còn hàng trước nhé.", True
        return self.buy_and_deliver(chat_id, message_id, user, product_id, quantity, ref, shown_price=shown_price, coupon=coupon)

    def buy_and_deliver(self, chat_id: int, message_id: int | None, user: User, product_id: int, quantity: int,
                        client_ref: str, locked_unit_price: int | None = None, shown_price: int | None = None,
                        coupon: str | None = None, extra: int = 0) -> tuple[str | None, bool]:
        if self.stars.selected(product_id) and not self.stars.legacy_paid_intent(user.user_id, product_id, quantity, client_ref):
            self.show_product(chat_id, message_id, user, product_id)
            return "Sản phẩm này thanh toán bằng Stars; ví VND chưa bị trừ.", True
        try:
            order = self.buy_checked(user.user_id, product_id, quantity, client_ref=client_ref,
                                     locked_unit_price=locked_unit_price, shown_unit_price=shown_price, coupon=coupon, extra=extra)
        except StoreError as exc:
            if exc.code == "price_changed" or exc.code.startswith("coupon_"):
                # khuyến mãi / mã vừa hết, hoặc giá vừa tăng: chưa trừ gì, hiện lại màn xác nhận với giá mới
                self.show_confirm(chat_id, message_id, user, product_id, quantity, coupon)
                return msg.error_text(exc), True
            if exc.code == "need_input" and (product := self.repo.get_product(product_id)) is not None:
                self.ask_customer_input(chat_id, message_id, user, product)  # chưa trừ gì
                return msg.error_text(exc), True
            self._show(chat_id, message_id, "❌ " + msg.error_text(exc),
                       keyboard([button("💰 Nạp tiền", "top"), button("🛒 Sản phẩm", "shop")]))
            return msg.error_text(exc), True
        if order.status == "shop":
            self.show_shop_order(chat_id, message_id, order)
            if not order.replayed:
                self.repo.delete_state(f"ask:{product_id}:{user.user_id}")  # mỗi lần xác nhận dùng cho một đơn
                self.notify_admins(msg.admin_shop_order(order, user), keyboard(
                    [button("✅ Đã làm xong", f"a:od:{order.id}")],
                    [button("↩️ Huỷ, hoàn tiền vào ví", f"a:oq:{order.id}")]))
            return f"Đã thanh toán đơn {order.ref}, chờ shop làm.", False
        if order.status == "pending" and order.waiting_funds:
            if order.replayed:
                return "Đơn đang chờ shop nhập hàng.", False
            self.on_waiting_funds(order, user, chat_id, message_id)
            return "Đã nhận đơn, chờ shop nhập hàng.", False
        if order.status == "pending":
            self._show(chat_id, message_id, msg.order_waiting(order))
            if order.replayed:
                return "Đơn đang lấy hàng.", False
            self.executor.submit(self._fulfill_now, order.id, chat_id, message_id)
            return "Đang lấy hàng…", False
        if order.replayed and order.status == "failed":
            self._show(chat_id, message_id, msg.order_failed(order), keyboard([button("🛒 Sản phẩm", "shop")]))
            return "Đơn này đã xử lý rồi.", False
        self._show(chat_id, message_id, msg.order_done(order),
                   keyboard([button("🛒 Mua tiếp", "shop"), button("🏠 Trang chủ", "home")]))
        if order.replayed:
            return "Đơn này đã mua rồi.", False
        self.send_items(chat_id, order)
        self.after_sale(order, user)
        return "Mua thành công!", False

    def _max_quantity(self, product: Product) -> int:
        if product.contact_only:
            return 1  # shop làm cho từng tài khoản: mỗi đơn một món, không theo tồn kho
        limit = min(product.stock, product.max_quantity or self.settings.max_order_quantity,
                    self.settings.max_order_quantity)
        return limit

    _UNREAD = object()

    def restocking(self, product: Product, funds=_UNREAD) -> bool:
        """Còn hàng bên nguồn nhưng ví nguồn của shop không đủ nhập 1 món: vẫn bán, đơn chờ admin nạp ví.
        Xét nhiều món thì truyền `funds` = {nguồn: số dư} đọc một lần (khỏi mở 1 kết nối DB cho mỗi món)."""
        if product.stock <= 0 or product.upstream_id is None or not product.cost or product.reserve:
            return False  # còn hàng dự trữ thì giao được ngay, không cần ví nguồn
        supplier = product.fill_supplier or product.supplier  # món nhiều nguồn: xét ví của nguồn sẽ lấy (PLAN-258)
        cost = product.fill_cost or product.cost
        wallet = self.repo.upstream_funds(supplier) if funds is self._UNREAD else funds.get(supplier)
        return wallet is not None and wallet < cost

    def _all_funds(self) -> dict[str, int | None]:
        return {code: self.repo.upstream_funds(code) for code in self.fulfiller.codes()}

    def shop_status(self) -> hours.Status:
        return hours.status(hours.parse_window(self.repo.get_state("closed_hours")),
                            self.repo.get_state("closed_manual") == "1")

    def closed_note(self) -> str | None:
        """Câu báo khách nếu shop đang nghỉ (giờ nghỉ hằng ngày hoặc admin đóng tay), không thì None."""
        status = self.shop_status()
        return msg.shop_closed(status) if status.closed else None

    def check_reopen(self) -> int:
        """Vòng nền: shop vừa chuyển nghỉ → mở thì nhắn khách đã bấm «Báo tôi khi shop mở». Trả số khách đã nhắn."""
        if self.shop_status().closed:
            self.repo.set_state("was_closed", "1")
            return 0
        if not self.repo.get_state("was_closed"):
            return 0
        self.repo.delete_state("was_closed")
        sent = 0
        for user_id in self.repo.pop_wakes():
            try:
                self.tg.send_message(user_id, msg.WAKE_OPEN, keyboard([button("🛒 Mua hàng", "shop")]))
                sent += 1
            except Exception:
                logger.warning("[Store] nhắn shop mở cho %s lỗi", user_id)
        if sent:
            logger.info("[Store] shop mở lại: đã nhắn %s khách chờ", sent)
        return sent

    def show_hours(self, chat_id: int, message_id: int | None) -> None:
        window = hours.parse_window(self.repo.get_state("closed_hours"))
        status = self.shop_status()
        manual = self.repo.get_state("closed_manual") == "1"
        rows = [[button("▶️ Mở lại ngay" if manual else "⏸ Đóng ngay", "aho" if manual else "ahc")],
                [button("✍️ Đặt giờ nghỉ hằng ngày", "ahs")]]
        if window:
            rows.append([button("❌ Bỏ giờ nghỉ hằng ngày", "ahx")])
        rows.append([button("⬅️ Cài đặt", "aset")])
        self._show(chat_id, message_id, msg.admin_hours(window, status), keyboard(*rows))

    def on_waiting_funds(self, order: Order, user: User | None, chat_id: int | None, message_id: int | None) -> None:
        """Đơn đã trừ tiền khách nhưng ví FatCat thiếu: báo khách chờ (kèm nút huỷ) và báo admin nạp ví (có chuông)."""
        if order.source == "bot" and chat_id is not None:
            self._show(chat_id, message_id, msg.order_waiting_funds(order),
                       keyboard([button("↩️ Huỷ đơn, hoàn tiền vào ví", f"ow:{order.id}")],
                                [button("🏠 Trang chủ", "home")]))
        supplier = self.repo.order_supplier(order.id)
        count, need = self.repo.waiting_summary(supplier)  # vốn theo giá lúc bán (unit_cost), một truy vấn
        self.notify_admins(msg.admin_waiting_funds(order, user, self.repo.upstream_funds(supplier), count, need,
                                                   label(supplier)))

    def _fulfill_now(self, order_id: int, chat_id: int, message_id: int | None) -> None:
        try:
            order, result, newly = self.fulfiller.attempt(order_id)
            if newly:
                self.report_resolved(order, result, chat_id, message_id)
        except Exception:
            logger.exception("[Store] lấy hàng đơn %s lỗi; luồng nền sẽ thử lại", order_id)

    def report_resolved(self, order: Order, result: BuyResult | None, chat_id: int | None,
                        message_id: int | None) -> None:
        """Đơn FatCat vừa chốt: báo khách (khi mua qua bot) và báo admin."""
        if order.status == "pending" and order.waiting_funds:  # FatCat 402 → chuyển sang chờ ví
            self.on_waiting_funds(order, self.repo.get_user(order.user_id), chat_id, message_id)
            return
        if order.source == "bot" and chat_id is not None:
            if order.items:
                self._show(chat_id, message_id, msg.order_done(order),
                           keyboard([button("🛒 Mua tiếp", "shop"), button("🏠 Trang chủ", "home")]))
                self.send_items(chat_id, order)
            else:
                self._show(chat_id, message_id, msg.order_failed(order), keyboard([button("🛒 Sản phẩm", "shop")]))
        if order.items:
            self.after_sale(order, self.repo.get_user(order.user_id))
        if order.status == "failed" and result is not None:
            self.notify_admins(msg.admin_upstream_rejected(order, result.status_code, result.message,
                                                           self.repo.order_supplier(order.id)))

    def retry_pending(self) -> None:
        """Luồng nền: gọi lại FatCat cho đơn còn chờ, báo admin một lần nếu chờ quá lâu."""
        now = datetime.now(timezone.utc)
        codes = self.fulfiller.codes()
        waiting = [code for code in codes if self.repo.waiting_summary(code)[0]]
        if waiting and time.monotonic() - self._funds_checked >= WAITING_FUNDS_CHECK_SEC:
            self._funds_checked = time.monotonic()
            # Có khách đang chờ: hỏi ví dày hơn để anh nạp xong là giao. Hỏi mọi nguồn, vì đơn của món nhiều nguồn
            # chuyển được sang nguồn khác vừa nạp (PLAN-258).
            for code in codes:
                self.fulfiller.refresh_funds(code)
            self.notify_auto_capital()
        for order in self.repo.expire_waiting(WAITING_REFUND_SEC):
            if order.source == "bot":
                self.tg.send_message(order.user_id, msg.order_failed(order), keyboard([button("🛒 Sản phẩm", "shop")]))
            self.notify_admins(msg.admin_waiting_expired(order, label(self.repo.order_supplier(order.id))))
        self.check_working()
        self.alert_unclear()
        released = [order_id for code in codes for order_id in self.repo.release_waiting(code)]
        released += self.repo.rescue_waiting()  # món nhiều nguồn: nguồn khác đủ ví thì lấy ở đó (PLAN-258)
        for order_id in released:  # admin vừa nạp ví: lấy hàng ngay cho đơn đang chờ
            order, result, newly = self.fulfiller.attempt(order_id)
            if newly and order.status == "pending" and order.waiting_funds:
                # Nguồn vẫn báo thiếu ví (giá nguồn đã tăng so với lúc bán): đơn quay lại chờ. Khách và admin đã
                # được báo lúc đơn vào chờ lần đầu — trước PLAN-261 chỗ này nhắn lại cả hai mỗi 10 giây.
                logger.info("[Store] đơn %s mở ra rồi nguồn vẫn báo thiếu ví — chờ tiếp, không nhắn lại", order_id)
                continue
            if newly:
                self.report_resolved(order, result, order.user_id, None)
        pending = [i for i in self.repo.pending_upstream_orders(RETRY_AFTER_SEC) if i not in released]
        # Xoay vòng từ sau đơn gọi lần trước; hết ngân sách thời gian hoặc FatCat mất kết nối 2 lần liền thì dừng vòng
        # này (trước đây FatCat sập + 10 đơn chờ = ~7 phút/vòng, đồng bộ / hoàn đơn chờ ví bị trễ theo).
        pending = [i for i in pending if i > self._retry_cursor] + [i for i in pending if i <= self._retry_cursor]
        started, offline = time.monotonic(), dict.fromkeys(codes, 0)
        for order_id in pending:
            supplier = self.repo.order_supplier(order_id)
            if supplier != FATCAT and offline.get(supplier, 0) >= 2:
                continue  # nguồn thêm mất kết nối: không chặn đơn FatCat
            if time.monotonic() - started > RETRY_BUDGET_SEC or offline[FATCAT] >= 2:
                logger.info("[Store] gọi lại FatCat: dừng vòng (%s đơn còn chờ)", len(pending))
                break
            self._retry_cursor = order_id
            order, result, newly = self.fulfiller.attempt(order_id)
            lost = result is not None and result.status_code is None and not newly
            offline[supplier] = offline.get(supplier, 0) + 1 if lost else 0
            if newly:
                self.report_resolved(order, result, order.user_id, None)
                continue
            if supplier != FATCAT and self.repo.unclear_call(order_id) is not None:
                continue  # đã có tin báo riêng kèm nút xử lý
            if order and (now - datetime.fromisoformat(order.created_at)).total_seconds() > STUCK_ALERT_SEC:
                if not self.repo.get_state(f"stuck_alerted:{order_id}"):
                    if supplier == FATCAT:
                        sent = self.notify_admins(msg.admin_upstream_stuck(order))
                    else:
                        sent = self.notify_admins(msg.admin_extra_stuck(order, label(supplier)), keyboard(
                            [button("↩️ Hoàn tiền khách", f"a:uf:{order_id}")]))
                    if sent:  # tin không tới (mạng lỗi) thì vòng sau báo lại
                        self.repo.set_state(f"stuck_alerted:{order_id}", "1")

    def check_working(self) -> None:
        """Đơn nguồn đang làm tay (PLAN-284): vài phút hỏi nguồn một lượt, xong thì giao khách; quá một ngày thì báo admin."""
        if time.monotonic() - self._working_checked < WORKING_CHECK_SEC:
            return
        self._working_checked = time.monotonic()
        orders = self.repo.working_orders()
        orders = [i for i in orders if i > self._working_cursor] + [i for i in orders if i <= self._working_cursor]
        for order_id in orders[:WORKING_PER_ROUND]:
            self._working_cursor = order_id
            order, result, newly = self.fulfiller.check_working(order_id)
            if newly:
                self.report_resolved(order, result, order.user_id, None)
                continue
            accepted = self.repo.purchase_call(order_id).get("accepted_at")
            if (accepted and self.repo.is_working(order_id) and not self.repo.get_state(f"stuck_alerted:{order_id}")
                    and (datetime.now(timezone.utc) - datetime.fromisoformat(accepted)).total_seconds() > WORKING_LATE_SEC
                    and self.notify_admins(msg.admin_working_late(order, label(self.repo.order_supplier(order_id))), keyboard(
                        [button("↩️ Hoàn tiền khách", f"a:uf:{order_id}")]))):
                self.repo.set_state(f"stuck_alerted:{order_id}", "1")

    # ---------- đơn chưa rõ kết quả ở nguồn thêm (PLAN-230) ----------

    def alert_unclear(self) -> None:
        """Đơn đã gửi lệnh mà không rõ kết quả (kể cả do tiến trình API gửi): báo admin và khách, mỗi bên một lần.
        Chỉ ghi «đã báo» khi Telegram nhận tin; mạng lỗi thì vòng sau gửi lại (đơn #86 ngày 24/12 mất tin báo)."""
        self.repo.stale_purchases(PURCHASE_STALE_SEC)
        for order_id in self.repo.unclear_orders():
            call = self.repo.unclear_call(order_id)
            if call is None:
                continue
            order = self.repo.get_order(order_id)
            if not call.get("notified") and self.notify_admins(
                    msg.admin_unclear(order, call, label(self.repo.order_supplier(order_id))),
                    self._unclear_buttons(order_id)):
                self.repo.note_purchase(order_id, notified=True)
            told = f"slow_told:{order_id}"  # ở state, không ở lượt mua: admin mua lại mà kẹt tiếp thì khách không bị nhắn lần nữa
            if order.source == "bot" and not self.repo.get_state(told):
                status, _ = self.tg.send_broadcast(order.user_id, msg.order_slow(order), keyboard(
                    [button("☎️ Hỗ trợ", "sup")]))
                if status in {"ok", "blocked"}:
                    self.repo.set_state(told, "1")

    @staticmethod
    def _unclear_buttons(order_id: int) -> dict:
        return keyboard([button("📦 Nhập hàng giao khách", f"a:ug:{order_id}")],
                        [button("📄 Xem phản hồi nguồn", f"a:uw:{order_id}")],
                        [button("🔁 Mua lại", f"a:ur:{order_id}"), button("↩️ Hoàn tiền khách", f"a:uf:{order_id}")])

    def _on_unclear(self, chat_id: int, message_id: int, user: User, action: str, order_id: int) -> str | None:
        """a:uv xem · a:uw phản hồi gốc · a:ug nhập hàng · a:ur/ury mua lại · a:uf/ufy hoàn tiền."""
        order = self.repo.get_order(order_id)
        if order is None or self.repo.order_supplier(order_id) == FATCAT:
            return "Không tìm thấy đơn."
        call = self.repo.unclear_call(order_id)
        if order.status != "pending" or (call is None and action not in {"uf", "ufy"}):
            return "Đơn này đã xử lý rồi."
        back = [button("⬅️ Không, quay lại", f"a:uv:{order_id}")] if call is not None else []
        if action == "uv":
            self._clear_await(user.user_id)
            self._show(chat_id, message_id, msg.admin_unclear(order, call, label(self.repo.order_supplier(order_id))),
                       self._unclear_buttons(order_id))
        elif action == "uw":
            if not call.get("reply"):
                return "Nguồn không trả về nội dung nào."
            self.tg.send_document(chat_id, f"don-{order.ref}-nguon.txt", call["reply"].encode(), f"Phản hồi gốc đơn {order.ref}")
        elif action == "ug":
            self._set_await(user.user_id, "supply", oid=order_id)
            self._show(chat_id, message_id, msg.ask_supply(order), keyboard([button("⬅️ Quay lại", f"a:uv:{order_id}")]))
        elif action == "ur":
            self._show(chat_id, message_id, msg.admin_rebuy_confirm(order, call), keyboard(
                [button("🔁 Đúng, mua lại", f"a:ury:{order_id}")], back))
        elif action == "ury":
            if not self.repo.retry_unclear(order_id):
                return "Đơn này đã xử lý rồi."
            logger.info("[Store] admin %s cho mua lại đơn %s", user.user_id, order_id)
            self._show(chat_id, message_id, f"🔁 Đang mua lại đơn {order.ref}.")
            self.executor.submit(self._fulfill_now, order_id, order.user_id, None)
        elif action == "uf":
            self._show(chat_id, message_id, msg.admin_supplier_refund_confirm(order, call), keyboard(
                [button("↩️ Đúng, hoàn tiền", f"a:ufy:{order_id}")], back))
        elif action == "ufy":
            failed, newly = self.repo.fail_upstream(order_id, "shop hoàn tiền: nguồn chưa giao", by_admin=True)
            if not newly:
                return "Đơn đang được gửi lệnh mua hoặc đã xử lý rồi. Xem lại sau một phút."
            logger.info("[Store] admin %s hoàn đơn %s", user.user_id, order_id)
            self.report_resolved(failed, None, order.user_id, None)
            self._show(chat_id, message_id, f"↩️ Đã hoàn {msg.vnd(failed.refunded)} cho khách, đơn {order.ref}.")
        return None

    def _supply_goods(self, chat_id: int, user: User, pending: dict, text: str) -> None:
        """Admin gửi hàng của đơn chưa rõ kết quả (mỗi dòng một món): đủ số thì giao ngay cho khách."""
        order = self.repo.get_order(pending["oid"])
        items = [line.strip() for line in text.splitlines() if line.strip()]
        if order is None or self.repo.unclear_call(pending["oid"]) is None:
            self._clear_await(user.user_id)
            self.tg.send_message(chat_id, "Đơn này đã xử lý rồi.")
            return
        if len(items) != order.quantity:
            self.tg.send_message(chat_id, f"Đơn cần đúng {order.quantity} dòng, anh vừa gửi {len(items)} dòng. "
                                          "Chưa giao gì. Gửi lại, hoặc /huy để thôi.")
            return
        self._clear_await(user.user_id)
        done, newly = self.fulfiller.supply_unclear(order.id, items)
        if newly:
            self.report_resolved(done, None, done.user_id, None)
        self.tg.send_message(chat_id, f"✅ Đã giao đơn {order.ref} cho khách." if newly else "Đơn này đã xử lý rồi.")

    def notify_auto_capital(self) -> None:
        """Báo admin các dòng sổ vốn bot vừa tự ghi (kể cả do tiến trình API ghi). Mỗi dòng báo một lần."""
        last = int(self.repo.get_state("auto_capital_notified") or 0)
        for row in self.repo.auto_capital_after(last):
            buttons = [button("🗑 Xoá dòng này", f"a:vd:{row['id']}")]
            if row["amount"] < 0:
                buttons.insert(0, button("➖ Là bù khách", f"a:vx:{row['id']}"))
            self.notify_admins(msg.admin_auto_capital(row, self._upstream_balance(row["supplier"]),
                                                      label(row["supplier"])), keyboard(buttons),
                               quiet=row["amount"] > 0)
            self.repo.set_state("auto_capital_notified", str(row["id"]))

    def sync_upstream(self) -> tuple[int, int | None]:
        """Đồng bộ FatCat và đăng kênh món vừa có thêm hàng. Trả (số món FatCat, số dư ví FatCat)."""
        restocked, balance = self.fulfiller.sync()
        self._after_sync(restocked)
        count = sum(1 for p in self.repo.list_products(include_inactive=True)
                    if p.upstream_id is not None and p.supplier == FATCAT and p.available)
        self.alert_low_funds(balance)
        return count, balance

    def sync_extras(self) -> None:
        """Đồng bộ các nguồn thêm đang bật, mỗi nguồn độc lập. Nguồn tắt hoặc mất khoá thì món của nó không được bán."""
        for code in LABELS:
            if code == FATCAT:
                continue
            if not self.fulfiller.enabled(code):
                self.repo.hide_supplier(code)
                continue
            try:
                self._after_sync(self.fulfiller.sync_extra(code)[0])
            except UpstreamError as exc:
                logger.warning("[Store] đồng bộ %s lỗi: %s", label(code), exc)
            except Exception:
                logger.exception("[Store] đồng bộ %s lỗi", label(code))
        try:
            self.offer_unopened()
        except Exception:
            logger.exception("[Store] báo món chưa mở bán lỗi")
        try:
            self.swap_sold_out()
        except Exception:
            logger.exception("[Store] đổi món thay lỗi")

    def swap_sold_out(self) -> None:
        """PLAN-291: món hết hàng thì mở món cùng loại ở nguồn khác; món cũ có lại thì cất. Báo admin kèm nút quyết."""
        todo = self.standin.run()
        for main, product in todo.opens:
            logger.info("[Store] món #%s hết hàng, mở món thay #%s", main.id, product.id)
            self.notify_admins(msg.standin_opened(main, product), keyboard(
                [button("📌 Giữ bán luôn", f"sti:{product.id}:k"), button("🙈 Ẩn, đừng tự mở", f"sti:{product.id}:n")]), quiet=True)
        for product in todo.closes:
            logger.info("[Store] cất món thay #%s", product.id)
            self.notify_admins(msg.standin_closed(product), quiet=True)

    def _on_standin(self, chat_id: int, message_id: int, product_id: int, keep: bool) -> str | None:
        product = self.repo.get_product(product_id)
        if product is None or not (self.standin.keep(product_id) if keep else self.standin.refuse(product_id)):
            return "Món này không còn là món thay nữa."
        self._show(chat_id, message_id, msg.standin_decided(product, keep), keyboard([button("⚙️ Quản lý món", f"a:p:{product_id}")]))
        return None

    def _unopened_plan(self, products: list[Product]) -> list[tuple[Product, Product | None]]:
        """Món trùng món đang bán thì ghép làm dự phòng (một món một giá), còn lại mở bán riêng."""
        mains = {b.id: m for m, b in self.repo.fill_suggestions()}
        return [(p, mains.get(p.id)) for p in products]

    def offer_unopened(self) -> None:
        """Có món đang ẩn mà bán được ngay: nhắn admin một tin, một nút làm hết. Admin khỏi phải vào dò tab «Đang ẩn»."""
        items = self._unopened_plan(self.repo.unopened()[:msg.UNOPENED_MAX])
        if not items:
            return
        ids = [p.id for p, _ in items]
        batch = str(int(time.time()))
        self.repo.set_state(f"unopened:{batch}", ",".join(map(str, ids)))
        sent = self.notify_admins(msg.admin_unopened(items), keyboard(
            [button(f"✅ Làm cả {len(ids)} món", f"uno:{batch}:y")], [button("🙈 Để ẩn hết", f"uno:{batch}:n")]))
        if not sent:
            self.repo.delete_state(f"unopened:{batch}")
            return  # Telegram lỗi: vòng sau gửi lại
        for product_id in ids:
            self.repo.set_state(f"{UNOPENED_TOLD}{product_id}", batch)

    def _on_unopened(self, chat_id: int, message_id: int, user: User, batch: str, yes: bool) -> str | None:
        ids = {int(x) for x in (self.repo.get_state(f"unopened:{batch}") or "").split(",") if x}
        if not ids:
            return "Tin này đã xử lý rồi."
        self.repo.delete_state(f"unopened:{batch}")
        # Đọc lại kho lúc bấm: giá và tồn có thể đã đổi từ lúc gửi tin.
        items = self._unopened_plan([p for p in self.repo.unopened(told=True) if p.id in ids])
        opened = paired = 0
        for product, main in items:
            if not yes:
                self.repo.update_product(product.id, active=False, why="admin chọn để ẩn")
            elif main:
                paired += self.repo.link_fill(main.id, product.id) is None
            else:
                self.repo.update_product(product.id, active=True)
                opened += 1
        logger.info("[Store] admin:%s món đang ẩn: mở %d, ghép %d, để ẩn %d", user.user_id, opened, paired, 0 if yes else len(items))
        text = msg.admin_unopened_done(opened, paired, len(ids) - opened - paired) if yes else f"🙈 Để ẩn {len(items)} món, bot không nhắc lại."
        self._show(chat_id, message_id, text, keyboard([button("⬅️ Hàng hoá", "agp")]))
        return None

    def _after_sync(self, restocked: list[tuple[Product, int]]) -> None:
        self.notify_auto_capital()
        try:
            self.alert_price_issues()
        except Exception:
            logger.exception("[Store] soát giá lỗi")
        self.broadcast_executor.submit(self._tell_waiters_safely)  # cùng luồng với tin «hàng mới» và chạy trước nó
        self._announce_restocked(restocked)

    def _tell_waiters_safely(self) -> None:
        try:
            self.tell_waiters()
        except Exception:
            logger.exception("[Store] báo khách hẹn món lỗi")

    def _announce_restocked(self, restocked: list[tuple[Product, int]]) -> None:
        """Báo khách món vừa có hàng lại, mỗi món tối đa một lần trong ANNOUNCE_GAP_SEC. Nhiều món thì gộp một tin."""
        fresh: list[tuple[int, int]] = []
        now = time.time()
        if self.shop_status().closed:
            restocked = []  # đang nghỉ: không báo «hàng mới về» (khách bấm vào cũng không mua được)
        for product, added in restocked:
            before = product.stock - added
            if not product.on_sale or (added < self.settings.restock_announce_min and before > 0):
                continue
            last = float(self.repo.get_state(f"announced:{product.id}") or 0)
            if now - last < ANNOUNCE_GAP_SEC:
                continue
            fresh.append((product.id, added))
        if fresh:
            self.announce_restocks(fresh)
        for product_id, _ in fresh:
            self.repo.set_state(f"announced:{product_id}", str(now))

    # ---------- hàng dự trữ (PLAN-267) ----------

    def check_reserve(self) -> None:
        """Vòng nền: nhập file mới trong thư mục dự trữ, giao cho đơn đang chờ nạp ví, báo khách nếu món vừa có lại hàng."""
        root = Path(self.settings.reserve_dir) if self.settings.reserve_dir else None
        results = []
        try:
            if root is not None and root.parent.is_dir():  # ổ D chưa gắn thì thôi, không tạo thư mục giả trong WSL
                root.mkdir(exist_ok=True)
                empty = {p.id for p in self.repo.list_products() if p.stock <= 0}
                self._mirror_reserve(root)  # trước khi bán thêm: tài khoản admin vừa kéo sang LOI-NGUNG-BAN phải ngừng ngay
                results = reserve.scan(self.repo, root)
                if results:
                    self._mirror_reserve(root)
        except OSError as exc:
            logger.warning("[Store] không đọc được thư mục dự trữ: %s", type(exc).__name__)
        fresh: dict[int, int] = {}
        for item in results:
            if isinstance(item, reserve.Refused):
                if item not in self._reserve_told and self.notify_admins(msg.reserve_refused(item.file, item.reason)):
                    self._reserve_told.add(item)
                continue
            logger.info("[Store] dự trữ: nhập %s món, bỏ %s, món #%s", item.added, item.skipped, item.product_id)
            fresh[item.product_id] = fresh.get(item.product_id, 0) + item.added
            self.notify_admins(msg.reserve_imported(self.repo.get_product(item.product_id), item.file, item.added,
                                                    item.skipped), quiet=True)
        self.serve_waiting()  # khách đã trả tiền từ trước nhận hàng trước khi báo cho người khác
        products = [self.repo.get_product(i) for i, added in fresh.items() if added and i in empty]
        self._announce_restocked([(p, p.stock) for p in products if p.stock > 0])
        self._warn_expired_reserve()

    def _mirror_reserve(self, root: Path) -> None:
        stopped = [item["product_id"] for item in reserve.mirror(self.repo, root)]
        if stopped:
            logger.info("[Store] dự trữ: admin ngừng bán %s tài khoản qua thư mục", len(stopped))
            self.notify_admins(msg.reserve_stopped([(self.repo.get_product(i), stopped.count(i)) for i in dict.fromkeys(stopped)]))

    def _warn_expired_reserve(self) -> None:
        """Hàng dự trữ quá hạn bảo hành của nguồn (theo tên món): báo admin một lần cho mỗi đợt hàng."""
        old: dict[int, list[int]] = {}
        now = datetime.now(timezone.utc)
        for item in self.repo.reserve_items():
            warranty = fill.warranty_hours(item["name"])
            if warranty and (now - datetime.fromisoformat(item["added_at"])).total_seconds() >= warranty * 3600:
                old.setdefault(item["product_id"], []).append(item["id"])
        for product_id, ids in old.items():
            key = f"reserve_expired:{product_id}"
            if max(ids) <= int(self.repo.get_state(key) or 0):
                continue
            product = self.repo.get_product(product_id)
            if self.notify_admins(msg.reserve_expired(product, len(ids), fill.warranty_hours(product.name)),
                                  keyboard([button("🗑 Gỡ dự trữ", f"a:sx:{product_id}"), button("📦 Xem món", f"a:p:{product_id}")])):
                self.repo.set_state(key, str(max(ids)))

    def serve_waiting(self) -> None:
        for order in self._with_check(self.repo.serve_waiting):
            self.report_resolved(order, None, order.user_id, None)

    # ---------- kiểm acc trước khi giao (PLAN-275) ----------

    def buy_checked(self, user_id: int, product_id: int, quantity: int, **options) -> Order:
        """`repo.buy`, nhưng acc dự trữ của món cần kiểm phải hỏi qua Muse trước. Bot và API cùng dùng."""
        return self._with_check(lambda **check: self.repo.buy(user_id, product_id, quantity, **options, **check))

    def _with_check(self, take):
        """Gọi `take`; nó đòi kiểm acc nào thì kiểm acc đó rồi gọi lại. Acc chết thì ngừng bán, `take` tự lấy acc kế.
        Acc không kiểm được (proxy hỏng, quá giờ) vẫn giao như trước, có báo admin."""
        if self.checker is None or not self.settings.muse_check_products:
            return take()
        deadline = time.monotonic() + BUDGET_SEC
        checked: set[int] = set()
        dead: list[int] = []
        unknown: set[int] = set()
        try:
            while True:
                try:
                    return take(vet=self.settings.muse_check_products, checked=checked)
                except StoreError as exc:
                    if exc.code != "check_reserve":
                        raise
                    ids = exc.info["ids"]
                found = self.checker.check(self.repo.reserve_items(ids), deadline)
                dead += self.repo.stop_reserve([i for i in ids if found.get(i) is False])
                unknown.update(i for i in ids if found.get(i) is None)
                checked.update(ids)
        finally:
            self._report_check(dead, unknown)

    def _report_check(self, dead: list[int], unknown: set[int]) -> None:
        """Báo admin; lỗi gửi tin không được làm hỏng đơn vừa mua."""
        try:
            if dead:
                logger.info("[Store] kiểm acc trước khi giao: ngừng bán %s", dead)
                gone = [item["product_id"] for item in self.repo.reserve_items(dead)]
                self.notify_admins(msg.reserve_dead([(self.repo.get_product(i), gone.count(i)) for i in dict.fromkeys(gone)]),
                                   quiet=True)
            if unknown:
                logger.warning("[Store] không kiểm được %s acc trước khi giao", len(unknown))
                if time.monotonic() - self._unchecked_told >= 3600:
                    self._unchecked_told = time.monotonic()
                    self.notify_admins(msg.reserve_unchecked(len(unknown)))
        except Exception:
            logger.exception("[Store] báo admin kết quả kiểm acc lỗi")

    def alert_low_funds(self, _balance: int | None) -> None:
        """Không nhắn admin khi ví FatCat không đủ nhập một số món (chủ bot 2026-11-30).

        Trang Quản lý vẫn hiện số món ví không đủ. Đơn khách đã trả mà chờ ví vẫn báo riêng.
        """
        return

    def after_sale(self, order: Order, user: User | None) -> None:
        """Báo admin (im lặng) mỗi đơn và báo (có chuông) khi vừa hết hàng. Bot và API cùng dùng."""
        from_reserve = self.repo.from_stock(order.id)
        supplier = self.repo.order_supplier(order.id)
        self.notify_admins(msg.admin_sale(order, user, self.repo.order_cost(order.id),
                                          self.repo.upstream_funds(supplier), self.repo.waiting_summary(supplier),
                                          label(supplier), from_reserve), quiet=True)
        product = self.repo.get_product(order.product_id)
        if product and product.upstream_id is None and product.stock == 0:
            self.notify_admins(msg.admin_sold_out(product),
                                keyboard([button("➕ Nhập kho", f"a:st:{product.id}")]))
        elif product and from_reserve and not product.reserve:
            self.notify_admins(msg.reserve_empty(product), keyboard([button("➕ Nhập dự trữ", f"a:st:{product.id}")]))
        # PLAN-172 T4: đơn bot vừa giao hàng → mời Cashbot một lần / khách (lỗi gửi không làm hỏng after_sale).
        if order.items and order.source == "bot":
            try:
                cashbot_invite.send_after_sale(
                    self.repo, self.tg, order.user_id, source=order.source,
                    username=self.settings.cashbot_username,
                )
            except Exception:
                logger.exception("[Store] cashbot_invite đơn %s lỗi", order.id)

    def send_items(self, chat_id: int, order: Order) -> None:
        """Gửi hàng; Telegram lỗi (mạng / 429) thì thử lại một lần, vẫn lỗi thì báo admin. Hàng luôn còn ở 🧾 Đơn hàng."""
        offer = self._upsell_for(order)
        for attempt in range(2):
            if self._send_items_once(chat_id, order, offer):
                if offer:
                    self._upsell_shown(order, offer)
                return
            if attempt == 0:
                time.sleep(SEND_RETRY_SEC)
        logger.error("[Store] gửi hàng đơn %s cho %s lỗi", order.id, chat_id)
        self.notify_admins(msg.admin_delivery_failed(order))

    def _upsell_for(self, order: Order) -> Product | None:
        """PLAN-292. Lỗi ở đây không được làm chậm hay hỏng việc giao hàng."""
        try:
            user = self.repo.get_user(order.user_id)
            return self.upsell.offer(order, self.shop_products(user)) if user else None
        except Exception:
            logger.exception("[Store] chọn món mời cho đơn %s lỗi", order.id)
            return None

    def _upsell_shown(self, order: Order, offer: Product) -> None:
        try:
            self.upsell.shown(order, offer)
            logger.info("[Store] đơn %s: mời món #%s", order.id, offer.id)
        except Exception:
            logger.exception("[Store] ghi lượt mời đơn %s lỗi", order.id)

    def report_upsell(self) -> None:
        """Đủ 14 ngày thì gửi admin kết quả một lần, kèm nút tắt."""
        found = self.upsell.due(self.settings.admin_ids)
        if found and self.notify_admins(msg.upsell_report(found), keyboard([button(msg.upsell_switch(self.upsell.on), "aups")])):
            self.upsell.reported()

    def _send_items_once(self, chat_id: int, order: Order, offer: Product | None = None) -> bool:
        guide = msg.guide_button(self.repo.get_product(order.product_id))
        rows = [[button(guide, f"hd:{order.id}")] if guide else [],
                [button(msg.for_customer_button(order), f"frc:{order.id}")] if self.is_admin(order.user_id) else [],
                [button(msg.upsell_button(offer), f"up:{order.id}")] if offer else []]
        extra = [keyboard(*rows)] if any(rows) else []
        if msg.items_fit_inline(order):
            return self.tg.send_message(chat_id, msg.order_items(order), *extra) is not None
        else:
            data = ("\n".join(order.items) + "\n").encode("utf-8")
            return self.tg.send_document(chat_id, f"don_{order.ref}.txt", data,
                                  f"📦 Đơn {order.ref} · {msg.esc(order.product_name)} × {order.quantity}",
                                  *extra)

    def show_topup_menu(self, chat_id: int, message_id: int | None, user: User) -> None:
        if self.settings.bank is None:
            self._show(chat_id, message_id, msg.TOPUP_UNAVAILABLE, keyboard([button("🏠 Trang chủ", "home")]))
            return
        self._set_await(user.user_id, "topup", soft=True)
        amounts = [a for a in QUICK_TOPUPS if a >= self.settings.min_topup_vnd]
        rows = [[button(msg.vnd(a), f"ta:{a}") for a in amounts[i:i + 3]] for i in range(0, len(amounts), 3)]
        rows += [[button("✍️ Số khác", "tx")], [button("🏠 Trang chủ", "home")]]
        self._show(chat_id, message_id, msg.topup_menu(self.settings.min_topup_vnd), keyboard(*rows))

    def create_topup(self, chat_id: int, user: User, amount: int, product: Product | None = None,
                     quantity: int | None = None, debt_order: Order | None = None, coupon: str | None = None,
                     extra: int = 0) -> None:
        """debt_order (PLAN-264): mã này để trả một đơn trả sau; tiền về thì bot tự trả đơn đó (state `duepay:<mã>`)."""
        bank = self.settings.bank
        if bank is None:
            self.tg.send_message(chat_id, msg.TOPUP_UNAVAILABLE)
            return
        # Thanh toán cho một đơn thì trả đúng số còn thiếu, không áp mức nạp tối thiểu.
        if product is None and debt_order is None and amount < self.settings.min_topup_vnd:
            self.tg.send_message(chat_id, f"Tối thiểu {msg.vnd(self.settings.min_topup_vnd)}.")
            return
        if amount > MAX_TOPUP_VND:
            self.tg.send_message(chat_id, f"Mỗi lần nạp tối đa {msg.vnd(MAX_TOPUP_VND)}.")
            return
        product_id = product.id if product else None
        reused = self.repo.find_pending_topup(user.user_id, amount, product_id, quantity, TOPUP_REUSE_SEC, coupon)
        if reused is not None:
            if debt_order is not None:
                self.repo.set_state(f"duepay:{reused.id}", str(debt_order.id))
            self.send_topup(chat_id, reused)  # bấm lại đúng món / số tiền: gửi lại mã cũ, admin đã có tin
            return
        # Mỗi khách 1 mã đang chờ: trả / được xác nhận / huỷ xong mới tạo mã khác — không lẫn mã, không spam admin.
        waiting = self.repo.latest_pending_topup(user.user_id)
        if waiting is not None:
            self.show_pending_topup(chat_id, None, waiting)
            return
        try:
            topup = self.repo.create_topup(user.user_id, amount, product_id, quantity,
                                          product.price if product else None, coupon, extra)
        except StoreError as exc:
            self.tg.send_message(chat_id, msg.error_text(exc))
            return
        if debt_order is not None:
            self.repo.set_state(f"duepay:{topup.id}", str(debt_order.id))
        self.send_topup(chat_id, topup)
        auto = self.sepay_auto()
        product_name = product.name if product else None
        sent = self.notify_admins(
            msg.admin_topup(topup, user, auto, product_name),
            keyboard([button("✅ Đã nhận tiền", f"a:tc:{topup.id}"), button("❌ Huỷ", f"a:tx:{topup.id}")]),
            quiet=auto,
        )
        if sent:
            self.repo.set_state(f"topup_msg:{topup.id}", json.dumps(sent))

    def send_topup(self, chat_id: int, topup: Topup) -> None:
        """Gửi mã QR + hướng dẫn chuyển khoản của một mã nạp."""
        bank = self.settings.bank
        if bank is None:
            self.tg.send_message(chat_id, msg.TOPUP_UNAVAILABLE)
            return
        auto = self.sepay_auto()
        product = self.repo.get_product(topup.intent_product_id) if topup.intent_product_id else None
        debt = self.repo.get_state(f"duepay:{topup.id}")
        text = msg.topup_instructions(topup, bank.bank_name, bank.account_no, bank.owner, auto,
                                      product.name if product else None, bool(product and product.contact_only),
                                      debt_order=self.repo.get_order(int(debt)) if debt else None,
                                      read_first=bool(product and product.description and not product.contact_only))
        markup = keyboard([button("❌ Huỷ mã này", f"tu:{topup.id}"), button("🏠 Trang chủ", "home")])
        png = None
        try:
            png = vietqr.qr_png(vietqr.build_payload(bank.bin_code, bank.account_no, topup.amount, topup.code))
        except vietqr.VietQRError:
            logger.exception("[Store] tạo VietQR lỗi")
        if png is None or not self.tg.send_photo(chat_id, png, text, markup):
            self.tg.send_message(chat_id, text, markup)

    def show_pending_topup(self, chat_id: int, message_id: int | None, topup: Topup) -> None:
        product = self.repo.get_product(topup.intent_product_id) if topup.intent_product_id else None
        self._show(chat_id, message_id, msg.topup_pending_exists(topup, product.name if product else None),
                   keyboard([button("📱 Xem lại mã", f"tv:{topup.id}")],
                            [button("❌ Huỷ mã này (chưa chuyển khoản)", f"tu:{topup.id}")],
                            [button("🏠 Trang chủ", "home")]))

    def show_account(self, chat_id: int, message_id: int | None, user: User) -> None:
        key = next((k for k in self.repo.list_keys() if k.user_id == user.user_id), None)
        notify = "🔔 Bật báo hàng mới" if user.notify_off else "🔕 Tắt báo hàng mới"
        self._show(chat_id, message_id, msg.account(
            user, key, self.settings.api_public_url,
            msg.next_tier(self.repo.ctv_tiers(), self.repo.buyer_stats(user.user_id)["revenue"], user.ctv_bps)
            if user.ctv_bps and self._ctv_auto(user.user_id) else None),
                   keyboard([button("💰 Nạp tiền", "top")],
                            [button("🧾 Đơn hàng", "ord"), button(notify, "ntog")],
                            [button("🏠 Trang chủ", "home")]))

    def show_orders(self, chat_id: int, message_id: int | None, user: User) -> None:
        orders = self.repo.list_orders(user.user_id)
        rows = [[button(msg.order_button(o, mine=True), f"o:{o.id}", msg.icon_id(o.product_name))] for o in orders]
        if not orders:
            rows.append([button("🛒 Mua hàng", "shop")])
        rows.append([button("🏠 Trang chủ", "home")])
        self._show(chat_id, message_id, msg.orders_list(orders), keyboard(*rows))

    # ---------- gõ chữ ----------

    def _on_input(self, chat_id: int, user: User, pending: dict, text: str) -> None:
        kind = pending["kind"]
        soft = pending.get("soft", False)  # chờ ngầm từ màn sản phẩm / nạp tiền, khác với bấm "✍️ … khác"
        if kind == "qty":
            if not text.isdigit():
                if soft:
                    self._clear_await(user.user_id)
                    self._on_free_text(chat_id, user, text)
                else:
                    self.tg.send_message(chat_id, "Gõ một số, ví dụ <code>4</code>. Gõ /huy để thôi.")
                return
            self._clear_await(user.user_id)
            self.show_confirm(chat_id, None, user, pending["pid"], int(text))
        elif kind == "cinput":
            self._on_customer_input(chat_id, user, pending["pid"], text)
        elif kind == "coupon":
            self._clear_await(user.user_id)
            self.show_confirm(chat_id, None, user, pending["pid"], pending["qty"], msg.coupon_code(text))
        elif kind == "topup":
            amount = msg.parse_amount(text)
            if amount is None and soft:
                self._clear_await(user.user_id)
                self._on_free_text(chat_id, user, text)
                return
            if amount is None or amount < self.settings.min_topup_vnd:
                self.tg.send_message(chat_id, msg.ask_topup_amount(self.settings.min_topup_vnd))
                return
            self._clear_await(user.user_id)
            self.create_topup(chat_id, user, amount)
        elif self.is_admin(user.user_id):
            self._on_admin_input(chat_id, user, pending, text)
        else:
            self._clear_await(user.user_id)
            self.show_home(chat_id, None, user)

    # ---------- admin ----------

    def _on_admin_callback(self, chat_id: int, message_id: int, user: User, data: str, parts: list[str]) -> str | None:
        if parts[:2] != ["a", "sd"]:  # "Xong nhập kho" cần đọc số món đã nhập trong state trước khi xoá
            self._clear_await(user.user_id)
        if data == "adm":
            self.show_admin(chat_id, message_id)
        elif data == "agf":
            self.show_finance_hub(chat_id, message_id)
        elif data == "agp":
            self.show_goods_hub(chat_id, message_id)
        elif data == "a:rv":
            self._show(chat_id, message_id, msg.reserve_overview(self.repo.reserve_items()),
                       keyboard([button("⬅️ Hàng hoá", "agp")]))
        elif data == "agc":
            self.show_customers_hub(chat_id, message_id)
        elif data == "akm":
            self.show_sales_hub(chat_id, message_id)
        elif data == "aset":
            self.show_settings(chat_id, message_id)
        elif data == "aups":
            on = self.upsell.switch()
            logger.info("[Store] admin:%s %s mời món giá trị", user.user_id, "bật" if on else "tắt")
            self.show_settings(chat_id, message_id)
        elif data == "apf":
            self._set_await(user.user_id, "find")
            self._show(chat_id, message_id, msg.ASK_FIND, keyboard([button("⬅️ Hàng hoá", "agp")]))
        elif data == "aof":
            self._set_await(user.user_id, "findorder")
            self._show(chat_id, message_id, msg.ASK_FIND_ORDER, keyboard([button("⬅️ Đơn của shop", "odl:a:0")]))
        elif data == "afg":
            self.show_fill_pairs(chat_id, message_id)
        elif parts[0] == "kma":
            return self._on_bulk_promo(chat_id, message_id, user, parts[1:])
        elif parts[0] == "cpn":
            return self._on_coupon(chat_id, message_id, user, parts[1:])
        elif data == "apc":
            self.show_price_issues(chat_id, message_id)
        elif data == "afy":
            pairs = self.repo.fill_suggestions()[:FILL_PAGE]
            done = sum(self.repo.link_fill(m.id, b.id) is None for m, b in pairs)
            logger.info("[Store] admin:%s ghép %d cặp nguồn", user.user_id, done)
            self.show_fill_pairs(chat_id, message_id)
            return f"Đã ghép {done} cặp."
        elif data == "ap":
            self.show_goods_hub(chat_id, message_id)  # nút trên tin cũ
        elif data == "apn":
            self._set_await(user.user_id, "new_product")
            self._show(chat_id, message_id, msg.ASK_NEW_PRODUCT, keyboard([button("⬅️ Quay lại", "spl:shop:l:s:0")]))
        elif data == "ctv":
            self.show_ctv_list(chat_id, message_id)
        elif parts[0] == "ctvp":
            self.show_ctv_products(chat_id, message_id, int(parts[1]))
        elif data == "ctvt":
            self.show_ctv_tiers(chat_id, message_id)
        elif data == "ctvta":
            self._set_await(user.user_id, "ctv_tier")
            self._show(chat_id, message_id, msg.ASK_CTV_TIER, keyboard([button("⬅️ Quay lại", "ctvt")]))
        elif data == "ctvn":
            self._set_await(user.user_id, "ctv_who")
            self._show(chat_id, message_id, msg.CTV_ASK_WHO, keyboard([button("⬅️ Quay lại", "ctv")]))
        elif data == "ak":
            self.show_admin_keys(chat_id, message_id)
        elif data == "akn":
            self._set_await(user.user_id, "grant")
            self._show(chat_id, message_id, msg.ASK_GRANT, keyboard([button("⬅️ Quay lại", "ak")]))
        elif data == "at":
            self.show_admin_topups(chat_id, message_id)
        elif data == "aa":
            self._set_await(user.user_id, "adjust")
            self._show(chat_id, message_id, msg.ASK_ADJUST, keyboard([button("⬅️ Quay lại", "agc")]))
        elif data == "abt":
            self.repo.set_state("restock_dm", "0" if self.restock_dm_enabled() else "1")
            self.show_sales_hub(chat_id, message_id)
        elif data == "a:nt":
            self._set_await(user.user_id, "notice")
            self._show(chat_id, message_id, msg.ask_admin_notice(), keyboard([button("⬅️ Quay lại", "akm")]))
        elif data == "a:nx":
            self.repo.delete_state(f"notice_draft:{user.user_id}")
            self.show_sales_hub(chat_id, message_id)
            return "Đã huỷ thông báo."
        elif data == "a:ns":
            draft = self.repo.get_state(f"notice_draft:{user.user_id}")
            self.repo.delete_state(f"notice_draft:{user.user_id}")
            if not draft:
                return "Không có thông báo để gửi."
            self.broadcast_executor.submit(self.broadcast_notice, draft)
            return "Đang gửi thông báo."
        elif data == "amk":
            self.show_markup(chat_id, message_id)
        elif data == "amp":
            self.show_markup_products(chat_id, message_id)
        elif data == "aic":
            self.show_admin_icons(chat_id, message_id)
        elif data == "ahr":
            self.show_hours(chat_id, message_id)
        elif data in ("ahc", "aho"):
            if data == "ahc":
                self.repo.set_state("closed_manual", "1")
            else:
                self.repo.delete_state("closed_manual")
            self.show_hours(chat_id, message_id)
            return "Đã đóng shop." if data == "ahc" else "Đã mở lại shop."
        elif data == "ahs":
            self._set_await(user.user_id, "hours")
            self._show(chat_id, message_id, msg.ASK_HOURS, keyboard([button("⬅️ Quay lại", "ahr")]))
        elif data == "ahx":
            self.repo.delete_state("closed_hours")
            self.show_hours(chat_id, message_id)
        elif data == "aso":
            orders = self.repo.shop_orders()
            self._show(chat_id, message_id, msg.admin_shop_orders(orders), keyboard(
                *[[button(msg.order_button(o), f"a:oi:{o.id}")] for o in orders[:30]], [button("⬅️ Quản lý", "adm")]))
        elif parts[0] == "odl":
            self.show_sold_orders(chat_id, message_id, parts[1], int(parts[2]), int(parts[3]) if len(parts) > 3 else None)
        elif parts[0] == "odv":
            return self.show_sold_order(chat_id, message_id, int(parts[1]), parts[2:])
        elif parts[0] == "frc":
            return self._on_for_customer(chat_id, user, int(parts[1]), parts[2] if len(parts) > 2 else "")
        elif data == "async":
            results = [(code, self._sync_supplier(code)) for code in self._supplier_codes() if self.fulfiller.selling(code)]
            self._show(chat_id, message_id, msg.admin_sync_all(results), keyboard([button("⬅️ Hàng hoá", "agp")]))
        elif data.startswith("spl:"):
            return self._on_supplier(chat_id, message_id, user, parts)
        elif parts[0] == "sti":
            return self._on_standin(chat_id, message_id, int(parts[1]), parts[2] == "k")
        elif parts[0] == "uno":
            return self._on_unopened(chat_id, message_id, user, parts[1], parts[2] == "y")
        elif data == "as":  # nút «Thống kê» trên tin cũ: đã gộp vào báo cáo dòng tiền
            self.show_cashflow(chat_id, message_id)
        elif data.startswith("acf"):
            self.show_cashflow(chat_id, message_id, data.removeprefix("acf"))
        elif data == "axn":
            self._set_await(user.user_id, "expense")
            self._show(chat_id, message_id, msg.ASK_EXPENSE, keyboard([button("⬅️ Quay lại", "acf")]))
        elif data == "axl":
            self.show_expenses(chat_id, message_id)
        elif data == "avn":  # nút trên tin cũ
            return self._on_supplier(chat_id, message_id, user, ["spl", FATCAT, "capn"])
        elif data == "avl":
            self.show_capital_hub(chat_id, message_id)
        elif data == "al":
            self._show(chat_id, message_id, msg.admin_ledger(self.repo.recent_ledger()),
                       keyboard([button("⬅️ Tài chính", "agf")]))
        elif parts[:2] == ["a", "wr"]:  # lô thao tác tiền từ dashboard web (store_bot/web_batch.py)
            return web_batch.route(self, user.user_id, parts)
        else:
            return self._on_admin_item(chat_id, message_id, user, parts)
        return None

    def _on_admin_item(self, chat_id: int, message_id: int, user: User, parts: list[str]) -> str | None:
        action, ident = parts[1], int(parts[2])
        by = f"admin:{user.user_id}"
        if action == "p":
            self.show_admin_product(chat_id, message_id, ident)
        elif action == "fl":
            self.show_fill(chat_id, message_id, ident)
        elif action in {"gr", "grf", "grn", "grw", "gru", "grs", "grx", "grm"}:
            return self._on_own_price(chat_id, message_id, user, action, ident, [int(x) for x in parts[3:]])
        elif action in {"fa", "fn"}:
            other = int(parts[3])
            if action == "fn":
                self.repo.skip_fill(ident, other)
                self.show_fill_pairs(chat_id, message_id)
                return "Đã bỏ qua cặp này."
            error = self.repo.link_fill(ident, other)
            if error:
                return error
            logger.info("[Store] %s gắn món #%s làm nguồn dự phòng cho #%s", by, other, ident)
            self.show_fill(chat_id, message_id, ident)
            return "Đã gắn nguồn dự phòng."
        elif action == "fu":
            product = self.repo.get_product(ident)
            main_id = product.fill_for if product else None
            self.repo.unlink_fill(ident)
            logger.info("[Store] %s gỡ món #%s khỏi nguồn dự phòng", by, ident)
            if main_id:
                self.show_fill(chat_id, message_id, main_id)
            return "Đã gỡ. Món này vẫn ẩn khỏi shop."
        elif action == "fm":
            self._set_await(user.user_id, "fill_margin", pid=ident)
            self._show(chat_id, message_id, msg.ASK_FILL_MARGIN, keyboard([button("⬅️ Quay lại", f"a:fl:{ident}")]))
        elif action == "vx":
            row = self.repo.get_capital(ident)
            if row is None or row["amount"] >= 0:
                return "Dòng này không còn / không phải khoản nguồn trừ."
            if self.repo.get_state(f"vx:{ident}"):
                return "Đã ghi khoản chi cho dòng này rồi."
            expense_id = self.repo.add_expense(-row["amount"], f"bù khách — {label(row['supplier'])} trừ ngoài bot (sổ vốn #{ident})", by)
            self.repo.set_state(f"vx:{ident}", str(expense_id))
            self.show_expenses(chat_id, message_id)
            return f"Đã ghi khoản chi #{expense_id}: {msg.vnd(-row['amount'])}."
        elif action in {"vd", "vdy"}:
            row = self.repo.get_capital(ident)
            if row is None:
                self.show_capital(chat_id, message_id)
                return "Dòng này đã xoá trước đó."
            if action == "vd":
                self._show(chat_id, message_id, msg.ask_delete_capital(row), keyboard(
                    [button("🗑 Xoá thật", f"a:vdy:{ident}"), button("⬅️ Giữ lại", f"spl:{row['supplier']}:cap")]))
                return None
            self.repo.delete_capital(ident)
            logger.info("[Store] %s xoá dòng vốn #%s (%s, %s)", by, ident, row["supplier"], row["amount"])
            self.show_capital(chat_id, message_id, row["supplier"])
            return f"Đã xoá lần nạp #{ident}."
        elif action in {"xd", "xdy"}:
            row = self.repo.get_expense(ident)
            if row is None:
                self.show_expenses(chat_id, message_id)
                return "Khoản này đã xoá trước đó."
            if action == "xd":
                self._show(chat_id, message_id, msg.ask_delete_expense(row), keyboard(
                    [button("🗑 Xoá thật", f"a:xdy:{ident}"), button("⬅️ Giữ lại", "axl")]))
                return None
            self.repo.delete_expense(ident)
            logger.info("[Store] %s xoá khoản chi #%s (%s)", by, ident, row["amount"])
            self.show_expenses(chat_id, message_id)
            return f"Đã xoá khoản chi #{ident}."
        elif action == "tg":
            product = self.repo.get_product(ident)
            if product and product.fill_for is not None:
                return f"Món này đang là nguồn dự phòng của món #{product.fill_for}. Gỡ ra (🔁) trước rồi mới mở bán riêng."
            if product and product.supplier != FATCAT and not product.active and without_promo(product).price <= (product.cost or 0):
                return "Giá bán đang bằng giá vốn. Đặt giá trước (💲 món này, hoặc Giá bán của cả nguồn) rồi mở bán."
            if product:
                self.repo.update_product(ident, active=not product.active)
            self.show_admin_product(chat_id, message_id, ident)
        elif action == "ct":
            product = self.repo.get_product(ident)
            if product and product.upstream_id is None:  # hàng FatCat luôn giao tự động
                self.repo.update_product(ident, contact_only=not product.contact_only)
            self.show_admin_product(chat_id, message_id, ident)
        elif action in {"uv", "uw", "ug", "ur", "ury", "uf", "ufy"}:
            return self._on_unclear(chat_id, message_id, user, action, ident)
        elif action in {"oi", "oq"}:
            order = self.repo.get_order(ident)
            if order is None:
                return "Không tìm thấy đơn."
            if action == "oi" or order.status not in ("shop", UNPAID):
                self.show_admin_shop_order(chat_id, message_id, order)
            elif order.status == UNPAID:
                self._show(chat_id, message_id, msg.admin_unpaid_cancel_confirm(order), keyboard(
                    [button("↩️ Đúng, huỷ đơn", f"a:or:{ident}")], [button("⬅️ Không, quay lại", f"a:oi:{ident}")]))
            else:
                self._show(chat_id, message_id, msg.admin_shop_refund_confirm(order), keyboard(
                    [button("↩️ Đúng, hoàn tiền", f"a:or:{ident}")], [button("⬅️ Không, quay lại", f"a:oi:{ident}")]))
        elif action in {"od", "or"}:
            return self._close_shop_order(chat_id, message_id, ident, done=action == "od", by=by)
        elif action in {"op", "ox", "oxy", "on"}:
            return self._on_shop_debt(chat_id, message_id, ident, action, by)
        elif action == "pl":
            product = self.repo.get_product(ident)
            if product and product.contact_only:
                self.repo.update_product(ident, pay_later=not product.pay_later)
            self.show_admin_product(chat_id, message_id, ident)
        elif action == "cg":
            self._set_await(user.user_id, "shop_cost", pid=ident)
            self._show(chat_id, message_id, msg.ASK_SHOP_COST, keyboard([button("⬅️ Quay lại", f"a:p:{ident}")]))
        elif action == "pr":
            self._set_await(user.user_id, "price", pid=ident)
            self._show(chat_id, message_id, msg.ASK_PRICE, keyboard([button("⬅️ Quay lại", f"a:p:{ident}")]))
        elif action == "ho":
            return self.open_pay_later(chat_id, message_id, ident, int(parts[3]))
        elif action in {"hy", "hn"}:
            return self._answer_stock(chat_id, message_id, ident, int(parts[3]), "ok" if action == "hy" else "no")
        elif action in {"en", "ed", "ew"}:
            product = self.repo.get_product(ident)
            if product is None:
                return "Không tìm thấy sản phẩm."
            if product.upstream_id is not None and product.supplier == FATCAT:
                return "Tên và mô tả món này đi theo FatCat."
            field = EDIT_FIELDS[action]
            self._set_await(user.user_id, "edit_text", pid=ident, field=field)
            self._show(chat_id, message_id, msg.ask_edit_text(product, field),
                       keyboard([button("⬅️ Quay lại", f"a:p:{ident}")]))
        elif action == "st":
            product = self.repo.get_product(ident)
            if product is None:
                return "Không tìm thấy sản phẩm."
            self._set_await(user.user_id, "stock", pid=ident, added=0)
            self._show(chat_id, message_id, msg.ask_stock(product), keyboard([button("⬅️ Quay lại", f"a:p:{ident}")]))
        elif action == "sx":
            count, _ = self.repo.reserve_info(ident)
            self._show(chat_id, message_id, f"Gỡ {count} món dự trữ? Bot sẽ không giao các món này nữa, "
                       "kể cả khi nhập lại đúng file đó.",
                       keyboard([button(f"🗑 Gỡ {count} món", f"a:sxy:{ident}")], [button("⬅️ Quay lại", f"a:p:{ident}")]))
        elif action == "sxy":
            removed = self.repo.drop_reserve(ident)
            logger.info("[Store] admin:%s gỡ %s món dự trữ của món #%s", user.user_id, removed, ident)
            self.show_admin_product(chat_id, message_id, ident)
            return f"Đã gỡ {removed} món dự trữ."
        elif action == "sd":
            pending = self._await(user.user_id) or {}
            added = pending.get("added", 0) if pending.get("kind") == "stock" and pending.get("pid") == ident else 0
            self._clear_await(user.user_id)
            announce = parts[3] == "1"
            note = ""
            if announce and added:
                note = "\n\n" + ("📢 Đã đăng kênh." if self.announce_restock(ident, added) else "⚠️ Không đăng được lên kênh.")
            product = self.repo.get_product(ident)
            self._show(chat_id, message_id, f"✅ Nhập xong {added} món. Tồn kho: {product.stock if product else 0}.{note}",
                       keyboard([button("⬅️ Sản phẩm", f"a:p:{ident}")]))
        elif action in {"mkh", "mkp", "mka", "mkx", "mkg", "mkf"}:
            return self._on_markup(chat_id, message_id, user, action, ident, parts[3] if len(parts) > 3 else "")
        elif action in {"ic", "icx"}:
            brand = msg.BRANDS[ident]
            if action == "icx":
                self.repo.delete_state(f"icon:{brand.key}")
                self.load_icons()
                self.show_admin_icons(chat_id, message_id)
                return f"Đã bỏ logo {brand.label}."
            self._set_await(user.user_id, "icon", brand=ident)
            rows = [[button("🗑 Bỏ logo", f"a:icx:{ident}")]] if brand.key in msg.CUSTOM_ICONS else []
            self._show(chat_id, message_id, msg.ask_icon(brand), keyboard(*rows, [button("⬅️ Quay lại", "aic")]))
        elif action in {"km", "kmx", "kd", "kt", "ky", "kx"}:
            return self._on_promo(chat_id, message_id, user, action, ident, parts[3:])
        elif action == "an":
            return "📢 Đã đăng kênh." if self.announce(ident, 0) else "Không đăng được (kiểm tra STORE_CHANNEL_ID)."
        elif action == "cvs":
            return self.set_ctv(chat_id, message_id, ident, int(parts[3]), by)
        elif action == "cvd":
            self.repo.set_ctv_tiers([t for t in self.repo.ctv_tiers() if t[0] != ident])
            logger.info("[Store] %s xoá mốc CTV %s", by, ident)
            self.show_ctv_tiers(chat_id, message_id)
            return "Đã xoá mốc."
        elif action == "cva":
            if self._ctv_auto(ident):
                self.repo.set_state(f"ctv_noauto:{ident}", "1")
            else:
                self.repo.delete_state(f"ctv_noauto:{ident}")
            target = self.repo.get_user(ident)
            if target is None:
                return "Không tìm thấy khách."
            self.show_ctv(chat_id, message_id, target)
        elif action in {"cp", "cps", "cpx"}:
            product = self.repo.get_product(ident)
            if product is None:
                return "Không tìm thấy sản phẩm."
            if action == "cpx":
                self._set_await(user.user_id, "ctv_price", pid=ident)
                self._show(chat_id, message_id, msg.ask_ctv_price(without_promo(product)), keyboard([button("⬅️ Quay lại", f"a:cp:{ident}")]))
                return None
            if action == "cps":
                product = self.repo.set_ctv_rule(ident, None if parts[3] == "x" else parts[3])
                logger.info("[Store] %s đặt giá CTV món %s: %s", by, ident, product.ctv_rule)
            self.show_ctv_product(chat_id, message_id, product)
            return f"Giá CTV món này: {msg.ctv_rule_label(product.ctv_rule)}." if action == "cps" else None
        elif action in {"cv", "cvx", "cvn", "cvo"}:
            target = self.repo.get_user(ident)
            if target is None:
                return "Không tìm thấy khách."
            if action == "cvo":
                self._show(chat_id, message_id, msg.admin_ctv_orders(target, self.repo.list_orders(ident, 15)),
                           keyboard([button("⬅️ Quay lại", f"a:cv:{ident}")]))
                return None
            if action == "cvx":
                self._set_await(user.user_id, "ctv_level", uid=ident)
                self._show(chat_id, message_id, f"🤝 <b>{msg.esc(target.label)}</b>\n\n{msg.CTV_ASK_LEVEL}",
                           keyboard([button("⬅️ Quay lại", f"a:cv:{ident}")]))
                return None
            self.show_ctv(chat_id, message_id, target)
            if action == "cvn" and not target.ctv_bps:
                self.tg.send_message(ident, msg.CTV_REJECTED, keyboard([button("🛒 Mua hàng", "shop")]))
                return "Đã từ chối, bot đã báo khách."
        elif action == "k":
            self.show_admin_key(chat_id, message_id, ident)
        elif action == "kb":
            self.show_admin_key_blocks(chat_id, message_id, ident)
        elif action == "kt":
            self.repo.toggle_block(ident, int(parts[3]))
            self.show_admin_key_blocks(chat_id, message_id, ident)
        elif action == "kd":
            self._set_await(user.user_id, "discount", kid=ident)
            self._show(chat_id, message_id, msg.ASK_DISCOUNT, keyboard([button("⬅️ Quay lại", f"a:k:{ident}")]))
        elif action == "kn":
            key = self.repo.get_key(ident)
            if key is None:
                return "Không tìm thấy khóa."
            raw, new_key = self.repo.issue_key(key.user_id, key.discount_bps)
            self._show(chat_id, message_id, msg.key_granted(new_key, raw, self.settings.api_public_url),
                       keyboard([button("⬅️ Khóa API", "ak")]))
        elif action == "kr":
            self.repo.revoke_key(ident)
            self.show_admin_keys(chat_id, message_id)
            return "Đã thu hồi khóa."
        elif action == "tc":
            return self._confirm_topup(chat_id, message_id, ident, by)
        elif action == "tx":
            done = self.repo.cancel_topup(ident, by)
            topup = self.repo.get_topup(ident)
            if not (done and self.close_topup_notice(topup)):
                self._show(chat_id, message_id, f"💳 Nạp #{ident}: {msg.topup_outcome(topup) if topup else '?'}")
        return None

    def _confirm_topup(self, chat_id: int, message_id: int, topup_id: int, by: str) -> str:
        topup, balance, newly = self.repo.confirm_topup(topup_id, by)
        if not newly:
            self._show(chat_id, message_id, f"💳 Nạp #{topup_id}: {msg.topup_outcome(topup)}")
            return "Đã xử lý trước đó."
        if self.repo.get_state(f"topup_msg:{topup_id}") is None:  # mã cũ không có tin lưu: sửa tin đang bấm
            self._show(chat_id, message_id, f"💳 Nạp #{topup_id}: {msg.topup_outcome(topup)}")
        self.on_topup_credited(topup, balance)  # sửa tin «Yêu cầu nạp» của mọi admin: ghi «đã cộng», bỏ nút
        return "Đã cộng tiền."

    def on_topup_expired(self, topup: Topup | None) -> None:
        """Mã nạp vừa tự huỷ vì quá hạn: sửa tin admin + báo khách lấy mã mới (lỡ chuyển rồi vẫn được cộng ví)."""
        if topup is None:
            return
        self.close_topup_notice(topup)
        product = self.repo.get_product(topup.intent_product_id) if topup.intent_product_id else None
        try:
            self.tg.send_message(topup.user_id, msg.topup_expired(topup, product.name if product else None),
                                 keyboard([button("🔁 Lấy mã mới", f"q:{product.id}:{topup.intent_quantity or 1}" if product else "top")],
                                          [button("🏠 Trang chủ", "home")]))
        except Exception:
            logger.exception("[Store] báo khách mã nạp %s hết hạn lỗi", topup.id)

    def on_topup_credited(self, topup: Topup, balance: int) -> None:
        """Tiền nạp vừa được cộng (admin bấm ✅ hoặc SePay). Nạp để mua một đơn thì tự mua luôn."""
        try:
            self.tg.send_message(topup.user_id, msg.topup_credited(topup.credited or 0, balance))
        except Exception:
            # Bước này đã chạy và hỏng (khách chặn bot…): nơi gọi báo admin; luồng nền không làm lại lần nữa.
            self.repo.mark_topup_followed(topup.id)
            raise
        buy_note = None
        try:
            if topup.intent_product_id is not None:
                user = self.repo.get_user(topup.user_id)
                if user is not None:
                    buy_note, _done = self.buy_and_deliver(
                        topup.user_id, None, user, topup.intent_product_id, topup.intent_quantity or 1,
                        f"topup:{topup.id}", locked_unit_price=topup.intent_unit_price, coupon=topup.coupon,
                        extra=topup.intent_extra)
            debt = self.repo.get_state(f"duepay:{topup.id}")
            if debt:  # mã tạo để trả một đơn trả sau: tiền vừa vào ví, trả đơn đó luôn
                self.repo.delete_state(f"duepay:{topup.id}")
                user = self.repo.get_user(topup.user_id)
                if user is not None:
                    buy_note, failed = self._settle_debt(topup.user_id, None, user, int(debt))
                    due = self.repo.get_order(int(debt))
                    if failed and due is not None:  # chuyển thiếu / ví đã tiêu chỗ khác: tiền vẫn ở ví, đơn còn nút thanh toán
                        self.tg.send_message(topup.user_id, f"Chưa trả được đơn {due.ref}: {buy_note}",
                                             keyboard([button(f"💳 Thanh toán đơn {due.ref}", f"pd:{debt}")]))
        except Exception:
            buy_note = "bước tự mua lỗi"
            raise
        finally:
            now = self.repo.get_user(topup.user_id)
            try:
                self.close_topup_notice(topup, balance_after_credit=balance,
                                        balance_now=now.balance if now else None, buy_note=buy_note)
            finally:
                self.repo.mark_topup_followed(topup.id)

    def finish_lost_topups(self) -> int:
        """PLAN-261: tiền đã cộng nhưng tiến trình dừng trước khi báo khách / tự mua → làm nốt, mỗi mã đúng một lần.

        Mới (dưới ``LOST_TOPUP_AUTO_SEC``): chạy lại bước sau khi cộng — tự mua theo ``topup:<id>`` nên đã có đơn
        thì không mua lần hai. Cũ hơn: khách có thể đã tự xử lý, chỉ báo admin, không tự mua.
        """
        handled = 0
        for topup in self.repo.unfollowed_topups(LOST_TOPUP_WAIT_SEC, LOST_TOPUP_STALE_SEC):
            if not self.repo.mark_topup_followed(topup.id):
                continue  # tiến trình khác vừa nhận
            handled += 1
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(topup.resolved_at)).total_seconds()
            if age > LOST_TOPUP_AUTO_SEC:
                logger.warning("[Store] nạp #%s cộng tiền %s giây trước mà chưa báo khách — báo admin", topup.id, int(age))
                self.notify_admins(msg.admin_after_credit_failed(topup))
                continue
            logger.warning("[Store] nạp #%s: làm nốt bước sau khi cộng tiền (bị dừng giữa chừng)", topup.id)
            user = self.repo.get_user(topup.user_id)
            try:
                self.on_topup_credited(topup, user.balance if user else (topup.credited or 0))
            except Exception:
                logger.exception("[Store] làm nốt nạp #%s lỗi", topup.id)
                self.notify_admins(msg.admin_after_credit_failed(topup))
        return handled

    def _hours_button(self) -> str:
        status = self.shop_status()
        if status.manual:
            return "⏸ Shop đang ĐÓNG — mở lại"
        window = hours.parse_window(self.repo.get_state("closed_hours"))
        if status.closed:
            return f"🌙 Đang nghỉ tới {status.reopen}"
        return f"🌙 Giờ nghỉ: {window.label}" if window else "🌙 Đặt giờ nghỉ / đóng shop"

    def _shop_line(self) -> str:
        status = self.shop_status()
        window = hours.parse_window(self.repo.get_state("closed_hours"))
        if status.manual:
            return "⏸ <b>Đang ĐÓNG tay</b> — khách không đặt mua được"
        if status.closed:
            return f"🌙 <b>Đang nghỉ</b> tới {status.reopen}"
        return "🟢 <b>Đang mở cửa</b>" + (f" · nghỉ hằng ngày {window.label}" if window else "")

    def show_admin(self, chat_id: int, message_id: int | None) -> None:
        """Trang đầu Quản lý shop: số hôm nay, nguồn hàng, việc cần xử lý; chức năng chia 6 nhóm. Việc đang chờ có nút tắt ngay đầu."""
        stats = self.repo.stats(self.settings.admin_ids)
        suppliers = self._supplier_stats()
        shop_orders, unclear = len(self.repo.shop_orders()), self.repo.unclear_orders()
        shortcuts = []
        if shop_orders:
            shortcuts.append(button(f"🤝 Đơn chờ làm ({shop_orders})", "aso"))
        if stats["pending_topups"]:
            shortcuts.append(button(f"💳 Duyệt nạp ({stats['pending_topups']})", "at"))
        self._show(chat_id, message_id, msg.admin_home(stats, suppliers, shop_line=self._shop_line(),
                                                       shop_orders=shop_orders, unclear=len(unclear)), keyboard(
            [button(f"❓ Đơn {o.ref}", f"a:uv:{o.id}") for i in unclear[:3] if (o := self.repo.get_order(i)) is not None],
            shortcuts,
            [button("🧾 Đơn của shop", "odl:a:0"), button("📦 Hàng hoá", "agp")],
            [button("🔥 Khuyến mãi", "akm"), button("👥 Khách", "agc")],
            [button("💰 Tài chính", "agf"), button("⚙️ Cài đặt", "aset")],
            [button("🔄 Làm mới", "adm"), button("🏠 Trang chủ", "home")],
        ))

    # ---------- nguồn hàng: mọi nguồn dùng chung một bộ màn ----------
    # Callback spl:<nguồn>[:<việc>…]: (trống) tổng quan · l:<lọc>:<trang> danh sách món · price giá chung · own giá riêng ·
    # cap sổ vốn · capn ghi nạp · sync · on / off. <nguồn> = fatcat, tuno, hoặc shop (hàng shop tự bán, chỉ có danh sách).

    def _supplier_codes(self) -> list[str]:
        return [c for c in self.fulfiller.codes() if c != FATCAT or self.fulfiller.client is not None]

    def _supplier_stats(self, only: str | None = None) -> list[msg.SupplierStat]:
        codes = [only] if only else self._supplier_codes()
        products = self.repo.list_products(include_inactive=True)
        sales = self.repo.sales_by_product(30, exclude=self.settings.admin_ids)
        result = []
        for code in codes:
            mine = [p for p in products if p.supplier == code and p.upstream_id is not None]
            groups = self._group_products(mine)
            wallet = self._upstream_balance(code)
            sold = [sales[p.id] for p in mine if p.id in sales]
            revenue = sum(s[1] for s in sold)
            result.append(msg.SupplierStat(
                code=code, on=self.fulfiller.selling(code), balance=wallet,
                selling=len(groups["s"]), out=len(groups["o"]), hidden=len(groups["h"]), stopped=len(groups["x"]),
                waiting=self.repo.waiting_summary(code), orders=self.repo.supplier_pending(code),
                low=sum(1 for p in groups["s"] if self.restocking(p, {code: wallet})),
                synced=self.repo.last_synced(code), capital=self.repo.capital_total(code),
                capital_count=self.repo.capital_count(code), used=self.repo.supplier_cost(code),
                sold30=sum(s[0] for s in sold), revenue30=revenue, profit30=revenue - sum(s[2] for s in sold)))
        return result

    @staticmethod
    def _group_products(products: list[Product]) -> dict[str, list[Product]]:
        """Chia món theo tab: s còn bán · o hết hàng · h đang ẩn · x nguồn ngừng. Trong tab xếp theo danh mục."""
        groups: dict[str, list[Product]] = {key: [] for key in msg.PRODUCT_FILTERS}
        for p in sorted(products, key=lambda p: (msg.CATEGORIES.index(msg.category_of(p.name)), p.name.lower())):
            key = "x" if not p.available else "h" if not p.active else "s" if p.contact_only or p.stock > 0 else "o"
            groups[key].append(p)
        return groups

    def _on_supplier(self, chat_id: int, message_id: int, user: User, parts: list[str]) -> str | None:
        code, action = parts[1], parts[2] if len(parts) > 2 else ""
        if action == "l" and code == "shop" or code in self._supplier_codes() and action == "l":
            self.show_product_list(chat_id, message_id, code, parts[3], int(parts[4]))
            return None
        if code not in self._supplier_codes():
            return "Nguồn này chưa có khoá trong .env."
        if action == "price":
            self.show_markup(chat_id, message_id, code)
            return None
        if action == "own":
            self.show_markup_products(chat_id, message_id, code)
            return None
        if action == "cap":
            self.show_capital(chat_id, message_id, code)
            return None
        if action == "capn":
            self._set_await(user.user_id, "capital", supplier=code)
            self._show(chat_id, message_id, msg.ask_capital(label(code)),
                       keyboard([button("⬅️ Quay lại", f"spl:{code}:cap")]))
            return None
        note = None
        if action in {"on", "off"} and code != FATCAT:
            self.fulfiller.set_enabled(code, action == "on")
            logger.info("[Store] admin %s %s nguồn %s", user.user_id, "bật" if action == "on" else "tắt", code)
            note = f"Đã tắt nguồn {label(code)}."
        if action in {"on", "sync"}:
            if not self.fulfiller.selling(code):
                return "Nguồn đang tắt."
            error = self._sync_supplier(code)
            note = f"Chưa đọc được {label(code)}: {error}" if error else (
                "Đã bật. Đặt giá chung rồi mở món muốn bán." if action == "on" else "Đã đồng bộ.")
        self.show_supplier(chat_id, message_id, code)
        return note

    def _sync_supplier(self, code: str) -> str | None:
        """Đồng bộ một nguồn theo lệnh admin. Trả lý do lỗi, None là xong."""
        try:
            if code == FATCAT:
                self.sync_upstream()
            else:
                self._after_sync(self.fulfiller.sync_extra(code)[0])
        except UpstreamError as exc:
            return str(exc)
        return None

    def show_supplier(self, chat_id: int, message_id: int | None, code: str) -> None:
        x = self._supplier_stats(code)[0]
        rows = [
            [button(f"📋 Món ({x.selling + x.out + x.hidden})", f"spl:{code}:l:{'s' if x.selling else 'h'}:0"),
             button("💲 Giá bán", f"spl:{code}:price")],
            [button("🔄 Đồng bộ", f"spl:{code}:sync"), button("🏦 Sổ vốn", f"spl:{code}:cap")],
            [button("⏸ Tắt nguồn", f"spl:{code}:off")] if code != FATCAT else [],
        ] if x.on else [[button("▶️ Bật nguồn", f"spl:{code}:on"), button("🏦 Sổ vốn", f"spl:{code}:cap")]]
        self._show(chat_id, message_id, msg.admin_supplier(x), keyboard(*rows, [button("⬅️ Hàng hoá", "agp")]))

    def show_product_list(self, chat_id: int, message_id: int | None, code: str, selected: str, page: int) -> None:
        """Danh sách món của một nguồn (hoặc hàng shop tự bán), chia tab và trang."""
        own = code == "shop"
        groups = self._group_products([p for p in self.repo.list_products(include_inactive=True)
                                       if (p.upstream_id is None if own else p.supplier == code and p.upstream_id is not None)])
        selected = selected if selected in groups else "s"
        counts = {key: len(items) for key, items in groups.items()}
        pages = max((counts[selected] + PRODUCT_PAGE - 1) // PRODUCT_PAGE, 1)
        page = min(max(page, 0), pages - 1)
        tabs = [button(f"• {title} {counts[key]} •" if key == selected else f"{title} {counts[key]}", f"spl:{code}:l:{key}:0")
                for key, title in msg.PRODUCT_FILTERS.items() if counts[key] or key == selected]
        turn = [button("◀️ Trước", f"spl:{code}:l:{selected}:{page - 1}")] if page else []
        turn += [button("Sau ▶️", f"spl:{code}:l:{selected}:{page + 1}")] if page < pages - 1 else []
        title = "SHOP TỰ BÁN" if own else f"{supplier_icon(code)} {label(code).upper()}"
        whys = self.repo.hidden_why() if selected == "h" else {}
        self._show(chat_id, message_id, msg.admin_product_list(title, counts, selected, page, pages), keyboard(
            tabs[:2], tabs[2:],
            *[[button(msg.list_product_button(p, selected, whys.get(p.id, "")), f"a:p:{p.id}", msg.icon_id(p.name))]
              for p in groups[selected][page * PRODUCT_PAGE:(page + 1) * PRODUCT_PAGE]],
            turn,
            [button("➕ Thêm món", "apn")] if own else [],
            [button("⬅️ Hàng hoá", "agp") if own else button(f"⬅️ {label(code)}", f"spl:{code}")],
        ))

    def show_finance_hub(self, chat_id: int, message_id: int | None) -> None:
        stats = self.repo.stats(self.settings.admin_ids)
        self._show(chat_id, message_id, msg.admin_finance_hub(stats, self._supplier_stats()), keyboard(
            [button("💵 Dòng tiền & biên lãi", "acf")],
            [button("💸 Giao dịch", "al"), button("🏦 Vốn & ví nguồn", "avl")],
            [button("➖ Ghi khoản chi", "axn"), button("🧾 Khoản chi", "axl")],
            [button("⬅️ Quản lý", "adm")],
        ))

    def show_goods_hub(self, chat_id: int, message_id: int | None) -> None:
        suppliers = self._supplier_stats()
        own = [p for p in self.repo.list_products(include_inactive=True) if p.upstream_id is None]
        sources = [button(msg.supplier_button(x), f"spl:{x.code}") for x in suppliers]
        self._show(chat_id, message_id, msg.admin_goods_hub(suppliers, own), keyboard(
            *[sources[i:i + 2] for i in range(0, len(sources), 2)],
            [button(f"🤝 Shop tự bán ({len(own)})", "spl:shop:l:s:0")],
            *([[button(f"🧺 Hàng dự trữ ({reserve})", "a:rv")]] if (reserve := sum(self.repo.reserve_counts().values())) else []),
            [button("🔎 Tìm món", "apf")] + ([button("🔄 Đồng bộ tất cả", "async")] if suppliers else []),
            [button(f"🔁 Ghép nguồn ({len(self.repo.fill_suggestions())} gợi ý)", "afg"),
             button(f"⚠️ Giá lệch ({len(self.price_issues())})", "apc")],
            [button("⬅️ Quản lý", "adm")],
        ))

    def show_sales_hub(self, chat_id: int, message_id: int | None) -> None:
        """Mọi việc kéo khách mua: giảm giá, mã giảm, nhắn khách."""
        running = sum(1 for p in self.repo.list_products(include_inactive=True) if p.regular_price)
        on = self.restock_dm_enabled()
        self._show(chat_id, message_id, msg.admin_sales_hub(running, sum(1 for c in self.repo.coupons() if c.live), on), keyboard(
            [button("🔥 Giảm giá món", "kma"), button("🎟 Mã giảm giá", "cpn")],
            [button("📢 Thông báo cho khách", "a:nt")],
            [button("🔕 Tắt tự báo hàng mới" if on else "🔔 Bật tự báo hàng mới", "abt")],
            [button("⬅️ Quản lý", "adm")],
        ))

    def show_settings(self, chat_id: int, message_id: int | None) -> None:
        keys = sum(1 for k in self.repo.list_keys() if k.active)
        self._show(chat_id, message_id, msg.admin_settings(self._shop_line(), keys, self.upsell.on), keyboard(
            [button(self._hours_button(), "ahr")],
            [button(msg.upsell_switch(self.upsell.on), "aups")],
            [button("🎨 Logo hãng", "aic"), button("🔑 Khóa API đại lý", "ak")],
            [button("⬅️ Quản lý", "adm")],
        ))

    def find_product(self, chat_id: int, user: User, text: str) -> None:
        """Tìm trong mọi nguồn, kể cả món đang ẩn. Giữ chế độ tìm để gõ tiếp tên khác."""
        found = msg.find_products(self.repo.list_products(include_inactive=True), text)
        self._set_await(user.user_id, "find")
        self._show(chat_id, None, msg.admin_found(text, len(found)), keyboard(
            *[[button(msg.found_product_button(p), f"a:p:{p.id}")] for p in found[:msg.FIND_MAX]],
            [button("⬅️ Hàng hoá", "agp")]))

    # ---------- một món, nhiều nguồn (PLAN-258) ----------

    def show_fill(self, chat_id: int, message_id: int | None, main_id: int) -> None:
        sources = self.repo.fill_sources(main_id)
        if not sources:
            self._show(chat_id, message_id, "Không tìm thấy sản phẩm.", keyboard([button("⬅️ Hàng hoá", "agp")]))
            return
        main = sources[0][0]
        margin, own = self.repo.fill_margin(main_id)
        suggested = [b for m, b in self.repo.fill_suggestions() if m.id == main_id]
        rows = [[button(f"✖️ Gỡ {label(p.supplier)}: {p.name[:28]}", f"a:fu:{p.id}")] for p, _ in sources[1:]]
        rows += [[button(f"➕ Gắn {label(b.supplier)}: {b.name[:28]}", f"a:fa:{main_id}:{b.id}")] for b in suggested]
        self._show(chat_id, message_id, msg.admin_fill(main, sources, margin, own), keyboard(
            *rows,
            [button("💵 Lãi tối thiểu", f"a:fm:{main_id}")],
            [button("⬅️ Món này", f"a:p:{main_id}"), button("🔁 Ghép nguồn", "afg")],
        ))

    # ---------- soát giá (PLAN-259) ----------

    def _price_items(self) -> list[price_check.Item]:
        return [price_check.Item(p.id, p.name, p.price) for p in map(without_promo, self.repo.list_products()) if p.stock > 0]

    def price_issues(self) -> list[price_check.Issue]:
        """Đường thường: luật soát + bỏ cặp AI đã phán là hai món khác (đọc cache, không gọi AI)."""
        issues = price_check.check(self._price_items())
        different = {key for i in issues if i.kind == "trung" and len(i.items) == 2
                     and self.repo.get_state(f"price_ai:{(key := price_check.pair_key(i.items))}") == "diff"}
        return price_check.prune(issues, different)

    def _price_generate(self, prompt: str) -> str:
        """Cổng chung (Xingchi → 9Router → Gemini) trước; cả chuỗi tịt thì nhờ Muse đỡ."""
        call = self.chat_generate or (lambda p: AIUseCases.generate_text(p, purpose=AIPurpose.GENERIC))
        try:
            raw, _meta = call(prompt)
        except Exception:
            logger.exception("[Store] soát giá: cổng AI chung lỗi")
            raw = ""
        return raw if (raw or "").strip() else self._muse_generate(prompt)

    def _muse_generate(self, prompt: str) -> str:
        """Hỏi Muse (muse2api chạy trong máy, tài khoản của anh). Chậm hơn nên chỉ dùng khi cổng chung tịt."""
        if self.chat_generate is not None:  # test: không gọi mạng
            return ""
        import toolsauto.config as ts_config
        try:
            with open(ts_config.MUSE2API_KEY_FILE, encoding="utf-8") as f:
                key = f.read().strip()
            r = requests.post(f"{ts_config.MUSE2API_URL}/v1/chat/completions",
                              headers={"Authorization": f"Bearer {key}"},
                              json={"model": "muse-chat", "messages": [{"role": "user", "content": prompt}]},
                              timeout=90)
            r.raise_for_status()
            return str((r.json().get("choices") or [{}])[0].get("message", {}).get("content") or "")
        except Exception:
            logger.exception("[Store] soát giá: hỏi Muse lỗi")
            return ""

    def refresh_price_ai(self) -> None:
        """Hỏi AI cho cặp «cùng món» chưa có phán đoán, nhớ vào state. Chỉ gọi sau đồng bộ, không ở đường thường."""
        for issue in price_check.check(self._price_items()):
            if issue.kind != "trung" or len(issue.items) != 2:
                continue
            key = price_check.pair_key(issue.items)
            if self.repo.get_state(f"price_ai:{key}") is not None:
                continue
            try:
                verdict = price_check.read_verdict(self._price_generate(
                    price_check.judge_prompt(issue.items[0].name, issue.items[1].name)))
            except Exception:
                logger.exception("[Store] soát giá: hỏi AI lỗi")
                continue  # để nguyên, lần đồng bộ sau hỏi lại
            if verdict is not None:
                self.repo.set_state(f"price_ai:{key}", "same" if verdict else "diff")

    def show_price_issues(self, chat_id: int, message_id: int | None) -> None:
        issues = self.price_issues()[:PRICE_PAGE]
        ids = list(dict.fromkeys(x.id for issue in issues for x in issue.items))
        names = {x.id: x.name for issue in issues for x in issue.items}
        rows = [[button(f"#{i} {names[i][:32]}", f"a:p:{i}")] for i in ids]
        self._show(chat_id, message_id, msg.admin_price_issues(issues), keyboard(*rows, [button("⬅️ Hàng hoá", "agp")]))

    def alert_price_issues(self) -> None:
        """Sau mỗi lượt đồng bộ: có chỗ giá lệch mới thì báo admin một lần (đổi danh sách mới báo lại)."""
        self.refresh_price_ai()  # chỉ hỏi AI ở đây; đường thường đọc lại cache
        issues = self.price_issues()
        sig = price_check.signature(issues)
        if sig == self.repo.get_state("price_check_sig"):
            return
        self.repo.set_state("price_check_sig", sig)
        if issues:
            self.notify_admins(msg.admin_price_alert(len(issues)), keyboard([button("⚠️ Xem giá lệch", "apc")]))

    def show_fill_pairs(self, chat_id: int, message_id: int | None) -> None:
        pairs = self.repo.fill_suggestions()[:FILL_PAGE]
        rows = [[button(f"✅ Duyệt {n}", f"a:fa:{m.id}:{b.id}"), button(f"🚫 Bỏ {n}", f"a:fn:{m.id}:{b.id}")]
                for n, (m, b) in enumerate(pairs, 1)]
        if len(pairs) > 1:
            rows.append([button(f"✅ Duyệt cả {len(pairs)} cặp", "afy")])
        self._show(chat_id, message_id, msg.admin_fill_pairs(pairs), keyboard(*rows, [button("⬅️ Hàng hoá", "agp")]))

    def show_capital_hub(self, chat_id: int, message_id: int | None) -> None:
        suppliers = self._supplier_stats()
        self._show(chat_id, message_id, msg.admin_capital_hub(suppliers), keyboard(
            *[[button(f"{x.icon} Sổ {x.label}", f"spl:{x.code}:cap"), button("➕ Ghi nạp", f"spl:{x.code}:capn")]
              for x in suppliers],
            [button("⬅️ Tài chính", "agf")],
        ))

    def show_customers_hub(self, chat_id: int, message_id: int | None) -> None:
        stats = self.repo.stats(self.settings.admin_ids)
        pending = f" ({stats['pending_topups']})" if stats["pending_topups"] else ""
        keys = sum(1 for k in self.repo.list_keys() if k.active)
        self._show(chat_id, message_id, msg.admin_customers_hub(stats, self.repo.source_counts(), keys,
                                                                 len(self.repo.ctv_list())), keyboard(
            [button(f"💳 Nạp chờ duyệt{pending}", "at"), button("💵 Cộng/trừ tiền", "aa")],
            [button("🤝 Cộng tác viên", "ctv"), button("🎁 Giá riêng", "a:gr:0")],
            [button("⬅️ Quản lý", "adm")],
        ))

    # ---------- cộng tác viên (PLAN-231) ----------
    # ctvp:<trang> món · a:cp:<món> · a:cps:<món>:<mã mức, x = bỏ> · a:cpx:<món> gõ giá.
    # ctv danh sách · ctvn thêm · a:cv:<khách> · a:cvs:<khách>:<bps> đặt mức (0 = dừng) · a:cvx gõ mức · a:cvn từ chối.

    @staticmethod
    def _ctv_levels(user: User) -> list[list[dict]]:
        levels = [button(f"• {msg.percent(b)} •" if b == user.ctv_bps else f"Giảm {msg.percent(b)}", f"a:cvs:{user.user_id}:{b}")
                  for b in msg.CTV_PRESETS]
        return [levels, [button("✍️ Mức khác", f"a:cvx:{user.user_id}")]]

    def show_ctv_list(self, chat_id: int, message_id: int | None) -> None:
        rows = self.repo.ctv_list()
        self._show(chat_id, message_id, msg.admin_ctv_list(rows, f"https://t.me/{self.bot_username}?start=ctv"), keyboard(
            *[[button(msg.ctv_button(u, stats), f"a:cv:{u.user_id}")] for u, stats in rows[:50]],
            [button("💲 Giá CTV từng món", "ctvp:0"), button("📈 Mốc tự nâng", "ctvt")], [button("➕ Thêm CTV", "ctvn")], [button("⬅️ Khách", "agc")]))

    def show_ctv(self, chat_id: int, message_id: int | None, target: User) -> None:
        floored = [p for p in (for_ctv(without_promo(p), target.ctv_bps) for p in self.repo.list_products())
                   if p.list_price and p.price <= max(p.cost or 0, p.shop_cost or 0)]
        stats, tiers, auto = self.repo.buyer_stats(target.user_id), self.repo.ctv_tiers(), self._ctv_auto(target.user_id)
        note = ""
        if target.ctv_bps and tiers:
            ahead = msg.next_tier(tiers, stats["revenue"], target.ctv_bps)
            note = "\n📈 Tự nâng: " + ("tắt" if not auto else f"còn {msg.vnd(ahead[0])} nữa lên {msg.percent(ahead[1])}" if ahead
                                      else "đã ở mức cao nhất")
        self._show(chat_id, message_id, msg.admin_ctv(target, stats, floored, note), keyboard(
            *self._ctv_levels(target),
            [button("📈 Tự nâng: Bật" if auto else "📈 Tự nâng: Tắt", f"a:cva:{target.user_id}")] if target.ctv_bps and tiers else [],
            [button("🧾 Xem đơn", f"a:cvo:{target.user_id}")],
            [button("⏹ Dừng làm CTV", f"a:cvs:{target.user_id}:0")] if target.ctv_bps else [],
            [button("⬅️ Cộng tác viên", "ctv")]))

    def _ctv_auto(self, user_id: int) -> bool:
        return self.repo.get_state(f"ctv_noauto:{user_id}") is None

    def show_ctv_tiers(self, chat_id: int, message_id: int | None) -> None:
        tiers = self.repo.ctv_tiers()
        products = [without_promo(p) for p in self.repo.list_products()]
        at_cost = [(bps, sum(1 for p in products if not p.ctv_rule and msg.ctv_floor(p)
                             and ctv_price(p, bps) <= msg.ctv_floor(p))) for _, bps in tiers]
        self._show(chat_id, message_id, msg.admin_ctv_tiers(tiers, at_cost), keyboard(
            *[[button(msg.tier_button(t), f"a:cvd:{t[0]}")] for t in tiers],
            [button("➕ Thêm / đổi mốc", "ctvta")] if len(tiers) < msg.CTV_MAX_TIERS else [],
            [button("⬅️ Cộng tác viên", "ctv")]))

    def check_ctv_levels(self) -> int:
        """Vòng nền: CTV đạt mốc doanh thu 30 ngày thì nâng mức, báo CTV và admin. Không bao giờ hạ. Trả số người được nâng."""
        tiers = self.repo.ctv_tiers()
        if not tiers:
            return 0
        raised = 0
        for user, stats in self.repo.ctv_list():
            bps = msg.tier_for(tiers, stats["revenue"])
            if bps <= user.ctv_bps or not self._ctv_auto(user.user_id) or not self.repo.raise_ctv(user.user_id, user.ctv_bps, bps):
                continue
            raised += 1
            logger.info("[Store] tự nâng CTV %s: %s → %s bps", user.user_id, user.ctv_bps, bps)
            self.notify_admins(msg.admin_ctv_raised(user, user.ctv_bps, bps, stats["revenue"]),
                               keyboard([button("🤝 Xem CTV", f"a:cv:{user.user_id}")]))
            try:
                self.tg.send_message(user.user_id, msg.ctv_raised(bps), keyboard([button("🛒 Mua hàng", "shop")]))
            except Exception:
                logger.warning("[Store] báo CTV %s lên mức lỗi", user.user_id)
        return raised

    def show_ctv_products(self, chat_id: int, message_id: int | None, page: int) -> None:
        products = [without_promo(p) for _, items in msg.by_category(self.repo.list_products()) for p in items]
        pages = max((len(products) + PRODUCT_PAGE - 1) // PRODUCT_PAGE, 1)
        page = min(max(page, 0), pages - 1)
        turn = [button("◀️ Trước", f"ctvp:{page - 1}")] if page else []
        turn += [button("Sau ▶️", f"ctvp:{page + 1}")] if page < pages - 1 else []
        self._show(chat_id, message_id, msg.admin_ctv_products(
            len(products), sum(1 for p in products if p.ctv_rule), page, pages), keyboard(
            *[[button(msg.ctv_product_button(p, ctv_price(p, 1)), f"a:cp:{p.id}", msg.icon_id(p.name))]
              for p in products[page * PRODUCT_PAGE:(page + 1) * PRODUCT_PAGE]],
            turn, [button("⬅️ Cộng tác viên", "ctv")]))

    def show_ctv_product(self, chat_id: int, message_id: int | None, product: Product) -> None:
        product = without_promo(product)
        pid = product.id
        prices = [("Mọi CTV", ctv_price(product, 1))] if product.ctv_rule else [
            (f"CTV mức {msg.percent(b)}", ctv_price(product, b)) for b in msg.CTV_PRESETS]
        levels = [button(("• {} •" if code == product.ctv_rule else "{}").format("−" + msg.percent(int(code[1:]))), f"a:cps:{pid}:{code}")
                  for code in msg.CTV_PRODUCT_PRESETS]
        self._show(chat_id, message_id, msg.admin_ctv_product(product, prices), keyboard(
            levels, [button("✍️ Gõ giá CTV", f"a:cpx:{pid}"), button("🚫 Không giảm", f"a:cps:{pid}:p0")],
            [button("↩️ Theo mức từng người", f"a:cps:{pid}:x")] if product.ctv_rule else [],
            [button("📋 Món khác", "ctvp:0"), button("⬅️ Về món này", f"a:p:{pid}")]))

    def set_ctv(self, chat_id: int, message_id: int | None, user_id: int, bps: int, by: str) -> str:
        before = self.repo.get_user(user_id)
        if before is None:
            return "Không tìm thấy khách."
        target = self.repo.set_ctv(user_id, bps)
        # Anh chủ động để thấp hơn mốc họ đã đạt: tắt tự nâng, kẻo vòng nền nâng lại ngay. Lần duyệt đầu thì không.
        held = 0 < bps < msg.tier_for(self.repo.ctv_tiers(), self.repo.buyer_stats(user_id)["revenue"]) and before.ctv_bps > 0
        if held:
            self.repo.set_state(f"ctv_noauto:{user_id}", "1")
        elif not bps:
            self.repo.delete_state(f"ctv_noauto:{user_id}")
        self.show_ctv(chat_id, message_id, target)
        if before.ctv_bps == bps:
            return "Mức này đang dùng rồi."
        logger.info("[Store] %s đổi mức CTV của %s: %s → %s bps", by, user_id, before.ctv_bps, bps)
        self.tg.send_message(user_id, msg.ctv_welcome(bps) if bps else msg.CTV_ENDED, keyboard([button("🛒 Mua hàng", "shop")]))
        return f"Đã đặt giảm {msg.percent(bps)}, bot đã báo CTV." + (" Đã tắt tự nâng cho người này." if held else "") if bps else "Đã dừng, bot đã báo khách."

    # ---------- tăng giá bán ----------
    # Callback: a:mkh:<sp> màn chọn mức · a:mkp:<sp>:<mã> xem trước · a:mka:<sp>:<mã> áp dụng · a:mkx:<sp> gõ mức · a:mkf:<nguồn>:v700/v0 phí SePay.
    # <sp> = 0: mức chung mọi món FatCat; khác 0: id sản phẩm (giá riêng). <mã> = Markup.code, "x" = bỏ giá riêng.

    def _markup_rows(self, target: int, supplier: str) -> list[list[dict]]:
        # Nguồn thêm không có «giá lẻ»: mức 0 nghĩa là bán bằng vốn nên không đưa ra.
        presets = [button(msg.markup_button(m), f"a:mkp:{target}:{m.code}") for m in pricing.PRESETS
                   if m.value or supplier == FATCAT]
        return [presets[i:i + 3] for i in range(0, len(presets), 3)] + [[button("✍️ Mức khác", f"a:mkx:{target}")]]

    @staticmethod
    def _markup_for_price(row: pricing.PriceRow, price: int | None) -> Markup | None:
        """Mức cộng thêm để món bán đúng `price`. None = không đặt được (hết lãi, dưới giá lẻ nguồn, hoặc quá cao)."""
        if price is None or price - row.fee <= row.cost or price - row.fee < row.base:
            return None
        return pricing.decode(f"v{price - row.fee - row.base}")

    def _lower_rows(self, row: pricing.PriceRow) -> list[list[dict]]:
        """PLAN-269: hạ giá so với giá đang bán. Mức nào không còn lãi thì không đưa ra."""
        steps = [("−500đ", row.price - 500), ("−1.000đ", row.price - 1_000), ("−10%", row.price * 9 // 1_000 * 100)]
        lower = [button(f"{name} → {msg.vnd(price)}", f"a:mkp:{row.product_id}:{markup.code}")
                 for name, price in steps if price < row.price and (markup := self._markup_for_price(row, price))]
        return [lower[:2], lower[2:] + [button("✍️ Gõ giá bán", f"a:mkg:{row.product_id}")]]

    def show_markup(self, chat_id: int, message_id: int | None, supplier: str = FATCAT) -> None:
        rows = self.fulfiller.preview(None, supplier=supplier)
        fee = self.fulfiller.fee()
        switch = button(f"💳 Bỏ phí SePay {msg.vnd(fee)}/món", f"a:mkf:{MARKUP_TARGETS[supplier]}:v0") if fee else button(
            f"💳 Cộng phí SePay {msg.vnd(pricing.SEPAY_FEE_VND)}/món (từ 5.000đ)",
            f"a:mkf:{MARKUP_TARGETS[supplier]}:v{pricing.SEPAY_FEE_VND}")
        self._show(chat_id, message_id, msg.admin_markup(self.fulfiller.global_markup(supplier), rows, supplier, fee), keyboard(
            *self._markup_rows(MARKUP_TARGETS[supplier], supplier),
            [switch],
            [button("📦 Giá riêng từng món", f"spl:{supplier}:own")],
            [button(f"⬅️ {label(supplier)}", f"spl:{supplier}")],
        ))

    def show_markup_products(self, chat_id: int, message_id: int | None, supplier: str = FATCAT) -> None:
        rows = [[button(f"{'🔒 ' if r.own else ''}{msg.button_icon(r.name)}{r.name} · {msg.vnd(r.price)}",
                        f"a:mkh:{r.product_id}", msg.icon_id(r.name))]
                for r in self.fulfiller.preview(None, supplier=supplier)]
        rows.append([button("⬅️ Giá bán", f"spl:{supplier}:price")])
        self._show(chat_id, message_id, f"📦 <b>Giá riêng từng món · {label(supplier)}</b>\n🔒 = đang có giá riêng. Chọn món:",
                   keyboard(*rows))

    def _markup_supplier(self, target: int) -> str | None:
        """Nguồn của đích tăng giá: số dương là sản phẩm, còn lại là mức chung của một nguồn."""
        if target > 0:
            return self.repo.get_product(target).supplier if self.fulfiller.preview(None, target) else None
        return next((c for c, t in MARKUP_TARGETS.items() if t == target and c in self._supplier_codes()), None)

    def _markup_preview_rows(self, target: int, markup: Markup | None, supplier: str) -> list[pricing.PriceRow]:
        return self.fulfiller.preview(markup, target) if target > 0 else self.fulfiller.preview(markup, supplier=supplier)

    def show_markup_preview(self, chat_id: int, message_id: int | None, target: int, markup: Markup | None) -> None:
        supplier = self._markup_supplier(target)
        if supplier is None:
            self._show(chat_id, message_id, MARKUP_GONE, keyboard([button("⬅️ Hàng hoá", "agp")]))
            return
        back = f"a:mkh:{target}" if target > 0 else f"spl:{supplier}:price"
        code = markup.code if markup else "x"
        self._show(chat_id, message_id,
                   msg.markup_preview(markup, self._markup_preview_rows(target, markup, supplier), MARKUP_DAYS,
                                      self._upstream_balance(supplier), single=target > 0, supplier=supplier),
                   keyboard([button("✅ Áp dụng", f"a:mka:{target}:{code}")], [button("⬅️ Chọn mức khác", back)]))

    def _on_markup(self, chat_id: int, message_id: int, user: User, action: str, target: int, code: str) -> str | None:
        supplier = self._markup_supplier(target)
        if supplier is None:
            return MARKUP_GONE
        single = target > 0
        if action == "mkh":
            if not single:
                self.show_markup(chat_id, message_id, supplier)
                return None
            row = self.fulfiller.preview(None, target)[0]
            extra = [[button("↩️ Theo mức chung", f"a:mkp:{target}:x")]] if row.own else []
            self._show(chat_id, message_id, msg.admin_product_markup(row, self.fulfiller.global_markup(supplier)), keyboard(
                *self._lower_rows(row), *self._markup_rows(target, supplier), *extra,
                [button("⬅️ Sản phẩm", f"a:p:{target}"), button("📦 Món khác", f"spl:{supplier}:own")],
            ))
            return None
        if action == "mkg":
            if not single:
                return "Chọn từng món để gõ giá bán."
            self._set_await(user.user_id, "sell_price", target=target)
            self._show(chat_id, message_id, msg.ask_sell_price(self.fulfiller.preview(None, target)[0]),
                       keyboard([button("⬅️ Quay lại", f"a:mkh:{target}")]))
            return None
        if action == "mkx":
            self._set_await(user.user_id, "markup", target=target)
            self._show(chat_id, message_id, msg.ask_markup(supplier),
                       keyboard([button("⬅️ Quay lại", f"a:mkh:{target}")]))
            return None
        if action == "mkf":
            fee = pricing.fee_of(code)
            if code not in ("v0", f"v{pricing.SEPAY_FEE_VND}"):
                return "Mức phí không hợp lệ."
            changed = self.fulfiller.set_fee(fee)
            self._show(chat_id, message_id, msg.fee_changed(fee, changed), keyboard(
                [button("💲 Giá bán", f"spl:{supplier}:price"), button("🛒 Xem shop", "shop")]))
            logger.info("[Store] admin %s đặt phí SePay %sđ/món (%s món)", user.user_id, fee, changed)
            return "Đã đổi giá."
        markup = None if code == "x" and single else pricing.decode(code)
        if markup is None and not (code == "x" and single):
            return "Mức tăng không hợp lệ."
        if action == "mkp":
            self.show_markup_preview(chat_id, message_id, target, markup)
            return None
        if supplier != FATCAT:
            on_sale = {p.id for p in self.repo.list_products()}
            if any(r.new_price - r.fee <= r.cost for r in self._markup_preview_rows(target, markup, supplier)
                   if r.product_id in on_sale):
                return "Mức này làm món đang bán không còn lãi. Chọn mức cao hơn, hoặc ẩn món đó trước."
        changed = self.fulfiller.set_markup(markup, target if single else None, supplier)
        name = self.repo.get_product(target).name if single else None
        self._show(chat_id, message_id, msg.markup_applied(markup, changed, name, supplier), keyboard(
            [button("📦 Về món này", f"a:p:{target}")] if single else
            [button("📋 Chọn món mở bán", f"spl:{supplier}:l:h:0")] if supplier != FATCAT else [],
            [button("💲 Giá bán", f"spl:{supplier}:price"), button("🛒 Xem shop", "shop")],
            [button(f"⬅️ {label(supplier)}", f"spl:{supplier}")],
        ))
        logger.info("[Store] admin %s đổi tăng giá %s → %s (%s món)", user.user_id, target if single else f"chung {supplier}",
                    code, changed)
        return "Đã đổi giá."

    # ---------- khuyến mãi có hạn (PLAN-268) ----------

    @staticmethod
    def _promo_typed_price(product: Product, code: str) -> int:
        """Giá đúng như admin chọn, chưa bị chặn ở giá vốn: để báo «không còn lãi» thay vì lặng lẽ bán bằng vốn."""
        return promo_price(replace(without_promo(product), cost=None, shop_cost=None), code)

    def _on_promo(self, chat_id: int, message_id: int | None, user: User, action: str, product_id: int,
                  args: list[str]) -> str | None:
        """a:km món · kmx gõ mức · kd mức → chọn giờ · kt mức, giờ → xem lại · ky mức, giờ, báo khách → chạy · kx dừng."""
        shown = self.repo.get_product(product_id)
        if shown is None:
            return "Không tìm thấy sản phẩm."
        product = without_promo(shown)
        if action != "kx" and (shown.fill_for is not None or self.stars.selected(product_id)):
            return "Món này không đặt khuyến mãi được."
        back = [button("⬅️ Quay lại", f"a:km:{product_id}")]
        if action == "kx":
            self.repo.clear_promo(product_id)
            logger.info("[Store] admin:%s dừng khuyến mãi món #%s", user.user_id, product_id)
            self.show_admin_product(chat_id, message_id, product_id)
            return f"Đã dừng khuyến mãi, giá về {msg.vnd(product.price)}."
        if action == "km":
            running = shown if shown.regular_price else None
            levels = [button(f"−{msg.percent(int(code[1:]))} → {msg.vnd(price)}", f"a:kd:{product_id}:{code}")
                      for code in msg.PROMO_PRESETS
                      if not msg.promo_error(product, price := self._promo_typed_price(product, code))]
            self._show(chat_id, message_id, msg.admin_promo(product, running), keyboard(
                levels[:2], levels[2:], [button("✍️ Gõ giá hoặc % khác", f"a:kmx:{product_id}")],
                [button("⏹ Dừng khuyến mãi", f"a:kx:{product_id}")] if running else [],
                [button("⬅️ Sản phẩm", f"a:p:{product_id}")]))
            return None
        if action == "kmx":
            self._set_await(user.user_id, "promo", pid=product_id)
            self._show(chat_id, message_id, msg.ask_promo(product), keyboard(back))
            return None
        if not args or not msg.promo_code_ok(args[0]):
            return "Mức giảm không hợp lệ."
        code = args[0]
        price = self._promo_typed_price(product, code)
        error = msg.promo_error(product, price)  # giá hoặc vốn có thể đã đổi từ lúc mở màn
        if error:
            return error
        if action == "kd":
            times = [button(msg.promo_hours(h), f"a:kt:{product_id}:{code}:{h}") for h in msg.PROMO_HOURS]
            self._show(chat_id, message_id, msg.admin_promo_time(product, price), keyboard(times[:3], times[3:], back))
            return None
        hours_long = int(args[1]) if len(args) > 1 and args[1].isdigit() else 0
        if hours_long not in msg.PROMO_HOURS:
            return "Thời gian không hợp lệ."
        after = self.repo.promo_preview(product_id, code)
        can_announce = after.on_sale and msg.sellable(after) and not self.shop_status().closed
        if action == "kt":
            go = f"a:ky:{product_id}:{code}:{hours_long}"
            self._show(chat_id, message_id, msg.admin_promo_confirm(
                product, price, hours_long, can_announce, msg.sellable(shown) and not msg.sellable(after)), keyboard(
                [button("🔥 Chạy + báo khách", f"{go}:1")] if can_announce else [],
                [button("✅ Chạy, không báo", f"{go}:0")], back))
            return None
        self.repo.set_promo(product_id, code, hours_long)
        logger.info("[Store] admin:%s khuyến mãi món #%s: %s trong %s giờ", user.user_id, product_id, code, hours_long)
        announce = can_announce and args[2:] == ["1"]
        if announce:
            self.announce_promo(product_id)
        self.show_admin_product(chat_id, message_id, product_id)
        return "🔥 Đã chạy khuyến mãi" + (", đang báo khách." if announce else ".")

    def announce_promo(self, product_id: int) -> None:
        """Đăng kênh và nhắn riêng khách còn nhận tin."""
        product = self.repo.get_product(product_id)
        text = msg.promo_announcement(product)
        if self.settings.channel_id:
            self.tg.send_message(self.settings.channel_id, text,
                                 {"inline_keyboard": [[{"text": "🛒 Mua ngay", "url": self._buy_url(product_id)}]]})
        self.broadcast_executor.submit(self._broadcast, text, button("🛒 Mua ngay", f"p:{product_id}"), "khuyến mãi", product.name)

    def check_promos(self) -> None:
        """Vòng nền: báo admin (im lặng) đợt khuyến mãi vừa hết giờ. Nhiều món hết cùng lúc thì một tin."""
        ended = [p for p in map(self.repo.get_product, self.repo.pop_expired_promos()) if p]
        if ended:
            again = f"a:km:{ended[0].id}" if len(ended) == 1 else "kma"
            self.notify_admins(msg.promo_ended(ended), keyboard([button("🔥 Chạy tiếp", again)]), quiet=True)

    # ---------- giảm nhiều món một lúc (PLAN-269) ----------

    def _promo_scope(self, scope: str) -> str:
        return {"all": "cả shop", "shop": "món shop tự bán"}.get(scope) or f"nguồn {label(scope)}"

    def _bulk_promo(self, scope: str, code: str) -> tuple[list[tuple[Product, int]], list[Product], int]:
        """(món giảm được + giá mới, món phải giữ giá thường, số món đang có đợt khác). Món theo giá thường."""
        rows, skipped, replaced = [], [], 0
        for shown in self.repo.list_products():
            own = shown.upstream_id is None
            if (shown.fill_for is not None or not shown.on_sale or self.stars.selected(shown.id)
                    or scope != "all" and scope != ("shop" if own else shown.supplier)):
                continue
            product, price = without_promo(shown), self._promo_typed_price(shown, code)
            if msg.promo_error(product, price) or (msg.sellable(shown) and not msg.sellable(self.repo.promo_preview(shown.id, code))):
                skipped.append(product)
                continue
            rows.append((product, price))
            replaced += shown.regular_price is not None
        return rows, skipped, replaced

    def show_promo_hub(self, chat_id: int, message_id: int | None) -> None:
        running = [p for p in self.repo.list_products(include_inactive=True) if p.regular_price]
        scopes = [button(label(code), f"kma:s:{code}") for code in self._supplier_codes() if self.fulfiller.selling(code)]
        scopes.append(button("🤝 Shop tự bán", "kma:s:shop"))
        self._show(chat_id, message_id, msg.admin_promo_hub(running), keyboard(
            [button("🔥 Giảm cả shop", "kma:s:all")], *[scopes[i:i + 2] for i in range(0, len(scopes), 2)],
            [button(f"⏹ Dừng tất cả ({len(running)} món)", "kma:x")] if running else [],
            [button("⬅️ Khuyến mãi", "akm")]))

    def _on_bulk_promo(self, chat_id: int, message_id: int | None, user: User, args: list[str]) -> str | None:
        """kma · kma:s:<phạm vi> chọn mức · g gõ mức · t:<phạm vi>:<mức> chọn giờ · v:…:<giờ> xem lại · y:…:<báo> chạy · x dừng hết."""
        action, scope = (args + ["", ""])[:2]
        if not action:
            self.show_promo_hub(chat_id, message_id)
            return None
        if action == "x":
            count = self.repo.clear_promos()
            logger.info("[Store] admin:%s dừng mọi khuyến mãi (%s món)", user.user_id, count)
            self.show_promo_hub(chat_id, message_id)
            return f"Đã dừng khuyến mãi {count} món, giá về như thường."
        if scope not in {"all", "shop", *self._supplier_codes()}:
            return "Không tìm thấy nguồn này."
        name = self._promo_scope(scope)
        back = [button("⬅️ Quay lại", f"kma:s:{scope}")]
        if action == "s":
            levels = [button(f"−{msg.percent(int(c[1:]))}", f"kma:t:{scope}:{c}") for c in msg.BULK_PRESETS]
            self._show(chat_id, message_id, f"🔥 Giảm bao nhiêu cho <b>{msg.esc(name)}</b>?", keyboard(
                levels[:3], levels[3:], [button("✍️ Mức khác", f"kma:g:{scope}")], [button("⬅️ Khuyến mãi", "kma")]))
            return None
        if action == "g":
            self._set_await(user.user_id, "bulk_promo", scope=scope)
            self._show(chat_id, message_id, msg.ask_bulk_promo(name), keyboard(back))
            return None
        code = args[2] if len(args) > 2 else ""
        if not code.startswith("p") or not msg.promo_code_ok(code):
            return "Mức giảm không hợp lệ."
        if action == "t":
            times = [button(msg.promo_hours(h), f"kma:v:{scope}:{code}:{h}") for h in msg.PROMO_HOURS]
            self._show(chat_id, message_id, f"🔥 Giảm {msg.percent(int(code[1:]))} · {msg.esc(name)}\n\nChạy trong bao lâu?",
                       keyboard(times[:3], times[3:], back))
            return None
        length = int(args[3]) if len(args) > 3 and args[3].isdigit() else 0
        if length not in msg.PROMO_HOURS:
            return "Thời gian không hợp lệ."
        rows, skipped, replaced = self._bulk_promo(scope, code)
        can_announce = any(msg.sellable(p) for p, _ in rows) and not self.shop_status().closed
        if action == "v":
            go = f"kma:y:{scope}:{code}:{length}"
            self._show(chat_id, message_id, msg.admin_bulk_promo(name, code, length, rows, skipped, replaced), keyboard(
                [button("🔥 Chạy + báo khách", f"{go}:1")] if can_announce else [],
                [button("✅ Chạy, không báo", f"{go}:0")] if rows else [], back))
            return None
        if action != "y" or not rows:
            return "Không món nào giảm được mức này."
        self.repo.set_promos([p.id for p, _ in rows], code, length)
        logger.info("[Store] admin:%s khuyến mãi %s: %s trong %s giờ, %s món", user.user_id, scope, code, length, len(rows))
        announce = can_announce and args[4:] == ["1"]
        if announce:
            ids = {p.id for p, _ in rows}
            text = msg.bulk_promo_announcement([p for p in self.repo.list_products() if p.id in ids and p.regular_price])
            if self.settings.channel_id:
                self.tg.send_message(self.settings.channel_id, text, {"inline_keyboard": [[
                    {"text": "🛒 Mua ngay", "url": f"https://t.me/{self.bot_username}?start=kenh"}]]})
            self.broadcast_executor.submit(self._broadcast, text, button("🛒 Xem sản phẩm", "shop"), "khuyến mãi", name)
        self.show_promo_hub(chat_id, message_id)
        return f"🔥 Đã giảm {len(rows)} món" + (", đang báo khách." if announce else ".")

    # ---------- mã giảm giá (PLAN-269) ----------

    def _on_own_price(self, chat_id: int, message_id: int | None, user: User, action: str, pid: int, args: list[int]) -> str | None:
        """Giá riêng cho một khách (PLAN-282). gr:<món, 0 = tất cả> danh sách · grf tìm món · grn chọn khách · grw:<khách> gõ giá
        · grs:<khách>:<giá>:<1 đơn?> lưu · gru:<khách> xem · grx:<khách> bỏ · grm:<khách> báo khách."""
        product = self.repo.get_product(pid) if pid else None
        self._clear_await(user.user_id)
        if action == "grf":
            self._set_await(user.user_id, "own_item")
            self._show(chat_id, message_id, "🎁 Gõ tên món, ví dụ <code>500$ claude</code>. Gõ /huy để thôi.",
                       keyboard([button("⬅️ Giá riêng", "a:gr:0")]))
            return None
        if pid and product is None:
            return "Không tìm thấy sản phẩm."
        if product and self.stars.selected(pid):
            return "Món này bán bằng Stars, chưa đặt giá riêng được."
        sources = self.repo.fill_sources(pid) if pid else []
        if action in {"gr", "grx"}:
            if action == "grx":
                self.repo.drop_own_price(args[0], pid)
                logger.info("[Store] admin:%s bỏ giá riêng món %s của khách %s", user.user_id, pid, args[0])
            rows = [p for p in self.repo.own_prices() if pid in (0, p.product_id)]
            self._show(chat_id, message_id, msg.admin_own_list(product, len(rows), sources), keyboard(
                *[[button(msg.own_button(self.repo.get_user(p.user_id), self.repo.get_product(p.product_id), p.price, p.once),
                          f"a:gru:{p.product_id}:{p.user_id}")] for p in rows[:30]],
                [button("➕ Thêm khách", f"a:grn:{pid}") if pid else button("➕ Đặt giá riêng", "a:grf:0")],
                [button("⬅️ Món này", f"a:p:{pid}") if pid else button("⬅️ Khách", "agc")]))
            return "Đã bỏ giá riêng." if action == "grx" else None
        if product is None:
            return "Không tìm thấy sản phẩm."
        back = [button("⬅️ Quay lại", f"a:gr:{pid}")]
        if action == "grn":
            self._set_await(user.user_id, "own_who", pid=pid)
            recent = self.repo.recent_users(8, self.settings.admin_ids)
            self._show(chat_id, message_id, msg.ask_own_who(product), keyboard(
                *[[button(u.label[:40], f"a:grw:{pid}:{u.user_id}")] for u in recent], back))
            return None
        target = self.repo.get_user(args[0])
        if target is None:
            return "Không tìm thấy khách."
        if action == "grw":
            self._set_await(user.user_id, "own_price", pid=pid, uid=target.user_id)
            self._show(chat_id, message_id, msg.ask_own_price(product, target, sources), keyboard(back))
            return None
        note = None
        if action == "grs":
            error = msg.own_price_error(product, args[1], sources)  # giá nguồn có thể đã đổi từ lúc mở màn này
            if error:
                return error.replace("<code>", "").replace("</code>", "")
            self.repo.set_own_price(target.user_id, pid, args[1], bool(args[2]))
            logger.info("[Store] admin:%s đặt giá riêng món %s cho khách %s: %s (1 đơn: %s)", user.user_id, pid, *args[:3])
            note = "Đã đặt giá riêng."
        own = self.repo.own_price(target.user_id, pid)
        if own is None:
            return "Giá riêng này đã dùng hoặc đã bỏ."
        if action == "grm":
            sent = self.tg.send_message(target.user_id, msg.own_price_told(product, own.price, own.once),
                                        keyboard([button("🛒 Mua ngay", f"p:{pid}")]))
            return "Đã báo khách." if sent else "Không gửi được, có thể khách đã chặn bot."
        self._show(chat_id, message_id, msg.admin_own(product, target, own.price, own.once, sources), keyboard(
            [button("📨 Báo khách", f"a:grm:{pid}:{target.user_id}")],
            [button("✍️ Đổi giá", f"a:grw:{pid}:{target.user_id}"), button("🗑 Bỏ giá riêng", f"a:grx:{pid}:{target.user_id}")],
            back))
        return note

    def _on_coupon(self, chat_id: int, message_id: int | None, user: User, args: list[str]) -> str | None:
        """cpn danh sách · n tạo · ok:<mã>:<mức>:<lượt>:<ngày>[:<món>] · o:… chọn món · p:…:<món> xem lại mã một món
        · v:<mã> xem · x:<mã> dừng."""
        action, code = (args + ["", ""])[:2]
        back = [button("⬅️ Mã giảm giá", "cpn")]
        if not action:
            coupons = self.repo.coupons()
            self._show(chat_id, message_id, msg.admin_coupons(coupons), keyboard(
                *[[button(msg.coupon_button(c), f"cpn:v:{c.code}")] for c in coupons[:20]],
                [button("➕ Tạo mã", "cpn:n")], [button("⬅️ Khuyến mãi", "akm")]))
            return None
        if action == "n":
            self._set_await(user.user_id, "new_coupon")
            self._show(chat_id, message_id, msg.ASK_NEW_COUPON, keyboard(back))
            return None
        note = None
        if action in {"ok", "o", "p"}:
            found = msg.parse_coupon(f"{code} 1% {args[3]} {args[4]}") if len(args) in (5, 6) else None
            if found is None or not msg.coupon_level_ok(args[2]):
                return "Mã không hợp lệ."
            only = int(args[5]) if len(args) == 6 else None
            if action == "o":
                self._set_await(user.user_id, "coupon_item", tail=":".join(args[1:5]))
                self._show(chat_id, message_id, msg.ASK_COUPON_ITEM, keyboard(back))
                return None
            if action == "p":
                product = self.repo.get_product(only) if only else None
                if product is None:
                    return "Không tìm thấy sản phẩm."
                self._clear_await(user.user_id)
                sources = self.repo.fill_sources(product.id)
                costs = [p.cost if p.cost is not None else p.shop_cost for p, _ in sources]
                price = max(coupon_price(product, 1, args[2]), min((c for c in costs if c is not None), default=0))
                self._show(chat_id, message_id, msg.admin_item_coupon_confirm(
                    code, args[2], found[2], found[3], product, price, sources), keyboard(
                    [button("✅ Tạo mã", f"cpn:ok:{':'.join(args[1:])}")], back))
                return None
            if self.repo.create_coupon(code, args[2], found[2], found[3], only) is None:
                return msg.COUPON_TAKEN
            logger.info("[Store] admin:%s tạo mã giảm giá %s", user.user_id, ":".join(args[1:]))
            note = f"Đã tạo mã {code}."
        elif action == "x":
            self.repo.stop_coupon(code)
            logger.info("[Store] admin:%s dừng mã giảm giá %s", user.user_id, code)
            note = f"Đã dừng mã {code}."
        coupon = self.repo.coupon(code)
        if coupon is None:
            return "Không tìm thấy mã."
        self._show(chat_id, message_id, msg.admin_coupon(coupon, self.repo.get_product(coupon.only) if coupon.only else None),
                   keyboard([button("⏹ Dừng mã", f"cpn:x:{code}")] if coupon.live else [], back))
        return note

    def show_admin_icons(self, chat_id: int, message_id: int | None) -> None:
        rows = [[button(msg.admin_icon_button(b), f"a:ic:{i}", msg.CUSTOM_ICONS.get(b.key))]
                for i, b in enumerate(msg.BRANDS)]
        rows.append([button("⬅️ Cài đặt", "aset")])
        self._show(chat_id, message_id, msg.ADMIN_ICONS, keyboard(*rows))

    def _set_icon(self, chat_id: int, user: User, pending: dict, message: dict) -> None:
        """Admin gửi emoji logo: lấy custom_emoji_id đầu tiên trong tin."""
        brand = msg.BRANDS[pending["brand"]]
        emoji_id = next((e.get("custom_emoji_id") for e in message.get("entities") or []
                         if e.get("type") == "custom_emoji" and e.get("custom_emoji_id")), None)
        if not emoji_id:
            self.tg.send_message(chat_id, msg.ICON_NOT_FOUND)
            return
        self.repo.set_state(f"icon:{brand.key}", str(emoji_id))
        self.load_icons()
        self._clear_await(user.user_id)
        index = pending["brand"]
        self.tg.send_message(chat_id, msg.icon_saved(brand), keyboard(
            [button(brand.label, "aic", msg.CUSTOM_ICONS.get(brand.key))],
            [button("🗑 Bỏ logo", f"a:icx:{index}"), button("🎨 Hãng khác", "aic")]))

    def show_cashflow(self, chat_id: int, message_id: int | None, code: str = "") -> None:
        """💵 Dòng tiền & biên lãi. Callback acf<kỳ>: 1 · 7 · 30 ngày, 0 = từ đầu; trống = 7 ngày."""
        days = {"1": 1, "7": 7, "30": 30, "0": None}.get(code, 7)
        tabs = [button(("• " + title + " •") if d == days else title, f"acf{d or 0}") for d, title in msg.CASHFLOW_PERIODS]
        now = datetime.now(ICT).strftime("%H:%M")
        report = self.repo.cashflow(days, admins=self.settings.admin_ids)
        report["suppliers"] = [x for x in self._supplier_stats() if x.on or x.capital_count or x.orders]
        self._show(chat_id, message_id, msg.admin_cashflow(report, now),
                   keyboard(tabs[:2], tabs[2:], [button("➖ Ghi khoản chi", "axn"), button("🧾 Khoản chi", "axl")],
                            [button("🏦 Vốn & ví nguồn", "avl")],
                            [button("🔄 Làm mới", f"acf{days or 0}")],
                            [button("⬅️ Tài chính", "agf")]))

    def show_capital(self, chat_id: int, message_id: int | None, supplier: str = FATCAT) -> None:
        rows = self.repo.recent_capital(supplier=supplier)
        delete = [button(f"🗑 #{r['id']} {msg.vnd(r['amount'])}", f"a:vd:{r['id']}") for r in rows]
        self._show(chat_id, message_id, msg.admin_capital(rows, self.repo.capital_total(supplier), label(supplier)), keyboard(
            *[delete[i:i + 2] for i in range(0, len(delete), 2)],
            [button("➕ Ghi nạp vốn", f"spl:{supplier}:capn"), button("🏦 Mọi nguồn", "avl")],
            [button(f"⬅️ {label(supplier)}", f"spl:{supplier}")],
        ))

    def show_expenses(self, chat_id: int, message_id: int | None) -> None:
        rows = self.repo.recent_expenses()
        delete = [button(f"🗑 #{r['id']} −{msg.vnd(r['amount'])}", f"a:xd:{r['id']}") for r in rows]
        self._show(chat_id, message_id, msg.admin_expenses(rows), keyboard(
            *[delete[i:i + 2] for i in range(0, len(delete), 2)],
            [button("➖ Ghi khoản chi", "axn"), button("💵 Dòng tiền", "acf")],
        ))

    def _upstream_balance(self, supplier: str = FATCAT) -> int | None:
        known = self.fulfiller.client if supplier == FATCAT else supplier in self.fulfiller.extras
        return self.repo.upstream_funds(supplier) if known else None

    def show_admin_product(self, chat_id: int, message_id: int | None, product_id: int) -> None:
        product = self.repo.get_product(product_id)
        if product is None:
            self._show(chat_id, message_id, "Không tìm thấy sản phẩm.", keyboard([button("⬅️ Quay lại", "agp")]))
            return
        pid = product.id
        toggle = "⏸ Ẩn khỏi shop" if product.active else "▶️ Mở bán"
        # Hàng FatCat: giá, tên, kho đi theo FatCat nên không có nút sửa / nhập kho.
        contact = [button("🛒 Chuyển sang bán tự động" if product.contact_only else "🤝 Chuyển sang shop làm trực tiếp",
                          f"a:ct:{pid}")]
        extra = product.upstream_id is not None and product.supplier != FATCAT
        local_rows = [
            [button("💲 Tăng giá món này", f"a:mkh:{pid}")],
            [button("✏️ Sửa tên", f"a:en:{pid}"), button("📝 Sửa mô tả", f"a:ed:{pid}")] if extra else [],
        ] if product.upstream_id is not None else [
            [button("🏷 Giá gốc", f"a:cg:{pid}")] if product.contact_only else [button("➕ Nhập kho", f"a:st:{pid}")],
            contact,
            [button("💰 Đổi giá", f"a:pr:{pid}")],
            [button("✏️ Sửa tên", f"a:en:{pid}"), button("📝 Sửa mô tả", f"a:ed:{pid}")],
            [button("💬 Sửa lời dặn khách", f"a:ew:{pid}")] if product.contact_only else [],
            [button("💳 Đổi sang: khách trả trước" if product.pay_later else "🕓 Đổi sang: làm trước, trả sau",
                    f"a:pl:{pid}")] if product.contact_only else [],
        ]
        base = rule = None
        if product.upstream_id is not None and product.cost is not None:
            base = None if extra else retail_price(product.cost, self.fulfiller.discount_bps)
            own = self.fulfiller.own_markup(product.upstream_id)
            rule = f"🔒 {msg.markup_label(own)} (giá riêng)" if own else msg.markup_label(
                self.fulfiller.global_markup(product.supplier), product.supplier)
            rule += msg.fee_note(pricing.fee_on(product.cost if base is None else base, self.fulfiller.fee()))
        fill_row = []
        if product.fill_for is not None:
            fill_row = [button(f"🔁 Đang là nguồn dự phòng của món #{product.fill_for}", f"a:fl:{product.fill_for}")]
        elif product.upstream_id is not None:
            count = len(self.repo.fill_sources(pid)) - 1
            fill_row = [button(f"🔁 Nguồn dự phòng ({count})", f"a:fl:{pid}")]
        kept, oldest = self.repo.reserve_info(pid) if product.upstream_id is not None else (0, None)
        reserve_row = [button("➕ Nhập dự trữ", f"a:st:{pid}"),
                       *([button(f"🗑 Gỡ dự trữ ({kept})", f"a:sx:{pid}")] if kept else [])] if product.upstream_id is not None else []
        self._show(chat_id, message_id, msg.admin_product(
            product, base, rule or "", "" if product.active else self.repo.hidden_why().get(pid, ""))
            + msg.reserve_line(kept, oldest), keyboard(
            *local_rows,
            reserve_row,
            fill_row,
            [button("🤝 Giá CTV", f"a:cp:{pid}"),
             *([button("🔥 Khuyến mãi", f"a:km:{pid}")] if product.fill_for is None else [])],
            [button("🎁 Giá riêng cho khách", f"a:gr:{product.fill_for or pid}")],
            [button(toggle, f"a:tg:{pid}"), button("📢 Đăng kênh", f"a:an:{pid}")],
            [button("⬅️ Shop tự bán" if product.upstream_id is None else f"⬅️ Món {label(product.supplier)}",
                    f"spl:{'shop' if product.upstream_id is None else product.supplier}:l:"
                    + next(k for k, v in self._group_products([product]).items() if v) + ":0"),
             *([button("🛒 Thẻ bán", f"p:{pid}")] if product.on_sale and product.fill_for is None else [])],
        ))

    def show_admin_keys(self, chat_id: int, message_id: int | None) -> None:
        keys = self.repo.list_keys()
        rows = [[button(msg.admin_key_button(k, len(self.repo.blocked_products(k.id))), f"a:k:{k.id}")] for k in keys]
        rows += [[button("➕ Cấp khóa mới", "akn")], [button("⬅️ Cài đặt", "aset")]]
        url = msg.esc(self.settings.api_public_url) or "(chưa cài STORE_API_PUBLIC_URL)"
        self._show(chat_id, message_id, f"🔑 <b>Khóa API đại lý</b> ({len(keys)})\nĐịa chỉ API: {url}", keyboard(*rows))

    def show_admin_key(self, chat_id: int, message_id: int | None, key_id: int) -> None:
        key = self.repo.get_key(key_id)
        if key is None or not key.active:
            self.show_admin_keys(chat_id, message_id)
            return
        self._show(chat_id, message_id, msg.admin_key(key, len(self.repo.blocked_products(key_id))), keyboard(
            [button("📦 Sản phẩm được bán", f"a:kb:{key_id}")],
            [button("% Đổi mức giảm", f"a:kd:{key_id}"), button("🔄 Cấp lại khóa", f"a:kn:{key_id}")],
            [button("🗑 Thu hồi khóa", f"a:kr:{key_id}")],
            [button("⬅️ Khóa API", "ak")],
        ))

    def show_admin_key_blocks(self, chat_id: int, message_id: int | None, key_id: int) -> None:
        key = self.repo.get_key(key_id)
        if key is None:
            self.show_admin_keys(chat_id, message_id)
            return
        blocked = self.repo.blocked_products(key_id)
        rows = [[button(("🚫 " if p.id in blocked else "✅ ") + p.name, f"a:kt:{key_id}:{p.id}")]
                for p in self.repo.list_products(include_inactive=True)]
        rows.append([button("⬅️ Quay lại", f"a:k:{key_id}")])
        self._show(chat_id, message_id, msg.admin_key_blocks(key), keyboard(*rows))

    def show_admin_topups(self, chat_id: int, message_id: int | None) -> None:
        topups = self.repo.pending_topups()
        if not topups:
            self._show(chat_id, message_id, "💳 Không có yêu cầu nạp nào đang chờ.", keyboard([button("⬅️ Khách", "agc")]))
            return
        rows = [[button("✅ " + msg.admin_topup_button(t), f"a:tc:{t.id}"), button("❌", f"a:tx:{t.id}")] for t in topups]
        rows.append([button("⬅️ Quay lại", "adm")])
        self._show(chat_id, message_id, "💳 <b>Nạp chờ duyệt</b>\n\n✅ cộng tiền · ❌ huỷ. Chỉ bấm khi đã thấy tiền vào.",
                   keyboard(*rows))

    def restock_dm_enabled(self) -> bool:
        return self.repo.get_state("restock_dm") != "0"

    def announce_restock(self, product_id: int, added: int) -> bool:
        """Hàng mới về: đăng kênh + nhắn từng khách trong bot (như FatCat). Trả True nếu đăng kênh được."""
        return self.announce_restocks([(product_id, added)])

    def announce_restocks(self, items: list[tuple[int, int]]) -> bool:
        """Như trên cho nhiều món một lúc: kênh một bài, mỗi khách một tin."""
        if len(items) == 1:
            posted = self.announce(*items[0])
        else:
            products = [p for p in (self.repo.get_product(i) for i, _ in items) if p is not None]
            posted = bool(self.settings.channel_id) and self.tg.send_message(
                self.settings.channel_id, msg.bulk_restock_announcement(products), {"inline_keyboard": [[
                    {"text": "🛒 Mua ngay", "url": f"https://t.me/{self.bot_username}?start=kenh"}]]}) is not None
        if self.restock_dm_enabled():
            with self._restock_lock:
                self._restock_waiting.update(items)
            self.broadcast_executor.submit(self.broadcast_waiting_restocks)
        return posted

    def broadcast_waiting_restocks(self) -> None:
        """Lấy hết món đang chờ báo, kể cả món về thêm trong lúc đợt trước còn đang gửi, nhắn mỗi khách một tin."""
        with self._restock_lock:
            waiting, self._restock_waiting = self._restock_waiting, {}
        products = [p for p in map(self.repo.get_product, waiting) if p is not None and p.on_sale]
        if len(products) == 1:
            self.broadcast_restock(products[0].id, waiting[products[0].id])
        elif products:
            self._broadcast(msg.bulk_restock_announcement(products), button("🛒 Xem sản phẩm", "shop"), "hàng mới",
                            f"{len(products)} món")

    def broadcast_restock(self, product_id: int, added: int) -> None:
        product = self.repo.get_product(product_id)
        if product is None or not product.on_sale:
            return
        self._broadcast(msg.restock_announcement(product, added), button("🛒 Mua ngay", f"p:{product.id}"), "hàng mới", product.name,
                        self._told.get(product.id, set()))

    def _broadcast(self, text: str, buy: dict, what: str, name: str, skip: Iterable[int] = ()) -> None:
        markup = keyboard([buy], [button("🔕 Tắt báo hàng mới", "noff")])
        sent = blocked = 0
        with self._broadcast_lock:
            for user_id in self.repo.broadcast_targets():
                if user_id in skip:
                    continue
                status, wait = "retry", 0
                for _ in range(3):
                    status, wait = self.tg.send_broadcast(user_id, text, markup)
                    if status != "retry":
                        break
                    time.sleep(min(wait, 60))
                if status == "ok":
                    sent += 1
                elif status == "blocked":
                    self.repo.mark_blocked(user_id)
                    blocked += 1
                time.sleep(BROADCAST_DELAY_SEC)
        logger.info("[Store] báo %s «%s»: %s khách, %s đã chặn bot", what, name, sent, blocked)
        self.notify_admins(msg.admin_broadcast_done(name, sent, blocked, what), quiet=True)

    def _channel_url(self) -> str | None:
        raw = (self.settings.channel_id or "").strip()
        if raw.startswith("@"):
            return "https://t.me/" + raw[1:]
        if raw.startswith("https://t.me/"):
            return raw
        if raw.startswith("t.me/"):
            return "https://" + raw
        return None

    def _stage_notice(self, chat_id: int, user: User, text: str) -> None:
        body = text.strip()
        if not body:
            self.tg.send_message(chat_id, "Nội dung trống. Gõ lại, hoặc /huy để thôi.")
            return
        if len(body) > msg.NOTICE_MAX:
            self.tg.send_message(chat_id, f"Tối đa {msg.NOTICE_MAX} ký tự. Gõ lại ngắn hơn.")
            return
        self._clear_await(user.user_id)
        self.repo.set_state(f"notice_draft:{user.user_id}", body)
        self.tg.send_message(
            chat_id,
            msg.admin_notice_confirm(body, self._channel_url(), len(self.repo.broadcast_targets())),
            keyboard([button("✅ Gửi", "a:ns"), button("❌ Huỷ", "a:nx")]),
        )

    def broadcast_notice(self, text: str) -> None:
        html = msg.admin_notice(text, self._channel_url())
        sent = blocked = 0
        with self._broadcast_lock:
            for user_id in self.repo.broadcast_targets():
                status, wait = "retry", 0
                for _ in range(3):
                    status, wait = self.tg.send_broadcast(user_id, html, preview=True)
                    if status != "retry":
                        break
                    time.sleep(min(wait, 60))
                if status == "ok":
                    sent += 1
                elif status == "blocked":
                    self.repo.mark_blocked(user_id)
                    blocked += 1
                time.sleep(BROADCAST_DELAY_SEC)
        logger.info("[Store] thông báo: %s khách, %s đã chặn bot", sent, blocked)
        self.notify_admins(msg.admin_notice_done(sent, blocked), quiet=True)

    def announce(self, product_id: int, added: int) -> bool:
        product = self.repo.get_product(product_id)
        if not self.settings.channel_id or product is None:
            return False
        markup = {"inline_keyboard": [[{"text": "🛒 Mua ngay", "url": self._buy_url(product.id)}]]}
        return self.tg.send_message(self.settings.channel_id, msg.restock_announcement(product, added), markup) is not None

    def _stock_done_markup(self, product_id: int) -> dict:
        rows = [[button("✅ Xong, không đăng", f"a:sd:{product_id}:0")]]
        if self.settings.channel_id:
            rows.insert(0, [button("📢 Xong + đăng kênh", f"a:sd:{product_id}:1")])
        return keyboard(*rows)

    def _add_stock(self, chat_id: int, user: User, pending: dict, lines: list[str]) -> None:
        added, dup, _ = self.repo.add_stock(pending["pid"], lines)
        session_added = pending.get("added", 0) + added
        self._set_await(user.user_id, "stock", pid=pending["pid"], added=session_added)
        product = self.repo.get_product(pending["pid"])
        self.tg.send_message(chat_id, msg.stock_progress(product, added, dup, session_added),
                             self._stock_done_markup(pending["pid"]))

    def _stock_from_document(self, chat_id: int, user: User, pending: dict, document: dict) -> None:
        name = (document.get("file_name") or "").lower()
        if not (name.endswith(".txt") or document.get("mime_type") == "text/plain"):
            self.tg.send_message(chat_id, "Chỉ nhận file .txt, mỗi dòng một món.")
            return
        data = self.tg.download_file(document["file_id"])
        if data is None:
            self.tg.send_message(chat_id, "Không tải được file (tối đa 2 MB).")
            return
        self._add_stock(chat_id, user, pending, data.decode("utf-8-sig", errors="replace").splitlines())

    def _on_admin_input(self, chat_id: int, user: User, pending: dict, text: str) -> None:
        kind = pending["kind"]
        by = f"admin:{user.user_id}"
        try:
            if kind == "findorder":
                self.find_order(chat_id, user, text)
                return
            if kind == "forcust":
                self.save_for_customer(chat_id, user, pending["oid"], text)
                return
            if kind == "find":
                self.find_product(chat_id, user, text)
                return
            if kind == "stock":
                self._add_stock(chat_id, user, pending, text.splitlines())
                return
            if kind == "supply":
                self._supply_goods(chat_id, user, pending, text)
                return
            if kind == "notice":
                self._stage_notice(chat_id, user, text)
                return
            if kind == "hours":
                window = hours.parse_window(text)
                if window is None:
                    self.tg.send_message(chat_id, msg.ASK_HOURS)
                    return
                self.repo.set_state("closed_hours", window.code)
                self._clear_await(user.user_id)
                self.show_hours(chat_id, None)
                return
            if kind == "new_product":
                name, price_raw, desc = (text.split("|") + ["", ""])[:3]
                price = msg.parse_amount(price_raw)
                if not name.strip() or price is None:
                    self.tg.send_message(chat_id, msg.ASK_NEW_PRODUCT)
                    return
                product_id = self.repo.add_product(name, price, desc)
                self._clear_await(user.user_id)
                self.show_admin_product(chat_id, None, product_id)
            elif kind == "price":
                price = msg.parse_amount(text)
                if price is None:
                    self.tg.send_message(chat_id, msg.ASK_PRICE)
                    return
                self.repo.update_product(pending["pid"], price=price)
                self._clear_await(user.user_id)
                self.show_admin_product(chat_id, None, pending["pid"])
            elif kind == "sell_price":
                rows = self.fulfiller.preview(None, pending["target"])
                markup = self._markup_for_price(rows[0], msg.parse_amount(text)) if rows else None
                if markup is None:
                    self.tg.send_message(chat_id, f"Chưa nhận giá này. {msg.sell_price_floor(rows[0])}" if rows else MARKUP_GONE)
                    return
                self._clear_await(user.user_id)
                self.show_markup_preview(chat_id, None, pending["target"], markup)
            elif kind == "bulk_promo":
                code = msg.parse_promo(text) if text.strip().endswith("%") else None
                if code is None:
                    self.tg.send_message(chat_id, "Chưa hiểu mức giảm.\n\n" + msg.ask_bulk_promo(self._promo_scope(pending["scope"])))
                    return
                self._clear_await(user.user_id)
                self._on_bulk_promo(chat_id, None, user, ["t", pending["scope"], code])
            elif kind == "new_coupon":
                found = msg.parse_coupon(text)
                if found is None or self.repo.coupon(found[0]):
                    self.tg.send_message(chat_id, msg.COUPON_TAKEN if found else "Chưa đúng mẫu.\n\n" + msg.ASK_NEW_COUPON)
                    return
                self._clear_await(user.user_id)
                code, level, uses, days = found
                at_cost = [p for p in self.repo.list_products()
                           if msg.ctv_floor(p) and coupon_price(p, 1, level) <= msg.ctv_floor(p)]
                self._show(chat_id, None, msg.admin_coupon_confirm(code, level, uses, days, at_cost), keyboard(
                    [button("🎯 Chỉ dùng cho một món", f"cpn:o:{code}:{level}:{uses}:{days}")],
                    [button("✅ Tạo mã cho mọi món", f"cpn:ok:{code}:{level}:{uses}:{days}")], [button("⬅️ Mã giảm giá", "cpn")]))
            elif kind == "coupon_item":
                found = [p for p in msg.find_products(self.repo.list_products(), text)]
                self._show(chat_id, None, f"Tìm thấy {len(found)} món đang bán. Bấm món, hoặc gõ tên khác." if found else
                           "Không có món đang bán nào khớp. Gõ tên khác, hoặc /huy để thôi.", keyboard(
                    *[[button(msg.found_product_button(p), f"cpn:p:{pending['tail']}:{p.id}")] for p in found[:msg.FIND_MAX]],
                    [button("⬅️ Mã giảm giá", "cpn")]))
            elif kind == "own_item":
                found = msg.find_products(self.repo.list_products(), text)
                self._show(chat_id, None, f"Tìm thấy {len(found)} món đang bán. Bấm món, hoặc gõ tên khác." if found else
                           "Không có món đang bán nào khớp. Gõ tên khác, hoặc /huy để thôi.", keyboard(
                    *[[button(msg.found_product_button(p), f"a:gr:{p.id}")] for p in found[:msg.FIND_MAX]],
                    [button("⬅️ Giá riêng", "a:gr:0")]))
            elif kind == "own_who":
                target = self.repo.find_user(text)
                if target is None:
                    self.tg.send_message(chat_id, msg.error_text(StoreError("user_not_found")))
                    return
                self._on_own_price(chat_id, None, user, "grw", pending["pid"], [target.user_id])
            elif kind == "own_price":
                product, target = self.repo.get_product(pending["pid"]), self.repo.get_user(pending["uid"])
                if product is None or target is None:
                    self.tg.send_message(chat_id, "Không tìm thấy sản phẩm hoặc khách.")
                    return
                price, sources = msg.parse_amount(text), self.repo.fill_sources(product.id)
                error = msg.own_price_error(product, price, sources)
                if error:
                    self.tg.send_message(chat_id, error)
                    return
                self._clear_await(user.user_id)
                tail = f"{product.id}:{target.user_id}:{price}"
                self._show(chat_id, None, msg.admin_own_confirm(product, target, price, sources), keyboard(
                    [button("✅ Cho 1 đơn", f"a:grs:{tail}:1"), button("✅ Đến khi tắt", f"a:grs:{tail}:0")],
                    [button("⬅️ Quay lại", f"a:gr:{product.id}")]))
            elif kind == "promo":
                product = self.repo.get_product(pending["pid"])
                code = msg.parse_promo(text)
                error = "Không tìm thấy sản phẩm." if product is None else "Chưa hiểu mức giảm." if code is None else \
                    msg.promo_error(without_promo(product), self._promo_typed_price(product, code))
                if error:
                    self.tg.send_message(chat_id, error + (f"\n\n{msg.ask_promo(without_promo(product))}" if product else ""))
                    return
                self._clear_await(user.user_id)
                self._on_promo(chat_id, None, user, "kd", product.id, [code])
            elif kind == "fill_margin":
                value = None if text.strip().lower() in {"md", "mặc định", "mac dinh"} else msg.parse_amount(text)
                if value is None and text.strip().lower() not in {"md", "mặc định", "mac dinh"}:
                    self.tg.send_message(chat_id, msg.ASK_FILL_MARGIN)
                    return
                self.repo.set_fill_margin(pending["pid"], value)
                self._clear_await(user.user_id)
                self.show_fill(chat_id, None, pending["pid"])
            elif kind == "shop_cost":
                cost = msg.parse_amount(text)
                if cost is None:
                    self.tg.send_message(chat_id, msg.ASK_SHOP_COST)
                    return
                self.repo.update_product(pending["pid"], shop_cost=cost)
                self._clear_await(user.user_id)
                self.show_admin_product(chat_id, None, pending["pid"])
            elif kind == "edit_text":
                pid, field = pending["pid"], pending["field"]
                product = self.repo.get_product(pid)
                if product is None:
                    self._clear_await(user.user_id)
                    self.tg.send_message(chat_id, "Không tìm thấy sản phẩm.")
                    return
                value, error = msg.apply_edit(msg.edit_value(product, field), text, field)
                if error:
                    self.tg.send_message(chat_id, error)
                    return
                product = self.repo.update_product(pid, **{field: value})
                self._clear_await(user.user_id)
                logger.info("[Store] %s sửa %s món #%s", by, field, pid)
                self.tg.send_message(chat_id, msg.edit_text_done(product, field), keyboard(
                    [button("✏️ Sửa tiếp", f"a:{next(k for k, v in EDIT_FIELDS.items() if v == field)}:{pid}"),
                     button("⬅️ Về món này", f"a:p:{pid}")]))
            elif kind == "markup":
                markup = pricing.parse(text, msg.parse_amount)
                if markup is None:
                    self.tg.send_message(chat_id, "Không hiểu mức tăng (tối đa +200% hoặc +5.000.000đ).\n\n" +
                                         msg.ask_markup(self._markup_supplier(pending["target"]) or FATCAT))
                    return
                self._clear_await(user.user_id)
                self.show_markup_preview(chat_id, None, pending["target"], markup)
            elif kind == "grant":
                target = self.repo.find_user(text)
                if target is None:
                    self.tg.send_message(chat_id, msg.error_text(StoreError("user_not_found")))
                    return
                raw, key = self.repo.issue_key(target.user_id, self.settings.reseller_discount_bps)
                self._clear_await(user.user_id)
                self.tg.send_message(chat_id, msg.key_granted(key, raw, self.settings.api_public_url),
                                     keyboard([button("📦 Sản phẩm được bán", f"a:kb:{key.id}")],
                                              [button("⬅️ Khóa API", "ak")]))
            elif kind == "ctv_who":
                target = self.repo.find_user(text)
                if target is None:
                    self.tg.send_message(chat_id, msg.error_text(StoreError("user_not_found")))
                    return
                self._clear_await(user.user_id)
                self.show_ctv(chat_id, None, target)
            elif kind == "ctv_tier":
                tier = msg.parse_tier(text)
                if tier is None:
                    self.tg.send_message(chat_id, "Chưa đúng mẫu.\n\n" + msg.ASK_CTV_TIER)
                    return
                tiers = sorted([t for t in self.repo.ctv_tiers() if t[0] != tier[0]] + [tier])
                if len(tiers) > msg.CTV_MAX_TIERS or any(a[1] >= b[1] for a, b in zip(tiers, tiers[1:])):
                    self.tg.send_message(chat_id, msg.CTV_TIER_ORDER)
                    return
                self.repo.set_ctv_tiers(tiers)
                logger.info("[Store] %s đặt mốc CTV %s", by, tiers)
                self._clear_await(user.user_id)
                self.show_ctv_tiers(chat_id, None)
            elif kind == "ctv_price":
                product = self.repo.get_product(pending["pid"])
                product = without_promo(product) if product else None
                code = msg.parse_ctv_rule(text, product) if product else None
                if product is None or code is None:
                    self.tg.send_message(chat_id, "Chưa nhận: gõ sai mẫu, cao hơn giá lẻ hoặc thấp hơn giá vốn.\n\n"
                                         + msg.ask_ctv_price(product) if product else "Không tìm thấy sản phẩm.")
                    return
                self._clear_await(user.user_id)
                product = self.repo.set_ctv_rule(product.id, code)
                logger.info("[Store] %s đặt giá CTV món %s: %s", by, product.id, code)
                self.show_ctv_product(chat_id, None, product)
            elif kind == "ctv_level":
                bps = msg.parse_percent(text)
                if bps is None:
                    self.tg.send_message(chat_id, "Không hiểu mức giảm. " + msg.CTV_ASK_LEVEL)
                    return
                self._clear_await(user.user_id)
                self.tg.send_message(chat_id, self.set_ctv(chat_id, None, pending["uid"], bps, by))
            elif kind == "discount":
                value = text.replace(",", ".").rstrip("%").strip()
                try:
                    bps = round(float(value) * 100)
                except ValueError:
                    bps = -1
                if not 0 <= bps <= 5_000:
                    self.tg.send_message(chat_id, "Mức giảm từ 0 đến 50%. " + msg.ASK_DISCOUNT)
                    return
                self.repo.set_discount(pending["kid"], bps)
                self._clear_await(user.user_id)
                self.show_admin_key(chat_id, None, pending["kid"])
            elif kind == "capital":
                supplier = pending.get("supplier", FATCAT)
                parsed = msg.parse_capital(text)
                if parsed is None:
                    self.tg.send_message(chat_id, "Chưa đúng mẫu.\n\n" + msg.ask_capital(label(supplier)))
                    return
                amount, note = parsed
                capital_id = self.repo.add_capital(amount, note, by, supplier)
                self._clear_await(user.user_id)
                self.tg.send_message(chat_id, f"✅ Đã ghi #{capital_id}: {'nạp' if amount > 0 else 'rút'} "
                                              f"{msg.vnd(abs(amount))} ví {label(supplier)}.")
                self.show_capital(chat_id, None, supplier)
            elif kind == "expense":
                parsed = msg.parse_expense(text)
                if parsed is None:
                    self.tg.send_message(chat_id, "Chưa đúng mẫu.\n\n" + msg.ASK_EXPENSE)
                    return
                amount, note, order_id = parsed
                order_id = order_id or self.repo.order_id_in(note)
                expense_id = self.repo.add_expense(amount, note, by, order_id)
                self._clear_await(user.user_id)
                self.tg.send_message(chat_id, f"✅ Đã ghi khoản chi #{expense_id}: −{msg.vnd(amount)} · {msg.esc(note)}")
                self.show_cashflow(chat_id, None, "0")
            elif kind == "adjust":
                ref, amount_raw, note = (text.split(maxsplit=2) + ["", ""])[:3]
                sign = -1 if amount_raw.startswith("-") else 1
                amount = msg.parse_amount(amount_raw.lstrip("+-"))
                target = self.repo.find_user(ref)
                if target is None or not amount:
                    self.tg.send_message(chat_id, msg.ASK_ADJUST if target else msg.error_text(StoreError("user_not_found")))
                    return
                balance = self.repo.adjust_balance(target.user_id, sign * amount, note, by)
                self._clear_await(user.user_id)
                self.tg.send_message(target.user_id, msg.balance_adjusted(sign * amount, balance, note))
                self.tg.send_message(chat_id, f"✅ {msg.esc(target.label)}: {'+' if sign > 0 else '-'}{msg.vnd(amount)}. "
                                              f"Số dư: {msg.vnd(balance)}", keyboard([button("⬅️ Khách", "agc")]))
        except StoreError as exc:
            self.tg.send_message(chat_id, "❌ " + msg.error_text(exc))


# ---------- chạy ----------

def _acquire_lock(path: str):
    handle = open(path, "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def run_background(bot: StoreBot, stop: threading.Event) -> None:
    """Luồng nền: gọi lại đơn FatCat đang chờ mỗi 10 giây, đồng bộ sản phẩm mỗi sync_seconds, dọn state mỗi giờ."""
    next_sync = 0.0
    next_cleanup = time.monotonic() + 60
    while not stop.is_set():
        if time.monotonic() >= next_cleanup:
            next_cleanup = time.monotonic() + CLEANUP_EVERY_SEC
            try:
                removed = bot.repo.cleanup_state(time.time())
                if removed:
                    logger.info("[Store] dọn %s khoá state cũ", removed)
            except Exception:
                logger.exception("[Store] dọn state lỗi")
        try:
            expired = bot.repo.expire_topups(TOPUP_EXPIRE_SEC if bot.sepay_auto() else TOPUP_MANUAL_EXPIRE_SEC)
            for topup_id in expired:
                bot.on_topup_expired(bot.repo.get_topup(topup_id))
            if expired:
                logger.info("[Store] huỷ %s mã nạp quá hạn", len(expired))
        except Exception:
            logger.exception("[Store] huỷ mã nạp quá hạn lỗi")
        try:
            bot.finish_lost_topups()
        except Exception:
            logger.exception("[Store] làm nốt mã nạp bị dừng giữa chừng lỗi")
        try:
            bot.check_reopen()
        except Exception:
            logger.exception("[Store] báo khách shop mở lại lỗi")
        try:
            bot.check_ctv_levels()
        except Exception:
            logger.exception("[Store] tự nâng mức CTV lỗi")
        try:
            web_batch.deliver(bot)
        except Exception:
            logger.exception("[Store] gửi lô duyệt từ web lỗi")
        try:
            bot.report_upsell()
        except Exception:
            logger.exception("[Store] báo cáo mời món lỗi")
        try:
            bot.check_promos()
        except Exception:
            logger.exception("[Store] dọn khuyến mãi hết giờ lỗi")
        try:
            bot.check_reserve()
        except Exception:
            logger.exception("[Store] nhập hàng dự trữ lỗi")
        try:
            bot.stars.recover()
        except Exception:
            logger.exception("[Stars] recovery failed; durable state retained")
        if bot.fulfiller.active:
            try:
                bot.retry_pending()
            except Exception:
                logger.exception("[Store] gọi lại đơn nguồn lỗi")
        if time.monotonic() >= next_sync:
            if bot.fulfiller.client is not None:
                try:
                    count, balance = bot.sync_upstream()
                    logger.info("[Store] đồng bộ FatCat: %s món, ví %s", count, balance)
                except UpstreamError as exc:
                    logger.warning("[Store] đồng bộ FatCat lỗi: %s", exc)
                except Exception:
                    logger.exception("[Store] đồng bộ FatCat lỗi")
            try:
                bot.sync_extras()
            except Exception:
                logger.exception("[Store] đồng bộ nguồn thêm lỗi")
            next_sync = time.monotonic() + bot.settings.sync_seconds
        stop.wait(RETRY_EVERY_SEC)


# A payment update that keeps failing is parked after this many tries so it cannot block every other customer.
FINANCIAL_UPDATE_MAX_ATTEMPTS = 5


def park_failed_update(bot: StoreBot, repo: StoreRepository, update: dict) -> None:
    """Save the raw update for manual handling and tell the admins. Never raises."""
    update_id = update.get("update_id")
    try:
        repo.set_state(f"dead_update:{update_id}", json.dumps(update, ensure_ascii=False))
    except Exception:
        logger.exception("[Store] không lưu được update %s vào dead_update", update_id)
    message = update.get("message") or {}
    sender = (message.get("from") or (update.get("pre_checkout_query") or {}).get("from") or {}).get("id")
    try:
        bot.notify_admins(
            "⚠️ Update thanh toán <b>{}</b> (khách <code>{}</code>) lỗi {} lần liền — đã bỏ qua để bot chạy tiếp.\n"
            "Bản gốc lưu ở state <code>dead_update:{}</code>, cần xử lý tay.".format(
                update_id, sender, FINANCIAL_UPDATE_MAX_ATTEMPTS, update_id)
        )
    except Exception:
        logger.exception("[Store] không báo được admin về update %s", update_id)


def run_forever(bot: StoreBot, repo: StoreRepository, telegram: TelegramApi) -> None:
    offset = int(repo.get_state("tg_offset") or 0)
    failures: dict[int, int] = {}
    while True:
        try:
            updates = telegram.get_updates(offset)
        except (requests.RequestException, ValueError) as exc:
            logger.warning("[Store] getUpdates lỗi: %s", type(exc).__name__)
            time.sleep(5)
            continue
        for update in updates:
            next_offset = max(offset, int(update.get("update_id", 0)) + 1)
            try:
                bot.handle_update(update)
            except Exception:
                # Mua hàng là một giao dịch DB: lỗi giữa chừng không mất tiền; khách xem lại ở 🧾 Đơn hàng.
                logger.exception("[Store] xử lý update %s lỗi", update.get("update_id"))
                if financial_update(update):
                    update_id = int(update.get("update_id", 0))
                    failures[update_id] = failures.get(update_id, 0) + 1
                    if failures[update_id] < FINANCIAL_UPDATE_MAX_ATTEMPTS:
                        # Do not acknowledge this or higher updates until financial persistence succeeds.
                        time.sleep(1)
                        break
                    logger.error("[Store] update thanh toán %s lỗi %s lần — chuyển dead_update",
                                 update_id, failures[update_id])
                    park_failed_update(bot, repo, update)
                    failures.pop(update_id, None)
            repo.set_state("tg_offset", str(next_offset))
            offset = next_offset


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [Store] %(levelname)s %(message)s")
    try:
        settings = load_settings(dotenv_path=default_dotenv())
    except ConfigError as exc:
        logger.error("%s", exc)
        raise SystemExit(2) from exc
    lock = _acquire_lock(LOCK_PATH)
    if lock is None:
        logger.error("đã có một store bot khác đang chạy")
        raise SystemExit(3)

    repo = StoreRepository(settings.db_path)
    repo.migrate()
    telegram = TelegramApi(settings.bot_token)
    me = telegram.get_me()
    if not me or not me.get("username"):
        logger.error("không gọi được getMe: kiểm tra STORE_BOT_TOKEN và mạng")
        raise SystemExit(1)
    telegram.set_my_commands(msg.BOT_COMMANDS)
    for admin_id in settings.admin_ids:
        telegram.set_my_commands(msg.ADMIN_COMMANDS, {"type": "chat", "chat_id": admin_id})
    client = FatCatClient(settings.fatcat_api_url, settings.fatcat_api_key) if settings.fatcat_api_key else None
    bot = StoreBot(settings, repo, telegram, me["username"],
                   fulfiller=Fulfiller(repo, client, settings.fatcat_discount_bps, extra_suppliers(settings)))
    bot.stars.ledger.recover_interrupted()
    bot.chat_ai_enabled = True  # Xingchi primary + 9Router fallback (pipeline)
    threading.Thread(target=run_background, args=(bot, threading.Event()), name="store-bg", daemon=True).start()
    logger.info("store bot @%s sẵn sàng (nguồn FatCat: %s, chat_ai: bật)", me["username"],
                "bật" if client else "tắt")
    run_forever(bot, repo, telegram)

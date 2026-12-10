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
from concurrent.futures import Executor, ThreadPoolExecutor
from datetime import datetime, timezone

import requests

from cashback_bot import vietqr
from store_bot import cashbot_invite, chat_ai, hours
from store_bot import messages as msg
from store_bot import pricing, web_batch
from store_bot.config import ConfigError, Settings, default_dotenv, load_settings
from store_bot.db import ICT, Order, Product, StoreError, StoreRepository, Topup, User
from store_bot.pricing import Markup
from store_bot.fulfill import Fulfiller
from store_bot.telegram_api import TelegramApi
from store_bot.stars import StarsCheckout, financial_update
from store_bot.upstream import BuyResult, FatCatClient, UpstreamError, retail_price

logger = logging.getLogger("store_bot")
LOCK_PATH = "/tmp/store_bot.lock"
QUICK_QUANTITIES = (1, 2, 3, 5, 10)
QUICK_TOPUPS = (50_000, 100_000, 200_000, 500_000, 1_000_000)
RETRY_EVERY_SEC = 10  # FatCat khuyên gọi lại cùng request_id sau khoảng 10 giây
RETRY_AFTER_SEC = 40  # đơn mới để luồng mua xử lý trước, quá mốc này luồng nền mới gọi lại
STUCK_ALERT_SEC = 15 * 60
ANNOUNCE_GAP_SEC = 20 * 60  # một món không đăng kênh dày hơn mức này
BROADCAST_DELAY_SEC = 0.05  # ~20 tin/giây, dưới giới hạn 30 tin/giây của Telegram
MARKUP_DAYS = 30  # xem trước dòng tăng giá theo số món bán trong 30 ngày qua
CALLBACK_GAP_SEC = 24 * 3600  # /supportadmin: mỗi khách 1 lần/ngày
WAITING_FUNDS_CHECK_SEC = 30  # có đơn chờ ví: đọc số dư FatCat mỗi 30 giây (GET, không trừ tiền)
TOPUP_REUSE_SEC = msg.TOPUP_VALID_MIN * 60  # bấm QR lại cùng món / cùng số tiền khi mã còn hạn → dùng lại mã cũ
TOPUP_EXPIRE_SEC = msg.TOPUP_VALID_MIN * 60  # mã nạp tự huỷ sau 5 phút (chủ bot chọn 13/11: khách trả thường < 5 phút)
WAITING_REFUND_SEC = 6 * 3600  # đơn chờ ví quá 6 giờ (admin chưa nạp) → tự hoàn về ví khách
MAX_TOPUP_VND = 50_000_000
SEND_RETRY_SEC = 2
RETRY_BUDGET_SEC = 60  # mỗi vòng nền gọi lại FatCat tối đa ~60 giây (mỗi lượt có thể chờ 40 giây)
CLEANUP_EVERY_SEC = 3600


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def button(text: str, data: str, icon_id: str | None = None) -> dict:
    """icon_id: logo hãng (custom_emoji_id) hiện trước chữ trên nút."""
    result = {"text": text, "callback_data": data}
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
        [{"text": msg.MENU_PROFILE}, {"text": msg.MENU_ORDERS}],
        [{"text": msg.MENU_WALLET}, {"text": msg.MENU_SUPPORT}],
    ]
    if is_admin:
        rows.append([{"text": msg.MENU_ADMIN}])
    return {"keyboard": rows, "resize_keyboard": True, "input_field_placeholder": msg.MENU_PLACEHOLDER}


class StoreBot:
    def __init__(self, settings: Settings, repo: StoreRepository, telegram: TelegramApi, bot_username: str,
                 fulfiller: Fulfiller | None = None, executor: Executor | None = None):
        self.settings = settings
        self.repo = repo
        self.tg = telegram
        self.bot_username = bot_username
        self.fulfiller = fulfiller or Fulfiller(repo, None)
        # Gọi FatCat có thể mất tới 40 giây: chạy ở luồng riêng để vòng nhận tin không bị đứng.
        self.executor = executor or ThreadPoolExecutor(max_workers=4, thread_name_prefix="fulfill")
        # Nhắn «hàng mới về» cho từng khách chạy luồng RIÊNG: dùng chung 4 luồng lấy hàng thì vài đợt báo hàng
        # chiếm hết luồng, khách vừa trả tiền phải chờ báo xong mới được lấy hàng FatCat.
        self.broadcast_executor = executor or ThreadPoolExecutor(max_workers=1, thread_name_prefix="broadcast")
        # Nhiều món về cùng lúc thì gửi lần lượt, không chạy song song vượt giới hạn tốc độ Telegram.
        self._broadcast_lock = threading.Lock()
        self._funds_checked = 0.0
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
            product_total = topup.intent_unit_price * topup.intent_quantity
        html = (msg.admin_topup(topup, self.repo.get_user(topup.user_id), self.settings.sepay_webhook_key is not None,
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
                if is_new and re.fullmatch(r"[a-z0-9_]{1,32}", source):
                    self.repo.record_source(user.user_id, source)
                    announce(source)
                else:
                    announce()
                if product_id is not None:
                    # Opening a link only shows the product; purchase/QR still require customer actions.
                    if not self.repo.get_state(f"menu_sent:{user.user_id}"):
                        self.send_welcome(chat_id, user)
                    self.show_product(chat_id, None, user, product_id)
                else:
                    self.send_welcome(chat_id, user)
                    if is_new:  # PLAN-172 T1: khách mới vào thẳng danh sách món (trước: trang chủ «Số dư 0đ», 46/76 bỏ đi)
                        self.show_shop(chat_id, None)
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
            msg.MENU_SHOP: lambda: self.show_shop(chat_id, None),
            msg.MENU_PROFILE: lambda: self.show_account(chat_id, None, user),
            msg.MENU_ORDERS: lambda: self.show_orders(chat_id, None, user),
            msg.MENU_WALLET: lambda: self.show_wallet(chat_id, None, user),
            msg.MENU_SUPPORT: lambda: self.show_support(chat_id, None),
        }
        if self.is_admin(user.user_id):
            menu[msg.MENU_ADMIN] = lambda: self.show_admin(chat_id, None)
        menu_action = menu.get(text)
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
            if pending["kind"] == "icon" and self.is_admin(user.user_id) and not text.startswith("/"):
                self._set_icon(chat_id, user, pending, message)
                return
            if text and not text.startswith("/"):
                self._on_input(chat_id, user, pending, text)
                return
        if text and not text.startswith("/") and self._chat_ai_ready(user.user_id, text):
            self._chat_ai(chat_id, user, text)
            return
        self.show_home(chat_id, None, user)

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

    def _chat_ai(self, chat_id: int, user: User, text: str) -> None:
        """Gửi WORKING ngay; AI chạy luồng fulfill để vòng poll không đứng."""
        self.tg.send_message(chat_id, chat_ai.WORKING, keyboard([button("🛒 Mua sản phẩm", "shop"),
                                                                  button("🏠 Trang chủ", "home")]))
        self.executor.submit(self._chat_ai_deliver, chat_id, user, text)

    def _chat_ai_deliver(self, chat_id: int, user: User, text: str) -> None:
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
            self.tg.send_message(chat_id, answer, keyboard([button("🛒 Mua sản phẩm", "shop"),
                                                            button("🏠 Trang chủ", "home")]))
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
            if parts[0] == "a" or data in {"adm", "agf", "agp", "agc", "ap", "apn", "ak", "akn", "at", "aa", "as", "acf", "acf1", "acf7", "acf30", "acf0", "axn", "axl", "avn", "avl", "al", "async", "abt", "aic", "amk", "amp",
                                               "ahr", "ahc", "aho", "ahs", "ahx"}:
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
        self._clear_await(user.user_id)
        if data == "home":
            self.show_home(chat_id, message_id, user)
        elif data == "shop":
            self.show_shop(chat_id, message_id)
        elif parts[0] == "p":
            self.show_product(chat_id, message_id, user, int(parts[1]))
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
            return self.do_buy(chat_id, message_id, user, int(parts[1]), int(parts[2]), parts[3])
        elif data == "top":
            self.show_topup_menu(chat_id, message_id, user)
        elif data == "wal":
            self.show_wallet(chat_id, message_id, user)
        elif data == "sup":
            self.show_support(chat_id, message_id)
        elif data == "callme":
            self.request_callback(chat_id, user)
        elif data == "wake":
            if not self.shop_status().closed:
                self.show_shop(chat_id, message_id)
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
            self.pay_by_qr(chat_id, message_id, user, int(parts[1]), int(parts[2]))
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
        elif data == "acc":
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
        elif parts[0] == "o":
            order = self.repo.get_order(int(parts[1]), user.user_id)
            if order is None:
                return "Không tìm thấy đơn.", True
            if order.status == "pending" and order.waiting_funds:
                return "Đơn đang chờ shop nhập hàng, có hàng bot gửi ngay.", True
            if order.status == "pending":
                return "Đơn đang lấy hàng, có hàng bot gửi ngay.", True
            if not order.items:
                return f"Đơn #{order.id} không có hàng, đã hoàn {msg.vnd(order.refunded)}.", True
            self.send_items(chat_id, order)
        return None, False

    def show_home(self, chat_id: int, message_id: int | None, user: User) -> None:
        rows = [
            [button("🛒 Mua hàng", "shop")],
            [button("💰 Nạp tiền", "top"), button("👤 Tài khoản", "acc")],
            [button("🧾 Đơn hàng", "ord"), button("☎️ Hỗ trợ", "sup")],
        ]
        if self.is_admin(user.user_id):
            rows.append([button("⚙️ Quản lý shop", "adm")])
        self._show(chat_id, message_id, msg.home(self.settings.shop_name, user, self.closed_note()), keyboard(*rows))

    def send_welcome(self, chat_id: int, user: User) -> None:
        auto = self.settings.sepay_webhook_key is not None
        self.tg.send_message(chat_id, msg.welcome(self.settings.shop_name, auto), main_menu(self.is_admin(user.user_id)))
        self.repo.set_state(f"menu_sent:{user.user_id}", "1")

    def show_wallet(self, chat_id: int, message_id: int | None, user: User) -> None:
        self._show(chat_id, message_id, msg.wallet(user),
                   keyboard([button("➕ Nạp tiền", "top")], [button("⬅️ Quay lại", "home")]))

    def support_contacts(self) -> tuple[str, str]:
        telegram = self.settings.support_telegram
        if not telegram:
            admins = [self.repo.get_user(admin_id) for admin_id in sorted(self.settings.admin_ids)]
            telegram = next((f"@{a.username}" for a in admins if a and a.username), "")
        return telegram, self.settings.support_zalo

    def show_support(self, chat_id: int, message_id: int | None) -> None:
        self._show(chat_id, message_id, msg.support(*self.support_contacts()),
                   keyboard([button("🆘 Nhờ admin nhắn cho tôi", "callme")], [button("🏠 Menu chính", "home")]))

    def request_callback(self, chat_id: int, user: User) -> None:
        last = float(self.repo.get_state(f"callme:{user.user_id}") or 0)
        if time.time() - last < CALLBACK_GAP_SEC:
            self.tg.send_message(chat_id, msg.CALLBACK_ALREADY)
            return
        self.repo.set_state(f"callme:{user.user_id}", str(time.time()))
        self.notify_admins(msg.admin_callback_request(user))
        self.tg.send_message(chat_id, msg.CALLBACK_DONE)

    def show_shop(self, chat_id: int, message_id: int | None) -> None:
        products = self.repo.list_products()
        funds = self.repo.upstream_funds()
        rows = [[button((f"{p.name} · {self.settings.stars_price_xtr} Stars" if self.stars.offer_ready(p.id)
                         else f"{p.name} · Stars tạm đóng") if self.stars.selected(p.id)
                        else msg.product_button(p, self.restocking(p, funds)), f"p:{p.id}", msg.icon_id(p.name))]
                for p in products]
        closed = self.closed_note()
        if closed:
            rows.insert(0, [button(msg.WAKE_BUTTON, "wake")])
        rows.append([button("🏠 Trang chủ", "home")])
        self._show(chat_id, message_id, msg.shop_list(products, closed), keyboard(*rows))

    def show_product(self, chat_id: int, message_id: int | None, user: User, product_id: int) -> None:
        if self.stars.selected(product_id):
            product = self.repo.get_product(product_id)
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
        product = self.repo.get_product(product_id)
        if product is None or not product.on_sale:
            self._show(chat_id, message_id, "Sản phẩm này hiện không bán.", keyboard([button("🛒 Xem sản phẩm khác", "shop")]))
            return
        closed = self.closed_note()
        if closed:  # nghỉ: xem được món, không có nút số lượng / không chờ gõ số
            self._show(chat_id, message_id, msg.product_detail(product, user.balance, closed=closed),
                       keyboard([button(msg.WAKE_BUTTON, "wake")],
                                [button("⬅️ Sản phẩm", "shop"), button("💰 Nạp tiền", "top")]))
            return
        self.repo.mark_step(user.user_id, "product", f"{product.id}@{_now_iso()}")
        limit = self._max_quantity(product)
        quick = [button(str(q), f"q:{product.id}:{q}") for q in QUICK_QUANTITIES if q <= limit]
        rows = [quick]
        if limit > 1:
            rows.append([button("✍️ Số lượng khác", f"qx:{product.id}")])
        rows.append([button("⬅️ Sản phẩm", "shop"), button("💰 Nạp tiền", "top")])
        if limit >= 1:
            # Khách hay gõ thẳng số lượng thay vì bấm nút: nhận luôn. Gõ chữ khác thì về trang chủ như thường.
            self._set_await(user.user_id, "qty", pid=product.id, soft=True)
        self._show(chat_id, message_id, msg.product_detail(product, user.balance, self.restocking(product)),
                   keyboard(*rows))

    def show_confirm(self, chat_id: int, message_id: int | None, user: User, product_id: int, quantity: int) -> None:
        if self.stars.selected(product_id):
            self.show_product(chat_id, message_id, user, product_id)
            return
        product = self.repo.get_product(product_id)
        if product is None or not product.on_sale:
            self._show(chat_id, message_id, "Sản phẩm này hiện không bán.", keyboard([button("🛒 Sản phẩm", "shop")]))
            return
        if self.closed_note():
            self.show_product(chat_id, message_id, user, product_id)
            return
        limit = self._max_quantity(product)
        if not 1 <= quantity <= limit:
            self._show(chat_id, message_id, f"Mỗi lần mua được 1–{limit} món.",
                       keyboard([button("⬅️ Quay lại", f"p:{product.id}")]))
            return
        self.repo.mark_step(user.user_id, "confirm", f"{product.id}@{_now_iso()}")
        nonce = secrets.token_hex(4)
        missing = product.price * quantity - user.balance
        if missing <= 0:
            first = [button("✅ Xác nhận mua", f"bc:{product.id}:{quantity}:{nonce}")]
        elif self.settings.bank is not None:
            first = [button(f"📱 Thanh toán QR {msg.vnd(missing)}", f"bq:{product.id}:{quantity}")]
        else:
            first = [button("💰 Nạp tiền", "top")]
        self._show(chat_id, message_id, msg.confirm_buy(product, quantity, user.balance, self.restocking(product)),
                   keyboard(first, [button("⬅️ Quay lại", f"p:{product.id}")]))

    def pay_by_qr(self, chat_id: int, message_id: int | None, user: User, product_id: int, quantity: int) -> None:
        """Mua thẳng: tạo mã QR đúng số tiền còn thiếu cho đơn này; tiền được xác nhận thì bot tự mua."""
        if self.stars.selected(product_id):
            self.show_product(chat_id, message_id, user, product_id)
            return
        product = self.repo.get_product(product_id)
        if product and product.upstream_id is not None and self.stars.ledger.vendor_reserved():
            self._show(chat_id, message_id, msg.error_text(StoreError("vendor_reserved")))
            return
        if (product is None or not product.on_sale or self.closed_note()
                or not 1 <= quantity <= self._max_quantity(product)):
            self.show_product(chat_id, message_id, user, product_id)
            return
        missing = product.price * quantity - user.balance
        if missing <= 0:
            self.show_confirm(chat_id, message_id, user, product_id, quantity)
            return
        self.create_topup(chat_id, user, missing, product=product, quantity=quantity)

    def do_buy(self, chat_id: int, message_id: int, user: User, product_id: int, quantity: int,
               nonce: str) -> tuple[str | None, bool]:
        closed = self.closed_note()
        if closed:  # nút «Xác nhận mua» còn trên màn cũ từ trước giờ nghỉ
            self._show(chat_id, message_id, closed, keyboard([button("🏠 Trang chủ", "home")]))
            return "Shop đang tạm nghỉ.", True
        return self.buy_and_deliver(chat_id, message_id, user, product_id, quantity, f"tg:{nonce}")

    def buy_and_deliver(self, chat_id: int, message_id: int | None, user: User, product_id: int, quantity: int,
                        client_ref: str, locked_unit_price: int | None = None) -> tuple[str | None, bool]:
        if self.stars.selected(product_id) and not self.stars.legacy_paid_intent(user.user_id, product_id, quantity, client_ref):
            self.show_product(chat_id, message_id, user, product_id)
            return "Sản phẩm này thanh toán bằng Stars; ví VND chưa bị trừ.", True
        try:
            order = self.repo.buy(user.user_id, product_id, quantity, client_ref=client_ref,
                                  locked_unit_price=locked_unit_price)
        except StoreError as exc:
            self._show(chat_id, message_id, "❌ " + msg.error_text(exc),
                       keyboard([button("💰 Nạp tiền", "top"), button("🛒 Sản phẩm", "shop")]))
            return msg.error_text(exc), True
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
        limit = min(product.stock, product.max_quantity or self.settings.max_order_quantity,
                    self.settings.max_order_quantity)
        return limit

    _UNREAD = object()

    def restocking(self, product: Product, funds=_UNREAD) -> bool:
        """Còn hàng bên FatCat nhưng ví FatCat của shop không đủ nhập 1 món: vẫn bán, đơn chờ admin nạp ví.
        Xét nhiều món thì truyền `funds` đọc một lần (khỏi mở 1 kết nối DB cho mỗi món)."""
        if product.stock <= 0 or product.upstream_id is None or not product.cost:
            return False
        if funds is self._UNREAD:
            funds = self.repo.upstream_funds()
        return funds is not None and funds < product.cost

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
        rows.append([button("⬅️ Quản lý", "adm")])
        self._show(chat_id, message_id, msg.admin_hours(window, status), keyboard(*rows))

    def on_waiting_funds(self, order: Order, user: User | None, chat_id: int | None, message_id: int | None) -> None:
        """Đơn đã trừ tiền khách nhưng ví FatCat thiếu: báo khách chờ (kèm nút huỷ) và báo admin nạp ví (có chuông)."""
        if order.source == "bot" and chat_id is not None:
            self._show(chat_id, message_id, msg.order_waiting_funds(order),
                       keyboard([button("↩️ Huỷ đơn, hoàn tiền vào ví", f"ow:{order.id}")],
                                [button("🏠 Trang chủ", "home")]))
        count, need = self.repo.waiting_summary()  # vốn theo giá lúc bán (unit_cost), một truy vấn
        self.notify_admins(msg.admin_waiting_funds(order, user, self.repo.upstream_funds(), count, need))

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
            self.notify_admins(msg.admin_upstream_rejected(order, result.status_code, result.message))

    def retry_pending(self) -> None:
        """Luồng nền: gọi lại FatCat cho đơn còn chờ, báo admin một lần nếu chờ quá lâu."""
        now = datetime.now(timezone.utc)
        if self.repo.waiting_summary()[0] and time.monotonic() - self._funds_checked >= WAITING_FUNDS_CHECK_SEC:
            self._funds_checked = time.monotonic()
            self.fulfiller.refresh_funds()  # có khách đang chờ: hỏi ví FatCat dày hơn để anh nạp xong là giao
            self.notify_auto_capital()
        for order in self.repo.expire_waiting(WAITING_REFUND_SEC):
            if order.source == "bot":
                self.tg.send_message(order.user_id, msg.order_failed(order), keyboard([button("🛒 Sản phẩm", "shop")]))
            self.notify_admins(msg.admin_waiting_expired(order))
        released = self.repo.release_waiting()
        for order_id in released:  # admin vừa nạp ví: lấy hàng ngay cho đơn đang chờ
            order, result, newly = self.fulfiller.attempt(order_id)
            if newly:
                self.report_resolved(order, result, order.user_id, None)
        pending = [i for i in self.repo.pending_upstream_orders(RETRY_AFTER_SEC) if i not in released]
        # Xoay vòng từ sau đơn gọi lần trước; hết ngân sách thời gian hoặc FatCat mất kết nối 2 lần liền thì dừng vòng
        # này (trước đây FatCat sập + 10 đơn chờ = ~7 phút/vòng, đồng bộ / hoàn đơn chờ ví bị trễ theo).
        pending = [i for i in pending if i > self._retry_cursor] + [i for i in pending if i <= self._retry_cursor]
        started, offline = time.monotonic(), 0
        for order_id in pending:
            if time.monotonic() - started > RETRY_BUDGET_SEC or offline >= 2:
                logger.info("[Store] gọi lại FatCat: dừng vòng (%s đơn còn chờ)", len(pending))
                break
            self._retry_cursor = order_id
            order, result, newly = self.fulfiller.attempt(order_id)
            offline = offline + 1 if result is not None and result.status_code is None and not newly else 0
            if newly:
                self.report_resolved(order, result, order.user_id, None)
                continue
            if order and (now - datetime.fromisoformat(order.created_at)).total_seconds() > STUCK_ALERT_SEC:
                if not self.repo.get_state(f"stuck_alerted:{order_id}"):
                    self.repo.set_state(f"stuck_alerted:{order_id}", "1")
                    self.notify_admins(msg.admin_upstream_stuck(order))

    def notify_auto_capital(self) -> None:
        """Báo admin các dòng sổ vốn bot vừa tự ghi (kể cả do tiến trình API ghi). Mỗi dòng báo một lần."""
        last = int(self.repo.get_state("auto_capital_notified") or 0)
        for row in self.repo.auto_capital_after(last):
            buttons = [button("🗑 Xoá dòng này", f"a:vd:{row['id']}")]
            if row["amount"] < 0:
                buttons.insert(0, button("➖ Là bù khách", f"a:vx:{row['id']}"))
            self.notify_admins(msg.admin_auto_capital(row, self._upstream_balance()), keyboard(buttons),
                               quiet=row["amount"] > 0)
            self.repo.set_state("auto_capital_notified", str(row["id"]))

    def sync_upstream(self) -> tuple[int, int | None]:
        """Đồng bộ FatCat và đăng kênh món vừa có thêm hàng. Trả (số món FatCat, số dư ví FatCat)."""
        restocked, balance = self.fulfiller.sync()
        self.notify_auto_capital()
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
            self.announce_restock(product.id, added)
            self.repo.set_state(f"announced:{product.id}", str(now))
        count = sum(1 for p in self.repo.list_products(include_inactive=True) if p.upstream_id is not None and p.available)
        self.alert_low_funds(balance)
        return count, balance

    def alert_low_funds(self, _balance: int | None) -> None:
        """Không nhắn admin khi ví FatCat không đủ nhập một số món (chủ bot 2026-11-30).

        Trang Quản lý vẫn hiện số món ví không đủ. Đơn khách đã trả mà chờ ví vẫn báo riêng.
        """
        return

    def after_sale(self, order: Order, user: User | None) -> None:
        """Báo admin (im lặng) mỗi đơn và báo (có chuông) khi vừa hết hàng. Bot và API cùng dùng."""
        self.notify_admins(msg.admin_sale(order, user, self.repo.order_cost(order.id), self.repo.upstream_funds(),
                                          self.repo.waiting_summary()), quiet=True)
        product = self.repo.get_product(order.product_id)
        if product and product.upstream_id is None and product.stock == 0:
            self.notify_admins(msg.admin_sold_out(product),
                                keyboard([button("➕ Nhập kho", f"a:st:{product.id}")]))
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
        for attempt in range(2):
            if self._send_items_once(chat_id, order):
                return
            if attempt == 0:
                time.sleep(SEND_RETRY_SEC)
        logger.error("[Store] gửi hàng đơn %s cho %s lỗi", order.id, chat_id)
        self.notify_admins(msg.admin_delivery_failed(order))

    def _send_items_once(self, chat_id: int, order: Order) -> bool:
        if msg.items_fit_inline(order):
            return self.tg.send_message(chat_id, msg.order_items(order)) is not None
        else:
            data = ("\n".join(order.items) + "\n").encode("utf-8")
            return self.tg.send_document(chat_id, f"don_{order.id}.txt", data,
                                  f"📦 Đơn #{order.id} · {msg.esc(order.product_name)} × {order.quantity}"
                                  + (f" · mã hàng {msg.esc(order.upstream_order_id)}" if order.upstream_order_id else ""))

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
                     quantity: int | None = None) -> None:
        bank = self.settings.bank
        if bank is None:
            self.tg.send_message(chat_id, msg.TOPUP_UNAVAILABLE)
            return
        # Thanh toán cho một đơn thì trả đúng số còn thiếu, không áp mức nạp tối thiểu.
        if product is None and amount < self.settings.min_topup_vnd:
            self.tg.send_message(chat_id, f"Tối thiểu {msg.vnd(self.settings.min_topup_vnd)}.")
            return
        if amount > MAX_TOPUP_VND:
            self.tg.send_message(chat_id, f"Mỗi lần nạp tối đa {msg.vnd(MAX_TOPUP_VND)}.")
            return
        product_id = product.id if product else None
        reused = self.repo.find_pending_topup(user.user_id, amount, product_id, quantity, TOPUP_REUSE_SEC)
        if reused is not None:
            self.send_topup(chat_id, reused)  # bấm lại đúng món / số tiền: gửi lại mã cũ, admin đã có tin
            return
        # Mỗi khách 1 mã đang chờ: trả / được xác nhận / huỷ xong mới tạo mã khác — không lẫn mã, không spam admin.
        waiting = self.repo.latest_pending_topup(user.user_id)
        if waiting is not None:
            self.show_pending_topup(chat_id, None, waiting)
            return
        try:
            topup = self.repo.create_topup(user.user_id, amount, product_id, quantity,
                                          product.price if product else None)
        except StoreError as exc:
            self.tg.send_message(chat_id, msg.error_text(exc))
            return
        self.send_topup(chat_id, topup)
        auto = self.settings.sepay_webhook_key is not None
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
        auto = self.settings.sepay_webhook_key is not None
        product = self.repo.get_product(topup.intent_product_id) if topup.intent_product_id else None
        text = msg.topup_instructions(topup, bank.bank_name, bank.account_no, bank.owner, auto,
                                      product.name if product else None)
        markup = keyboard([button("🏠 Trang chủ", "home")])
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
        self._show(chat_id, message_id, msg.account(user, key, self.settings.api_public_url),
                   keyboard([button("💰 Nạp tiền", "top"), button("🧾 Đơn hàng", "ord")],
                            [button(notify, "ntog")],
                            [button("🏠 Trang chủ", "home")]))

    def show_orders(self, chat_id: int, message_id: int | None, user: User) -> None:
        orders = self.repo.list_orders(user.user_id)
        rows = [[button(msg.order_button(o), f"o:{o.id}", msg.icon_id(o.product_name))] for o in orders]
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
                    self.show_home(chat_id, None, user)
                else:
                    self.tg.send_message(chat_id, "Gõ một số, ví dụ <code>4</code>. Gõ /huy để thôi.")
                return
            self._clear_await(user.user_id)
            self.show_confirm(chat_id, None, user, pending["pid"], int(text))
        elif kind == "topup":
            amount = msg.parse_amount(text)
            if amount is None and soft:
                self._clear_await(user.user_id)
                self.show_home(chat_id, None, user)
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
        elif data == "agc":
            self.show_customers_hub(chat_id, message_id)
        elif data == "ap":
            self.show_admin_products(chat_id, message_id)
        elif data == "apn":
            self._set_await(user.user_id, "new_product")
            self._show(chat_id, message_id, msg.ASK_NEW_PRODUCT, keyboard([button("⬅️ Quay lại", "ap")]))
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
            self.show_customers_hub(chat_id, message_id)
        elif data == "a:nt":
            self._set_await(user.user_id, "notice")
            self._show(chat_id, message_id, msg.ask_admin_notice(), keyboard([button("⬅️ Quay lại", "agc")]))
        elif data == "a:nx":
            self.repo.delete_state(f"notice_draft:{user.user_id}")
            self.show_customers_hub(chat_id, message_id)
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
        elif data == "async":
            try:
                count, balance = self.sync_upstream()
            except UpstreamError as exc:
                return f"Không đồng bộ được FatCat: {exc}"
            self._show(chat_id, message_id, msg.admin_sync_result(count, balance), keyboard([button("⬅️ Hàng hoá", "agp")]))
        elif data == "as":
            self._show(chat_id, message_id, msg.admin_stats(self.repo.stats(self.settings.admin_ids), self._upstream_balance(), self.repo.source_counts()),
                       keyboard([button("💵 Dòng tiền & biên lãi", "acf"), button("💸 Giao dịch gần đây", "al")],
                                [button("⬅️ Tài chính", "agf")]))
        elif data.startswith("acf"):
            self.show_cashflow(chat_id, message_id, data.removeprefix("acf"))
        elif data == "axn":
            self._set_await(user.user_id, "expense")
            self._show(chat_id, message_id, msg.ASK_EXPENSE, keyboard([button("⬅️ Quay lại", "acf")]))
        elif data == "axl":
            self.show_expenses(chat_id, message_id)
        elif data == "avn":
            self._set_await(user.user_id, "capital")
            self._show(chat_id, message_id, msg.ASK_CAPITAL, keyboard([button("⬅️ Quay lại", "acf")]))
        elif data == "avl":
            self.show_capital(chat_id, message_id)
        elif data == "al":
            self._show(chat_id, message_id, msg.admin_ledger(self.repo.recent_ledger()),
                       keyboard([button("📊 Thống kê", "as"), button("⬅️ Tài chính", "agf")]))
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
        elif action == "vx":
            row = self.repo.get_capital(ident)
            if row is None or row["amount"] >= 0:
                return "Dòng này không còn / không phải khoản FatCat trừ."
            if self.repo.get_state(f"vx:{ident}"):
                return "Đã ghi khoản chi cho dòng này rồi."
            expense_id = self.repo.add_expense(-row["amount"], f"bù khách — FatCat trừ ngoài bot (sổ vốn #{ident})", by)
            self.repo.set_state(f"vx:{ident}", str(expense_id))
            self.show_expenses(chat_id, message_id)
            return f"Đã ghi khoản chi #{expense_id}: {msg.vnd(-row['amount'])}."
        elif action == "vd":
            deleted = self.repo.delete_capital(ident)
            self.show_capital(chat_id, message_id)
            return f"Đã xoá lần nạp #{ident}." if deleted else "Đã xoá trước đó."
        elif action == "xd":
            deleted = self.repo.delete_expense(ident)
            self.show_expenses(chat_id, message_id)
            return f"Đã xoá khoản chi #{ident}." if deleted else "Khoản chi đã xoá trước đó."
        elif action == "tg":
            product = self.repo.get_product(ident)
            if product:
                self.repo.update_product(ident, active=not product.active)
            self.show_admin_product(chat_id, message_id, ident)
        elif action in {"pr", "ed"}:
            kind = "price" if action == "pr" else "edit_product"
            self._set_await(user.user_id, kind, pid=ident)
            text = msg.ASK_PRICE if action == "pr" else msg.ASK_EDIT_PRODUCT
            self._show(chat_id, message_id, text, keyboard([button("⬅️ Quay lại", f"a:p:{ident}")]))
        elif action == "st":
            product = self.repo.get_product(ident)
            if product is None:
                return "Không tìm thấy sản phẩm."
            self._set_await(user.user_id, "stock", pid=ident, added=0)
            self._show(chat_id, message_id, msg.ask_stock(product), keyboard([button("⬅️ Quay lại", f"a:p:{ident}")]))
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
        elif action in {"mkh", "mkp", "mka", "mkx"}:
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
        elif action == "an":
            return "📢 Đã đăng kênh." if self.announce(ident, 0) else "Không đăng được (kiểm tra STORE_CHANNEL_ID)."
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
                                 keyboard([button("🏠 Trang chủ", "home")]))
        except Exception:
            logger.exception("[Store] báo khách mã nạp %s hết hạn lỗi", topup.id)

    def on_topup_credited(self, topup: Topup, balance: int) -> None:
        """Tiền nạp vừa được cộng (admin bấm ✅ hoặc SePay). Nạp để mua một đơn thì tự mua luôn."""
        self.tg.send_message(topup.user_id, msg.topup_credited(topup.credited or 0, balance))
        buy_note = None
        try:
            if topup.intent_product_id is not None:
                user = self.repo.get_user(topup.user_id)
                if user is not None:
                    buy_note, _done = self.buy_and_deliver(
                        topup.user_id, None, user, topup.intent_product_id, topup.intent_quantity or 1,
                        f"topup:{topup.id}", locked_unit_price=topup.intent_unit_price)
        except Exception:
            buy_note = "bước tự mua lỗi"
            raise
        finally:
            now = self.repo.get_user(topup.user_id)
            self.close_topup_notice(topup, balance_after_credit=balance,
                                    balance_now=now.balance if now else None, buy_note=buy_note)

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
        """Trang đầu Quản lý shop: số hôm nay + việc cần xử lý; chức năng chia 3 nhóm (Tài chính · Hàng hoá ·
        Khách & đại lý). Việc đang chờ (duyệt nạp) có nút tắt ngay đầu."""
        stats = self.repo.stats(self.settings.admin_ids)
        upstream_balance = self._upstream_balance()
        waiting = self.repo.waiting_summary()
        funds = self.repo.upstream_funds()
        low = sum(1 for p in self.repo.list_products() if self.restocking(p, funds)) if self.fulfiller.client else 0
        shortcuts = []
        if stats["pending_topups"]:
            shortcuts.append(button(f"💳 Duyệt nạp ({stats['pending_topups']})", "at"))
        if waiting[0] or low:
            shortcuts.append(button("🏦 Ghi nạp vốn FatCat", "avn"))
        self._show(chat_id, message_id, msg.admin_home(stats, upstream_balance, shop_line=self._shop_line(),
                                                       waiting=waiting, low_funds=low), keyboard(
            shortcuts,
            [button("💰 Tài chính", "agf"), button("📦 Hàng hoá", "agp")],
            [button("👥 Khách & đại lý", "agc")],
            [button(self._hours_button(), "ahr")],
            [button("🔄 Làm mới", "adm"), button("🏠 Trang chủ", "home")],
        ))

    def show_finance_hub(self, chat_id: int, message_id: int | None) -> None:
        stats = self.repo.stats(self.settings.admin_ids)
        self._show(chat_id, message_id, msg.admin_finance_hub(stats, self.repo.capital_total()), keyboard(
            [button("💵 Dòng tiền & biên lãi", "acf")],
            [button("📊 Thống kê", "as"), button("💸 Giao dịch", "al")],
            [button("➖ Ghi khoản chi", "axn"), button("🧾 Khoản chi", "axl")],
            [button("🏦 Nạp vốn FatCat", "avn"), button("📒 Sổ vốn", "avl")],
            [button("⬅️ Quản lý", "adm")],
        ))

    def show_goods_hub(self, chat_id: int, message_id: int | None) -> None:
        products = self.repo.list_products(include_inactive=True)
        upstream = bool(self.fulfiller.client)
        self._show(chat_id, message_id, msg.admin_goods_hub(products, self._upstream_balance(),
                                                            self.repo.last_synced() if upstream else None), keyboard(
            [button("📦 Sản phẩm & kho", "ap")],
            [button("🔄 Đồng bộ FatCat", "async"), button("💲 Tăng giá bán", "amk")] if upstream else [],
            [button("🎨 Logo hãng", "aic")],
            [button("⬅️ Quản lý", "adm")],
        ))

    def show_customers_hub(self, chat_id: int, message_id: int | None) -> None:
        stats = self.repo.stats(self.settings.admin_ids)
        pending = f" ({stats['pending_topups']})" if stats["pending_topups"] else ""
        keys = sum(1 for k in self.repo.list_keys() if k.active)
        self._show(chat_id, message_id, msg.admin_customers_hub(stats, self.repo.source_counts(), keys), keyboard(
            [button(f"💳 Nạp chờ duyệt{pending}", "at"), button("💵 Cộng/trừ tiền", "aa")],
            [button("🔑 Khóa API đại lý", "ak")],
            [button(("🔔 Báo hàng mới cho khách: Bật" if self.restock_dm_enabled() else "🔕 Báo hàng mới cho khách: Tắt"),
                    "abt")],
            [button("📢 Thông báo cho khách", "a:nt")],
            [button("⬅️ Quản lý", "adm")],
        ))

    # ---------- tăng giá bán ----------
    # Callback: a:mkh:<sp> màn chọn mức · a:mkp:<sp>:<mã> xem trước · a:mka:<sp>:<mã> áp dụng · a:mkx:<sp> gõ mức.
    # <sp> = 0: mức chung mọi món FatCat; khác 0: id sản phẩm (giá riêng). <mã> = Markup.code, "x" = bỏ giá riêng.

    def _markup_rows(self, target: int) -> list[list[dict]]:
        presets = [button(msg.markup_button(m), f"a:mkp:{target}:{m.code}") for m in pricing.PRESETS]
        return [presets[i:i + 3] for i in range(0, len(presets), 3)] + [[button("✍️ Mức khác", f"a:mkx:{target}")]]

    def show_markup(self, chat_id: int, message_id: int | None) -> None:
        rows = self.fulfiller.preview(None)
        self._show(chat_id, message_id, msg.admin_markup(self.fulfiller.global_markup(), rows), keyboard(
            *self._markup_rows(0),
            [button("📦 Giá riêng từng món", "amp")],
            [button("⬅️ Hàng hoá", "agp")],
        ))

    def show_markup_products(self, chat_id: int, message_id: int | None) -> None:
        rows = [[button(f"{'🔒 ' if r.own else ''}{msg.button_icon(r.name)}{r.name} · {msg.vnd(r.price)}",
                        f"a:mkh:{r.product_id}", msg.icon_id(r.name))]
                for r in self.fulfiller.preview(None)]
        rows.append([button("⬅️ Tăng giá bán", "amk")])
        self._show(chat_id, message_id, "📦 <b>Giá riêng từng món</b>\n🔒 = đang có giá riêng. Chọn món:",
                   keyboard(*rows))

    def show_markup_preview(self, chat_id: int, message_id: int | None, target: int, markup: Markup | None) -> None:
        rows = self.fulfiller.preview(markup, target or None)
        back = f"a:mkh:{target}" if target else "amk"
        code = markup.code if markup else "x"
        self._show(chat_id, message_id,
                   msg.markup_preview(markup, rows, MARKUP_DAYS, self._upstream_balance(), single=bool(target)),
                   keyboard([button("✅ Áp dụng", f"a:mka:{target}:{code}")], [button("⬅️ Chọn mức khác", back)]))

    def _on_markup(self, chat_id: int, message_id: int, user: User, action: str, target: int, code: str) -> str | None:
        if target and not self.fulfiller.preview(None, target):
            return "Món này không phải hàng FatCat đang bán."
        if action == "mkh":
            if not target:
                self.show_markup(chat_id, message_id)
                return None
            row = self.fulfiller.preview(None, target)[0]
            extra = [[button("↩️ Theo mức chung", f"a:mkp:{target}:x")]] if row.own else []
            self._show(chat_id, message_id, msg.admin_product_markup(row, self.fulfiller.global_markup()), keyboard(
                *self._markup_rows(target), *extra,
                [button("⬅️ Sản phẩm", f"a:p:{target}"), button("📦 Món khác", "amp")],
            ))
            return None
        if action == "mkx":
            self._set_await(user.user_id, "markup", target=target)
            self._show(chat_id, message_id, msg.ASK_MARKUP,
                       keyboard([button("⬅️ Quay lại", f"a:mkh:{target}" if target else "amk")]))
            return None
        markup = None if code == "x" and target else pricing.decode(code)
        if markup is None and not (code == "x" and target):
            return "Mức tăng không hợp lệ."
        if action == "mkp":
            self.show_markup_preview(chat_id, message_id, target, markup)
            return None
        changed = self.fulfiller.set_markup(markup, target or None)
        name = self.repo.get_product(target).name if target else None
        self._show(chat_id, message_id, msg.markup_applied(markup, changed, name), keyboard(
            [button("💲 Tăng giá bán", "amk"), button("🛒 Xem shop", "shop")],
            [button("⬅️ Hàng hoá", "agp")],
        ))
        logger.info("[Store] admin %s đổi tăng giá %s → %s (%s món)", user.user_id, target or "chung", code, changed)
        return "Đã đổi giá."

    def show_admin_icons(self, chat_id: int, message_id: int | None) -> None:
        rows = [[button(msg.admin_icon_button(b), f"a:ic:{i}", msg.CUSTOM_ICONS.get(b.key))]
                for i, b in enumerate(msg.BRANDS)]
        rows.append([button("⬅️ Hàng hoá", "agp")])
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
        self._show(chat_id, message_id, msg.admin_cashflow(report, self._upstream_balance(), now),
                   keyboard(tabs[:2], tabs[2:], [button("➖ Ghi khoản chi", "axn"), button("🧾 Khoản chi", "axl")],
                            [button("🏦 Nạp vốn FatCat", "avn"), button("📒 Sổ vốn", "avl")],
                            [button("🔄 Làm mới", f"acf{days or 0}"), button("📊 Thống kê", "as")],
                            [button("⬅️ Tài chính", "agf")]))

    def show_capital(self, chat_id: int, message_id: int | None) -> None:
        rows = self.repo.recent_capital()
        total = self.repo.capital_total()
        delete = [button(f"🗑 #{r['id']} {msg.vnd(r['amount'])}", f"a:vd:{r['id']}") for r in rows]
        self._show(chat_id, message_id, msg.admin_capital(rows, total), keyboard(
            *[delete[i:i + 2] for i in range(0, len(delete), 2)],
            [button("🏦 Nạp vốn FatCat", "avn"), button("💵 Dòng tiền", "acf")],
        ))

    def show_expenses(self, chat_id: int, message_id: int | None) -> None:
        rows = self.repo.recent_expenses()
        delete = [button(f"🗑 #{r['id']} −{msg.vnd(r['amount'])}", f"a:xd:{r['id']}") for r in rows]
        self._show(chat_id, message_id, msg.admin_expenses(rows), keyboard(
            *[delete[i:i + 2] for i in range(0, len(delete), 2)],
            [button("➖ Ghi khoản chi", "axn"), button("💵 Dòng tiền", "acf")],
        ))

    def _upstream_balance(self) -> int | None:
        raw = self.repo.get_state("upstream_balance")
        return int(raw) if raw and self.fulfiller.client else None

    def show_admin_products(self, chat_id: int, message_id: int | None) -> None:
        products = self.repo.list_products(include_inactive=True)
        rows = [[button(msg.admin_product_button(p), f"a:p:{p.id}", msg.icon_id(p.name))] for p in products]
        rows += [[button("➕ Thêm sản phẩm", "apn")], [button("⬅️ Hàng hoá", "agp")]]
        self._show(chat_id, message_id, f"📦 <b>Sản phẩm</b> ({len(products)})", keyboard(*rows))

    def show_admin_product(self, chat_id: int, message_id: int | None, product_id: int) -> None:
        product = self.repo.get_product(product_id)
        if product is None:
            self._show(chat_id, message_id, "Không tìm thấy sản phẩm.", keyboard([button("⬅️ Quay lại", "ap")]))
            return
        pid = product.id
        toggle = "⏸ Ẩn khỏi shop" if product.active else "▶️ Mở bán lại"
        # Hàng FatCat: giá, tên, kho đi theo FatCat nên không có nút sửa / nhập kho.
        local_rows = [[button("💲 Tăng giá món này", f"a:mkh:{pid}")]] if product.upstream_id is not None else [
            [button("➕ Nhập kho", f"a:st:{pid}")],
            [button("💰 Đổi giá", f"a:pr:{pid}"), button("✏️ Sửa tên/mô tả", f"a:ed:{pid}")],
        ]
        base = rule = None
        if product.upstream_id is not None and product.cost is not None:
            base = retail_price(product.cost, self.fulfiller.discount_bps)
            own = self.fulfiller.own_markup(product.upstream_id)
            rule = f"🔒 {msg.markup_label(own)} (giá riêng)" if own else msg.markup_label(self.fulfiller.global_markup())
        self._show(chat_id, message_id, msg.admin_product(product, base, rule or ""), keyboard(
            *local_rows,
            [button(toggle, f"a:tg:{pid}"), button("📢 Đăng kênh", f"a:an:{pid}")],
            [button("⬅️ Sản phẩm", "ap")],
        ))

    def show_admin_keys(self, chat_id: int, message_id: int | None) -> None:
        keys = self.repo.list_keys()
        rows = [[button(msg.admin_key_button(k, len(self.repo.blocked_products(k.id))), f"a:k:{k.id}")] for k in keys]
        rows += [[button("➕ Cấp khóa mới", "akn")], [button("⬅️ Khách & đại lý", "agc")]]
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
            self._show(chat_id, message_id, "💳 Không có yêu cầu nạp nào đang chờ.", keyboard([button("⬅️ Khách & đại lý", "agc")]))
            return
        rows = [[button("✅ " + msg.admin_topup_button(t), f"a:tc:{t.id}"), button("❌", f"a:tx:{t.id}")] for t in topups]
        rows.append([button("⬅️ Quay lại", "adm")])
        self._show(chat_id, message_id, "💳 <b>Nạp chờ duyệt</b>\n\n✅ cộng tiền · ❌ huỷ. Chỉ bấm khi đã thấy tiền vào.",
                   keyboard(*rows))

    def restock_dm_enabled(self) -> bool:
        return self.repo.get_state("restock_dm") != "0"

    def announce_restock(self, product_id: int, added: int) -> bool:
        """Hàng mới về: đăng kênh + nhắn từng khách trong bot (như FatCat). Trả True nếu đăng kênh được."""
        posted = self.announce(product_id, added)
        if self.restock_dm_enabled():
            self.broadcast_executor.submit(self.broadcast_restock, product_id, added)
        return posted

    def broadcast_restock(self, product_id: int, added: int) -> None:
        product = self.repo.get_product(product_id)
        if product is None or not product.on_sale:
            return
        text = msg.restock_announcement(product, added)
        markup = keyboard([button("🛒 Mua ngay", f"p:{product.id}")], [button("🔕 Tắt báo hàng mới", "noff")])
        sent = blocked = 0
        with self._broadcast_lock:
            for user_id in self.repo.broadcast_targets():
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
        logger.info("[Store] báo hàng mới #%s: %s khách, %s đã chặn bot", product.id, sent, blocked)
        self.notify_admins(msg.admin_broadcast_done(product, sent, blocked), quiet=True)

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
            if kind == "stock":
                self._add_stock(chat_id, user, pending, text.splitlines())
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
            elif kind == "edit_product":
                name, _, desc = text.partition("|")
                if not name.strip():
                    self.tg.send_message(chat_id, msg.ASK_EDIT_PRODUCT)
                    return
                self.repo.update_product(pending["pid"], name=name.strip(), description=desc.strip())
                self._clear_await(user.user_id)
                self.show_admin_product(chat_id, None, pending["pid"])
            elif kind == "markup":
                markup = pricing.parse(text, msg.parse_amount)
                if markup is None:
                    self.tg.send_message(chat_id, "Không hiểu mức tăng (tối đa +200% hoặc +5.000.000đ).\n\n" + msg.ASK_MARKUP)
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
                parsed = msg.parse_capital(text)
                if parsed is None:
                    self.tg.send_message(chat_id, "Chưa đúng mẫu.\n\n" + msg.ASK_CAPITAL)
                    return
                amount, note = parsed
                capital_id = self.repo.add_capital(amount, note, by)
                self._clear_await(user.user_id)
                self.tg.send_message(chat_id, f"✅ Đã ghi #{capital_id}: {'nạp' if amount > 0 else 'rút'} "
                                              f"{msg.vnd(abs(amount))} ví FatCat.")
                self.show_cashflow(chat_id, None, "0")
            elif kind == "expense":
                parsed = msg.parse_expense(text)
                if parsed is None:
                    self.tg.send_message(chat_id, "Chưa đúng mẫu.\n\n" + msg.ASK_EXPENSE)
                    return
                amount, note, order_id = parsed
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
                                              f"Số dư: {msg.vnd(balance)}", keyboard([button("⬅️ Khách & đại lý", "agc")]))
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
            expired = bot.repo.expire_topups(TOPUP_EXPIRE_SEC)
            for topup_id in expired:
                bot.on_topup_expired(bot.repo.get_topup(topup_id))
            if expired:
                logger.info("[Store] huỷ %s mã nạp quá %s phút", len(expired), msg.TOPUP_VALID_MIN)
        except Exception:
            logger.exception("[Store] huỷ mã nạp quá hạn lỗi")
        try:
            bot.check_reopen()
        except Exception:
            logger.exception("[Store] báo khách shop mở lại lỗi")
        try:
            web_batch.deliver(bot)
        except Exception:
            logger.exception("[Store] gửi lô duyệt từ web lỗi")
        try:
            bot.stars.recover()
        except Exception:
            logger.exception("[Stars] recovery failed; durable state retained")
        if bot.fulfiller.client is not None:
            try:
                bot.retry_pending()
            except Exception:
                logger.exception("[Store] gọi lại đơn FatCat lỗi")
            if time.monotonic() >= next_sync:
                try:
                    count, balance = bot.sync_upstream()
                    logger.info("[Store] đồng bộ FatCat: %s món, ví %s", count, balance)
                except UpstreamError as exc:
                    logger.warning("[Store] đồng bộ FatCat lỗi: %s", exc)
                except Exception:
                    logger.exception("[Store] đồng bộ FatCat lỗi")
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
                   fulfiller=Fulfiller(repo, client, settings.fatcat_discount_bps))
    bot.stars.ledger.recover_interrupted()
    bot.chat_ai_enabled = True  # Xingchi primary + 9Router fallback (pipeline)
    threading.Thread(target=run_background, args=(bot, threading.Event()), name="store-bg", daemon=True).start()
    logger.info("store bot @%s sẵn sàng (nguồn FatCat: %s, chat_ai: bật)", me["username"],
                "bật" if client else "tắt")
    run_forever(bot, repo, telegram)

"""Khởi tạo bot và tiện ích chung: gửi / sửa tin, chờ gõ chữ, báo admin."""

from __future__ import annotations

import json
import threading
import time
from concurrent.futures import Executor, ThreadPoolExecutor

from store import messages as msg
from store import reserve, sepay, standin, upsell
from store.config import Settings
from store.db import StoreRepository, Topup
from store.fulfill import Fulfiller
from store.live_check import MuseChecker
from store.screens.common import SEND_RETRY_SEC, WORKING_CHECK_SEC, logger
from store.stars import StarsCheckout
from store.telegram_api import TelegramApi


class Base:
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

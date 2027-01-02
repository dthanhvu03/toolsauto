"""Báo khách: hàng mới về, thông báo chung, tin ở kênh."""

from __future__ import annotations

import time
from collections.abc import Iterable

from store import messages as msg
from store.db import User
from store.screens.common import BROADCAST_DELAY_SEC, button, keyboard, logger


class Broadcast:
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

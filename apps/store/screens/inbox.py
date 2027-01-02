"""Tin và nút khách bấm đi vào đây rồi chia về từng màn; AI trả lời câu hỏi tự do."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from store import chat_ai, waitlist
from store import messages as msg
from store.db import CAMPAIGN_CODE_RE, MADE, UNPAID, Product, User
from store.screens.common import button, keyboard, logger


class Inbox:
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

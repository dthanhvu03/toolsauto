"""Đơn của shop: tra đơn, mua hộ khách, làm trước trả sau, hỏi còn hàng."""

from __future__ import annotations

import time
from urllib.parse import quote

from store import messages as msg
from store.db import MADE, SHOP_OPEN_STATUSES, UNPAID, Order, Product, StoreError, User
from store.screens.common import ASK_GAP_SEC, ASK_OK_SEC, COPY_MAX_CHARS, ORDER_PAGE, button, keyboard, logger


class ShopOrders:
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

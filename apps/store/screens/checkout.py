"""Khách: xác nhận, mua bằng ví hoặc QR, giờ bán."""

from __future__ import annotations

import secrets
from dataclasses import replace

from store import customer_input, hours
from store import messages as msg
from store.db import Product, StoreError, User
from store.screens.common import _now_iso, button, keyboard, logger
from store.suppliers import FATCAT


class Checkout:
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

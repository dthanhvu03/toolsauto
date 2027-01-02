"""Khách: nạp tiền, tài khoản, đơn hàng; cộng tiền khi tiền về."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from cashback import vietqr
from store import messages as msg
from store.db import Order, Product, StoreError, Topup, User
from store.screens.common import (
    LOST_TOPUP_AUTO_SEC,
    LOST_TOPUP_STALE_SEC,
    LOST_TOPUP_WAIT_SEC,
    MAX_TOPUP_VND,
    QUICK_TOPUPS,
    TOPUP_REUSE_SEC,
    button,
    keyboard,
    logger,
)


class Wallet:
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

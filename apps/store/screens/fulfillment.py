"""Lấy hàng từ nguồn và giao: đơn chờ, gọi lại, đơn chưa rõ kết quả, kiểm acc, gửi hàng."""

from __future__ import annotations

import time
from datetime import datetime, timezone

from store import cashbot_invite
from store import messages as msg
from store.db import Order, Product, StoreError, User
from store.live_check import BUDGET_SEC
from store.screens.common import (
    PURCHASE_STALE_SEC,
    RETRY_AFTER_SEC,
    RETRY_BUDGET_SEC,
    SEND_RETRY_SEC,
    STUCK_ALERT_SEC,
    WAITING_FUNDS_CHECK_SEC,
    WAITING_REFUND_SEC,
    WORKING_CHECK_SEC,
    WORKING_LATE_SEC,
    WORKING_PER_ROUND,
    button,
    keyboard,
    logger,
)
from store.suppliers import FATCAT, label
from store.upstream import BuyResult


class Fulfillment:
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

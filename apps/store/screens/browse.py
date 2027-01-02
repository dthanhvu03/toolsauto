"""Khách: trang chủ, danh mục, chi tiết món, báo khi có hàng."""

from __future__ import annotations

import time

from store import messages as msg
from store import standin, waitlist
from store.db import Product, User, for_ctv, for_own
from store.screens.common import (
    BEST_SELLERS,
    CALLBACK_GAP_SEC,
    CTV_REQUEST_GAP_SEC,
    QUICK_QUANTITIES,
    _now_iso,
    button,
    keyboard,
    logger,
    main_menu,
)


class Browse:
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

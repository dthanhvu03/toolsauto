"""Admin: nút bấm, bảng chính, dòng tiền, khách, khoá API."""

from __future__ import annotations

from datetime import datetime

from store import hours, pricing, web_batch
from store import messages as msg
from store.db import ICT, UNPAID, User, without_promo
from store.screens.common import EDIT_FIELDS, FILL_PAGE, button, keyboard, logger
from store.suppliers import FATCAT, label
from store.upstream import retail_price


class Admin:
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

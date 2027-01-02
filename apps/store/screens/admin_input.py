"""Admin gõ chữ: giá, kho, chi phí, vốn, thông báo…"""

from __future__ import annotations

from store import hours, pricing
from store import messages as msg
from store.db import StoreError, User, coupon_price, without_promo
from store.screens.common import EDIT_FIELDS, MARKUP_GONE, button, keyboard, logger
from store.suppliers import FATCAT, label


class AdminInput:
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
            if kind == "findorder":
                self.find_order(chat_id, user, text)
                return
            if kind == "forcust":
                self.save_for_customer(chat_id, user, pending["oid"], text)
                return
            if kind == "find":
                self.find_product(chat_id, user, text)
                return
            if kind == "stock":
                self._add_stock(chat_id, user, pending, text.splitlines())
                return
            if kind == "supply":
                self._supply_goods(chat_id, user, pending, text)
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
            elif kind == "sell_price":
                rows = self.fulfiller.preview(None, pending["target"])
                markup = self._markup_for_price(rows[0], msg.parse_amount(text)) if rows else None
                if markup is None:
                    self.tg.send_message(chat_id, f"Chưa nhận giá này. {msg.sell_price_floor(rows[0])}" if rows else MARKUP_GONE)
                    return
                self._clear_await(user.user_id)
                self.show_markup_preview(chat_id, None, pending["target"], markup)
            elif kind == "bulk_promo":
                code = msg.parse_promo(text) if text.strip().endswith("%") else None
                if code is None:
                    self.tg.send_message(chat_id, "Chưa hiểu mức giảm.\n\n" + msg.ask_bulk_promo(self._promo_scope(pending["scope"])))
                    return
                self._clear_await(user.user_id)
                self._on_bulk_promo(chat_id, None, user, ["t", pending["scope"], code])
            elif kind == "new_coupon":
                found = msg.parse_coupon(text)
                if found is None or self.repo.coupon(found[0]):
                    self.tg.send_message(chat_id, msg.COUPON_TAKEN if found else "Chưa đúng mẫu.\n\n" + msg.ASK_NEW_COUPON)
                    return
                self._clear_await(user.user_id)
                code, level, uses, days = found
                at_cost = [p for p in self.repo.list_products()
                           if msg.ctv_floor(p) and coupon_price(p, 1, level) <= msg.ctv_floor(p)]
                self._show(chat_id, None, msg.admin_coupon_confirm(code, level, uses, days, at_cost), keyboard(
                    [button("🎯 Chỉ dùng cho một món", f"cpn:o:{code}:{level}:{uses}:{days}")],
                    [button("✅ Tạo mã cho mọi món", f"cpn:ok:{code}:{level}:{uses}:{days}")], [button("⬅️ Mã giảm giá", "cpn")]))
            elif kind == "coupon_item":
                found = [p for p in msg.find_products(self.repo.list_products(), text)]
                self._show(chat_id, None, f"Tìm thấy {len(found)} món đang bán. Bấm món, hoặc gõ tên khác." if found else
                           "Không có món đang bán nào khớp. Gõ tên khác, hoặc /huy để thôi.", keyboard(
                    *[[button(msg.found_product_button(p), f"cpn:p:{pending['tail']}:{p.id}")] for p in found[:msg.FIND_MAX]],
                    [button("⬅️ Mã giảm giá", "cpn")]))
            elif kind == "own_item":
                found = msg.find_products(self.repo.list_products(), text)
                self._show(chat_id, None, f"Tìm thấy {len(found)} món đang bán. Bấm món, hoặc gõ tên khác." if found else
                           "Không có món đang bán nào khớp. Gõ tên khác, hoặc /huy để thôi.", keyboard(
                    *[[button(msg.found_product_button(p), f"a:gr:{p.id}")] for p in found[:msg.FIND_MAX]],
                    [button("⬅️ Giá riêng", "a:gr:0")]))
            elif kind == "own_who":
                target = self.repo.find_user(text)
                if target is None:
                    self.tg.send_message(chat_id, msg.error_text(StoreError("user_not_found")))
                    return
                self._on_own_price(chat_id, None, user, "grw", pending["pid"], [target.user_id])
            elif kind == "own_price":
                product, target = self.repo.get_product(pending["pid"]), self.repo.get_user(pending["uid"])
                if product is None or target is None:
                    self.tg.send_message(chat_id, "Không tìm thấy sản phẩm hoặc khách.")
                    return
                price, sources = msg.parse_amount(text), self.repo.fill_sources(product.id)
                error = msg.own_price_error(product, price, sources)
                if error:
                    self.tg.send_message(chat_id, error)
                    return
                self._clear_await(user.user_id)
                tail = f"{product.id}:{target.user_id}:{price}"
                self._show(chat_id, None, msg.admin_own_confirm(product, target, price, sources), keyboard(
                    [button("✅ Cho 1 đơn", f"a:grs:{tail}:1"), button("✅ Đến khi tắt", f"a:grs:{tail}:0")],
                    [button("⬅️ Quay lại", f"a:gr:{product.id}")]))
            elif kind == "promo":
                product = self.repo.get_product(pending["pid"])
                code = msg.parse_promo(text)
                error = "Không tìm thấy sản phẩm." if product is None else "Chưa hiểu mức giảm." if code is None else \
                    msg.promo_error(without_promo(product), self._promo_typed_price(product, code))
                if error:
                    self.tg.send_message(chat_id, error + (f"\n\n{msg.ask_promo(without_promo(product))}" if product else ""))
                    return
                self._clear_await(user.user_id)
                self._on_promo(chat_id, None, user, "kd", product.id, [code])
            elif kind == "fill_margin":
                value = None if text.strip().lower() in {"md", "mặc định", "mac dinh"} else msg.parse_amount(text)
                if value is None and text.strip().lower() not in {"md", "mặc định", "mac dinh"}:
                    self.tg.send_message(chat_id, msg.ASK_FILL_MARGIN)
                    return
                self.repo.set_fill_margin(pending["pid"], value)
                self._clear_await(user.user_id)
                self.show_fill(chat_id, None, pending["pid"])
            elif kind == "shop_cost":
                cost = msg.parse_amount(text)
                if cost is None:
                    self.tg.send_message(chat_id, msg.ASK_SHOP_COST)
                    return
                self.repo.update_product(pending["pid"], shop_cost=cost)
                self._clear_await(user.user_id)
                self.show_admin_product(chat_id, None, pending["pid"])
            elif kind == "edit_text":
                pid, field = pending["pid"], pending["field"]
                product = self.repo.get_product(pid)
                if product is None:
                    self._clear_await(user.user_id)
                    self.tg.send_message(chat_id, "Không tìm thấy sản phẩm.")
                    return
                value, error = msg.apply_edit(msg.edit_value(product, field), text, field)
                if error:
                    self.tg.send_message(chat_id, error)
                    return
                product = self.repo.update_product(pid, **{field: value})
                self._clear_await(user.user_id)
                logger.info("[Store] %s sửa %s món #%s", by, field, pid)
                self.tg.send_message(chat_id, msg.edit_text_done(product, field), keyboard(
                    [button("✏️ Sửa tiếp", f"a:{next(k for k, v in EDIT_FIELDS.items() if v == field)}:{pid}"),
                     button("⬅️ Về món này", f"a:p:{pid}")]))
            elif kind == "markup":
                markup = pricing.parse(text, msg.parse_amount)
                if markup is None:
                    self.tg.send_message(chat_id, "Không hiểu mức tăng (tối đa +200% hoặc +5.000.000đ).\n\n" +
                                         msg.ask_markup(self._markup_supplier(pending["target"]) or FATCAT))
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
            elif kind == "ctv_who":
                target = self.repo.find_user(text)
                if target is None:
                    self.tg.send_message(chat_id, msg.error_text(StoreError("user_not_found")))
                    return
                self._clear_await(user.user_id)
                self.show_ctv(chat_id, None, target)
            elif kind == "ctv_tier":
                tier = msg.parse_tier(text)
                if tier is None:
                    self.tg.send_message(chat_id, "Chưa đúng mẫu.\n\n" + msg.ASK_CTV_TIER)
                    return
                tiers = sorted([t for t in self.repo.ctv_tiers() if t[0] != tier[0]] + [tier])
                if len(tiers) > msg.CTV_MAX_TIERS or any(a[1] >= b[1] for a, b in zip(tiers, tiers[1:])):
                    self.tg.send_message(chat_id, msg.CTV_TIER_ORDER)
                    return
                self.repo.set_ctv_tiers(tiers)
                logger.info("[Store] %s đặt mốc CTV %s", by, tiers)
                self._clear_await(user.user_id)
                self.show_ctv_tiers(chat_id, None)
            elif kind == "ctv_price":
                product = self.repo.get_product(pending["pid"])
                product = without_promo(product) if product else None
                code = msg.parse_ctv_rule(text, product) if product else None
                if product is None or code is None:
                    self.tg.send_message(chat_id, "Chưa nhận: gõ sai mẫu, cao hơn giá lẻ hoặc thấp hơn giá vốn.\n\n"
                                         + msg.ask_ctv_price(product) if product else "Không tìm thấy sản phẩm.")
                    return
                self._clear_await(user.user_id)
                product = self.repo.set_ctv_rule(product.id, code)
                logger.info("[Store] %s đặt giá CTV món %s: %s", by, product.id, code)
                self.show_ctv_product(chat_id, None, product)
            elif kind == "ctv_level":
                bps = msg.parse_percent(text)
                if bps is None:
                    self.tg.send_message(chat_id, "Không hiểu mức giảm. " + msg.CTV_ASK_LEVEL)
                    return
                self._clear_await(user.user_id)
                self.tg.send_message(chat_id, self.set_ctv(chat_id, None, pending["uid"], bps, by))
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
                supplier = pending.get("supplier", FATCAT)
                parsed = msg.parse_capital(text)
                if parsed is None:
                    self.tg.send_message(chat_id, "Chưa đúng mẫu.\n\n" + msg.ask_capital(label(supplier)))
                    return
                amount, note = parsed
                capital_id = self.repo.add_capital(amount, note, by, supplier)
                self._clear_await(user.user_id)
                self.tg.send_message(chat_id, f"✅ Đã ghi #{capital_id}: {'nạp' if amount > 0 else 'rút'} "
                                              f"{msg.vnd(abs(amount))} ví {label(supplier)}.")
                self.show_capital(chat_id, None, supplier)
            elif kind == "expense":
                parsed = msg.parse_expense(text)
                if parsed is None:
                    self.tg.send_message(chat_id, "Chưa đúng mẫu.\n\n" + msg.ASK_EXPENSE)
                    return
                amount, note, order_id = parsed
                order_id = order_id or self.repo.order_id_in(note)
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
                                              f"Số dư: {msg.vnd(balance)}", keyboard([button("⬅️ Khách", "agc")]))
        except StoreError as exc:
            self.tg.send_message(chat_id, "❌ " + msg.error_text(exc))

"""Admin: tăng giá, khuyến mãi, giá riêng, mã giảm giá."""

from __future__ import annotations

from dataclasses import replace

from store import messages as msg
from store import pricing
from store.db import Product, User, coupon_price, promo_price, without_promo
from store.pricing import Markup
from store.screens.common import MARKUP_DAYS, MARKUP_GONE, button, keyboard, logger
from store.suppliers import FATCAT, MARKUP_TARGETS, label


class PricingAdmin:
    # ---------- tăng giá bán ----------
    # Callback: a:mkh:<sp> màn chọn mức · a:mkp:<sp>:<mã> xem trước · a:mka:<sp>:<mã> áp dụng · a:mkx:<sp> gõ mức · a:mkf:<nguồn>:v700/v0 phí SePay.
    # <sp> = 0: mức chung mọi món FatCat; khác 0: id sản phẩm (giá riêng). <mã> = Markup.code, "x" = bỏ giá riêng.

    def _markup_rows(self, target: int, supplier: str) -> list[list[dict]]:
        # Nguồn thêm không có «giá lẻ»: mức 0 nghĩa là bán bằng vốn nên không đưa ra.
        presets = [button(msg.markup_button(m), f"a:mkp:{target}:{m.code}") for m in pricing.PRESETS
                   if m.value or supplier == FATCAT]
        return [presets[i:i + 3] for i in range(0, len(presets), 3)] + [[button("✍️ Mức khác", f"a:mkx:{target}")]]

    @staticmethod
    def _markup_for_price(row: pricing.PriceRow, price: int | None) -> Markup | None:
        """Mức cộng thêm để món bán đúng `price`. None = không đặt được (hết lãi, dưới giá lẻ nguồn, hoặc quá cao)."""
        if price is None or price - row.fee <= row.cost or price - row.fee < row.base:
            return None
        return pricing.decode(f"v{price - row.fee - row.base}")

    def _lower_rows(self, row: pricing.PriceRow) -> list[list[dict]]:
        """PLAN-269: hạ giá so với giá đang bán. Mức nào không còn lãi thì không đưa ra."""
        steps = [("−500đ", row.price - 500), ("−1.000đ", row.price - 1_000), ("−10%", row.price * 9 // 1_000 * 100)]
        lower = [button(f"{name} → {msg.vnd(price)}", f"a:mkp:{row.product_id}:{markup.code}")
                 for name, price in steps if price < row.price and (markup := self._markup_for_price(row, price))]
        return [lower[:2], lower[2:] + [button("✍️ Gõ giá bán", f"a:mkg:{row.product_id}")]]

    def show_markup(self, chat_id: int, message_id: int | None, supplier: str = FATCAT) -> None:
        rows = self.fulfiller.preview(None, supplier=supplier)
        fee = self.fulfiller.fee()
        switch = button(f"💳 Bỏ phí SePay {msg.vnd(fee)}/món", f"a:mkf:{MARKUP_TARGETS[supplier]}:v0") if fee else button(
            f"💳 Cộng phí SePay {msg.vnd(pricing.SEPAY_FEE_VND)}/món (từ 5.000đ)",
            f"a:mkf:{MARKUP_TARGETS[supplier]}:v{pricing.SEPAY_FEE_VND}")
        self._show(chat_id, message_id, msg.admin_markup(self.fulfiller.global_markup(supplier), rows, supplier, fee), keyboard(
            *self._markup_rows(MARKUP_TARGETS[supplier], supplier),
            [switch],
            [button("📦 Giá riêng từng món", f"spl:{supplier}:own")],
            [button(f"⬅️ {label(supplier)}", f"spl:{supplier}")],
        ))

    def show_markup_products(self, chat_id: int, message_id: int | None, supplier: str = FATCAT) -> None:
        rows = [[button(f"{'🔒 ' if r.own else ''}{msg.button_icon(r.name)}{r.name} · {msg.vnd(r.price)}",
                        f"a:mkh:{r.product_id}", msg.icon_id(r.name))]
                for r in self.fulfiller.preview(None, supplier=supplier)]
        rows.append([button("⬅️ Giá bán", f"spl:{supplier}:price")])
        self._show(chat_id, message_id, f"📦 <b>Giá riêng từng món · {label(supplier)}</b>\n🔒 = đang có giá riêng. Chọn món:",
                   keyboard(*rows))

    def _markup_supplier(self, target: int) -> str | None:
        """Nguồn của đích tăng giá: số dương là sản phẩm, còn lại là mức chung của một nguồn."""
        if target > 0:
            return self.repo.get_product(target).supplier if self.fulfiller.preview(None, target) else None
        return next((c for c, t in MARKUP_TARGETS.items() if t == target and c in self._supplier_codes()), None)

    def _markup_preview_rows(self, target: int, markup: Markup | None, supplier: str) -> list[pricing.PriceRow]:
        return self.fulfiller.preview(markup, target) if target > 0 else self.fulfiller.preview(markup, supplier=supplier)

    def show_markup_preview(self, chat_id: int, message_id: int | None, target: int, markup: Markup | None) -> None:
        supplier = self._markup_supplier(target)
        if supplier is None:
            self._show(chat_id, message_id, MARKUP_GONE, keyboard([button("⬅️ Hàng hoá", "agp")]))
            return
        back = f"a:mkh:{target}" if target > 0 else f"spl:{supplier}:price"
        code = markup.code if markup else "x"
        self._show(chat_id, message_id,
                   msg.markup_preview(markup, self._markup_preview_rows(target, markup, supplier), MARKUP_DAYS,
                                      self._upstream_balance(supplier), single=target > 0, supplier=supplier),
                   keyboard([button("✅ Áp dụng", f"a:mka:{target}:{code}")], [button("⬅️ Chọn mức khác", back)]))

    def _on_markup(self, chat_id: int, message_id: int, user: User, action: str, target: int, code: str) -> str | None:
        supplier = self._markup_supplier(target)
        if supplier is None:
            return MARKUP_GONE
        single = target > 0
        if action == "mkh":
            if not single:
                self.show_markup(chat_id, message_id, supplier)
                return None
            row = self.fulfiller.preview(None, target)[0]
            extra = [[button("↩️ Theo mức chung", f"a:mkp:{target}:x")]] if row.own else []
            self._show(chat_id, message_id, msg.admin_product_markup(row, self.fulfiller.global_markup(supplier)), keyboard(
                *self._lower_rows(row), *self._markup_rows(target, supplier), *extra,
                [button("⬅️ Sản phẩm", f"a:p:{target}"), button("📦 Món khác", f"spl:{supplier}:own")],
            ))
            return None
        if action == "mkg":
            if not single:
                return "Chọn từng món để gõ giá bán."
            self._set_await(user.user_id, "sell_price", target=target)
            self._show(chat_id, message_id, msg.ask_sell_price(self.fulfiller.preview(None, target)[0]),
                       keyboard([button("⬅️ Quay lại", f"a:mkh:{target}")]))
            return None
        if action == "mkx":
            self._set_await(user.user_id, "markup", target=target)
            self._show(chat_id, message_id, msg.ask_markup(supplier),
                       keyboard([button("⬅️ Quay lại", f"a:mkh:{target}")]))
            return None
        if action == "mkf":
            fee = pricing.fee_of(code)
            if code not in ("v0", f"v{pricing.SEPAY_FEE_VND}"):
                return "Mức phí không hợp lệ."
            changed = self.fulfiller.set_fee(fee)
            self._show(chat_id, message_id, msg.fee_changed(fee, changed), keyboard(
                [button("💲 Giá bán", f"spl:{supplier}:price"), button("🛒 Xem shop", "shop")]))
            logger.info("[Store] admin %s đặt phí SePay %sđ/món (%s món)", user.user_id, fee, changed)
            return "Đã đổi giá."
        markup = None if code == "x" and single else pricing.decode(code)
        if markup is None and not (code == "x" and single):
            return "Mức tăng không hợp lệ."
        if action == "mkp":
            self.show_markup_preview(chat_id, message_id, target, markup)
            return None
        if supplier != FATCAT:
            on_sale = {p.id for p in self.repo.list_products()}
            if any(r.new_price - r.fee <= r.cost for r in self._markup_preview_rows(target, markup, supplier)
                   if r.product_id in on_sale):
                return "Mức này làm món đang bán không còn lãi. Chọn mức cao hơn, hoặc ẩn món đó trước."
        changed = self.fulfiller.set_markup(markup, target if single else None, supplier)
        name = self.repo.get_product(target).name if single else None
        self._show(chat_id, message_id, msg.markup_applied(markup, changed, name, supplier), keyboard(
            [button("📦 Về món này", f"a:p:{target}")] if single else
            [button("📋 Chọn món mở bán", f"spl:{supplier}:l:h:0")] if supplier != FATCAT else [],
            [button("💲 Giá bán", f"spl:{supplier}:price"), button("🛒 Xem shop", "shop")],
            [button(f"⬅️ {label(supplier)}", f"spl:{supplier}")],
        ))
        logger.info("[Store] admin %s đổi tăng giá %s → %s (%s món)", user.user_id, target if single else f"chung {supplier}",
                    code, changed)
        return "Đã đổi giá."

    # ---------- khuyến mãi có hạn (PLAN-268) ----------

    @staticmethod
    def _promo_typed_price(product: Product, code: str) -> int:
        """Giá đúng như admin chọn, chưa bị chặn ở giá vốn: để báo «không còn lãi» thay vì lặng lẽ bán bằng vốn."""
        return promo_price(replace(without_promo(product), cost=None, shop_cost=None), code)

    def _on_promo(self, chat_id: int, message_id: int | None, user: User, action: str, product_id: int,
                  args: list[str]) -> str | None:
        """a:km món · kmx gõ mức · kd mức → chọn giờ · kt mức, giờ → xem lại · ky mức, giờ, báo khách → chạy · kx dừng."""
        shown = self.repo.get_product(product_id)
        if shown is None:
            return "Không tìm thấy sản phẩm."
        product = without_promo(shown)
        if action != "kx" and (shown.fill_for is not None or self.stars.selected(product_id)):
            return "Món này không đặt khuyến mãi được."
        back = [button("⬅️ Quay lại", f"a:km:{product_id}")]
        if action == "kx":
            self.repo.clear_promo(product_id)
            logger.info("[Store] admin:%s dừng khuyến mãi món #%s", user.user_id, product_id)
            self.show_admin_product(chat_id, message_id, product_id)
            return f"Đã dừng khuyến mãi, giá về {msg.vnd(product.price)}."
        if action == "km":
            running = shown if shown.regular_price else None
            levels = [button(f"−{msg.percent(int(code[1:]))} → {msg.vnd(price)}", f"a:kd:{product_id}:{code}")
                      for code in msg.PROMO_PRESETS
                      if not msg.promo_error(product, price := self._promo_typed_price(product, code))]
            self._show(chat_id, message_id, msg.admin_promo(product, running), keyboard(
                levels[:2], levels[2:], [button("✍️ Gõ giá hoặc % khác", f"a:kmx:{product_id}")],
                [button("⏹ Dừng khuyến mãi", f"a:kx:{product_id}")] if running else [],
                [button("⬅️ Sản phẩm", f"a:p:{product_id}")]))
            return None
        if action == "kmx":
            self._set_await(user.user_id, "promo", pid=product_id)
            self._show(chat_id, message_id, msg.ask_promo(product), keyboard(back))
            return None
        if not args or not msg.promo_code_ok(args[0]):
            return "Mức giảm không hợp lệ."
        code = args[0]
        price = self._promo_typed_price(product, code)
        error = msg.promo_error(product, price)  # giá hoặc vốn có thể đã đổi từ lúc mở màn
        if error:
            return error
        if action == "kd":
            times = [button(msg.promo_hours(h), f"a:kt:{product_id}:{code}:{h}") for h in msg.PROMO_HOURS]
            self._show(chat_id, message_id, msg.admin_promo_time(product, price), keyboard(times[:3], times[3:], back))
            return None
        hours_long = int(args[1]) if len(args) > 1 and args[1].isdigit() else 0
        if hours_long not in msg.PROMO_HOURS:
            return "Thời gian không hợp lệ."
        after = self.repo.promo_preview(product_id, code)
        can_announce = after.on_sale and msg.sellable(after) and not self.shop_status().closed
        if action == "kt":
            go = f"a:ky:{product_id}:{code}:{hours_long}"
            self._show(chat_id, message_id, msg.admin_promo_confirm(
                product, price, hours_long, can_announce, msg.sellable(shown) and not msg.sellable(after)), keyboard(
                [button("🔥 Chạy + báo khách", f"{go}:1")] if can_announce else [],
                [button("✅ Chạy, không báo", f"{go}:0")], back))
            return None
        self.repo.set_promo(product_id, code, hours_long)
        logger.info("[Store] admin:%s khuyến mãi món #%s: %s trong %s giờ", user.user_id, product_id, code, hours_long)
        announce = can_announce and args[2:] == ["1"]
        if announce:
            self.announce_promo(product_id)
        self.show_admin_product(chat_id, message_id, product_id)
        return "🔥 Đã chạy khuyến mãi" + (", đang báo khách." if announce else ".")

    def announce_promo(self, product_id: int) -> None:
        """Đăng kênh và nhắn riêng khách còn nhận tin."""
        product = self.repo.get_product(product_id)
        text = msg.promo_announcement(product)
        if self.settings.channel_id:
            self.tg.send_message(self.settings.channel_id, text,
                                 {"inline_keyboard": [[{"text": "🛒 Mua ngay", "url": self._buy_url(product_id)}]]})
        self.broadcast_executor.submit(self._broadcast, text, button("🛒 Mua ngay", f"p:{product_id}"), "khuyến mãi", product.name)

    def check_promos(self) -> None:
        """Vòng nền: báo admin (im lặng) đợt khuyến mãi vừa hết giờ. Nhiều món hết cùng lúc thì một tin."""
        ended = [p for p in map(self.repo.get_product, self.repo.pop_expired_promos()) if p]
        if ended:
            again = f"a:km:{ended[0].id}" if len(ended) == 1 else "kma"
            self.notify_admins(msg.promo_ended(ended), keyboard([button("🔥 Chạy tiếp", again)]), quiet=True)

    # ---------- giảm nhiều món một lúc (PLAN-269) ----------

    def _promo_scope(self, scope: str) -> str:
        return {"all": "cả shop", "shop": "món shop tự bán"}.get(scope) or f"nguồn {label(scope)}"

    def _bulk_promo(self, scope: str, code: str) -> tuple[list[tuple[Product, int]], list[Product], int]:
        """(món giảm được + giá mới, món phải giữ giá thường, số món đang có đợt khác). Món theo giá thường."""
        rows, skipped, replaced = [], [], 0
        for shown in self.repo.list_products():
            own = shown.upstream_id is None
            if (shown.fill_for is not None or not shown.on_sale or self.stars.selected(shown.id)
                    or scope != "all" and scope != ("shop" if own else shown.supplier)):
                continue
            product, price = without_promo(shown), self._promo_typed_price(shown, code)
            if msg.promo_error(product, price) or (msg.sellable(shown) and not msg.sellable(self.repo.promo_preview(shown.id, code))):
                skipped.append(product)
                continue
            rows.append((product, price))
            replaced += shown.regular_price is not None
        return rows, skipped, replaced

    def show_promo_hub(self, chat_id: int, message_id: int | None) -> None:
        running = [p for p in self.repo.list_products(include_inactive=True) if p.regular_price]
        scopes = [button(label(code), f"kma:s:{code}") for code in self._supplier_codes() if self.fulfiller.selling(code)]
        scopes.append(button("🤝 Shop tự bán", "kma:s:shop"))
        self._show(chat_id, message_id, msg.admin_promo_hub(running), keyboard(
            [button("🔥 Giảm cả shop", "kma:s:all")], *[scopes[i:i + 2] for i in range(0, len(scopes), 2)],
            [button(f"⏹ Dừng tất cả ({len(running)} món)", "kma:x")] if running else [],
            [button("⬅️ Khuyến mãi", "akm")]))

    def _on_bulk_promo(self, chat_id: int, message_id: int | None, user: User, args: list[str]) -> str | None:
        """kma · kma:s:<phạm vi> chọn mức · g gõ mức · t:<phạm vi>:<mức> chọn giờ · v:…:<giờ> xem lại · y:…:<báo> chạy · x dừng hết."""
        action, scope = (args + ["", ""])[:2]
        if not action:
            self.show_promo_hub(chat_id, message_id)
            return None
        if action == "x":
            count = self.repo.clear_promos()
            logger.info("[Store] admin:%s dừng mọi khuyến mãi (%s món)", user.user_id, count)
            self.show_promo_hub(chat_id, message_id)
            return f"Đã dừng khuyến mãi {count} món, giá về như thường."
        if scope not in {"all", "shop", *self._supplier_codes()}:
            return "Không tìm thấy nguồn này."
        name = self._promo_scope(scope)
        back = [button("⬅️ Quay lại", f"kma:s:{scope}")]
        if action == "s":
            levels = [button(f"−{msg.percent(int(c[1:]))}", f"kma:t:{scope}:{c}") for c in msg.BULK_PRESETS]
            self._show(chat_id, message_id, f"🔥 Giảm bao nhiêu cho <b>{msg.esc(name)}</b>?", keyboard(
                levels[:3], levels[3:], [button("✍️ Mức khác", f"kma:g:{scope}")], [button("⬅️ Khuyến mãi", "kma")]))
            return None
        if action == "g":
            self._set_await(user.user_id, "bulk_promo", scope=scope)
            self._show(chat_id, message_id, msg.ask_bulk_promo(name), keyboard(back))
            return None
        code = args[2] if len(args) > 2 else ""
        if not code.startswith("p") or not msg.promo_code_ok(code):
            return "Mức giảm không hợp lệ."
        if action == "t":
            times = [button(msg.promo_hours(h), f"kma:v:{scope}:{code}:{h}") for h in msg.PROMO_HOURS]
            self._show(chat_id, message_id, f"🔥 Giảm {msg.percent(int(code[1:]))} · {msg.esc(name)}\n\nChạy trong bao lâu?",
                       keyboard(times[:3], times[3:], back))
            return None
        length = int(args[3]) if len(args) > 3 and args[3].isdigit() else 0
        if length not in msg.PROMO_HOURS:
            return "Thời gian không hợp lệ."
        rows, skipped, replaced = self._bulk_promo(scope, code)
        can_announce = any(msg.sellable(p) for p, _ in rows) and not self.shop_status().closed
        if action == "v":
            go = f"kma:y:{scope}:{code}:{length}"
            self._show(chat_id, message_id, msg.admin_bulk_promo(name, code, length, rows, skipped, replaced), keyboard(
                [button("🔥 Chạy + báo khách", f"{go}:1")] if can_announce else [],
                [button("✅ Chạy, không báo", f"{go}:0")] if rows else [], back))
            return None
        if action != "y" or not rows:
            return "Không món nào giảm được mức này."
        self.repo.set_promos([p.id for p, _ in rows], code, length)
        logger.info("[Store] admin:%s khuyến mãi %s: %s trong %s giờ, %s món", user.user_id, scope, code, length, len(rows))
        announce = can_announce and args[4:] == ["1"]
        if announce:
            ids = {p.id for p, _ in rows}
            text = msg.bulk_promo_announcement([p for p in self.repo.list_products() if p.id in ids and p.regular_price])
            if self.settings.channel_id:
                self.tg.send_message(self.settings.channel_id, text, {"inline_keyboard": [[
                    {"text": "🛒 Mua ngay", "url": f"https://t.me/{self.bot_username}?start=kenh"}]]})
            self.broadcast_executor.submit(self._broadcast, text, button("🛒 Xem sản phẩm", "shop"), "khuyến mãi", name)
        self.show_promo_hub(chat_id, message_id)
        return f"🔥 Đã giảm {len(rows)} món" + (", đang báo khách." if announce else ".")

    # ---------- mã giảm giá (PLAN-269) ----------

    def _on_own_price(self, chat_id: int, message_id: int | None, user: User, action: str, pid: int, args: list[int]) -> str | None:
        """Giá riêng cho một khách (PLAN-282). gr:<món, 0 = tất cả> danh sách · grf tìm món · grn chọn khách · grw:<khách> gõ giá
        · grs:<khách>:<giá>:<1 đơn?> lưu · gru:<khách> xem · grx:<khách> bỏ · grm:<khách> báo khách."""
        product = self.repo.get_product(pid) if pid else None
        self._clear_await(user.user_id)
        if action == "grf":
            self._set_await(user.user_id, "own_item")
            self._show(chat_id, message_id, "🎁 Gõ tên món, ví dụ <code>500$ claude</code>. Gõ /huy để thôi.",
                       keyboard([button("⬅️ Giá riêng", "a:gr:0")]))
            return None
        if pid and product is None:
            return "Không tìm thấy sản phẩm."
        if product and self.stars.selected(pid):
            return "Món này bán bằng Stars, chưa đặt giá riêng được."
        sources = self.repo.fill_sources(pid) if pid else []
        if action in {"gr", "grx"}:
            if action == "grx":
                self.repo.drop_own_price(args[0], pid)
                logger.info("[Store] admin:%s bỏ giá riêng món %s của khách %s", user.user_id, pid, args[0])
            rows = [p for p in self.repo.own_prices() if pid in (0, p.product_id)]
            self._show(chat_id, message_id, msg.admin_own_list(product, len(rows), sources), keyboard(
                *[[button(msg.own_button(self.repo.get_user(p.user_id), self.repo.get_product(p.product_id), p.price, p.once),
                          f"a:gru:{p.product_id}:{p.user_id}")] for p in rows[:30]],
                [button("➕ Thêm khách", f"a:grn:{pid}") if pid else button("➕ Đặt giá riêng", "a:grf:0")],
                [button("⬅️ Món này", f"a:p:{pid}") if pid else button("⬅️ Khách", "agc")]))
            return "Đã bỏ giá riêng." if action == "grx" else None
        if product is None:
            return "Không tìm thấy sản phẩm."
        back = [button("⬅️ Quay lại", f"a:gr:{pid}")]
        if action == "grn":
            self._set_await(user.user_id, "own_who", pid=pid)
            recent = self.repo.recent_users(8, self.settings.admin_ids)
            self._show(chat_id, message_id, msg.ask_own_who(product), keyboard(
                *[[button(u.label[:40], f"a:grw:{pid}:{u.user_id}")] for u in recent], back))
            return None
        target = self.repo.get_user(args[0])
        if target is None:
            return "Không tìm thấy khách."
        if action == "grw":
            self._set_await(user.user_id, "own_price", pid=pid, uid=target.user_id)
            self._show(chat_id, message_id, msg.ask_own_price(product, target, sources), keyboard(back))
            return None
        note = None
        if action == "grs":
            error = msg.own_price_error(product, args[1], sources)  # giá nguồn có thể đã đổi từ lúc mở màn này
            if error:
                return error.replace("<code>", "").replace("</code>", "")
            self.repo.set_own_price(target.user_id, pid, args[1], bool(args[2]))
            logger.info("[Store] admin:%s đặt giá riêng món %s cho khách %s: %s (1 đơn: %s)", user.user_id, pid, *args[:3])
            note = "Đã đặt giá riêng."
        own = self.repo.own_price(target.user_id, pid)
        if own is None:
            return "Giá riêng này đã dùng hoặc đã bỏ."
        if action == "grm":
            sent = self.tg.send_message(target.user_id, msg.own_price_told(product, own.price, own.once),
                                        keyboard([button("🛒 Mua ngay", f"p:{pid}")]))
            return "Đã báo khách." if sent else "Không gửi được, có thể khách đã chặn bot."
        self._show(chat_id, message_id, msg.admin_own(product, target, own.price, own.once, sources), keyboard(
            [button("📨 Báo khách", f"a:grm:{pid}:{target.user_id}")],
            [button("✍️ Đổi giá", f"a:grw:{pid}:{target.user_id}"), button("🗑 Bỏ giá riêng", f"a:grx:{pid}:{target.user_id}")],
            back))
        return note

    def _on_coupon(self, chat_id: int, message_id: int | None, user: User, args: list[str]) -> str | None:
        """cpn danh sách · n tạo · ok:<mã>:<mức>:<lượt>:<ngày>[:<món>] · o:… chọn món · p:…:<món> xem lại mã một món
        · v:<mã> xem · x:<mã> dừng."""
        action, code = (args + ["", ""])[:2]
        back = [button("⬅️ Mã giảm giá", "cpn")]
        if not action:
            coupons = self.repo.coupons()
            self._show(chat_id, message_id, msg.admin_coupons(coupons), keyboard(
                *[[button(msg.coupon_button(c), f"cpn:v:{c.code}")] for c in coupons[:20]],
                [button("➕ Tạo mã", "cpn:n")], [button("⬅️ Khuyến mãi", "akm")]))
            return None
        if action == "n":
            self._set_await(user.user_id, "new_coupon")
            self._show(chat_id, message_id, msg.ASK_NEW_COUPON, keyboard(back))
            return None
        note = None
        if action in {"ok", "o", "p"}:
            found = msg.parse_coupon(f"{code} 1% {args[3]} {args[4]}") if len(args) in (5, 6) else None
            if found is None or not msg.coupon_level_ok(args[2]):
                return "Mã không hợp lệ."
            only = int(args[5]) if len(args) == 6 else None
            if action == "o":
                self._set_await(user.user_id, "coupon_item", tail=":".join(args[1:5]))
                self._show(chat_id, message_id, msg.ASK_COUPON_ITEM, keyboard(back))
                return None
            if action == "p":
                product = self.repo.get_product(only) if only else None
                if product is None:
                    return "Không tìm thấy sản phẩm."
                self._clear_await(user.user_id)
                sources = self.repo.fill_sources(product.id)
                costs = [p.cost if p.cost is not None else p.shop_cost for p, _ in sources]
                price = max(coupon_price(product, 1, args[2]), min((c for c in costs if c is not None), default=0))
                self._show(chat_id, message_id, msg.admin_item_coupon_confirm(
                    code, args[2], found[2], found[3], product, price, sources), keyboard(
                    [button("✅ Tạo mã", f"cpn:ok:{':'.join(args[1:])}")], back))
                return None
            if self.repo.create_coupon(code, args[2], found[2], found[3], only) is None:
                return msg.COUPON_TAKEN
            logger.info("[Store] admin:%s tạo mã giảm giá %s", user.user_id, ":".join(args[1:]))
            note = f"Đã tạo mã {code}."
        elif action == "x":
            self.repo.stop_coupon(code)
            logger.info("[Store] admin:%s dừng mã giảm giá %s", user.user_id, code)
            note = f"Đã dừng mã {code}."
        coupon = self.repo.coupon(code)
        if coupon is None:
            return "Không tìm thấy mã."
        self._show(chat_id, message_id, msg.admin_coupon(coupon, self.repo.get_product(coupon.only) if coupon.only else None),
                   keyboard([button("⏹ Dừng mã", f"cpn:x:{code}")] if coupon.live else [], back))
        return note

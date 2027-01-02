"""Admin: nguồn hàng, danh sách món, một món nhiều nguồn, soát giá."""

from __future__ import annotations

import requests

from store import messages as msg
from store import price_check
from store.db import Product, User, without_promo
from store.screens.common import FILL_PAGE, PRICE_PAGE, PRODUCT_PAGE, button, keyboard, logger
from store.suppliers import FATCAT, label
from store.suppliers import icon as supplier_icon
from store.upstream import UpstreamError
from toolsauto.core.ai.use_cases import AIPurpose, AIUseCases


class Sources:
    # ---------- nguồn hàng: mọi nguồn dùng chung một bộ màn ----------
    # Callback spl:<nguồn>[:<việc>…]: (trống) tổng quan · l:<lọc>:<trang> danh sách món · price giá chung · own giá riêng ·
    # cap sổ vốn · capn ghi nạp · sync · on / off. <nguồn> = fatcat, tuno, hoặc shop (hàng shop tự bán, chỉ có danh sách).

    def _supplier_codes(self) -> list[str]:
        return [c for c in self.fulfiller.codes() if c != FATCAT or self.fulfiller.client is not None]

    def _supplier_stats(self, only: str | None = None) -> list[msg.SupplierStat]:
        codes = [only] if only else self._supplier_codes()
        products = self.repo.list_products(include_inactive=True)
        sales = self.repo.sales_by_product(30, exclude=self.settings.admin_ids)
        result = []
        for code in codes:
            mine = [p for p in products if p.supplier == code and p.upstream_id is not None]
            groups = self._group_products(mine)
            wallet = self._upstream_balance(code)
            sold = [sales[p.id] for p in mine if p.id in sales]
            revenue = sum(s[1] for s in sold)
            result.append(msg.SupplierStat(
                code=code, on=self.fulfiller.selling(code), balance=wallet,
                selling=len(groups["s"]), out=len(groups["o"]), hidden=len(groups["h"]), stopped=len(groups["x"]),
                waiting=self.repo.waiting_summary(code), orders=self.repo.supplier_pending(code),
                low=sum(1 for p in groups["s"] if self.restocking(p, {code: wallet})),
                synced=self.repo.last_synced(code), capital=self.repo.capital_total(code),
                capital_count=self.repo.capital_count(code), used=self.repo.supplier_cost(code),
                sold30=sum(s[0] for s in sold), revenue30=revenue, profit30=revenue - sum(s[2] for s in sold)))
        return result

    @staticmethod
    def _group_products(products: list[Product]) -> dict[str, list[Product]]:
        """Chia món theo tab: s còn bán · o hết hàng · h đang ẩn · x nguồn ngừng. Trong tab xếp theo danh mục."""
        groups: dict[str, list[Product]] = {key: [] for key in msg.PRODUCT_FILTERS}
        for p in sorted(products, key=lambda p: (msg.CATEGORIES.index(msg.category_of(p.name)), p.name.lower())):
            key = "x" if not p.available else "h" if not p.active else "s" if p.contact_only or p.stock > 0 else "o"
            groups[key].append(p)
        return groups

    def _on_supplier(self, chat_id: int, message_id: int, user: User, parts: list[str]) -> str | None:
        code, action = parts[1], parts[2] if len(parts) > 2 else ""
        if action == "l" and code == "shop" or code in self._supplier_codes() and action == "l":
            self.show_product_list(chat_id, message_id, code, parts[3], int(parts[4]))
            return None
        if code not in self._supplier_codes():
            return "Nguồn này chưa có khoá trong .env."
        if action == "price":
            self.show_markup(chat_id, message_id, code)
            return None
        if action == "own":
            self.show_markup_products(chat_id, message_id, code)
            return None
        if action == "cap":
            self.show_capital(chat_id, message_id, code)
            return None
        if action == "capn":
            self._set_await(user.user_id, "capital", supplier=code)
            self._show(chat_id, message_id, msg.ask_capital(label(code)),
                       keyboard([button("⬅️ Quay lại", f"spl:{code}:cap")]))
            return None
        note = None
        if action in {"on", "off"} and code != FATCAT:
            self.fulfiller.set_enabled(code, action == "on")
            logger.info("[Store] admin %s %s nguồn %s", user.user_id, "bật" if action == "on" else "tắt", code)
            note = f"Đã tắt nguồn {label(code)}."
        if action in {"on", "sync"}:
            if not self.fulfiller.selling(code):
                return "Nguồn đang tắt."
            error = self._sync_supplier(code)
            note = f"Chưa đọc được {label(code)}: {error}" if error else (
                "Đã bật. Đặt giá chung rồi mở món muốn bán." if action == "on" else "Đã đồng bộ.")
        self.show_supplier(chat_id, message_id, code)
        return note

    def _sync_supplier(self, code: str) -> str | None:
        """Đồng bộ một nguồn theo lệnh admin. Trả lý do lỗi, None là xong."""
        try:
            if code == FATCAT:
                self.sync_upstream()
            else:
                self._after_sync(self.fulfiller.sync_extra(code)[0])
        except UpstreamError as exc:
            return str(exc)
        return None

    def show_supplier(self, chat_id: int, message_id: int | None, code: str) -> None:
        x = self._supplier_stats(code)[0]
        rows = [
            [button(f"📋 Món ({x.selling + x.out + x.hidden})", f"spl:{code}:l:{'s' if x.selling else 'h'}:0"),
             button("💲 Giá bán", f"spl:{code}:price")],
            [button("🔄 Đồng bộ", f"spl:{code}:sync"), button("🏦 Sổ vốn", f"spl:{code}:cap")],
            [button("⏸ Tắt nguồn", f"spl:{code}:off")] if code != FATCAT else [],
        ] if x.on else [[button("▶️ Bật nguồn", f"spl:{code}:on"), button("🏦 Sổ vốn", f"spl:{code}:cap")]]
        self._show(chat_id, message_id, msg.admin_supplier(x), keyboard(*rows, [button("⬅️ Hàng hoá", "agp")]))

    def show_product_list(self, chat_id: int, message_id: int | None, code: str, selected: str, page: int) -> None:
        """Danh sách món của một nguồn (hoặc hàng shop tự bán), chia tab và trang."""
        own = code == "shop"
        groups = self._group_products([p for p in self.repo.list_products(include_inactive=True)
                                       if (p.upstream_id is None if own else p.supplier == code and p.upstream_id is not None)])
        selected = selected if selected in groups else "s"
        counts = {key: len(items) for key, items in groups.items()}
        pages = max((counts[selected] + PRODUCT_PAGE - 1) // PRODUCT_PAGE, 1)
        page = min(max(page, 0), pages - 1)
        tabs = [button(f"• {title} {counts[key]} •" if key == selected else f"{title} {counts[key]}", f"spl:{code}:l:{key}:0")
                for key, title in msg.PRODUCT_FILTERS.items() if counts[key] or key == selected]
        turn = [button("◀️ Trước", f"spl:{code}:l:{selected}:{page - 1}")] if page else []
        turn += [button("Sau ▶️", f"spl:{code}:l:{selected}:{page + 1}")] if page < pages - 1 else []
        title = "SHOP TỰ BÁN" if own else f"{supplier_icon(code)} {label(code).upper()}"
        whys = self.repo.hidden_why() if selected == "h" else {}
        self._show(chat_id, message_id, msg.admin_product_list(title, counts, selected, page, pages), keyboard(
            tabs[:2], tabs[2:],
            *[[button(msg.list_product_button(p, selected, whys.get(p.id, "")), f"a:p:{p.id}", msg.icon_id(p.name))]
              for p in groups[selected][page * PRODUCT_PAGE:(page + 1) * PRODUCT_PAGE]],
            turn,
            [button("➕ Thêm món", "apn")] if own else [],
            [button("⬅️ Hàng hoá", "agp") if own else button(f"⬅️ {label(code)}", f"spl:{code}")],
        ))

    def find_product(self, chat_id: int, user: User, text: str) -> None:
        """Tìm trong mọi nguồn, kể cả món đang ẩn. Giữ chế độ tìm để gõ tiếp tên khác."""
        found = msg.find_products(self.repo.list_products(include_inactive=True), text)
        self._set_await(user.user_id, "find")
        self._show(chat_id, None, msg.admin_found(text, len(found)), keyboard(
            *[[button(msg.found_product_button(p), f"a:p:{p.id}")] for p in found[:msg.FIND_MAX]],
            [button("⬅️ Hàng hoá", "agp")]))

    # ---------- một món, nhiều nguồn (PLAN-258) ----------

    def show_fill(self, chat_id: int, message_id: int | None, main_id: int) -> None:
        sources = self.repo.fill_sources(main_id)
        if not sources:
            self._show(chat_id, message_id, "Không tìm thấy sản phẩm.", keyboard([button("⬅️ Hàng hoá", "agp")]))
            return
        main = sources[0][0]
        margin, own = self.repo.fill_margin(main_id)
        suggested = [b for m, b in self.repo.fill_suggestions() if m.id == main_id]
        rows = [[button(f"✖️ Gỡ {label(p.supplier)}: {p.name[:28]}", f"a:fu:{p.id}")] for p, _ in sources[1:]]
        rows += [[button(f"➕ Gắn {label(b.supplier)}: {b.name[:28]}", f"a:fa:{main_id}:{b.id}")] for b in suggested]
        self._show(chat_id, message_id, msg.admin_fill(main, sources, margin, own), keyboard(
            *rows,
            [button("💵 Lãi tối thiểu", f"a:fm:{main_id}")],
            [button("⬅️ Món này", f"a:p:{main_id}"), button("🔁 Ghép nguồn", "afg")],
        ))

    # ---------- soát giá (PLAN-259) ----------

    def _price_items(self) -> list[price_check.Item]:
        return [price_check.Item(p.id, p.name, p.price) for p in map(without_promo, self.repo.list_products()) if p.stock > 0]

    def price_issues(self) -> list[price_check.Issue]:
        """Đường thường: luật soát + bỏ cặp AI đã phán là hai món khác (đọc cache, không gọi AI)."""
        issues = price_check.check(self._price_items())
        different = {key for i in issues if i.kind == "trung" and len(i.items) == 2
                     and self.repo.get_state(f"price_ai:{(key := price_check.pair_key(i.items))}") == "diff"}
        return price_check.prune(issues, different)

    def _price_generate(self, prompt: str) -> str:
        """Cổng chung (Xingchi → 9Router → Gemini) trước; cả chuỗi tịt thì nhờ Muse đỡ."""
        call = self.chat_generate or (lambda p: AIUseCases.generate_text(p, purpose=AIPurpose.GENERIC))
        try:
            raw, _meta = call(prompt)
        except Exception:
            logger.exception("[Store] soát giá: cổng AI chung lỗi")
            raw = ""
        return raw if (raw or "").strip() else self._muse_generate(prompt)

    def _muse_generate(self, prompt: str) -> str:
        """Hỏi Muse (muse2api chạy trong máy, tài khoản của anh). Chậm hơn nên chỉ dùng khi cổng chung tịt."""
        if self.chat_generate is not None:  # test: không gọi mạng
            return ""
        import toolsauto.config as ts_config
        try:
            with open(ts_config.MUSE2API_KEY_FILE, encoding="utf-8") as f:
                key = f.read().strip()
            r = requests.post(f"{ts_config.MUSE2API_URL}/v1/chat/completions",
                              headers={"Authorization": f"Bearer {key}"},
                              json={"model": "muse-chat", "messages": [{"role": "user", "content": prompt}]},
                              timeout=90)
            r.raise_for_status()
            return str((r.json().get("choices") or [{}])[0].get("message", {}).get("content") or "")
        except Exception:
            logger.exception("[Store] soát giá: hỏi Muse lỗi")
            return ""

    def refresh_price_ai(self) -> None:
        """Hỏi AI cho cặp «cùng món» chưa có phán đoán, nhớ vào state. Chỉ gọi sau đồng bộ, không ở đường thường."""
        for issue in price_check.check(self._price_items()):
            if issue.kind != "trung" or len(issue.items) != 2:
                continue
            key = price_check.pair_key(issue.items)
            if self.repo.get_state(f"price_ai:{key}") is not None:
                continue
            try:
                verdict = price_check.read_verdict(self._price_generate(
                    price_check.judge_prompt(issue.items[0].name, issue.items[1].name)))
            except Exception:
                logger.exception("[Store] soát giá: hỏi AI lỗi")
                continue  # để nguyên, lần đồng bộ sau hỏi lại
            if verdict is not None:
                self.repo.set_state(f"price_ai:{key}", "same" if verdict else "diff")

    def show_price_issues(self, chat_id: int, message_id: int | None) -> None:
        issues = self.price_issues()[:PRICE_PAGE]
        ids = list(dict.fromkeys(x.id for issue in issues for x in issue.items))
        names = {x.id: x.name for issue in issues for x in issue.items}
        rows = [[button(f"#{i} {names[i][:32]}", f"a:p:{i}")] for i in ids]
        self._show(chat_id, message_id, msg.admin_price_issues(issues), keyboard(*rows, [button("⬅️ Hàng hoá", "agp")]))

    def alert_price_issues(self) -> None:
        """Sau mỗi lượt đồng bộ: có chỗ giá lệch mới thì báo admin một lần (đổi danh sách mới báo lại)."""
        self.refresh_price_ai()  # chỉ hỏi AI ở đây; đường thường đọc lại cache
        issues = self.price_issues()
        sig = price_check.signature(issues)
        if sig == self.repo.get_state("price_check_sig"):
            return
        self.repo.set_state("price_check_sig", sig)
        if issues:
            self.notify_admins(msg.admin_price_alert(len(issues)), keyboard([button("⚠️ Xem giá lệch", "apc")]))

    def show_fill_pairs(self, chat_id: int, message_id: int | None) -> None:
        pairs = self.repo.fill_suggestions()[:FILL_PAGE]
        rows = [[button(f"✅ Duyệt {n}", f"a:fa:{m.id}:{b.id}"), button(f"🚫 Bỏ {n}", f"a:fn:{m.id}:{b.id}")]
                for n, (m, b) in enumerate(pairs, 1)]
        if len(pairs) > 1:
            rows.append([button(f"✅ Duyệt cả {len(pairs)} cặp", "afy")])
        self._show(chat_id, message_id, msg.admin_fill_pairs(pairs), keyboard(*rows, [button("⬅️ Hàng hoá", "agp")]))

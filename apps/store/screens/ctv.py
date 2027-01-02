"""Admin: cộng tác viên."""

from __future__ import annotations

from store import messages as msg
from store.db import Product, User, ctv_price, for_ctv, without_promo
from store.screens.common import PRODUCT_PAGE, button, keyboard, logger


class Ctv:
    # ---------- cộng tác viên (PLAN-231) ----------
    # ctvp:<trang> món · a:cp:<món> · a:cps:<món>:<mã mức, x = bỏ> · a:cpx:<món> gõ giá.
    # ctv danh sách · ctvn thêm · a:cv:<khách> · a:cvs:<khách>:<bps> đặt mức (0 = dừng) · a:cvx gõ mức · a:cvn từ chối.

    @staticmethod
    def _ctv_levels(user: User) -> list[list[dict]]:
        levels = [button(f"• {msg.percent(b)} •" if b == user.ctv_bps else f"Giảm {msg.percent(b)}", f"a:cvs:{user.user_id}:{b}")
                  for b in msg.CTV_PRESETS]
        return [levels, [button("✍️ Mức khác", f"a:cvx:{user.user_id}")]]

    def show_ctv_list(self, chat_id: int, message_id: int | None) -> None:
        rows = self.repo.ctv_list()
        self._show(chat_id, message_id, msg.admin_ctv_list(rows, f"https://t.me/{self.bot_username}?start=ctv"), keyboard(
            *[[button(msg.ctv_button(u, stats), f"a:cv:{u.user_id}")] for u, stats in rows[:50]],
            [button("💲 Giá CTV từng món", "ctvp:0"), button("📈 Mốc tự nâng", "ctvt")], [button("➕ Thêm CTV", "ctvn")], [button("⬅️ Khách", "agc")]))

    def show_ctv(self, chat_id: int, message_id: int | None, target: User) -> None:
        floored = [p for p in (for_ctv(without_promo(p), target.ctv_bps) for p in self.repo.list_products())
                   if p.list_price and p.price <= max(p.cost or 0, p.shop_cost or 0)]
        stats, tiers, auto = self.repo.buyer_stats(target.user_id), self.repo.ctv_tiers(), self._ctv_auto(target.user_id)
        note = ""
        if target.ctv_bps and tiers:
            ahead = msg.next_tier(tiers, stats["revenue"], target.ctv_bps)
            note = "\n📈 Tự nâng: " + ("tắt" if not auto else f"còn {msg.vnd(ahead[0])} nữa lên {msg.percent(ahead[1])}" if ahead
                                      else "đã ở mức cao nhất")
        self._show(chat_id, message_id, msg.admin_ctv(target, stats, floored, note), keyboard(
            *self._ctv_levels(target),
            [button("📈 Tự nâng: Bật" if auto else "📈 Tự nâng: Tắt", f"a:cva:{target.user_id}")] if target.ctv_bps and tiers else [],
            [button("🧾 Xem đơn", f"a:cvo:{target.user_id}")],
            [button("⏹ Dừng làm CTV", f"a:cvs:{target.user_id}:0")] if target.ctv_bps else [],
            [button("⬅️ Cộng tác viên", "ctv")]))

    def _ctv_auto(self, user_id: int) -> bool:
        return self.repo.get_state(f"ctv_noauto:{user_id}") is None

    def show_ctv_tiers(self, chat_id: int, message_id: int | None) -> None:
        tiers = self.repo.ctv_tiers()
        products = [without_promo(p) for p in self.repo.list_products()]
        at_cost = [(bps, sum(1 for p in products if not p.ctv_rule and msg.ctv_floor(p)
                             and ctv_price(p, bps) <= msg.ctv_floor(p))) for _, bps in tiers]
        self._show(chat_id, message_id, msg.admin_ctv_tiers(tiers, at_cost), keyboard(
            *[[button(msg.tier_button(t), f"a:cvd:{t[0]}")] for t in tiers],
            [button("➕ Thêm / đổi mốc", "ctvta")] if len(tiers) < msg.CTV_MAX_TIERS else [],
            [button("⬅️ Cộng tác viên", "ctv")]))

    def check_ctv_levels(self) -> int:
        """Vòng nền: CTV đạt mốc doanh thu 30 ngày thì nâng mức, báo CTV và admin. Không bao giờ hạ. Trả số người được nâng."""
        tiers = self.repo.ctv_tiers()
        if not tiers:
            return 0
        raised = 0
        for user, stats in self.repo.ctv_list():
            bps = msg.tier_for(tiers, stats["revenue"])
            if bps <= user.ctv_bps or not self._ctv_auto(user.user_id) or not self.repo.raise_ctv(user.user_id, user.ctv_bps, bps):
                continue
            raised += 1
            logger.info("[Store] tự nâng CTV %s: %s → %s bps", user.user_id, user.ctv_bps, bps)
            self.notify_admins(msg.admin_ctv_raised(user, user.ctv_bps, bps, stats["revenue"]),
                               keyboard([button("🤝 Xem CTV", f"a:cv:{user.user_id}")]))
            try:
                self.tg.send_message(user.user_id, msg.ctv_raised(bps), keyboard([button("🛒 Mua hàng", "shop")]))
            except Exception:
                logger.warning("[Store] báo CTV %s lên mức lỗi", user.user_id)
        return raised

    def show_ctv_products(self, chat_id: int, message_id: int | None, page: int) -> None:
        products = [without_promo(p) for _, items in msg.by_category(self.repo.list_products()) for p in items]
        pages = max((len(products) + PRODUCT_PAGE - 1) // PRODUCT_PAGE, 1)
        page = min(max(page, 0), pages - 1)
        turn = [button("◀️ Trước", f"ctvp:{page - 1}")] if page else []
        turn += [button("Sau ▶️", f"ctvp:{page + 1}")] if page < pages - 1 else []
        self._show(chat_id, message_id, msg.admin_ctv_products(
            len(products), sum(1 for p in products if p.ctv_rule), page, pages), keyboard(
            *[[button(msg.ctv_product_button(p, ctv_price(p, 1)), f"a:cp:{p.id}", msg.icon_id(p.name))]
              for p in products[page * PRODUCT_PAGE:(page + 1) * PRODUCT_PAGE]],
            turn, [button("⬅️ Cộng tác viên", "ctv")]))

    def show_ctv_product(self, chat_id: int, message_id: int | None, product: Product) -> None:
        product = without_promo(product)
        pid = product.id
        prices = [("Mọi CTV", ctv_price(product, 1))] if product.ctv_rule else [
            (f"CTV mức {msg.percent(b)}", ctv_price(product, b)) for b in msg.CTV_PRESETS]
        levels = [button(("• {} •" if code == product.ctv_rule else "{}").format("−" + msg.percent(int(code[1:]))), f"a:cps:{pid}:{code}")
                  for code in msg.CTV_PRODUCT_PRESETS]
        self._show(chat_id, message_id, msg.admin_ctv_product(product, prices), keyboard(
            levels, [button("✍️ Gõ giá CTV", f"a:cpx:{pid}"), button("🚫 Không giảm", f"a:cps:{pid}:p0")],
            [button("↩️ Theo mức từng người", f"a:cps:{pid}:x")] if product.ctv_rule else [],
            [button("📋 Món khác", "ctvp:0"), button("⬅️ Về món này", f"a:p:{pid}")]))

    def set_ctv(self, chat_id: int, message_id: int | None, user_id: int, bps: int, by: str) -> str:
        before = self.repo.get_user(user_id)
        if before is None:
            return "Không tìm thấy khách."
        target = self.repo.set_ctv(user_id, bps)
        # Anh chủ động để thấp hơn mốc họ đã đạt: tắt tự nâng, kẻo vòng nền nâng lại ngay. Lần duyệt đầu thì không.
        held = 0 < bps < msg.tier_for(self.repo.ctv_tiers(), self.repo.buyer_stats(user_id)["revenue"]) and before.ctv_bps > 0
        if held:
            self.repo.set_state(f"ctv_noauto:{user_id}", "1")
        elif not bps:
            self.repo.delete_state(f"ctv_noauto:{user_id}")
        self.show_ctv(chat_id, message_id, target)
        if before.ctv_bps == bps:
            return "Mức này đang dùng rồi."
        logger.info("[Store] %s đổi mức CTV của %s: %s → %s bps", by, user_id, before.ctv_bps, bps)
        self.tg.send_message(user_id, msg.ctv_welcome(bps) if bps else msg.CTV_ENDED, keyboard([button("🛒 Mua hàng", "shop")]))
        return f"Đã đặt giảm {msg.percent(bps)}, bot đã báo CTV." + (" Đã tắt tự nâng cho người này." if held else "") if bps else "Đã dừng, bot đã báo khách."

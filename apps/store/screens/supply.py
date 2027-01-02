"""Đồng bộ nguồn, mở món thay khi hết, hàng dự trữ, báo khách chờ."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from pathlib import Path

from store import fill, reserve
from store import messages as msg
from store.db import UNOPENED_TOLD, Product, User
from store.screens.common import ANNOUNCE_GAP_SEC, button, keyboard, logger
from store.suppliers import FATCAT, LABELS, label
from store.upstream import UpstreamError


class Supply:
    def _supply_goods(self, chat_id: int, user: User, pending: dict, text: str) -> None:
        """Admin gửi hàng của đơn chưa rõ kết quả (mỗi dòng một món): đủ số thì giao ngay cho khách."""
        order = self.repo.get_order(pending["oid"])
        items = [line.strip() for line in text.splitlines() if line.strip()]
        if order is None or self.repo.unclear_call(pending["oid"]) is None:
            self._clear_await(user.user_id)
            self.tg.send_message(chat_id, "Đơn này đã xử lý rồi.")
            return
        if len(items) != order.quantity:
            self.tg.send_message(chat_id, f"Đơn cần đúng {order.quantity} dòng, anh vừa gửi {len(items)} dòng. "
                                          "Chưa giao gì. Gửi lại, hoặc /huy để thôi.")
            return
        self._clear_await(user.user_id)
        done, newly = self.fulfiller.supply_unclear(order.id, items)
        if newly:
            self.report_resolved(done, None, done.user_id, None)
        self.tg.send_message(chat_id, f"✅ Đã giao đơn {order.ref} cho khách." if newly else "Đơn này đã xử lý rồi.")

    def notify_auto_capital(self) -> None:
        """Báo admin các dòng sổ vốn bot vừa tự ghi (kể cả do tiến trình API ghi). Mỗi dòng báo một lần."""
        last = int(self.repo.get_state("auto_capital_notified") or 0)
        for row in self.repo.auto_capital_after(last):
            buttons = [button("🗑 Xoá dòng này", f"a:vd:{row['id']}")]
            if row["amount"] < 0:
                buttons.insert(0, button("➖ Là bù khách", f"a:vx:{row['id']}"))
            self.notify_admins(msg.admin_auto_capital(row, self._upstream_balance(row["supplier"]),
                                                      label(row["supplier"])), keyboard(buttons),
                               quiet=row["amount"] > 0)
            self.repo.set_state("auto_capital_notified", str(row["id"]))

    def sync_upstream(self) -> tuple[int, int | None]:
        """Đồng bộ FatCat và đăng kênh món vừa có thêm hàng. Trả (số món FatCat, số dư ví FatCat)."""
        restocked, balance = self.fulfiller.sync()
        self._after_sync(restocked)
        count = sum(1 for p in self.repo.list_products(include_inactive=True)
                    if p.upstream_id is not None and p.supplier == FATCAT and p.available)
        self.alert_low_funds(balance)
        return count, balance

    def sync_extras(self) -> None:
        """Đồng bộ các nguồn thêm đang bật, mỗi nguồn độc lập. Nguồn tắt hoặc mất khoá thì món của nó không được bán."""
        for code in LABELS:
            if code == FATCAT:
                continue
            if not self.fulfiller.enabled(code):
                self.repo.hide_supplier(code)
                continue
            try:
                self._after_sync(self.fulfiller.sync_extra(code)[0])
            except UpstreamError as exc:
                logger.warning("[Store] đồng bộ %s lỗi: %s", label(code), exc)
            except Exception:
                logger.exception("[Store] đồng bộ %s lỗi", label(code))
        try:
            self.offer_unopened()
        except Exception:
            logger.exception("[Store] báo món chưa mở bán lỗi")
        try:
            self.swap_sold_out()
        except Exception:
            logger.exception("[Store] đổi món thay lỗi")

    def swap_sold_out(self) -> None:
        """PLAN-291: món hết hàng thì mở món cùng loại ở nguồn khác; món cũ có lại thì cất. Báo admin kèm nút quyết."""
        todo = self.standin.run()
        for main, product in todo.opens:
            logger.info("[Store] món #%s hết hàng, mở món thay #%s", main.id, product.id)
            self.notify_admins(msg.standin_opened(main, product), keyboard(
                [button("📌 Giữ bán luôn", f"sti:{product.id}:k"), button("🙈 Ẩn, đừng tự mở", f"sti:{product.id}:n")]), quiet=True)
        for product in todo.closes:
            logger.info("[Store] cất món thay #%s", product.id)
            self.notify_admins(msg.standin_closed(product), quiet=True)

    def _on_standin(self, chat_id: int, message_id: int, product_id: int, keep: bool) -> str | None:
        product = self.repo.get_product(product_id)
        if product is None or not (self.standin.keep(product_id) if keep else self.standin.refuse(product_id)):
            return "Món này không còn là món thay nữa."
        self._show(chat_id, message_id, msg.standin_decided(product, keep), keyboard([button("⚙️ Quản lý món", f"a:p:{product_id}")]))
        return None

    def _unopened_plan(self, products: list[Product]) -> list[tuple[Product, Product | None]]:
        """Món trùng món đang bán thì ghép làm dự phòng (một món một giá), còn lại mở bán riêng."""
        mains = {b.id: m for m, b in self.repo.fill_suggestions()}
        return [(p, mains.get(p.id)) for p in products]

    def offer_unopened(self) -> None:
        """Có món đang ẩn mà bán được ngay: nhắn admin một tin, một nút làm hết. Admin khỏi phải vào dò tab «Đang ẩn»."""
        items = self._unopened_plan(self.repo.unopened()[:msg.UNOPENED_MAX])
        if not items:
            return
        ids = [p.id for p, _ in items]
        batch = str(int(time.time()))
        self.repo.set_state(f"unopened:{batch}", ",".join(map(str, ids)))
        sent = self.notify_admins(msg.admin_unopened(items), keyboard(
            [button(f"✅ Làm cả {len(ids)} món", f"uno:{batch}:y")], [button("🙈 Để ẩn hết", f"uno:{batch}:n")]))
        if not sent:
            self.repo.delete_state(f"unopened:{batch}")
            return  # Telegram lỗi: vòng sau gửi lại
        for product_id in ids:
            self.repo.set_state(f"{UNOPENED_TOLD}{product_id}", batch)

    def _on_unopened(self, chat_id: int, message_id: int, user: User, batch: str, yes: bool) -> str | None:
        ids = {int(x) for x in (self.repo.get_state(f"unopened:{batch}") or "").split(",") if x}
        if not ids:
            return "Tin này đã xử lý rồi."
        self.repo.delete_state(f"unopened:{batch}")
        # Đọc lại kho lúc bấm: giá và tồn có thể đã đổi từ lúc gửi tin.
        items = self._unopened_plan([p for p in self.repo.unopened(told=True) if p.id in ids])
        opened = paired = 0
        for product, main in items:
            if not yes:
                self.repo.update_product(product.id, active=False, why="admin chọn để ẩn")
            elif main:
                paired += self.repo.link_fill(main.id, product.id) is None
            else:
                self.repo.update_product(product.id, active=True)
                opened += 1
        logger.info("[Store] admin:%s món đang ẩn: mở %d, ghép %d, để ẩn %d", user.user_id, opened, paired, 0 if yes else len(items))
        text = msg.admin_unopened_done(opened, paired, len(ids) - opened - paired) if yes else f"🙈 Để ẩn {len(items)} món, bot không nhắc lại."
        self._show(chat_id, message_id, text, keyboard([button("⬅️ Hàng hoá", "agp")]))
        return None

    def _after_sync(self, restocked: list[tuple[Product, int]]) -> None:
        self.notify_auto_capital()
        try:
            self.alert_price_issues()
        except Exception:
            logger.exception("[Store] soát giá lỗi")
        self.broadcast_executor.submit(self._tell_waiters_safely)  # cùng luồng với tin «hàng mới» và chạy trước nó
        self._announce_restocked(restocked)

    def _tell_waiters_safely(self) -> None:
        try:
            self.tell_waiters()
        except Exception:
            logger.exception("[Store] báo khách hẹn món lỗi")

    def _announce_restocked(self, restocked: list[tuple[Product, int]]) -> None:
        """Báo khách món vừa có hàng lại, mỗi món tối đa một lần trong ANNOUNCE_GAP_SEC. Nhiều món thì gộp một tin."""
        fresh: list[tuple[int, int]] = []
        now = time.time()
        if self.shop_status().closed:
            restocked = []  # đang nghỉ: không báo «hàng mới về» (khách bấm vào cũng không mua được)
        for product, added in restocked:
            before = product.stock - added
            if not product.on_sale or (added < self.settings.restock_announce_min and before > 0):
                continue
            last = float(self.repo.get_state(f"announced:{product.id}") or 0)
            if now - last < ANNOUNCE_GAP_SEC:
                continue
            fresh.append((product.id, added))
        if fresh:
            self.announce_restocks(fresh)
        for product_id, _ in fresh:
            self.repo.set_state(f"announced:{product_id}", str(now))

    # ---------- hàng dự trữ (PLAN-267) ----------

    def check_reserve(self) -> None:
        """Vòng nền: nhập file mới trong thư mục dự trữ, giao cho đơn đang chờ nạp ví, báo khách nếu món vừa có lại hàng."""
        root = Path(self.settings.reserve_dir) if self.settings.reserve_dir else None
        results = []
        try:
            if root is not None and root.parent.is_dir():  # ổ D chưa gắn thì thôi, không tạo thư mục giả trong WSL
                root.mkdir(exist_ok=True)
                empty = {p.id for p in self.repo.list_products() if p.stock <= 0}
                self._mirror_reserve(root)  # trước khi bán thêm: tài khoản admin vừa kéo sang LOI-NGUNG-BAN phải ngừng ngay
                results = reserve.scan(self.repo, root)
                if results:
                    self._mirror_reserve(root)
        except OSError as exc:
            logger.warning("[Store] không đọc được thư mục dự trữ: %s", type(exc).__name__)
        fresh: dict[int, int] = {}
        for item in results:
            if isinstance(item, reserve.Refused):
                if item not in self._reserve_told and self.notify_admins(msg.reserve_refused(item.file, item.reason)):
                    self._reserve_told.add(item)
                continue
            logger.info("[Store] dự trữ: nhập %s món, bỏ %s, món #%s", item.added, item.skipped, item.product_id)
            fresh[item.product_id] = fresh.get(item.product_id, 0) + item.added
            self.notify_admins(msg.reserve_imported(self.repo.get_product(item.product_id), item.file, item.added,
                                                    item.skipped), quiet=True)
        self.serve_waiting()  # khách đã trả tiền từ trước nhận hàng trước khi báo cho người khác
        products = [self.repo.get_product(i) for i, added in fresh.items() if added and i in empty]
        self._announce_restocked([(p, p.stock) for p in products if p.stock > 0])
        self._warn_expired_reserve()

    def _mirror_reserve(self, root: Path) -> None:
        stopped = [item["product_id"] for item in reserve.mirror(self.repo, root)]
        if stopped:
            logger.info("[Store] dự trữ: admin ngừng bán %s tài khoản qua thư mục", len(stopped))
            self.notify_admins(msg.reserve_stopped([(self.repo.get_product(i), stopped.count(i)) for i in dict.fromkeys(stopped)]))

    def _warn_expired_reserve(self) -> None:
        """Hàng dự trữ quá hạn bảo hành của nguồn (theo tên món): báo admin một lần cho mỗi đợt hàng."""
        old: dict[int, list[int]] = {}
        now = datetime.now(timezone.utc)
        for item in self.repo.reserve_items():
            warranty = fill.warranty_hours(item["name"])
            if warranty and (now - datetime.fromisoformat(item["added_at"])).total_seconds() >= warranty * 3600:
                old.setdefault(item["product_id"], []).append(item["id"])
        for product_id, ids in old.items():
            key = f"reserve_expired:{product_id}"
            if max(ids) <= int(self.repo.get_state(key) or 0):
                continue
            product = self.repo.get_product(product_id)
            if self.notify_admins(msg.reserve_expired(product, len(ids), fill.warranty_hours(product.name)),
                                  keyboard([button("🗑 Gỡ dự trữ", f"a:sx:{product_id}"), button("📦 Xem món", f"a:p:{product_id}")])):
                self.repo.set_state(key, str(max(ids)))

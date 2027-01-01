"""Lấy hàng FatCat cho đơn đang chờ và đồng bộ danh sách sản phẩm. Bot và API dùng chung.

Một đơn FatCat: bot trừ tiền khách và ghi đơn 'pending' trước (db.buy), rồi mới gọi FatCat.
- FatCat giao đủ/thiếu → complete_upstream (thiếu thì hoàn phần thiếu).
- FatCat báo 402 (ví shop thiếu) → wait_for_funds: đơn chờ admin nạp ví rồi lấy lại (request_id mới).
- FatCat từ chối chắc chắn khác → fail_upstream (hoàn đủ).
- Biết trước ví thiếu (db.buy) → đơn tạo ở trạng thái chờ ví, không gọi FatCat; release_waiting mở lại khi ví đủ.
- Chưa rõ (timeout, 202, 5xx…) → để nguyên 'pending'; luồng nền gọi lại cùng request_id tới khi rõ.

Nguồn thêm (PLAN-230, vd TunoShop) không có mã chống mua trùng: mỗi đơn gửi lệnh mua đúng một lần, đọc ví trước và
sau. Không chắc kết quả thì đơn dừng ở 'unclear' chờ admin, không tự mua lại và không tự hoàn tiền.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime, timezone

from store import pricing
from store.db import Order, Product, StoreRepository
from store.pricing import Markup, PriceRow
from store.stars_ledger import observe_vendor_balance
from store.suppliers import (EXTRA_ID_BASE, FATCAT, FRESH_DESCRIPTION, IDEMPOTENT, Supplier, funds_key, label, markup_key,
                             on_key)
from store.tp import request_id
from store.tuno import NotSent, order_code
from store.upstream import DELIVERED, PENDING, REJECTED, BuyResult, FatCatClient, UpstreamError, retail_price

logger = logging.getLogger("store")



def upgraded_item(customer_input: str | None) -> str:
    """Nội dung «hàng» của món nâng chính chủ: nguồn làm thẳng trên tài khoản khách nên không có gì để gửi."""
    tail = ("Mở hộp thư (cả mục Spam), có lời mời thì bấm chấp nhận." if "@" in (customer_input or "")
            else "Đăng xuất rồi đăng nhập lại để thấy gói mới.")
    return f"Đã nâng cấp xong cho {customer_input}. {tail}"


def _charged(call: dict) -> int | None:
    """Số tiền nguồn đã trừ cho lượt mua: theo đơn mới trong lịch sử ví, không có thì theo chênh lệch số dư."""
    orders, before, after = call.get("orders") or [], call.get("before"), call.get("after")
    if len(orders) == 1:
        return orders[0][1]
    return before - after if before is not None and after is not None and before > after else None


class Fulfiller:
    def __init__(self, repo: StoreRepository, client: FatCatClient | None, discount_bps: int = 200,
                 extras: Iterable[Supplier] = ()):
        self.repo = repo
        self.client = client
        self.discount_bps = discount_bps
        self.extras = {s.code: s for s in extras}

    # ---------- nguồn ----------

    @property
    def active(self) -> bool:
        return self.client is not None or bool(self.extras)

    def enabled(self, code: str) -> bool:
        return code in self.extras and self.repo.get_state(on_key(code)) == "1"

    def set_enabled(self, code: str, on: bool) -> None:
        self.repo.set_state(on_key(code), "1" if on else "0")
        if not on:
            self.repo.hide_supplier(code)

    def selling(self, code: str) -> bool:
        return self.client is not None if code == FATCAT else self.enabled(code)

    def codes(self) -> list[str]:
        """Nguồn cần chăm đơn chờ. Nguồn thêm đang tắt vẫn có mặt: đơn khách đã trả phải được làm cho xong."""
        return [FATCAT, *self.extras]

    def _client(self, code: str):
        if code == FATCAT:
            return self.client
        supplier = self.extras.get(code)
        return supplier.client if supplier else None

    # ---------- lấy hàng ----------

    def attempt(self, order_id: int) -> tuple[Order | None, BuyResult | None, bool]:
        """Gọi nguồn một lần. Trả (đơn, kết quả nguồn, đơn vừa được chốt ở lượt này không)."""
        supplier = self.repo.order_supplier(order_id)
        if supplier != FATCAT:
            return self._attempt_once(order_id, supplier)
        job = self.repo.upstream_job(order_id)
        if job is None or self.client is None:
            return self.repo.get_order(order_id), None, False
        upstream_id, quantity, request_id = job
        result = self.client.buy(upstream_id, quantity, request_id)
        if result.kind == REJECTED and self.repo.switch_source(
                order_id, f"FatCat {result.status_code}: {result.message}", request_id=request_id):
            return self.attempt(order_id)  # FatCat từ chối chắc chắn, món còn nguồn khác: lấy ở đó (PLAN-258)
        if result.kind == DELIVERED:
            # Giá vốn báo cáo = số FatCat vừa trừ. Giá bán cho khách không đổi.
            order, newly = self.repo.complete_upstream(
                order_id, result.items, result.upstream_order_id, result.price, result.refunded)
        elif result.kind == REJECTED and result.status_code == 402:
            # Ví shop thiếu (FatCat không trừ tiền): giữ đơn chờ admin nạp ví, không hoàn rồi bắt khách mua lại.
            order, newly = self.repo.wait_for_funds(order_id, request_id)
        elif result.kind == REJECTED:
            order, newly = self.repo.fail_upstream(order_id, f"FatCat {result.status_code}: {result.message}",
                                                   request_id=request_id)
        else:
            # 202 đã có mã đơn nguồn. Giữ đơn chờ, chưa ghi account để lần giao đủ không ghi trùng.
            self.repo.note_upstream_order(order_id, result.upstream_order_id)
            return self.repo.get_order(order_id), result, False
        if newly and (result.kind == DELIVERED or result.status_code == 402):
            self.refresh_funds()  # ví vừa bị trừ / vừa báo thiếu: đọc số thật để chặn bán món không nhập nổi
        return order, result, newly

    def _attempt_once(self, order_id: int, supplier: str) -> tuple[Order | None, BuyResult | None, bool]:
        """Mua ở nguồn không có mã chống mua trùng. Quy tắc: thà dừng chờ admin, không bao giờ gửi lệnh lần hai."""
        repo, client = self.repo, self._client(supplier)
        job = repo.claim_purchase(order_id) if client is not None else None
        if job is None:
            return repo.get_order(order_id), None, False
        started_at = datetime.now(timezone.utc)
        try:
            before, seen = client.snapshot()
        except UpstreamError as exc:
            repo.release_purchase(order_id)  # chưa gửi lệnh mua: vòng nền thử lại được
            return repo.get_order(order_id), BuyResult(PENDING, message=f"không đọc được ví: {exc}"), False
        if before < job.unit_cost * job.quantity:
            observe_vendor_balance(repo, before, started_at, funds_key(supplier))
            # chưa gửi lệnh mua: đổi nguồn khác còn ví được (PLAN-258). Giữ quyền mua tới lúc đổi xong, kẻo tiến trình
            # kia chen vào mua ở nguồn cũ (PLAN-271).
            if repo.switch_source(order_id, f"ví {label(supplier)} không đủ"):
                return self.attempt(order_id)
            order, newly = repo.wait_for_funds(order_id)
            return order, BuyResult(REJECTED, status_code=402, message="ví nguồn không đủ"), newly
        repo.note_purchase(order_id, before=before)
        try:
            # Nguồn có mã chống trùng: cùng một mã cho mọi lần gửi của đơn này, gửi lại chỉ trả đơn cũ.
            extra = {"request_id": request_id(order_id, job.ref)} if supplier in IDEMPOTENT else {}
            if job.needs:
                extra |= {"needs": job.needs, "customer_input": job.customer_input}
            result = client.buy(job.ref, job.quantity, **extra)
        except NotSent as exc:
            repo.release_purchase(order_id)
            return repo.get_order(order_id), BuyResult(PENDING, message=str(exc)), False
        except Exception as exc:  # lệnh có thể đã tới nguồn
            logger.error("[Store] đơn %s: gọi mua %s lỗi %s", order_id, label(supplier), type(exc).__name__)
            result = BuyResult(PENDING, message=type(exc).__name__)
        repo.note_purchase(order_id, status=result.status_code, reply=result.raw)  # giữ hàng trước khi làm bước khác
        try:
            after, now = client.snapshot()
        except UpstreamError:
            after, now = None, seen
        bought = {ref: amount for ref, amount in now.items() if ref not in seen}  # đơn mới trong lịch sử ví nguồn
        repo.note_purchase(order_id, after=after, orders=[[order_code(ref), amount] for ref, amount in bought.items()])
        untouched = after == before and not bought  # chắc chắn chưa mất tiền
        code = order_code(next(iter(bought))) if len(bought) == 1 else None

        if result.kind == DELIVERED and job.needs and not result.items:
            result = replace(result, items=[upgraded_item(job.customer_input)])
        if result.kind == DELIVERED and len(result.items) == job.quantity:
            charged = result.price if result.price is not None else _charged(repo.purchase_call(order_id))
            order, newly = repo.complete_upstream(order_id, result.items, code or result.upstream_order_id, charged, 0)
        elif (result.kind == REJECTED and untouched and result.status_code != 429
              and repo.switch_source(order_id, f"{label(supplier)} {result.status_code}: {result.message}")):
            return self.attempt(order_id)  # nguồn này từ chối, ví không đổi, món còn nguồn khác (PLAN-258)
        elif result.kind == REJECTED and untouched and result.status_code == 429:
            repo.release_purchase(order_id)
            return repo.get_order(order_id), result, False
        elif result.kind == REJECTED and untouched and result.status_code == 402:
            order, newly = repo.wait_for_funds(order_id)
        elif result.kind == REJECTED and untouched:
            order, newly = repo.fail_upstream(order_id, f"{label(supplier)} {result.status_code}: {result.message}")
        elif result.kind == PENDING and result.upstream_order_id and hasattr(client, "order"):
            repo.mark_working(order_id, result.upstream_order_id, result.price)  # nguồn đã nhận: bot tự hỏi lại
            order, newly = repo.get_order(order_id), False
        else:
            repo.mark_unclear(order_id, result.message or "không rõ kết quả")
            order, newly = repo.get_order(order_id), False
        self.refresh_funds(supplier)
        return order, result, newly

    def check_working(self, order_id: int) -> tuple[Order | None, BuyResult | None, bool]:
        """Hỏi nguồn đơn đang làm tay đã xong chưa (chỉ đọc). Trả như `attempt`. Không bao giờ gửi lệnh mua."""
        order, supplier = self.repo.get_order(order_id), self.repo.order_supplier(order_id)
        client = self._client(supplier)
        if order is None or not order.upstream_order_id or not hasattr(client, "order"):
            return order, None, False
        try:
            result = client.order(order.upstream_order_id, order.quantity)
        except UpstreamError as exc:
            return order, BuyResult(PENDING, message=str(exc)), False
        if result.kind == PENDING:
            return order, result, False
        items = result.items or ([upgraded_item(order.customer_input)] if order.customer_input else [])
        if result.kind == REJECTED or len(items) != order.quantity:
            if self.repo.is_working(order_id):  # đã báo admin rồi thì thôi
                self.repo.mark_unclear(order_id, result.message or f"nguồn báo xong nhưng trả {len(items)}/{order.quantity} món")
            return self.repo.get_order(order_id), result, False
        charged = self.repo.purchase_call(order_id).get("charged")
        order, newly = self.repo.complete_upstream(order_id, items, order.upstream_order_id, charged, 0)
        return order, result, newly

    def supply_unclear(self, order_id: int, items: list[str]) -> tuple[Order | None, bool]:
        """Admin dán hàng của đơn chưa rõ kết quả: giao cho khách, giá vốn lấy theo số ví đã trừ nếu biết."""
        call = self.repo.unclear_call(order_id)
        if call is None:
            return self.repo.get_order(order_id), False
        orders = call.get("orders") or []
        return self.repo.complete_upstream(order_id, items, orders[0][0] if len(orders) == 1 else None, _charged(call), 0)

    def refresh_funds(self, supplier: str = FATCAT) -> int | None:
        """Đọc lại số dư ví nguồn (GET, không trừ tiền). Lỗi mạng thì giữ số cũ."""
        client = self._client(supplier)
        if client is None:
            return None
        snapshot_started_at = datetime.now(timezone.utc)
        try:
            balance = client.balance()
        except UpstreamError:
            logger.warning("[Store] không đọc được số dư %s", label(supplier))
            return None
        if not observe_vendor_balance(self.repo, balance, snapshot_started_at, funds_key(supplier)):
            return balance
        try:
            self.repo.reconcile_funds(balance, snapshot_started_at, supplier)
        except Exception:
            logger.exception("[Store] tự đối chiếu ví %s lỗi", label(supplier))
        return balance

    def sync(self) -> tuple[list[tuple[Product, int]], int | None]:
        """Đồng bộ sản phẩm + số dư ví FatCat. Trả (món vừa tăng hàng, số dư). Lỗi mạng ném UpstreamError."""
        if self.client is None:
            return [], None
        restocked = self.repo.sync_upstream(self.client.products(), self._price_fn(FATCAT))
        return restocked, self.refresh_funds()

    def sync_extra(self, code: str) -> tuple[list[tuple[Product, int]], int | None]:
        """Đồng bộ một nguồn thêm. Đang tắt thì không gọi mạng. Lỗi mạng ném UpstreamError."""
        if not self.enabled(code):
            return [], None
        rows = self.extras[code].client.products()
        if not self.enabled(code):  # admin vừa tắt trong lúc đang đọc danh sách
            return [], None
        restocked = self.repo.sync_upstream(rows, self._price_fn(code), code, refresh_description=code in FRESH_DESCRIPTION)
        return restocked, self.refresh_funds(code)

    # ---------- tăng giá bán (state `markup`, `markup:<upstream_id>`) ----------

    def global_markup(self, supplier: str = FATCAT) -> Markup:
        """Mức tăng chung của một nguồn; món có mức riêng thì không theo."""
        return pricing.decode(self.repo.get_state(markup_key(supplier))) or pricing.NO_MARKUP

    def fee(self) -> int:
        return pricing.fee_of(self.repo.get_state(pricing.FEE_KEY))

    def set_fee(self, vnd: int) -> int:
        """Bật / tắt (0) phí SePay cộng vào giá món và đổi giá ngay. Trả số món đổi giá."""
        self.repo.set_state(pricing.FEE_KEY, Markup("vnd", vnd).code)
        return sum(self.repo.reprice_upstream(self._price_fn(code), code) for code in self.codes())

    def own_markup(self, upstream_id: int) -> Markup | None:
        return pricing.decode(self.repo.get_state(f"markup:{upstream_id}"))

    def _bps(self, upstream_id: int) -> int:
        """Chiết khấu đại lý là của FatCat; nguồn thêm tính thẳng từ giá vốn."""
        return self.discount_bps if upstream_id < EXTRA_ID_BASE else 0

    def _price_fn(self, supplier: str = FATCAT):
        """Hàm tính giá bán cho món của một nguồn, đọc mọi mức tăng giá một lần."""
        states = self.repo.states_with_prefix("markup")
        common = pricing.decode(states.get(markup_key(supplier))) or pricing.NO_MARKUP
        fee = pricing.fee_of(states.get(pricing.FEE_KEY))

        def price(cost: int, upstream_id: int) -> int:
            own = pricing.decode(states.get(f"markup:{upstream_id}"))
            return pricing.sell_price(cost, self._bps(upstream_id), own or common, fee)
        return price

    def preview(self, markup: Markup | None, product_id: int | None = None, days: int = 30,
                supplier: str = FATCAT) -> list[PriceRow]:
        """Giá từng món nếu áp dụng `markup`: chung cả nguồn (product_id None, món có mức riêng giữ mức riêng) riêng một món (markup None = bỏ mức riêng, theo mức chung). Không ghi gì."""
        sales = self.repo.sales_by_product(days)
        fee = self.fee()
        rows = []
        for product in self.repo.list_products(include_inactive=True):
            if product.upstream_id is None or product.cost is None or not product.available:
                continue
            if product.supplier != supplier if product_id is None else product.id != product_id:
                continue
            own = self.own_markup(product.upstream_id)
            common = self.global_markup(product.supplier)
            rule = (own or markup if product_id is None else markup) or common
            bps = self._bps(product.upstream_id)
            sold, revenue, paid_cost = sales.get(product.id, (0, 0, 0))
            rows.append(PriceRow(product.id, product.name, product.cost, retail_price(product.cost, bps),
                                 product.regular_price or product.price, pricing.sell_price(product.cost, bps, rule, fee),
                                 own, sold, revenue, paid_cost, product.supplier,
                                 pricing.fee_on(retail_price(product.cost, bps), fee)))
        return rows

    def set_markup(self, markup: Markup | None, product_id: int | None = None, supplier: str = FATCAT) -> int:
        """Lưu mức tăng (chung cả nguồn, hoặc riêng một món; None = bỏ mức riêng) và đổi giá ngay. Trả số món đổi giá."""
        if product_id is None:
            self.repo.set_state(markup_key(supplier), (markup or pricing.NO_MARKUP).code)
        else:
            product = self.repo.get_product(product_id)
            if product is None or product.upstream_id is None:
                return 0
            supplier = product.supplier
            if markup is None:
                self.repo.delete_state(f"markup:{product.upstream_id}")
            else:
                self.repo.set_state(f"markup:{product.upstream_id}", markup.code)
        return self.repo.reprice_upstream(self._price_fn(supplier), supplier)

"""Mời một món giá trị ngay dưới tin giao hàng (PLAN-292).

Khách mua món rẻ nhiều nhưng ít đơn lớn. Giao xong món rẻ thì gắn đúng một nút mời một món giá cao hơn đang còn hàng,
không gửi thêm tin. Mỗi khách một lần / 24 giờ, mỗi lần một món khác. Mỗi lượt mời ghi một state để đếm:
`upsell:<đơn>` = {"user", "product", "at", "open"}. Tắt: state `upsell_off`.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from store import fill, standin
from store.db import Order, Product, StoreRepository

MIN_PRICE, MAX_PRICE = 40_000, 200_000  # khoảng giá được mời; khách mua món dưới MIN_PRICE mới mời
MIN_PROFIT = 3_000
TOP = 6  # chỉ xoay vòng trong mấy món bán chạy nhất; shop chưa bán món nào như vậy thì mới lấy món lãi nhất
GAP = timedelta(hours=24)
OWNED_DAYS = 30  # mua món cùng loại trong bấy nhiêu ngày thì còn đang dùng, không mời lại
BUY_WITHIN = timedelta(days=7)  # mua món được mời trong bấy lâu thì tính là nhờ lời mời
TRIAL = timedelta(days=14)
BIG = 50_000  # «đơn giá trị» trong báo cáo
KEY, OFF_KEY, SINCE_KEY, REPORTED_KEY = "upsell:", "upsell_off", "upsell_since", "upsell_reported"


@dataclass(frozen=True)
class Report:
    shown: int
    users: int
    opened: int
    bought: int
    profit: int
    big_before: int
    big_after: int


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(at: datetime) -> str:
    return at.isoformat(timespec="seconds")


def choose(products: list[Product], sold: dict[str, int], owned: Iterable[str], seen: dict[int, int],
           usable: dict[str, int | None]) -> Product | None:
    """`products`: món khách thấy, đúng giá của khách · `sold`: {tên món: số đã bán} · `owned`: tên món khách đang dùng
    · `seen`: {món: số lần đã mời khách này} · `usable`: {nguồn chạy tốt: số dư ví}."""
    owned = list(owned)
    ok = [p for p in products if standin.ready(p) and not p.contact_only and not p.needs and MIN_PRICE <= p.price <= MAX_PRICE
          and p.cost is not None and p.price - p.cost >= MIN_PROFIT and (p.upstream_id is None or p.supplier in usable)
          and not any(fill.same_goods(p.name, name) for name in owned)]
    ranked: list[tuple[int, Product]] = []
    for p in sorted(ok, key=lambda p: (p.price, p.id)):  # cùng một món thì chỉ mời chỗ rẻ nhất
        if not any(fill.same_goods(p.name, other.name) for _, other in ranked):
            ranked.append((sum(n for name, n in sold.items() if name == p.name or fill.same_goods(p.name, name)), p))
    ranked.sort(key=lambda r: (-r[0], -(r[1].price - r[1].cost), r[1].id))
    best = ([r for r in ranked if r[0]] or ranked)[:TOP]

    def waits(p: Product) -> bool:  # ví nguồn không đủ: khách mua phải chờ shop nạp
        funds = usable.get(p.fill_supplier or p.supplier) if p.upstream_id is not None and not p.reserve else None
        return funds is not None and funds < (p.fill_cost or p.cost)

    return min(best, key=lambda r: (seen.get(r[1].id, 0), waits(r[1]), best.index(r)), default=(0, None))[1]


class Upsell:
    def __init__(self, repo: StoreRepository, clock=_now):
        self.repo = repo
        self.clock = clock

    @property
    def on(self) -> bool:
        return self.repo.get_state(OFF_KEY) is None

    def switch(self) -> bool:
        """Đảo bật / tắt. Trả True nếu sau khi đảo là đang bật."""
        if self.on:
            self.repo.set_state(OFF_KEY, _iso(self.clock()))
            return False
        self.repo.delete_state(OFF_KEY)
        return True

    def _log(self) -> dict[int, dict]:
        return {int(key.removeprefix(KEY)): json.loads(value) for key, value in self.repo.states_with_prefix(KEY).items()}

    def offer(self, order: Order, products: list[Product]) -> Product | None:
        """Món nên mời dưới đơn vừa giao; None = không mời."""
        if not self.on or order.source != "bot" or not order.items or order.unit_price >= MIN_PRICE:
            return None
        mine = [row for row in self._log().values() if row["user"] == order.user_id]
        if any(self.clock() - datetime.fromisoformat(row["at"]) < GAP for row in mine):
            return None
        seen: dict[int, int] = {}
        for row in mine:
            seen[row["product"]] = seen.get(row["product"], 0) + 1
        names = {p.id: p.name for p in self.repo.list_products(include_inactive=True)}
        sold: dict[str, int] = {}
        for pid, (items, _, _) in self.repo.sales_by_product(60).items():
            if pid in names:
                sold[names[pid]] = sold.get(names[pid], 0) + items
        since = _iso(self.clock() - timedelta(days=OWNED_DAYS))
        owned = {o.product_name for o in self.repo.list_orders(order.user_id, 200)
                 if o.status in {"done", "partial", "pending"} and o.created_at >= since}
        return choose(products, sold, owned, seen, self.repo.working_suppliers())

    def shown(self, order: Order, product: Product) -> None:
        at = _iso(self.clock())
        self.repo.set_state(f"{KEY}{order.id}", json.dumps({"user": order.user_id, "product": product.id, "at": at}))
        if self.repo.get_state(SINCE_KEY) is None:
            self.repo.set_state(SINCE_KEY, at)

    def open(self, order_id: int, user_id: int) -> int | None:
        """Khách bấm nút mời: ghi lại lần đầu, trả id món. Nút của người khác thì None."""
        raw = self.repo.get_state(f"{KEY}{order_id}")
        row = json.loads(raw) if raw else None
        if row is None or row["user"] != user_id:
            return None
        if "open" not in row:
            self.repo.set_state(f"{KEY}{order_id}", json.dumps({**row, "open": _iso(self.clock())}))
        return row["product"]

    def due(self, exclude: Iterable[int] = ()) -> Report | None:
        """Đủ 14 ngày từ lượt mời đầu thì trả kết quả, một lần duy nhất. Gửi xong mới gọi `reported`."""
        since = self.repo.get_state(SINCE_KEY)
        if since is None or self.clock() - datetime.fromisoformat(since) < TRIAL or self.repo.get_state(REPORTED_KEY):
            return None
        return self.report(datetime.fromisoformat(since), exclude)

    def reported(self) -> None:
        self.repo.set_state(REPORTED_KEY, _iso(self.clock()))

    def report(self, start: datetime, exclude: Iterable[int] = ()) -> Report:
        skip = set(exclude)  # admin mua thử không tính
        rows = [r for r in self._log().values() if r["user"] not in skip]
        sales = [s for s in self.repo.delivered_since(_iso(start - TRIAL)) if s["user_id"] not in skip]
        won: dict[int, int] = {}  # {đơn: lãi}: một đơn chỉ tính một lần dù được mời nhiều lần
        for row in rows:
            at = datetime.fromisoformat(row["at"])
            for sale in sales:
                if (sale["user_id"] == row["user"] and sale["product_id"] == row["product"]
                        and at <= datetime.fromisoformat(sale["created_at"]) <= at + BUY_WITHIN):
                    won[sale["id"]] = sale["profit"]
        big = [s for s in sales if s["unit_price"] >= BIG]
        first = _iso(start)
        return Report(len(rows), len({r["user"] for r in rows}), sum("open" in r for r in rows), len(won), sum(won.values()),
                      sum(s["created_at"] < first for s in big), sum(s["created_at"] >= first for s in big))

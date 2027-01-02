"""Món thay khi hết hàng (PLAN-291).

Nguồn dự phòng (PLAN-258, `fill`) giữ một giá bán cố định nên chỉ dùng được nguồn có giá vốn vẫn còn lãi. Nguồn còn hàng
mà đắt hơn thì bot không lấy, khách chỉ thấy «hết hàng». Ở đây: món đang bán hết hàng vài phút mà không còn món cùng loại
nào đang bán, thì bot tự mở món cùng loại rẻ nhất đang ẩn ở nguồn khác, bán đúng tên, đúng giá, đúng bảo hành của nó.
Món cũ có hàng lại thì bot tự cất món thay.

Món admin tự tay ẩn không bao giờ bị mở. `plan` chỉ tính, không đọc DB.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass

from store import fill
from store.db import HIDDEN_BY_ADMIN, Product, StoreRepository

STEADY_SEC = 300  # hết / có lại liên tục bấy lâu mới đổi, kẻo nguồn chập chờn thì món nhảy ra nhảy vào
MAX_TIMES = 3  # món thay đắt hơn bấy nhiêu lần giá món cũ thì coi như hàng khác hạng, không tự mở
KEY = "standin:"  # state standin:<món thay> = {"main": món đã hết, "why": lý do ẩn trước khi mở}
PUT_AWAY = "món thay, bot đã cất"


@dataclass(frozen=True)
class Plan:
    opens: list[tuple[Product, Product]]  # (món hết hàng, món thay)
    closes: list[Product]


def ready(product: Product) -> bool:
    return product.on_sale and product.stock > 0


def instead(product: Product, shown: list[Product]) -> Product | None:
    """Món đang còn hàng để mời khách khi `product` hết: cùng loại rẻ nhất, không có thì gói gần dung lượng nhất."""
    ok = [p for p in shown if p.id != product.id and ready(p) and not p.contact_only]
    same = [p for p in ok if fill.same_goods(product.name, p.name)]
    if same:
        return min(same, key=lambda p: (p.price, p.id))
    near = [(gap, p.price, p.id, p) for p in ok if p.price <= product.price * MAX_TIMES
            and (gap := fill.size_gap(product.name, p.name)) is not None]
    return min(near, key=lambda n: n[:3])[3] if near else None


def _automatic(product: Product) -> bool:
    return product.upstream_id is not None and product.fill_for is None and not product.contact_only and product.needs is None


def _can_open(product: Product, usable: dict[str, int | None], why: dict[int, str]) -> bool:
    """`usable`: {nguồn đang chạy tốt: số dư ví, None = chưa đọc được}. Ví không đủ nhập 1 món thì mở ra khách cũng phải chờ."""
    if product.active or not product.available or product.stock < 1 or why.get(product.id) in HIDDEN_BY_ADMIN:
        return False
    if product.cost is None or product.price <= product.cost or product.supplier not in usable:
        return False
    funds = usable[product.supplier]
    return funds is None or funds >= product.cost


def plan(products: list[Product], current: set[int], steady: set[int], why: dict[int, str],
         usable: dict[str, int | None], busy: set[int] = frozenset()) -> Plan:
    """`current`: món thay đang mở · `steady`: món giữ nguyên tình trạng còn / hết đủ lâu · `why`: lý do ghi lúc ẩn
    · `busy`: món khách đang chờ trả tiền, chưa cất vội."""
    automatic = [p for p in products if _automatic(p)]
    own = [p for p in automatic if p.active and p.id not in current]
    standins = [p for p in automatic if p.active and p.id in current]
    closes = [s for s in standins if s.id not in busy and (not ready(s) or any(
        ready(m) and m.id in steady and fill.same_goods(m.name, s.name) for m in own))]
    closing = {s.id for s in closes}
    selling = [p for p in own + standins if ready(p) and p.id not in closing]
    hidden = sorted((p for p in automatic if p.id not in current and _can_open(p, usable, why)), key=lambda p: (p.price, p.id))
    opens: list[tuple[Product, Product]] = []
    for main in own:
        if ready(main) or main.id not in steady or any(fill.same_goods(main.name, p.name) for p in selling):
            continue
        found = next((p for p in hidden if p.price <= main.price * MAX_TIMES and fill.same_goods(main.name, p.name)), None)
        if found is not None:
            opens.append((main, found))
            selling.append(found)
    return Plan(opens, closes)


class StandIn:
    def __init__(self, repo: StoreRepository, clock=time.monotonic):
        self.repo = repo
        self.clock = clock
        self._since: dict[int, tuple[bool, float]] = {}  # {món: (còn hàng, từ lúc nào)}

    def current(self) -> dict[int, dict]:
        return {int(key.removeprefix(KEY)): json.loads(value) for key, value in self.repo.states_with_prefix(KEY).items()}

    def _steady(self, products: list[Product]) -> set[int]:
        now, seen = self.clock(), {}
        for product in products:
            state = ready(product)
            old = self._since.get(product.id)
            seen[product.id] = old if old and old[0] == state else (state, now)
        self._since = seen
        return {pid for pid, (_, since) in seen.items() if now - since >= STEADY_SEC}

    def run(self) -> Plan:
        products = self.repo.list_products(include_inactive=True)
        active = {p.id for p in products if p.active}
        current = self.current()
        for gone in set(current) - active:  # admin đã tự ẩn món thay: thôi theo dõi, không mở lại
            self.repo.delete_state(f"{KEY}{gone}")
            current.pop(gone)
        why = self.repo.hidden_notes()
        todo = plan(products, set(current), self._steady(products), why, self.repo.working_suppliers(),
                    {t.intent_product_id for t in self.repo.pending_topups() if t.intent_product_id})
        for product in todo.closes:
            self.repo.update_product(product.id, active=False, why=current[product.id].get("why") or PUT_AWAY)
            self.repo.delete_state(f"{KEY}{product.id}")
        for main, product in todo.opens:
            self.repo.set_state(f"{KEY}{product.id}", json.dumps({"main": main.id, "why": why.get(product.id, "")}, ensure_ascii=False))
            self.repo.update_product(product.id, active=True)
        return todo

    def keep(self, product_id: int) -> bool:
        """Admin giữ bán luôn: bot thôi tự cất."""
        found = self.repo.get_state(f"{KEY}{product_id}") is not None
        self.repo.delete_state(f"{KEY}{product_id}")
        return found

    def refuse(self, product_id: int) -> bool:
        """Admin không muốn bán món này: ẩn, và bot không tự mở lại nữa."""
        found = self.keep(product_id)
        if found:
            self.repo.update_product(product_id, active=False)
        return found

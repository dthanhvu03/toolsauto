"""Thao tác AI Store trên web (PLAN-211 đợt 2, nhóm 5). Cùng hàm với /admin của @aipass_shop_bot.

- Làm thẳng (không đổi ví khách): mức tăng giá chung / riêng từng món (`Fulfiller.set_markup`, như 💲 Tăng giá bán),
  bật / tắt món (`update_product(active=…)`, như nút 🟢/🔴 trong màn sản phẩm). Xem trước bằng `Fulfiller.preview`.
- Đụng tiền (xác nhận tay mã nạp, huỷ mã nạp, cộng / trừ ví): lô `store.web_batch`, một tin Telegram.

Fulfiller không có client FatCat: chỉ đọc giá vốn đã lưu, không gọi FatCat.
"""

from __future__ import annotations

import logging

from store import pricing
from store.db import StoreError, StoreRepository, without_promo
from store.fulfill import Fulfiller
from store.pricing import Markup, Projection
from store.suppliers import FATCAT

logger = logging.getLogger(__name__)


def markup_text(markup: Markup | None) -> str:
    if markup is None:
        return "theo mức chung"
    if not markup.value:
        return "không tăng"
    if markup.kind == "pct":
        return f"+{markup.value / 100:g}%".replace(".", ",")
    return f"+{markup.value:,}đ".replace(",", ".")


def _markup(m: Markup | None) -> dict | None:
    return None if m is None else {"code": m.code, "kind": m.kind, "value": m.value, "label": markup_text(m)}


def presets() -> list[dict]:
    return [_markup(m) for m in pricing.PRESETS]


def parse_markup(code: str | None) -> Markup | None:
    """`p500` / `v5000`; chuỗi rỗng hoặc «x» = bỏ mức riêng. Sai / quá mức thì ValueError."""
    if code in (None, "", "x"):
        return None
    markup = pricing.decode(code)
    if markup is None:
        raise ValueError("Mức tăng không hợp lệ (tối đa +200% hoặc +5.000.000đ).")
    return markup


def products(repo: StoreRepository, discount_bps: int) -> dict:
    fulfiller = Fulfiller(repo, None, discount_bps)
    rows = {r.product_id: r for r in fulfiller.preview(None)}
    items = []
    whys = repo.hidden_why()
    reserve = repo.reserve_counts()
    for p in map(without_promo, repo.list_products(include_inactive=True)):  # trang này chỉnh giá thường
        row = rows.get(p.id)
        items.append({
            "id": p.id, "name": p.name, "price": p.price, "cost": p.cost, "active": p.active, "why": whys.get(p.id),
            "available": p.available, "fatcat": p.upstream_id is not None and p.supplier == FATCAT,
            "margin": None if p.cost is None else p.price - p.cost,
            "base": row.base if row else None, "own": _markup(row.own) if row else None,
            "sold": row.sold if row else 0, "revenue": row.revenue if row else 0,
            "reserve": reserve.get(p.id, 0),
        })
    items.sort(key=lambda i: (not i["active"], not i["available"], i["name"].lower()))
    return {"global": _markup(fulfiller.global_markup()), "presets": presets(), "products": items}


def preview(repo: StoreRepository, discount_bps: int, target: int | None, code: str | None) -> dict:
    """Giá từng món nếu áp `code`: chung (target None; món có mức riêng giữ mức riêng) hoặc riêng một món."""
    markup = parse_markup(code)
    if target is None and markup is None:
        raise ValueError("Mức chung cần một mức tăng.")
    rows = Fulfiller(repo, None, discount_bps).preview(markup, target)
    if target is not None and not rows:
        raise LookupError(target)
    total = Projection.of(rows)
    return {
        "rows": [{"id": r.product_id, "name": r.name, "cost": r.cost, "base": r.base, "price": r.price,
                  "new_price": r.new_price, "own": _markup(r.own), "sold": r.sold} for r in rows],
        "changed": sum(r.new_price != r.price for r in rows),
        "projection": {"sold": total.sold, "revenue": total.revenue, "profit": total.profit,
                       "new_revenue": total.new_revenue, "new_profit": total.new_profit},
    }


def apply_markup(repo: StoreRepository, discount_bps: int, target: int | None, code: str | None, admin_id: int) -> int:
    markup = parse_markup(code)
    if target is None and markup is None:
        raise ValueError("Mức chung cần một mức tăng.")
    fulfiller = Fulfiller(repo, None, discount_bps)
    if target is not None and not fulfiller.preview(None, target):
        raise LookupError(target)
    changed = fulfiller.set_markup(markup, target)
    logger.info("[Store] web admin %s đổi tăng giá %s → %s (%s món)", admin_id, target or "chung",
                markup.code if markup else "x", changed)
    return changed


def set_active(repo: StoreRepository, product_id: int, active: bool, admin_id: int) -> dict:
    current = repo.get_product(product_id)
    if active and current and current.fill_for is not None:
        raise ValueError(f"Món này đang là nguồn dự phòng của món #{current.fill_for}. Gỡ ghép trong bot trước rồi mới mở bán riêng.")
    if active and current and current.supplier != FATCAT and without_promo(current).price <= (current.cost or 0):
        raise ValueError("Giá bán đang bằng giá vốn. Đặt mức tăng cho món này trước rồi mở bán.")
    try:
        product = repo.update_product(product_id, active=active)
    except StoreError as exc:
        raise LookupError(product_id) from exc
    logger.info("[Store] web admin %s %s món #%s", admin_id, "bật" if active else "tắt", product_id)
    return {"id": product.id, "active": product.active}


def pending_topups(repo: StoreRepository) -> list[dict]:
    rows = []
    for t in repo.pending_topups(limit=50):
        user = repo.get_user(t.user_id)
        rows.append({"id": t.id, "code": t.code, "amount": t.amount, "user_id": t.user_id,
                     "user": user.label if user else str(t.user_id), "created_at": t.created_at,
                     "product_id": t.intent_product_id, "quantity": t.intent_quantity})
    return rows


def find_customer(repo: StoreRepository, ref: str) -> dict | None:
    user = repo.find_user(ref)
    if user is None:
        return None
    return {"user_id": user.user_id, "label": user.label, "balance": user.balance}

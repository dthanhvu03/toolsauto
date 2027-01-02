"""Khuyến mãi, mã giảm giá, giá riêng, tin báo ở kênh."""

from __future__ import annotations

import re

from store.db import MAX_OFF_BPS, Coupon, Product, User
from store.pricing import PriceRow
from store.suppliers import label as supplier_label
from store.texts.common import (
    PREVIEW_MAX_ROWS,
    esc,
    icon,
    ict_time,
    nice_name,
    parse_amount,
    parse_percent,
    percent,
    sellable,
    vnd,
)
from store.texts.ctv import ctv_floor
from store.texts.shop import buyer_price, price_tag, promo_off

# ---------- kênh ----------

def restock_announcement(product: Product, added: int) -> str:
    if product.contact_only:
        return (f"🆕 <b>{esc(product.name)}</b>\n{buyer_price(product)}\n"
                "🤝 Shop làm trực tiếp: hỏi shop còn hàng trong bot, shop xác nhận rồi mới thanh toán.")
    return (
        "🆕 <b>HÀNG MỚI VỀ!</b>\n\n"
        f"{icon(product.name, rich=False)} <b>{esc(product.name)}</b>\n"
        f"➕ Thêm: <b>{added}</b>\n"
        f"🗄️ Tồn kho hiện tại: <b>{product.stock}</b>\n"
        f"{buyer_price(product)}"
    )


def bulk_restock_announcement(products: list[Product]) -> str:
    return (f"🆕 <b>HÀNG MỚI VỀ: {len(products)} MÓN</b>\n\n"
            + _names([f"{esc(p.name)}: <b>{price_tag(p)}</b>" for p in products]))


# ---------- khuyến mãi có hạn (PLAN-268) ----------

PROMO_PRESETS = ("p1000", "p2000", "p3000", "p5000")
PROMO_HOURS = (3, 6, 12, 24, 72, 168)


def promo_hours(hours: int) -> str:
    return f"{hours} giờ" if hours < 24 else f"{hours // 24} ngày"


def promo_code_ok(code: str) -> bool:
    value = int(code[1:]) if re.fullmatch(r"[pg]\d{1,9}", code or "") else 0
    return 0 < value <= MAX_OFF_BPS if code[:1] == "p" else value > 0


def parse_promo(text: str) -> str | None:
    """"20%" → giảm 20% · "1500" / "1,5k" → giá khuyến mãi 1.500đ."""
    raw = (text or "").strip()
    if raw.endswith("%"):
        bps = parse_percent(raw, MAX_OFF_BPS)
        code = f"p{bps}" if bps else ""
    else:
        code = f"g{parse_amount(raw) or 0}"
    return code if promo_code_ok(code) else None


def promo_error(product: Product, price: int) -> str | None:
    """`product` theo giá thường. None = đặt được."""
    floor = ctv_floor(product)
    if price >= product.price:
        return f"Giá khuyến mãi phải thấp hơn giá đang bán ({vnd(product.price)})."
    if price <= floor:
        return f"Mức này bán không còn lãi: giá vốn {vnd(floor)}. Chọn mức giảm ít hơn."
    return None


def admin_promo(product: Product, promo: Product | None) -> str:
    """Màn chọn mức giảm. `product` theo giá thường, `promo` là món đang khuyến mãi (nếu có)."""
    floor = ctv_floor(product)
    text = (f"🔥 <b>KHUYẾN MÃI</b> · {icon(product.name)} {esc(product.name)}\n\n"
            f"Giá thường: <b>{vnd(product.price)}</b>" + (f" · vốn {vnd(floor)}" if floor else "") + "\n")
    if promo:
        text += (f"Đang chạy: <b>{vnd(promo.price)}</b> ({promo_off(promo)}), tới {ict_time(promo.promo_until)}.\n"
                 "Chọn mức mới bên dưới là thay đợt đang chạy.\n")
    return text + "\nChọn mức giảm:"


def ask_promo(product: Product) -> str:
    floor = ctv_floor(product)
    return (f"✍️ <b>{esc(product.name)}</b> đang bán {vnd(product.price)}.\n\n"
            "Gõ <b>giá khuyến mãi</b>, ví dụ <code>1500</code>, hoặc <b>phần trăm giảm</b>, ví dụ <code>20%</code>."
            + (f"\nPhải cao hơn giá vốn {vnd(floor)}." if floor else "") + " Gõ /huy để thôi.")


def admin_promo_time(product: Product, price: int) -> str:
    return f"🔥 {esc(product.name)}: {vnd(product.price)} → <b>{vnd(price)}</b>\n\nChạy trong bao lâu?"


def admin_promo_confirm(product: Product, price: int, hours: int, can_announce: bool, loses_stock: bool = False) -> str:
    """`loses_stock`: ở giá này nguồn dự phòng không còn đủ lãi tối thiểu nên món thành hết hàng."""
    floor = ctv_floor(product)
    return (f"🔥 <b>Xem lại khuyến mãi</b>\n\n{icon(product.name)} {esc(product.name)}\n"
            f"Giá: {vnd(product.price)} → <b>{vnd(price)}</b>\n"
            + (f"Lãi mỗi món: {vnd(product.price - floor)} → <b>{vnd(price - floor)}</b>\n" if floor else "")
            + f"Thời gian: <b>{promo_hours(hours)}</b> kể từ lúc bấm, hết giờ tự về giá thường.\n\n"
            + ("⚠️ Ở giá này món sẽ hiện <b>hết hàng</b>: nguồn chính đang hết, nguồn dự phòng không còn đủ lãi tối thiểu. "
               "Chọn mức giảm ít hơn, hoặc hạ lãi tối thiểu ở 🔁 Nguồn của món.\n\n" if loses_stock else "")
            + ("Chưa đổi gì cho tới khi anh bấm nút dưới." if can_announce else
               "Món đang hết hàng, đang ẩn hoặc shop đang nghỉ nên chưa báo khách được."))


def promo_announcement(product: Product) -> str:
    return (f"🔥 <b>KHUYẾN MÃI</b>\n\n{icon(product.name, rich=False)} <b>{esc(product.name)}</b>\n"
            f"<s>{vnd(product.regular_price)}</s> → <b>{vnd(product.price)}</b> ({promo_off(product)})\n"
            f"⏰ Tới {ict_time(product.promo_until)}"
            + ("" if product.contact_only else f"\n🗄️ Còn: <b>{product.stock}</b>"))


def promo_ended(products: list[Product]) -> str:
    if len(products) == 1:
        return f"⏰ Hết giờ khuyến mãi: {esc(products[0].name)}. Giá đã về <b>{vnd(products[0].price)}</b>."
    return (f"⏰ Hết giờ khuyến mãi {len(products)} món, giá đã về như thường:\n"
            + _names([f"{esc(p.name)}: <b>{vnd(p.price)}</b>" for p in products]))


def _names(lines: list[str], limit: int = 12) -> str:
    more = f"\n… và {len(lines) - limit} món nữa" if len(lines) > limit else ""
    return "\n".join(f"• {x}" for x in lines[:limit]) + more


# ---------- giảm nhiều món một lúc (PLAN-269) ----------

BULK_PRESETS = ("p500", "p1000", "p1500", "p2000", "p3000", "p5000")


def admin_promo_hub(running: list[Product]) -> str:
    text = "🔥 <b>KHUYẾN MÃI</b>\n\n"
    text += (f"Đang chạy {len(running)} món:\n" + _names(
        [f"{esc(p.name)}: {vnd(p.regular_price)} → <b>{vnd(p.price)}</b>, tới {ict_time(p.promo_until)}" for p in running])
        if running else "Chưa có món nào đang khuyến mãi.")
    return text + ("\n\nChọn phạm vi để giảm nhiều món một lúc. Muốn giảm một món: mở món đó → 🔥 Khuyến mãi.")


def ask_bulk_promo(scope: str) -> str:
    return f"✍️ Giảm bao nhiêu phần trăm cho <b>{esc(scope)}</b>? Ví dụ <code>12%</code>. Gõ /huy để thôi."


def admin_bulk_promo(scope: str, code: str, hours: int, rows: list[tuple[Product, int]], skipped: list[Product],
                     replaced: int) -> str:
    """`rows`: (món theo giá thường, giá khuyến mãi)."""
    text = (f"🔥 <b>Xem lại: giảm {percent(int(code[1:]))} · {esc(scope)}</b>\n"
            f"Thời gian: <b>{promo_hours(hours)}</b> kể từ lúc bấm, hết giờ tự về giá thường.\n\n")
    if rows:
        text += f"<b>{len(rows)} món được giảm:</b>\n" + _names(
            [f"{esc(p.name)}: {vnd(p.price)} → <b>{vnd(price)}</b>"
             + (f" · lãi {vnd(price - ctv_floor(p))}" if ctv_floor(p) else "") for p, price in rows], PREVIEW_MAX_ROWS)
    else:
        text += "Không món nào giảm được mức này mà còn lãi. Chọn mức thấp hơn."
    if skipped:
        text += (f"\n\n<b>{len(skipped)} món giữ giá thường</b> (giảm nữa là hết lãi, hoặc mất nguồn dự phòng):\n"
                 + _names([esc(p.name) for p in skipped], 8))
    if replaced:
        text += f"\n\n{replaced} món đang có khuyến mãi khác sẽ đổi sang đợt này."
    return text + ("\n\nChưa đổi gì cho tới khi anh bấm nút dưới." if rows else "")


def bulk_promo_announcement(products: list[Product]) -> str:
    ready = [p for p in products if sellable(p)]
    return (f"🔥 <b>KHUYẾN MÃI {len(ready)} MÓN</b>\n\n" + _names(
        [f"{esc(p.name)}: <s>{vnd(p.regular_price)}</s> <b>{price_tag(p)}</b> ({promo_off(p)})" for p in ready])
        + f"\n\n⏰ Tới {ict_time(ready[0].promo_until)}")


# ---------- mã giảm giá (PLAN-269) ----------

COUPON_RE = re.compile(r"[A-Z0-9]{3,16}")
COUPON_BUTTON = "🎟 Nhập mã giảm giá"
ASK_COUPON = "🎟 Gõ mã giảm giá của bạn. Gõ /huy để thôi."
COUPON_MAX_USES, COUPON_MAX_DAYS = 10_000, 365
ASK_NEW_COUPON = (
    "🎟 <b>TẠO MÃ GIẢM GIÁ</b>\n\nGõ một dòng: <code>MÃ mức_giảm số_lượt số_ngày</code>\n\n"
    "<code>TET10 10% 50 7</code> = giảm 10%, 50 lượt, dùng trong 7 ngày\n"
    "<code>CHAO5K 5k 100 30</code> = giảm 5.000đ cho cả đơn\n\n"
    "Mã gồm 3–16 chữ không dấu hoặc số. Mỗi khách dùng một mã được một lần. Gõ /huy để thôi."
)


def coupon_code(text: str) -> str:
    """Khách gõ thường, gõ có khoảng trắng cũng nhận. Sai dạng trả chuỗi không khớp mã nào."""
    code = re.sub(r"\s+", "", text or "").upper()
    return code if COUPON_RE.fullmatch(code) else "?"


def coupon_level_ok(level: str) -> bool:
    found = re.fullmatch(r"([pv])(\d{1,8})", level or "")
    return bool(found) and 0 < int(found[2]) <= (MAX_OFF_BPS if found[1] == "p" else 5_000_000)


def parse_coupon(text: str) -> tuple[str, str, int, int] | None:
    """"TET10 10% 50 7" → (mã, mức, số lượt, số ngày)."""
    parts = (text or "").split()
    if len(parts) != 4 or not COUPON_RE.fullmatch(parts[0].upper()) or not all(x.isdigit() and x.isascii() for x in parts[2:]):
        return None
    level = f"p{parse_percent(parts[1], MAX_OFF_BPS) or 0}" if parts[1].endswith("%") else f"v{parse_amount(parts[1]) or 0}"
    uses, days = int(parts[2]), int(parts[3])
    if not coupon_level_ok(level) or not 0 < uses <= COUPON_MAX_USES or not 0 < days <= COUPON_MAX_DAYS:
        return None
    return parts[0].upper(), level, uses, days


def coupon_level(level: str) -> str:
    return f"giảm {percent(int(level[1:]))}" if level[0] == "p" else f"giảm {vnd(int(level[1:]))} mỗi đơn"


def coupon_applied(code: str, off: int) -> str:
    return f"🎟 Mã <b>{esc(code)}</b>: đã giảm {vnd(off)}"


def coupon_state(coupon: Coupon) -> str:
    if coupon.live:
        return "🟢 đang dùng được"
    return "⏹ đã dừng" if coupon.stopped else "⌛ hết lượt" if coupon.used >= coupon.max_uses else "⌛ hết hạn"


def coupon_button(coupon: Coupon) -> str:
    return f"{coupon_state(coupon)[0]} {coupon.code} · {coupon_level(coupon.level)} · {coupon.used}/{coupon.max_uses}"


def admin_coupons(coupons: list[Coupon]) -> str:
    live = sum(c.live for c in coupons)
    return ("🎟 <b>MÃ GIẢM GIÁ</b>\n\n" + (f"{live} mã đang dùng được. Bấm một mã để xem hoặc dừng." if coupons else "Chưa có mã nào.")
            + "\n\nKhi có mã dùng được, khách thấy nút «🎟 Nhập mã giảm giá» ở màn xác nhận mua.")


def admin_coupon(coupon: Coupon, only: Product | None = None) -> str:
    scope = f"Chỉ dùng cho: <b>{esc(only.name)}</b>" if only else "Dùng cho mọi món"
    return (f"🎟 <b>{coupon.code}</b> · {coupon_level(coupon.level)}\n{coupon_state(coupon)}\n{scope}\n\n"
            f"Đã dùng: <b>{coupon.used}/{coupon.max_uses}</b> lượt (gồm mã QR đang chờ trả)\n"
            f"Đã giảm cho khách: <b>{vnd(coupon.given)}</b>\nHạn: {ict_time(coupon.until)}")


def source_costs(rows: list[tuple[Product, bool]], price: int | None = None) -> str:
    """Giá vốn từng nguồn của món, kèm lãi nếu bán giá `price` (PLAN-282)."""
    lines = []
    for product, _ in rows:
        cost = product.cost if product.cost is not None else product.shop_cost
        if cost is None:
            continue
        gain = "" if price is None else f" · lãi {vnd(price - cost)}" if price >= cost else " · ⚠️ vốn cao hơn giá này"
        who = supplier_label(product.supplier) if product.upstream_id is not None else "Shop"
        lines.append(f"• {who}: vốn <b>{vnd(cost)}</b>{gain} · còn {product.stock}")
    return "\n".join(lines) or "• Món này chưa ghi giá vốn"


def admin_quick_note(product: Product, rows: list[tuple[Product, bool]]) -> str:
    return f"\n\n👑 <b>Chỉ admin thấy</b>\n{source_costs(rows, product.price)}"


DEAR_SOURCE_NOTE = ("Bot lấy ở nguồn có vốn không cao hơn giá này. Các nguồn đó hết hàng thì khách thấy giá bằng vốn "
                    "nguồn còn lại, không bán lỗ.")


def admin_item_coupon_confirm(code: str, level: str, uses: int, days: int, product: Product, price: int,
                              sources: list[tuple[Product, bool]]) -> str:
    return (f"🎟 <b>Xem lại mã {code}</b>\n\nChỉ dùng cho: <b>{esc(product.name)}</b>\n"
            f"Mức: <b>{coupon_level(level)}</b>, mua 1 món: {vnd(product.regular_price or product.price)} → <b>{vnd(price)}</b>\n"
            f"Số lượt: <b>{uses}</b>, mỗi khách một lần\nHạn: <b>{days} ngày</b> kể từ lúc tạo\n\n"
            f"{source_costs(sources, price)}\n\n<i>{DEAR_SOURCE_NOTE}</i>")


ASK_COUPON_ITEM = "🎯 Mã này dùng cho món nào? Gõ tên món, ví dụ <code>500$ claude</code>. Gõ /huy để thôi."


# ---------- giá riêng cho một khách (PLAN-282) ----------

def _own_state(once: bool) -> str:
    return "cho 1 đơn" if once else "đến khi tắt"


def own_button(who: User | None, product: Product | None, price: int, once: bool) -> str:
    name = nice_name(product.name)[:22] if product else "món đã xoá"
    return f"{who.label if who else '?'} · {name} · {vnd(price)}" + (" · 1 đơn" if once else "")


def admin_own_list(product: Product | None, count: int, sources: list[tuple[Product, bool]]) -> str:
    if product is None:
        return ("🎁 <b>GIÁ RIÊNG CHO KHÁCH</b>\n\n" + (f"Đang có {count} giá riêng. Bấm để xem hoặc bỏ." if count else "Chưa có giá riêng nào.")
                + "\n\nMuốn đặt: gõ tên món ở nút bên dưới.")
    return (f"🎁 <b>GIÁ RIÊNG CHO KHÁCH</b>\n{esc(product.name)} · đang bán {vnd(product.regular_price or product.price)}\n\n"
            f"{source_costs(sources)}\n\n" + (f"Đang có {count} khách được giá riêng." if count else "Chưa có khách nào được giá riêng."))


def ask_own_who(product: Product) -> str:
    return (f"🎁 <b>{esc(product.name)}</b>\n\nCho khách nào? Bấm khách vừa vào bot bên dưới, hoặc gõ <code>@tênkhách</code> / ID Telegram. "
            "Khách phải từng mở bot. Gõ /huy để thôi.")


def ask_own_price(product: Product, who: User, sources: list[tuple[Product, bool]]) -> str:
    return (f"🎁 Giá riêng cho <b>{esc(who.label)}</b>\n{esc(product.name)} · đang bán {vnd(product.regular_price or product.price)}\n\n"
            f"{source_costs(sources)}\n\nGõ giá muốn bán cho khách này, ví dụ <code>175k</code>. Gõ /huy để thôi.")


def own_price_error(product: Product, price: int | None, sources: list[tuple[Product, bool]]) -> str | None:
    if not price or price <= 0:
        return "Chưa hiểu giá. Gõ ví dụ <code>175k</code> hoặc <code>175000</code>."
    if price >= (product.regular_price or product.price):
        return f"Giá riêng phải thấp hơn giá đang bán ({vnd(product.regular_price or product.price)})."
    costs = [c for c in ((p.cost if p.cost is not None else p.shop_cost) for p, _ in sources) if c is not None]
    if costs and price < min(costs):
        return f"Giá này dưới vốn của mọi nguồn (rẻ nhất {vnd(min(costs))}), bán là lỗ."
    return None


def admin_own_confirm(product: Product, who: User, price: int, sources: list[tuple[Product, bool]]) -> str:
    return (f"🎁 <b>Xem lại giá riêng</b>\n\nKhách: <b>{esc(who.label)}</b>\nMón: <b>{esc(product.name)}</b>\n"
            f"Giá: {vnd(product.regular_price or product.price)} → <b>{vnd(price)}</b>\n\n{source_costs(sources, price)}\n\n"
            f"<i>{DEAR_SOURCE_NOTE}</i>")


def admin_own(product: Product, who: User, price: int, once: bool, sources: list[tuple[Product, bool]]) -> str:
    return (f"🎁 <b>{esc(who.label)}</b> đang được giá riêng\n\n{esc(product.name)}: <b>{vnd(price)}</b> ({_own_state(once)})\n"
            f"Giá thường: {vnd(product.regular_price or product.price)}\n\n{source_costs(sources, price)}")


def own_price_told(product: Product, price: int, once: bool) -> str:
    return (f"🎁 Shop có giá riêng cho bạn:\n<b>{esc(nice_name(product.name))}</b>: "
            f"<s>{vnd(product.regular_price or product.price)}</s> <b>{vnd(price)}</b>"
            + ("\nÁp dụng cho 1 đơn." if once else "") + "\n\nBấm nút bên dưới để mua, không cần nhập mã.")


def admin_coupon_confirm(code: str, level: str, uses: int, days: int, at_cost: list[Product]) -> str:
    text = (f"🎟 <b>Xem lại mã {code}</b>\n\nMức: <b>{coupon_level(level)}</b>\nSố lượt: <b>{uses}</b>, mỗi khách một lần\n"
            f"Hạn: <b>{days} ngày</b> kể từ lúc tạo\n\nDùng cho mọi món trong bot. Không cộng dồn với khuyến mãi hay giá CTV: "
            "khách được giá thấp nhất.")
    if at_cost:
        text += (f"\n\n⚠️ {len(at_cost)} món bán đúng giá vốn (không lãi, không lỗ) khi khách mua 1 món bằng mã này:\n"
                 + _names([esc(p.name) for p in at_cost], 10))
    return text


COUPON_TAKEN = "Tên mã này đã có rồi (kể cả mã cũ đã dừng). Chọn tên khác."


# ---------- hạ giá bán lâu dài (PLAN-269) ----------

def ask_sell_price(row: PriceRow) -> str:
    return (f"✍️ <b>{esc(row.name)}</b> đang bán {vnd(row.price)}, vốn {vnd(row.cost)}.\n\n"
            f"Gõ giá muốn bán, ví dụ <code>{max(row.price * 9 // 1000 * 100, row.cost + row.fee + 100)}</code>. "
            f"{sell_price_floor(row)} Gõ /huy để thôi.")


def sell_price_floor(row: PriceRow) -> str:
    fee = f" (gồm {vnd(row.fee)} phí SePay)" if row.fee else ""
    if row.base > row.cost:
        return f"Thấp nhất là giá lẻ của nguồn: {vnd(row.base + row.fee)}{fee}. Muốn thấp hơn nữa thì dùng 🔥 Khuyến mãi."
    return f"Phải cao hơn {vnd(row.cost + row.fee)}{fee}." if row.fee else f"Phải cao hơn giá vốn {vnd(row.cost)}."

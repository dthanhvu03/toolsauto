"""Cộng tác viên và khoá API đại lý."""

from __future__ import annotations

import re

from store import pricing
from store.db import ApiKey, Product, User
from store.texts.common import (
    CTV_MAX_BPS,
    _line,
    _num,
    button_icon,
    esc,
    icon,
    local_time,
    parse_amount,
    parse_percent,
    percent,
    vnd,
)

# ---------- cộng tác viên (PLAN-231) ----------

CTV_PRESETS = (200, 300, 500)  # từ 7% món FatCat gần như hết lãi; cần thì gõ mức khác
CTV_ASK_WHO = ("🤝 <b>Thêm cộng tác viên</b>\n\nGửi @username hoặc ID Telegram của họ (họ phải bấm /start bot trước). "
               "Gõ /huy để thôi.")
CTV_ASK_LEVEL = f"✍️ Gõ mức giảm (%), ví dụ <code>4</code> hoặc <code>3,5</code>. Tối đa {CTV_MAX_BPS // 100}%. Gõ /huy để thôi."
CTV_REQUEST_SENT = ("🤝 <b>Đã gửi yêu cầu làm cộng tác viên</b>\n\nShop duyệt xong, bot nhắn bạn ngay và mọi giá trong "
                    "🛒 Mua hàng tự đổi sang giá CTV.")
CTV_REQUEST_WAIT = "🤝 Yêu cầu làm cộng tác viên của bạn đã tới shop rồi, bạn chờ shop duyệt nhé."
CTV_REJECTED = "🤝 Shop chưa nhận thêm cộng tác viên lúc này. Bạn vẫn mua theo giá lẻ bình thường."
CTV_ENDED = "🤝 Mức giá cộng tác viên của bạn đã dừng. Từ giờ bạn mua theo giá lẻ."


def ctv_welcome(bps: int) -> str:
    return (f"🤝 <b>Bạn đã là cộng tác viên</b>\n\nBạn được giảm <b>{percent(bps)}</b> khi mua trong bot, một số món có giá CTV riêng. "
            "Bấm 🛒 Mua hàng, giá đang hiện đã là giá CTV.")


def _buyer_lines(stats: dict[str, int]) -> str:
    return "<pre>" + "\n".join([
        _line("Đơn", str(stats["orders"])), _line("Món", str(stats["items"])),
        _line("Doanh thu", _num(stats["revenue"])), _line("Lãi của shop", _num(stats["profit"]))]) + "</pre>"


def admin_ctv_request(user: User, stats: dict[str, int]) -> str:
    return (f"🤝 <b>{esc(user.label)}</b> xin làm cộng tác viên\nTên: {esc(user.first_name or '–')} · ID <code>{user.user_id}</code>\n\n"
            f"30 ngày qua (đồng)\n{_buyer_lines(stats)}\nBấm một mức giảm để duyệt:")


# Mốc tự nâng: doanh thu 30 ngày → mức giảm.
CTV_MAX_TIERS = 5


def tier_for(tiers: list[tuple[int, int]], revenue: int) -> int:
    """Mức giảm (bps) của mốc cao nhất đã đạt; 0 = chưa đạt mốc nào."""
    return max((bps for need, bps in tiers if revenue >= need), default=0)


def next_tier(tiers: list[tuple[int, int]], revenue: int, current: int) -> tuple[int, int] | None:
    """(còn thiếu bao nhiêu tiền, mức sẽ lên) của mốc gần nhất cao hơn mức đang có."""
    return next(((need - revenue, bps) for need, bps in sorted(tiers) if revenue < need and bps > current), None)


def parse_tier(text: str) -> tuple[int, int] | None:
    """"500k 5%" → (500000, 500)."""
    parts = (text or "").split()
    if len(parts) != 2:
        return None
    amount, bps = parse_amount(parts[0]), parse_percent(parts[1])
    return (amount, bps) if amount and bps else None


ASK_CTV_TIER = ("✍️ Gõ <b>doanh thu 30 ngày</b> rồi <b>mức giảm</b>, ví dụ <code>500k 5%</code>.\n"
                "Gõ lại số tiền của mốc đã có là đổi mức của mốc đó. Gõ /huy để thôi.")
CTV_TIER_ORDER = "Mốc doanh thu cao hơn phải có mức giảm cao hơn. Xem lại các mốc đang có."


def tier_button(tier: tuple[int, int]) -> str:
    return f"🗑 Xoá mốc {vnd(tier[0])} → {percent(tier[1])}"


def admin_ctv_tiers(tiers: list[tuple[int, int]], at_cost: list[tuple[int, int]]) -> str:
    """`at_cost`: (mức giảm, số món đang bán sẽ chạm giá vốn ở mức đó)."""
    body = "\n".join(f"• Mua từ <b>{vnd(need)}</b> → giảm <b>{percent(bps)}</b>" for need, bps in tiers) \
        if tiers else "Chưa có mốc nào, bot không tự nâng ai."
    warn = "".join(f"\n⚠️ Ở mức {percent(bps)} có {count} món bán bằng giá vốn, shop không có lãi." for bps, count in at_cost if count)
    return (f"📈 <b>MỐC TỰ NÂNG CTV</b>\n\n{body}{warn}\n\n"
            "Tính theo đơn đã giao trong 30 ngày gần nhất, đã trừ tiền hoàn. CTV đạt mốc là bot tự nâng, báo họ và báo anh. "
            "Bot chỉ nâng, không tự hạ: muốn hạ thì anh bấm mức trong thẻ của CTV đó.")


def ctv_raised(bps: int) -> str:
    return (f"🎉 <b>Bạn vừa lên mức giảm {percent(bps)}</b>\n\nCảm ơn bạn đã mua đều trong 30 ngày qua. "
            "Giá trong 🛒 Mua hàng đã đổi theo mức mới.")


def admin_ctv_raised(user: User, before: int, bps: int, revenue: int) -> str:
    return (f"📈 CTV <b>{esc(user.label)}</b> đạt mốc: mua {vnd(revenue)} trong 30 ngày, "
            f"bot đã nâng {percent(before)} → <b>{percent(bps)}</b>.")


def admin_ctv_list(rows: list[tuple[User, dict[str, int]]], link: str) -> str:
    head = f"🤝 <b>CỘNG TÁC VIÊN</b> ({len(rows)})\n\nCTV mua ngay trong bot, giá tự giảm theo mức anh đặt, không bao giờ dưới giá vốn."
    return head + f"\n\nGửi link này cho người muốn làm CTV, họ bấm vào là yêu cầu tới anh duyệt:\n<code>{esc(link)}</code>"


CTV_PRODUCT_PRESETS = ("p200", "p300", "p500", "p1000")


def ctv_floor(product: Product) -> int:
    return max(product.cost or 0, product.shop_cost or 0)


def ctv_rule_label(code: str | None) -> str:
    rule = pricing.decode(code)
    if rule is None:
        return "theo mức từng người"
    if not rule.value:
        return "không giảm"
    return f"giảm {percent(rule.value) if rule.kind == 'pct' else vnd(rule.value)}"


def parse_ctv_rule(text: str, product: Product) -> str | None:
    """"8%" → giảm 8% · "340k" → giá CTV 340.000đ, lưu thành số tiền giảm để giá lẻ đổi thì giá CTV đổi theo.
    Trả None khi không hiểu, cao hơn giá lẻ, hoặc dưới giá vốn."""
    raw = (text or "").strip()
    if raw.endswith("%"):
        if re.fullmatch(r"0+([.,]0+)?\s*%", raw):
            return "p0"
        bps = parse_percent(raw)
        return f"p{bps}" if bps else None
    price = parse_amount(raw)
    if price is None or not max(ctv_floor(product), 1) <= price <= product.price:
        return None
    return f"v{product.price - price}" if price < product.price else "p0"


def ask_ctv_price(product: Product) -> str:
    floor = ctv_floor(product)
    return (f"✍️ <b>{esc(product.name)}</b>\n\nGõ giá CTV, ví dụ <code>{product.price * 95 // 100}</code>, "
            "hoặc mức giảm, ví dụ <code>8%</code> (<code>0%</code> = không giảm món này).\n"
            f"Giá lẻ {vnd(product.price)}" + (f" · giá vốn {vnd(floor)}, không đặt thấp hơn được" if floor else "")
            + ". Gõ /huy để thôi.")


def admin_ctv_products(total: int, own: int, page: int, pages: int) -> str:
    return (f"💲 <b>GIÁ CTV TỪNG MÓN</b> · {total} món đang bán" + (f" · trang {page + 1}/{pages}" if pages > 1 else "")
            + f"\n\n🔒 = có giá CTV riêng ({own} món), áp cho mọi CTV. Món còn lại giảm theo mức từng người.\n"
              "Bấm một món để đặt:")


def ctv_product_button(product: Product, price: int) -> str:
    # cắt ở giữa: đuôi tên là ký hiệu bảo hành (BHF / KBH), mất nó thì ba món Claude trông y hệt nhau
    name = product.name if len(product.name) <= 32 else product.name[:20].rstrip() + "…" + product.name[-10:].lstrip()
    tail = f"{vnd(product.price)} → {vnd(price)}" if product.ctv_rule else vnd(product.price)
    return f"{'🔒 ' if product.ctv_rule else ''}{button_icon(product.name)}{name} · {tail}"


def admin_ctv_product(product: Product, prices: list[tuple[str, int]]) -> str:
    """`prices`: (ai, giá CTV). Món có giá riêng chỉ có một dòng vì mọi CTV mua cùng giá."""
    floor = ctv_floor(product)
    lines = [_line("Giá lẻ", _num(product.price))] + ([_line("Giá vốn", _num(floor))] if floor else [])
    text = (f"🤝 <b>GIÁ CTV</b> · {icon(product.name)} {esc(product.name)}\n\nĐang dùng: <b>{ctv_rule_label(product.ctv_rule)}</b>\n\n"
            "<i>(đồng)</i>\n<pre>" + "\n".join(lines) + "</pre>\n"
            + "\n".join(f"• {who}: <b>{vnd(price)}</b>" + (f" · lãi {vnd(price - floor)}" if floor else "") for who, price in prices))
    if floor and any(price <= floor for _, price in prices):
        text += "\n\n⚠️ Ở mức này món bán bằng giá vốn, shop không có lãi."
    return text


def ctv_button(user: User, stats: dict[str, int]) -> str:
    return f"{user.label} · −{percent(user.ctv_bps)} · 30 ngày {vnd(stats['revenue'])}"


def admin_ctv(user: User, stats: dict[str, int], floored: list[Product], auto: str = "") -> str:
    state = f"Đang giảm <b>{percent(user.ctv_bps)}</b>, trừ món có giá CTV riêng" if user.ctv_bps else "Chưa là cộng tác viên"
    text = (f"🤝 <b>{esc(user.label)}</b>\nTên: {esc(user.first_name or '–')} · ID <code>{user.user_id}</code>\n{state}{auto}\n\n"
            f"<b>Mua 30 ngày qua</b> <i>(đồng)</i>\n{_buyer_lines(stats)}")
    if floored:
        names = "\n".join(f"• {esc(p.name)}: {vnd(p.price)}" for p in floored[:8])
        more = f"\n… và {len(floored) - 8} món nữa" if len(floored) > 8 else ""
        text += f"\n⚠️ <b>Ở mức này các món sau bán bằng giá vốn, shop không có lãi:</b>\n{names}{more}"
    return text


ASK_ADJUST = (
    "💵 Gửi theo mẫu:\n<code>@username số_tiền lý do</code>\n\n"
    "Cộng: <code>@abc 50000 hoàn đơn 12</code>\nTrừ: <code>@abc -20000 cộng nhầm</code>"
)
ASK_DISCOUNT = "% Gõ mức giảm mới, ví dụ <code>2</code> hoặc <code>2.5</code> (đơn vị %)."


def key_granted(key: ApiKey, raw: str, api_url: str) -> str:
    url = esc(api_url) if api_url else "(chưa cài STORE_API_PUBLIC_URL)"
    return (
        f"✅ Đã cấp khóa cho {esc(key.user_label)}\n\n"
        f"<code>{esc(raw)}</code>\n\n"
        "⚠️ Gửi ngay cho họ và lưu lại: bot không lưu khóa thô nên sau này không xem lại được, "
        "mất thì phải cấp lại khóa mới.\n\n"
        f"Địa chỉ API: {url}\n"
        "Mở địa chỉ đó trên trình duyệt để xem hướng dẫn gọi.\n\n"
        "Mỗi lệnh mua (POST /api/v1/orders và POST /api/buy) phải kèm <code>request_id</code> riêng; gọi lại cùng request_id "
        "thì nhận lại đơn cũ, không trừ tiền lần hai.\n\n"
        f"Khóa bán được ngay mọi sản phẩm đang bán, giảm {percent(key.discount_bps)}. "
        "Muốn chặn họ bán sản phẩm nào thì vào 📦 Sản phẩm được bán tích chặn."
    )


def admin_key(key: ApiKey, blocked: int) -> str:
    used = local_time(key.last_used_at) if key.last_used_at else "chưa dùng"
    return (
        f"🔑 <b>{esc(key.user_label)}</b>\n\n"
        f"Khóa: <code>{esc(key.prefix)}…</code>\n"
        f"Giảm: {percent(key.discount_bps)}\n"
        f"Sản phẩm bị chặn: {blocked}\n"
        f"Cấp lúc: {local_time(key.created_at)}\n"
        f"Dùng gần nhất: {used}"
    )


def admin_key_button(key: ApiKey, blocked: int) -> str:
    tail = f" · chặn {blocked}" if blocked else ""
    return f"{key.user_label} · giảm {percent(key.discount_bps)}{tail}"


def admin_key_blocks(key: ApiKey) -> str:
    return (
        f"📦 <b>Sản phẩm được bán · {esc(key.user_label)}</b>\n\n"
        "✅ được bán · 🚫 bị chặn. Bấm để đổi."
    )

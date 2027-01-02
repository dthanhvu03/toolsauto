"""Admin: món, tăng giá bán, sửa nội dung, kho, hàng dự trữ."""

from __future__ import annotations

import re
from datetime import datetime, timezone

from store import fill
from store.db import Product
from store.pricing import FEE_FROM_VND, SMALL_ORDER, Markup, PriceRow, Projection
from store.suppliers import FATCAT
from store.suppliers import icon as supplier_icon
from store.suppliers import label as supplier_label
from store.texts.common import (
    CUSTOM_ICONS,
    PREVIEW_MAX_ROWS,
    Brand,
    _line,
    _num,
    _pct,
    _signed,
    button_icon,
    esc,
    icon,
    ict_time,
    local_time,
    markup_label,
    vnd,
)
from store.texts.money import SupplierStat, _supplier_todo
from store.texts.shop import CONTACT_NOTE, contact_note, price_line, promo_off


def admin_product(product: Product, base: int | None = None, rule: str = "", why: str = "") -> str:
    """base: giá lẻ FatCat; rule: mức tăng đang áp cho món (hàng FatCat)."""
    if not product.available:
        state = ("⛔ FatCat đã ngừng bán món này cho khóa của bạn" if product.supplier == FATCAT
                 else f"⛔ Nguồn {supplier_label(product.supplier)} đang tắt hoặc đã ngừng bán món này")
    else:
        state = "🟢 Đang bán" if product.active else f"⏸ Đang ẩn: {esc(why)}" if why else "⏸ Đang ẩn"
    text = product.description
    if len(text) > 220:  # màn quản lý chỉ cần nhận ra món; khách vẫn thấy đủ
        text = text[:220].rstrip() + "…"
    desc = f"\n<i>{esc(text)}</i>\n" if text else ""
    source = ""
    if product.upstream_id is not None:
        margin = product.price - (product.cost or 0)
        markup_note = f"💲 Giá lẻ FatCat {vnd(base)} · bạn tăng: <b>{rule}</b>\n" if base is not None else ""
        source = (f"🐱 Nguồn FatCat #{product.upstream_id} · giá vốn {vnd(product.cost or 0)} · "
                  f"lãi {vnd(margin)}/món\n{markup_note}Giá, tên, tồn kho tự cập nhật theo FatCat.\n")
        if product.supplier != FATCAT:
            who = supplier_label(product.supplier)
            source = (f"{supplier_icon(product.supplier)} Nguồn {who} · mã {esc(product.upstream_ref)} · giá vốn {vnd(product.cost or 0)} · "
                      f"lãi {vnd(margin)}/món\n"
                      + (f"💲 Mức tăng: <b>{rule}</b>\n" if rule else "") + f"Giá vốn, tồn kho tự cập nhật theo {who}; tên và mô tả anh sửa được.\n")
    return (
        f"{icon(product.name)} <b>{esc(product.name)}</b> (#{product.id})\n{desc}\n"
        + (f"🔥 Khuyến mãi: <s>{vnd(product.regular_price)}</s> <b>{vnd(product.price)}</b> ({promo_off(product)}) tới "
           f"{ict_time(product.promo_until)}\n" if product.regular_price else f"💰 Giá bán: {vnd(product.price)}\n")
        + (f"🤝 Shop làm trực tiếp · {'🕓 làm trước, khách trả sau' if product.pay_later else '💳 khách trả trước rồi mới làm'}"
           f". Khách thấy:\n<i>{contact_note(product)}</i>\n"
           + (f"🏷 Giá gốc: {vnd(product.shop_cost)} · lãi {vnd(product.price - product.shop_cost)}/món\n"
              if product.shop_cost else "🏷 Giá gốc: chưa ghi\n") if product.contact_only
           else f"🗄️ Tồn kho: {product.stock}\n") +
        f"{source}"
        f"{state}"
    )


def markup_button(markup: Markup) -> str:
    return "Giá lẻ FatCat" if not markup.value else markup_label(markup)


def margin(price: int, cost: int) -> str:
    """Lãi trên giá bán, 1 số lẻ kiểu Việt: 10,9%."""
    return f"{(price - cost) * 100 / price:.1f}".replace(".", ",").replace(",0", "") + "%" if price else "0%"


def fee_note(fee: int) -> str:
    return f" + {vnd(fee)} phí SePay" if fee else ""


def fee_changed(fee: int, changed: int) -> str:
    return (f"✅ Đã cộng {vnd(fee)} phí SePay vào giá món ({changed} món đổi giá). Món giá nhập dưới "
            f"{vnd(FEE_FROM_VND)} giữ giá cũ; món lãi dưới {vnd(fee)} thì đơn dưới {SMALL_ORDER} cái trả QR cộng "
            f"{vnd(fee)} một lần, khách chỉ thấy giá. Từ giờ bot tự cộng tiền mọi lượt, không "
            "dừng ở 50 giao dịch.\nCần bật trên my.sepay.vn: webhook và «Cho phép vượt gói»." if fee else
            f"✅ Đã bỏ phí SePay khỏi giá ({changed} món đổi giá). Bot lại dừng tự cộng khi đủ hạn mức SePay trong tháng.")


def admin_markup(current: Markup, rows: list[PriceRow], supplier: str = FATCAT, fee: int = 0) -> str:
    """Màn 💲 Giá bán của một nguồn: mức đang dùng + bảng giá nguồn → giá đang bán của từng món."""
    own_count = sum(1 for r in rows if r.own)
    own = f"\n🔒 {own_count} món có giá riêng (giữ nguyên khi đổi mức chung)." if own_count else ""
    table = [price_line(r, current) for r in rows[:PREVIEW_MAX_ROWS]]
    if len(rows) > PREVIEW_MAX_ROWS:
        table.append(f"… và {len(rows) - PREVIEW_MAX_ROWS} món khác")
    who = supplier_label(supplier)
    base = f"giá lẻ {who}" if supplier == FATCAT else f"giá vốn {who}"
    return (
        f"💲 <b>GIÁ BÁN · {supplier_icon(supplier)} {who}</b>\n\n"
        f"Đang dùng cho mọi món: <b>{markup_label(current, supplier)}{fee_note(fee)}</b>{own}\n\n"
        f"📋 <b>Bảng giá</b> (giá {who} → giá bạn bán · lãi/món)\n"
        + ("\n".join(table) or f"Chưa có món {who} nào.")
        + f"\n\nGiá bán = {base} + phần tăng{fee_note(fee)}{' (món giá nhập dưới 5.000đ không cộng; lãi trên chưa trừ phí này)' if fee else ''}. % làm tròn lên 1.000đ (món dưới 10.000đ: 100đ); "
        "số tiền thì cộng đúng. Không bán dưới giá vốn.\n"
        "Bấm một mức để <b>xem trước</b> giá và dòng tiền. Chưa đổi gì cho tới khi bấm ✅ Áp dụng."
    )


def _retail(row: PriceRow) -> str:
    return f"lẻ FatCat {vnd(row.base)} · " if row.supplier == FATCAT else ""


def admin_product_markup(row: PriceRow, current_global: Markup) -> str:
    using = markup_label(row.own) if row.own else f"theo mức chung ({markup_label(current_global, row.supplier)})"
    return (
        f"💲 <b>Giá riêng: {esc(row.name)}</b>\n\n"
        f"Vốn {vnd(row.cost)} · {_retail(row)}đang bán <b>{vnd(row.price)}</b>\n"
        f"Đang dùng: <b>{using}</b>\n\n"
        "Các nút trên cùng hạ giá so với giá đang bán; các nút + đặt lại mức cộng thêm vào vốn.\n"
        "Bấm một mức để xem trước. Giá riêng giữ nguyên khi bạn đổi mức chung."
    )


def _preview_row(row: PriceRow, keep_own: bool) -> str:
    if row.new_price == row.price:
        sell = f"Bán <b>{vnd(row.price)}</b> (không đổi)"
    else:
        sell = f"Bán {vnd(row.price)} → <b>{vnd(row.new_price)}</b>"
    own = f"\n   🔒 giá riêng {markup_label(row.own)}, không đổi theo mức chung" if keep_own and row.own else ""
    return (
        f"{icon(row.name)} <b>{esc(row.name)}</b>\n"
        f"   Vốn {vnd(row.cost)}" + (f" · lẻ FatCat {vnd(row.base)}" if row.supplier == FATCAT else "") + "\n"
        f"   {sell} · lãi <b>{vnd(row.new_price - row.cost)}</b>/món ({margin(row.new_price, row.cost)}){own}"
    )


def markup_preview(markup: Markup | None, rows: list[PriceRow], days: int, upstream_balance: int | None,
                   single: bool, supplier: str = FATCAT) -> str:
    title = f"Giá riêng {esc(rows[0].name)}" if single and rows else f"Mọi món {supplier_label(supplier)}"
    lines = [f"💲 <b>Xem trước: {markup_label(markup)}</b> · {title}",
             "⚠️ <b>Chưa áp dụng.</b> Bấm ✅ Áp dụng để đổi giá cho khách.", ""]
    lines += [_preview_row(r, keep_own=not single) for r in rows[:PREVIEW_MAX_ROWS]]
    if len(rows) > PREVIEW_MAX_ROWS:
        lines.append(f"… và {len(rows) - PREVIEW_MAX_ROWS} món khác")
    if not rows:
        lines.append(f"Chưa có món {supplier_label(supplier)} nào đang mở bán.")
    lines += ["", *flow_lines(Projection.of(rows), rows, days, upstream_balance, supplier_label(supplier))]
    return "\n".join(lines)


def flow_lines(p: Projection, rows: list[PriceRow], days: int, upstream_balance: int | None,
               who: str = "FatCat") -> list[str]:
    new_cost = p.new_revenue - p.new_profit
    if p.sold:
        diff = p.new_profit - p.profit
        lines = [
            f"📊 <b>Dòng tiền nếu bán như {days} ngày qua</b> ({p.sold} món)",
            f"💰 Khách trả: {vnd(p.revenue)} → <b>{vnd(p.new_revenue)}</b>",
            f"📦 Trả {who}: {vnd(new_cost)}",
            f"📈 Lãi: {vnd(p.profit)} → <b>{vnd(p.new_profit)}</b> ({'+' if diff >= 0 else '-'}{vnd(abs(diff))})",
        ]
    else:
        lines = [f"📊 Chưa có đơn nào trong {days} ngày qua để ước tính dòng tiền. Mỗi món bán ra lãi như trên."]
    total_cost = sum(r.cost for r in rows)
    if rows:
        lines.append(f"📐 Lãi trung bình mỗi món: {margin(sum(r.new_price for r in rows), total_cost)} giá bán")
    if upstream_balance is not None and total_cost:
        covers = upstream_balance * sum(r.new_price for r in rows) // total_cost
        lines.append(f"👛 Ví {who} {vnd(upstream_balance)} đủ giao ~{vnd(covers)} tiền hàng theo giá này")
    return lines


def markup_applied(markup: Markup | None, changed: int, name: str | None, supplier: str = FATCAT) -> str:
    target = f"<b>{esc(name)}</b>" if name else f"mọi món {supplier_label(supplier)}"
    return (f"✅ Đã áp dụng <b>{markup_label(markup, supplier)}</b> cho {target}. Đổi giá {changed} món.\n"
            "Khách thấy giá mới ngay. Các lần đồng bộ sau vẫn giữ mức tăng này.")


def ask_markup(supplier: str = FATCAT) -> str:
    return ASK_MARKUP if supplier == FATCAT else ASK_MARKUP.replace("= giữ giá lẻ FatCat", "= bán bằng giá vốn")


ASK_MARKUP = (
    "✍️ Gõ mức tăng, ví dụ:\n"
    "<code>12%</code> hoặc <code>7,5%</code> (tăng theo %)\n"
    "<code>3k</code> hoặc <code>3000</code> (tăng số tiền mỗi món)\n"
    "<code>0</code> = giữ giá lẻ FatCat. Gõ /huy để thôi."
)


def admin_product_button(product: Product) -> str:
    mark = "" if product.on_sale else "⏸ "
    mark += f"{supplier_icon(product.supplier)} " if product.upstream_id is not None else ""
    return f"{mark}{button_icon(product.name)}{product.name} · {vnd(product.price)} · {'💬' if product.contact_only else product.stock}"


ASK_NEW_PRODUCT = (
    "➕ Gửi sản phẩm mới theo mẫu:\n<code>Tên | Giá | Mô tả</code>\n\n"
    "Ví dụ: <code>Link Gemini Pro 18 tháng | 19999 | Dùng trong 1 tiếng</code>\n"
    "Mô tả có thể bỏ trống. Gõ /huy để thôi."
)
EDIT_LABELS = {"name": "Tên", "description": "Mô tả", "contact_note": "Lời dặn khách"}
EDIT_MAX = {"name": 150, "description": 3_000, "contact_note": 600}  # màn sửa hiện đủ nội dung trong một tin 4096 ký tự


def edit_value(product: Product, field: str) -> str:
    """Nội dung đang có (chữ thường, không thẻ HTML). Lời dặn chưa sửa thì là câu mặc định."""
    if field == "contact_note" and not product.contact_note:
        return re.sub(r"</?b>", "", CONTACT_NOTE)
    return getattr(product, field)


def _edit_current(product: Product, field: str) -> str:
    value = edit_value(product, field)
    if len(value) > EDIT_MAX[field]:
        value = value[:EDIT_MAX[field]] + "…"
    return f"<pre>{esc(value)}</pre>" if value else "<i>(đang trống)</i>"


def ask_edit_text(product: Product, field: str) -> str:
    what = EDIT_LABELS[field]
    clear = "\n• Xoá trắng mô tả: gửi dấu <code>-</code>" if field == "description" else (
        "\n• Về câu mặc định: gửi dấu <code>-</code>" if field == "contact_note" else "")
    return (f"✏️ <b>{what} hiện tại</b> (chạm để chép)\n{_edit_current(product, field)}\n"
            f"• Sửa vài chữ: gửi <code>chữ cũ =&gt; chữ mới</code>, mỗi dòng một chỗ\n"
            f"• Thay hết: gửi nguyên {what.lower()} mới{clear}\n"
            "Gõ /huy để thôi.")


def edit_text_done(product: Product, field: str) -> str:
    return f"✅ Đã lưu. <b>{EDIT_LABELS[field]} bây giờ</b>:\n{_edit_current(product, field)}"


def apply_edit(current: str, text: str, field: str) -> tuple[str, str | None]:
    """Nội dung mới của tên / mô tả từ tin admin gõ. Mọi dòng có «=>» là sửa từng chỗ, còn lại là thay hết.
    Trả (nội dung, lỗi HTML); có lỗi thì không lưu gì."""
    lines = [line for line in text.splitlines() if line.strip()]
    if lines and all("=>" in line for line in lines):
        value = current
        for line in lines:
            old, _, new = (part.strip() for part in line.partition("=>"))
            if not old or old not in value:
                return current, (f"Không thấy «{esc(old[:200])}» trong {EDIT_LABELS[field].lower()}, chưa sửa gì. "
                                 "Anh chép đúng chữ cũ (cả hoa, thường) rồi gửi lại.")
            value = value.replace(old, new)
    else:
        value = "" if field != "name" and text.strip() == "-" else text
    value = value.strip()
    if field == "name":
        value = " ".join(value.split())
        if not value:
            return current, "Tên không được để trống. Anh gửi lại tên."
    if len(value) > EDIT_MAX[field]:
        return current, f"{EDIT_LABELS[field]} dài quá {EDIT_MAX[field]} ký tự (đang {len(value)}). Anh gửi bản ngắn hơn."
    return value, None
ASK_PRICE = "💰 Gõ giá mới (ví dụ <code>155000</code> hoặc <code>155k</code>). Gõ /huy để thôi."
ASK_SHOP_COST = ("🏷 Gõ giá gốc của món (ví dụ <code>310k</code>; <code>0</code> là không ghi). Mỗi đơn làm xong, "
                 "bot tự ghi số này vào khoản chi. Gõ /huy để thôi.")
ASK_GRANT = "🔑 Gửi @username hoặc ID Telegram của người được cấp khóa (họ phải bấm /start bot trước)."

ADMIN_ICONS = (
    "🎨 <b>Logo hãng</b>\n\n"
    "Bot tự gắn icon theo tên sản phẩm (CapCut 🎬, ChatGPT 🤖, Gemini ✨…). Muốn hiện <b>logo thật</b> của hãng: "
    "bấm tên hãng rồi gửi emoji logo đó (emoji động/tuỳ chỉnh trong bộ emoji Telegram).\n\n"
    "Cần: tài khoản tạo bot có <b>Telegram Premium</b>. Logo hiện trong bot; kênh vẫn dùng icon thường.\n"
    "✅ = đã gắn logo."
)


def admin_icon_button(brand: Brand) -> str:
    return f"{'✅' if brand.key in CUSTOM_ICONS else '➖'} {brand.emoji} {brand.label}"


def ask_icon(brand: Brand) -> str:
    return (
        f"🎨 <b>Logo {esc(brand.label)}</b>\n\n"
        f"Gửi vào đây <b>một emoji logo {esc(brand.label)}</b> (mở bảng emoji → bộ emoji có logo hãng → bấm chọn → gửi).\n"
        "Mẹo: thấy logo đó trong tin của bot/kênh khác thì bấm giữ vào emoji để thêm bộ đó.\n"
        "Gõ /huy để thôi."
    )


ICON_NOT_FOUND = "Tin này không có emoji tuỳ chỉnh nào. Gửi đúng emoji logo (cần Telegram Premium), hoặc gõ /huy."


def icon_saved(brand: Brand) -> str:
    return (
        f"✅ Đã gắn logo {icon(brand.label)} <b>{esc(brand.label)}</b>.\n\n"
        "Nhìn nút bên dưới: thấy logo thật là xong. Nếu chỉ thấy emoji thường thì tài khoản tạo bot "
        "chưa có Telegram Premium (bấm 🗑 Bỏ logo để quay về icon thường)."
    )


def ask_stock(product: Product) -> str:
    return (
        f"➕ <b>Nhập kho: {esc(product.name)}</b>\n\n"
        "Dán hàng vào đây, <b>mỗi dòng một món</b>. Gửi được nhiều tin liền nhau hoặc file .txt.\n"
        "Món trùng với hàng đã có sẽ tự bỏ qua. Nhập xong bấm nút bên dưới."
    )


def stock_progress(product: Product, added: int, dup: int, session_added: int) -> str:
    dup_text = f" (bỏ {dup} món trùng)" if dup else ""
    return (
        f"📥 Đã thêm <b>{added}</b>{dup_text}.\n"
        f"Lượt nhập này: {session_added} · "
        + (f"Dự trữ: <b>{product.reserve}</b>\n\n" if product.upstream_id is not None else f"Tồn kho: <b>{product.stock}</b>\n\n") +
        "Dán tiếp hoặc bấm Xong."
    )


def reserve_age(oldest: str) -> str:
    """Món dự trữ cũ nhất nhập bao lâu trước; nói tuổi vì hạn bảo hành của nguồn tính từ lúc mua."""
    minutes = max(int((datetime.now(timezone.utc) - datetime.fromisoformat(oldest)).total_seconds() // 60), 0)
    return f"{minutes} phút" if minutes < 60 else f"{minutes // 60} giờ" if minutes < 48 * 60 else f"{minutes // 1440} ngày"


def reserve_line(count: int, oldest: str | None) -> str:
    """Dòng hàng dự trữ ở màn món của admin."""
    if not count or not oldest:
        return ""
    return (f"\n🧺 Dự trữ: <b>{count}</b> món, món cũ nhất nhập {reserve_age(oldest)} trước. "
            "Mỗi đơn bot ngẫu nhiên giao dự trữ hoặc lấy ở nguồn; hết dự trữ thì luôn lấy ở nguồn.")


def reserve_overview(items: list[dict]) -> str:
    """Màn tổng hàng dự trữ trong /admin: mỗi món còn mấy, cũ nhất bao lâu — xem nhanh không cần mở từng món."""
    if not items:
        return ("🧺 <b>HÀNG DỰ TRỮ</b>\n\nChưa có món nào có hàng dự trữ. Dự trữ là hàng mua sẵn bỏ vào thư mục; "
                "mỗi đơn bot ngẫu nhiên giao dự trữ hoặc lấy ở nguồn.")
    by: dict[str, tuple[int, str]] = {}
    for it in items:
        name, added = it["name"], it["added_at"]
        cur = by.get(name)
        by[name] = (cur[0] + 1, min(cur[1], added)) if cur else (1, added)
    lines = [f"🧺 <b>HÀNG DỰ TRỮ</b> · tổng <b>{len(items)}</b> tài khoản, {len(by)} món\n"]
    for name, (count, oldest) in sorted(by.items(), key=lambda kv: (-kv[1][0], kv[0])):
        lines.append(f"• <b>{count}</b> · {esc(name)} · cũ nhất {reserve_age(oldest)}")
    return "\n".join(lines)


def reserve_imported(product: Product, file: str, added: int, skipped: int) -> str:
    dup = f" (bỏ {skipped} món trùng hoặc đã giao)" if skipped else ""
    return (f"🧺 Đã nhập <b>{added}</b> món dự trữ{dup}: {esc(product.name)}\n"
            f"Dự trữ còn: <b>{product.reserve}</b>\nFile: <code>{esc(file)}</code>")


def reserve_refused(file: str, reason: str) -> str:
    return (f"⚠️ Chưa nhập được file dự trữ <code>{esc(file)}</code>: {esc(reason)}.\n\n"
            "File nằm ở thư mục <b>CAN-XEM</b>, chưa có tài khoản nào được bán. Mở file xem đúng là hàng của món nào, rồi tạo "
            "thư mục tên là số của món trong bot (ví dụ <code>39</code>, cạnh thư mục CAN-XEM) và bỏ file vào đó.")


def reserve_stopped(items: list[tuple[Product, int]]) -> str:
    return "🗑 Đã ngừng bán tài khoản anh bỏ vào <b>LOI-NGUNG-BAN</b>:\n" + "\n".join(
        f"• {esc(p.name)}: {n} cái, dự trữ còn {p.reserve}" for p, n in items)


def reserve_expired(product: Product, count: int, warranty: int) -> str:
    return (f"⏰ <b>{count}</b> món dự trữ của {esc(product.name)} đã nhập quá {warranty} giờ, hết hạn bảo hành của nguồn. "
            "Bot vẫn đang bán. Hàng lỗi từ giờ shop tự chịu; không muốn bán tiếp thì gỡ ở nút dưới, "
            "hoặc kéo từng file sang <b>LOI-NGUNG-BAN</b>.")


def reserve_dead(items: list[tuple[Product, int]]) -> str:
    return "🧪 Kiểm tra trước khi giao, bot đã ngừng bán acc hỏng:\n" + "\n".join(
        f"• {esc(p.name)}: {n} cái, dự trữ còn {p.reserve}" for p, n in items)


def reserve_unchecked(count: int) -> str:
    return (f"⚠️ Không kiểm tra được {count} acc Muse trước khi giao, bot vẫn bán như thường. "
            "Anh xem lại proxy <code>MUSE_CHECK_PROXY</code>.")


def reserve_empty(product: Product) -> str:
    return f"🧺 Hàng dự trữ của <b>{esc(product.name)}</b> vừa hết. Đơn sau bot lấy ở nguồn."


PRODUCT_FILTERS = {"s": "Đang bán", "o": "Hết hàng", "h": "Đang ẩn", "x": "Nguồn ngừng"}


def supplier_button(x: SupplierStat) -> str:
    return f"{x.icon} {x.label}" + ("" if x.on else " · ⏸ tắt")
ASK_FIND = "🔎 Gõ tên món (không cần dấu), ví dụ <code>canva</code> hoặc <code>claude 30</code>. Gõ /huy để thôi."


def admin_sales_hub(running: int, coupons: int, restock_dm: bool) -> str:
    return ("🔥 <b>KHUYẾN MÃI & BÁO KHÁCH</b>\n\n"
            f"Món đang giảm giá: <b>{running}</b>\nMã giảm giá đang chạy: <b>{coupons}</b>\n"
            f"Tự báo khách khi có hàng mới: <b>{'Bật' if restock_dm else 'Tắt'}</b>")


def admin_settings(shop_line: str, keys: int, upsell_on: bool = True) -> str:
    return (f"⚙️ <b>CÀI ĐẶT</b>\n\n{shop_line}\nKhóa API đại lý: <b>{keys}</b>\n"
            f"💡 Mời món giá trị dưới tin giao hàng: <b>{'đang bật' if upsell_on else 'đang tắt'}</b>")


def list_product_button(product: Product, selected: str, why: str = "") -> str:
    """Một dòng gọn trong danh sách: tên · giá · tồn. Món chưa có lãi thì nhắc đặt giá."""
    stock = "🤝 shop làm" if product.contact_only else "hết" if product.stock <= 0 else f"còn {product.stock}"
    price = vnd(product.price)
    if product.upstream_id is not None and product.price <= (product.cost or 0):
        price = f"vốn {vnd(product.cost or 0)} · chưa đặt giá"
    if selected == "h" and why:
        return f"{button_icon(product.name)}{product.name[:30]} · {why}"
    return f"{button_icon(product.name)}{product.name[:34]} · {price}" + ("" if selected == "x" else f" · {stock}")


def admin_product_list(title: str, counts: dict[str, int], selected: str, page: int, pages: int) -> str:
    return (f"📋 <b>{title}</b> · {PRODUCT_FILTERS[selected].lower()} ({counts[selected]})"
            + (f" · trang {page + 1}/{pages}" if pages > 1 else "")
            + ("\n\nBấm một món để xem giá, ẩn / mở bán." if counts[selected] else "\n\nKhông có món nào ở mục này."))


def admin_supplier(x: SupplierStat) -> str:
    head = f"{x.icon} <b>NGUỒN {x.label.upper()}</b> · " + ("🟢 đang chạy" if x.on else "⏸ đang tắt")
    if not x.on:
        return (head + (f"\n\nVí: {vnd(x.balance)}" if x.balance is not None else "")
                + "\n\nKhi bật, bot đọc danh sách món và số dư ví. Món mới về ở trạng thái ẩn: anh đặt giá rồi mở từng món "
                "muốn bán. Các nguồn khác không bị ảnh hưởng."
                + ("\n\n" + "\n".join(_supplier_todo(x)) if x.orders else ""))
    goods = [_line("Còn hàng", f"{x.selling} món"), _line("Hết hàng", f"{x.out} món"), _line("Đang ẩn", f"{x.hidden} món")]
    money = [_line("Số dư ví", _num(x.balance) if x.balance is not None else "chưa đọc"),
             _line("Đã nạp", _num(x.capital)), _line("Đã mua hàng", _num(x.used))]
    sales = [_line("Đã bán", f"{x.sold30} món"), _line("Doanh thu", _num(x.revenue30)),
             _line("Lãi", _signed(x.profit30) if x.profit30 < 0 else _num(x.profit30)),
             _line("Biên", _pct(x.profit30, x.revenue30))]
    todo = _supplier_todo(x)
    return (f"{head}\n\n<b>Món đang mở bán</b>\n<pre>" + "\n".join(goods) + "</pre>\n<b>Ví & vốn</b> <i>(đồng)</i>\n<pre>"
            + "\n".join(money) + "</pre>\n<b>30 ngày qua</b> <i>(đồng)</i>\n<pre>" + "\n".join(sales) + "</pre>"
            + ("\n" + "\n".join(todo) if todo else "")
            + (f"\n<i>Đồng bộ lần cuối: {local_time(x.synced)}</i>" if x.synced else ""))


def admin_sync_all(results: list[tuple[str, str | None]]) -> str:
    return "🔄 <b>Đồng bộ nguồn hàng</b>\n\n" + "\n".join(
        f"{supplier_icon(code)} {supplier_label(code)}: " + ("✅ xong" if error is None else f"⚠️ {esc(error)}")
        for code, error in results)


# ---------- một món, nhiều nguồn (PLAN-258) ----------

ASK_FILL_MARGIN = ("💵 Gửi <b>lãi tối thiểu</b> mỗi món khi bot lấy hàng ở nguồn dự phòng (vd <code>3000</code>, "
                   "<code>5k</code>).\nGửi <code>md</code> để về mặc định: 2.000đ hoặc 5% giá bán, lấy số lớn hơn.")


def _fill_source_line(product: Product, usable: bool, main: Product) -> str:
    cost = product.cost or 0
    state = "✅" if usable else "⛔"
    role = "chính" if product.id == main.id else "dự phòng"
    return (f"{state} {supplier_icon(product.supplier)} <b>{supplier_label(product.supplier)}</b> ({role}) · vốn {vnd(cost)}"
            f" · lãi {vnd(main.price - cost)} · còn {product.stock}\n   <i>{esc(product.name)}</i> · {fill.warranty(product.name)}")


def admin_fill(main: Product, sources: list[tuple[Product, bool]], margin: int, own_margin: bool) -> str:
    lines = [_fill_source_line(p, ok, main) for p, ok in sources]
    rule = f"{vnd(margin)} (đặt riêng)" if own_margin else f"{vnd(margin)} (mặc định 2.000đ hoặc 5%)"
    return (f"🔁 <b>NGUỒN CỦA MÓN</b>\n{icon(main.name)} <b>{esc(main.name)}</b> · giá bán {vnd(main.price)}\n\n"
            + "\n".join(lines)
            + f"\n\n💵 Lãi tối thiểu ở nguồn dự phòng: <b>{rule}</b>\n"
            "<i>Khách mua: bot lấy ở nguồn ✅ rẻ nhất; nguồn đó hết thì nguồn khác lên thay. Giá bán giữ nguyên.\n"
            "⛔ = đang hết hàng, nguồn tắt, hoặc lãi dưới mức tối thiểu.</i>")


def admin_fill_pairs(pairs: list[tuple[Product, Product]]) -> str:
    if not pairs:
        return ("🔁 <b>GHÉP NGUỒN</b>\n\nChưa có gợi ý mới. Bot so tên, số lượng và thời hạn của món ở các nguồn; "
                "món nào giống nhau sẽ hiện ở đây để anh duyệt.")
    blocks = []
    for n, (main, other) in enumerate(pairs, 1):
        cost = other.cost or 0
        blocks.append(
            f"<b>{n}.</b> {supplier_icon(main.supplier)} {esc(main.name)} · bán {vnd(main.price)} · vốn {vnd(main.cost or 0)}"
            f" · {fill.warranty(main.name)}\n"
            f"   ⤷ {supplier_icon(other.supplier)} {supplier_label(other.supplier)}: {esc(other.name)} · vốn {vnd(cost)}"
            f" · còn {other.stock} · {fill.warranty(other.name)}")
    return ("🔁 <b>GỢI Ý GHÉP NGUỒN</b>\nMón dưới (⤷) làm nguồn dự phòng cho món trên: hết hàng hoặc rẻ hơn thì bot lấy ở đó, "
            "khách vẫn trả giá cũ.\n<i>Xem kỹ bảo hành và thời hạn trước khi duyệt.</i>\n\n" + "\n\n".join(blocks))


# ---------- món ẩn bán được ngay ----------

UNOPENED_MAX = 15  # một tin không quá dài; món còn lại nằm ở tin sau


def admin_unopened(items: list[tuple[Product, Product | None]]) -> str:
    """items: (món đang ẩn, món đang bán để ghép dự phòng nếu là cùng một món)."""
    lines = []
    for product, main in items:
        todo = f"ghép dự phòng cho «{esc(main.name)}»" if main else "mở bán riêng"
        lines.append(f"{supplier_icon(product.supplier)} <b>{esc(product.name)}</b> (#{product.id})\n   bán {vnd(product.price)} · "
                     f"lãi {vnd(product.price - (product.cost or 0))} · còn {product.stock} · {fill.warranty(product.name)}\n   → {todo}")
    return (f"🆕 <b>{len(items)} MÓN ĐANG ẨN, BÁN ĐƯỢC NGAY</b>\nBấm một lần là bot làm hết theo dòng →. Mỗi món chỉ báo một lần.\n\n"
            + "\n\n".join(lines))


def admin_unopened_done(opened: int, paired: int, left: int) -> str:
    parts = [f"mở bán {opened} món"] if opened else []
    parts += [f"ghép dự phòng {paired} món"] if paired else []
    return ("✅ Đã " + ", ".join(parts) + "." if parts else "Không còn món nào mở được.") + (
        f"\n{left} món vừa hết hàng, đổi giá hoặc đã có người xử lý nên bỏ qua." if left else "")


# ---------- soát giá (PLAN-259) ----------

_ISSUE_TEXT = {
    "dao": "🔴 Gói lớn rẻ hơn gói nhỏ",
    "trung": "🟠 Cùng một món, nhiều dòng giá",
    "gan": "🟡 Gói lớn gần bằng giá gói nhỏ",
}


def admin_price_issues(issues) -> str:
    if not issues:
        return "✅ <b>SOÁT GIÁ</b>\n\nGiá các món đang bán hợp lý: gói lớn đắt hơn gói nhỏ, không món nào hiện trùng."
    blocks = []
    for n, issue in enumerate(issues, 1):
        lines = "\n".join(f"   • #{x.id} {esc(x.name)} · <b>{vnd(x.price)}</b>" for x in issue.items)
        blocks.append(f"<b>{n}.</b> {_ISSUE_TEXT[issue.kind]}\n{lines}")
    return ("⚠️ <b>SOÁT GIÁ</b> · " + f"{len(issues)} chỗ lệch\n<i>Chỉ xét món đang bán, còn hàng. Bấm món để đổi giá, ẩn, "
            "hoặc ghép nguồn.</i>\n\n" + "\n\n".join(blocks))


def admin_price_alert(count: int) -> str:
    return (f"⚠️ <b>Giá lệch</b>: {count} chỗ trong shop (gói lớn rẻ hơn gói nhỏ, hoặc một món hiện nhiều giá). "
            "Bấm để xem và sửa.")

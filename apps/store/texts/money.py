"""Admin: giờ bán, bảng chính, dòng tiền, chi phí, vốn, tra đơn."""

from __future__ import annotations

import re
from dataclasses import dataclass

from store.db import MADE, UNPAID, Order, Product, SoldOrder, User
from store.suppliers import icon as supplier_icon
from store.suppliers import label as supplier_label
from store.texts.common import (
    _NAME_WIDTH,
    _RULE,
    _UNIT_TITLE,
    _line,
    _num,
    _pct,
    _signed,
    _table,
    ctv_tag,
    esc,
    local_time,
    parse_amount,
    user_link,
    vnd,
)

# ---------- admin ----------

def admin_hours(window, status) -> str:
    """Màn 🌙 Giờ nghỉ của admin. window: hours.Window | None · status: hours.Status."""
    if status.manual:
        now = "⏸ <b>Đang ĐÓNG tay</b> — khách không đặt mua được tới khi anh bấm Mở lại."
    elif status.closed:
        now = f"🌙 <b>Đang trong giờ nghỉ</b>, tự mở lại lúc {status.reopen}."
    else:
        now = "✅ <b>Đang mở bán</b>."
    hours = (f"Giờ nghỉ hằng ngày: <b>{window.label}</b> (giờ VN)" if window
             else "Chưa đặt giờ nghỉ hằng ngày.")
    return (
        f"🌙 <b>Giờ nghỉ của shop</b>\n\n{now}\n{hours}\n\n"
        "Lúc nghỉ: khách vẫn xem món và nạp ví, nhưng <b>không đặt mua / tạo QR mua</b>; API đại lý trả lỗi "
        "<code>shop_closed</code>; tạm không báo «hàng mới về». QR tạo trước giờ nghỉ mà tiền về thì bot vẫn tự mua."
    )


ASK_HOURS = ("✍️ Gõ khung giờ nghỉ hằng ngày (giờ VN), ví dụ <code>23:30-07:30</code> hoặc <code>23h-7h</code>. "
             "Gõ /huy để thôi.")


@dataclass(frozen=True)
class SupplierStat:
    """Số liệu một nguồn hàng. Mọi màn quản lý dùng chung, nguồn nào cũng hiện giống nhau."""
    code: str
    on: bool
    balance: int | None
    selling: int  # đang mở bán và còn hàng
    out: int  # đang mở bán nhưng nguồn hết hàng
    hidden: int  # đang ẩn, nguồn vẫn bán
    stopped: int  # nguồn ngừng bán
    waiting: tuple[int, int]  # (đơn chờ ví, vốn cần)
    orders: int  # mọi đơn đang chờ nguồn này
    low: int  # món còn hàng mà ví không đủ nhập một cái
    synced: str | None
    capital: int
    capital_count: int
    used: int
    sold30: int
    revenue30: int
    profit30: int

    @property
    def label(self) -> str:
        return supplier_label(self.code)

    @property
    def icon(self) -> str:
        return supplier_icon(self.code)

    @property
    def short(self) -> int:
        """Tiền cần nạp thêm để giao hết đơn đang chờ ví."""
        return max(self.waiting[1] - (self.balance or 0), 0) if self.waiting[0] else 0

    @property
    def expected(self) -> int:
        return self.capital - self.used


def _supplier_todo(x: SupplierStat) -> list[str]:
    lines = []
    count, need = x.waiting
    if count:
        lines.append(f"⏳ <b>{count}</b> đơn chờ ví {x.label} (vốn {vnd(need)}) — "
                     + (f"<b>nạp thêm đúng {vnd(x.short)}</b> là đủ giao" if x.short else "ví đã đủ, bot đang lấy hàng"))
    if x.orders > count:
        lines.append(f"🔄 {x.orders - count} đơn đang chờ {x.label} giao")
    if x.low:
        lines.append(f"{x.icon} Ví {x.label} không đủ nhập <b>{x.low}</b> món — khách mua sẽ phải chờ")
    return lines


def _wallet_lines(suppliers: list[SupplierStat]) -> str:
    return "\n".join(f"{x.icon} {x.label}: " + (
        f"ví <b>{'chưa đọc được' if x.balance is None else vnd(x.balance)}</b> · {x.selling} món còn hàng" if x.on
        else "⏸ đang tắt") for x in suppliers)


def admin_home(stats: dict[str, int], suppliers: list[SupplierStat] = (), *, shop_line: str = "",
               shop_orders: int = 0, unclear: int = 0) -> str:
    """Trang đầu Quản lý shop: trạng thái mở cửa, số hôm nay (của khách, đã trừ khoản chi), nguồn hàng, việc cần xử lý."""
    revenue, profit = stats["revenue_today"], stats["profit_today"]
    today = "\n".join([
        _line("Đơn", str(stats["orders_today"])),
        _line("Doanh thu", _num(revenue)),
        _line("Lãi ròng", _signed(profit) if profit < 0 else _num(profit)),
        _line("Biên", _pct(profit, revenue)),
    ])
    todo = []
    if unclear:
        todo.append(f"❓ <b>{unclear}</b> đơn chưa rõ nguồn đã giao chưa, cần anh quyết")
    if stats["pending_topups"]:
        todo.append(f"💳 <b>{stats['pending_topups']}</b> yêu cầu nạp chờ duyệt")
    if shop_orders:
        todo.append(f"🤝 <b>{shop_orders}</b> đơn khách đã trả, chờ anh làm")
    for x in suppliers:
        todo += _supplier_todo(x)
    return (
        "⚙️ <b>QUẢN LÝ SHOP</b>\n"
        + (f"{shop_line}\n" if shop_line else "")
        + "\n<b>Cần xử lý</b>\n"
        + ("\n".join(todo) if todo else "✅ Không có việc gì đang chờ.")
        + f"\n\n<b>Hôm nay</b> <i>(đồng)</i>\n<pre>{today}</pre>"
        + (f"\n<b>Nguồn hàng</b>\n{_wallet_lines(suppliers)}" if suppliers else "")
    )


def admin_finance_hub(stats: dict[str, int], suppliers: list[SupplierStat]) -> str:
    rows = [["", "Đơn", "Doanh thu", "Lãi ròng"]]
    for key, title in (("today", "Hôm nay"), ("7d", "7 ngày"), ("all", "Từ đầu")):
        profit = stats[f"profit_{key}"]
        rows.append([title, str(stats[f"orders_{key}"]), _num(stats[f"revenue_{key}"]),
                     _signed(profit) if profit < 0 else _num(profit)])
    wallets = [_line("Ví khách (phải trả)", _num(stats["balances"]))] + [
        _line(f"Ví {x.label}", _num(x.balance)) for x in suppliers if x.balance is not None]
    return ("💰 <b>TÀI CHÍNH</b> <i>(đồng)</i>\n\n<pre>" + _table(rows) + "</pre>\n"
            "<b>Đang giữ</b>\n<pre>" + "\n".join(wallets) + "</pre>\n"
            "💵 <b>Dòng tiền</b>: báo cáo đầy đủ theo kỳ, CTV và khách lẻ · 💸 giao dịch ví khách\n"
            "🏦 <b>Vốn & ví nguồn</b>: tiền nạp cho từng nguồn · ➖ / 🧾 khoản chi ngoài bot (bù khách…)")


def admin_goods_hub(suppliers: list[SupplierStat], own: list[Product]) -> str:
    rows = [["Nguồn", "Bán", "Hết", "Ẩn"]]
    rows += [[x.label, str(x.selling), str(x.out), str(x.hidden)] if x.on else [x.label, "tắt", "–", "–"] for x in suppliers]
    if own:
        selling = [p for p in own if p.on_sale]
        ready = sum(1 for p in selling if p.contact_only or p.stock > 0)
        rows.append(["Shop tự bán", str(ready), str(len(selling) - ready), str(len(own) - len(selling))])
    return ("📦 <b>HÀNG HOÁ</b>\n\n<pre>" + _table(rows) + "</pre>\n"
            "<i>Bán: đang mở và còn hàng · Hết: đang mở, hết hàng · Ẩn: khách không thấy.</i>\n\n"
            "Chọn nguồn để xem món, đặt giá, đồng bộ và ghi vốn.")


def admin_capital_hub(suppliers: list[SupplierStat]) -> str:
    blocks = []
    for x in suppliers:
        rows = [_line("Đã nạp", _num(x.capital)), _line("Đã mua hàng", _signed(-x.used) if x.used else "0"), _RULE,
                _line("Lẽ ra còn", _num(x.expected))]
        if x.balance is not None:
            rows.append(_line("Ví thật", _num(x.balance)))
            rows.append(_line("Lệch", _signed(x.balance - x.expected)))
        blocks.append(f"{x.icon} <b>{x.label}</b>{'' if x.on else ' · ⏸ đang tắt'}\n<pre>" + "\n".join(rows) + "</pre>")
    return ("🏦 <b>VỐN & VÍ NGUỒN</b> <i>(đồng, từ đầu)</i>\n\n" + "\n".join(blocks)
            + "\n<i>Anh nạp ví nguồn nào, bot tự ghi vào sổ nguồn đó.</i>")


def admin_customers_hub(stats: dict[str, int], sources: list[tuple[str, int]], keys: int, ctv: int = 0) -> str:
    lines = [
        _line("Khách", str(stats["users"])),
        _line("Đã mua", str(stats["buyers"])),
        _line("Ví khách (phải trả)", _num(stats["balances"])),
        _line("Nạp chờ duyệt", str(stats["pending_topups"])),
        _line("Cộng tác viên", str(ctv)),
        _line("Khóa API đại lý", str(keys)),
    ]
    src = f"\n📍 Khách mới 7 ngày: {' · '.join(f'{c} {n}' for c, n in sources)}" if sources else ""
    return "👥 <b>KHÁCH</b>\n\n<pre>" + "\n".join(lines) + "</pre>" + src


CASHFLOW_PERIODS = ((1, "Hôm nay"), (7, "7 ngày"), (30, "30 ngày"), (None, "Từ đầu"))


def _change(current: int, previous: int) -> str:
    if previous <= 0:
        return "mới" if current > 0 else "="
    ratio = current / previous
    if ratio >= 2:  # tăng mạnh đọc theo lần: «▲ gấp 11», «▲ gấp 2,5» thay cho «▲ 1050%»
        return f"▲ gấp {ratio:.0f}" if ratio >= 10 else f"▲ gấp {ratio:.1f}".replace(".", ",")
    delta = (ratio - 1) * 100
    if abs(delta) < 0.5:
        return "="
    return f"{'▲' if delta > 0 else '▼'} {abs(delta):.0f}%"


def _dm(iso: str) -> str:
    return f"{iso[8:10]}/{iso[5:7]}"


def _bucket_label(unit: str, key: str) -> str:
    if unit == "month":
        return f"{key[5:7]}/{key[:4]}"
    if unit == "week":
        first, last = key.split("|")
        return f"{_dm(first)}–{_dm(last)}"
    return _dm(key)


def cashflow_period_title(days: int | None) -> str:
    return dict(CASHFLOW_PERIODS)[days]


def _capital_block(x: SupplierStat) -> str:
    """Đối chiếu vốn đã nạp vào ví một nguồn với vốn đã dùng và số dư thật."""
    title = f"<b>Vốn {x.label}</b> <i>(từ đầu)</i>\n<pre>"
    if not x.capital_count:
        rows = [_line("Đã dùng mua hàng", _num(x.used))]
        if x.balance is not None:
            rows += [_line("Đang còn trong ví", _num(x.balance)), _RULE, _line("Ước tính anh đã nạp", _num(x.used + x.balance))]
        return (title + "\n".join(rows) + "</pre>\n<i>Chưa ghi lần nạp nào — vào 🏦 Vốn & ví nguồn ghi các lần anh đã nạp "
                "để bot đối chiếu.</i>")
    rows = [_line("Anh đã ghi nạp", _num(x.capital)), _line("Đã dùng mua hàng", "−" + _num(x.used) if x.used else "0"), _RULE,
            _line("Lẽ ra còn", _signed(x.expected))]
    note = ""
    if x.balance is not None:
        diff = x.balance - x.expected
        rows += [_line(f"Số dư {x.label} thực", _num(x.balance)), _line("Chênh lệch", _signed(diff))]
        if diff > 0:
            note = f"\n⚠️ {x.label} còn nhiều hơn sổ {_num(diff)}đ — có lần nạp chưa ghi, hoặc {x.label} hoàn tiền."
        elif diff < 0:
            note = (f"\n⚠️ {x.label} còn ít hơn sổ {_num(-diff)}đ — kiểm tra lịch sử ví {x.label} (bị trừ ngoài bot?) "
                    "hoặc ghi nạp thừa.")
        else:
            note = f"\n✅ Sổ vốn khớp số dư {x.label}."
    return title + "\n".join(rows) + "</pre>" + note


def confirm_delete(what: str, detail: str, effect: str) -> str:
    return f"🗑 <b>Xoá {what}?</b>\n\n{detail}\n\n⚠️ {effect} Xoá rồi không lấy lại được, phải ghi lại bằng tay."


def _capital_effect(row: dict) -> str:
    return ("Đây là dòng bot tự ghi theo số dư thật của ví nguồn: xoá là sổ vốn bị lệch." if row["created_by"] == "auto"
            else "Tổng vốn đã nạp sẽ tính lại, không đụng tiền thật trong ví.")


def ask_delete_capital(row: dict) -> str:
    return confirm_delete(f"dòng vốn #{row['id']}", f"Ví {supplier_label(row['supplier'])} · {local_time(row['created_at'])} · "
                          f"<b>{vnd(row['amount'])}</b>\n{esc(row['note'])}", _capital_effect(row))


def ask_delete_expense(row: dict) -> str:
    return confirm_delete(f"khoản chi #{row['id']}", f"{local_time(row['created_at'])} · <b>−{vnd(row['amount'])}</b>\n{esc(row['note'])}",
                          "Lãi ròng sẽ tăng lại đúng số này.")


_ORDER_STATE = {"done": "đã giao", "partial": "giao một phần", "pending": "đang lấy hàng", "shop": "chờ anh làm", "failed": "đã hoàn tiền"}


ORDER_GROUP_LABELS = {"a": "Tất cả", "d": "✅ Đã giao", "w": "⏳ Đang chờ", "f": "↩️ Hoàn / huỷ"}
_ORDER_MARK = {"done": "✅", "partial": "✅", "failed": "↩️"}


def _sold_state(order: Order) -> str:
    if order.status == "failed" and not order.refunded:
        return "đã huỷ, không thu tiền"
    if order.status == "pending" and order.waiting_funds:
        return "chờ nạp ví nguồn"
    return {UNPAID: "chờ anh làm, khách trả sau", MADE: "đã làm xong, chờ khách trả"}.get(
        order.status) or _ORDER_STATE.get(order.status, esc(order.status))


def _profit(amount: int) -> str:
    return f"lời {vnd(amount)}" if amount >= 0 else f"lỗ {vnd(-amount)}"


def admin_sold_orders(rows: list[SoldOrder], counts: dict[str, int], group: str, page: int, pages: int,
                      admins: tuple[int, ...] = (), user: User | None = None) -> str:
    """🧾 Đơn của shop: đơn của mọi khách (hoặc một khách), mới trước."""
    head = f"🧾 <b>ĐƠN CỦA {esc(user.label)}</b>" if user else "🧾 <b>ĐƠN CỦA SHOP</b>"
    head += f"\n{ORDER_GROUP_LABELS[group]}: <b>{counts[group]}</b> đơn" + (f" · trang {page + 1}/{pages}" if pages > 1 else "")
    if not rows:
        return head + "\n\nChưa có đơn nào ở mục này."
    blocks = []
    for r in rows:
        o = r.order
        tail = f" · {_profit(r.profit)}" if r.profit is not None else "" if o.status in ("done", "partial") else f" · {_sold_state(o)}"
        who = (f"🤝 {esc(o.for_customer)}" if o.for_customer else
               esc(r.user.label if r.user else o.user_id) + (" (admin)" if o.user_id in admins else ""))
        blocks.append(f"{_ORDER_MARK.get(o.status, '⏳')} <b>{o.ref}</b> · {local_time(o.created_at)[:11]} · <b>{vnd(o.total)}</b>{tail}\n"
                      f"   {esc(o.product_name)} × {o.quantity} · {who}")
    return head + "\n\n" + "\n".join(blocks) + "\n\nBấm mã đơn để xem chi tiết:"


def admin_sold_order(row: SoldOrder, admin: bool = False) -> str:
    """Chi tiết một đơn cho admin. Không hiện nội dung hàng đã giao."""
    o = row.order
    who = (user_link(row.user) if row.user else "khách") + ctv_tag(o.ctv_bps)
    who += f" · 🤝 mua hộ <b>{esc(o.for_customer)}</b>" if o.for_customer else " · admin tự mua" if admin else ""
    origin = "shop tự bán" if row.supplier is None else supplier_label(row.supplier)
    extra = o.total - o.unit_price * o.quantity  # PLAN-289
    lines = [
        f"🧾 <b>Đơn {o.ref}</b> · #{o.id} · {_ORDER_MARK.get(o.status, '⏳')} {_sold_state(o)}", "",
        f"🕒 {local_time(o.created_at)}" + (" · qua API đại lý" if o.source == "api" else ""),
        f"👤 {who} (<code>{o.user_id}</code>)",
        f"📦 {esc(o.product_name)}",
        f"💵 {vnd(o.unit_price)} × {o.quantity}{f' + {vnd(extra)} mua lẻ' if extra else ''} = <b>{vnd(o.total)}</b>",
    ]
    if o.coupon:
        lines.append(f"🎟 Mã {esc(o.coupon)}: đã giảm {vnd(o.coupon_off)}")
    if o.refunded:
        lines.append(f"↩️ Đã hoàn {vnd(o.refunded)} vào ví khách")
    lines.append(f"🏭 Nguồn: {esc(origin)}" + (" · lấy từ kho dự trữ" if row.from_reserve else ""))
    if o.customer_input:
        lines.append(f"👤 Nâng cấp cho: <code>{esc(o.customer_input)}</code>")
    if o.upstream_order_id:
        lines.append(f"🔖 Mã nguồn: <code>{esc(o.upstream_order_id)}</code>")
    if row.profit is not None:
        lines.append(f"📊 Vốn {vnd(row.spent)} · <b>{_profit(row.profit)}</b>")
    elif o.status in ("done", "partial"):
        lines.append("📊 Đơn này chưa ghi vốn nên chưa tính được lời")
    if o.note:
        lines.append(f"📝 {esc(o.note)}")
    return "\n".join(lines)


ASK_FIND_ORDER = ("🔎 <b>TÌM ĐƠN</b>\n\nGõ mã đơn, ví dụ <code>AIS-7K3F</code> (gõ <code>7k3f</code> cũng được). "
                  "Số đơn cũ như <code>#97</code>, mã bên nguồn, tên hoặc Zalo khách anh mua hộ cũng tìm ra. Gõ /huy để thôi.")


def admin_orders_found(text: str, count: int) -> str:
    return (f"🔎 Có {count} đơn khớp «{esc(text[:40])}». Bấm để xem:" if count
            else f"🔎 Không có đơn nào khớp «{esc(text[:40])}». Gõ lại mã khác, hoặc /huy để thôi.")


def admin_ctv_orders(user: User, orders: list[Order]) -> str:
    """Đơn gần nhất của một CTV, kèm mã bên nguồn để tra khi cần bảo hành."""
    if not orders:
        return f"🧾 <b>Đơn của {esc(user.label)}</b>\n\nChưa có đơn nào."
    blocks = []
    for o in orders:
        code = f" · mã nguồn <code>{esc(o.upstream_order_id)}</code>" if o.upstream_order_id else ""
        blocks.append(f"<b>{o.ref}</b> · {local_time(o.created_at)} · {_ORDER_STATE.get(o.status, esc(o.status))}\n"
                      f"{esc(o.product_name)} × {o.quantity} · <b>{vnd(o.total)}</b>{ctv_tag(o.ctv_bps) or ' · giá lẻ'}{code}")
    return f"🧾 <b>Đơn của {esc(user.label)}</b> ({len(orders)} đơn gần nhất)\n\n" + "\n\n".join(blocks)


def admin_cashflow(cf: dict, now: str = "") -> str:
    """Báo cáo 💵 Dòng tiền & biên lãi một kỳ, trình bày kiểu báo cáo tài chính: kết quả kinh doanh, dòng tiền,
    diễn biến, sản phẩm, số dư & nghĩa vụ. Số trong bảng tính bằng đồng."""
    t, prev, title = cf["total"], cf["previous"], cashflow_period_title(cf["days"])
    span = _dm(cf["to"]) + "/" + cf["to"][:4] if cf["from"] == cf["to"] else \
        f"{_dm(cf['from'])}/{cf['from'][:4]} – {_dm(cf['to'])}/{cf['to'][:4]}"
    parts = [f"💵 <b>DÒNG TIỀN & BIÊN LÃI · {title.upper()}</b>\n<i>{span}{' · lúc ' + now if now else ''}</i>"]

    avg = t["revenue"] // t["orders"] if t["orders"] else 0
    pnl = [
        _line("Doanh thu", _num(t["revenue"])),
        _line("Giá vốn hàng", "−" + _num(t["cost"]) if t["cost"] else "0"),
        _RULE,
        _line("Lãi gộp", _signed(t["profit"]) if t["profit"] < 0 else _num(t["profit"])),
        _line("Biên lãi gộp", _pct(t["profit"], t["revenue"])),
    ]
    if t["expense"]:
        pnl += [
            _line("Chi ngoài (bù khách…)", "−" + _num(t["expense"])),
            _RULE,
            _line("Lãi ròng", _signed(t["net"])),
            _line("Biên lãi ròng", _pct(t["net"], t["revenue"])),
        ]
    pnl += [
        _line("Số đơn", str(t["orders"])),
        _line("Trung bình / đơn", _num(avg)),
    ]
    compare = ""
    if prev is not None:
        label = "hôm qua" if cf["days"] == 1 else f"{title} trước"
        cash, cash_before = t["cash_in"] + t["handed"], prev["cash_in"] + prev["handed"]
        if prev["revenue"] or cash_before:
            compare = (f"\nSo với {label}: doanh thu <b>{_change(t['revenue'], prev['revenue'])}</b> · "
                       f"lãi <b>{_change(t['net'], prev['net'])}</b> · "
                       f"tiền vào <b>{_change(cash, cash_before)}</b>")
        else:
            compare = f"\n<i>{label.capitalize()} chưa phát sinh — chưa có số để so sánh.</i>"
    parts.append("<b>Kết quả kinh doanh</b> <i>(đồng)</i>\n<pre>" + "\n".join(pnl) + "</pre>" + compare
                 + (f"\n<i>Đã hoàn {vnd(cf['refunded'])} vào ví khách, không tính vào doanh thu.</i>" if cf["refunded"] else ""))

    if cf["ctv"]["orders"]:
        rows = [["", "Đơn", "Doanh thu", "Lãi", "Biên"]] + [
            [who, str(x["orders"]), _num(x["revenue"]), _signed(x["profit"]) if x["profit"] < 0 else _num(x["profit"]),
             _pct(x["profit"], x["revenue"])] for who, x in (("CTV", cf["ctv"]), ("Khách lẻ", cf["retail"]))]
        parts.append(f"<b>CTV và khách lẻ</b>\n<pre>{esc(_table(rows))}</pre>")

    flow = [
        _line("Khách chuyển khoản", _num(t["cash_in"])),
    ] + ([_line("Khách trả qua anh", _num(t["handed"]))] if t["handed"] else []) + [
        _line("Chi vốn hàng", "−" + _num(t["cost"]) if t["cost"] else "0"),
    ] + ([_line("Chi ngoài (bù khách…)", "−" + _num(t["expense"]))] if t["expense"] else []) + [
        _RULE,
        _line("Dòng tiền ròng", _signed(t["cash_in"] + t["handed"] - t["cost"] - t["expense"])),
    ]
    adjust = (f"\n<i>Ngoài ra admin cộng/trừ tay {_signed(t['adjust'])}đ vào ví khách — không phải tiền thật.</i>"
              if t["adjust"] else "")
    parts.append("<b>Dòng tiền</b>\n<pre>" + "\n".join(flow) + "</pre>" + adjust)

    if cf["buckets"]:
        head = {"day": "Ngày", "week": "Tuần", "month": "Tháng"}[cf["unit"]]
        rows = [[head, "Tiền vào", "Lãi", "Biên"]] + [
            [_bucket_label(cf["unit"], b["key"]), _num(b["cash_in"] + b["handed"]),
             _signed(b["net"]) if b["net"] < 0 else _num(b["net"]), _pct(b["net"], b["revenue"])]
            for b in cf["buckets"][:12]
        ]
        parts.append(f"<b>Diễn biến theo {_UNIT_TITLE[cf['unit']]}</b>\n<pre>{esc(_table(rows))}</pre>")

    if cf["top"]:
        rows = [["Sản phẩm", "SL", "Lãi", "Biên"]] + [
            [(p["name"][:_NAME_WIDTH - 1] + "…") if len(p["name"]) > _NAME_WIDTH else p["name"],
             str(p["sold"]), _num(p["profit"]), _pct(p["profit"], p["revenue"])]
            for p in cf["top"]
        ]
        parts.append(f"<b>Sản phẩm lãi nhất</b>\n<pre>{esc(_table(rows))}</pre>")

    admin = cf.get("admin")
    if admin and (admin["cash_in"] or admin["orders"] or admin["adjust"] or cf["admin_balance"]):
        rows = [
            _line("Anh tự nạp vào ví", _num(admin["cash_in"])),
            _line(f"Anh tự mua ({admin['orders']} đơn)", _num(admin["revenue"])),
            _line("  giá vốn", _num(admin["cost"])),
        ]
        if admin["adjust"]:
            rows.append(_line("Cộng/trừ tay ví admin", _signed(admin["adjust"])))
        parts.append("<b>Ví admin</b> <i>(tiền của anh — không tính vào khách)</i>\n<pre>" + "\n".join(rows) + "</pre>")

    suppliers = cf.get("suppliers") or []
    parts += [_capital_block(x) for x in suppliers if x.balance is not None or x.capital]

    holdings = [_line("Ví khách (phải trả)", _num(cf["balances"]))]
    if cf.get("admin") is not None:
        holdings.append(_line("Ví admin (của anh)", _num(cf["admin_balance"])))
    warn = ""
    for x in suppliers:
        if x.balance is not None:
            holdings.append(_line(f"Ví {x.label}", _num(x.balance)))
        if x.waiting[0]:
            holdings.append(_line(f"  vốn {x.waiting[0]} đơn chờ", _num(x.waiting[1])))
            if x.balance is not None:
                holdings.append(_line("  → nạp thêm đúng", _num(x.short)))
        if x.short and x.balance is not None:
            warn += f"\n⚠️ <b>Ví {x.label} không đủ vốn cho đơn đang chờ</b> — nạp thêm để bot tự giao."
    parts.append("<b>Số dư & nghĩa vụ</b> <i>(hiện tại)</i>\n<pre>" + "\n".join(holdings) + "</pre>\n"
                 "<i>Ví khách là tiền khách gửi trước — giữ lại, không tính là lãi.</i>" + warn)

    parts.append("<i>Biên = lãi ÷ doanh thu. Chỉ tính đơn đã giao, đã trừ phần hoàn; hàng tự nhập không có giá vốn. "
                 "Lãi trong «Diễn biến» là lãi ròng (đã trừ khoản chi ngoài). Tiền bù khách trả ngoài bot "
                 "→ bấm «➖ Ghi khoản chi».</i>")
    return "\n\n".join(parts)


ASK_EXPENSE = (
    "➖ <b>Ghi khoản chi ngoài bot</b>\n\n"
    "Gõ: <code>số tiền  lý do</code> — ví dụ <code>52k bù khách đơn AIS-7K3F key lỗi</code>.\n"
    "Có mã đơn (hoặc <code>#số</code>) thì gắn với đơn đó. Khoản này trừ vào lãi ròng và dòng tiền; "
    "không đụng ví khách. Gõ /huy để thôi."
)


def parse_expense(text: str) -> tuple[int, str, int | None] | None:
    """"52k bù khách đơn #8" → (52000, "bù khách đơn #8", 8). Thiếu lý do / số tiền sai → None."""
    amount_raw, _, note = (text or "").strip().partition(" ")
    amount = parse_amount(amount_raw)
    if not amount or amount <= 0 or not note.strip():
        return None
    order = re.search(r"#(\d+)", note)
    return amount, note.strip(), int(order.group(1)) if order else None


def admin_expenses(rows: list[dict]) -> str:
    if not rows:
        return "🧾 <b>Khoản chi ngoài bot</b>\n\nChưa ghi khoản nào."
    lines = [f"#{r['id']} · {local_time(r['created_at'])} · <b>−{vnd(r['amount'])}</b>\n   {esc(r['note'])}"
             for r in rows]
    return ("🧾 <b>Khoản chi ngoài bot</b> (mới nhất trước)\n\n" + "\n".join(lines)
            + "\n\n<i>Ghi nhầm thì bấm 🗑 để xoá — chỉ xoá dòng ghi chép, không đụng ví khách / đơn.</i>")


def ask_capital(who: str = "FatCat") -> str:
    return ASK_CAPITAL.replace("FatCat", who)


ASK_CAPITAL = (
    "🏦 <b>Ghi tiền nạp ví FatCat</b>\n\n"
    "Gõ: <code>số tiền  ghi chú</code> — ví dụ <code>200k nạp qua MB</code>.\n"
    "Rút tiền từ FatCat về thì thêm dấu trừ: <code>-50k rút về</code>.\n"
    "Từ nay bot <b>tự ghi</b> khi thấy số dư FatCat tăng / bị trừ ngoài đơn bot — chỉ cần ghi tay các lần "
    "trước đó. Gõ /huy để thôi."
)


def parse_capital(text: str) -> tuple[int, str] | None:
    """"200k nạp MB" → (200000, "nạp MB"); "-50k rút về" → (-50000, "rút về"). Số sai → None."""
    amount_raw, _, note = (text or "").strip().partition(" ")
    sign = -1 if amount_raw[:1] in "-−" and amount_raw else 1
    amount = parse_amount(amount_raw.lstrip("-−+"))
    if not amount:
        return None
    return sign * amount, note.strip()


def admin_auto_capital(row: dict, balance: int | None, who: str = "FatCat") -> str:
    """Tin báo admin: bot vừa tự ghi một dòng sổ vốn khi số dư ví nguồn lệch với đơn bot."""
    wallet = f"\nVí {who} giờ: <b>{vnd(balance)}</b>" if balance is not None else ""
    if row["amount"] > 0:
        return (f"🏦 <b>Ví {who} tăng +{vnd(row['amount'])}</b> ngoài đơn bot → đã tự ghi sổ vốn là <b>nạp vốn</b> "
                f"(#{row['id']}).{wallet}\n<i>Không phải anh nạp (vd {who} hoàn tiền)? Bấm 🗑 để xoá.</i>")
    return (f"🐱 <b>{who} trừ {vnd(-row['amount'])}</b> ngoài đơn bot (anh mua thẳng trên {who}?) → đã tự ghi "
            f"sổ vốn (#{row['id']}).{wallet}\n"
            "<i>Nếu là hàng bù / thay cho khách → bấm «Là bù khách» để trừ vào lãi.</i>")


def admin_capital(rows: list[dict], total: int, who: str = "FatCat") -> str:
    if not rows:
        return f"🏦 <b>Vốn nạp ví {who}</b>\n\nChưa ghi lần nạp nào."
    lines = [f"{'🤖 ' if r['created_by'] == 'auto' else ''}#{r['id']} · {local_time(r['created_at'])} · "
             f"<b>{_signed(r['amount'])}đ</b>"
             + (f"\n   {esc(r['note'])}" if r["note"] else "") for r in rows]
    return (f"🏦 <b>Vốn nạp ví {who}</b> — tổng đã ghi <b>{vnd(total)}</b>\n\n" + "\n".join(lines)
            + f"\n\n<i>🤖 = bot tự ghi khi số dư {who} lệch với đơn bot. Ghi nhầm thì bấm 🗑 — chỉ xoá dòng ghi chép.</i>")


_LEDGER_KIND = {"topup": "💰 Nạp", "order": "🛒 Mua", "refund": "↩️ Hoàn", "adjust": "💵 Admin"}


def admin_ledger(rows: list[dict]) -> str:
    if not rows:
        return "💸 <b>Giao dịch gần đây</b>\n\nChưa có giao dịch nào."
    lines = []
    for row in rows:
        who = f"@{row['username']}" if row["username"] else (row["first_name"] or str(row["user_id"]))
        sign = "+" if row["delta"] > 0 else "−"
        if row["kind"] == "topup":
            detail = "mã " + (row["ref"] or "").removeprefix("topup:")
        else:
            detail = row["note"] or row["ref"] or ""
        lines.append(
            f"{local_time(row['created_at'])[:11]} · {_LEDGER_KIND.get(row['kind'], row['kind'])} "
            f"<b>{sign}{vnd(abs(row['delta']))}</b> · {esc(who)}\n"
            f"   {esc(detail)[:60]} · còn {vnd(row['balance_after'])}"
        )
    return "💸 <b>Giao dịch gần đây</b>\n\n" + "\n".join(lines)

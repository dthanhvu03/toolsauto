"""Kiểu dữ liệu, hằng số và cách tính giá theo đại lý / khuyến mãi / mã giảm."""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone

from store.pricing import SMALL_ORDER
from store.pricing import decode as decode_rule
from store.suppliers import FATCAT

logger = logging.getLogger("store")
# Số tồn: hàng tự nhập đếm trong kho; hàng FatCat lấy theo lần đồng bộ gần nhất.
STOCK_SQL = """CASE WHEN p.upstream_id IS NULL
        THEN (SELECT COUNT(*) FROM stock_items s WHERE s.product_id = p.id AND s.status = 'available')
        ELSE COALESCE(p.upstream_stock, 0) END AS stock"""

ICT = timezone(timedelta(hours=7))
# Nguồn của đơn `o`. Món không đổi nguồn nên đọc từ bảng sản phẩm là đủ.
# Món khách đã mua theo món chính (đơn lấy ở nguồn dự phòng vẫn hiện món chính).
LISTING_SQL = "COALESCE((SELECT f.fill_for FROM products f WHERE f.id = o.product_id), o.product_id) AS listing_id"
ORDER_SUPPLIER_SQL = "(SELECT p.supplier FROM products p WHERE p.id = o.product_id)"
WALLET_SQL = "COALESCE(o.from_stock, 0) = 0"  # đơn có trừ ví nguồn lúc giao (không phải hàng dự trữ)
FUNDS_MIN_DELTA = 1_000  # lệch dưới mức này cộng dồn, chưa ghi sổ
FUNDS_QUIET_SEC = 120
AUTO_CAPITAL_BY = "auto"
TOPUP_CODE_RE = re.compile(r"NAP[A-Z0-9]{6}")
# Dò mọi vị trí bắt đầu bằng NAP, kể cả chồng nhau (PLAN-261). Nội dung «nap tien NAPABC234» sau khi bỏ dấu cách là
# «NAPTIENNAPABC234»: dò không chồng thì «NAPTIENNA» ăn mất đầu mã thật và mã không bao giờ được thử.
TOPUP_SCAN_RE = re.compile(r"(?=(NAP[A-Z0-9]{6}))")
# Mã dạng tên người «Pham Van Nghia gui tien» (23/12): chỉ khớp mã chưa cộng tiền trong chừng này ngày — tên thật của
# một người chuyển nhầm dễ trùng tên ngẫu nhiên hơn nhiều so với mã NAP, nên không dò cả lịch sử.
NAME_CODE_MATCH_DAYS = 7
# PLAN-260: mã nguồn phiên web (UTM) đi theo link bot `buy_<id>_u<mã>`; tên chiến dịch dài, có «-», không vừa /start.
CAMPAIGN_CODE_RE = re.compile(r"u[a-z0-9]{10}")
CAMPAIGN_VALUE_RE = re.compile(r"[A-Za-z0-9_.\-]{1,60}")
CAMPAIGN_FIELDS = ("utm_source", "utm_medium", "utm_campaign")
CAMPAIGN_MAX = 20_000  # trần số mã lưu (chống làm đầy DB bằng mã rác)
KEY_PREFIX = "sk_"
ORDER_CODE_CHARS = "23456789ABCDEFGHJKMNPQRSTVWXYZ"  # bỏ 0 O 1 I L U: đọc qua điện thoại khỏi nhầm
ORDER_CODE_RE = re.compile(rf"\bAIS[\s-]?([{ORDER_CODE_CHARS}]{{4}})\b", re.I)


AUTO_REFUND_NOTE = "tự hoàn sau 6 giờ chờ nhập hàng"
SHOP_DONE_ITEM = "Shop đã làm xong đơn này"
SHOP_REFUND_NOTE = "shop huỷ đơn"
# PLAN-264: đơn làm trước trả sau. Hai trạng thái này KHÔNG vào doanh thu (thống kê chỉ đếm done / partial).
UNPAID, MADE = "unpaid", "made"
SHOP_OPEN_STATUSES = ("shop", UNPAID, MADE)  # đơn shop còn việc: chờ làm hoặc chờ thu tiền
PAID_OUTSIDE_NOTE = "thu tiền ngoài bot"
WRITE_OFF_NOTE = "khách không trả"


class StoreError(Exception):
    """Lỗi nghiệp vụ. code ổn định để bot và API dịch ra câu cho người đọc."""

    def __init__(self, code: str, **info):
        self.code = code
        self.info = info
        super().__init__(code)


@dataclass(frozen=True)
class User:
    user_id: int
    username: str | None
    first_name: str | None
    balance: int
    notify_off: bool = False
    ctv_bps: int = 0  # > 0: cộng tác viên, mua trong bot được giảm giá

    @property
    def label(self) -> str:
        return f"@{self.username}" if self.username else (self.first_name or str(self.user_id))


HIDDEN_BY_ADMIN = ("", "admin chọn để ẩn")  # lý do ẩn do admin tự bấm; bot không bao giờ tự mở lại
UNOPENED_TOLD = "unopened_told:"  # state: món ẩn bán được ngay đã báo admin một lần


@dataclass(frozen=True)
class Product:
    id: int
    name: str
    description: str
    price: int
    active: bool
    stock: int
    upstream_id: int | None = None
    cost: int | None = None
    max_quantity: int | None = None
    available: bool = True
    contact_only: bool = False  # shop làm trực tiếp: khách trả trước, nhắn shop kèm mã đơn, không giao tự động
    shop_cost: int | None = None  # giá gốc món contact_only, ghi vào khoản chi khi làm xong đơn
    supplier: str = FATCAT
    upstream_ref: str | None = None  # mã món bên nguồn khác FatCat
    ctv_rule: str | None = None  # mức giảm CTV riêng của món (xem cột products.ctv_rule)
    contact_note: str | None = None  # lời dặn khách riêng của món contact_only; None = câu mặc định
    pay_later: bool = False  # món contact_only: shop làm trước, khách trả sau (PLAN-264)
    list_price: int | None = None  # chỉ có khi `price` đang là giá CTV / giá riêng: giá lẻ để so
    own_price: bool = False  # PLAN-282: `price` là giá riêng admin đặt cho đúng khách đang xem
    fill_for: int | None = None  # PLAN-258: là nguồn dự phòng của món chính này
    needs: str | None = None  # PLAN-284: email / phone khách phải đưa trước khi mua
    # PLAN-258, chỉ ở món chính có nguồn dự phòng: nguồn / giá vốn mà đơn 1 món sẽ lấy lúc này.
    fill_supplier: str | None = None
    fill_cost: int | None = None
    # PLAN-268, chỉ có khi đang khuyến mãi: `price` là giá khuyến mãi, đây là giá thường và lúc hết (ISO, giờ UTC).
    regular_price: int | None = None
    promo_until: str | None = None
    reserve: int = 0  # PLAN-267: hàng dự trữ mua sẵn của món nguồn ngoài; bot giao số này trước, hết mới gọi nguồn
    small_extra: int = 0  # PLAN-289: cộng một lần vào tổng đơn lẻ trả bằng QR, xem `extra_for`

    @property
    def on_sale(self) -> bool:
        """Khách mua được: admin không ẩn và (nếu là hàng FatCat) FatCat còn mở bán."""
        return self.active and self.available

    def extra_for(self, quantity: int) -> int:
        """Số cộng vào tổng đơn này nếu trả bằng QR. Trả đủ bằng số dư ví thì không cộng."""
        return self.small_extra if quantity < SMALL_ORDER else 0

    @property
    def one_price(self) -> int:
        """Giá mua lẻ đúng 1 món bằng QR."""
        return self.price + self.small_extra


@dataclass(frozen=True)
class Order:
    id: int
    user_id: int
    product_id: int
    product_name: str
    quantity: int
    unit_price: int
    total: int
    source: str
    created_at: str
    items: list[str] = field(default_factory=list)
    balance_after: int | None = None
    replayed: bool = False
    status: str = "done"
    refunded: int = 0
    note: str | None = None
    waiting_funds: bool = False
    upstream_order_id: str | None = None  # mã đơn bên nguồn (vd DH5FG3NW): chỉ admin thấy, dùng khi khiếu nại nguồn
    client_ref: str | None = None
    ctv_bps: int = 0  # > 0: người mua là cộng tác viên lúc đặt đơn
    coupon: str | None = None
    coupon_off: int = 0
    code: str | None = None
    customer_input: str | None = None
    for_customer: str | None = None  # admin mua hộ khách này (PLAN-295); chỉ admin thấy

    @property
    def ref(self) -> str:
        """Mã đơn để hiện cho người đọc."""
        return self.code or f"#{self.id}"


@dataclass(frozen=True)
class SoldOrder:
    """Một đơn ở màn «Đơn của shop» (PLAN-270): đơn + người mua + vốn đã bỏ ra."""
    order: Order
    user: User | None
    spent: int | None  # giá vốn × món đã giao + khoản chi gắn với đơn; None: chưa ghi vốn
    supplier: str | None  # None: hàng shop tự bán
    from_reserve: bool = False

    @property
    def profit(self) -> int | None:
        """Cùng cách tính với báo cáo dòng tiền. Đơn chưa thu xong thì chưa có lời lỗ."""
        if self.spent is None or self.order.status not in ("done", "partial", "failed"):
            return None
        if self.order.status == "failed":
            return -self.spent if self.spent else None
        return self.order.total - self.order.refunded - self.spent


@dataclass(frozen=True)
class PurchaseJob:
    ref: str  # mã món bên nguồn (sku)
    quantity: int
    unit_cost: int
    needs: str | None = None
    customer_input: str | None = None


@dataclass(frozen=True)
class Topup:
    id: int
    user_id: int
    code: str
    amount: int
    credited: int | None
    status: str
    created_at: str
    intent_product_id: int | None = None
    intent_quantity: int | None = None
    intent_unit_price: int | None = None
    resolved_by: str | None = None  # sepay · admin:<id> · user · expired
    resolved_at: str | None = None
    coupon: str | None = None
    intent_extra: int = 0  # số đã cộng vào QR của đơn lẻ (PLAN-289)

    @property
    def by_name(self) -> bool:
        """Mã kiểu tên người («Le Thi Lan chuyen khoan»), không phải mã NAPxxxxxx: có thể trùng tên thật của người khác."""
        return not self.code.startswith("NAP")


@dataclass(frozen=True)
class Coupon:
    """Mã giảm giá (PLAN-269), lưu state `coupon:<MÃ>`. Mỗi khách dùng một lần."""
    code: str
    level: str  # p1000 = giảm 10% · v5000 = giảm 5.000đ cho cả đơn
    max_uses: int
    until: str
    stopped: bool = False
    used: int = 0  # đơn đã mua + mã QR đang chờ trả
    given: int = 0  # tổng tiền đã giảm
    only: int | None = None  # PLAN-282: mã chỉ dùng cho món này; None = mọi món

    @property
    def live(self) -> bool:
        return not self.stopped and self.until > utcnow() and self.used < self.max_uses

    def usable_for(self, product_id: int) -> bool:
        return self.live and self.only in (None, product_id)


@dataclass(frozen=True)
class OwnPrice:
    """Giá riêng của một khách cho một món (PLAN-282), lưu state `own_price:<khách>:<món>`."""
    user_id: int
    product_id: int
    price: int
    once: bool  # chỉ cho một đơn; đơn hỏng (hoàn tiền) thì giá dùng lại được


@dataclass(frozen=True)
class ApiKey:
    id: int
    user_id: int
    prefix: str
    discount_bps: int
    active: bool
    created_at: str
    last_used_at: str | None
    user_label: str = ""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def unit_price(price: int, discount_bps: int) -> int:
    """Giá sau giảm, làm tròn giảm giá xuống (phần lẻ đồng thuộc về shop)."""
    return price - price * discount_bps // 10_000


def ctv_price(product: Product, bps: int) -> int:
    """Giá CTV trong bot: theo mức riêng của món nếu có, không thì giảm `bps` (mức của người mua, 0 = khách thường).
    Không dưới giá vốn (kể cả giá gốc món shop tự làm), không quá giá lẻ."""
    if bps <= 0:
        return product.price
    rule = decode_rule(product.ctv_rule)
    retail = product.regular_price or product.price  # đang khuyến mãi: không giảm chồng, lấy giá nào thấp hơn
    if rule is None:
        price = unit_price(retail, bps)
    else:
        price = unit_price(retail, rule.value) if rule.kind == "pct" else retail - rule.value
    return min(max(price, product.cost or 0, product.shop_cost or 0), product.price)


def for_ctv(product: Product, bps: int) -> Product:
    """Bản của món để hiện cho người mua này: CTV thấy giá CTV kèm giá lẻ, khách thường thấy y nguyên."""
    price = ctv_price(product, bps)
    if price >= product.price:
        return product
    return replace(product, price=price, list_price=product.regular_price or product.price, regular_price=None, promo_until=None)


OWN_KEY = "own_price:"


def for_own(product: Product, price: int | None) -> Product:
    """Bản của món để hiện cho khách có giá riêng. Giá đang bán đã thấp bằng / hơn thì giữ nguyên."""
    if price is None or price >= product.price:
        return product
    return replace(product, price=price, list_price=product.list_price or product.regular_price or product.price,
                   regular_price=None, promo_until=None, own_price=True, small_extra=0)


def reseller_price(product: Product, discount_bps: int) -> int:
    """Giá cho khoá API đại lý: mức giảm của khoá tính trên giá thường, đang khuyến mãi thì lấy giá nào thấp hơn."""
    return min(unit_price(product.regular_price or product.price, discount_bps), product.price)


# ---------- khuyến mãi có hạn (PLAN-268) ----------

PROMO_KEY = "promo:"  # state promo:<món> = "<mức>|<lúc hết>"; mức: p2000 = giảm 20% · g1500 = còn 1.500đ


def promo_price(product: Product, code: str) -> int:
    """Giá khuyến mãi tính trên giá thường. Không bao giờ dưới giá vốn (giá nguồn có thể tăng giữa đợt)."""
    regular = product.regular_price or product.price
    price = unit_price(regular, int(code[1:])) if code[0] == "p" else int(code[1:])
    return max(price, product.cost or 0, product.shop_cost or 0)


COUPON_KEY = "coupon:"
MAX_OFF_BPS = 9_000  # khuyến mãi và mã giảm giá không bao giờ giảm quá 90%


def coupon_price(product: Product, quantity: int, level: str) -> int:
    """Giá 1 món khi dùng mã, tính trên giá thường (không giảm chồng). Mã giảm theo tiền chia đều cho các món, làm tròn
    lên nên khách được giảm ít nhất đúng số ghi trên mã. Chưa xét giá vốn nguồn."""
    retail, value = product.regular_price or product.price, int(level[1:])
    price = unit_price(retail, value) if level[0] == "p" else retail - -(-value // quantity)
    return max(price, unit_price(retail, MAX_OFF_BPS), product.shop_cost or 0)


def without_promo(product: Product) -> Product:
    """Món với giá thường: cho các màn chỉnh giá của admin và phần soát giá lệch."""
    if product.regular_price is None:
        return product
    return replace(product, price=product.regular_price, regular_price=None, promo_until=None)


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def clean_lines(lines: Iterable[str]) -> list[str]:
    """Mỗi dòng không rỗng là một món; bỏ trùng trong cùng lần nhập, giữ thứ tự."""
    seen: set[str] = set()
    out: list[str] = []
    for line in lines:
        text = line.strip()
        if text and text not in seen:
            seen.add(text)
            out.append(text)
    return out


def desc_source_key(product_id: int) -> str:
    """Mô tả gốc của nguồn lúc viết bản dịch, xem `translate_description`."""
    return f"desc_src:{int(product_id)}"


def desc_own_key(product_id: int) -> str:
    """Cờ «admin đã tự sửa mô tả món này» (đồng bộ nguồn không ghi đè)."""
    return f"desc_own:{int(product_id)}"

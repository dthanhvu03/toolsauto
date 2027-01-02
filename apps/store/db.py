"""SQLite của bot bán hàng. Mọi thay đổi tiền và kho đi qua một giao dịch BEGIN IMMEDIATE.

Bot Telegram và API đại lý là hai tiến trình dùng chung file này, nên mỗi thao tác mở kết nối riêng
(WAL + busy_timeout) thay vì giữ một kết nối dài.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from store import customer_input, fill
from store.pricing import FEE_KEY, SMALL_ORDER, fee_of, small_order_extra
from store.pricing import decode as decode_rule
from store.stars_ledger import SCHEMA as STARS_SCHEMA
from store.stars_ledger import as_utc, finish_reconciliation, reconciliation_cost, vendor_hold
from store.suppliers import EXTRA_ID_BASE, FATCAT, funds_base_key, funds_key, label
from store.transfer_note import random_note, squash

logger = logging.getLogger("store")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    balance INTEGER NOT NULL DEFAULT 0 CHECK (balance >= 0),
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_users_username ON users(lower(username));

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    price INTEGER NOT NULL CHECK (price > 0),
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stock_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id),
    content TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'available',
    order_id INTEGER REFERENCES orders(id),
    added_at TEXT NOT NULL,
    sold_at TEXT,
    UNIQUE (product_id, content)
);
CREATE INDEX IF NOT EXISTS idx_stock_available ON stock_items(product_id, status, id);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    product_name TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price INTEGER NOT NULL,
    total INTEGER NOT NULL,
    source TEXT NOT NULL,
    api_key_id INTEGER REFERENCES api_keys(id),
    client_ref TEXT,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_client_ref ON orders(user_id, client_ref) WHERE client_ref IS NOT NULL;

CREATE TABLE IF NOT EXISTS topups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    code TEXT UNIQUE NOT NULL,
    amount INTEGER NOT NULL,
    credited INTEGER,
    status TEXT NOT NULL DEFAULT 'pending',
    bank_ref TEXT UNIQUE,
    resolved_by TEXT,
    created_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    delta INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    kind TEXT NOT NULL,
    ref TEXT,
    note TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    key_hash TEXT UNIQUE NOT NULL,
    prefix TEXT NOT NULL,
    discount_bps INTEGER NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    revoked_at TEXT,
    last_used_at TEXT
);

CREATE TABLE IF NOT EXISTS api_key_blocks (
    key_id INTEGER NOT NULL REFERENCES api_keys(id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    PRIMARY KEY (key_id, product_id)
);

CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    content TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items(order_id);

CREATE TABLE IF NOT EXISTS state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Mọi giao dịch tiền vào SePay báo sang, kể cả không khớp mã: SePay tính hạn mức theo số này.
CREATE TABLE IF NOT EXISTS sepay_events (
    ref TEXT PRIMARY KEY,
    received_at TEXT NOT NULL
);

-- Khoản chi ngoài bot do admin tự ghi (bù khách, bảo hành, phí…): trừ vào lãi ròng và dòng tiền.
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    amount INTEGER NOT NULL CHECK (amount > 0),
    note TEXT NOT NULL,
    order_id INTEGER REFERENCES orders(id),
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_expenses_created ON expenses(created_at);

-- Tiền admin nạp vào ví FatCat (vốn; số âm = rút về): đối chiếu với vốn đã dùng mua hàng + số dư FatCat thực.
CREATE TABLE IF NOT EXISTS capital (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    amount INTEGER NOT NULL CHECK (amount <> 0),
    note TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

# Cột thêm sau khi bot đã chạy thật (PLAN-097 bước 2: lấy hàng từ FatCat). migrate() tự ALTER khi thiếu.
ADDED_COLUMNS = {
    "users": {
        "notify_off": "INTEGER NOT NULL DEFAULT 0",  # khách tự tắt tin "HÀNG MỚI VỀ"
        "blocked_at": "TEXT",  # khách đã chặn bot (gửi tin bị 403); /start lại thì xoá
        # PLAN-231: cộng tác viên mua trong bot được giảm bấy nhiêu (bps, 300 = 3%); 0 = khách thường.
        "ctv_bps": "INTEGER NOT NULL DEFAULT 0",
    },
    "products": {
        "upstream_id": "INTEGER",  # id sản phẩm bên FatCat; NULL = hàng tự nhập kho
        "upstream_cost": "INTEGER",  # giá FatCat tính cho mình (giá vốn)
        "upstream_stock": "INTEGER",
        "upstream_max": "INTEGER",  # số tối đa mỗi lượt mua bên FatCat
        "upstream_available": "INTEGER NOT NULL DEFAULT 1",  # FatCat còn mở bán cho khóa của mình
        "synced_at": "TEXT",
        # PLAN-226: 1 = hàng riêng của shop, khách phải nhắn shop để mua; bot và API không bán tự động.
        "contact_only": "INTEGER NOT NULL DEFAULT 0",
        # PLAN-230: nguồn của món (fatcat / tuno) và mã món bên nguồn khác FatCat (sku). Hàng tự nhập: không dùng.
        "supplier": "TEXT NOT NULL DEFAULT 'fatcat'",
        "upstream_ref": "TEXT",
        # Giá gốc món shop làm trực tiếp. Tách khỏi upstream_cost / unit_cost: hai cột đó dùng đối chiếu ví FatCat.
        "shop_cost": "INTEGER",
        # PLAN-231: mức giảm CTV riêng của món, thay mức của từng người. p1000 = giảm 10% · v20000 = giảm 20.000đ ·
        # p0 = không giảm · NULL = theo mức từng người.
        "ctv_rule": "TEXT",
        "contact_note": "TEXT",  # lời dặn khách ở món shop làm trực tiếp; NULL = câu mặc định
        # PLAN-264: món shop làm trực tiếp, 1 = làm trước trả sau (đơn mở khi chưa có tiền); 0 = trả trước rồi mới làm.
        "pay_later": "INTEGER NOT NULL DEFAULT 0",
        # PLAN-258: món này là nguồn dự phòng của món chính có id này (ẩn khỏi shop). NULL = món bình thường.
        "fill_for": "INTEGER",
        # PLAN-284: nguồn cần thông tin của khách mới làm được: email / phone; NULL = món thường.
        "needs": "TEXT",
    },
    "orders": {
        "status": "TEXT NOT NULL DEFAULT 'done'",  # done · pending (chờ FatCat) · shop (đã trả, chờ shop làm) · partial · failed
        # PLAN-264, món trả sau: unpaid (shop nhận làm, khách chưa trả) · made (làm xong, chờ khách trả).
        "refunded": "INTEGER NOT NULL DEFAULT 0",
        "upstream_request_id": "TEXT",
        "upstream_order_id": "TEXT",
        "note": "TEXT",
        "updated_at": "TEXT",
        "unit_cost": "INTEGER",  # giá vốn 1 món lúc bán (hàng FatCat); NULL = hàng tự nhập, không tính vốn
        # 1 = khách đã trả, ví FatCat của shop chưa đủ nhập: chưa gọi FatCat, chờ admin nạp ví rồi bot tự lấy hàng.
        "waiting_funds": "INTEGER NOT NULL DEFAULT 0",
        # Số đang giữ trong cache upstream_balance cho đơn này. 0 = chưa giữ. Khác giá FatCat thực trừ thì chỉnh cache.
        "funds_held": "INTEGER NOT NULL DEFAULT 0",
        # PLAN-230, chỉ dùng cho nguồn không có mã chống mua trùng: NULL = chưa gửi lệnh mua · calling = đang gửi ·
        # unclear = đã gửi nhưng chưa rõ kết quả, chờ admin · working = nguồn đã nhận và trừ tiền, đang làm tay
        # (PLAN-284, bot tự hỏi lại tới khi xong). upstream_call: JSON giờ gọi, ví trước / sau, phản hồi gốc.
        "upstream_state": "TEXT",
        "upstream_call": "TEXT",
        # PLAN-231: mức CTV của người mua lúc đặt đơn (bps); 0 = mua với tư cách khách lẻ. Đơn trước 17/12 đều là 0.
        "ctv_bps": "INTEGER NOT NULL DEFAULT 0",
        # PLAN-258: JSON id các món (nguồn) đơn đã thử và bị từ chối chắc chắn; không chọn lại khi đổi nguồn.
        "fill_tried": "TEXT",
        # PLAN-267: 1 = giao từ hàng dự trữ mua sẵn. Vốn vẫn ghi ở unit_cost để tính lãi, nhưng ví nguồn đã trừ từ lúc
        # mua dự trữ nên mọi phép đối chiếu ví phải bỏ qua đơn này (WALLET_SQL).
        "from_stock": "INTEGER NOT NULL DEFAULT 0",
        # PLAN-269: mã giảm giá đơn đã dùng và số tiền mã đã giảm cho cả đơn. Đơn failed thì lượt mã được trả lại.
        "coupon": "TEXT",
        "coupon_off": "INTEGER NOT NULL DEFAULT 0",
        "customer_input": "TEXT",  # PLAN-284: email / số điện thoại khách đưa để nguồn nâng cấp
        "for_customer": "TEXT",  # PLAN-295: admin mua hộ ai (tên / Zalo); có giá trị thì đơn tính là của khách
        "code": "TEXT",  # mã đơn của shop (AIS-7K3F): thứ duy nhất khách thấy; ngẫu nhiên nên không lộ số đơn
    },
    "stock_items": {
        "cost": "INTEGER",  # PLAN-267: giá vốn hàng dự trữ (giá nguồn lúc nhập); NULL = hàng shop tự nhập
    },
    "capital": {
        "supplier": "TEXT NOT NULL DEFAULT 'fatcat'",  # ví nguồn nào được nạp
    },
    "topups": {
        # Thanh toán QR cho một đơn (mua thẳng không cần nạp ví trước): tiền vào là bot tự mua món này.
        "intent_product_id": "INTEGER",
        "intent_quantity": "INTEGER",
        # Giá 1 món lúc tạo QR: tiền về (trong 5 phút mã còn hiệu lực) thì bán đúng giá này dù giá đã tăng.
        "intent_unit_price": "INTEGER",
        # PLAN-261: lúc bước sau-khi-cộng-tiền (báo khách, tự mua) đã chạy xong hoặc đã được nhận làm lại.
        # NULL ở mã đã trả = tiến trình chết giữa chừng; luồng nền của bot làm nốt.
        "followed_up_at": "TEXT",
        "coupon": "TEXT",  # PLAN-269: mã giảm giá đã tính vào QR; QR còn chờ là đang giữ một lượt của mã
        "intent_extra": "INTEGER NOT NULL DEFAULT 0",  # PLAN-289: số đã cộng vào tổng đơn lẻ lúc tạo QR
    },
}
# Chạy MỘT lần, đúng lúc cột vừa được thêm: mã đã xử lý từ trước coi như đã xong, không làm lại.
ADDED_BACKFILL = {
    ("topups", "followed_up_at"):
        "UPDATE topups SET followed_up_at = COALESCE(resolved_at, created_at) WHERE status != 'pending'",
}
POST_MIGRATE = """
UPDATE orders SET unit_cost = (SELECT p.upstream_cost FROM products p WHERE p.id = orders.product_id)
    WHERE unit_cost IS NULL AND upstream_request_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_products_upstream ON products(upstream_id) WHERE upstream_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_products_supplier_ref ON products(supplier, upstream_ref)
    WHERE upstream_ref IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_code ON orders(code) WHERE code IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id, id);
CREATE INDEX IF NOT EXISTS idx_topups_user_status ON topups(user_id, status);
CREATE INDEX IF NOT EXISTS idx_topups_status_created ON topups(status, created_at);
INSERT INTO order_items(order_id, content)
    SELECT s.order_id, s.content FROM stock_items s
    WHERE s.order_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM order_items o WHERE o.order_id = s.order_id);
"""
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


class StoreRepository:
    def __init__(self, path: str):
        self.path = path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout = 15000")
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def _tx(self, *, busy_timeout_ms: int | None = None) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            if busy_timeout_ms is not None:
                conn.execute(f"PRAGMA busy_timeout = {max(0, min(int(busy_timeout_ms), 15000))}")
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")
        finally:
            conn.close()

    def migrate(self) -> None:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._read() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA + STARS_SCHEMA)
            for table, columns in ADDED_COLUMNS.items():
                have = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
                for column, ddl in columns.items():
                    if column not in have:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
                        if (table, column) in ADDED_BACKFILL:
                            conn.execute(ADDED_BACKFILL[(table, column)])
            conn.executescript(POST_MIGRATE)
        with self._tx() as conn:  # đơn có từ trước khi có mã riêng
            for row in conn.execute("SELECT id FROM orders WHERE code IS NULL").fetchall():
                conn.execute("UPDATE orders SET code = ? WHERE id = ?", (_new_order_code(conn), row["id"]))

    # ---------- state ----------

    def get_state(self, key: str) -> str | None:
        with self._read() as conn:
            row = conn.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_state(self, key: str, value: str) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO state(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )

    def bump_state(self, key: str) -> None:
        """Bộ đếm: cộng một."""
        with self._tx() as conn:
            conn.execute("INSERT INTO state(key, value) VALUES (?, '1') ON CONFLICT(key) DO UPDATE SET "
                         "value = CAST(value AS INTEGER) + 1", (key,))

    def delete_state(self, key: str) -> None:
        with self._tx() as conn:
            conn.execute("DELETE FROM state WHERE key = ?", (key,))

    def states_with_prefix(self, prefix: str) -> dict[str, str]:
        """Mọi state có khoá bắt đầu bằng `prefix` — một truy vấn (dùng khoảng khoá, đi theo chỉ mục)."""
        with self._read() as conn:
            rows = conn.execute("SELECT key, value FROM state WHERE key >= ? AND key < ?",
                                (prefix, prefix + "\U0010ffff")).fetchall()
        return {row["key"]: row["value"] for row in rows}

    def upstream_funds(self, supplier: str = FATCAT) -> int | None:
        """Số dư ví nguồn lần đọc gần nhất (trừ dần theo đơn vừa đặt). None = chưa biết."""
        raw = self.get_state(funds_key(supplier))
        return int(raw) if raw and raw.lstrip("-").isdigit() else None

    # ---------- users ----------

    def touch_user(self, user_id: int, username: str | None, first_name: str | None) -> User:
        now = utcnow()
        with self._tx() as conn:
            conn.execute(
                """INSERT INTO users(user_id, username, first_name, created_at, last_seen_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET username = excluded.username,
                       first_name = excluded.first_name, last_seen_at = excluded.last_seen_at, blocked_at = NULL""",
                (user_id, username, first_name, now, now),
            )
            return _user(conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone())

    def record_source(self, user_id: int, code: str) -> bool:
        """Ghi nguồn khách (mã ?start=, PLAN-153). Gọi khi khách mới /start lần đầu; đã có thì không ghi đè."""
        with self._tx() as conn:
            cur = conn.execute("INSERT OR IGNORE INTO state(key, value) VALUES (?, ?)", (f"src:{user_id}", code))
            return cur.rowcount == 1

    def save_campaign(self, code: str, fields: dict[str, str]) -> bool:
        """Web báo mã phiên → UTM (PLAN-260). Bản đầu giữ nguyên: mã đã có thì không ghi đè. Sai dạng thì bỏ."""
        if not CAMPAIGN_CODE_RE.fullmatch(code or ""):
            return False
        data = {k: fields[k] for k in CAMPAIGN_FIELDS if isinstance(fields.get(k), str) and CAMPAIGN_VALUE_RE.fullmatch(fields[k])}
        if "utm_source" not in data:
            return False
        data["at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._tx() as conn:
            count = conn.execute("SELECT COUNT(*) FROM state WHERE key >= 'utm:' AND key < 'utm;'").fetchone()[0]
            if count >= CAMPAIGN_MAX:
                return False
            cur = conn.execute("INSERT OR IGNORE INTO state(key, value) VALUES (?, ?)", (f"utm:{code}", json.dumps(data)))
            return cur.rowcount == 1

    def campaign(self, code: str) -> dict[str, str] | None:
        raw = self.get_state(f"utm:{code}") if CAMPAIGN_CODE_RE.fullmatch(code or "") else None
        try:
            return json.loads(raw) if raw else None
        except ValueError:
            return None

    def record_campaign_open(self, user_id: int, code: str, product_id: int | None) -> None:
        """Khách mở bot bằng link mang mã nguồn web (PLAN-260): lượt mở đầu tiên theo mã + lần chạm gần nhất của khách.
        Đơn đối chiếu sau bằng user_id + thời gian (không thêm cột vào bảng đơn, không đụng luồng trả tiền)."""
        if not CAMPAIGN_CODE_RE.fullmatch(code or ""):
            return
        value = json.dumps({"code": code, "product": product_id,
                            "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        with self._tx() as conn:
            conn.execute("INSERT OR IGNORE INTO state(key, value) VALUES (?, ?)", (f"utm_open:{code}:{int(user_id)}", value))
            conn.execute("INSERT INTO state(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                         (f"utm_last:{int(user_id)}", value))

    def mark_step(self, user_id: int, step: str, value: str) -> None:
        """PLAN-172: lần đầu khách tới một bước (product = xem món, confirm = chọn số lượng) — đếm phễu, chỉ ghi lần đầu."""
        with self._tx() as conn:
            conn.execute("INSERT OR IGNORE INTO state(key, value) VALUES (?, ?)", (f"step:{step}:{user_id}", value))

    def add_wake(self, user_id: int) -> None:
        """«🔔 Báo tôi khi shop mở» (PLAN-172): ghi khách chờ; shop mở lại thì bot nhắn rồi xoá."""
        self.set_state(f"wake:{user_id}", datetime.now(timezone.utc).isoformat(timespec="seconds"))

    def pop_wakes(self) -> list[int]:
        """Lấy và xoá mọi khách đang chờ shop mở (một giao dịch: không nhắn trùng)."""
        with self._tx() as conn:
            rows = conn.execute("SELECT key FROM state WHERE key >= 'wake:' AND key < 'wake;'").fetchall()
            conn.execute("DELETE FROM state WHERE key >= 'wake:' AND key < 'wake;'")
        return [int(r["key"][5:]) for r in rows]

    def source_counts(self, days: int = 7) -> list[tuple[str, int]]:
        """Khách mới theo nguồn trong `days` ngày gần nhất."""
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        with self._read() as conn:
            rows = conn.execute(
                """SELECT s.value, COUNT(*) AS n FROM state s
                   JOIN users u ON u.user_id = CAST(substr(s.key, 5) AS INTEGER)
                   WHERE s.key >= 'src:' AND s.key < 'src;' AND u.created_at >= ?
                   GROUP BY s.value ORDER BY n DESC, s.value LIMIT 6""",
                (since,),
            ).fetchall()
        return [(str(r[0]), int(r[1])) for r in rows]

    def get_user(self, user_id: int) -> User | None:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return _user(row) if row else None

    def find_user(self, ref: str) -> User | None:
        """@username (không phân biệt hoa thường) hoặc ID Telegram. Khách phải từng /start bot."""
        ref = (ref or "").strip()
        with self._read() as conn:
            if ref.lstrip("-").isdigit():
                row = conn.execute("SELECT * FROM users WHERE user_id = ?", (int(ref),)).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM users WHERE lower(username) = lower(?)", (ref.lstrip("@"),)
                ).fetchone()
        return _user(row) if row else None

    def set_ctv(self, user_id: int, bps: int) -> User | None:
        """Đặt mức giảm CTV (0 = thôi làm CTV). Trả khách sau khi đổi, None nếu chưa từng /start."""
        if not 0 <= bps <= 5_000:
            raise StoreError("bad_discount")
        with self._tx() as conn:
            conn.execute("UPDATE users SET ctv_bps = ? WHERE user_id = ?", (bps, user_id))
        return self.get_user(user_id)

    def raise_ctv(self, user_id: int, current: int, bps: int) -> bool:
        """Bot tự nâng mức CTV. Chỉ ghi khi mức vẫn là `current`: admin vừa đổi tay thì nhường admin."""
        with self._tx() as conn:
            return conn.execute("UPDATE users SET ctv_bps = ? WHERE user_id = ? AND ctv_bps = ? AND ctv_bps > 0",
                                (bps, user_id, current)).rowcount == 1

    def ctv_tiers(self) -> list[tuple[int, int]]:
        """Mốc tự nâng admin đặt: [(doanh thu 30 ngày, mức giảm bps)], từ thấp tới cao. Rỗng = không tự nâng."""
        raw = self.get_state("ctv_tiers")
        return sorted((int(a), int(b)) for a, b in json.loads(raw)) if raw else []

    def set_ctv_tiers(self, tiers: list[tuple[int, int]]) -> None:
        self.set_state("ctv_tiers", json.dumps(sorted(tiers)))

    def set_ctv_rule(self, product_id: int, code: str | None) -> Product | None:
        """Đặt mức giảm CTV riêng của món; None = bỏ, theo mức từng người."""
        if code is not None and decode_rule(code) is None:
            raise StoreError("bad_discount")
        with self._tx() as conn:
            conn.execute("UPDATE products SET ctv_rule = ? WHERE id = ?", (code, product_id))
        return self.get_product(product_id)

    def ctv_list(self, days: int = 30) -> list[tuple[User, dict[str, int]]]:
        """Mọi CTV kèm số mua trong kỳ, người mua nhiều tiền đứng trước."""
        with self._read() as conn:
            users = [_user(r) for r in conn.execute("SELECT * FROM users WHERE ctv_bps > 0").fetchall()]
        return sorted(((u, self.buyer_stats(u.user_id, days)) for u in users), key=lambda x: -x[1]["revenue"])

    def buyer_stats(self, user_id: int, days: int = 30) -> dict[str, int]:
        """Đơn đã giao của một khách trong kỳ, mua trong bot lẫn qua API. Cách tính như stats()."""
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        with self._read() as conn:
            return _sales_summary(conn, "o.user_id = ? AND o.created_at >= ?", (user_id, since))

    def set_notify(self, user_id: int, on: bool) -> None:
        with self._tx() as conn:
            conn.execute("UPDATE users SET notify_off = ? WHERE user_id = ?", (0 if on else 1, user_id))

    def mark_blocked(self, user_id: int) -> None:
        with self._tx() as conn:
            conn.execute("UPDATE users SET blocked_at = ? WHERE user_id = ?", (utcnow(), user_id))

    def broadcast_targets(self) -> list[int]:
        """Khách nhận tin hàng mới: chưa tắt, chưa chặn bot."""
        with self._read() as conn:
            return [row["user_id"] for row in conn.execute(
                "SELECT user_id FROM users WHERE notify_off = 0 AND blocked_at IS NULL ORDER BY user_id"
            )]

    def adjust_balance(self, user_id: int, delta: int, note: str, by: str) -> int:
        with self._tx() as conn:
            return _move_money(conn, user_id, delta, "adjust", by, note)

    # ---------- products & stock ----------

    def add_product(self, name: str, price: int, description: str = "") -> int:
        if price <= 0:
            raise StoreError("bad_price")
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT INTO products(name, description, price, created_at) VALUES (?, ?, ?, ?)",
                (name.strip(), description.strip(), price, utcnow()),
            )
            return int(cur.lastrowid)

    def update_product(self, product_id: int, *, price: int | None = None, active: bool | None = None,
                       name: str | None = None, description: str | None = None,
                       contact_only: bool | None = None, shop_cost: int | None = None,
                       contact_note: str | None = None, pay_later: bool | None = None, why: str = "") -> Product:
        """`why`: lý do ẩn, chỉ dùng khi active=False."""
        if price is not None and price <= 0:
            raise StoreError("bad_price")
        with self._tx() as conn:
            if not conn.execute("SELECT 1 FROM products WHERE id = ?", (product_id,)).fetchone():
                raise StoreError("product_not_found")
            for column, value in (("price", price), ("active", None if active is None else int(active)),
                                  ("name", name), ("description", description),
                                  ("contact_only", None if contact_only is None else int(contact_only)),
                                  ("shop_cost", shop_cost), ("contact_note", contact_note),
                                  ("pay_later", None if pay_later is None else int(pay_later))):
                if value is not None:
                    conn.execute(f"UPDATE products SET {column} = ? WHERE id = ?", (value, product_id))
            if active is not None:  # nhớ món do admin ẩn, để không nhắc «món mới chưa mở» và nói được vì sao ẩn
                conn.execute("DELETE FROM state WHERE key = ?", (hidden_key(product_id),))
                if not active:
                    conn.execute("INSERT INTO state(key, value) VALUES (?, ?)", (hidden_key(product_id), f"{utcnow()}|{why}"))
            if description is not None:  # admin tự viết: đồng bộ nguồn không ghi đè nữa
                conn.execute("DELETE FROM state WHERE key = ?", (desc_source_key(product_id),))
                conn.execute("INSERT INTO state(key, value) VALUES (?, '1') ON CONFLICT(key) DO NOTHING",
                             (desc_own_key(product_id),))
            return _load_product(conn, product_id)

    def translate_description(self, product_id: int, text: str) -> None:
        """Viết lại mô tả nguồn cho khách dễ đọc. Khác admin tự viết: nguồn đổi mô tả gốc thì bản này hết hiệu lực,
        kẻo khách nhận hướng dẫn cũ (trang lấy mã, định dạng) cho hàng mới."""
        source = self.get_product(product_id).description
        self.update_product(product_id, description=text)
        self.set_state(desc_source_key(product_id), source)

    def get_product(self, product_id: int) -> Product | None:
        """Món như khách thấy: món chính có nguồn dự phòng thì tồn kho / còn bán tính gộp mọi nguồn (PLAN-258)."""
        with self._read() as conn:
            product = _load_product(conn, product_id)
            return _shown(conn, product) if product else None

    def list_products(self, include_inactive: bool = False) -> list[Product]:
        """include_inactive=False: món khách mua được. Nguồn dự phòng không hiện; món chính còn bán nếu một nguồn còn."""
        where = "" if include_inactive else "WHERE p.active = 1 AND p.fill_for IS NULL"
        with self._read() as conn:
            rows = conn.execute(f"SELECT p.*, {STOCK_SQL} FROM products p {where} ORDER BY p.id").fetchall()
            mains, reserves, promos, fee = _fill_mains(conn), _reserves(conn), _promos(conn), _fee(conn)
            products = [_shown(conn, p, mains, reserves, promos, fee) for p in map(_product, rows)]
        return products if include_inactive else [p for p in products if p.available]

    # ---------- khuyến mãi có hạn (PLAN-268) ----------

    def set_promo(self, product_id: int, code: str, hours: int) -> str:
        """Đặt (hoặc thay) khuyến mãi của món. Trả lúc hết."""
        return self.set_promos([product_id], code, hours)

    def set_promos(self, product_ids: Iterable[int], code: str, hours: int) -> str:
        """Cùng một mức cho nhiều món, trong một giao dịch."""
        until = _hours_ahead(hours)
        with self._tx() as conn:
            conn.executemany(
                "INSERT INTO state(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                [(f"{PROMO_KEY}{pid}", f"{code}|{until}") for pid in product_ids])
        return until

    def clear_promos(self) -> int:
        """Dừng mọi khuyến mãi đang chạy. Trả số món."""
        with self._tx() as conn:
            keys = [(key,) for key in _state_prefix(conn, PROMO_KEY)]
            conn.executemany("DELETE FROM state WHERE key = ?", keys)
        return len(keys)

    def promo_preview(self, product_id: int, code: str) -> Product | None:
        """Món như khách sẽ thấy nếu chạy mức này (không ghi gì): giá thấp có thể loại nguồn dự phòng nên tồn kho đổi."""
        with self._read() as conn:
            raw = _load_product(conn, product_id)
            return _shown(conn, raw, promos={product_id: (code, utcnow())}) if raw else None

    def clear_promo(self, product_id: int) -> None:
        self.delete_state(f"{PROMO_KEY}{product_id}")

    def pop_expired_promos(self) -> list[int]:
        """Xoá các khuyến mãi đã hết giờ, trả id món. Giá đã tự về giá thường từ đúng lúc hết, đây chỉ là dọn và báo."""
        now = utcnow()
        if all(value.partition("|")[2] > now for value in self.states_with_prefix(PROMO_KEY).values()):
            return []  # vòng nền gọi liên tục: không giành khoá ghi khi chẳng có gì để dọn
        with self._tx() as conn:
            gone = [key for key, value in _state_prefix(conn, PROMO_KEY).items() if value.partition("|")[2] <= now]
            conn.executemany("DELETE FROM state WHERE key = ?", [(key,) for key in gone])
        return [int(key.removeprefix(PROMO_KEY)) for key in gone]

    # ---------- mã giảm giá (PLAN-269) ----------

    def coupons(self) -> list[Coupon]:
        """Mọi mã, mã còn dùng được trước, rồi mã mới hết hạn trước."""
        with self._read() as conn:
            found = [_coupon(conn, key.removeprefix(COUPON_KEY)) for key in _state_prefix(conn, COUPON_KEY)]
        return sorted(sorted(found, key=lambda c: c.until, reverse=True), key=lambda c: not c.live)

    def coupon(self, code: str) -> Coupon | None:
        with self._read() as conn:
            return _coupon(conn, code)

    def create_coupon(self, code: str, level: str, max_uses: int, days: int, only: int | None = None) -> Coupon | None:
        """None = tên mã đã có (kể cả mã cũ: khách từng dùng tên đó sẽ bị báo «đã dùng»)."""
        with self._tx() as conn:
            value = json.dumps({"level": level, "max_uses": max_uses, "until": _hours_ahead(days * 24),
                                **({"only": only} if only else {})})
            done = conn.execute("INSERT INTO state(key, value) VALUES (?, ?) ON CONFLICT(key) DO NOTHING",
                                (f"{COUPON_KEY}{code}", value)).rowcount
            return _coupon(conn, code) if done else None

    def stop_coupon(self, code: str) -> Coupon | None:
        with self._tx() as conn:
            row = conn.execute("SELECT value FROM state WHERE key = ?", (f"{COUPON_KEY}{code}",)).fetchone()
            if row is None:
                return None
            conn.execute("UPDATE state SET value = ? WHERE key = ?",
                         (json.dumps({**json.loads(row["value"]), "stopped": True}), f"{COUPON_KEY}{code}"))
            return _coupon(conn, code)

    def quote(self, user_id: int, product_id: int, quantity: int, coupon: str | None = None) -> tuple[int, int]:
        """(giá 1 món khi dùng mã, giá không dùng mã) — cùng phép tính với `buy`. Mã không dùng được thì ném StoreError."""
        with self._read() as conn:
            raw = _load_product(conn, product_id)
            if raw is None:
                raise StoreError("product_not_found")
            raw = _with_promo(raw, _promos(conn))
            product = _shown(conn, raw)
            level = _coupon_level(conn, coupon, user_id, product_id, own_qr=False) if coupon else None
            own = _own_price(conn, user_id, product_id)
            src, from_stock, basis = _source_for(conn, raw, quantity, cap=_promised(conn, product, quantity, own, coupon, level))
            if src is None:
                raise StoreError("out_of_stock", available=product.stock)
            unit, full, _ = _sale_unit(product, basis, from_stock, quantity, 0, _ctv_bps(conn, user_id), level, own)
        if coupon and unit >= full:
            raise StoreError("coupon_no_gain")
        return unit, full

    # ---------- giá riêng cho một khách (PLAN-282) ----------

    def set_own_price(self, user_id: int, product_id: int, price: int, once: bool) -> None:
        with self._tx() as conn:
            last = conn.execute("SELECT COALESCE(MAX(id), 0) FROM orders").fetchone()[0]
            conn.execute("INSERT INTO state(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                         (f"{OWN_KEY}{user_id}:{product_id}", json.dumps({"price": price, "once": once, "after": last})))

    def drop_own_price(self, user_id: int, product_id: int) -> None:
        self.delete_state(f"{OWN_KEY}{user_id}:{product_id}")

    def own_price(self, user_id: int, product_id: int) -> OwnPrice | None:
        return next((p for p in self.own_prices(user_id) if p.product_id == product_id), None)

    def own_prices(self, user_id: int | None = None) -> list[OwnPrice]:
        """Giá riêng còn dùng được của một khách (None = mọi khách)."""
        with self._read() as conn:
            found = []
            for key, value in _state_prefix(conn, OWN_KEY if user_id is None else f"{OWN_KEY}{user_id}:").items():
                who, pid = (int(x) for x in key.removeprefix(OWN_KEY).split(":"))
                price = _own_price(conn, who, pid)
                if price is not None:
                    found.append(OwnPrice(who, pid, price, bool(json.loads(value).get("once"))))
            return found

    def own_units(self, user_id: int) -> dict[int, int]:
        """{món: giá khách này sẽ trả khi mua 1 món} cho các món có giá riêng, đã xét giá vốn của nguồn sẽ lấy."""
        prices = self.own_prices(user_id)
        units = {}
        with self._read() as conn:
            for own in prices:
                raw = _load_product(conn, own.product_id)
                if raw is None:
                    continue
                raw = _with_promo(raw, _promos(conn))
                src, from_stock, basis = _source_for(conn, raw, 1, toss=False, cap=own.price)
                cost = basis if src else raw.cost  # hết hàng: vẫn hiện giá riêng để khách biết
                units[own.product_id] = own.price if src is None else _sale_unit(
                    _shown(conn, raw), cost, from_stock, 1, 0, _ctv_bps(conn, user_id), None, own.price)[0]
        return units

    def recent_users(self, limit: int, skip: Iterable[int] = ()) -> list[User]:
        skip = list(skip)
        with self._read() as conn:
            return [_user(r) for r in conn.execute(
                f"SELECT * FROM users WHERE user_id > 0 AND blocked_at IS NULL AND user_id NOT IN ({','.join('?' * len(skip))}) "
                "ORDER BY last_seen_at DESC LIMIT ?", (*skip, limit))]

    # ---------- một món, nhiều nguồn (PLAN-258) ----------

    def fill_sources(self, main_id: int) -> list[tuple[Product, bool]]:
        """Các nguồn của món chính (món chính trước), kèm nguồn đó bán được 1 món lúc này không."""
        with self._read() as conn:
            main = _load_product(conn, main_id)
            if main is None:
                return []
            main = _with_promo(main, _promos(conn))
            margin, on = _fill_margin(conn, main), _supplier_on(conn)
            rows = [main, *_backups(conn, main_id)]
            return [(p, fill.covers(main.name, p.name) and fill.usable(_source(p, main_id), main.price, margin, 1, on))
                    for p in rows]

    def fill_margin(self, main_id: int) -> tuple[int, bool]:
        """(lãi tối thiểu khi lấy ở nguồn dự phòng, admin có đặt riêng không)."""
        with self._read() as conn:
            main = _load_product(conn, main_id)
            return (_fill_margin(conn, main), _margin_override(conn, main_id) is not None) if main else (0, False)

    def set_fill_margin(self, main_id: int, value: int | None) -> None:
        if value is None:
            self.delete_state(fill.MARGIN_KEY.format(main_id))
        else:
            self.set_state(fill.MARGIN_KEY.format(main_id), str(max(int(value), 0)))

    def link_fill(self, main_id: int, backup_id: int) -> str | None:
        """Gắn món `backup_id` làm nguồn dự phòng của `main_id`, ẩn nó khỏi shop. Trả lý do nếu không gắn được."""
        with self._tx() as conn:
            main, backup = _load_product(conn, main_id), _load_product(conn, backup_id)
            if main is None or backup is None or main_id == backup_id:
                return "Không tìm thấy món."
            if main.upstream_id is None or backup.upstream_id is None:
                return "Chỉ ghép được món lấy từ nguồn (FatCat, TunoShop, TP, MITA)."
            if main.fill_for is not None:
                return "Món chính đang là nguồn dự phòng của món khác."
            if backup.fill_for is not None:
                return "Món này đã là nguồn dự phòng của món khác."
            if _backups(conn, backup_id):
                return "Món này đang có nguồn dự phòng riêng, gỡ ra trước."
            if main.needs or backup.needs:
                return "Món cần email / số điện thoại khách không ghép nguồn được."
            if not fill.covers(main.name, backup.name):
                return f"Không ghép: món này {fill.warranty(backup.name)}, món chính {fill.warranty(main.name)}."
            conn.execute("UPDATE products SET fill_for = ?, active = 0 WHERE id = ?", (main_id, backup_id))
        return None

    def unlink_fill(self, backup_id: int) -> None:
        """Gỡ nguồn dự phòng. Món vẫn ẩn; admin tự mở bán riêng nếu muốn."""
        with self._tx() as conn:
            conn.execute("UPDATE products SET fill_for = NULL WHERE id = ?", (backup_id,))

    def fill_suggestions(self) -> list[tuple[Product, Product]]:
        """Cặp (món chính, món nên gắn làm dự phòng): khác nguồn, cùng tên hàng, cùng số lượng và thời hạn.
        Món chính là món đang bán (ưu tiên FatCat). Cặp admin đã bỏ qua không gợi ý lại. Cặp mà nguồn dự phòng không còn
        đủ lãi tối thiểu thì không hiện (bot sẽ không bao giờ dùng); giá đổi đủ lãi thì tự hiện lại."""
        with self._read() as conn:
            rows = [_product(r) for r in conn.execute(
                f"SELECT p.*, {STOCK_SQL} FROM products p WHERE p.upstream_id IS NOT NULL AND p.fill_for IS NULL "
                "AND p.upstream_available = 1 AND p.needs IS NULL ORDER BY p.id")]
            skipped = {k.removeprefix("fill_no:") for k in _state_prefix(conn, "fill_no:")}
            mains_with = _fill_mains(conn)
            margins = {p.id: _fill_margin(conn, p) for p in rows if p.active}
        ordered = sorted(rows, key=lambda p: (not p.active, p.supplier != FATCAT, p.id))
        taken: set[int] = set()
        pairs: list[tuple[Product, Product]] = []
        for main in ordered:
            if main.id in taken or not main.active:  # món chính phải là món đang bán
                continue
            for other in ordered:
                if (other.id in taken or other.id == main.id or other.supplier == main.supplier
                        or other.id in mains_with or f"{main.id}:{other.id}" in skipped
                        or other.cost is None or other.cost + margins[main.id] > main.price
                        or not fill.same_goods(main.name, other.name) or not fill.covers(main.name, other.name)):
                    continue
                pairs.append((main, other))
                taken.update({main.id, other.id})
        return pairs

    # ---------- món đang ẩn ----------

    def hidden_why(self) -> dict[int, str]:
        """{id món đang ẩn: lý do ngắn}."""
        with self._read() as conn:
            notes = _state_prefix(conn, hidden_key(""))
            rows = conn.execute("SELECT id, supplier, upstream_id, upstream_available, fill_for FROM products WHERE active = 0")
            return {r["id"]: _why_hidden(r, notes.get(hidden_key(r["id"]))) for r in rows.fetchall()}

    def hidden_notes(self) -> dict[int, str]:
        """{id món có ghi quyết định ẩn: lý do, rỗng = admin bấm ẩn}. Món chưa ai quyết thì không có."""
        with self._read() as conn:
            return {int(k.removeprefix(hidden_key(""))): v.partition("|")[2] for k, v in _state_prefix(conn, hidden_key("")).items()}

    def working_suppliers(self) -> dict[str, int | None]:
        """{nguồn đang bật và không vừa hỏng đơn liên tiếp: số dư ví, None = chưa đọc được}."""
        with self._read() as conn:
            codes = [c for c in {FATCAT, *_supplier_on(conn)} if not _failing(conn, c)]
            return {c: _upstream_funds(conn, c) for c in codes}

    def unopened(self, told: bool = False) -> list[Product]:
        """Món của nguồn đang ẩn mà bán được ngay (còn hàng, có lãi) và chưa ai quyết ẩn. told=False: món chưa báo admin.
        Nguồn vừa hỏng đơn liên tiếp thì chưa mời mở bán: khách mua sẽ kẹt đơn."""
        with self._read() as conn:
            rows = [_product(r) for r in conn.execute(
                f"SELECT p.*, {STOCK_SQL} FROM products p WHERE p.active = 0 AND p.fill_for IS NULL "
                "AND p.upstream_id IS NOT NULL AND p.upstream_available = 1 ORDER BY p.id")]
            decided, seen = _state_prefix(conn, hidden_key("")), _state_prefix(conn, UNOPENED_TOLD)
            failing = {code for code in {p.supplier for p in rows} if _failing(conn, code)}
        return [p for p in rows if p.supplier not in failing and p.stock > 0 and p.cost is not None and p.price > p.cost
                and hidden_key(p.id) not in decided and (told or f"{UNOPENED_TOLD}{p.id}" not in seen)]

    def skip_fill(self, main_id: int, backup_id: int) -> None:
        self.set_state(f"fill_no:{main_id}:{backup_id}", "1")

    def add_stock(self, product_id: int, lines: Iterable[str]) -> tuple[int, int, int]:
        """Trả (số món thêm được, số món trùng bỏ qua, tồn kho sau khi thêm).
        Món nguồn ngoài: đây là hàng dự trữ, ghi kèm giá vốn; tài khoản đã giao cho khách hay đang nằm ở món khác thì bỏ."""
        items = clean_lines(lines)
        now = utcnow()
        with self._tx() as conn:
            product = conn.execute("SELECT upstream_id, upstream_cost FROM products WHERE id = ?", (product_id,)).fetchone()
            if product is None:
                raise StoreError("product_not_found")
            reserve = product["upstream_id"] is not None
            added = 0
            for content in items:
                if reserve and conn.execute(
                        "SELECT 1 FROM order_items WHERE content = ? UNION ALL SELECT 1 FROM stock_items WHERE content = ? "
                        "LIMIT 1", (content, content)).fetchone():
                    continue
                cur = conn.execute(
                    "INSERT OR IGNORE INTO stock_items(product_id, content, added_at, cost) VALUES (?, ?, ?, ?)",
                    (product_id, content, now, product["upstream_cost"] if reserve else None),
                )
                added += cur.rowcount
            stock = _stock(conn, product_id)
        return added, len(items) - added, stock

    # ---------- hàng dự trữ của món nguồn ngoài (PLAN-267) ----------

    def reserve_info(self, product_id: int) -> tuple[int, str | None]:
        """(số món dự trữ còn, lúc nhập món cũ nhất)."""
        with self._read() as conn:
            row = conn.execute("SELECT COUNT(*), MIN(added_at) FROM stock_items WHERE product_id = ? AND status = 'available'",
                               (product_id,)).fetchone()
        return int(row[0]), row[1]

    def reserve_counts(self) -> dict[int, int]:
        """{product_id: số món dự trữ đang bán} cho mọi món, một truy vấn."""
        with self._read() as conn:
            return {int(pid): int(n) for pid, n in conn.execute(
                "SELECT product_id, COUNT(*) FROM stock_items WHERE status = 'available' GROUP BY product_id")}

    def from_stock(self, order_id: int) -> bool:
        with self._read() as conn:
            row = conn.execute("SELECT from_stock FROM orders WHERE id = ?", (order_id,)).fetchone()
        return bool(row and row[0])

    def reserve_items(self, ids: Iterable[int] | None = None) -> list[dict]:
        """Từng tài khoản dự trữ: đang bán (mặc định), hoặc đúng các `ids` ở mọi trạng thái."""
        wanted = None if ids is None else [int(i) for i in ids]
        where = "s.status = 'available'" if wanted is None else f"s.id IN ({','.join('?' * len(wanted))})"
        with self._read() as conn:
            return [dict(row) for row in conn.execute(
                f"SELECT s.id, s.product_id, s.content, s.status, s.order_id, s.added_at, p.name FROM stock_items s "
                f"JOIN products p ON p.id = s.product_id WHERE p.upstream_id IS NOT NULL AND {where} ORDER BY s.id",
                wanted or ())]

    def stop_reserve(self, ids: Iterable[int]) -> list[int]:
        """Admin ngừng bán từng tài khoản. Chỉ tài khoản chưa giao; trả id vừa ngừng."""
        with self._tx() as conn:
            return [i for i in ids if conn.execute(
                "UPDATE stock_items SET status = 'removed' WHERE id = ? AND status = 'available'", (int(i),)).rowcount]

    def drop_reserve(self, product_id: int) -> int:
        """Admin gỡ hết hàng dự trữ còn lại (hàng chết). Giữ dòng trong DB để nhập lại file cũ không sống lại."""
        with self._tx() as conn:
            return conn.execute("UPDATE stock_items SET status = 'removed' WHERE product_id = ? AND status = 'available'",
                                (product_id,)).rowcount

    def serve_waiting(self, vet: frozenset[int] = frozenset(), checked: Iterable[int] = ()) -> list[Order]:
        """Đơn khách đã trả đang chờ nạp ví (chắc chắn chưa mua ở nguồn) mà có đủ hàng dự trữ: giao luôn, cũ trước.
        `vet`, `checked`: như `buy`; ném check_reserve thì chưa giao đơn nào."""
        checked = frozenset(checked)
        with self._read() as conn:
            if not _reserves(conn) or not conn.execute(
                    "SELECT 1 FROM orders WHERE status = 'pending' AND waiting_funds = 1 LIMIT 1").fetchone():
                return []
        served = []
        with self._tx() as conn:
            for row in conn.execute("SELECT * FROM orders WHERE status = 'pending' AND waiting_funds = 1 "
                                    "ORDER BY id").fetchall():
                current = _load_product(conn, row["product_id"])
                main = _load_product(conn, current.fill_for or current.id)
                cost = _take_reserve(conn, main, row["quantity"], row["id"], vet, checked)
                if cost is None:
                    continue
                conn.execute(
                    """UPDATE orders SET status = 'done', product_id = ?, unit_cost = ?, from_stock = 1, waiting_funds = 0,
                              upstream_request_id = NULL, upstream_state = NULL, upstream_call = NULL, note = NULL,
                              updated_at = ? WHERE id = ?""", (main.id, cost, utcnow(), row["id"]))
                served.append(_load_order(conn, row["id"]))
        return served

    # ---------- orders ----------

    def buy(self, user_id: int, product_id: int, quantity: int, client_ref: str | None = None, *,
            discount_bps: int = 0, source: str = "bot", api_key_id: int | None = None,
            locked_unit_price: int | None = None, shown_unit_price: int | None = None,
            coupon: str | None = None, vet: frozenset[int] = frozenset(),
            checked: Iterable[int] = (), extra: int = 0) -> Order:
        """Trừ tiền + lấy hàng trong cùng một giao dịch. client_ref trùng thì trả lại đơn cũ, không mua lần hai.
        locked_unit_price: giá đã báo trên QR, bán đúng giá đó dù giá đã tăng (mã giảm giá đã xét lúc tạo QR).
        shown_unit_price: giá trên màn xác nhận; giá thật cao hơn thì ném price_changed, chưa trừ gì.
        vet: các món phải kiểm tra acc trước khi giao; sắp giao acc dự trữ chưa có trong `checked` thì ném check_reserve
        kèm số các acc đó, chưa trừ gì (PLAN-275).
        extra: số đã cộng vào QR của đơn lẻ (PLAN-289); nằm trong `total`, không nằm trong `unit_price`."""
        checked = frozenset(checked)
        if quantity < 1:
            raise StoreError("bad_quantity")
        with self._tx() as conn:
            if client_ref:
                row = conn.execute(
                    "SELECT id FROM orders WHERE user_id = ? AND client_ref = ?", (user_id, client_ref)
                ).fetchone()
                if row:
                    return _load_order(conn, row["id"], replayed=True)
            raw = _load_product(conn, product_id)
            if raw is None:
                raise StoreError("product_not_found")
            raw = _with_promo(raw, _promos(conn))  # nguồn dự phòng cũng phải còn lãi so với giá khuyến mãi
            product = _shown(conn, raw)  # món chính có nguồn dự phòng: còn bán nếu một nguồn còn
            if not product.on_sale or product.fill_for is not None:
                raise StoreError("product_inactive")
            if (product.contact_only or product.needs) and source != "bot":
                raise StoreError("contact_only")
            given = None
            if product.needs:
                row = conn.execute("SELECT value FROM state WHERE key = ?",
                                   (customer_input.key(user_id, product_id),)).fetchone()
                given = customer_input.clean(product.needs, row["value"]) if row else None
                if given is None:
                    raise StoreError("need_input")
            if api_key_id is not None and conn.execute(
                "SELECT 1 FROM api_key_blocks WHERE key_id = ? AND product_id = ?", (api_key_id, product_id)
            ).fetchone():
                raise StoreError("product_blocked")
            # PLAN-258: hàng lấy ở nguồn rẻ nhất còn bán được (`src`); khách vẫn trả giá của món chính.
            # PLAN-267: đủ hàng dự trữ thì giao từ đó, không gọi nguồn và không đụng ví nguồn.
            level = None
            if coupon and not locked_unit_price:
                level = _coupon_level(conn, coupon, user_id, product_id, own_qr=True)
            elif coupon and not _coupon_kept(conn, coupon, user_id):
                coupon = locked_unit_price = None  # QR đã huỷ / quá hạn rồi mới trả, lượt mã không còn: bán giá thường
            own = _own_price(conn, user_id, product_id) if source == "bot" else None
            cap = _promised(conn, product, quantity, own, coupon, level, locked_unit_price)
            # đã kiểm acc cho đơn này thì không tung đồng xu lại, để tỉ lệ trộn hai nơi vẫn 50/50
            src, from_stock, basis = _source_for(conn, raw, quantity, toss=not checked, cap=cap)
            if src is None:  # không nguồn nào một mình đủ số này: báo số nhiều nhất một nguồn còn giao được
                raise StoreError("out_of_stock", available=max(_most_one_source(conn, raw), product.reserve))
            if src.stock < quantity and not product.contact_only:
                raise StoreError("out_of_stock", available=max(src.stock, product.reserve))
            upstream = src.upstream_id is not None and not from_stock
            if upstream and not src.available:  # nguồn tắt / ngừng bán, chỉ còn hàng dự trữ mà không đủ số này
                raise StoreError("out_of_stock", available=product.reserve)
            if upstream and src.supplier == FATCAT and vendor_hold(conn):
                raise StoreError("vendor_reserved")
            funds = _upstream_funds(conn, src.supplier) if upstream and src.cost else None
            # Ví FatCat không đủ nhập: vẫn bán, nhưng giữ đơn chờ admin nạp ví — không gọi FatCat để khỏi bị 402
            # rồi hoàn tiền bắt khách mua lại (sự cố 04/11 đơn #2 #3).
            waiting = funds is not None and funds < src.cost * quantity
            held = src.cost * quantity if funds is not None and not waiting else 0
            if src.max_quantity and quantity > src.max_quantity:
                raise StoreError("bad_quantity", max=src.max_quantity)
            # đọc mức CTV ngay trong giao dịch: màn cũ hay QR cũ cũng ra đúng mức hiện tại
            ctv = _ctv_bps(conn, user_id) if source == "bot" else 0
            unit, full, floor = _sale_unit(product, basis, from_stock, quantity, discount_bps, ctv, level, own)
            if locked_unit_price:
                unit = max(min(unit, locked_unit_price), floor)  # giá giảm sau khi tạo QR thì khách được giá mới
            if shown_unit_price is not None and unit > shown_unit_price:
                raise StoreError("price_changed")
            coupon_off = (full - unit) * quantity if coupon else 0
            total = unit * quantity + extra
            balance = _balance(conn, user_id)
            if balance < total:
                raise StoreError("insufficient_balance", need=total, balance=balance)
            now = utcnow()
            # request_id ngẫu nhiên: DB có bị làm lại thì id đơn lặp lại cũng không đụng đơn cũ bên FatCat.
            request_id = f"aps-{secrets.token_hex(8)}" if upstream else None
            order_id = int(conn.execute(
                """INSERT INTO orders(user_id, product_id, product_name, quantity, unit_price, total, source,
                                      api_key_id, client_ref, created_at, status, upstream_request_id, updated_at,
                                      unit_cost, waiting_funds, funds_held, ctv_bps, from_stock, coupon, coupon_off, code,
                                      customer_input)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (user_id, src.id, product.name, quantity, unit, total, source, api_key_id, client_ref, now,
                 "shop" if product.contact_only else "pending" if upstream else "done", request_id, now, src.cost, int(waiting), held, ctv,
                 int(from_stock), coupon if coupon_off > 0 else None, coupon_off, _new_order_code(conn), given),
            ).lastrowid)
            if given is not None:  # mỗi lần nhập dùng cho một đơn: lần sau mua hộ người khác không dính email cũ
                conn.execute("DELETE FROM state WHERE key = ?", (customer_input.key(user_id, product_id),))
            if from_stock:
                _take_reserve(conn, raw, quantity, order_id, vet, checked)
            elif not upstream and not product.contact_only:
                item_ids = [row["id"] for row in conn.execute(
                    "SELECT id FROM stock_items WHERE product_id = ? AND status = 'available' ORDER BY id LIMIT ?",
                    (product_id, quantity),
                )]
                conn.executemany(
                    "UPDATE stock_items SET status = 'sold', order_id = ?, sold_at = ? WHERE id = ? AND status = 'available'",
                    [(order_id, now, item_id) for item_id in item_ids],
                )
                conn.execute(
                    "INSERT INTO order_items(order_id, content) SELECT ?, content FROM stock_items WHERE order_id = ? ORDER BY id",
                    (order_id, order_id),
                )
            _move_money(conn, user_id, -total, "order", f"order:{order_id}", product.name)
            if held:
                # Giữ chỗ trong ví FatCat để hai đơn cùng lúc không vượt số dư; khi có giá thật thì chỉnh lại.
                conn.execute("UPDATE state SET value = ? WHERE key = ?",
                             (str(funds - held), funds_key(src.supplier)))
            return _load_order(conn, order_id)

    # ---------- đơn shop làm trực tiếp (PLAN-226) ----------

    def shop_orders(self) -> list[Order]:
        """Đơn shop còn việc (cũ trước): đã trả chờ làm, nhận làm chưa trả, làm xong chờ khách trả."""
        with self._read() as conn:
            marks = ",".join("?" * len(SHOP_OPEN_STATUSES))
            return [_order(row) for row in conn.execute(
                f"SELECT o.*, {LISTING_SQL} FROM orders o WHERE o.status IN ({marks}) ORDER BY o.id", SHOP_OPEN_STATUSES)]

    def open_unpaid_order(self, user_id: int, product_id: int) -> Order:
        """PLAN-264: mở đơn món «làm trước trả sau». Không trừ ví. Khách đang có đơn chưa trả của món này thì trả lại
        đơn đó (bấm hai lần không ra hai đơn)."""
        with self._tx() as conn:
            product = _load_product(conn, product_id)
            if product is None:
                raise StoreError("product_not_found")
            if not product.on_sale or not product.contact_only or not product.pay_later:
                raise StoreError("product_inactive")
            row = conn.execute(
                "SELECT id FROM orders WHERE user_id = ? AND product_id = ? AND status IN (?, ?) ORDER BY id LIMIT 1",
                (user_id, product_id, UNPAID, MADE)).fetchone()
            if row:
                return _load_order(conn, row["id"], replayed=True)
            user = conn.execute("SELECT ctv_bps FROM users WHERE user_id = ?", (user_id,)).fetchone()
            ctv = user["ctv_bps"] if user else 0
            unit = ctv_price(_with_promo(product, _promos(conn)), ctv)
            own = _own_price(conn, user_id, product_id)
            if own is not None:
                unit = min(unit, max(own, product.shop_cost or 0))
            now = utcnow()
            order_id = int(conn.execute(
                """INSERT INTO orders(user_id, product_id, product_name, quantity, unit_price, total, source,
                                      created_at, status, updated_at, ctv_bps, code)
                   VALUES (?, ?, ?, 1, ?, ?, 'bot', ?, ?, ?, ?, ?)""",
                (user_id, product_id, product.name, unit, unit, now, UNPAID, now, ctv, _new_order_code(conn))).lastrowid)
            return _load_order(conn, order_id)

    def close_shop_order(self, order_id: int, done: bool, by: str) -> tuple[Order | None, bool]:
        """Admin chốt việc làm đơn, mỗi đơn một lần. Đơn đã trả (shop): làm xong → done, huỷ → hoàn đủ vào số dư.
        Đơn trả sau (unpaid): làm xong → made (chờ khách trả), huỷ → failed, không có tiền nào để hoàn.
        Làm xong thì ghi giá gốc vào khoản chi, kể cả khi khách chưa trả: tiền vốn đã bỏ ra."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row is None:
                return None, False
            if row["status"] not in ("shop", UNPAID):
                return _load_order(conn, order_id), False
            paid = row["status"] == "shop"
            if done:
                if paid:  # ghi một dòng hàng để thống kê và 🧾 Đơn hàng đọc như đơn đã giao
                    _mark_shop_delivered(conn, row)
                cost = conn.execute("SELECT shop_cost FROM products WHERE id = ?", (row["product_id"],)).fetchone()[0]
                if cost:
                    conn.execute(
                        "INSERT INTO expenses(amount, note, order_id, created_by, created_at) VALUES (?, ?, ?, ?, ?)",
                        (cost * row["quantity"], f"giá gốc đơn {row['code'] or order_id} {row['product_name']}"[:200], order_id, by, utcnow()))
            elif paid:
                _move_money(conn, row["user_id"], row["total"], "refund", f"order:{order_id}", SHOP_REFUND_NOTE)
            status = ("done" if paid else MADE) if done else "failed"
            conn.execute("UPDATE orders SET status = ?, refunded = ?, note = ?, updated_at = ? WHERE id = ?",
                         (status, row["total"] if paid and not done else 0,
                          None if done else SHOP_REFUND_NOTE, utcnow(), order_id))
            return _load_order(conn, order_id), True

    def pay_shop_debt(self, order_id: int, user_id: int) -> tuple[Order | None, bool]:
        """Khách trả đơn trả sau bằng ví, mỗi đơn một lần. Trả khi shop chưa làm xong → «shop» (đã trả, chờ làm);
        trả khi đã làm xong → done. Ví thiếu thì StoreError insufficient_balance, không trừ gì."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ? AND user_id = ?", (order_id, user_id)).fetchone()
            if row is None:
                return None, False
            if row["status"] not in (UNPAID, MADE):
                return _load_order(conn, order_id), False
            _move_money(conn, user_id, -row["total"], "order", f"order:{order_id}", row["product_name"])
            if row["status"] == MADE:
                _mark_shop_delivered(conn, row)
            conn.execute("UPDATE orders SET status = ?, updated_at = ? WHERE id = ?",
                         ("done" if row["status"] == MADE else "shop", utcnow(), order_id))
            return _load_order(conn, order_id), True

    def close_shop_debt(self, order_id: int, paid: bool, by: str) -> tuple[Order | None, bool]:
        """Admin chốt đơn đã làm xong mà chưa thu qua bot, mỗi đơn một lần. paid: khách đã trả ngoài bot → done (tính
        doanh thu, không đụng ví). Không: xoá nợ → failed; khoản giá gốc đã ghi giữ nguyên, thành lỗ."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row is None:
                return None, False
            if row["status"] != MADE:
                return _load_order(conn, order_id), False
            if paid:
                _mark_shop_delivered(conn, row)
            conn.execute("UPDATE orders SET status = ?, note = ?, updated_at = ? WHERE id = ?",
                         ("done" if paid else "failed", f"{PAID_OUTSIDE_NOTE if paid else WRITE_OFF_NOTE} ({by})"[:200],
                          utcnow(), order_id))
            return _load_order(conn, order_id), True

    # ---------- đơn lấy từ FatCat ----------

    def upstream_job(self, order_id: int) -> tuple[int, int, str] | None:
        """(id sản phẩm FatCat, số lượng, request_id) của đơn đang chờ; None nếu đơn đã xong / đang chờ ví."""
        with self._read() as conn:
            row = conn.execute(
                """SELECT p.upstream_id, o.quantity, o.upstream_request_id FROM orders o
                   JOIN products p ON p.id = o.product_id
                   WHERE o.id = ? AND o.status = 'pending' AND o.waiting_funds = 0""",
                (order_id,),
            ).fetchone()
        return (row[0], row[1], row[2]) if row else None

    def note_upstream_order(self, order_id: int, upstream_order_id: str | None) -> None:
        """Ghi mã đơn FatCat khi nguồn đã cấp mã nhưng hàng chưa về đủ. Không đổi trạng thái, không ghi account."""
        if not isinstance(upstream_order_id, str) or not upstream_order_id.strip():
            return
        code = upstream_order_id.strip()
        with self._tx() as conn:
            conn.execute(
                """UPDATE orders SET upstream_order_id = ?, updated_at = ?
                   WHERE id = ? AND status = 'pending'
                     AND (upstream_order_id IS NULL OR upstream_order_id = ?)""",
                (code, utcnow(), order_id, code),
            )

    def pending_upstream_orders(self, older_than_sec: int) -> list[int]:
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=older_than_sec)).isoformat(timespec="seconds")
        with self._read() as conn:
            return [row["id"] for row in conn.execute(
                """SELECT id FROM orders WHERE status = 'pending' AND waiting_funds = 0 AND upstream_state IS NULL
                   AND created_at <= ? ORDER BY id""",
                (cutoff,),
            )]

    def cleanup_state(self, now: float, keep_sec: int = 24 * 3600) -> int:
        """Dọn khoá state hết tác dụng (vòng nền gọi mỗi giờ). Trả số dòng đã xoá. Không đụng src:/menu_sent:/icon:/markup.
        - stuck_alerted:<đơn>, slow_told:<đơn> khi đơn hết chờ · topup_msg:<mã> khi mã nạp đã xong
        - announced:<món> / callme:<khách> / ask:<món>:<khách> (giá trị bắt đầu bằng thời điểm) cũ hơn keep_sec
        - await:<khách> (đang chờ gõ chữ) của khách không hoạt động quá keep_sec"""
        cutoff_iso = datetime.fromtimestamp(now - keep_sec, timezone.utc).isoformat(timespec="seconds")
        with self._tx() as conn:
            deleted = 0
            for sql, args in (
                ("""DELETE FROM state WHERE key >= 'stuck_alerted:' AND key < 'stuck_alerted;'
                    AND CAST(substr(key, 15) AS INTEGER) NOT IN (SELECT id FROM orders WHERE status = 'pending')""", ()),
                ("""DELETE FROM state WHERE key >= 'slow_told:' AND key < 'slow_told;'
                    AND CAST(substr(key, 11) AS INTEGER) NOT IN (SELECT id FROM orders WHERE status = 'pending')""", ()),
                ("""DELETE FROM state WHERE key >= 'topup_msg:' AND key < 'topup_msg;'
                    AND CAST(substr(key, 11) AS INTEGER) NOT IN (SELECT id FROM topups WHERE status = 'pending')""", ()),
                ("""DELETE FROM state WHERE ((key >= 'announced:' AND key < 'announced;')
                                            OR (key >= 'callme:' AND key < 'callme;')
                                            OR (key >= 'ask:' AND key < 'ask;'))
                    AND CAST(value AS REAL) < ?""", (now - keep_sec,)),
                ("""DELETE FROM state WHERE key >= 'await:' AND key < 'await;'
                    AND CAST(substr(key, 7) AS INTEGER) IN (SELECT user_id FROM users WHERE last_seen_at < ?)""",
                 (cutoff_iso,)),
            ):
                deleted += conn.execute(sql, args).rowcount
            return deleted

    def has_order_ref(self, user_id: int, client_ref: str) -> bool:
        with self._read() as conn:
            return conn.execute("SELECT 1 FROM orders WHERE user_id = ? AND client_ref = ?",
                                (user_id, client_ref)).fetchone() is not None

    def waiting_summary(self, supplier: str = FATCAT) -> tuple[int, int]:
        """(số đơn chờ ví của một nguồn, tổng vốn cần nạp) — một truy vấn, không tải cả đơn (vòng nền gọi mỗi 10 giây)."""
        with self._read() as conn:
            row = conn.execute(
                f"""SELECT COUNT(*), SUM(COALESCE(o.unit_cost, 0) * o.quantity) FROM orders o
                   WHERE o.status = 'pending' AND o.waiting_funds = 1 AND {ORDER_SUPPLIER_SQL} = ?""", (supplier,)
            ).fetchone()
        return int(row[0] or 0), int(row[1] or 0)

    # ---------- nguồn không có mã chống mua trùng (PLAN-230) ----------

    def order_supplier(self, order_id: int) -> str:
        with self._read() as conn:
            row = conn.execute(f"SELECT {ORDER_SUPPLIER_SQL} FROM orders o WHERE o.id = ?", (order_id,)).fetchone()
        return (row[0] if row else None) or FATCAT

    def claim_purchase(self, order_id: int) -> PurchaseJob | None:
        """Giữ quyền gửi lệnh mua cho đơn (bot và API là hai tiến trình). Chỉ một bên nhận được, chỉ khi đơn chưa từng
        gửi, và mỗi nguồn một lệnh tại một thời điểm để đối chiếu ví trước / sau không lẫn đơn khác."""
        with self._tx() as conn:
            row = conn.execute(
                """SELECT o.quantity, COALESCE(o.unit_cost, 0) AS cost, p.upstream_ref, p.supplier, p.needs,
                          o.customer_input FROM orders o
                   JOIN products p ON p.id = o.product_id
                   WHERE o.id = ? AND o.status = 'pending' AND o.waiting_funds = 0 AND o.upstream_state IS NULL""",
                (order_id,)).fetchone()
            if row is None or not row["upstream_ref"]:
                return None
            if conn.execute(f"SELECT 1 FROM orders o WHERE o.status = 'pending' AND o.upstream_state = 'calling' "
                            f"AND {ORDER_SUPPLIER_SQL} = ?", (row["supplier"],)).fetchone():
                return None
            conn.execute("UPDATE orders SET upstream_state = 'calling', upstream_call = ?, updated_at = ? WHERE id = ?",
                         (json.dumps({"at": utcnow()}), utcnow(), order_id))
        return PurchaseJob(row["upstream_ref"], int(row["quantity"]), int(row["cost"]), row["needs"], row["customer_input"])

    def release_purchase(self, order_id: int) -> None:
        """Chắc chắn chưa mua (chưa gửi lệnh, hoặc nguồn từ chối và ví không đổi): trả đơn về hàng chờ."""
        with self._tx() as conn:
            conn.execute("UPDATE orders SET upstream_state = NULL, upstream_call = NULL, updated_at = ? "
                         "WHERE id = ? AND status = 'pending' AND upstream_state = 'calling'", (utcnow(), order_id))

    def note_purchase(self, order_id: int, **info) -> None:
        """Ghi thêm dữ kiện của lượt mua (ví trước / sau, phản hồi gốc). Ghi trước khi xử lý để bot chết giữa chừng
        admin vẫn lấy lại được hàng."""
        with self._tx() as conn:
            row = conn.execute("SELECT upstream_call FROM orders WHERE id = ? AND status = 'pending'",
                               (order_id,)).fetchone()
            if row is not None:
                conn.execute("UPDATE orders SET upstream_call = ? WHERE id = ?",
                             (json.dumps({**json.loads(row[0] or "{}"), **info}, ensure_ascii=False), order_id))

    def mark_unclear(self, order_id: int, message: str) -> None:
        """Đã gửi lệnh mà không chắc kết quả: dừng hẳn, không tự mua lại, chờ admin."""
        self.note_purchase(order_id, message=message[:200])
        with self._tx() as conn:
            conn.execute("UPDATE orders SET upstream_state = 'unclear', updated_at = ? "
                         "WHERE id = ? AND status = 'pending' AND upstream_state IN ('calling', 'working')", (utcnow(), order_id))

    def mark_working(self, order_id: int, upstream_order_id: str, charged: int | None) -> None:
        """Nguồn đã nhận đơn, trừ tiền và đang làm tay: giữ mã đơn để bot tự hỏi lại (PLAN-284). Phần ví đang giữ chỗ
        bỏ luôn vì tiền đã trừ thật."""
        self.note_purchase(order_id, charged=charged, accepted_at=utcnow())
        with self._tx() as conn:
            conn.execute("UPDATE orders SET upstream_state = 'working', upstream_order_id = ?, funds_held = 0, updated_at = ? "
                         "WHERE id = ? AND status = 'pending' AND upstream_state = 'calling'",
                         (upstream_order_id, utcnow(), order_id))

    def working_orders(self) -> list[int]:
        """Đơn nguồn đang làm tay, kể cả đơn đã báo admin là chưa rõ mà nguồn có cấp mã (nguồn xong muộn vẫn tự giao)."""
        with self._read() as conn:
            return [r["id"] for r in conn.execute(
                "SELECT id FROM orders WHERE status = 'pending' AND upstream_order_id IS NOT NULL "
                "AND upstream_state IN ('working', 'unclear') ORDER BY id")]

    def is_working(self, order_id: int) -> bool:
        with self._read() as conn:
            return conn.execute("SELECT 1 FROM orders WHERE id = ? AND status = 'pending' AND upstream_state = 'working'",
                                (order_id,)).fetchone() is not None

    def stale_purchases(self, older_than_sec: int) -> list[int]:
        """Đơn kẹt ở bước gửi lệnh (bot bị tắt giữa chừng): không biết nguồn đã nhận chưa → coi là chưa rõ."""
        cutoff = datetime.now(timezone.utc) - timedelta(seconds=older_than_sec)
        with self._read() as conn:
            rows = conn.execute("SELECT id, upstream_call FROM orders WHERE status = 'pending' "
                                "AND upstream_state = 'calling'").fetchall()
        stale = [r["id"] for r in rows if datetime.fromisoformat(json.loads(r["upstream_call"])["at"]) < cutoff]
        for order_id in stale:
            self.mark_unclear(order_id, "bot dừng khi đang gửi lệnh mua")
        return stale

    def unclear_call(self, order_id: int) -> dict | None:
        """Dữ kiện lượt mua của đơn đang chưa rõ kết quả; None nếu đơn không (còn) ở trạng thái đó."""
        with self._read() as conn:
            row = conn.execute("SELECT upstream_call FROM orders WHERE id = ? AND status = 'pending' "
                               "AND upstream_state = 'unclear'", (order_id,)).fetchone()
        return json.loads(row[0] or "{}") if row else None

    def purchase_call(self, order_id: int) -> dict:
        with self._read() as conn:
            row = conn.execute("SELECT upstream_call FROM orders WHERE id = ?", (order_id,)).fetchone()
        return json.loads(row[0] or "{}") if row else {}

    def unclear_orders(self) -> list[int]:
        with self._read() as conn:
            return [r["id"] for r in conn.execute(
                "SELECT id FROM orders WHERE status = 'pending' AND upstream_state = 'unclear' ORDER BY id")]

    def retry_unclear(self, order_id: int) -> bool:
        """Admin xác nhận mua lại: cho phép gửi lệnh thêm đúng một lần."""
        with self._tx() as conn:
            return conn.execute("UPDATE orders SET upstream_state = NULL, upstream_call = NULL, updated_at = ? "
                                "WHERE id = ? AND status = 'pending' AND upstream_state = 'unclear'",
                                (utcnow(), order_id)).rowcount == 1

    def hide_supplier(self, supplier: str) -> None:
        """Tắt nguồn: món của nguồn đó thôi bán ngay; giữ lại lựa chọn mở / ẩn và giá riêng cho lần bật sau."""
        with self._tx() as conn:
            conn.execute("UPDATE products SET upstream_available = 0, upstream_stock = 0 WHERE supplier = ? "
                         "AND upstream_id IS NOT NULL", (supplier,))

    def supplier_pending(self, supplier: str) -> int:
        with self._read() as conn:
            return int(conn.execute(f"SELECT COUNT(*) FROM orders o WHERE o.status = 'pending' AND {ORDER_SUPPLIER_SQL} = ?",
                                    (supplier,)).fetchone()[0])

    def supplier_cost(self, supplier: str) -> int:
        """Vốn đã dùng cho mọi đơn đã giao của một nguồn."""
        with self._read() as conn:
            return int(conn.execute(
                f"""SELECT SUM(COALESCE(o.unit_cost, 0) * {_SOLD_SQL}) FROM orders o
                    WHERE o.status IN ('done', 'partial') AND {WALLET_SQL} AND {ORDER_SUPPLIER_SQL} = ?""", (supplier,)).fetchone()[0] or 0)

    def waiting_orders(self) -> list[Order]:
        """Đơn khách đã trả, đang chờ admin nạp ví FatCat (cũ trước)."""
        with self._read() as conn:
            ids = [r["id"] for r in conn.execute(
                "SELECT id FROM orders WHERE status = 'pending' AND waiting_funds = 1 ORDER BY id")]
            return [_load_order(conn, order_id) for order_id in ids]

    def release_waiting(self, supplier: str = FATCAT) -> list[int]:
        """Ví nguồn đủ lại: mở các đơn chờ (cũ trước) vừa đủ số dư, giữ chỗ ví cho từng đơn. Trả id đơn được mở."""
        released = []
        if not self.waiting_summary(supplier)[0]:
            return released  # không giữ khoá ghi mỗi 10 giây khi chẳng có đơn chờ
        with self._tx() as conn:
            if supplier == FATCAT and vendor_hold(conn):
                return []
            funds = _upstream_funds(conn, supplier)
            if funds is None:
                return []
            for row in conn.execute(
                f"""SELECT o.id, o.quantity, COALESCE(o.unit_cost, 0) AS cost FROM orders o
                   WHERE o.status = 'pending' AND o.waiting_funds = 1 AND {ORDER_SUPPLIER_SQL} = ? ORDER BY o.id""",
                (supplier,),
            ).fetchall():
                need = row["cost"] * row["quantity"]
                if need > funds:
                    break  # giữ thứ tự: đơn trước chưa đủ thì đơn sau cũng chờ
                funds -= need
                conn.execute(
                    "UPDATE orders SET waiting_funds = 0, funds_held = ?, updated_at = ? WHERE id = ?",
                    (need, utcnow(), row["id"]),
                )
                released.append(row["id"])
            if released:
                conn.execute("UPDATE state SET value = ? WHERE key = ?", (str(funds), funds_key(supplier)))
        return released

    def wait_for_funds(self, order_id: int, request_id: str | None = None) -> tuple[Order, bool]:
        """FatCat báo 402 (ví shop thiếu, FatCat KHÔNG trừ tiền): giữ đơn chờ ví thay vì hoàn tiền.
        Đổi request_id mới vì id cũ đã bị từ chối. Trả (đơn, vừa chuyển sang chờ không).
        `request_id`: mã của lượt gọi vừa bị từ chối, xem `_same_call`. Phần giữ chỗ bỏ luôn, sổ nhớ ví để nguyên (thấp)
        tới lần đọc số dư thật kế tiếp."""
        with self._tx() as conn:
            cur = conn.execute(
                """UPDATE orders SET waiting_funds = 1, funds_held = 0, upstream_request_id = ?, updated_at = ?,
                          upstream_state = NULL, upstream_call = NULL
                   WHERE id = ? AND status = 'pending' AND waiting_funds = 0 AND (? IS NULL OR upstream_request_id = ?)""",
                (f"aps-{secrets.token_hex(8)}", utcnow(), order_id, request_id, request_id),
            )
            return _load_order(conn, order_id), cur.rowcount == 1

    def expire_waiting(self, older_than_sec: int) -> list[Order]:
        """Đơn chờ ví quá lâu (admin chưa nạp): tự hoàn đủ vào số dư khách. Trả các đơn vừa hoàn."""
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=older_than_sec)).isoformat(timespec="seconds")
        with self._read() as conn:
            rows = conn.execute(
                "SELECT id, user_id FROM orders WHERE status = 'pending' AND waiting_funds = 1 AND created_at < ?",
                (cutoff,),
            ).fetchall()
        done = []
        for row in rows:
            order = self.cancel_waiting(row["id"], row["user_id"], note=AUTO_REFUND_NOTE)
            if order is not None:
                done.append(order)
        return done

    def cancel_waiting(self, order_id: int, user_id: int, note: str = "khách huỷ khi chờ nhập hàng") -> Order | None:
        """Huỷ đơn đang chờ ví (khách bấm huỷ / quá hạn), hoàn đủ vào số dư. Đơn đã được mở lấy hàng thì không huỷ."""
        with self._tx() as conn:
            row = conn.execute(
                "SELECT * FROM orders WHERE id = ? AND user_id = ? AND status = 'pending' AND waiting_funds = 1",
                (order_id, user_id),
            ).fetchone()
            if row is None:
                return None
            _move_money(conn, user_id, row["total"], "refund", f"order:{order_id}", note)
            conn.execute(
                """UPDATE orders SET status = 'failed', refunded = ?, waiting_funds = 0, note = ?, updated_at = ?
                   WHERE id = ?""",
                (row["total"], note, utcnow(), order_id),
            )
            return _load_order(conn, order_id)

    def complete_upstream(self, order_id: int, items: list[str], upstream_order_id: str | None,
                          charged: int | None = None, upstream_refunded: int | None = None) -> tuple[Order, bool]:
        """Ghi hàng FatCat giao. Thiếu món nào hoàn tiền món đó cho khách. Chỉ chạy một lần mỗi đơn.

        `charged` là tổng FatCat đã trừ (trường price, tính cho cả đơn). Giao đủ thì giá vốn = price / số món.
        Giao thiếu thì chỉ ghi khi có số FatCat hoàn (`upstream_refunded`): vốn = (price − hoàn) / số món đã giao.
        Không chia hết, hoặc giao thiếu mà không có số hoàn: giữ giá vốn ước tính, không làm tròn mất đồng."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row["status"] != "pending":
                return _load_order(conn, order_id), False
            items = items[: row["quantity"]]
            conn.executemany("INSERT INTO order_items(order_id, content) VALUES (?, ?)",
                             [(order_id, item) for item in items])
            missing = row["quantity"] - len(items)
            refund = missing * row["unit_price"] if items else row["total"]  # không giao món nào: hoàn cả số cộng đơn lẻ
            status = "done" if not missing else ("partial" if items else "failed")
            unit_cost = row["unit_cost"]
            held = int(row["funds_held"] or 0)
            net = _net_charge(charged, upstream_refunded, missing, len(items))
            if net is not None:
                unit_cost = net // len(items)
                if held:
                    # Cache đang giữ giá catalog. Chênh với số FatCat thực trừ thì trả hoặc giữ thêm ngay,
                    # không đợi lần đọc số dư sau (lần đó có thể lỗi mạng).
                    _shift_upstream_cache(conn, held - net, _product_supplier(conn, row["product_id"]))
                    held = 0
            elif charged is not None and items:
                logger.warning(
                    "[Store] đơn %s giữ vốn ước tính %s: price=%s hoàn=%s giao=%s thiếu=%s",
                    order_id, row["unit_cost"], charged, upstream_refunded, len(items), missing,
                )
            if refund:
                _move_money(conn, row["user_id"], refund, "refund", f"order:{order_id}", f"thiếu {missing} món")
            conn.execute(
                """UPDATE orders SET status = ?, refunded = ?, upstream_order_id = ?, unit_cost = ?,
                          funds_held = ?, updated_at = ?, upstream_state = NULL, upstream_call = NULL WHERE id = ?""",
                (status, refund, upstream_order_id, unit_cost, held, utcnow(), order_id),
            )
            conn.execute(
                "UPDATE products SET upstream_stock = MAX(COALESCE(upstream_stock, 0) - ?, 0) WHERE id = ?",
                (len(items), row["product_id"]),
            )
            return _load_order(conn, order_id), True

    def switch_source(self, order_id: int, note: str, funded_only: bool = False, request_id: str | None = None) -> bool:
        """PLAN-258: nguồn vừa từ chối chắc chắn (không trừ tiền bên đó). Còn nguồn khác của cùng món thì chuyển đơn
        sang đó (khách giữ giá cũ, không hoàn tiền) và trả True; hết nguồn thì False để hoàn như cũ.
        Không bao giờ gọi khi chưa chắc nguồn cũ đã không lấy tiền.
        `funded_only`: đơn đang chờ nạp ví — chỉ chuyển khi nguồn mới đủ ví ngay; nguồn cũ không bị loại vĩnh viễn.
        `request_id`: mã của lượt gọi vừa bị từ chối, xem `_same_call`."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row is None or row["status"] != "pending" or row["upstream_state"] not in (None, "calling"):
                return False
            if not _same_call(row, request_id) or (funded_only and not row["waiting_funds"]):
                return False
            current = _load_product(conn, row["product_id"])
            main = _load_product(conn, current.fill_for or current.id) if current else None
            if main is None or main.id not in _fill_mains(conn):
                return False
            main = _with_promo(main, _promos(conn))
            before = set(json.loads(row["fill_tried"] or "[]"))
            tried = before if funded_only else before | {current.id}
            # PLAN-282: khách trả giá riêng / giá mã thấp hơn vốn của nguồn kia thì không chuyển sang đó (bán lỗ).
            dear = _dearer(conn, main, row["unit_price"])
            src = _pick_source(conn, main, row["quantity"], before | {current.id} | dear)
            if src is None:
                return False
            if funded_only and not _funded(conn, src, row["quantity"]):
                return False
            held = int(row["funds_held"] or 0)
            if held:
                _shift_upstream_cache(conn, held, current.supplier)  # nguồn cũ không trừ: trả phần đã giữ
            funds = _upstream_funds(conn, src.supplier) if src.cost else None
            waiting = funds is not None and funds < src.cost * row["quantity"]
            hold = src.cost * row["quantity"] if funds is not None and not waiting else 0
            if hold:
                conn.execute("UPDATE state SET value = ? WHERE key = ?", (str(funds - hold), funds_key(src.supplier)))
            conn.execute(
                """UPDATE orders SET product_id = ?, unit_cost = ?, upstream_request_id = ?, waiting_funds = ?,
                          funds_held = ?, upstream_state = NULL, upstream_call = NULL, upstream_order_id = NULL,
                          fill_tried = ?, note = ?, updated_at = ? WHERE id = ?""",
                (src.id, src.cost, f"aps-{secrets.token_hex(8)}", int(waiting), hold, json.dumps(sorted(tried)),
                 f"đổi nguồn: {note}"[:200], utcnow(), order_id))
        logger.info("[Store] đơn %s đổi nguồn: %s → món #%s (%s)", order_id, label(current.supplier), src.id, label(src.supplier))
        return True

    def rescue_waiting(self) -> list[int]:
        """Đơn chờ nạp ví của món có nhiều nguồn: nguồn khác đang đủ ví thì chuyển sang đó, khỏi bắt khách chờ."""
        with self._read() as conn:
            mains = _fill_mains(conn)
            if not mains:
                return []
            ids = [row["id"] for row in conn.execute(
                "SELECT o.id, COALESCE(p.fill_for, p.id) AS g FROM orders o JOIN products p ON p.id = o.product_id "
                "WHERE o.status = 'pending' AND o.waiting_funds = 1 ORDER BY o.id") if row["g"] in mains]
        return [i for i in ids if self.switch_source(i, "ví nguồn cũ thiếu", funded_only=True)]

    def fail_upstream(self, order_id: int, note: str, by_admin: bool = False,
                      request_id: str | None = None) -> tuple[Order, bool]:
        """Nguồn từ chối chắc chắn (không trừ tiền bên đó): hoàn đủ cho khách. Chỉ chạy một lần mỗi đơn.
        `by_admin`: admin bấm hoàn đơn nguồn thêm; không làm khi lệnh mua đang được gửi dở.
        `request_id`: mã của lượt gọi vừa bị từ chối, xem `_same_call`."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row["status"] != "pending":
                return _load_order(conn, order_id), False
            if by_admin and row["upstream_state"] == "calling":
                return _load_order(conn, order_id), False
            if not _same_call(row, request_id):
                return _load_order(conn, order_id), False
            held = int(row["funds_held"] or 0)
            if held:
                # FatCat không trừ tiền: trả lại phần vừa giữ, kẻo đơn sau bị chặn oan đến lần đọc số dư.
                _shift_upstream_cache(conn, held, _product_supplier(conn, row["product_id"]))
            _move_money(conn, row["user_id"], row["total"], "refund", f"order:{order_id}", note[:200])
            conn.execute(
                """UPDATE orders SET status = 'failed', refunded = ?, funds_held = 0, note = ?, updated_at = ?,
                          upstream_state = NULL, upstream_call = NULL WHERE id = ?""",
                (row["total"], note[:200], utcnow(), order_id),
            )
            return _load_order(conn, order_id), True

    def sync_upstream(self, rows: list[dict], price_fn, supplier: str = FATCAT,
                      refresh_description: bool = False) -> list[tuple[Product, int]]:
        """Cập nhật sản phẩm theo danh sách của một nguồn (mặc định FatCat); giá bán = price_fn(giá vốn, upstream_id).
        Trả [(sản phẩm, số tăng)] cho món vừa có thêm hàng.
        Món nguồn đó không trả về nữa thì ẩn (upstream_available = 0), không xoá để giữ lịch sử đơn.
        Nguồn khác FatCat: khớp theo `ref`; món mới để ẩn cho admin chọn mở; tên / mô tả chỉ ghi lần đầu để admin sửa được.
        `refresh_description` (TP, MITA): mô tả nguồn có chữ thì cập nhật mỗi lượt, trừ món admin đã tự sửa mô tả."""
        now = utcnow()
        restocked: list[tuple[Product, int]] = []
        with self._tx() as conn:
            seen: set[int] = set()
            for item in rows:
                ref = None if supplier == FATCAT else str(item["ref"])
                upstream_id = int(item["id"]) if ref is None else _extra_upstream_id(conn, supplier, ref)
                seen.add(upstream_id)
                cost = int(item.get("regular_price_vnd") or item["price_vnd"])
                stock = max(int(item.get("stock") or 0), 0)
                values = (str(item.get("name") or f"#{upstream_id}").strip(), str(item.get("description") or "").strip(),
                          price_fn(cost, upstream_id), cost, stock, item.get("max_quantity"), now)
                old = conn.execute(
                    "SELECT id, upstream_stock, upstream_available FROM products WHERE upstream_id = ?", (upstream_id,)
                ).fetchone()
                if item.get("stock_guess") and old is not None and old["upstream_available"] \
                        and old["upstream_stock"] is not None:
                    stock = int(old["upstream_stock"])  # nguồn không đọc được tồn lượt này: giữ số lần trước
                    values = (*values[:4], stock, *values[5:])
                if old is None:
                    conn.execute(
                        """INSERT INTO products(name, description, price, upstream_cost, upstream_stock, upstream_max,
                                                synced_at, upstream_id, created_at, supplier, upstream_ref, active)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (*values, upstream_id, now, supplier, ref, int(ref is None)),
                    )
                    conn.execute("UPDATE products SET needs = ? WHERE upstream_id = ?", (item.get("needs"), upstream_id))
                    continue
                product_id = old["id"]
                conn.execute("UPDATE products SET needs = ? WHERE id = ?", (item.get("needs"), product_id))
                conn.execute(
                    """UPDATE products SET name = ?, description = ?, price = ?, upstream_cost = ?, upstream_stock = ?,
                              upstream_max = ?, synced_at = ?, upstream_available = 1 WHERE id = ?""",
                    (*values, product_id),
                ) if ref is None else conn.execute(
                    """UPDATE products SET price = ?, upstream_cost = ?, upstream_stock = ?,
                              upstream_max = ?, synced_at = ?, upstream_available = 1 WHERE id = ?""",
                    (*values[2:], product_id),
                )
                if ref is not None and refresh_description and values[1]:
                    keys = desc_own_key(product_id), desc_source_key(product_id)
                    state = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM state WHERE key IN (?, ?)", keys)}
                    if state.get(keys[1], values[1]) != values[1]:  # bản dịch theo mô tả cũ: nguồn đã đổi cách dùng
                        logger.warning("[Store] món #%s: nguồn đổi mô tả, bỏ bản dịch cũ", product_id)
                        conn.execute("DELETE FROM state WHERE key IN (?, ?)", keys)
                        state = {}
                    if keys[0] not in state:
                        conn.execute("UPDATE products SET description = ? WHERE id = ?", (values[1], product_id))
                before = old["upstream_stock"] if old["upstream_available"] else 0
                if before is not None and stock > before:
                    restocked.append((_load_product(conn, product_id), stock - before))
            for row in conn.execute("SELECT id, upstream_id FROM products WHERE upstream_id IS NOT NULL AND supplier = ?",
                                    (supplier,)).fetchall():
                if row["upstream_id"] not in seen:
                    conn.execute("UPDATE products SET upstream_available = 0, upstream_stock = 0 WHERE id = ?", (row["id"],))
        return restocked

    def reprice_upstream(self, price_fn, supplier: str = FATCAT) -> int:
        """Tính lại giá bán mọi món của một nguồn từ giá vốn đã lưu (admin vừa đổi mức tăng giá). Trả số món đổi giá."""
        changed = 0
        with self._tx() as conn:
            rows = conn.execute(
                "SELECT id, price, upstream_id, upstream_cost FROM products WHERE upstream_id IS NOT NULL "
                "AND upstream_cost IS NOT NULL AND supplier = ?", (supplier,)).fetchall()
            for row in rows:
                price = price_fn(row["upstream_cost"], row["upstream_id"])
                if price != row["price"]:
                    conn.execute("UPDATE products SET price = ? WHERE id = ?", (price, row["id"]))
                    changed += 1
        return changed

    def sales_by_product(self, days: int = 30, since: str | None = None,
                         exclude: Iterable[int] = ()) -> dict[int, tuple[int, int, int]]:
        """{product_id: (số món đã giao, tiền khách trả, tiền vốn)} trong `days` ngày gần nhất (hoặc từ mốc `since`)."""
        if since is None:
            since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
        by_customer, args = _by_customer(exclude)
        with self._read() as conn:
            rows = conn.execute(
                f"""SELECT product_id, SUM(items), SUM(total - refunded), SUM(COALESCE(unit_cost, 0) * items)
                   FROM (SELECT o.product_id, o.total, o.refunded, o.unit_cost,
                                (SELECT COUNT(*) FROM order_items i WHERE i.order_id = o.id) AS items
                         FROM orders o WHERE o.status IN ('done', 'partial') AND o.created_at >= ?
                         AND {by_customer})
                   WHERE items > 0 GROUP BY product_id""",
                (since, *args),
            ).fetchall()
        return {row[0]: (int(row[1] or 0), int(row[2] or 0), int(row[3] or 0)) for row in rows}

    def delivered_since(self, since: str) -> list[dict]:
        """Đơn đã giao từ `since`: id, user_id, product_id, unit_price, created_at, profit (giá vốn chưa biết thì coi là 0)."""
        with self._read() as conn:
            return [dict(row) for row in conn.execute(
                f"""SELECT o.id, o.user_id, o.product_id, o.unit_price, o.created_at,
                           o.total - o.refunded - COALESCE(o.unit_cost, 0) * {_SOLD_SQL} AS profit
                    FROM orders o WHERE o.status IN ('done', 'partial') AND o.created_at >= ? ORDER BY o.id""", (since,))]

    def get_order(self, order_id: int, user_id: int | None = None) -> Order | None:
        with self._read() as conn:
            row = conn.execute("SELECT user_id FROM orders WHERE id = ?", (order_id,)).fetchone()
            if row is None or (user_id is not None and row["user_id"] != user_id):
                return None
            return _load_order(conn, order_id)

    def list_orders(self, user_id: int, limit: int = 10) -> list[Order]:
        with self._read() as conn:
            rows = conn.execute(
                f"SELECT o.*, {LISTING_SQL} FROM orders o WHERE o.user_id = ? ORDER BY o.id DESC LIMIT ?", (user_id, limit)
            ).fetchall()
        return [_order(row) for row in rows]

    def order_counts(self, user_id: int | None = None) -> dict[str, int]:
        """Số đơn theo nhóm của màn «Đơn của shop»: a mọi đơn, rồi từng nhóm trong ORDER_GROUPS."""
        with self._read() as conn:
            row = conn.execute(
                "SELECT COUNT(*), " + ", ".join(f"SUM({where})" for where in ORDER_GROUPS.values())
                + " FROM orders o WHERE (? IS NULL OR o.user_id = ?)", (user_id, user_id)).fetchone()
        return dict(zip(("a", *ORDER_GROUPS), (int(v or 0) for v in row)))

    def sold_orders(self, group: str = "a", user_id: int | None = None, limit: int = 8, offset: int = 0) -> list[SoldOrder]:
        """Đơn của mọi khách, mới trước. Không kèm nội dung hàng đã giao."""
        with self._read() as conn:
            return [_sold_order(row) for row in conn.execute(
                f"""{_SOLD_ORDER_SQL} WHERE {ORDER_GROUPS.get(group, '1')} AND (? IS NULL OR o.user_id = ?)
                    ORDER BY o.id DESC LIMIT ? OFFSET ?""", (user_id, user_id, limit, offset))]

    def sold_order(self, order_id: int) -> SoldOrder | None:
        with self._read() as conn:
            row = conn.execute(f"{_SOLD_ORDER_SQL} WHERE o.id = ?", (order_id,)).fetchone()
        return _sold_order(row) if row else None

    def find_orders(self, text: str, limit: int = 8) -> list[SoldOrder]:
        """Tìm theo mã đơn của shop (có hay không có «AIS-»), số đơn cũ (#97), mã đơn bên nguồn, hoặc tên / Zalo khách
        mà admin mua hộ (không cần dấu, số điện thoại cách kiểu gì cũng được)."""
        raw = text.strip().lstrip("#").strip()
        code = re.sub(r"^AIS[\s-]*", "", raw, flags=re.I).upper()
        number = int(raw) if raw.isascii() and raw.isdigit() and len(raw) < 10 else -1
        if not raw:
            return []
        who = squash(raw)
        by_name = len(who) >= (4 if who.isdigit() else 2)  # «97» là số đơn, không phải một khúc số điện thoại
        with self._read() as conn:
            named = [row["id"] for row in conn.execute(
                "SELECT id, for_customer FROM orders WHERE for_customer IS NOT NULL ORDER BY id DESC")
                if by_name and who in squash(row["for_customer"])][:limit]
            marks = ", ".join("?" * len(named))
            return [_sold_order(row) for row in conn.execute(
                f"{_SOLD_ORDER_SQL} WHERE o.code = ? OR o.id = ? OR o.upstream_order_id = ? COLLATE NOCASE "
                f"OR o.id IN ({marks}) ORDER BY o.id DESC LIMIT ?", (f"AIS-{code}", number, raw, *named, limit))]

    def orders_for_same_customer(self, name: str, limit: int = 8) -> list[SoldOrder]:
        """Đơn mua hộ của cùng một khách: trùng tên, hoặc trùng số điện thoại dù lần này gõ tên khác."""
        def phone(text: str) -> str | None:
            found = re.search(r"(?:84|0)(\d{9})(?!\d)", re.sub(r"[\s.+()-]", "", text))
            return found[1] if found else None
        who, number = squash(name) or name, phone(name)
        with self._read() as conn:
            same = [row["id"] for row in conn.execute(
                "SELECT id, for_customer FROM orders WHERE for_customer IS NOT NULL ORDER BY id DESC")
                if (squash(row["for_customer"]) or row["for_customer"]) == who
                or (number and phone(row["for_customer"]) == number)][:limit]
            marks = ", ".join("?" * len(same))
            return [_sold_order(row) for row in conn.execute(
                f"{_SOLD_ORDER_SQL} WHERE o.id IN ({marks}) ORDER BY o.id DESC", same)]

    def set_for_customer(self, order_id: int, name: str | None) -> None:
        """Admin mua hộ khách (PLAN-295). None = bỏ đánh dấu, đơn lại là của admin."""
        with self._tx() as conn:
            conn.execute("UPDATE orders SET for_customer = ? WHERE id = ?", (name, order_id))

    def order_id_in(self, text: str) -> int | None:
        """Id của đơn có mã AIS-… nằm trong câu; không có thì None."""
        found = ORDER_CODE_RE.search(text)
        if found is None:
            return None
        with self._read() as conn:
            row = conn.execute("SELECT id FROM orders WHERE code = ?", (f"AIS-{found[1].upper()}",)).fetchone()
        return row["id"] if row else None

    def list_source_orders(self, user_id: int, source: str, limit: int) -> list[Order]:
        """Đơn mới nhất của một nguồn, kèm hàng đã giao. Dùng cho đối tác lấy lại đơn khi mất phản hồi."""
        with self._read() as conn:
            rows = conn.execute(
                "SELECT id FROM orders WHERE user_id = ? AND source = ? ORDER BY id DESC LIMIT ?",
                (user_id, source, limit),
            ).fetchall()
            return [_load_order(conn, row["id"]) for row in rows]

    # ---------- topups ----------

    def create_topup(self, user_id: int, amount: int, product_id: int | None = None,
                     quantity: int | None = None, unit_price: int | None = None, coupon: str | None = None,
                     extra: int = 0) -> Topup:
        with self._tx() as conn:
            if coupon:  # QR này giữ một lượt của mã cho tới khi trả / huỷ / quá hạn
                _coupon_level(conn, coupon, user_id, product_id, own_qr=True)
            if product_id is not None:
                product = conn.execute("SELECT upstream_id, supplier FROM products WHERE id=?", (product_id,)).fetchone()
                if (product and product['upstream_id'] is not None and product['supplier'] == FATCAT
                        and vendor_hold(conn)):
                    raise StoreError("vendor_reserved")
            taken = {squash(row["code"]) for row in conn.execute("SELECT code FROM topups WHERE code NOT LIKE 'NAP%'")}
            for _ in range(30):
                code = random_note()
                if squash(code) in taken:
                    continue
                try:
                    cur = conn.execute(
                        """INSERT INTO topups(user_id, code, amount, created_at, intent_product_id, intent_quantity,
                                              intent_unit_price, coupon, intent_extra)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (user_id, code, amount, utcnow(), product_id, quantity, unit_price, coupon, extra),
                    )
                except sqlite3.IntegrityError:
                    continue
                return _topup(conn.execute("SELECT * FROM topups WHERE id = ?", (cur.lastrowid,)).fetchone())
        raise StoreError("topup_code_exhausted")

    def find_pending_topup(self, user_id: int, amount: int, product_id: int | None, quantity: int | None,
                           max_age_sec: int, coupon: str | None = None) -> Topup | None:
        """Mã nạp còn chờ y hệt (cùng số tiền, cùng món) để khách bấm QR lại thì dùng lại, không đẻ mã mới."""
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=max_age_sec)).isoformat(timespec="seconds")
        with self._read() as conn:
            row = conn.execute(
                """SELECT * FROM topups WHERE user_id = ? AND status = 'pending' AND amount = ? AND created_at >= ?
                   AND intent_product_id IS ? AND intent_quantity IS ? AND coupon IS ? ORDER BY id DESC LIMIT 1""",
                (user_id, amount, cutoff, product_id, quantity, coupon),
            ).fetchone()
        return _topup(row) if row else None

    def latest_pending_topup(self, user_id: int) -> Topup | None:
        with self._read() as conn:
            row = conn.execute(
                "SELECT * FROM topups WHERE user_id = ? AND status = 'pending' ORDER BY id DESC LIMIT 1", (user_id,)
            ).fetchone()
        return _topup(row) if row else None

    def expire_topups(self, older_than_sec: int) -> list[int]:
        """Huỷ mã nạp chờ quá lâu, trả id các mã vừa huỷ. Tiền lỡ về mã quá hạn vẫn được cộng (confirm_topup)."""
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=older_than_sec)).isoformat(timespec="seconds")
        with self._read() as conn:
            if not conn.execute("SELECT 1 FROM topups WHERE status = 'pending' AND created_at < ? LIMIT 1",
                                (cutoff,)).fetchone():
                return []  # thường gặp: không mở giao dịch ghi
        with self._tx() as conn:
            ids = [r["id"] for r in conn.execute(
                "SELECT id FROM topups WHERE status = 'pending' AND created_at < ?", (cutoff,))]
            conn.executemany(
                "UPDATE topups SET status = 'cancelled', resolved_by = 'expired', resolved_at = ? WHERE id = ? "
                "AND status = 'pending'",
                [(utcnow(), i) for i in ids],
            )
            return ids

    def mark_topup_followed(self, topup_id: int) -> bool:
        """Ghi «bước sau khi cộng tiền đã có người lo». True = lần gọi này là lần đầu (dùng để nhận việc làm lại)."""
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE topups SET followed_up_at = ? WHERE id = ? AND status = 'paid' AND followed_up_at IS NULL",
                (utcnow(), topup_id),
            )
            return cur.rowcount > 0

    def unfollowed_topups(self, min_age_sec: int, max_age_sec: int) -> list[Topup]:
        """Mã đã cộng tiền mà bước sau đó chưa chạy xong, tuổi (tính từ lúc cộng) trong khoảng cho trước."""
        now = datetime.now(timezone.utc)
        newest = (now - timedelta(seconds=min_age_sec)).isoformat(timespec="seconds")
        oldest = (now - timedelta(seconds=max_age_sec)).isoformat(timespec="seconds")
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM topups WHERE status = 'paid' AND followed_up_at IS NULL "
                "AND resolved_at <= ? AND resolved_at > ? ORDER BY id",
                (newest, oldest),
            ).fetchall()
        return [_topup(row) for row in rows]

    def get_topup(self, topup_id: int) -> Topup | None:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM topups WHERE id = ?", (topup_id,)).fetchone()
        return _topup(row) if row else None

    def find_topup_in_text(self, text: str) -> Topup | None:
        """Tìm mã trong nội dung chuyển khoản (ngân hàng hay chèn dấu, viết thường, thêm tiền tố).

        Mã NAPxxxxxx cũ: dò cả lịch sử như trước. Mã tên người: chỉ mã chưa cộng (chờ / hết hạn / khách huỷ) trong
        ``NAME_CODE_MATCH_DAYS`` ngày; nhiều mã cùng nằm trong nội dung (tên này là đuôi tên kia) thì lấy mã dài nhất."""
        squashed = squash(text)
        with self._read() as conn:
            for code in TOPUP_SCAN_RE.findall(squashed):
                row = conn.execute("SELECT * FROM topups WHERE code = ?", (code,)).fetchone()
                if row:
                    return _topup(row)
            cutoff = (datetime.now(timezone.utc) - timedelta(days=NAME_CODE_MATCH_DAYS)).isoformat(timespec="seconds")
            rows = conn.execute(
                """SELECT * FROM topups WHERE code NOT LIKE 'NAP%' AND created_at >= ?
                   AND (status = 'pending' OR (status = 'cancelled' AND resolved_by IN ('user', 'expired')))""",
                (cutoff,),
            ).fetchall()
        hits = [row for row in rows if squash(row["code"]) in squashed]
        return _topup(max(hits, key=lambda row: len(squash(row["code"])))) if hits else None

    def note_sepay(self, ref: str) -> bool:
        """Ghi một giao dịch tiền vào. False = SePay gửi lại giao dịch cũ."""
        with self._tx() as conn:
            return conn.execute("INSERT OR IGNORE INTO sepay_events(ref, received_at) VALUES (?, ?)",
                                (ref, utcnow())).rowcount == 1

    def sepay_count_since(self, since: datetime) -> int:
        """Số giao dịch tiền vào từ ``since``. Gộp cả mã đã cộng trước khi có bảng ``sepay_events``."""
        start = since.astimezone(timezone.utc).isoformat(timespec="seconds")
        with self._read() as conn:
            return conn.execute(
                "SELECT COUNT(*) FROM (SELECT ref FROM sepay_events WHERE received_at >= ? UNION "
                "SELECT bank_ref FROM topups WHERE bank_ref LIKE 'sepay:%' AND resolved_at >= ?)", (start, start),
            ).fetchone()[0]

    def bank_ref_seen(self, bank_ref: str) -> bool:
        with self._read() as conn:
            return conn.execute("SELECT 1 FROM topups WHERE bank_ref = ?", (bank_ref,)).fetchone() is not None

    def pending_topups(self, limit: int = 20) -> list[Topup]:
        with self._read() as conn:
            rows = conn.execute(
                "SELECT * FROM topups WHERE status = 'pending' ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [_topup(row) for row in rows]

    def confirm_topup(self, topup_id: int, by: str, credited: int | None = None,
                      bank_ref: str | None = None) -> tuple[Topup, int, bool]:
        """Cộng tiền một lần. Trả (topup, số dư, có cộng mới không). Bấm lại / webhook gửi lại thì không cộng nữa."""
        with self._tx() as conn:
            row = conn.execute("SELECT * FROM topups WHERE id = ?", (topup_id,)).fetchone()
            if row is None:
                raise StoreError("topup_not_found")
            already_used = bank_ref and conn.execute(
                "SELECT 1 FROM topups WHERE bank_ref = ?", (bank_ref,)
            ).fetchone()
            # Khách tự huỷ / mã quá 5 phút mà tiền vẫn về: vẫn cộng vào ví, nhưng bỏ ý định mua (khách có thể đã
            # chọn món khác). Mã admin huỷ thì không tự cộng.
            revived = row["status"] == "cancelled" and row["resolved_by"] in ("user", "expired")
            if (row["status"] != "pending" and not revived) or already_used:
                return _topup(row), _balance(conn, row["user_id"]), False
            amount = row["amount"] if credited is None else credited
            if amount <= 0:
                raise StoreError("bad_amount")
            conn.execute(
                """UPDATE topups SET status = 'paid', credited = ?, bank_ref = ?, resolved_by = ?, resolved_at = ?,
                          intent_product_id = CASE WHEN ? THEN NULL ELSE intent_product_id END
                   WHERE id = ?""",
                (amount, bank_ref, by, utcnow(), revived, topup_id),
            )
            balance = _move_money(conn, row["user_id"], amount, "topup", f"topup:{row['code']}", by)
            return _topup(conn.execute("SELECT * FROM topups WHERE id = ?", (topup_id,)).fetchone()), balance, True

    def cancel_topup(self, topup_id: int, by: str) -> bool:
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE topups SET status = 'cancelled', resolved_by = ?, resolved_at = ? WHERE id = ? AND status = 'pending'",
                (by, utcnow(), topup_id),
            )
            return cur.rowcount == 1

    # ---------- API keys ----------

    def issue_key(self, user_id: int, discount_bps: int) -> tuple[str, ApiKey]:
        """Cấp khóa mới, thu hồi khóa cũ của cùng người. Chỉ lưu hash: khóa thô trả về đúng một lần.
        Danh sách sản phẩm bị chặn được chép sang khóa mới để cấp lại không mở chặn."""
        raw = KEY_PREFIX + secrets.token_urlsafe(32)
        now = utcnow()
        with self._tx() as conn:
            if conn.execute("SELECT 1 FROM users WHERE user_id = ?", (user_id,)).fetchone() is None:
                raise StoreError("user_not_found")
            old_ids = [row["id"] for row in conn.execute(
                "SELECT id FROM api_keys WHERE user_id = ? AND active = 1", (user_id,)
            )]
            conn.execute("UPDATE api_keys SET active = 0, revoked_at = ? WHERE user_id = ? AND active = 1", (now, user_id))
            key_id = int(conn.execute(
                "INSERT INTO api_keys(user_id, key_hash, prefix, discount_bps, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, hash_key(raw), raw[:10], discount_bps, now),
            ).lastrowid)
            for old_id in old_ids:
                conn.execute(
                    "INSERT OR IGNORE INTO api_key_blocks(key_id, product_id) SELECT ?, product_id FROM api_key_blocks WHERE key_id = ?",
                    (key_id, old_id),
                )
            return raw, _load_key(conn, key_id)

    def key_for_raw(self, raw: str) -> ApiKey | None:
        if not raw or not raw.startswith(KEY_PREFIX):
            return None
        with self._tx() as conn:
            row = conn.execute(
                "SELECT id FROM api_keys WHERE key_hash = ? AND active = 1", (hash_key(raw),)
            ).fetchone()
            if row is None:
                return None
            conn.execute("UPDATE api_keys SET last_used_at = ? WHERE id = ?", (utcnow(), row["id"]))
            return _load_key(conn, row["id"])

    def get_key(self, key_id: int) -> ApiKey | None:
        with self._read() as conn:
            return _load_key(conn, key_id)

    def list_keys(self) -> list[ApiKey]:
        with self._read() as conn:
            ids = [row["id"] for row in conn.execute("SELECT id FROM api_keys WHERE active = 1 ORDER BY id")]
            return [_load_key(conn, key_id) for key_id in ids]

    def revoke_key(self, key_id: int) -> bool:
        with self._tx() as conn:
            cur = conn.execute(
                "UPDATE api_keys SET active = 0, revoked_at = ? WHERE id = ? AND active = 1", (utcnow(), key_id)
            )
            return cur.rowcount == 1

    def set_discount(self, key_id: int, discount_bps: int) -> None:
        with self._tx() as conn:
            conn.execute("UPDATE api_keys SET discount_bps = ? WHERE id = ?", (discount_bps, key_id))

    def blocked_products(self, key_id: int) -> set[int]:
        with self._read() as conn:
            return {row["product_id"] for row in conn.execute(
                "SELECT product_id FROM api_key_blocks WHERE key_id = ?", (key_id,)
            )}

    def toggle_block(self, key_id: int, product_id: int) -> bool:
        """Đảo trạng thái chặn. Trả True nếu sau khi đảo là đang chặn."""
        with self._tx() as conn:
            cur = conn.execute(
                "DELETE FROM api_key_blocks WHERE key_id = ? AND product_id = ?", (key_id, product_id)
            )
            if cur.rowcount:
                return False
            conn.execute("INSERT INTO api_key_blocks(key_id, product_id) VALUES (?, ?)", (key_id, product_id))
            return True

    # ---------- stats ----------

    def stats(self, admins: Iterable[int] = ()) -> dict[str, int]:
        """Số liệu admin. Doanh thu chỉ tính đơn đã giao (trừ phần hoàn); vốn = giá vốn × số món thực giao.
        `admins`: tài khoản admin — tiền tự nạp / tự mua của admin không tính là của khách."""
        not_admin, args = _not_in(admins)
        by_customer, _ = _by_customer(admins)
        today = datetime.now(ICT).replace(hour=0, minute=0, second=0, microsecond=0)
        periods = {
            "today": today.astimezone(timezone.utc).isoformat(timespec="seconds"),
            "7d": (today - timedelta(days=6)).astimezone(timezone.utc).isoformat(timespec="seconds"),
            "all": "",
        }
        with self._read() as conn:
            def one(sql: str, *args) -> int:
                return int(conn.execute(sql, args).fetchone()[0] or 0)

            result = {
                "users": one("SELECT COUNT(*) FROM users"),
                "buyers": one("SELECT COUNT(DISTINCT user_id) FROM orders WHERE status IN ('done', 'partial')"),
                "balances": one(f"SELECT SUM(balance) FROM users WHERE user_id {not_admin}", *args),
                "pending_topups": one("SELECT COUNT(*) FROM topups WHERE status = 'pending'"),
                "pending_orders": one("SELECT COUNT(*) FROM orders WHERE status = 'pending'"),
                "stock": one("SELECT COUNT(*) FROM stock_items WHERE status = 'available'"),
            }
            for name, since in periods.items():
                row = conn.execute(
                    f"""SELECT COUNT(*), SUM(o.total - o.refunded), SUM(COALESCE(o.unit_cost, 0) * {_SOLD_SQL})
                        FROM orders o WHERE o.status IN ('done', 'partial') AND o.created_at >= ?
                        AND {by_customer}""",
                    (since, *args),
                ).fetchone()
                result[f"orders_{name}"] = int(row[0] or 0)
                result[f"revenue_{name}"] = int(row[1] or 0)
                result[f"cost_{name}"] = int(row[2] or 0)
                result[f"expense_{name}"] = one("SELECT SUM(amount) FROM expenses WHERE created_at >= ?", since)
                result[f"profit_{name}"] = result[f"revenue_{name}"] - result[f"cost_{name}"] - result[f"expense_{name}"]
                result[f"topup_{name}"] = one(
                    f"SELECT SUM(credited) FROM topups WHERE status = 'paid' AND resolved_at >= ? AND user_id {not_admin}",
                    since, *args)
                result[f"refunded_{name}"] = one(
                    "SELECT SUM(refunded) FROM orders WHERE refunded > 0 AND created_at >= ?", since)
            return result

    def cashflow(self, days: int | None = 7, top: int = 5, admins: Iterable[int] = ()) -> dict:
        """Báo cáo «Dòng tiền & biên lãi» cho một kỳ: `days` ngày tính theo lịch VN (1 = hôm nay), None = từ đầu.
        Trả tổng kỳ, kỳ liền trước (để so sánh), diễn biến (ngày ≤ 7 ngày · tuần với 30 ngày · tháng với từ đầu),
        món lãi nhất trong kỳ, tiền đang giữ hộ khách. Cách tính như stats(): doanh thu = đơn đã giao trừ phần hoàn,
        vốn = giá vốn × số món thực giao (hàng tự nhập không có giá vốn).
        `admins`: tiền admin tự nạp / tự mua tách riêng thành «admin», không tính vào khách. Đơn admin mua hộ khách là
        của khách; `handed` là tiền khách trả qua admin cho các đơn đó (bot không thấy tiền này vào ví)."""
        admins = tuple(admins)
        not_admin, args = _not_in(admins)
        by_customer, _ = _by_customer(admins)
        today = datetime.now(ICT).replace(hour=0, minute=0, second=0, microsecond=0)
        with self._read() as conn:
            if days is None:
                first = conn.execute(
                    "SELECT MIN(t) FROM (SELECT MIN(created_at) AS t FROM orders "
                    "UNION ALL SELECT MIN(resolved_at) FROM topups WHERE status = 'paid' "
                    "UNION ALL SELECT MIN(created_at) FROM expenses)").fetchone()[0]
                first_day = (datetime.fromisoformat(first).astimezone(ICT).replace(hour=0, minute=0, second=0,
                                                                                  microsecond=0)
                             if first else today)
            else:
                first_day = today - timedelta(days=days - 1)
            start = _utc_iso(first_day)
            daily = _daily_totals(conn, start, None, admins)
            previous = (_sum_totals(_daily_totals(conn, _utc_iso(first_day - timedelta(days=days)), start, admins)
                                    .values()) if days else None)
            admin_total = (_sum_totals(_daily_totals(conn, start, None, admins, admin_side=True).values())
                           if admins else None)
            balances = int(conn.execute(f"SELECT SUM(balance) FROM users WHERE user_id {not_admin}",
                                        args).fetchone()[0] or 0)
            admin_balance = (int(conn.execute(f"SELECT SUM(balance) FROM users WHERE NOT (user_id {not_admin})",
                                              args).fetchone()[0] or 0) if admins else 0)
            capital = int(conn.execute("SELECT SUM(amount) FROM capital WHERE supplier = ?",
                                       (FATCAT,)).fetchone()[0] or 0)
            capital_count = int(conn.execute("SELECT COUNT(*) FROM capital WHERE supplier = ?", (FATCAT,)).fetchone()[0] or 0)
            used_all = int(conn.execute(
                f"""SELECT SUM(COALESCE(o.unit_cost, 0) * {_SOLD_SQL}) FROM orders o
                    WHERE o.status IN ('done', 'partial') AND {WALLET_SQL} AND {ORDER_SUPPLIER_SQL} = ?""", (FATCAT,)).fetchone()[0] or 0)
            names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM products")}
            scope = f"o.created_at >= ? AND {by_customer}"
            ctv = _sales_summary(conn, f"{scope} AND o.ctv_bps > 0", (start, *args))
            retail = _sales_summary(conn, f"{scope} AND o.ctv_bps = 0", (start, *args))
            refunded = int(conn.execute(f"SELECT SUM(o.refunded) FROM orders o WHERE {scope}",
                                        (start, *args)).fetchone()[0] or 0)

        span = (today - first_day).days + 1
        day_keys = [(today - timedelta(days=back)).date().isoformat() for back in range(span)]  # mới nhất trước
        if days is None:
            unit, groups = "month", {}
            for key in day_keys:
                groups.setdefault(key[:7], []).append(key)
        elif days > 7:
            unit, groups = "week", {}
            for i in range(0, len(day_keys), 7):
                chunk = day_keys[i:i + 7]
                groups[f"{chunk[-1]}|{chunk[0]}"] = chunk
        else:
            unit, groups = "day", {key: [key] for key in day_keys} if days > 1 else {}
        buckets = [{"key": key, **_sum_totals(daily.get(k, {}) for k in keys)} for key, keys in groups.items()]

        products = [
            {"name": names.get(pid, f"#{pid}"), "sold": n, "revenue": revenue, "profit": revenue - cost}
            for pid, (n, revenue, cost) in self.sales_by_product(since=start, exclude=admins).items()
        ]
        waiting_orders, waiting_cost = self.waiting_summary()
        return {
            "days": days,
            "from": first_day.date().isoformat(),
            "to": today.date().isoformat(),
            "total": _sum_totals(daily.values()),
            "previous": previous,
            "unit": unit,
            "buckets": buckets,
            "top": sorted(products, key=lambda p: p["profit"], reverse=True)[:top],
            "ctv": ctv,  # đơn đặt lúc đang là CTV; `retail` là phần còn lại
            "retail": retail,
            "refunded": refunded,  # đã hoàn vào ví khách cho đơn trong kỳ
            "balances": balances,
            "admin": admin_total,  # None = không tách admin
            "admin_balance": admin_balance,
            "capital": capital,  # tổng admin đã ghi nạp ví FatCat (từ đầu)
            "capital_count": capital_count,
            "capital_used": used_all,  # vốn FatCat đã dùng cho mọi đơn đã giao (cả đơn admin tự mua), từ đầu
            "waiting_orders": waiting_orders,
            "waiting_cost": waiting_cost,
        }

    # ---------- khoản chi ngoài bot ----------

    def add_expense(self, amount: int, note: str, by: str, order_id: int | None = None) -> int:
        if amount <= 0 or not note.strip():
            raise StoreError("bad_amount")
        with self._tx() as conn:
            if order_id is not None and conn.execute("SELECT 1 FROM orders WHERE id = ?", (order_id,)).fetchone() is None:
                order_id = None
            cur = conn.execute(
                "INSERT INTO expenses(amount, note, order_id, created_by, created_at) VALUES (?, ?, ?, ?, ?)",
                (amount, note.strip()[:200], order_id, by, utcnow()),
            )
            return int(cur.lastrowid)

    def order_expense(self, order_id: int) -> int:
        with self._read() as conn:
            return int(conn.execute("SELECT SUM(amount) FROM expenses WHERE order_id = ?", (order_id,)).fetchone()[0] or 0)

    def recent_expenses(self, limit: int = 10) -> list[dict]:
        with self._read() as conn:
            rows = conn.execute("SELECT * FROM expenses ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in rows]

    def get_expense(self, expense_id: int) -> dict | None:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        return dict(row) if row else None

    def delete_expense(self, expense_id: int) -> bool:
        """Xoá khoản admin ghi nhầm (chỉ bảng expenses, không đụng ví khách / đơn)."""
        with self._tx() as conn:
            return conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,)).rowcount > 0

    # ---------- vốn nạp ví FatCat ----------

    def add_capital(self, amount: int, note: str, by: str, supplier: str = FATCAT) -> int:
        if amount == 0:
            raise StoreError("bad_amount")
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT INTO capital(amount, note, created_by, created_at, supplier) VALUES (?, ?, ?, ?, ?)",
                (amount, note.strip()[:200], by, utcnow(), supplier))
            return int(cur.lastrowid)

    def reconcile_funds(self, balance: int, read_at: datetime, supplier: str = FATCAT) -> int | None:
        """Tự đối chiếu ví một nguồn (mặc định FatCat) sau mỗi lần đọc số dư. Lẽ ra còn = mốc trước − giá vốn đơn bot giao từ mốc đó;
        số dư thực lệch ≥ FUNDS_MIN_DELTA → tự ghi một dòng sổ vốn (dương: anh nạp / FatCat hoàn; âm: FatCat trừ
        ngoài bot, vd anh mua thẳng). Chỉ đối chiếu lúc yên: không có đơn đang gọi FatCat và không đơn nào vừa đổi
        trạng thái trong FUNDS_QUIET_SEC giây (tránh tính đơn FatCat đã trừ mà bot chưa ghi). Lệch nhỏ cộng dồn.
        Lần đầu chỉ đặt mốc. Trả id dòng sổ vốn vừa ghi, hoặc None."""
        read_iso = read_at.astimezone(timezone.utc).isoformat(timespec="seconds")
        snapshot_iso = read_at.astimezone(timezone.utc).isoformat()
        with self._tx() as conn:
            stars = supplier == FATCAT  # Stars chỉ lấy hàng FatCat
            stars_cost = reconciliation_cost(conn, snapshot_iso) if stars else 0
            if stars_cost is None:
                return None  # Unresolved XTR exposure must not become phantom capital.
            row = conn.execute("SELECT value FROM state WHERE key = ?", (funds_base_key(supplier),)).fetchone()
            base = json.loads(row["value"]) if row else None

            def save(expected: int) -> None:
                conn.execute(
                    "INSERT INTO state(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (funds_base_key(supplier), json.dumps({"balance": expected, "at": read_iso,
                                                "snapshot_started_at": snapshot_iso})))

            if base is None:
                save(balance)
                if stars:
                    finish_reconciliation(conn, snapshot_iso)
                elif balance:  # nguồn mới bật: ghi luôn số đang có để sổ vốn khớp từ đầu
                    conn.execute(
                        "INSERT INTO capital(amount, note, created_by, created_at, supplier) VALUES (?, ?, ?, ?, ?)",
                        (balance, f"số dư ví {label(supplier)} lúc bật nguồn", "setup", read_iso, supplier))
                return None
            marker = base.get("snapshot_started_at") or base.get("at")
            try:
                previous = as_utc(datetime.fromisoformat(marker)) if marker else None
            except (TypeError, ValueError):
                return None  # mốc hỏng: không ghi sổ vốn, cũng không làm chết lần đọc số dư
            if previous is not None and as_utc(read_at) < previous:
                return None  # số đọc cũ hơn mốc (tiến trình kia vừa đối chiếu)
            quiet_from = (read_at - timedelta(seconds=FUNDS_QUIET_SEC)).astimezone(timezone.utc).isoformat(
                timespec="seconds")
            busy = conn.execute(
                f"""SELECT 1 FROM orders o WHERE ((o.status = 'pending' AND o.waiting_funds = 0)
                   OR (o.unit_cost IS NOT NULL AND o.updated_at >= ?)) AND {WALLET_SQL} AND {ORDER_SUPPLIER_SQL} = ? LIMIT 1""",
                (quiet_from, supplier)).fetchone()
            if busy:
                return None
            bot_cost = int(conn.execute(
                f"""SELECT SUM(COALESCE(o.unit_cost, 0) * {_SOLD_SQL}) FROM orders o
                    WHERE o.status IN ('done', 'partial') AND o.updated_at >= ? AND o.updated_at <= ?
                    AND {WALLET_SQL} AND {ORDER_SUPPLIER_SQL} = ?""",
                (base["at"], read_iso, supplier)).fetchone()[0] or 0)
            expected = int(base["balance"]) - bot_cost - stars_cost
            delta = balance - expected
            capital_id = None
            if abs(delta) >= FUNDS_MIN_DELTA:
                who = label(supplier)
                note = (f"tự ghi: ví {who} tăng ngoài đơn bot (anh nạp?)" if delta > 0
                        else f"tự ghi: {who} trừ ngoài đơn bot (anh mua thẳng trên {who}?)")
                capital_id = int(conn.execute(
                    "INSERT INTO capital(amount, note, created_by, created_at, supplier) VALUES (?, ?, ?, ?, ?)",
                    (delta, note, AUTO_CAPITAL_BY, read_iso, supplier)).lastrowid)
                expected = balance
            save(expected)
            if stars:
                finish_reconciliation(conn, snapshot_iso)
            return capital_id

    def auto_capital_after(self, last_id: int) -> list[dict]:
        with self._read() as conn:
            rows = conn.execute("SELECT * FROM capital WHERE created_by = ? AND id > ? ORDER BY id",
                                (AUTO_CAPITAL_BY, last_id)).fetchall()
        return [dict(row) for row in rows]

    def get_capital(self, capital_id: int) -> dict | None:
        with self._read() as conn:
            row = conn.execute("SELECT * FROM capital WHERE id = ?", (capital_id,)).fetchone()
        return dict(row) if row else None

    def order_cost(self, order_id: int) -> int | None:
        """Vốn FatCat của một đơn = giá vốn × số món thực giao; hàng tự nhập (không giá vốn) → None."""
        with self._read() as conn:
            row = conn.execute(f"SELECT o.unit_cost, {_SOLD_SQL} FROM orders o WHERE o.id = ?", (order_id,)).fetchone()
        return None if row is None or row[0] is None else int(row[0]) * int(row[1] or 0)

    def last_synced(self, supplier: str = FATCAT) -> str | None:
        """Lần đồng bộ một nguồn gần nhất (synced_at mới nhất của món nguồn đó)."""
        with self._read() as conn:
            return conn.execute("SELECT MAX(synced_at) FROM products WHERE upstream_id IS NOT NULL AND supplier = ?",
                                (supplier,)).fetchone()[0]

    def capital_count(self, supplier: str = FATCAT) -> int:
        with self._read() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM capital WHERE supplier = ?", (supplier,)).fetchone()[0])

    def capital_total(self, supplier: str = FATCAT) -> int:
        with self._read() as conn:
            return int(conn.execute("SELECT SUM(amount) FROM capital WHERE supplier = ?",
                                    (supplier,)).fetchone()[0] or 0)

    def recent_capital(self, limit: int = 10, supplier: str = FATCAT) -> list[dict]:
        with self._read() as conn:
            rows = conn.execute("SELECT * FROM capital WHERE supplier = ? ORDER BY id DESC LIMIT ?",
                                (supplier, limit)).fetchall()
        return [dict(row) for row in rows]

    def delete_capital(self, capital_id: int) -> bool:
        """Xoá lần ghi nạp nhầm (chỉ dòng ghi chép, không đụng ví FatCat)."""
        with self._tx() as conn:
            return conn.execute("DELETE FROM capital WHERE id = ?", (capital_id,)).rowcount > 0

    def recent_ledger(self, limit: int = 15) -> list[dict]:
        """Các lần tiền vào / ra ví khách, mới nhất trước (nạp, mua, hoàn, admin cộng/trừ)."""
        with self._read() as conn:
            rows = conn.execute(
                """SELECT l.delta, l.balance_after, l.kind, l.ref, l.note, l.created_at, u.username, u.first_name,
                          l.user_id FROM ledger l JOIN users u ON u.user_id = l.user_id
                   ORDER BY l.id DESC LIMIT ?""",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]


_SOLD_SQL = "(SELECT COUNT(*) FROM order_items i WHERE i.order_id = o.id)"
ORDER_GROUPS = {  # nhóm trạng thái của màn «Đơn của shop»: đã giao, đang chờ, hoàn / huỷ
    "d": "o.status IN ('done', 'partial')",
    "w": f"o.status IN ('pending', {', '.join(repr(s) for s in SHOP_OPEN_STATUSES)})",
    "f": "o.status = 'failed'",
}
_SOLD_ORDER_SQL = f"""SELECT o.*, {LISTING_SQL}, {_SOLD_SQL} AS delivered, p.supplier AS supplier, p.upstream_id AS upstream_id,
    (SELECT SUM(e.amount) FROM expenses e WHERE e.order_id = o.id) AS expense,
    u.username AS username, u.first_name AS first_name, u.balance AS balance
    FROM orders o LEFT JOIN products p ON p.id = o.product_id LEFT JOIN users u ON u.user_id = o.user_id"""
_ZERO_TOTALS = {"orders": 0, "revenue": 0, "cost": 0, "cash_in": 0, "handed": 0, "adjust": 0, "expense": 0}


def _sales_summary(conn: sqlite3.Connection, where: str, args: tuple) -> dict[str, int]:
    """Đơn đã giao khớp `where`. Lãi = doanh thu − giá vốn − khoản chi gắn với đơn (giá gốc món shop tự làm ghi ở đó)."""
    row = conn.execute(
        f"""SELECT COUNT(*), SUM({_SOLD_SQL}), SUM(o.total - o.refunded), SUM(COALESCE(o.unit_cost, 0) * {_SOLD_SQL}),
                   SUM((SELECT SUM(e.amount) FROM expenses e WHERE e.order_id = o.id))
            FROM orders o WHERE o.status IN ('done', 'partial') AND {where}""", args).fetchone()
    orders, items, revenue, cost, expense = (int(v or 0) for v in row)
    return {"orders": orders, "items": items, "revenue": revenue, "profit": revenue - cost - expense}


def _utc_iso(local: datetime) -> str:
    return local.astimezone(timezone.utc).isoformat(timespec="seconds")


def _not_in(ids: Iterable[int]) -> tuple[str, tuple[int, ...]]:
    """Mảnh SQL «NOT IN (?, ?)» cho cột user_id; danh sách rỗng → luôn đúng."""
    ids = tuple(int(i) for i in ids)
    return (f"NOT IN ({', '.join('?' * len(ids))})", ids) if ids else ("IS NOT NULL", ())


def _by_customer(admins: Iterable[int]) -> tuple[str, tuple[int, ...]]:
    """Mảnh SQL «đơn `o` là của khách»: khách tự mua, hoặc admin mua hộ (PLAN-295)."""
    not_admin, ids = _not_in(admins)
    return f"(o.user_id {not_admin} OR o.for_customer IS NOT NULL)", ids


def _daily_totals(conn: sqlite3.Connection, start: str, end: str | None, admins: tuple[int, ...] = (),
                  admin_side: bool = False) -> dict[str, dict[str, int]]:
    """{ngày VN "YYYY-MM-DD": đơn, doanh thu, vốn, tiền chuyển vào, admin cộng/trừ tay, khoản chi} trong [start, end).
    Mặc định chỉ tiền của khách (bỏ tài khoản `admins`) + khoản chi; admin_side=True: chỉ tiền tài khoản admin."""
    end = end or "9999"
    not_admin, ids = _not_in(admins)
    by_customer, _ = _by_customer(admins)
    who = f"NOT (user_id {not_admin})" if admin_side else f"user_id {not_admin}"
    out: dict[str, dict[str, int]] = {}

    def add(day: str, **values: int) -> None:
        row = out.setdefault(day, dict(_ZERO_TOTALS))
        for name, value in values.items():
            row[name] += int(value or 0)

    for day, orders, revenue, cost, handed in conn.execute(
        f"""SELECT date(o.created_at, '+7 hours'), COUNT(*), SUM(o.total - o.refunded),
                   SUM(COALESCE(o.unit_cost, 0) * {_SOLD_SQL}),
                   SUM(CASE WHEN o.for_customer IS NOT NULL THEN o.total - o.refunded ELSE 0 END)
            FROM orders o WHERE o.status IN ('done', 'partial') AND o.created_at >= ? AND o.created_at < ?
            AND {'NOT ' if admin_side else ''}{by_customer} GROUP BY 1""", (start, end, *ids)):
        add(day, orders=orders, revenue=revenue, cost=cost, handed=handed)
    for day, amount in conn.execute(
        f"""SELECT date(resolved_at, '+7 hours'), SUM(credited) FROM topups
            WHERE status = 'paid' AND resolved_at >= ? AND resolved_at < ? AND {who} GROUP BY 1""", (start, end, *ids)):
        add(day, cash_in=amount)
    for day, amount in conn.execute(
        f"""SELECT date(created_at, '+7 hours'), SUM(delta) FROM ledger
            WHERE kind = 'adjust' AND created_at >= ? AND created_at < ? AND {who} GROUP BY 1""", (start, end, *ids)):
        add(day, adjust=amount)
    if admin_side:
        return out
    for day, amount in conn.execute(
        """SELECT date(created_at, '+7 hours'), SUM(amount) FROM expenses
           WHERE created_at >= ? AND created_at < ? GROUP BY 1""", (start, end)):
        add(day, expense=amount)
    return out


def _sum_totals(rows: Iterable[dict[str, int]]) -> dict[str, int]:
    total = dict(_ZERO_TOTALS)
    for row in rows:
        for name in total:
            total[name] += row.get(name, 0)
    total["profit"] = total["revenue"] - total["cost"]  # lãi gộp
    total["net"] = total["profit"] - total["expense"]  # lãi ròng sau khoản chi ngoài bot
    return total


def _net_charge(charged: int | None, upstream_refunded: int | None, missing: int, delivered: int) -> int | None:
    """Tổng tiền FatCat giữ lại cho số món đã giao. None = chưa đủ số để ghi chính xác.

    Giao đủ: price là tổng đã trừ. Giao thiếu: price trừ phần FatCat hoàn. Chỉ trả số khi chia hết
    cho số món đã giao, để unit_cost × số món đúng bằng tiền ví mất, không làm tròn."""
    if charged is None or delivered < 1:
        return None
    net = int(charged) if missing == 0 else None
    if missing and upstream_refunded is not None:
        net = int(charged) - int(upstream_refunded)
    if net is None or net < 0 or net % delivered != 0:
        return None
    return net


def _shift_upstream_cache(conn: sqlite3.Connection, delta: int, supplier: str = FATCAT) -> None:
    """Cộng (âm hoặc dương) vào cache ví nguồn. Chưa từng ghi số dư thì không tạo số mới."""
    if not delta:
        return
    funds = _upstream_funds(conn, supplier)
    if funds is None:
        return
    conn.execute("UPDATE state SET value = ? WHERE key = ?", (str(funds + delta), funds_key(supplier)))


def _same_call(row: sqlite3.Row, request_id: str | None) -> bool:
    """Đơn có còn ở đúng lượt gọi vừa bị từ chối không. Bot và API có thể cùng hỏi FatCat một đơn: bên kia đã đổi nguồn
    (mã mới) và đang mua ở đó thì lời từ chối cũ không được hoàn tiền hay đổi nguồn lần nữa (PLAN-271)."""
    return request_id is None or row["upstream_request_id"] == request_id


def _product_supplier(conn: sqlite3.Connection, product_id: int) -> str:
    return conn.execute("SELECT supplier FROM products WHERE id = ?", (product_id,)).fetchone()[0]


def _extra_upstream_id(conn: sqlite3.Connection, supplier: str, ref: str) -> int:
    """upstream_id nội bộ của món nguồn khác FatCat: dùng lại số cũ, món mới lấy số kế tiếp."""
    row = conn.execute("SELECT upstream_id FROM products WHERE supplier = ? AND upstream_ref = ?",
                       (supplier, ref)).fetchone()
    if row:
        return int(row[0])
    last = conn.execute("SELECT MAX(upstream_id) FROM products WHERE upstream_id >= ?", (EXTRA_ID_BASE,)).fetchone()[0]
    return int(last) + 1 if last is not None else EXTRA_ID_BASE


def hidden_key(product_id: int | str) -> str:
    """state: «lúc ẩn|lý do» của món admin đã quyết ẩn."""
    return f"hid:{product_id}"


def _failing(conn: sqlite3.Connection, supplier: str, streak: int = 2, hours: int = 24) -> bool:
    """`streak` đơn gần nhất của nguồn trong `hours` giờ đều hỏng (chưa có đơn nào giao được sau đó)."""
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    rows = conn.execute("SELECT o.status FROM orders o JOIN products p ON p.id = o.product_id WHERE p.supplier = ? "
                        f"AND p.upstream_id IS NOT NULL AND {WALLET_SQL} AND o.status IN ('done', 'failed') AND o.created_at >= ? "
                        "ORDER BY o.id DESC LIMIT ?", (supplier, since, streak)).fetchall()
    return len(rows) == streak and all(r["status"] == "failed" for r in rows)


def _why_hidden(row: sqlite3.Row, note: str | None) -> str:
    if row["fill_for"] is not None:
        return f"nguồn dự phòng của món #{row['fill_for']}"
    if note:
        at, _, why = note.partition("|")
        return why or f"admin ẩn ngày {at[8:10]}/{at[5:7]}"
    if row["upstream_id"] is None:
        return "admin ẩn"
    return "chưa mở bán" if row["upstream_available"] else "nguồn ngừng bán"


def _state_prefix(conn: sqlite3.Connection, prefix: str) -> dict[str, str]:
    rows = conn.execute("SELECT key, value FROM state WHERE key >= ? AND key < ?", (prefix, prefix + "\U0010ffff"))
    return {row["key"]: row["value"] for row in rows}


def _supplier_on(conn: sqlite3.Connection) -> set[str]:
    """Nguồn thêm admin đang bật (state supplier_on:<mã> = 1). FatCat luôn bật."""
    return {k.removeprefix("supplier_on:") for k, v in _state_prefix(conn, "supplier_on:").items() if v == "1"}


def _fill_mains(conn: sqlite3.Connection) -> set[int]:
    try:
        return {row[0] for row in conn.execute("SELECT DISTINCT fill_for FROM products WHERE fill_for IS NOT NULL")}
    except sqlite3.OperationalError:  # web đọc DB trước khi bot chạy migrate
        return set()


def _backups(conn: sqlite3.Connection, main_id: int) -> list[Product]:
    return [_product(row) for row in conn.execute(
        f"SELECT p.*, {STOCK_SQL} FROM products p WHERE p.fill_for = ? ORDER BY p.id", (main_id,))]


def _source(product: Product, main_id: int) -> fill.Source:
    return fill.Source(product.id, product.supplier, product.cost, product.stock,
                       product.available and product.upstream_id is not None, product.max_quantity, product.id != main_id)


def _margin_override(conn: sqlite3.Connection, main_id: int) -> int | None:
    row = conn.execute("SELECT value FROM state WHERE key = ?", (fill.MARGIN_KEY.format(main_id),)).fetchone()
    return int(row["value"]) if row and str(row["value"]).isdigit() else None


def _fill_margin(conn: sqlite3.Connection, main: Product) -> int:
    return fill.floor(main.price, _margin_override(conn, main.id))


def _sources(conn: sqlite3.Connection, main: Product) -> list[fill.Source]:
    return [_source(p, main.id) for p in (main, *(b for b in _backups(conn, main.id) if fill.covers(main.name, b.name)))]


def _reserves(conn: sqlite3.Connection) -> dict[int, int]:
    """{món nguồn ngoài: số hàng dự trữ còn} (PLAN-267)."""
    return {row[0]: row[1] for row in conn.execute(
        "SELECT s.product_id, COUNT(*) FROM stock_items s JOIN products p ON p.id = s.product_id "
        "WHERE s.status = 'available' AND p.upstream_id IS NOT NULL GROUP BY s.product_id")}


def _reserve_ids(conn: sqlite3.Connection, main: Product) -> list[int]:
    """Món có hàng dự trữ dùng được cho món chính: chính nó và nguồn dự phòng bảo hành không ngắn hơn (như PLAN-258)."""
    if main.upstream_id is None or main.fill_for is not None or main.contact_only:
        return []
    return [main.id, *(b.id for b in _backups(conn, main.id) if fill.covers(main.name, b.name))]


def _reserve_rows(conn: sqlite3.Connection, main: Product, quantity: int) -> list[sqlite3.Row]:
    """`quantity` món dự trữ cũ nhất; không đủ thì [] (một đơn chỉ lấy ở một nơi)."""
    ids = _reserve_ids(conn, main)
    if not ids:
        return []
    rows = conn.execute(f"SELECT id, product_id, cost FROM stock_items WHERE status = 'available' AND product_id IN "
                        f"({','.join('?' * len(ids))}) ORDER BY id LIMIT ?", (*ids, quantity)).fetchall()
    return rows if len(rows) == quantity else []


def _mean_cost(rows: list[sqlite3.Row]) -> int:
    return -(-sum(row["cost"] or 0 for row in rows) // len(rows))


def _reserve_cost(conn: sqlite3.Connection, main: Product, quantity: int) -> int | None:
    """Giá vốn 1 món nếu giao đơn này từ hàng dự trữ (làm tròn lên); None = không đủ hàng dự trữ."""
    rows = _reserve_rows(conn, main, quantity)
    return _mean_cost(rows) if rows else None


def _take_reserve(conn: sqlite3.Connection, main: Product, quantity: int, order_id: int,
                  vet: frozenset[int] = frozenset(), checked: frozenset[int] = frozenset()) -> int | None:
    """Lấy hàng dự trữ cho đơn, trong giao dịch của bên gọi. Trả giá vốn 1 món; None = không đủ, chưa lấy gì."""
    rows = _reserve_rows(conn, main, quantity)
    if not rows:
        return None
    unchecked = [row["id"] for row in rows if row["product_id"] in vet and row["id"] not in checked]
    if unchecked:
        raise StoreError("check_reserve", ids=unchecked)
    now = utcnow()
    conn.executemany("UPDATE stock_items SET status = 'sold', order_id = ?, sold_at = ? WHERE id = ?",
                     [(order_id, now, row["id"]) for row in rows])
    conn.execute("INSERT INTO order_items(order_id, content) SELECT ?, content FROM stock_items WHERE order_id = ? ORDER BY id",
                 (order_id, order_id))
    return _mean_cost(rows)


def _promos(conn: sqlite3.Connection) -> dict[int, tuple[str, str]]:
    """{món: (mức, lúc hết)} của các khuyến mãi còn giờ (PLAN-268)."""
    now = utcnow()
    found = {}
    for key, value in _state_prefix(conn, PROMO_KEY).items():
        code, _, until = value.partition("|")
        if until > now:
            found[int(key.removeprefix(PROMO_KEY))] = (code, until)
    return found


def _with_promo(product: Product, promos: dict[int, tuple[str, str]]) -> Product:
    promo = promos.get(product.id)
    if promo is None or product.regular_price is not None:
        return product
    price = promo_price(product, promo[0])
    if price >= product.price:  # giá thường đã thấp bằng / hơn mức khuyến mãi: coi như không khuyến mãi
        return product
    return replace(product, price=price, regular_price=product.price, promo_until=promo[1])


def _fee(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT value FROM state WHERE key = ?", (FEE_KEY,)).fetchone()
    return fee_of(row["value"]) if row else 0


def _shown(conn: sqlite3.Connection, product: Product, mains: set[int] | None = None,
           reserves: dict[int, int] | None = None, promos: dict[int, tuple[str, str]] | None = None, fee: int | None = None) -> Product:
    """Món như khách thấy: giá khuyến mãi nếu đang có, tồn kho = nhiều nhất một nơi giao được (một nguồn, hoặc hàng dự
    trữ PLAN-267), còn bán nếu một nơi còn bán."""
    product = _with_promo(product, _promos(conn) if promos is None else promos)
    if product.upstream_id is None or product.fill_for is not None:
        return product
    extra = small_order_extra(product.regular_price or product.price, product.cost, _fee(conn) if fee is None else fee)
    if extra:
        product = replace(product, small_extra=extra)
    if product.id in (_fill_mains(conn) if mains is None else mains):
        sources, margin, on = _sources(conn, product), _fill_margin(conn, product), _supplier_on(conn)
        stock = fill.shown_stock(sources, product.price, margin, on)
        funds = {s.supplier: _upstream_funds(conn, s.supplier) for s in sources}
        best = fill.pick(sources, product.price, margin, 1, on, funds)
        product = replace(product, stock=stock, available=product.available or stock > 0,
                          fill_supplier=best.supplier if best else None, fill_cost=best.cost if best else None)
    reserves = _reserves(conn) if reserves is None else reserves
    kept = sum(reserves.get(i, 0) for i in _reserve_ids(conn, product)) if reserves else 0
    return replace(product, stock=max(product.stock, kept), available=True, reserve=kept) if kept else product


def _pick_source(conn: sqlite3.Connection, main: Product, quantity: int, skip: set[int] = frozenset()) -> Product | None:
    """Món (nguồn) sẽ lấy hàng cho đơn. Món không có nguồn dự phòng: chính nó."""
    if main.upstream_id is None or main.id not in _fill_mains(conn):
        return None if main.id in skip else main
    sources, on = _sources(conn, main), _supplier_on(conn)
    funds = {s.supplier: _upstream_funds(conn, s.supplier) for s in sources}
    chosen = fill.pick(sources, main.price, _fill_margin(conn, main), quantity, on, funds, skip)
    return None if chosen is None else _load_product(conn, chosen.product_id)


def _toss() -> bool:
    """Tung đồng xu 50/50 (tách hàm để test thay được)."""
    return bool(secrets.randbelow(2))


def _api_ready(conn: sqlite3.Connection, src: Product, quantity: int) -> bool:
    """Nguồn API giao được NGAY: còn hàng, ví nguồn đủ, không kẹt. Dùng để trộn random với hàng dự trữ,
    không bao giờ bắt khách chờ nạp ví trong khi đang có dự trữ."""
    if src.upstream_id is None:
        return src.stock >= quantity  # món tự nhập kho: không đụng ví nguồn
    if not src.available or src.stock < quantity:
        return False
    if src.supplier == FATCAT and vendor_hold(conn):
        return False
    if src.cost:
        funds = _upstream_funds(conn, src.supplier)
        if funds is not None and funds < src.cost * quantity:
            return False
    return True


def _dearer(conn: sqlite3.Connection, main: Product, price: int) -> set[int]:
    """Các nguồn của món có giá vốn cao hơn `price`."""
    return {s.product_id for s in _sources(conn, main) if s.cost is not None and s.cost > price}


def _own_price(conn: sqlite3.Connection, user_id: int, product_id: int) -> int | None:
    """Giá riêng còn dùng được của khách cho món. Loại «một đơn» hết khi khách đã có đơn (không hỏng) đặt sau đó."""
    row = conn.execute("SELECT value FROM state WHERE key = ?", (f"{OWN_KEY}{user_id}:{product_id}",)).fetchone()
    if row is None:
        return None
    data = json.loads(row["value"])
    if data.get("once") and conn.execute(
            "SELECT 1 FROM orders o JOIN products p ON p.id = o.product_id WHERE o.user_id = ? AND o.id > ? "
            "AND o.status != 'failed' AND o.source = 'bot' AND ? IN (p.id, p.fill_for) LIMIT 1",
            (user_id, data.get("after", 0), product_id)).fetchone():
        return None
    return int(data["price"])


def _promised(conn: sqlite3.Connection, product: Product, quantity: int, own: int | None, coupon: str | None,
              level: str | None, locked: int | None = None) -> int | None:
    """Giá shop đã hứa riêng cho đơn này (giá riêng, mã của đúng món): ưu tiên nguồn có vốn không cao hơn giá đó."""
    found = _coupon(conn, coupon) if coupon else None
    if found is not None and found.only:
        off = locked or (coupon_price(product, quantity, level) if level else None)
        own = min(x for x in (own, off) if x) if own or off else None
    return own


def _source_for(conn: sqlite3.Connection, raw: Product, quantity: int, toss: bool = True,
                cap: int | None = None) -> tuple[Product | None, bool, int | None]:
    """(nơi lấy hàng cho đơn, có phải hàng dự trữ không, giá vốn dùng để tính giá bán). PLAN-267: ưu tiên dự trữ.
    Khi cả dự trữ lẫn một nguồn API giao được ngay đều có, trộn ngẫu nhiên 50/50 cho mỗi đơn. Lúc đó giá bán tính theo
    giá vốn cao hơn trong hai nơi: khách thấy một giá dù đồng xu ra bên nào (PLAN-271).
    `cap`: giá đã hứa với khách, bỏ qua nguồn vốn cao hơn; không còn nguồn nào khác thì xét lại mọi nguồn."""
    skip = _dearer(conn, raw, cap) if cap else set()
    if skip and _pick_source(conn, raw, quantity, skip) is None:
        skip = set()
    reserve_cost = _reserve_cost(conn, raw, quantity)
    if reserve_cost is None:
        src = _pick_source(conn, raw, quantity, skip)
        return src, False, src.cost if src else None
    basis = reserve_cost
    api = _pick_source(conn, raw, quantity, skip)
    # nguồn đắt hơn giá niêm yết thì không trộn: lấy ở đó là khách phải trả quá giá đang thấy
    if api is not None and (api.cost or 0) <= raw.price and _api_ready(conn, api, quantity):
        basis = max(min(reserve_cost, raw.price), api.cost or 0)
        if toss and _toss():
            return api, False, basis
    return replace(raw, cost=reserve_cost, stock=quantity), True, basis


def _ctv_bps(conn: sqlite3.Connection, user_id: int) -> int:
    row = conn.execute("SELECT ctv_bps FROM users WHERE user_id = ?", (user_id,)).fetchone()
    return row["ctv_bps"] if row else 0


def _sale_unit(product: Product, cost: int | None, from_stock: bool, quantity: int, discount_bps: int, ctv: int,
               level: str | None, own: int | None = None) -> tuple[int, int, int]:
    """(giá 1 món khách trả, giá nếu không có mã giảm giá, giá sàn). Khuyến mãi, CTV, đại lý, mã, giá riêng: lấy giá
    thấp nhất."""
    unit = min(reseller_price(product, discount_bps), ctv_price(replace(product, cost=cost), ctv))
    if own is not None:
        unit = min(unit, max(own, product.shop_cost or 0))
    # Không bán dưới giá vốn; hàng dự trữ mua lúc nguồn đắt thì vẫn không vượt giá niêm yết khách đang thấy.
    floor = (min(cost, product.price) if from_stock else cost) if cost else 0
    full = max(unit, floor)
    return (min(full, max(coupon_price(product, quantity, level), floor)) if level else full), full, floor


def _hours_ahead(hours: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat(timespec="seconds")


def _coupon(conn: sqlite3.Connection, code: str) -> Coupon | None:
    row = conn.execute("SELECT value FROM state WHERE key = ?", (f"{COUPON_KEY}{code}",)).fetchone()
    if row is None:
        return None
    done, given = conn.execute("SELECT COUNT(*), COALESCE(SUM(coupon_off), 0) FROM orders "
                               "WHERE coupon = ? AND status != 'failed'", (code,)).fetchone()
    held = conn.execute("SELECT COUNT(*) FROM topups WHERE coupon = ? AND status = 'pending'", (code,)).fetchone()[0]
    return Coupon(code, **json.loads(row["value"]), used=done + held, given=given)


def _coupon_level(conn: sqlite3.Connection, code: str, user_id: int, product_id: int | None, own_qr: bool) -> str:
    """Mức giảm nếu khách này dùng được mã, không thì StoreError. `own_qr`: tính cả mã QR đang chờ của chính khách
    (lúc mua thật); chỉ xem giá thì không, để khách mở lại được đúng QR đó."""
    coupon = _coupon(conn, code)
    if coupon is None:
        raise StoreError("coupon_bad")
    if coupon.stopped or coupon.until <= utcnow():
        raise StoreError("coupon_expired")
    if coupon.only not in (None, product_id):
        raise StoreError("coupon_other")
    if conn.execute("SELECT 1 FROM orders WHERE coupon = ? AND user_id = ? AND status != 'failed'", (code, user_id)).fetchone():
        raise StoreError("coupon_used")
    mine = conn.execute("SELECT COUNT(*) FROM topups WHERE coupon = ? AND user_id = ? AND status = 'pending'",
                        (code, user_id)).fetchone()[0]
    if mine and own_qr:
        raise StoreError("coupon_held")
    if coupon.used - mine >= coupon.max_uses:
        raise StoreError("coupon_out")
    return coupon.level


def _coupon_kept(conn: sqlite3.Connection, code: str, user_id: int) -> bool:
    """Lượt mã mà QR đã giữ có còn không. QR trả đúng hạn thì luôn còn (kể cả mã vừa hết hạn); QR đã huỷ rồi mới trả
    thì lượt có thể đã về tay khách khác, hoặc chính khách này đã dùng mã ở đơn khác."""
    coupon = _coupon(conn, code)
    mine = conn.execute("SELECT 1 FROM orders WHERE coupon = ? AND user_id = ? AND status != 'failed'", (code, user_id)).fetchone()
    return coupon is not None and mine is None and coupon.used < coupon.max_uses


def _funded(conn: sqlite3.Connection, src: Product, quantity: int) -> bool:
    funds = _upstream_funds(conn, src.supplier)
    return funds is None or not src.cost or funds >= src.cost * quantity


def _most_one_source(conn: sqlite3.Connection, main: Product) -> int:
    return fill.shown_stock(_sources(conn, main), main.price, _fill_margin(conn, main), _supplier_on(conn))


def _upstream_funds(conn: sqlite3.Connection, supplier: str = FATCAT) -> int | None:
    row = conn.execute("SELECT value FROM state WHERE key = ?", (funds_key(supplier),)).fetchone()
    return int(row["value"]) if row and str(row["value"]).lstrip("-").isdigit() else None


def _balance(conn: sqlite3.Connection, user_id: int) -> int:
    row = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        raise StoreError("user_not_found")
    return int(row["balance"])


def _move_money(conn: sqlite3.Connection, user_id: int, delta: int, kind: str, ref: str, note: str) -> int:
    balance = _balance(conn, user_id) + delta
    if balance < 0:
        raise StoreError("insufficient_balance", need=-delta, balance=balance - delta)
    conn.execute("UPDATE users SET balance = ? WHERE user_id = ?", (balance, user_id))
    conn.execute(
        "INSERT INTO ledger(user_id, delta, balance_after, kind, ref, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (user_id, delta, balance, kind, ref, note, utcnow()),
    )
    return balance


def _mark_shop_delivered(conn: sqlite3.Connection, row: sqlite3.Row) -> None:
    conn.executemany("INSERT INTO order_items(order_id, content) VALUES (?, ?)",
                     [(row["id"], SHOP_DONE_ITEM)] * row["quantity"])


def _stock(conn: sqlite3.Connection, product_id: int) -> int:
    return int(conn.execute(
        "SELECT COUNT(*) FROM stock_items WHERE product_id = ? AND status = 'available'", (product_id,)
    ).fetchone()[0])


def _user(row: sqlite3.Row) -> User:
    return User(row["user_id"], row["username"], row["first_name"], row["balance"], bool(row["notify_off"]),
                row["ctv_bps"])


def _product(row: sqlite3.Row) -> Product:
    return Product(row["id"], row["name"], row["description"], row["price"], bool(row["active"]), row["stock"],
                   row["upstream_id"], row["upstream_cost"], row["upstream_max"], bool(row["upstream_available"]),
                   bool(row["contact_only"]), shop_cost=row["shop_cost"],
                   # web đọc DB trước khi bot chạy migrate thì chưa có hai cột này
                   supplier=row["supplier"] if "supplier" in row.keys() else FATCAT,
                   upstream_ref=row["upstream_ref"] if "upstream_ref" in row.keys() else None,
                   ctv_rule=row["ctv_rule"] if "ctv_rule" in row.keys() else None,
                   contact_note=row["contact_note"] if "contact_note" in row.keys() else None,
                   pay_later=bool(row["pay_later"]) if "pay_later" in row.keys() else False,
                   fill_for=row["fill_for"] if "fill_for" in row.keys() else None,
                   needs=row["needs"] if "needs" in row.keys() else None)


def desc_source_key(product_id: int) -> str:
    """Mô tả gốc của nguồn lúc viết bản dịch, xem `translate_description`."""
    return f"desc_src:{int(product_id)}"


def desc_own_key(product_id: int) -> str:
    """Cờ «admin đã tự sửa mô tả món này» (đồng bộ nguồn không ghi đè)."""
    return f"desc_own:{int(product_id)}"


def _load_product(conn: sqlite3.Connection, product_id: int) -> Product | None:
    row = conn.execute(f"SELECT p.*, {STOCK_SQL} FROM products p WHERE p.id = ?", (product_id,)).fetchone()
    return _product(row) if row else None


def _new_order_code(conn: sqlite3.Connection) -> str:
    while True:
        code = "AIS-" + "".join(secrets.choice(ORDER_CODE_CHARS) for _ in range(4))
        if conn.execute("SELECT 1 FROM orders WHERE code = ?", (code,)).fetchone() is None:
            return code


def _order(row: sqlite3.Row, **extra) -> Order:
    # Khách / đại lý thấy món chính; cột orders.product_id giữ món (nguồn) đã thật sự lấy hàng (PLAN-258).
    listing = row["listing_id"] if "listing_id" in row.keys() and row["listing_id"] is not None else row["product_id"]
    return Order(row["id"], row["user_id"], listing, row["product_name"], row["quantity"],
                 row["unit_price"], row["total"], row["source"], row["created_at"], status=row["status"],
                 refunded=row["refunded"], note=row["note"],
                 waiting_funds=bool(row["waiting_funds"]) if "waiting_funds" in row.keys() else False,
                 upstream_order_id=row["upstream_order_id"] if "upstream_order_id" in row.keys() else None,
                 client_ref=row["client_ref"] if "client_ref" in row.keys() else None,
                 ctv_bps=row["ctv_bps"] if "ctv_bps" in row.keys() else 0,
                 coupon=row["coupon"] if "coupon" in row.keys() else None,
                 coupon_off=row["coupon_off"] if "coupon_off" in row.keys() else 0,
                 code=row["code"] if "code" in row.keys() else None,
                 customer_input=row["customer_input"] if "customer_input" in row.keys() else None,
                 for_customer=row["for_customer"] if "for_customer" in row.keys() else None, **extra)


def _sold_order(row: sqlite3.Row) -> SoldOrder:
    known = row["unit_cost"] is not None or row["expense"] is not None
    return SoldOrder(
        _order(row),
        None if row["balance"] is None else User(row["user_id"], row["username"], row["first_name"], row["balance"]),
        (row["unit_cost"] or 0) * row["delivered"] + (row["expense"] or 0) if known else None,
        (row["supplier"] or FATCAT) if row["upstream_id"] is not None else None, bool(row["from_stock"]))


def _load_order(conn: sqlite3.Connection, order_id: int, replayed: bool = False) -> Order:
    row = conn.execute(f"SELECT o.*, {LISTING_SQL} FROM orders o WHERE o.id = ?", (order_id,)).fetchone()
    items = [r["content"] for r in conn.execute("SELECT content FROM order_items WHERE order_id = ? ORDER BY id", (order_id,))]
    return _order(row, items=items, balance_after=_balance(conn, row["user_id"]), replayed=replayed)


def _topup(row: sqlite3.Row) -> Topup:
    return Topup(row["id"], row["user_id"], row["code"], row["amount"], row["credited"], row["status"], row["created_at"],
                 row["intent_product_id"], row["intent_quantity"],
                 row["intent_unit_price"] if "intent_unit_price" in row.keys() else None,
                 row["resolved_by"] if "resolved_by" in row.keys() else None,
                 row["resolved_at"] if "resolved_at" in row.keys() else None,
                 row["coupon"] if "coupon" in row.keys() else None,
                 row["intent_extra"] if "intent_extra" in row.keys() else 0)


def _load_key(conn: sqlite3.Connection, key_id: int) -> ApiKey | None:
    row = conn.execute(
        """SELECT k.*, u.username, u.first_name FROM api_keys k JOIN users u ON u.user_id = k.user_id
           WHERE k.id = ?""",
        (key_id,),
    ).fetchone()
    if row is None:
        return None
    label = f"@{row['username']}" if row["username"] else (row["first_name"] or str(row["user_id"]))
    return ApiKey(row["id"], row["user_id"], row["prefix"], row["discount_bps"], bool(row["active"]),
                  row["created_at"], row["last_used_at"], label)

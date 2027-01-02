"""Bảng SQLite và các bước nâng cấp."""

from __future__ import annotations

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

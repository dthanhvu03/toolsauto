"""SQLite của bot bán hàng. Mọi thay đổi tiền và kho đi qua một giao dịch BEGIN IMMEDIATE.

Bot Telegram và API đại lý là hai tiến trình dùng chung file này, nên mỗi thao tác mở kết nối riêng
(WAL + busy_timeout) thay vì giữ một kết nối dài.

Code nằm ở store/repo/, chia theo việc; nơi khác gọi qua file này.
"""

from store.repo.core import Core
from store.repo.models import (
    AUTO_CAPITAL_BY, AUTO_REFUND_NOTE, ApiKey, CAMPAIGN_CODE_RE, CAMPAIGN_FIELDS, CAMPAIGN_MAX, CAMPAIGN_VALUE_RE,
    COUPON_KEY, Coupon, FUNDS_MIN_DELTA, FUNDS_QUIET_SEC, HIDDEN_BY_ADMIN, ICT, KEY_PREFIX, LISTING_SQL, MADE,
    MAX_OFF_BPS, NAME_CODE_MATCH_DAYS, ORDER_CODE_CHARS, ORDER_CODE_RE, ORDER_SUPPLIER_SQL, OWN_KEY, Order,
    OwnPrice, PAID_OUTSIDE_NOTE, PROMO_KEY, Product, PurchaseJob, SHOP_DONE_ITEM, SHOP_OPEN_STATUSES,
    SHOP_REFUND_NOTE, STOCK_SQL, SoldOrder, StoreError, TOPUP_CODE_RE, TOPUP_SCAN_RE, Topup, UNOPENED_TOLD, UNPAID,
    User, WALLET_SQL, WRITE_OFF_NOTE, clean_lines, coupon_price, ctv_price, desc_own_key, desc_source_key, for_ctv,
    for_own, hash_key, logger, promo_price, reseller_price, unit_price, utcnow, without_promo,
)
from store.repo.money import Money
from store.repo.orders import Orders
from store.repo.products import Products
from store.repo.purchases import Purchases
from store.repo.stock import Stock
from store.repo.topups import Topups
from store.repo.users import Users


class StoreRepository(Users, Products, Stock, Orders, Purchases, Topups, Money, Core):
    """Cửa duy nhất vào SQLite của bot bán hàng."""

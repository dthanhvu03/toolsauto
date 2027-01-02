"""Câu chữ bot bán hàng. Mọi chuỗi do người dùng/admin nhập đều đi qua esc() trước khi vào HTML.

Câu chữ nằm ở store/texts/, chia theo màn; nơi khác gọi qua file này (`from store import messages as msg`).
"""

from store.texts.alerts import (
    NOTICE_MAX, admin_after_credit_failed, admin_broadcast_done, admin_callback_request, admin_delivery_failed,
    admin_extra_stuck, admin_low_funds, admin_name_amount_mismatch, admin_new_user, admin_notice,
    admin_notice_confirm, admin_notice_done, admin_rebuy_confirm, admin_sale, admin_sepay_full, admin_sepay_manual,
    admin_sold_out, admin_supplier_refund_confirm, admin_topup, admin_topup_button, admin_unclear,
    admin_unmatched_transfer, admin_unreadable_transfer, admin_upstream_rejected, admin_upstream_stuck,
    admin_waiting_cancelled, admin_waiting_expired, admin_waiting_funds, admin_working_late, ask_admin_notice,
    ask_supply, topup_outcome,
)
from store.texts.common import (
    ADMIN_COMMANDS, BOT_COMMANDS, BRANDS, BUTTON_NAME_MAX, Brand, CATEGORIES, CTV_MAX_BPS, CUSTOM_EMOJI_RE,
    CUSTOM_ICONS, Category, DEFAULT_ICON, GROUP_FROM, INLINE_ITEMS_MAX_CHARS, INLINE_ITEM_MAX_CHARS, MENU_ACCOUNT,
    MENU_ADMIN, MENU_OLD, MENU_ORDERS, MENU_PLACEHOLDER, MENU_SHOP, MENU_SUPPORT, PREVIEW_MAX_ROWS, PRICE_CHANGED,
    brand_of, button_icon, by_category, category_of, ctv_tag, error_text, esc, icon, icon_id, ict_time, local_time,
    markup_label, nice_name, parse_amount, parse_percent, percent, sellable, short_name, short_warranty, user_link,
    vnd, warranty,
)
from store.texts.ctv import (
    ASK_ADJUST, ASK_CTV_TIER, ASK_DISCOUNT, CTV_ASK_LEVEL, CTV_ASK_WHO, CTV_ENDED, CTV_MAX_TIERS, CTV_PRESETS,
    CTV_PRODUCT_PRESETS, CTV_REJECTED, CTV_REQUEST_SENT, CTV_REQUEST_WAIT, CTV_TIER_ORDER, admin_ctv,
    admin_ctv_list, admin_ctv_product, admin_ctv_products, admin_ctv_raised, admin_ctv_request, admin_ctv_tiers,
    admin_key, admin_key_blocks, admin_key_button, ask_ctv_price, ctv_button, ctv_floor, ctv_product_button,
    ctv_raised, ctv_rule_label, ctv_welcome, key_granted, next_tier, parse_ctv_rule, parse_tier, tier_button,
    tier_for,
)
from store.texts.money import (
    ASK_CAPITAL, ASK_EXPENSE, ASK_FIND_ORDER, ASK_HOURS, CASHFLOW_PERIODS, ORDER_GROUP_LABELS, SupplierStat,
    admin_auto_capital, admin_capital, admin_capital_hub, admin_cashflow, admin_ctv_orders, admin_customers_hub,
    admin_expenses, admin_finance_hub, admin_goods_hub, admin_home, admin_hours, admin_ledger, admin_orders_found,
    admin_sold_order, admin_sold_orders, ask_capital, ask_delete_capital, ask_delete_expense, cashflow_period_title,
    confirm_delete, parse_capital, parse_expense,
)
from store.texts.orders import (
    FOR_CUSTOMER_MAX, FOR_CUSTOMER_NONAME, ORDER_SLOW_TOAST, admin_debt_paid, admin_debt_write_off_confirm,
    admin_shop_order, admin_shop_orders, admin_shop_refund_confirm, admin_unpaid_cancel_confirm, ask_customer_input,
    ask_for_customer, ask_quantity, code_line, confirm_buy, for_customer_button, for_customer_dropped,
    for_customer_orders, for_customer_saved, for_customer_text, guide_button, items_fit_inline, order_button,
    order_debt_paid, order_done, order_failed, order_guide, order_items, order_shop, order_shop_closed, order_slow,
    order_unpaid, order_waiting, order_waiting_funds, orders_list, pay_debt_button,
)
from store.texts.products import (
    ADMIN_ICONS, ASK_FILL_MARGIN, ASK_FIND, ASK_GRANT, ASK_MARKUP, ASK_NEW_PRODUCT, ASK_PRICE, ASK_SHOP_COST,
    EDIT_LABELS, EDIT_MAX, ICON_NOT_FOUND, PRODUCT_FILTERS, UNOPENED_MAX, admin_fill, admin_fill_pairs,
    admin_icon_button, admin_markup, admin_price_alert, admin_price_issues, admin_product, admin_product_button,
    admin_product_list, admin_product_markup, admin_sales_hub, admin_settings, admin_supplier, admin_sync_all,
    admin_unopened, admin_unopened_done, apply_edit, ask_edit_text, ask_icon, ask_markup, ask_stock, edit_text_done,
    edit_value, fee_changed, fee_note, flow_lines, icon_saved, list_product_button, margin, markup_applied,
    markup_button, markup_preview, reserve_age, reserve_dead, reserve_empty, reserve_expired, reserve_imported,
    reserve_line, reserve_overview, reserve_refused, reserve_stopped, reserve_unchecked, stock_progress,
    supplier_button,
)
from store.texts.promos import (
    ASK_COUPON, ASK_COUPON_ITEM, ASK_NEW_COUPON, BULK_PRESETS, COUPON_BUTTON, COUPON_MAX_DAYS, COUPON_MAX_USES,
    COUPON_RE, COUPON_TAKEN, DEAR_SOURCE_NOTE, PROMO_HOURS, PROMO_PRESETS, admin_bulk_promo, admin_coupon,
    admin_coupon_confirm, admin_coupons, admin_item_coupon_confirm, admin_own, admin_own_confirm, admin_own_list,
    admin_promo, admin_promo_confirm, admin_promo_hub, admin_promo_time, admin_quick_note, ask_bulk_promo,
    ask_own_price, ask_own_who, ask_promo, ask_sell_price, bulk_promo_announcement, bulk_restock_announcement,
    coupon_applied, coupon_button, coupon_code, coupon_level, coupon_level_ok, coupon_state, own_button,
    own_price_error, own_price_told, parse_coupon, parse_promo, promo_announcement, promo_code_ok, promo_ended,
    promo_error, promo_hours, restock_announcement, sell_price_floor, source_costs,
)
from store.texts.shop import (
    ASK_CONTACT_BUTTON, ASK_CONTACT_LINE, ASK_OK_LATER, ASK_SENT, ASK_STOCK_BUTTON, BUY_NOTE, BY_HAND,
    CALLBACK_ALREADY, CALLBACK_DONE, CONTACT_BUTTON, CONTACT_NOTE, CONTACT_NOTE_LATER, DESCRIPTION_FOLD, FIND_MAX,
    LOW_STOCK, NOTIFY_OFF_DONE, OPEN_LATER_BUTTON, READ_ALERT, READ_BUTTON, SEARCH_MAX, WAITING_BUTTON, WAIT_BUTTON,
    WAIT_DROPPED, WAIT_SAVED, WAKE_BUTTON, WAKE_OPEN, WAKE_SAVED, admin_found, ask_contact_text, ask_stock_admin,
    ask_stock_answer, back_in_stock, bulk_price, buy_note, buy_one_button, buyer_price, category_button,
    category_list, contact_detail, contact_note, contact_text, ctv_note, description_block, find_products,
    found_product_button, home, instead_button, needs_note, price_line, price_tag, product_button, product_detail,
    promo_off, search, search_result, shop_closed, shop_list, standin_closed, standin_decided, standin_opened,
    support, twin_tags, upsell_button, upsell_report, upsell_switch, welcome,
)
from store.texts.wallet import (
    TOPUP_CANCELLED_BY_USER, TOPUP_MANUAL_HOURS, TOPUP_UNAVAILABLE, TOPUP_VALID_MIN, account, ask_topup_amount,
    balance_adjusted, topup_credited, topup_expired, topup_instructions, topup_menu, topup_pending_exists,
)

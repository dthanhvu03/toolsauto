"""Cấu hình bot bán hàng. Đọc biến STORE_* trong .env (riêng affiliate Flash Sale lấy SHOPEE_AFFILIATE_ID khi thiếu).

Tên shop, địa chỉ API, tên miền trang chủ và username hai bot nằm ở đây.
File tunnel Cloudflare là cửa máy, sửa riêng khi đổi tên miền.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import brand
from dotenv import load_dotenv


# Tên shop, tên miền, tên bot, link Zalo: khai trong .env, đọc qua apps/brand.py (PLAN-297).
DEFAULT_STORE_BOT_USERNAME = brand.STORE_BOT
DEFAULT_CASHBOT_USERNAME = brand.CASHBACK_BOT
DEFAULT_CASHBOT_ZALO_URL = brand.CASHBACK_ZALO_URL
DEFAULT_FLASH_BRIDGE_URL = "http://192.168.112.1:9224"
DEFAULT_RESERVE_DIR = "/mnt/d/AI-Store-Du-Tru"  # D:\\AI-Store-Du-Tru trên Windows (PLAN-267)
DEFAULT_MUSE_CHECK_PRODUCTS = "55"  # MUSE AI TK TRẮNG
DEFAULT_SITE_GA4_ID = "G-YMJCXVCWQY"
DEFAULT_SITE_HOSTS = brand.SITE_HOSTS


def _bridge_url(raw: str | None) -> str:
    """Cầu nối shopee-mcp cho giá Flash: trống thì mặc định, «off» tắt, chỉ nhận http(s)."""
    value = (raw or "").strip()
    if value.lower() == "off":
        return ""
    return value if value.startswith(("http://", "https://")) else DEFAULT_FLASH_BRIDGE_URL


def _zalo_url(raw: str | None) -> str:
    """Link bot Zalo; trống thì mặc định, «off» tắt, link lạ (không phải https://zalo.me/) bỏ qua."""
    return brand.zalo_url(raw, DEFAULT_CASHBOT_ZALO_URL)


def _reserve_dir(raw: str | None) -> str:
    """Thư mục hàng dự trữ; trống thì mặc định, «off» tắt."""
    value = (raw or "").strip()
    return "" if value.lower() == "off" else value or DEFAULT_RESERVE_DIR


def telegram_url(username: str) -> str:
    name = username.strip().lstrip("@")
    return f"https://t.me/{name}" if name else ""


class ConfigError(Exception):
    def __init__(self, missing: list[str]):
        self.missing = missing
        super().__init__("Thiếu hoặc sai cấu hình: " + ", ".join(missing))


@dataclass(frozen=True)
class BankAccount:
    bin_code: str
    account_no: str
    owner: str
    bank_name: str


@dataclass(frozen=True)
class Settings:
    bot_token: str
    admin_ids: frozenset[int]
    db_path: str = "./storage/data/store.sqlite"
    shop_name: str = "Store"
    # Kênh đăng "HÀNG MỚI VỀ": @tenkenh hoặc -100…; trống thì không đăng.
    channel_id: str | None = None
    bank: BankAccount | None = None
    min_topup_vnd: int = 10_000
    # Mức giảm mặc định cho khóa API đại lý, đơn vị 1/10000 (200 = 2%).
    reseller_discount_bps: int = 200
    api_public_url: str = ""
    api_host: str = "127.0.0.1"
    api_port: int = 8091
    # Khóa webhook SePay (Authorization: Apikey …). Trống thì tắt tự cộng tiền nạp.
    sepay_webhook_key: str | None = None
    # Gói SePay miễn phí 50 giao dịch tiền vào mỗi tháng, vượt thì tính phí: đủ số này thì bot ngừng tự cộng, admin bấm ✅.
    sepay_monthly_limit: int = 50
    sepay_reset_day: int = 1  # ngày trong tháng SePay tính lại hạn mức (giờ VN)
    max_order_quantity: int = 100
    # Liên hệ hỗ trợ hiện ở ☎️ Hỗ trợ. Trống thì dùng @username của admin.
    support_telegram: str = ""
    support_zalo: str = ""
    # Nguồn hàng FatCat Store. Không có khóa thì bot chỉ bán hàng tự nhập kho.
    fatcat_api_key: str | None = None
    fatcat_api_url: str = "https://api.fatcatstore.click"
    # Mức FatCat giảm cho khóa đại lý. Giá bán = giá FatCat cho mình ÷ (1 − mức này) = giá lẻ bên FatCat.
    fatcat_discount_bps: int = 200
    # Nguồn hàng thứ hai (PLAN-230). Có khoá vẫn tắt tới khi admin bật trong bot: Hàng hoá → TunoShop.
    tuno_api_key: str | None = None
    tuno_api_url: str = "https://tunoshop.site/api/v1"
    # Nguồn hàng thứ ba TP — bot.zero4h.com (PLAN-257), cũng tắt tới khi admin bật: Hàng hoá → TP.
    tp_api_key: str | None = None
    tp_api_url: str = "https://bot.zero4h.com/api/v1"
    # Nguồn hàng thứ tư MITA — canboso.com, cũng tắt tới khi admin bật: Hàng hoá → MITA.
    mita_api_key: str | None = None
    mita_api_url: str = "https://canboso.com/api/v2/telegram-buyer"
    sync_seconds: int = 180
    # PLAN-267: thư mục app TunoShop Sniper lưu hàng mua sẵn, bot tự nhập kho. Trống = không đọc thư mục nào.
    reserve_dir: str = ""
    # PLAN-275: proxy để hỏi Muse acc còn sống không trước khi giao (trống = không kiểm), và số các món cần kiểm.
    muse_check_proxy: str = ""
    muse_check_products: frozenset[int] = frozenset()
    # Đăng "HÀNG MỚI VỀ" khi một món FatCat tăng ít nhất chừng này (hoặc từ hết hàng có lại).
    restock_announce_min: int = 5
    # PLAN-172 T4: username bot hoàn tiền để mời sau đơn done (không @).
    cashbot_username: str = DEFAULT_CASHBOT_USERNAME
    # PLAN-207: bot hoàn tiền trên Zalo (cùng lõi Cashbot). Zalo không nhận tham số: web chép link món rồi mở bot.
    cashbot_zalo_url: str = DEFAULT_CASHBOT_ZALO_URL
    # PLAN-216: GA4 gắn thẳng trên web công khai (rỗng = tắt). Chỉ nhận dạng G-XXXX.
    site_ga4_id: str = DEFAULT_SITE_GA4_ID
    # Host được coi là trang chủ công khai. Host khác nhận cửa API.
    site_hosts: frozenset[str] = DEFAULT_SITE_HOSTS
    # Username bot bán tài khoản, không có @. Trang chủ gắn link từ đây.
    bot_username: str = DEFAULT_STORE_BOT_USERNAME
    referral_links: str = ""  # link giới thiệu gắn vào mô tả món nguồn (store/referral.py)
    # PLAN-205: trang chủ săn deal đọc kho deal Cashbot (chỉ đọc) và hiện tên này.
    deals_db_path: str = "./storage/data/cashback.sqlite"
    site_name: str = brand.SITE_NAME
    # PLAN-205 Đợt 3: affiliate gắn vào link Flash Sale. Trống thì đọc SHOPEE_AFFILIATE_ID (cùng ID Cashbot).
    affiliate_id: str = ""
    # PLAN-205 §9: trang /tiktok tìm sản phẩm qua RioHub (cùng khoá Cashbot). Trống thì trang chỉ đọc tệp đệm.
    riohub_api_key: str = ""
    riohub_creator: str = ""
    # PLAN-205 §11: % hoàn trên thẻ Flash tra hoa hồng qua AddLiveTag product-data (cùng khoá / tuổi dữ liệu Cashbot).
    addlivetag_api_key: str = ""
    # PLAN-206: giá Flash thật qua ChoCode (cùng khoá Cashbot soát giá deal). Trống thì thẻ Flash ẩn giá như cũ.
    chocode_api_key: str = ""
    # PLAN-214: mã giảm FB/IG lấy ngay trên web (AffiPad ký, cùng khoá và cờ bật của Cashbot). Thiếu → khối web dẫn sang bot.
    affipad_api_key: str = ""
    affipad_tool_id: str = ""
    # Cầu nối shopee-mcp cho giá Flash và mã giảm giá shop trên web (chủ bot duyệt 09/12). «off» tắt cả hai.
    flash_bridge_url: str = ""
    product_max_age_hours: int = 24
    # PLAN-195: opt-in one-SKU XTR pilot. No price or terms approval is guessed.
    stars_enabled: bool = False
    stars_product_id: int | None = None
    stars_price_xtr: int | None = None
    stars_terms_ref: str = ""
    # PLAN-223: thông tin người vận hành trên /tin-cay (trống thì không hiện) và khoá API số liệu chỉ đọc (trống = tắt).
    site_operator: str = ""
    site_email: str = ""
    site_phone: str = ""
    metrics_token: str = ""


def default_dotenv() -> Path:
    return Path(__file__).resolve().parents[2] / ".env"


def _ids(raw: str | None, key: str) -> frozenset[int]:
    found: set[int] = set()
    for part in (raw or "").replace(";", ",").split(","):
        piece = part.strip()
        if not piece:
            continue
        if not piece.lstrip("-").isdigit():
            raise ConfigError([key])
        found.add(int(piece))
    return frozenset(found)


def _bounded_int(env, key: str, default: int, low: int, high: int) -> int:
    raw = (env.get(key) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError([key]) from exc
    if not low <= value <= high:
        raise ConfigError([key])
    return value


def _username(raw: str | None, default: str) -> str:
    value = (raw or "").strip().lstrip("@")
    return value or default


def _ga4_id(raw: str | None) -> str:
    """Không đặt biến: dùng mặc định; đặt rỗng: tắt; sai dạng G-XXXX: tắt (chuỗi này chèn vào <script>)."""
    if raw is None:
        return DEFAULT_SITE_GA4_ID
    value = raw.strip().upper()
    return value if re.fullmatch(r"G-[A-Z0-9]{4,20}", value) else ""


def _metrics_token(raw: str | None) -> str:
    value = (raw or "").strip()
    if value and len(value) < 32:  # khoá ngắn dễ dò: báo lỗi cấu hình thay vì mở API yếu
        raise ConfigError(["STORE_METRICS_TOKEN"])
    return value


def _site_hosts(raw: str | None) -> frozenset[str]:
    found: list[str] = []
    for part in (raw or "").replace(";", ",").split(","):
        host = part.strip().lower().split(":")[0]
        if host:
            found.append(host)
    return frozenset(found) if found else DEFAULT_SITE_HOSTS


def _bank(env) -> BankAccount | None:
    keys = ("STORE_BANK_BIN", "STORE_BANK_ACCOUNT", "STORE_BANK_OWNER")
    values = [(env.get(key) or "").strip() for key in keys]
    if not any(values):
        return None
    missing = [key for key, value in zip(keys, values) if not value]
    if missing:
        raise ConfigError(missing)
    bin_code, account_no, owner = values
    if not (bin_code.isdigit() and len(bin_code) == 6):
        raise ConfigError(["STORE_BANK_BIN"])
    return BankAccount(bin_code, account_no, owner, (env.get("STORE_BANK_NAME") or "").strip())


def load_settings(environ: dict[str, str] | None = None, dotenv_path: Path | None = None) -> Settings:
    if dotenv_path is not None:
        load_dotenv(dotenv_path, override=False)
    env = os.environ if environ is None else environ

    missing = [key for key in ("STORE_BOT_TOKEN", "STORE_ADMIN_IDS") if not (env.get(key) or "").strip()]
    if missing:
        raise ConfigError(missing)
    admin_ids = _ids(env.get("STORE_ADMIN_IDS"), "STORE_ADMIN_IDS")
    if not admin_ids:
        raise ConfigError(["STORE_ADMIN_IDS"])

    stars_enabled_raw = (env.get("STORE_STARS_ENABLED") or "false").strip().lower()
    if stars_enabled_raw not in {"true", "false", "1", "0"}:
        raise ConfigError(["STORE_STARS_ENABLED"])
    stars_enabled = stars_enabled_raw in {"true", "1"}
    stars_product_id = (_bounded_int(env, "STORE_STARS_PRODUCT_ID", 0, 1, 2**63-1)
                        if (env.get("STORE_STARS_PRODUCT_ID") or "").strip() else None)
    stars_price_xtr = (_bounded_int(env, "STORE_STARS_PRICE_XTR", 0, 1, 100000)
                       if (env.get("STORE_STARS_PRICE_XTR") or "").strip() else None)
    stars_terms_ref = (env.get("STORE_STARS_TERMS_REF") or "").strip()
    if len(stars_terms_ref) > 180:
        raise ConfigError(["STORE_STARS_TERMS_REF"])
    if stars_enabled and (stars_product_id is None or stars_price_xtr is None or not stars_terms_ref):
        raise ConfigError(["STORE_STARS_PRODUCT_ID", "STORE_STARS_PRICE_XTR", "STORE_STARS_TERMS_REF"])

    return Settings(
        bot_token=env["STORE_BOT_TOKEN"].strip(),
        stars_enabled=stars_enabled,
        stars_product_id=stars_product_id,
        stars_price_xtr=stars_price_xtr,
        stars_terms_ref=stars_terms_ref,
        site_operator=(env.get("STORE_SITE_OPERATOR") or "").strip(),
        site_email=(env.get("STORE_SITE_EMAIL") or "").strip(),
        site_phone=(env.get("STORE_SITE_PHONE") or "").strip(),
        metrics_token=_metrics_token(env.get("STORE_METRICS_TOKEN")),
        admin_ids=admin_ids,
        db_path=(env.get("STORE_DB_PATH") or "./storage/data/store.sqlite").strip(),
        shop_name=(env.get("STORE_SHOP_NAME") or "Store").strip(),
        channel_id=(env.get("STORE_CHANNEL_ID") or "").strip() or None,
        bank=_bank(env),
        min_topup_vnd=_bounded_int(env, "STORE_MIN_TOPUP_VND", 10_000, 1_000, 100_000_000),
        reseller_discount_bps=_bounded_int(env, "STORE_RESELLER_DISCOUNT_BPS", 200, 0, 5_000),
        api_public_url=(env.get("STORE_API_PUBLIC_URL") or "").strip().rstrip("/"),
        api_host=(env.get("STORE_API_HOST") or "127.0.0.1").strip(),
        api_port=_bounded_int(env, "STORE_API_PORT", 8091, 1, 65535),
        sepay_webhook_key=(env.get("STORE_SEPAY_WEBHOOK_KEY") or "").strip() or None,
        sepay_monthly_limit=_bounded_int(env, "STORE_SEPAY_MONTHLY_LIMIT", 50, 0, 1_000_000),
        sepay_reset_day=_bounded_int(env, "STORE_SEPAY_RESET_DAY", 1, 1, 28),
        max_order_quantity=_bounded_int(env, "STORE_MAX_ORDER_QUANTITY", 100, 1, 1000),
        support_telegram=(env.get("STORE_SUPPORT_TELEGRAM") or "").strip(),
        support_zalo=(env.get("STORE_SUPPORT_ZALO") or "").strip(),
        fatcat_api_key=(env.get("FATCAT_API_KEY") or "").strip() or None,
        fatcat_api_url=(env.get("FATCAT_API_URL") or "https://api.fatcatstore.click").strip().rstrip("/"),
        fatcat_discount_bps=_bounded_int(env, "FATCAT_DISCOUNT_BPS", 200, 0, 5_000),
        tuno_api_key=(env.get("TUNO_API_KEY") or "").strip() or None,
        tuno_api_url=(env.get("TUNO_API_URL") or "https://tunoshop.site/api/v1").strip().rstrip("/"),
        tp_api_key=(env.get("TP_API_KEY") or "").strip() or None,
        tp_api_url=(env.get("TP_API_URL") or "https://bot.zero4h.com/api/v1").strip().rstrip("/"),
        mita_api_key=(env.get("MITA_API_KEY") or "").strip() or None,
        mita_api_url=(env.get("MITA_API_URL") or "https://canboso.com/api/v2/telegram-buyer").strip().rstrip("/"),
        reserve_dir=_reserve_dir(env.get("STORE_RESERVE_DIR")),
        muse_check_proxy=(env.get("MUSE_CHECK_PROXY") or "").strip().strip("\"'"),
        muse_check_products=_ids(env.get("STORE_MUSE_CHECK_PRODUCTS") or DEFAULT_MUSE_CHECK_PRODUCTS, "STORE_MUSE_CHECK_PRODUCTS"),
        sync_seconds=_bounded_int(env, "STORE_SYNC_SECONDS", 180, 60, 3600),
        restock_announce_min=_bounded_int(env, "STORE_RESTOCK_ANNOUNCE_MIN", 5, 1, 10_000),
        cashbot_username=_username(env.get("CASHBACK_BOT_USERNAME") or env.get("STORE_CASHBOT_USERNAME"), DEFAULT_CASHBOT_USERNAME),
        cashbot_zalo_url=_zalo_url(env.get("CASHBACK_ZALO_URL") or env.get("STORE_CASHBOT_ZALO_URL")),
        site_hosts=_site_hosts(env.get("STORE_SITE_HOSTS")),
        site_ga4_id=_ga4_id(env.get("STORE_SITE_GA4_ID")),
        bot_username=_username(env.get("STORE_BOT_USERNAME"), DEFAULT_STORE_BOT_USERNAME),
        referral_links=(env.get("STORE_REFERRAL_LINKS") or "").strip(),
        deals_db_path=(env.get("STORE_DEALS_DB_PATH") or "./storage/data/cashback.sqlite").strip(),
        site_name=(env.get("SITE_NAME") or env.get("STORE_SITE_NAME") or brand.SITE_NAME).strip(),
        affiliate_id=(env.get("STORE_AFFILIATE_ID") or env.get("SHOPEE_AFFILIATE_ID") or "").strip(),
        riohub_api_key=(env.get("RIOHUB_API_KEY") or "").strip(),
        riohub_creator=(env.get("RIOHUB_CREATOR_USERNAME") or "").strip(),
        addlivetag_api_key=(env.get("ADDLIVETAG_API_KEY") or "").strip(),
        chocode_api_key=(env.get("CHOCODE_API_KEY") or "").strip(),
        affipad_api_key=((env.get("AFFIPAD_API_KEY") or "").strip()
                         if (env.get("AFFIPAD_FB_VOUCHER_ENABLED") or "").strip().lower() in {"1", "true", "yes", "on"} else ""),
        affipad_tool_id=(env.get("AFFIPAD_TOOL_ID") or "").strip(),
        flash_bridge_url=_bridge_url(env.get("STORE_FLASH_BRIDGE_URL")),
        product_max_age_hours=_bounded_int(env, "PRODUCT_MAX_AGE_HOURS", 24, 1, 24 * 30),
    )

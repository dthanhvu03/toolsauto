"""Cấu hình cashback. Chỉ đọc biến CASHBACK_* / SHOPEE_AFFILIATE_ID / ADDLIVETAG_API_KEY."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import brand
from dotenv import load_dotenv

# PRODUCT_MAX_AGE_HOURS là tuổi tối đa của lastUpdate, không phải chu kỳ làm mới.
# Tài liệu AddLiveTag nói cache khoảng 3 giờ. Bản dataSource=db vẫn được nhận
# nếu timestamp còn trong ngưỡng và không có warning.
# lastUpdate không có timezone. Code gắn UTC. Mốc 2026-10-21 05:56:19 khớp
# cửa sổ 3 giờ khi đọc UTC; nếu nguồn thật là ICT thì cùng mốc đã hơn 9 giờ.
DOCUMENTED_CACHE_HOURS = 3
LAST_UPDATE_TIMEZONE = "UTC"


class ConfigError(Exception):
    def __init__(self, missing: list[str]):
        self.missing = missing
        super().__init__("Thiếu cấu hình: " + ", ".join(missing))


# PLAN-080: chu kỳ tự đồng bộ trong khoảng này; dưới 60 phút không cho (tránh gọi Shopee liên tục).
MIN_INTERVAL_MINUTES = 60
MAX_INTERVAL_MINUTES = 1440


@dataclass(frozen=True)
class AutoSyncConfig:
    enabled: bool = False
    interval_minutes: int = 120
    max_runtime_seconds: int = 600
    failure_threshold: int = 3
    # PLAN-081 Phương án A: trong lượt đồng bộ, tra khung hẹp quanh giờ mua của đơn qua bot đang chờ đã ra khung 30 ngày.
    reconcile_lookup: bool = False
    reconcile_lookup_max: int = 10

    @property
    def interval(self) -> timedelta:
        return timedelta(minutes=self.interval_minutes)


@dataclass(frozen=True)
class Settings:
    bot_token: str
    affiliate_id: str
    api_key: str
    cashback_rate_percent: int
    product_max_age_hours: int
    db_path: str
    customer_access_enabled: bool
    allowed_telegram_ids: frozenset[int]
    admin_notifications_enabled: bool
    admin_chat_id: int | None
    product_data_url: str = "https://data.addlivetag.com/product-data/product-data.php"
    user_rate_limit: int = 8
    user_rate_window_sec: int = 600
    user_cooldown_sec: int = 300
    delivery_max_attempts: int = 5
    delivery_backoff_sec: int = 30
    backup_dir: str = "./storage/data/backups"
    backup_keep: int = 14
    estimate_policy: str = "v1.1"
    estimate_fee_bps: int = 98
    estimate_tax_reserve_bps: int = 1_000
    estimate_other_reserve_vnd: int = 0
    estimate_rounding_unit: int = 1
    admin_user_ids: frozenset[int] = frozenset()
    # PLAN-077: bắt buộc đồng ý điều khoản trước khi tạo link mới. Mặc định tắt; chỉ bật khi chủ bot duyệt.
    terms_required: bool = False
    # PLAN-079: thông báo đơn hàng chủ động cho khách. Mặc định tắt; chỉ bật khi chủ bot duyệt (Gate B).
    customer_notifications_enabled: bool = False
    # Gate B thử nghiệm: có danh sách thì tin đơn chỉ gửi cho các tài khoản này (CUSTOMER_NOTIFICATIONS_TEST_IDS).
    customer_notification_test_ids: frozenset[int] = frozenset()
    # PLAN-080: tự đồng bộ Shopee. Mặc định TẮT; chỉ chủ bot bật trong .env (Gate B).
    auto_sync: AutoSyncConfig = AutoSyncConfig()
    # PLAN-082: token Zalo Bot Platform. Chỉ tiến trình cashback.zalo_bot dùng; trống thì không chạy kênh Zalo.
    zalo_bot_token: str | None = None
    # PLAN-085: TikTok Shop qua RioHub, chưa nối vào luồng khách.
    riohub_api_key: str | None = None
    riohub_creator_username: str | None = None
    # PLAN-206: giá Shopee hiện tại cho kho deal (ChoCode get_product_info_batch). Trống thì soát bằng AddLiveTag.
    chocode_api_key: str | None = None
    # PLAN-154: hạng Đồng/Bạc/Vàng cho link mới. Mặc định TẮT; chủ bot bật sau khi công bố điều khoản V4.
    membership_enabled: bool = False
    # PLAN-155: mời bạn (10% hoa hồng, 6 tháng). Mặc định TẮT; chủ bot bật sau khi công bố điều khoản V5.
    referral_enabled: bool = False
    # Tên bot Telegram cho link mời t.me/<tên>?start=ref_<mã>.
    bot_username: str = brand.CASHBACK_BOT
    # PLAN-174: AffiPad ký Meta FB/IG. Mặc định tắt nếu thiếu key/tool.
    affipad_api_key: str | None = None
    affipad_tool_id: str | None = None
    affipad_fb_voucher_enabled: bool = False
    # rotate = xen kẽ fb_reels/ig_reels mỗi link; hoặc khóa một kênh: fb_reels | ig_reels.
    affipad_tracking_preset: str = "rotate"
    # PLAN-177: tạo link khi Product Data chết; tắt = rollback về bắt buộc quote.
    product_quote_allow_degraded: bool = True
    # Ngân sách monotonic cho 1 lượt tạo link (resolve + quote + bridge + AffiPad).
    product_quote_deadline_sec: float = 20.0
    # Native chỉ opt-in sau review; product_data là rollback mặc định.
    product_quote_primary: str = "product_data"
    # AddLiveTag lỗi hoặc trả giá cũ thì hỏi thẳng Shopee qua cầu nối (chủ bot 01/01/2027: số hoàn bắt buộc phải hiện).
    product_quote_native_fallback: bool = False
    # Fallback AddLiveTag shopee-link.php — mặc định tắt; live chỉ sau Owner Gate A.
    alt_shopee_link_fallback: bool = False
    alt_shopee_link_url: str = "https://api.addlivetag.com/v1/shopee-link.php"


def _flag(raw: str | None) -> bool:
    return (raw or "").strip().lower() in {"1", "true", "yes", "on"}


def _flag_default_on(raw: str | None) -> bool:
    """Mặc định bật; chỉ tắt khi env ghi rõ 0/false/no/off."""
    if raw is None or not str(raw).strip():
        return True
    return (raw or "").strip().lower() not in {"0", "false", "no", "off"}


def _bounded_float(env: dict[str, str], key: str, default: float, low: float, high: float) -> float:
    raw = (env.get(key) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError([key]) from exc
    if not low <= value <= high:
        raise ConfigError([key])
    return value


def _allowed_ids(raw: str | None, key: str = "CASHBACK_ALLOWED_TELEGRAM_IDS") -> frozenset[int]:
    found: set[int] = set()
    for part in (raw or "").replace(";", ",").split(","):
        piece = part.strip()
        if not piece:
            continue
        if not piece.isdigit():
            raise ConfigError([key])
        found.add(int(piece))
    return frozenset(found)


def load_settings(environ: dict[str, str] | None = None, dotenv_path: Path | None = None) -> Settings:
    if dotenv_path is not None:
        load_dotenv(dotenv_path, override=False)
    env = os.environ if environ is None else environ

    required = [
        "CASHBACK_BOT_TOKEN",
        "SHOPEE_AFFILIATE_ID",
        "ADDLIVETAG_API_KEY",
        "CASHBACK_RATE_PERCENT",
        "PRODUCT_MAX_AGE_HOURS",
    ]
    missing = [key for key in required if not (env.get(key) or "").strip()]
    if missing:
        raise ConfigError(missing)

    affiliate_id = env["SHOPEE_AFFILIATE_ID"].strip()
    if not affiliate_id.isdigit() or not 3 <= len(affiliate_id) <= 30:
        raise ConfigError(["SHOPEE_AFFILIATE_ID"])

    try:
        rate = int(env["CASHBACK_RATE_PERCENT"].strip())
        max_age = int(env["PRODUCT_MAX_AGE_HOURS"].strip())
    except ValueError as exc:
        raise ConfigError(["CASHBACK_RATE_PERCENT", "PRODUCT_MAX_AGE_HOURS"]) from exc
    if not 0 <= rate <= 100:
        raise ConfigError(["CASHBACK_RATE_PERCENT"])
    if not 1 <= max_age <= 168:
        raise ConfigError(["PRODUCT_MAX_AGE_HOURS"])

    db_path = (env.get("CASHBACK_DB_PATH") or "./storage/data/cashback.sqlite").strip()
    user_rate_limit = _bounded_int(env, "CASHBACK_USER_RATE_LIMIT", 8, 0, 100)
    user_rate_window_sec = _bounded_int(env, "CASHBACK_USER_RATE_WINDOW_SEC", 600, 30, 86400)
    user_cooldown_sec = _bounded_int(env, "CASHBACK_USER_COOLDOWN_SEC", 300, 30, 86400)
    delivery_max_attempts = _bounded_int(env, "CASHBACK_DELIVERY_MAX_ATTEMPTS", 5, 1, 20)
    delivery_backoff_sec = _bounded_int(env, "CASHBACK_DELIVERY_BACKOFF_SEC", 30, 0, 3600)
    backup_keep = _bounded_int(env, "CASHBACK_BACKUP_KEEP", 14, 1, 100)
    backup_dir = (env.get("CASHBACK_BACKUP_DIR") or "./storage/data/backups").strip()
    admin_enabled = _flag(env.get("CASHBACK_ADMIN_NOTIFICATIONS_ENABLED"))
    admin_chat_raw = (env.get("CASHBACK_ADMIN_CHAT_ID") or "").strip()
    admin_chat_id: int | None = None
    if admin_chat_raw:
        try:
            admin_chat_id = int(admin_chat_raw)
        except ValueError as exc:
            raise ConfigError(["CASHBACK_ADMIN_CHAT_ID"]) from exc
    if admin_enabled and admin_chat_id is None:
        raise ConfigError(["CASHBACK_ADMIN_CHAT_ID"])
    estimate_policy = (env.get("CASHBACK_ESTIMATE_POLICY") or "v1.1").strip()
    if estimate_policy not in {"v1.1", "v1.2"}:
        raise ConfigError(["CASHBACK_ESTIMATE_POLICY"])
    return Settings(
        bot_token=env["CASHBACK_BOT_TOKEN"].strip(),
        affiliate_id=affiliate_id,
        api_key=env["ADDLIVETAG_API_KEY"].strip(),
        cashback_rate_percent=rate,
        product_max_age_hours=max_age,
        db_path=db_path,
        customer_access_enabled=_flag(env.get("CUSTOMER_ACCESS_ENABLED")),
        allowed_telegram_ids=_allowed_ids(env.get("CASHBACK_ALLOWED_TELEGRAM_IDS")),
        admin_notifications_enabled=admin_enabled,
        admin_chat_id=admin_chat_id,
        user_rate_limit=user_rate_limit,
        user_rate_window_sec=user_rate_window_sec,
        user_cooldown_sec=user_cooldown_sec,
        delivery_max_attempts=delivery_max_attempts,
        delivery_backoff_sec=delivery_backoff_sec,
        backup_dir=backup_dir,
        backup_keep=backup_keep,
        estimate_policy=estimate_policy,
        estimate_fee_bps=_bounded_int(env, "CASHBACK_ESTIMATE_FEE_BPS", 98, 0, 10_000),
        estimate_tax_reserve_bps=_bounded_int(env, "CASHBACK_ESTIMATE_TAX_RESERVE_BPS", 1_000, 0, 10_000),
        estimate_other_reserve_vnd=_bounded_int(env, "CASHBACK_ESTIMATE_OTHER_RESERVE_VND", 0, 0, 100_000_000),
        estimate_rounding_unit=_bounded_int(env, "CASHBACK_ESTIMATE_ROUNDING_UNIT", 1, 1, 1_000),
        admin_user_ids=_allowed_ids(env.get("CASHBACK_ADMIN_USER_IDS")),
        terms_required=_flag(env.get("CASHBACK_TERMS_REQUIRED")),
        customer_notifications_enabled=_flag(env.get("CUSTOMER_NOTIFICATIONS_ENABLED")),
        customer_notification_test_ids=_allowed_ids(
            env.get("CUSTOMER_NOTIFICATIONS_TEST_IDS"), "CUSTOMER_NOTIFICATIONS_TEST_IDS"
        ),
        auto_sync=AutoSyncConfig(
            enabled=_flag(env.get("SHOPEE_AUTO_SYNC_ENABLED")),
            interval_minutes=_bounded_int(env, "SHOPEE_AUTO_SYNC_INTERVAL_MINUTES", 120, MIN_INTERVAL_MINUTES,
                                          MAX_INTERVAL_MINUTES),
            max_runtime_seconds=_bounded_int(env, "SHOPEE_AUTO_SYNC_MAX_RUNTIME_SECONDS", 600, 120, 3600),
            failure_threshold=_bounded_int(env, "SHOPEE_AUTO_SYNC_FAILURE_THRESHOLD", 3, 1, 20),
            reconcile_lookup=_flag(env.get("SHOPEE_RECONCILE_LOOKUP_ENABLED")),
            reconcile_lookup_max=_bounded_int(env, "SHOPEE_RECONCILE_LOOKUP_MAX", 10, 1, 50),
        ),
        zalo_bot_token=(env.get("ZALO_BOT_TOKEN") or "").strip() or None,
        riohub_api_key=(env.get("RIOHUB_API_KEY") or "").strip() or None,
        riohub_creator_username=(env.get("RIOHUB_CREATOR_USERNAME") or "").strip().lstrip("@") or None,
        chocode_api_key=(env.get("CHOCODE_API_KEY") or "").strip() or None,
        membership_enabled=_flag(env.get("CASHBACK_MEMBERSHIP_ENABLED")),
        referral_enabled=_flag(env.get("CASHBACK_REFERRAL_ENABLED")),
        bot_username=(env.get("CASHBACK_BOT_USERNAME") or "").strip().lstrip("@") or brand.CASHBACK_BOT,
        affipad_api_key=(env.get("AFFIPAD_API_KEY") or "").strip() or None,
        affipad_tool_id=(env.get("AFFIPAD_TOOL_ID") or "").strip() or None,
        affipad_fb_voucher_enabled=_flag(env.get("AFFIPAD_FB_VOUCHER_ENABLED")),
        affipad_tracking_preset=_affipad_preset(env.get("AFFIPAD_TRACKING_PRESET")),
        product_quote_allow_degraded=_flag_default_on(env.get("PRODUCT_QUOTE_ALLOW_DEGRADED")),
        product_quote_primary=_quote_primary(env.get("PRODUCT_QUOTE_PRIMARY")),
        product_quote_native_fallback=_flag_default_on(env.get("PRODUCT_QUOTE_NATIVE_FALLBACK")),
        product_quote_deadline_sec=_bounded_float(
            env, "PRODUCT_QUOTE_DEADLINE_SEC", 20.0, 5.0, 60.0
        ),
        alt_shopee_link_fallback=_flag(env.get("ALT_SHOPEE_LINK_FALLBACK")),
        alt_shopee_link_url=(
            (env.get("ALT_SHOPEE_LINK_URL") or "").strip()
            or "https://api.addlivetag.com/v1/shopee-link.php"
        ),
    )


def _affipad_preset(raw: str | None) -> str:
    value = (raw or "rotate").strip().lower()
    aliases = {"fb": "fb_reels", "ig": "ig_reels", "auto": "rotate", "alt": "rotate"}
    value = aliases.get(value, value)
    if value not in {"rotate", "fb_reels", "ig_reels"}:
        raise ConfigError(["AFFIPAD_TRACKING_PRESET"])
    return value


def _bounded_int(env: dict[str, str], key: str, default: int, low: int, high: int) -> int:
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


def _quote_primary(raw: str | None) -> str:
    value = (raw or "product_data").strip().lower()
    if value not in {"product_data", "native"}:
        raise ConfigError(["PRODUCT_QUOTE_PRIMARY"])
    return value

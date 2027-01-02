"""Cấu hình Threads Growth Agent (A/B Testing & Tracking cho Cashbot và AI Pass Store).

Hỗ trợ các biến thể (variants) tiếp cận khác nhau để đo lường tỷ lệ chuyển đổi
thông qua mã tham số `?start=<mã>` (PLAN-153, PLAN-097).

Phần chỉnh trên web (/console/cai-dat → «Threads — Kéo khách», key ``growth.*``, mặc định nằm ở
``apps/toolsauto/core/settings.py``): từ khóa, góc tiếp cận + câu mẫu A/B, hạn mức, tham số worker.
Giữ cố định trong code: handle bot, mã ``?start=`` (gắn tracking phía bot), tên biến thể.
"""

import json
import logging
import os
import re
import shutil
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import brand
from toolsauto.config import RUNTIME_CONFIG_DIR
from toolsauto.core import settings

logger = logging.getLogger(__name__)


class TargetBot(str, Enum):
    CASHBOT = "cashbot"
    AI_STORE = "ai_store"


class ABVariant(str, Enum):
    VARIANT_A = "A"
    VARIANT_B = "B"


@dataclass(frozen=True)
class VariantConfig:
    variant: ABVariant
    code: str
    tracking_url: str
    name: str
    angle: str
    sample_hook: str


@dataclass(frozen=True)
class BotGrowthProfile:
    bot_type: TargetBot
    name: str
    handle: str
    base_url: str
    keywords: List[str]
    variants: Dict[ABVariant, VariantConfig]


# Cashbot có thêm bot Zalo (chủ bot gửi 12/11). Khách mua Shopee nhiều người không dùng Telegram: một nửa reply Cashbot dẫn
# về Zalo để so (link Zalo không mang mã nguồn → đo bằng reply có «zalo.me» so với khách Zalo mới theo ngày).
CASHBOT_ZALO_URL = brand.CASHBACK_ZALO_URL
CASHBOT_ZALO_NAME = f"bot Zalo «{brand.CASHBACK_ZALO_NAME}»"
ZALO_SHARE = 0.25 if CASHBOT_ZALO_URL else 0.0  # 16/11: ưu tiên Telegram + mã ?start= để đo/kéo khách; Zalo còn ~1/4

# Phần cố định: (tên bot, handle, {biến thể: (mã start, tên biến thể)}).
_STATIC = {
    TargetBot.CASHBOT: (
        "Cashbot (Hoàn tiền Shopee & TikTok)",
        brand.CASHBACK_BOT,
        {
            ABVariant.VARIANT_A: ("threads_cb_save", "Tiết kiệm & Hoàn tiền về tài khoản"),
            ABVariant.VARIANT_B: ("threads_cb_tier", "Săn Voucher & Hạng thành viên thưởng thêm"),
        },
    ),
    TargetBot.AI_STORE: (
        brand.SHOP_NAME,
        brand.STORE_BOT,
        {
            ABVariant.VARIANT_A: ("threads_ai_auto", "Đúng một món đang bán — CapCut 7 ngày, Muse 1B hoặc Gemini 6 tháng"),
            ABVariant.VARIANT_B: ("threads_ai_price", "Giá trên web — một món khớp bài"),
        },
    ),
}


# One owner-approved CapCut trial; attribution only, automatic URLs stay unchanged.
CAPCUT_TRIAL_SOURCE = "threads_ai_cc18_anlinh_p1"


# Kênh ngoài reply A/B (PLAN-159) — mỗi kênh một mã ``?start=`` để biết khách đến từ đâu.
CHANNELS = {"post": "bài riêng", "conv": "trả lời lại", "bio": "bio profile", "dm": "tin nhắn riêng"}
_CHANNEL_PREFIX = {TargetBot.CASHBOT: "threads_cb_", TargetBot.AI_STORE: "threads_ai_"}


@dataclass(frozen=True)
class GrowthAccount:
    """Một tài khoản Threads, khai trong ``threads_growth_accounts.json`` (PLAN-299), đọc một lần lúc khởi động.

    ``key`` ghi vào DB (cột ``account``) và nằm trong mã ``?start=`` nên đặt rồi thì không đổi.
    """

    key: str
    handle: str
    profile: str  # thư mục trong storage/profiles
    primary: bool = False  # tài khoản chính: mã ``?start=`` không có đuôi, số liệu cũ không ghi tài khoản thuộc về nó
    social: bool = False  # được viết bài và trò chuyện ngoài bán hàng (PLAN-201); đúng một tài khoản có quyền này
    floor: bool = False  # tài khoản của ``floor_agent``


@dataclass(frozen=True)
class AccountRole:
    """Vai của một tài khoản (PLAN-167 đợt 2): bật/tắt, mời bot nào, hạn mức riêng, có đăng bài riêng không.

    ``max_per_day`` / ``max_per_hour`` = None → dùng hạn mức chung ``growth.max_replies_per_*``.
    """

    enabled: bool = False
    bots: Tuple[str, ...] = ("cashbot", "ai_store")
    max_per_day: Optional[int] = None
    max_per_hour: Optional[int] = None
    own_posts: bool = False
    dm: bool = False  # PLAN-171: AI agent trả lời tin nhắn riêng (Inbox + Requests)
    # PLAN-271: gửi comment về AI / câu xin phép quảng cáo, chung hạn mức với câu trả lời khách. Mặc định tắt: loại này
    # trước giờ chưa từng được gửi ở tài khoản đang chạy, chủ bot tự bật bằng ``"comment_replies": true`` trong file vai.
    comment_replies: bool = False
    note: str = field(default="", compare=False)

    def serves(self, bot: "TargetBot | str") -> bool:
        return (bot.value if isinstance(bot, TargetBot) else str(bot)) in self.bots


ROLES_FILE = Path(os.getenv("THREADS_GROWTH_ROLES_FILE") or RUNTIME_CONFIG_DIR / "threads_growth_accounts.json")


def _role_from(raw: dict, base: AccountRole) -> AccountRole:
    def _int(v):
        return None if v in (None, "") else max(0, int(v))

    bots = tuple(b for b in (raw.get("bots") or base.bots) if b in {t.value for t in TargetBot})
    return AccountRole(
        enabled=bool(raw.get("enabled", base.enabled)),
        bots=bots or base.bots,
        max_per_day=_int(raw["max_per_day"]) if "max_per_day" in raw else base.max_per_day,
        max_per_hour=_int(raw["max_per_hour"]) if "max_per_hour" in raw else base.max_per_hour,
        own_posts=bool(raw.get("own_posts", base.own_posts)),
        dm=bool(raw.get("dm", base.dm)),
        comment_replies=bool(raw.get("comment_replies", base.comment_replies)),
        note=str(raw.get("note", base.note) or ""),
    )


def _read_accounts_file(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError) as exc:
        logger.warning("growth: đọc %s lỗi (%s)", path, exc)
        return {}
    return data if isinstance(data, dict) else {}


def parse_accounts(data: dict) -> Dict[str, GrowthAccount]:
    """Tài khoản khai đủ ``handle`` + ``profile``. Dòng sai, hoặc trùng handle / profile với dòng trên, thì bỏ."""
    out: Dict[str, GrowthAccount] = {}
    for key, raw in data.items():
        raw = raw if isinstance(raw, dict) else {}
        handle, profile = str(raw.get("handle") or "").strip().lstrip("@"), str(raw.get("profile") or "").strip()
        if not (re.fullmatch(r"[a-z0-9]{1,24}", key) and re.fullmatch(r"[A-Za-z0-9._]{1,30}", handle)
                and re.fullmatch(r"[A-Za-z0-9_-]{1,60}", profile)):
            logger.warning("growth: tài khoản %r khai thiếu hoặc sai handle / profile, bỏ qua", key)
        elif any(handle.lower() == acc.handle.lower() or profile == acc.profile for acc in out.values()):
            logger.warning("growth: tài khoản %r trùng handle hoặc profile với tài khoản khác, bỏ qua", key)
        else:
            out[key] = GrowthAccount(key, handle, profile, *(raw.get(flag) is True for flag in ("primary", "social", "floor")))
    return out


def _only(flag: str) -> str:
    """Tài khoản duy nhất có quyền này. Không ai hoặc nhiều hơn một thì "", mọi chốt kiểm theo nó đều từ chối."""
    keys = [acc.key for acc in ACCOUNTS.values() if getattr(acc, flag)]
    return keys[0] if len(keys) == 1 else ""


_DECLARED = _read_accounts_file(ROLES_FILE)
# Thứ tự = thứ tự trong file = thứ tự hiện trên web. Chưa khai ai: một tài khoản tạm, tắt, để web vẫn mở được. Tên
# «chua-khai» không thể là handle thật (Threads không cho dấu gạch ngang) nên chốt so handle trước khi gửi luôn từ chối.
ACCOUNTS: Dict[str, GrowthAccount] = parse_accounts(_DECLARED) or {"main": GrowthAccount("main", "chua-khai", "threads_main")}
DEFAULT_ACCOUNT = _only("primary") or next(iter(ACCOUNTS))
SOCIAL_ACCOUNT = _only("social")
FLOOR_ACCOUNT = _only("floor")


def _role_or_off(key: str, raw) -> AccountRole:
    try:
        return _role_from(raw, AccountRole()) if isinstance(raw, dict) else AccountRole()
    except (TypeError, ValueError) as exc:
        logger.warning("growth: vai %s sai (%s), để tắt", key, exc)
        return AccountRole()


# Vai lúc khởi động, dùng khi file bị hỏng giữa chừng.
DEFAULT_ROLES: Dict[str, AccountRole] = {key: _role_or_off(key, _DECLARED.get(key)) for key in ACCOUNTS}


def load_account_roles(path: Optional[Path] = None) -> Dict[str, AccountRole]:
    """Vai từng tài khoản trong ``storage/db/config/threads_growth_accounts.json``, đọc lại mỗi vòng."""
    path = path or ROLES_FILE
    roles = dict(DEFAULT_ROLES)
    data = _read_accounts_file(path)
    for key in ACCOUNTS:
        if isinstance(data.get(key), dict):
            try:
                roles[key] = _role_from(data[key], roles.get(key, AccountRole()))
            except (TypeError, ValueError) as exc:
                logger.warning("growth: vai %s sai (%s) — giữ mặc định", key, exc)
    return roles


def save_account_role(key: str, changes: dict, path: Optional[Path] = None) -> AccountRole:
    """Đổi vai một tài khoản (web / worker tự tắt khi checkpoint). Ghi file tạm rồi thay để không hỏng file."""
    if key not in ACCOUNTS:
        raise KeyError(key)
    path = path or ROLES_FILE
    roles = load_account_roles(path)
    role = _role_from({**asdict(roles[key]), **changes}, roles[key])
    roles[key] = role
    path.parent.mkdir(parents=True, exist_ok=True)
    data = _read_accounts_file(path)
    if path.exists() and not data:
        shutil.copy2(path, path.with_suffix(".hong"))  # file sửa tay bị sai cú pháp: giữ lại để sửa, không ghi đè mất
    who = {k: {f: v for f, v in asdict(acc).items() if f != "key" and v is not False} for k, acc in ACCOUNTS.items()}
    # Phần khai vừa sửa tay mà chưa restart (tài khoản mới, đổi handle) phải còn nguyên sau khi lưu vai.
    rows = {k: {**who[k], **(data[k] if isinstance(data.get(k), dict) else {}), **asdict(r), "bots": list(r.bots)}
            for k, r in roles.items()}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({**data, **rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return role


def account_for_profile(profile_path: str) -> str:
    """Tài khoản ứng với thư mục profile worker đang mở; profile lạ → ``DEFAULT_ACCOUNT`` (kèm log)."""
    name = Path(str(profile_path or "")).name
    for acc in ACCOUNTS.values():
        if acc.profile == name:
            return acc.key
    logger.warning("growth: profile %r không có trong ACCOUNTS — ghi là %s", name, DEFAULT_ACCOUNT)
    return DEFAULT_ACCOUNT


def account_code(code: str, account: str = DEFAULT_ACCOUNT) -> str:
    """Mã ``?start=`` của một tài khoản: tài khoản chính giữ mã gốc (khách cũ vẫn đúng tài khoản), tài khoản khác
    thêm đuôi ``_<tài khoản>``: ``threads_ai_auto_<tài khoản>``."""
    return code if account == DEFAULT_ACCOUNT else f"{code}_{account}"


STORE_WEB_URL = f"{brand.SITE_URL}/ai-store"  # PLAN-278: AI Store mua trên web qua Zalo


def bot_url(bot: TargetBot, code: str) -> str:
    """Link mời khách. AI Store sang trang web, mã nguồn nằm ở ``utm_campaign`` (PLAN-279)."""
    if bot == TargetBot.AI_STORE:
        return f"{STORE_WEB_URL}?utm_source=threads&utm_medium=social&utm_campaign={code}"
    return telegram_url(bot, code)


def profile_code(bot: TargetBot, variant: ABVariant) -> str:
    return _STATIC[bot][2][variant][0]


def telegram_url(bot: TargetBot, code: str) -> str:
    return f"https://t.me/{_STATIC[bot][1]}?start={code}"


def variant_url(bot: TargetBot, variant: ABVariant, account: str = DEFAULT_ACCOUNT) -> str:
    """Link reply A/B của một tài khoản."""
    return bot_url(bot, account_code(_STATIC[bot][2][variant][0], account))


def channel_code(bot: TargetBot, channel: str, account: str = DEFAULT_ACCOUNT) -> str:
    return account_code(_CHANNEL_PREFIX[bot] + channel, account)


def channel_url(bot: TargetBot, channel: str, account: str = DEFAULT_ACCOUNT) -> str:
    return bot_url(bot, channel_code(bot, channel, account))


def bio_code(bot: TargetBot, account: str) -> str:
    """Mã link bio riêng từng tài khoản: ``threads_cb_bio_<tài khoản>``."""
    return f"{channel_code(bot, 'bio')}_{account}"


def bio_url(bot: TargetBot, account: str) -> str:
    return bot_url(bot, bio_code(bot, account))


def code_map() -> Dict[str, tuple]:
    """Mã ``?start=`` → (bot, biến thể, tài khoản). Biến thể None với mã kênh (bài riêng / trả lời lại / bio).

    Mã không đuôi (reply A/B, kênh chung) → ``DEFAULT_ACCOUNT``; mã có đuôi ``_<tài khoản>`` (``account_code``) và mã
    bio riêng → đúng tài khoản đó.
    """
    out: Dict[str, tuple] = {}
    for bot, (_, _, variants) in _STATIC.items():
        for acc in ACCOUNTS:
            for v, (code, _) in variants.items():
                out[account_code(code, acc)] = (bot, v, acc)
        for ch in CHANNELS:
            out[channel_code(bot, ch)] = (bot, None, DEFAULT_ACCOUNT)
        for acc in ACCOUNTS:
            out[channel_code(bot, "post", acc)] = (bot, None, acc)
            out[channel_code(bot, "conv", acc)] = (bot, None, acc)
            out[channel_code(bot, "dm", acc)] = (bot, None, acc)
            out[bio_code(bot, acc)] = (bot, None, acc)
    for acc in ACCOUNTS:
        if f"_{acc}_" in CAPCUT_TRIAL_SOURCE:
            out[CAPCUT_TRIAL_SOURCE] = (TargetBot.AI_STORE, None, acc)
    return out


def code_channel(code: str) -> str:
    """Nhãn kênh cho báo cáo: «reply A», «bài riêng», «bio profile»…"""
    if code == CAPCUT_TRIAL_SOURCE:
        return CHANNELS["post"]
    hit = code_map().get(code)
    if not hit:
        return "khác"
    bot, variant, _ = hit
    if variant is not None:
        return f"reply {variant.value}"
    rest = code.removeprefix(_CHANNEL_PREFIX[bot])
    return CHANNELS.get(rest.split("_", 1)[0], "khác")


def _setting(key: str):
    """Giá trị trên web; DB lỗi → mặc định khai trong ``apps/toolsauto/core/settings.py``."""
    try:
        return settings.get(key)
    except Exception as exc:  # CLI chạy rời / test không có DB
        logger.debug("growth: không đọc được %s (%s) — dùng mặc định", key, exc)
        return settings.SETTINGS[key].default_getter()


def parse_keywords(raw) -> List[str]:
    seen: List[str] = []
    for part in str(raw or "").replace("\n", ",").split(","):
        kw = part.strip().lower()
        if kw and kw not in seen:
            seen.append(kw)
    return seen


def load_profiles() -> Dict[TargetBot, BotGrowthProfile]:
    profiles: Dict[TargetBot, BotGrowthProfile] = {}
    for bot, (name, handle, variants) in _STATIC.items():
        base_url = f"https://t.me/{handle}"
        profiles[bot] = BotGrowthProfile(
            bot_type=bot,
            name=name,
            handle=f"@{handle}",
            base_url=base_url,
            keywords=parse_keywords(_setting(f"growth.keywords_{bot.value}")),
            variants={
                v: VariantConfig(
                    variant=v,
                    code=code,
                    tracking_url=f"{base_url}?start={code}",
                    name=vname,
                    angle=str(_setting(f"growth.{bot.value}_{v.value.lower()}_angle") or ""),
                    sample_hook=str(_setting(f"growth.{bot.value}_{v.value.lower()}_hook") or ""),
                )
                for v, (code, vname) in variants.items()
            },
        )
    return profiles


# Giới hạn an toàn chống checkpoint / shadowban: chỉnh trên web (/console/cai-dat → «Threads — Kéo khách»).
# Đây chỉ là giá trị dự phòng khi không đọc được DB cài đặt.
@dataclass(frozen=True)
class GrowthLimits:
    max_replies_per_hour: int = 5
    max_replies_per_day: int = 25
    min_delay_sec: int = 180
    max_delay_sec: int = 420
    min_relevance: int = 40


def load_limits() -> GrowthLimits:
    """Đọc giới hạn từ cài đặt runtime (cache 3s); lỗi DB → giá trị mặc định."""
    d = GrowthLimits()
    try:
        lim = GrowthLimits(
            max_replies_per_hour=settings.get_int("growth.max_replies_per_hour", d.max_replies_per_hour),
            max_replies_per_day=settings.get_int("growth.max_replies_per_day", d.max_replies_per_day),
            min_delay_sec=settings.get_int("growth.min_delay_sec", d.min_delay_sec),
            max_delay_sec=settings.get_int("growth.max_delay_sec", d.max_delay_sec),
            min_relevance=settings.get_int("growth.min_relevance", d.min_relevance),
        )
    except Exception as exc:  # DB cài đặt chưa sẵn (CLI chạy rời, test)
        logger.warning("growth: không đọc được cài đặt, dùng mặc định (%s)", exc)
        return d
    if lim.max_delay_sec < lim.min_delay_sec:
        lim = replace(lim, max_delay_sec=lim.min_delay_sec)
    return lim


@dataclass(frozen=True)
class WorkerConfig:
    enabled: bool = False
    scan_interval_min: int = 60
    auto_post_min_relevance: int = 40
    max_post_age_hours: int = 48
    author_cooldown_days: int = 14
    posts_per_keyword: int = 10
    vietnamese_only: bool = True
    top_level_only: bool = True
    telegram_review: bool = False
    search_top: bool = True
    min_reach: int = 0
    own_posts_enabled: bool = True
    own_post_times: str = "11:45, 20:15"
    followup_enabled: bool = True
    followup_max_per_day: int = 15
    followup_lookback_hours: int = 48
    # 14/11 (sau checkpoint): giờ VN worker nghỉ hẳn «HH:MM-HH:MM» ("" = không nghỉ); số lượt tìm tối đa / tài khoản / vòng
    # (0 = không giới hạn). Mặc định dataclass tắt cả hai; giá trị thật đọc runtime_settings (mặc định bật bên dưới).
    quiet_hours: str = ""
    max_searches_per_scan: int = 0
    # PLAN-201: inert until separately approved flags and an aware bounded pilot window.
    social_enabled: bool = False
    editorial_enabled: bool = False
    social_pilot_start: str = ""
    social_pilot_end: str = ""
    social_post_times: str = "11:45,17:30,20:15"
    social_originals_per_day: int = 3
    social_openers_per_day: int = 3
    social_continuations_per_day: int = 2
    social_max_candidates_per_scan: int = 10
    social_max_drafts_per_scan: int = 3
    social_max_sources_per_scan: int = 4


SOCIAL_LIMITS = {
    "social_originals_per_day": 3,
    "social_openers_per_day": 3,
    "social_continuations_per_day": 2,
    "social_max_candidates_per_scan": 10,
    "social_max_drafts_per_scan": 3,
    "social_max_sources_per_scan": 4,
}
SOCIAL_POST_SLOTS = ("11:45", "17:30", "20:15")


def _pilot_window(cfg: WorkerConfig):
    try:
        if not isinstance(cfg.social_pilot_start, str) or not isinstance(cfg.social_pilot_end, str):
            return None
        start = datetime.fromisoformat(cfg.social_pilot_start.strip().replace("Z", "+00:00"))
        end = datetime.fromisoformat(cfg.social_pilot_end.strip().replace("Z", "+00:00"))
        if start.tzinfo is None or end.tzinfo is None:
            return None
        start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
        return (start, end) if timedelta(0) < end - start <= timedelta(days=7) else None
    except (ValueError, TypeError, OverflowError):
        return None


def pilot_adopted(cfg: WorkerConfig) -> bool:
    """A valid configured pilot stays adopted after expiry or flags-off: never auto-revive old sales."""
    return _pilot_window(cfg) is not None


def social_post_slots(cfg: WorkerConfig) -> tuple[str, ...]:
    """Approved initial test slots only; these are not measured optimal hours."""
    if not isinstance(cfg.social_post_times, str):
        return ()
    slots = tuple(part.strip() for part in cfg.social_post_times.split(",") if part.strip())
    if not slots or len(slots) != len(set(slots)) or not set(slots) <= set(SOCIAL_POST_SLOTS):
        return ()
    return slots


def pilot_active(cfg: WorkerConfig, now: datetime) -> bool:
    """Pure feature/window/config check; global role/login/quiet/send guards still apply."""
    window = _pilot_window(cfg)
    if window is None or not isinstance(now, datetime) or now.tzinfo is None:
        return False
    if type(cfg.social_enabled) is not bool or type(cfg.editorial_enabled) is not bool:
        return False
    if cfg.social_enabled is not True and cfg.editorial_enabled is not True:
        return False
    if not social_post_slots(cfg):
        return False
    if any(type(getattr(cfg, key)) is not int or not 0 <= getattr(cfg, key) <= cap for key, cap in SOCIAL_LIMITS.items()):
        return False
    return window[0] <= now.astimezone(timezone.utc) < window[1]


def _social_limit(name: str, default: int, cap: int) -> int:
    value = settings.get("growth." + name)
    if value is None:
        return default
    if isinstance(value, str):
        raw = value.strip()
        if not raw or not raw.lstrip("+-").isdigit() or raw in {"+", "-"}:
            return 0
        try:
            value = int(raw)
        except ValueError:
            return 0
    if type(value) is not int:
        return 0
    return max(0, min(cap, value))


def load_worker_config() -> WorkerConfig:
    d = WorkerConfig()
    try:
        return WorkerConfig(
            enabled=settings.get_bool("growth.enabled", d.enabled),
            scan_interval_min=settings.get_int("growth.scan_interval_min", d.scan_interval_min),
            auto_post_min_relevance=settings.get_int("growth.auto_post_min_relevance", d.auto_post_min_relevance),
            max_post_age_hours=settings.get_int("growth.max_post_age_hours", d.max_post_age_hours),
            author_cooldown_days=settings.get_int("growth.author_cooldown_days", d.author_cooldown_days),
            posts_per_keyword=settings.get_int("growth.posts_per_keyword", d.posts_per_keyword),
            vietnamese_only=settings.get_bool("growth.vietnamese_only", d.vietnamese_only),
            top_level_only=settings.get_bool("growth.top_level_only", d.top_level_only),
            telegram_review=settings.get_bool("growth.telegram_review", d.telegram_review),
            search_top=settings.get_bool("growth.search_top", d.search_top),
            min_reach=settings.get_int("growth.min_reach", d.min_reach),
            own_posts_enabled=settings.get_bool("growth.own_posts_enabled", d.own_posts_enabled),
            own_post_times=str(settings.get("growth.own_post_times") or d.own_post_times),
            followup_enabled=settings.get_bool("growth.followup_enabled", d.followup_enabled),
            followup_max_per_day=settings.get_int("growth.followup_max_per_day", d.followup_max_per_day),
            followup_lookback_hours=settings.get_int("growth.followup_lookback_hours", d.followup_lookback_hours),
            quiet_hours=str(settings.get("growth.quiet_hours") or "00:30-06:30"),
            max_searches_per_scan=settings.get_int("growth.max_searches_per_scan", 10),
            social_enabled=settings.get_bool("growth.social_enabled", False),
            editorial_enabled=settings.get_bool("growth.editorial_enabled", False),
            social_pilot_start=settings.get_str("growth.social_pilot_start", ""),
            social_pilot_end=settings.get_str("growth.social_pilot_end", ""),
            social_post_times=settings.get_str("growth.social_post_times", d.social_post_times),
            **{key: _social_limit(key, getattr(d, key), cap) for key, cap in SOCIAL_LIMITS.items()},
        )
    except Exception as exc:
        logger.warning("growth: không đọc được cài đặt worker, dùng mặc định — TẮT (%s)", exc)
        return d


# Neo theo gốc project, không theo thư mục đang đứng. storage/ ngoài git (cùng chỗ cashback.sqlite, PLAN-263).
_ROOT = Path(__file__).resolve().parents[5]
DB_PATH = Path(os.getenv("THREADS_GROWTH_DB_PATH") or _ROOT / "storage" / "data" / "threads_growth.sqlite")
DEMO_DB_PATH = _ROOT / "storage" / "data" / "threads_growth_demo.sqlite"

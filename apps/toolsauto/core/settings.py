import logging
import os
import time
from typing import Any

from sqlalchemy.orm import Session

import toolsauto.config as config
from toolsauto.core.database.models import RuntimeSetting, RuntimeSettingAudit


# Danh mục cài đặt nằm ở settings_catalog.py (PLAN-261 đợt 7); tên cũ vẫn import được từ đây.
from toolsauto.core.settings_catalog import SETTINGS, SettingSpec, _getattr_default  # noqa: F401

logger = logging.getLogger(__name__)


# Snapshot process env at import (before dashboard overrides mutate os.environ).
_ENV_BOOTSTRAP: dict[str, str] = {
    "TELEGRAM_BOT_TOKEN": (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip(),
    "TELEGRAM_CHAT_ID": (os.environ.get("TELEGRAM_CHAT_ID") or "").strip(),
    "GOOGLE_API_KEY": (
        (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    ),
    "OPENROUTER_API_KEY": (os.environ.get("OPENROUTER_API_KEY") or "").strip(),
    "OPENROUTER_MODEL": (os.environ.get("OPENROUTER_MODEL") or "openrouter/free").strip(),
}


_ENV_KEY_OVERRIDES: dict[str, str] = {
    "viral_min_views": "VIRAL_MIN_VIEWS",
    "viral_max_videos_per_channel": "VIRAL_MAX_VIDEOS_PER_CHANNEL",
}


def env_var_name_for(spec: SettingSpec) -> str:
    if spec.env_var_name:
        return spec.env_var_name
    return _ENV_KEY_OVERRIDES.get(spec.key, spec.key.upper())


def _config_attr(key: str) -> str | None:
    """Tên biến trong ``toolsauto.config`` ứng với một cài đặt (trùng tên khoá hoặc tên biến môi trường)."""
    sp = SETTINGS.get(key)
    for attr in (key, env_var_name_for(sp) if sp else key.upper()):
        if hasattr(config, attr):
            return attr
    return None


# Giá trị lúc khởi động của mọi cài đặt, chụp trước khi có ghi đè: «Đặt lại về mặc định» trả về đúng giá trị này (PLAN-271).
_BOOT_CONFIG: dict[str, Any] = {k: getattr(config, attr) for k in SETTINGS if (attr := _config_attr(k))}
_BOOT_ENV: dict[str, str | None] = {k: os.environ.get(env_var_name_for(s)) for k, s in SETTINGS.items()}
# Khoá đang bị ghi đè trong tiến trình này: ghi đè bị xoá ở tiến trình khác thì lần áp dụng sau phải trả về mặc định.
_pushed_keys: set[str] = set()


def resolve_setting_source(spec: SettingSpec, has_db_override: bool) -> str:
    """
    Where the UI should describe the effective value as coming from:
    database (runtime override), environment (.env / process env), or default (built-in fallback).
    """
    if spec.env_only:
        if spec.key == "GOOGLE_API_KEY":
            has_env = bool(
                (os.environ.get("GEMINI_API_KEY") or "").strip()
                or (os.environ.get("GOOGLE_API_KEY") or "").strip()
            )
            return "environment" if has_env else "default"
        ev = env_var_name_for(spec)
        val = os.environ.get(ev)
        return "environment" if val not in (None, "") else "default"
    if has_db_override:
        return "database"
    ev = env_var_name_for(spec)
    if os.environ.get(ev) is not None and os.environ.get(ev) != "":
        return "environment"
    return "default"


def pair_secondary_keys() -> frozenset[str]:
    """Keys that are rendered inside their partner row (pair_with)."""
    return frozenset(s.pair_with for s in SETTINGS.values() if s.pair_with)


AI_STUDIO_TEMPLATE_KEYS: tuple[str, ...] = tuple(
    k for k, s in SETTINGS.items() if s.studio_only
)


def is_studio_only(spec: SettingSpec) -> bool:
    return spec.studio_only


def list_specs_for_settings_ui() -> dict[str, list[SettingSpec]]:
    """Settings page sections — excludes AI Studio–only prompt/template keys."""
    grouped: dict[str, list[SettingSpec]] = {}
    for spec in SETTINGS.values():
        if spec.studio_only:
            continue
        grouped.setdefault(spec.section, []).append(spec)
    for sec in grouped:
        grouped[sec].sort(key=lambda s: s.title.lower())
    return dict(sorted(grouped.items(), key=lambda kv: kv[0].lower()))


def section_visible_count(specs: list[SettingSpec]) -> int:
    """Card count after collapsing pair_with secondaries."""
    sec = pair_secondary_keys()
    return len(specs) - sum(1 for s in specs if s.key in sec)


_CACHE_TTL_SEC = 3.0
_cache_ts: float = 0.0
_cache_values: dict[str, Any] = {}


def _cast_value(spec: SettingSpec, raw: str | None) -> Any:
    if raw is None:
        return None
    s = str(raw).strip()
    if spec.type == "int":
        return int(float(s))  # support "10.0" submissions
    if spec.type == "float":
        return float(s)
    if spec.type == "bool":
        return s.lower() in ("1", "true", "yes", "on")
    if spec.type == "enum":
        if spec.choices and s not in spec.choices:
            raise ValueError(f"Invalid choice for {spec.key}")
        return s
    return s


def _validate(spec: SettingSpec, value: Any) -> Any:
    if value is None:
        return value
    if spec.type in ("int", "float"):
        if spec.min is not None and float(value) < float(spec.min):
            raise ValueError(f"{spec.key} must be >= {spec.min}")
        if spec.max is not None and float(value) > float(spec.max):
            raise ValueError(f"{spec.key} must be <= {spec.max}")
    if spec.type == "enum":
        if spec.choices and value not in spec.choices:
            raise ValueError(f"{spec.key} must be one of: {', '.join(spec.choices)}")
    return value


def get_overrides(db: Session, use_cache: bool = True) -> dict[str, Any]:
    global _cache_ts, _cache_values
    now = time.time()
    if use_cache and _cache_values and (now - _cache_ts) < _CACHE_TTL_SEC:
        return dict(_cache_values)

    rows = db.query(RuntimeSetting).all()
    values: dict[str, Any] = {}
    for r in rows:
        spec = SETTINGS.get(r.key)
        if not spec:
            continue
        try:
            values[r.key] = _validate(spec, _cast_value(spec, r.value))
        except Exception:
            # ignore invalid stored values (do not break runtime)
            continue
    _cache_values = dict(values)
    _cache_ts = now
    return dict(values)


def get_effective(db: Session, key: str) -> Any:
    spec = SETTINGS.get(key)
    if not spec:
        raise KeyError(key)
    if spec.env_only:
        return spec.default_getter()
    overrides = get_overrides(db, use_cache=True)
    if key in overrides:
        return overrides[key]
    return spec.default_getter()


def get(key: str, db: Session = None, default: Any = None) -> Any:
    """Safe getter that can instantiate its own DB session if needed, avoiding boilerplate in workers."""
    spec = SETTINGS.get(key)
    if not spec:
        return default
        
    def _fetch(session: Session):
        if spec.env_only:
            return spec.default_getter()
        overrides = get_overrides(session, use_cache=True)
        return overrides.get(key, spec.default_getter())

    from toolsauto.core.database.core import SessionLocal
    if db is not None:
        return _fetch(db)
    else:
        with SessionLocal() as new_db:
            return _fetch(new_db)

def get_int(key: str, default: int = 0, db: Session = None) -> int:
    try:
        val = get(key, db=db, default=default)
        return int(val) if val is not None else default
    except (ValueError, TypeError):
        return default

def get_bool(key: str, default: bool = False, db: Session = None) -> bool:
    val = get(key, db=db, default=default)
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.lower() in ('true', '1', 't', 'y', 'yes')
    return default

def get_str(key: str, default: str = "", db: Session = None) -> str:
    val = get(key, db=db, default=default)
    return str(val) if val is not None else default
    
def get_json(key: str, default: Any = None, db: Session = None) -> Any:
    import json
    val = get(key, db=db, default=None)
    if not val:
        return default
    try:
        if isinstance(val, str):
            return json.loads(val)
        return val
    except Exception:
        return default

def apply_runtime_overrides_to_config(db: Session) -> dict[str, Any]:
    """
    Apply DB overrides to this process's in-memory config module + os.environ.
    Returns the effective overrides applied.
    """
    overrides = get_overrides(db, use_cache=True)
    for key in _pushed_keys - overrides.keys():
        _restore_config_after_reset(key)
    for key, value in overrides.items():
        sp = SETTINGS.get(key)
        if sp and sp.env_only:
            continue
        _push_config_value(key, value)
    _enforce_publish_hard_floors()
    return overrides


def _enforce_publish_hard_floors() -> None:
    """Defense in depth: even stale env/DB cannot undercut antiban floors."""
    conc = max(
        1,
        min(
            int(config.MAX_CONCURRENT_ACCOUNTS_MAX),
            int(getattr(config, "MAX_CONCURRENT_ACCOUNTS", 2) or 2),
        ),
    )
    config.MAX_CONCURRENT_ACCOUNTS = conc
    os.environ["MAX_CONCURRENT_ACCOUNTS"] = str(conc)

    floor = int(config.POST_DELAY_MIN_FLOOR)
    dmin = max(floor, int(getattr(config, "POST_DELAY_MIN_SEC", floor) or floor))
    dmax = max(dmin, int(getattr(config, "POST_DELAY_MAX_SEC", 90) or 90))
    config.POST_DELAY_MIN_SEC = dmin
    config.POST_DELAY_MAX_SEC = dmax
    os.environ["POST_DELAY_MIN_SEC"] = str(dmin)
    os.environ["POST_DELAY_MAX_SEC"] = str(dmax)


def _push_config_value(key: str, value: Any) -> None:
    """Write override into config module and matching process env vars."""
    if value is None:
        return
    _pushed_keys.add(key)
    sp = SETTINGS.get(key)
    ev = env_var_name_for(sp) if sp else key.upper()

    if key == "GOOGLE_API_KEY":
        s = str(value)
        setattr(config, "GOOGLE_API_KEY", s)
        setattr(config, "GEMINI_API_KEY", s)
        os.environ["GOOGLE_API_KEY"] = s
        os.environ["GEMINI_API_KEY"] = s
        return

    if key in ("OPENROUTER_API_KEY", "OPENROUTER_MODEL", "OPENROUTER_BASE_URL"):
        s = str(value)
        setattr(config, key, s)
        os.environ[key] = s
        return

    # Flat keys (SAFE_MODE) and dotted keys (worker.tick_seconds → WORKER_TICK_SECONDS)
    attr = _config_attr(key)
    if attr:
        setattr(config, attr, value)

    if ev:
        os.environ[ev] = str(value)
    if key in (
        "publish.max_concurrent_accounts",
        "publish.delay_min_sec",
        "publish.delay_max_sec",
        "MAX_CONCURRENT_ACCOUNTS",
        "POST_DELAY_MIN_SEC",
        "POST_DELAY_MAX_SEC",
    ):
        _enforce_publish_hard_floors()


def refresh_integration_notifiers() -> None:
    """Re-bind Telegram notifier from current config (after dashboard save)."""
    try:
        from toolsauto.core.notifier.service import NotifierService, TelegramNotifier

        token = (getattr(config, "TELEGRAM_BOT_TOKEN", None) or "").strip()
        chat = (getattr(config, "TELEGRAM_CHAT_ID", None) or "").strip()
        if token and chat:
            NotifierService.replace(TelegramNotifier(token, chat))
        else:
            NotifierService.unregister_prefix("telegram:")
    except Exception:
        logger = __import__("logging").getLogger(__name__)
        logger.exception("refresh_integration_notifiers failed")


def load_runtime_settings_into_process(db: Session) -> dict[str, Any]:
    """Startup / after-save: DB overrides → config → notifier."""
    applied = apply_runtime_overrides_to_config(db)
    refresh_integration_notifiers()
    return applied


def upsert_setting(db: Session, key: str, raw_value: str | None, updated_by: str | None = None) -> Any:
    spec = SETTINGS.get(key)
    if not spec:
        raise ValueError("Unsupported key")
    if spec.env_only:
        raise ValueError("This setting is environment-only and cannot be changed from the dashboard")
    value = _validate(spec, _cast_value(spec, raw_value))
    if key in ("publish.delay_min_sec", "publish.delay_max_sec") and value is not None:
        other_key = "publish.delay_max_sec" if key == "publish.delay_min_sec" else "publish.delay_min_sec"
        other = get_int(
            other_key,
            config.POST_DELAY_MAX_SEC if other_key.endswith("max_sec") else config.POST_DELAY_MIN_SEC,
            db=db,
        )
        if key == "publish.delay_min_sec" and int(value) > int(other):
            raise ValueError("publish.delay_min_sec must be <= publish.delay_max_sec")
        if key == "publish.delay_max_sec" and int(value) < int(other):
            raise ValueError("publish.delay_max_sec must be >= publish.delay_min_sec")
    stored_value = str(value) if value is not None else None

    row = db.query(RuntimeSetting).filter(RuntimeSetting.key == key).first()
    old_value = row.value if row else None
    if row:
        row.value = stored_value
        row.type = spec.type
        row.updated_by = updated_by
    else:
        row = RuntimeSetting(key=key, value=stored_value, type=spec.type, updated_by=updated_by)
        db.add(row)

    db.add(
        RuntimeSettingAudit(
            key=key,
            old_value=old_value,
            new_value=stored_value,
            action="UPSERT",
            updated_by=updated_by,
        )
    )
    db.commit()
    # bust cache
    global _cache_ts, _cache_values
    _cache_ts = 0.0
    _cache_values = {}
    _push_config_value(key, value)
    if key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        refresh_integration_notifiers()
    return value


def reset_setting(db: Session, key: str, updated_by: str | None = None) -> None:
    spec = SETTINGS.get(key)
    if not spec:
        raise ValueError("Unsupported key")
    if spec.env_only:
        raise ValueError("This setting is environment-only and cannot be reset from the dashboard")
    row = db.query(RuntimeSetting).filter(RuntimeSetting.key == key).first()
    old_value = row.value if row else None
    if row:
        db.delete(row)
    db.add(
        RuntimeSettingAudit(
            key=key,
            old_value=old_value,
            new_value=None,
            action="RESET",
            updated_by=updated_by,
        )
    )
    db.commit()
    global _cache_ts, _cache_values
    _cache_ts = 0.0
    _cache_values = {}
    _restore_config_after_reset(key)
    if key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GOOGLE_API_KEY", "OPENROUTER_API_KEY", "OPENROUTER_MODEL"):
        apply_runtime_overrides_to_config(db)
        refresh_integration_notifiers()


def _restore_config_after_reset(key: str) -> None:
    """After deleting DB override, put config/env back to process-boot .env snapshot."""
    _pushed_keys.discard(key)
    boot = _ENV_BOOTSTRAP.get(key, "")
    if key == "GOOGLE_API_KEY":
        setattr(config, "GOOGLE_API_KEY", boot)
        setattr(config, "GEMINI_API_KEY", boot)
        if boot:
            os.environ["GOOGLE_API_KEY"] = boot
            os.environ["GEMINI_API_KEY"] = boot
        else:
            os.environ.pop("GOOGLE_API_KEY", None)
            os.environ.pop("GEMINI_API_KEY", None)
        return
    if key in ("OPENROUTER_API_KEY", "OPENROUTER_MODEL"):
        default = "openrouter/free" if key == "OPENROUTER_MODEL" else ""
        val = boot or default
        setattr(config, key, val)
        if boot:
            os.environ[key] = boot
        else:
            os.environ.pop(key, None)
            if key == "OPENROUTER_MODEL":
                setattr(config, key, default)
        return
    if key in _BOOT_CONFIG:
        setattr(config, _config_attr(key), _BOOT_CONFIG[key])
    ev = env_var_name_for(SETTINGS[key]) if key in SETTINGS else key
    boot_env = _BOOT_ENV.get(key)
    if boot_env is None:
        os.environ.pop(ev, None)
    else:
        os.environ[ev] = boot_env
    if key.startswith("publish."):
        _enforce_publish_hard_floors()


_last_safe_mode: bool | None = None


def safe_mode_on(db: Session | None = None) -> bool:
    """Chế độ chạy thử đang bật không. Nguồn duy nhất là cài đặt ``SAFE_MODE``: nút trên web ghi vào đó, chưa ghi thì
    lấy .env. Đọc thẳng DB mỗi lần gọi vì nút bấm ở tiến trình web còn bài gửi từ tiến trình bảo trì (PLAN-271).

    DB lỗi thì giữ kết quả đọc được gần nhất, để đang chạy thử không thành đăng thật.
    """
    global _last_safe_mode
    try:
        if db is not None:
            overrides = get_overrides(db, use_cache=False)
        else:
            from toolsauto.core.database.core import SessionLocal

            with SessionLocal() as own:
                overrides = get_overrides(own, use_cache=False)
    except Exception as exc:
        known = bool(config.SAFE_MODE) if _last_safe_mode is None else _last_safe_mode
        logger.warning("[SAFE_MODE] Không đọc được DB, giữ trạng thái gần nhất (%s): %s", "bật" if known else "tắt", exc)
        return known
    _last_safe_mode = bool(overrides.get("SAFE_MODE", config.SAFE_MODE))
    return _last_safe_mode


def list_sections() -> list[str]:
    return sorted({spec.section for spec in SETTINGS.values()})


def list_specs_by_section() -> dict[str, list[SettingSpec]]:
    grouped: dict[str, list[SettingSpec]] = {}
    for spec in SETTINGS.values():
        grouped.setdefault(spec.section, []).append(spec)
    for sec in grouped:
        grouped[sec].sort(key=lambda s: s.title.lower())
    return dict(sorted(grouped.items(), key=lambda kv: kv[0].lower()))


def normalize_for_compare(key: str, raw_value: str | None) -> Any:
    """Cast+validate a raw form value to python type for stable comparisons."""
    spec = SETTINGS.get(key)
    if not spec:
        raise ValueError("Unsupported key")
    return _validate(spec, _cast_value(spec, raw_value))


def default_value(key: str) -> Any:
    spec = SETTINGS.get(key)
    if not spec:
        raise ValueError("Unsupported key")
    return spec.default_getter()

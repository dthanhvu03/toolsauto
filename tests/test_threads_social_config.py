"""PLAN201 default-off config and pure pilot clocks; runtime settings are mocked."""
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone

import pytest

from toolsauto.core import settings
from toolsauto.features.threads.growth.config import (
    GrowthLimits, SOCIAL_LIMITS, SOCIAL_POST_SLOTS, WorkerConfig, load_worker_config,
    pilot_active, pilot_adopted, social_post_slots,
)

ICT = timezone(timedelta(hours=7))
START = datetime(2026, 11, 29, 11, 0, tzinfo=ICT)
END = START + timedelta(days=7)


@pytest.fixture
def overrides(monkeypatch):
    values = {}
    def fake_get(key, db=None, default=None):
        if key in values:
            return values[key]
        spec = settings.SETTINGS.get(key)
        return spec.default_getter() if spec else default
    monkeypatch.setattr(settings, "get", fake_get)
    return values


def active_config(**changes):
    args = dict(social_enabled=True, social_pilot_start=START.isoformat(), social_pilot_end=END.isoformat())
    args.update(changes)
    return WorkerConfig(**args)


def test_dataclass_and_registry_new_flags_are_default_off(overrides):
    raw = WorkerConfig()
    loaded = load_worker_config()
    assert raw.social_enabled is raw.editorial_enabled is False
    assert loaded.social_enabled is loaded.editorial_enabled is False
    assert raw.social_pilot_start == raw.social_pilot_end == ""
    assert not pilot_adopted(raw) and not pilot_active(raw, START)
    assert loaded.social_post_times == "11:45,17:30,20:15"
    for key, cap in SOCIAL_LIMITS.items():
        spec = settings.SETTINGS["growth." + key]
        assert spec.default_getter() == getattr(raw, key) == cap
        assert spec.min == 0 and spec.max == cap
    assert settings.SETTINGS["growth.social_enabled"].default_getter() is False
    assert settings.SETTINGS["growth.editorial_enabled"].default_getter() is False


def test_exact_new_field_registry_set_and_existing_limits_preserved():
    fields = {name for name in asdict(WorkerConfig()) if name.startswith("social_") or name == "editorial_enabled"}
    assert len(fields) == 11
    assert all("growth." + name in settings.SETTINGS for name in fields)
    assert WorkerConfig().own_post_times == "11:45, 20:15"
    assert WorkerConfig().own_posts_enabled is True
    assert WorkerConfig().followup_max_per_day == 15
    assert GrowthLimits().max_replies_per_day == 25 and GrowthLimits().max_replies_per_hour == 5
    assert settings.SETTINGS["growth.own_post_times"].default_getter() == "11:45, 20:15"
    assert "chưa chứng minh" in settings.SETTINGS["growth.social_post_times"].description


@pytest.mark.parametrize("flag", ["social_enabled", "editorial_enabled"])
def test_one_explicit_flag_and_valid_window_are_sufficient(flag):
    cfg = active_config(social_enabled=False, **{flag: True}) if flag != "social_enabled" else active_config()
    assert pilot_active(cfg, START)
    assert pilot_active(cfg, START + timedelta(days=6, hours=23))
    assert not pilot_active(cfg, START - timedelta(microseconds=1))
    assert not pilot_active(cfg, END)
    assert not pilot_active(cfg, END + timedelta(days=100))
    assert pilot_adopted(cfg)


def test_adopted_survives_expiry_and_flags_off_without_reviving_old_mode():
    cfg = active_config(social_enabled=False, editorial_enabled=False)
    assert pilot_adopted(cfg)
    assert not pilot_active(cfg, START)
    assert not pilot_active(cfg, END + timedelta(days=100))
    assert pilot_adopted(replace(cfg, social_post_times="invalid"))


@pytest.mark.parametrize("start,end", [
    ("", ""), ("", END.isoformat()), (START.isoformat(), ""),
    ("not a timestamp", END.isoformat()), (START.replace(tzinfo=None).isoformat(), END.isoformat()),
    (START.isoformat(), END.replace(tzinfo=None).isoformat()),
    (END.isoformat(), START.isoformat()), (START.isoformat(), START.isoformat()),
    (START.isoformat(), (END + timedelta(microseconds=1)).isoformat()),
    (None, END.isoformat()), (START.isoformat(), 123),
])
def test_invalid_absent_naive_or_overlong_window_never_activates(start, end):
    cfg = active_config(social_pilot_start=start, social_pilot_end=end)
    assert not pilot_adopted(cfg)
    assert not pilot_active(cfg, START)


def test_iso_z_offsets_and_exact_seven_days_use_elapsed_utc_time():
    utc_start = START.astimezone(timezone.utc)
    cfg = active_config(social_pilot_start=utc_start.isoformat().replace("+00:00", "Z"),
                        social_pilot_end=END.isoformat())
    assert pilot_adopted(cfg) and pilot_active(cfg, utc_start)
    assert not pilot_active(cfg, END.astimezone(timezone.utc))
    assert not pilot_active(cfg, START.replace(tzinfo=None))
    assert not pilot_active(cfg, "2026-11-29")


@pytest.mark.parametrize("flags", [dict(social_enabled=False, editorial_enabled=False),
    dict(social_enabled=1, editorial_enabled=False), dict(social_enabled="true", editorial_enabled=False)])
def test_boolean_truthiness_does_not_grant_activation(flags):
    assert not pilot_active(active_config(**flags), START)


@pytest.mark.parametrize("raw", ["", "09:00", "11:45,09:00", "11:45,11:45", 123, None])
def test_unapproved_or_duplicate_post_slots_hold_pilot(raw):
    cfg = active_config(social_post_times=raw)
    assert not social_post_slots(cfg)
    assert not pilot_active(cfg, START)


def test_slots_remain_initial_tests_and_allow_approved_subsets():
    assert social_post_slots(active_config()) == SOCIAL_POST_SLOTS
    assert social_post_slots(active_config(social_post_times=" 17:30 , 20:15 ")) == ("17:30", "20:15")


@pytest.mark.parametrize("name,cap", list(SOCIAL_LIMITS.items()))
@pytest.mark.parametrize("invalid", ["over", -1, True, 1.5, "2"])
def test_direct_dataclass_invalid_or_excess_cap_fails_closed(name, cap, invalid):
    value = cap + 1 if invalid == "over" else invalid
    cfg = replace(active_config(), **{name: value})
    assert not pilot_active(cfg, START)


@pytest.mark.parametrize("name,cap", list(SOCIAL_LIMITS.items()))
def test_loader_clamps_caps_and_registry_rejects_out_of_range(overrides, name, cap):
    overrides.update({"growth.social_enabled": True, "growth.social_pilot_start": START.isoformat(),
                      "growth.social_pilot_end": END.isoformat(), "growth." + name: cap + 100})
    cfg = load_worker_config()
    assert getattr(cfg, name) == cap and pilot_active(cfg, START)
    with pytest.raises(ValueError):
        settings.normalize_for_compare("growth." + name, str(cap + 1))
    with pytest.raises(ValueError):
        settings.normalize_for_compare("growth." + name, "-1")
    overrides["growth." + name] = -5
    assert getattr(load_worker_config(), name) == 0


@pytest.mark.parametrize("raw,expected", [("2", 2), (" 1 ", 1), ("not-an-int", 0), ("1.5", 0),
                                         (1.5, 0), (True, 0), (None, 3)])
def test_loader_malformed_limits_do_not_create_extra_allowance(overrides, raw, expected):
    overrides["growth.social_originals_per_day"] = raw
    assert load_worker_config().social_originals_per_day == expected


def test_loading_keys_never_writes_settings_or_roles(overrides, monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError("configuration load attempted a write")
    monkeypatch.setattr(settings, "upsert_setting", forbidden)
    monkeypatch.setattr(settings, "reset_setting", forbidden)
    overrides.update({"growth.social_enabled": True, "growth.editorial_enabled": True,
                      "growth.social_pilot_start": START.isoformat(), "growth.social_pilot_end": END.isoformat()})
    cfg = load_worker_config()
    assert cfg.social_enabled is cfg.editorial_enabled is True
    assert pilot_active(cfg, START)


def test_settings_failure_keeps_new_features_and_worker_off(monkeypatch):
    def failed(*_args, **_kwargs):
        raise RuntimeError("synthetic unavailable settings")
    monkeypatch.setattr(settings, "get", failed)
    cfg = load_worker_config()
    assert cfg.enabled is cfg.social_enabled is cfg.editorial_enabled is False
    assert not pilot_adopted(cfg)


@pytest.mark.parametrize("flags", [dict(social_enabled="true", editorial_enabled=True),
                                   dict(social_enabled=True, editorial_enabled=1)])
def test_one_valid_flag_does_not_authorize_another_malformed_flag(flags):
    assert not pilot_active(active_config(**flags), START)

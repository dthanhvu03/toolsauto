# PLAN201 phase5B config contract

WorkerConfig adds social_enabled=False,editorial_enabled=False,social_pilot_start='',social_pilot_end='',social_post_times='11:45,17:30,20:15',social_originals_per_day=3,social_openers_per_day=3,social_continuations_per_day=2,social_max_candidates_per_scan=10,social_max_drafts_per_scan=3,social_max_sources_per_scan=4. Registry keys prefix those exact names with growth. Existing WorkerConfig fields, role defaults, old own_post_times and GrowthLimits are unchanged.

`pilot_active(cfg, now)` is pure and requires both flags strictlyboolean, at least oneTrue; valid timezone-aware start/end with0<duration<=7days; start<=now<end inUTC; each direct dataclass cap has strictint type0..approvedmax; social_post_slots is a nonempty unique subset of11:45,17:30,20:15. Invalid/absent/naive/reversed/overlong clocks returnFalse. It does not perform globalworker/accountrole/login/quiet/policy/hold checks, which the publisher must retain.

`pilot_adopted(cfg)` is pure and checks only a valid nonempty bounded start/end window, independent of now or flags/caps. A valid past pilot therefore remains adopted after expiry/feature-off. This is essential for preventing automatic legacy sale/deal fallback. Important: when strings are nonempty but malformed, adopted=False is not permission to revive old sale mode; integration should hold/skip malformed attempted pilot configuration separately.

`social_post_slots(cfg)` returns the normalized approved unique slot tuple, or()forinvalid/unapproved/duplicates. Slot descriptions truthfully identify these as initial test hours, not verified optimal hours. Publisher keeps existing jitter/window; these helpers don't schedule anything.

`load_worker_config` reads new keys through existing getters only, creates no overrides/DDL or roleJSON. Configured integer caps clamp0..approvedmax; malformed/bool/nonintegral raw values become0. UnsetNone uses documented default. Direct invalid dataclass values fail pilot_active rather than grant more allowance. Registry min/max validation also rejects out-of-bounds submissions. Settingsreadfailure retains existing failclosed disabledWorkerConfig, both new flagsFalse.

No production DB/role/settings/process was modified. Flags remain defaultoff; deployment/role/schema/public activation gates remain separate.

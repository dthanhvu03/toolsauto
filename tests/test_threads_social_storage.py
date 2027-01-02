"""PLAN-201 phase2: real temporary SQLite; no browser, model or production DB."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import json
import sqlite3

import pytest

from toolsauto.features.threads.growth.social_storage import PUBLIC_HOLD_LIMIT, SocialStorage, text_sha256
from tests.parts import Parts

worker = Parts("toolsauto.features.threads.growth.worker", "toolsauto.features.threads.growth.cycle")

NOW = datetime(2026, 11, 29, 14, 0, tzinfo=timezone(timedelta(hours=7)))


@pytest.fixture
def store(tmp_path):
    result = SocialStorage(tmp_path / "growth.sqlite")
    result.initialize_schema()
    return result


def draft_bindings(key):
    text = "Góp một chi tiết đúng ngữ cảnh " + key
    return dict(context_sha256=text_sha256("context " + key), voice_sha256=text_sha256("voice"),
                policy_sha256=text_sha256("policy"), draft_sha256=text_sha256(text))


def draft(store, key="a", *, lane="opener", account="us28qt", native_ref=None, slot=None, now=NOW):
    text = "Góp một chi tiết đúng ngữ cảnh " + key
    bindings = draft_bindings(key)
    return store.create_action(key, account=account, lane=lane, text=text, bindings=bindings,
                               root_thread="root" if lane != "original" else None,
                               parent_thread="parent" if lane != "original" else None,
                               native_ref=native_ref, slot=slot, now=now)


def approve(store, action):
    assert store.approve_action(action["action_key"], bindings=action["bindings"], now=NOW)


def claim(store, action, **changes):
    args = dict(account=action["account"], bindings=action["bindings"], identity_account=action["account"],
                enabled=True, role_allowed=True, quiet=False, now=NOW)
    args.update(changes)
    if action["lane"] == "original" and "preflight" not in args:
        claim_at = args.get("now", NOW)
        args["preflight"] = {"baseline_read": True, "baseline_ids": [], "baseline_read_at": claim_at.isoformat()}
    return store.claim_action(action["action_key"], **args)


def proof(action, *, when=NOW + timedelta(seconds=1)):
    from toolsauto.features.threads.growth.config import ACCOUNTS
    code = "posted_" + action["action_key"]
    author = ACCOUNTS[action["account"]].handle
    evidence = dict(verified=True, action_key=action["action_key"], account=action["account"],
                    draft_sha256=action["draft_sha256"], submitted_at=action["submitted_at"],
                    parent_thread=action["parent_thread"], is_original=action["lane"] == "original",
                    url=f"https://www.threads.com/@{author}/post/{code}", thread_id=code,
                    author=author, content=action["text"], observed_at=when.isoformat())
    if action["lane"] == "original":
        preflight = action["proof"]
        evidence.update(fresh=True, baseline_ids=preflight["baseline_ids"], baseline_read=True,
                        baseline_read_at=preflight["baseline_read_at"], source="fresh_page_payload",
                        parent_code=None, created_at=when.isoformat())
    else:
        evidence.update(parent_code=action["parent_thread"], parent_source="reply_relation")
    return evidence


def native_schema(store):
    with sqlite3.connect(store.db_path) as conn:
        conn.executescript("""
        CREATE TABLE growth_posts(id INTEGER PRIMARY KEY,account TEXT,status TEXT,actual_reply TEXT,
          suggested_reply TEXT,created_at TEXT,posted_at TEXT,reply_url TEXT,error_message TEXT);
        CREATE TABLE own_posts(id INTEGER PRIMARY KEY,account TEXT,status TEXT,text TEXT,slot TEXT,
          created_at TEXT,post_url TEXT,error_message TEXT);
        CREATE TABLE followups(id INTEGER PRIMARY KEY,growth_post_id INTEGER,status TEXT,reply_text TEXT,
          created_at TEXT,reply_url TEXT,error_message TEXT);
        """)


def add_native_growth(store, key, *, status="approved", account="us28qt", text="draft", when=NOW, url=None):
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("INSERT INTO growth_posts VALUES(?,?,?,?,?,?,?,?,?)",
                     (key, account, status, text, text, when.isoformat(),
                      when.isoformat() if status == "posted" else None, url, None))


def historical(store, key, when, *, lane="acquisition", native_ref=None, url=None, slot=None):
    action = draft(store, key, lane=lane, native_ref=native_ref, slot=slot, now=when)
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("UPDATE growth_public_actions SET state='posted',posted_at=?,proof_url=? WHERE action_key=?",
                     (when.isoformat(), url or f"https://www.threads.com/@us28qt/post/{key}", key))
    return action


def test_constructor_is_lazy_and_schema_is_explicit_additive_idempotent(tmp_path, monkeypatch):
    path = tmp_path / "not-yet.sqlite"
    real_connect = sqlite3.connect
    def forbidden(*_args, **_kwargs):
        raise AssertionError("constructor opened SQLite")
    monkeypatch.setattr(sqlite3, "connect", forbidden)
    candidate = SocialStorage(path)
    SocialStorage()
    assert not path.exists()
    monkeypatch.setattr(sqlite3, "connect", real_connect)
    with pytest.raises(FileNotFoundError):
        candidate.unsettled("us28qt")
    candidate.initialize_schema()
    candidate.initialize_schema()
    with sqlite3.connect(path) as conn:
        tables = {x[0] for x in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == {"growth_conversations", "growth_public_actions"}


def test_reads_do_not_initialize_missing_tables(tmp_path):
    path = tmp_path / "legacy.sqlite"
    sqlite3.connect(path).close()
    candidate = SocialStorage(path)
    assert candidate.unsettled("us28qt") == []
    with pytest.raises(sqlite3.OperationalError):
        candidate.get_action("missing")
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0] == 0


def test_draft_and_native_dedupe_never_rewrite_payload(store):
    first = draft(store, native_ref="growth_posts:1")
    assert draft(store, native_ref="growth_posts:1")["action_key"] == first["action_key"]
    same = {k: first[k] for k in ["account", "lane", "text", "bindings", "root_thread", "parent_thread", "native_ref"]}
    assert store.create_action("alias", **same)["action_key"] == "a"
    with pytest.raises(ValueError):
        draft(store, "different", native_ref="growth_posts:1")
    with pytest.raises(ValueError):
        store.create_action("a", **{**same, "text": "altered"})
    assert store.get_action("a")["state"] == "draft"
    assert store.list_actions("us28qt", states=("draft",))[0]["text"] == first["text"]


@pytest.mark.parametrize("key", ["context_sha256", "voice_sha256", "policy_sha256", "draft_sha256"])
def test_approval_and_claim_bind_every_hash(store, key):
    action = draft(store)
    bad = {**action["bindings"], key: text_sha256("changed")}
    assert not store.approve_action("a", bindings=bad)
    approve(store, action)
    assert not claim(store, action, bindings=bad).allowed
    assert store.get_action("a")["state"] == "approved"


@pytest.mark.parametrize("change", [dict(enabled=False), dict(role_allowed=False), dict(identity_account="other"),
                                    dict(quiet=True), dict(enabled=1), dict(role_allowed=1), dict(quiet=0)])
def test_authorization_is_explicit_and_strict_boolean(store, change):
    action = draft(store)
    approve(store, action)
    assert claim(store, action, **change).reason == "authorization"
    assert store.get_action("a")["state"] == "approved"


def test_draft_never_claims_and_edited_text_invalidates_approval(store):
    action = draft(store)
    assert claim(store, action).reason == "not_approved"
    approve(store, action)
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("UPDATE growth_public_actions SET text='operator changed it' WHERE action_key='a'")
    assert claim(store, action).reason == "stale_bindings"


def test_native_and_canonical_fence_and_finish_share_transaction(store):
    native_schema(store)
    action = draft(store, native_ref="growth_posts:1")
    add_native_growth(store, 1, text=action["text"])
    approve(store, action)
    result = claim(store, action)
    assert result.allowed and result.action["state"] == "submitting"
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute("SELECT status FROM growth_posts WHERE id=1").fetchone()[0] == "submitting"
    assert store.finish_action("a", "posted", account="us28qt", proof=proof(result.action), now=NOW + timedelta(seconds=1))
    with sqlite3.connect(store.db_path) as conn:
        status, url = conn.execute("SELECT status,reply_url FROM growth_posts WHERE id=1").fetchone()
    assert status == "posted" and url == proof(result.action)["url"]
    assert store.budget("us28qt", NOW + timedelta(seconds=2))["reply_24h"] == 1


def test_original_claim_requires_recent_baseline_snapshot(store):
    action=draft(store, lane="original", slot="2026-11-29 11:45")
    approve(store, action)
    base=dict(account="us28qt",bindings=action["bindings"],identity_account="us28qt",
              role_allowed=True,enabled=True,quiet=False,now=NOW)
    assert store.claim_action(action["action_key"],**base).reason == "original_baseline_required"
    stale={"baseline_read":True,"baseline_ids":[],"baseline_read_at":(NOW-timedelta(seconds=61)).isoformat()}
    assert store.claim_action(action["action_key"],preflight=stale,**base).reason == "stale_original_baseline"


def test_original_preflight_snapshot_survives_unconfirmed_and_reconciliation(store):
    action=draft(store,lane="original",slot="2026-11-29 11:45")
    approve(store,action)
    claim(store,action)
    assert store.finish_action("a","unconfirmed",account="us28qt",proof={"submit_attempted":True},now=NOW+timedelta(seconds=1))
    unresolved=store.get_action("a")
    assert unresolved["proof"]["baseline_read"] is True and unresolved["proof"]["baseline_ids"] == []
    evidence=proof(unresolved,when=NOW+timedelta(seconds=2))
    assert store.finish_action("a","posted",account="us28qt",proof=evidence,now=NOW+timedelta(seconds=3))


def test_native_failure_rolls_back_both_states(store):
    native_schema(store)
    action = draft(store, native_ref="growth_posts:1")
    add_native_growth(store, 1, text=action["text"])
    approve(store, action)
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("CREATE TRIGGER stop_claim BEFORE UPDATE ON growth_posts WHEN NEW.status='submitting' BEGIN SELECT RAISE(ABORT,'injected native failure'); END")
    assert claim(store, action).reason == "state_conflict"
    assert store.get_action("a")["state"] == "approved"
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute("SELECT status FROM growth_posts WHERE id=1").fetchone()[0] == "approved"


def test_outer_native_transaction_can_rollback_all_store_writes(store):
    native_schema(store)
    add_native_growth(store, 1)
    with pytest.raises(RuntimeError):
        with store.transaction() as conn:
            text = "draft"
            bindings = {k: text_sha256(k) for k in ["context_sha256", "voice_sha256", "policy_sha256"]}
            bindings["draft_sha256"] = text_sha256(text)
            action = store.create_action("outer", account="us28qt", lane="acquisition", text=text,
                                         bindings=bindings, parent_thread="parent", native_ref="growth_posts:1", conn=conn)
            assert store.approve_action("outer", bindings=bindings, conn=conn)
            assert claim(store, action, conn=conn).allowed
            raise RuntimeError("outer operation failed")
    assert store.get_action("outer") is None
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute("SELECT status FROM growth_posts WHERE id=1").fetchone()[0] == "approved"


@pytest.mark.parametrize("field,value", [("verified", False), ("account", "other"), ("draft_sha256", "wrong"),
    ("parent_thread", "wrong"), ("action_key", "wrong"), ("submitted_at", "wrong"),
    ("url", None), ("url", "http://www.threads.com/@us28qt/post/posted_a"), ("is_original", True),
    ("observed_at", (NOW - timedelta(days=1)).isoformat())])
def test_invalid_post_proof_never_releases_reservation(store, field, value):
    action = draft(store)
    approve(store, action)
    claimed = claim(store, action).action
    evidence = {**proof(claimed), field: value}
    assert not store.finish_action("a", "posted", account="us28qt", proof=evidence, now=NOW + timedelta(seconds=1))
    assert store.get_action("a")["state"] == "submitting"
    assert len(store.unsettled("us28qt")) == 1


@pytest.mark.parametrize("change", [
    {"author": None}, {"author": "someone_else"}, {"content": None},
    {"content": "different text"}, {"parent_code": "wrong-parent"},
    {"parent_source": "unverified"},
])
def test_reply_proof_requires_observed_author_exact_body_and_actual_parent(store, change):
    action = draft(store, lane="followup")
    approve(store, action)
    claimed = claim(store, action).action
    evidence = {**proof(claimed), **change}
    assert not store.finish_action("a", "posted", account="us28qt", proof=evidence, now=NOW + timedelta(seconds=2))
    assert store.get_action("a")["state"] == "submitting"


@pytest.mark.parametrize("change", [
    {"baseline_read": False}, {"baseline_ids": ["different-baseline"]},
    {"baseline_read_at": (NOW + timedelta(seconds=1)).isoformat()}, {"fresh": False}, {"source": "dom_guess"},
    {"created_at": (NOW - timedelta(seconds=5)).isoformat()},
    {"parent_code": "stale-parent"},
])
def test_original_proof_requires_fresh_baseline_and_post_submit_original(store, change):
    action = draft(store, lane="original", slot="2026-11-29 11:45")
    approve(store, action)
    claimed = claim(store, action).action
    evidence = {**proof(claimed, when=NOW + timedelta(seconds=2)), **change}
    assert not store.finish_action("a", "posted", account="us28qt", proof=evidence, now=NOW + timedelta(seconds=3))
    assert store.get_action("a")["state"] == "submitting"


def test_own_post_and_followup_terminal_projection_preserve_native_created_at(store):
    native_schema(store)
    created = (NOW - timedelta(minutes=5)).isoformat()
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("INSERT INTO own_posts VALUES(1,'us28qt','approved',?,'2026-11-29 11:45',?,NULL,NULL)",
                     ("original text", created))
        conn.execute("INSERT INTO followups VALUES(1,1,'approved',?, ?,NULL,NULL)", ("reply text", created))
    for key, lane, ref, text in [("orig", "original", "own_posts:1", "original text"),
                                 ("fu", "followup", "followups:1", "reply text")]:
        action=store.create_action(key, account="us28qt", lane=lane, text=text,
            bindings={"context_sha256":text_sha256("ctx"),"voice_sha256":text_sha256("voice"),
                      "policy_sha256":text_sha256("policy"),"draft_sha256":text_sha256(text)},
            parent_thread=None if lane == "original" else "parent",
            slot="2026-11-29 11:45" if lane == "original" else None, native_ref=ref, now=NOW)
        approve(store, action)
        attempt_now=NOW + timedelta(seconds=4 if key == "fu" else 0)
        claim_kwargs={}
        if lane == "original":
            claim_kwargs["preflight"]={"baseline_read":True,"baseline_ids":[],"baseline_read_at":attempt_now.isoformat()}
        claim_result=store.claim_action(key, account="us28qt", bindings=action["bindings"], identity_account="us28qt",
            role_allowed=True, enabled=True, quiet=False, now=attempt_now, **claim_kwargs)
        assert claim_result.allowed, (key, claim_result.reason)
        claimed=claim_result.action
        evidence=proof(claimed, when=attempt_now+timedelta(seconds=2))
        if lane == "original": evidence.update(source="fresh_page_payload",baseline_read=True,baseline_ids=[],fresh=True,parent_code=None,created_at=(attempt_now+timedelta(seconds=2)).isoformat())
        assert store.finish_action(key,"posted",account="us28qt",proof=evidence,now=attempt_now+timedelta(seconds=3))
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute("SELECT created_at FROM own_posts WHERE id=1").fetchone()[0] == created
        assert conn.execute("SELECT created_at FROM followups WHERE id=1").fetchone()[0] == created


def test_unknown_survives_restart_expiry_flags_and_can_only_reconcile_with_proof(store):
    action = draft(store)
    approve(store, action)
    claimed = claim(store, action).action
    assert store.finish_action("a", "unconfirmed", account="us28qt", error="timeout", now=NOW)
    reloaded = SocialStorage(store.db_path)
    next_action = draft(reloaded, "next")
    approve(reloaded, next_action)
    assert len(reloaded.unsettled("us28qt", now=NOW)) == 1
    assert claim(reloaded, next_action, enabled=False, now=NOW + timedelta(days=40)).reason == "authorization"
    assert claim(reloaded, next_action, now=NOW + PUBLIC_HOLD_LIMIT - timedelta(seconds=1)).reason == "unsettled"
    assert not reloaded.finish_action("a", "failed_before_submit", account="us28qt", proof={"not_submitted": True})
    assert reloaded.finish_action("a", "posted", account="us28qt", proof=proof(claimed), now=NOW + timedelta(seconds=2))
    assert not reloaded.unsettled("us28qt", now=NOW)


def test_unconfirmed_hold_releases_account_without_resending(store):
    action = draft(store)
    approve(store, action)
    assert claim(store, action).allowed
    assert store.finish_action("a", "unconfirmed", account="us28qt", error="timeout", now=NOW)
    before = store.get_action("a")
    nxt = draft(store, "next")
    approve(store, nxt)

    assert claim(store, nxt, now=NOW + PUBLIC_HOLD_LIMIT - timedelta(seconds=1)).reason == "unsettled"
    released = claim(store, nxt, now=NOW + PUBLIC_HOLD_LIMIT)

    assert released.allowed and released.action["action_key"] == "next"
    assert store.get_action("a") == before
    assert store.get_action("next")["state"] == "submitting"
    assert [row["action_key"] for row in store.unsettled("us28qt", now=NOW + PUBLIC_HOLD_LIMIT)] == ["next"]


@pytest.mark.parametrize("native_kind", ["growth", "own", "followup"])
@pytest.mark.parametrize("unknown_state", ["unconfirmed", "unknown"])
def test_legacy_unknown_blocks_every_lane_without_mutating_row(store, native_kind, unknown_state):
    native_schema(store)
    add_native_growth(store, 2622, status=unknown_state if native_kind == "growth" else "pending", account=None)
    with sqlite3.connect(store.db_path) as conn:
        if native_kind == "own":
            conn.execute("INSERT INTO own_posts VALUES(1,NULL,?,'old',?, ?,NULL,NULL)", (unknown_state, "2026-11-01 11:45", NOW.isoformat()))
        if native_kind == "followup":
            conn.execute("INSERT INTO followups VALUES(1,2622,?,'old',?,NULL,NULL)", (unknown_state, NOW.isoformat()))
        before = conn.execute("SELECT * FROM growth_posts WHERE id=2622").fetchone()
    for lane in ["opener", "followup", "original"]:
        action = draft(store, lane, lane=lane, slot="2026-11-29 11:45" if lane == "original" else None)
        approve(store, action)
        assert claim(store, action).reason == "unsettled"
        assert claim(store, action, now=NOW + PUBLIC_HOLD_LIMIT - timedelta(seconds=1)).reason == "unsettled"
    # PLAN-261: dòng cũ cũng chỉ giữ tài khoản 30 phút; hết hạn thì thôi chặn, dòng không bị ghi lại.
    assert store.unsettled("us28qt", now=NOW + PUBLIC_HOLD_LIMIT) == []
    assert len(store.unsettled("us28qt")) == 1
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute("SELECT * FROM growth_posts WHERE id=2622").fetchone() == before


def test_dedupe_legacy_projection_and_permalink_not_double_budget(store):
    native_schema(store)
    url = "https://www.threads.com/@us28qt/post/same"
    add_native_growth(store, 1, status="posted", when=NOW - timedelta(hours=2), url=url)
    add_native_growth(store, 2, status="posted", when=NOW - timedelta(hours=2), url=url.replace("threads.com", "threads.net"))
    historical(store, "known", NOW - timedelta(hours=2), native_ref="growth_posts:1", url=url)
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("INSERT INTO followups VALUES(1,1,'answered','text',?,?,NULL)", ((NOW - timedelta(minutes=20)).isoformat(), "https://www.threads.com/@us28qt/post/followup"))
    usage = store.budget("us28qt", NOW)
    assert usage["reply_24h"] == 2 and usage["reply_1h"] == 1


def test_shared_rolling_windows_include_legacy_and_do_not_reset_at_midnight(store):
    native_schema(store)
    add_native_growth(store, 1, status="posted", when=NOW - timedelta(hours=24))
    add_native_growth(store, 2, status="posted", when=NOW - timedelta(hours=24, microseconds=1))
    historical(store, "hour_boundary", NOW - timedelta(hours=1))
    historical(store, "outside_hour", NOW - timedelta(hours=1, microseconds=1))
    usage = store.budget("us28qt", NOW)
    assert usage["reply_24h"] == 3 and usage["reply_1h"] == 1
    for n in range(2):
        historical(store, "recent" + str(n), NOW - timedelta(minutes=10 + n))
    action = draft(store)
    approve(store, action)
    assert claim(store, action).reason == "reply_cap"


@pytest.mark.parametrize("lane,number,reason", [("acquisition", 20, "reply_cap"), ("opener", 20, "reply_cap"), ("followup", 2, "followup_cap")])
def test_common_daily_and_new_lane_subcaps(store, lane, number, reason):
    for n in range(number):
        historical(store, "old" + str(n), NOW - timedelta(hours=2, minutes=n), lane=lane)
    action = draft(store, lane=lane)
    approve(store, action)
    assert claim(store, action).reason == reason


def test_spacing_covers_original_and_reply_events(store):
    historical(store, "own", NOW - timedelta(seconds=30), lane="original", slot="2026-11-29 11:45")
    action = draft(store)
    approve(store, action)
    assert claim(store, action, min_spacing_seconds=60).reason == "spacing"


def test_originals_have_three_vn_slots_and_require_fresh_original_proof(store):
    late = NOW.replace(hour=23)
    for n, slot in enumerate(["11:45", "17:30", "20:15"]):
        action = draft(store, "own" + str(n), lane="original", slot="2026-11-29 " + slot)
        approve(store, action)
        result = claim(store, action, now=late)
        assert result.allowed
        evidence = proof(result.action, when=late + timedelta(seconds=1))
        assert not store.finish_action(action["action_key"], "posted", account="us28qt", proof={**evidence, "baseline_ids": [evidence["thread_id"]]}, now=late + timedelta(seconds=1))
        assert store.finish_action(action["action_key"], "posted", account="us28qt", proof=evidence, now=late + timedelta(seconds=1))
        late += timedelta(seconds=2)
    assert store.budget("us28qt", late)["original_vn_day"] == 3
    fourth = draft(store, "fourth", lane="original", slot="2026-11-29 20:15")
    approve(store, fourth)
    assert claim(store, fourth, now=late).reason == "original_cap_or_slot"


@pytest.mark.parametrize("slot", [None, "2026-11-29 12:00", "2026-11-28 11:45", "2026-11-29 20:15"])
def test_original_invalid_old_or_future_slots_cannot_claim(store, slot):
    action = draft(store, lane="original", slot=slot)
    approve(store, action)
    assert not claim(store, action).allowed


def test_old_originals_count_by_vn_day_not_utc_date(store):
    historical(store, "prior", NOW.replace(hour=0, minute=0) - timedelta(microseconds=1), lane="original", slot="2026-11-28 20:15")
    historical(store, "today", NOW.replace(hour=0, minute=0), lane="original", slot="2026-11-29 11:45")
    assert store.budget("us28qt", NOW)["original_vn_day"] == 1


def test_concurrent_claims_have_one_reservation(store):
    actions = [draft(store, str(n)) for n in range(6)]
    for action in actions:
        approve(store, action)
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda action: claim(SocialStorage(store.db_path), action), actions))
    assert sum(x.allowed for x in results) == 1
    assert len(store.unsettled("us28qt")) == 1


def test_other_account_hold_is_not_our_account_hold(store):
    action = draft(store, "other", account="other")
    approve(store, action)
    assert claim(store, action).allowed
    ours = draft(store)
    approve(store, ours)
    assert claim(store, ours).allowed


def test_missing_history_time_holds_instead_of_counting_zero(store):
    native_schema(store)
    add_native_growth(store, 1, status="posted")
    with sqlite3.connect(store.db_path) as conn:
        conn.execute("UPDATE growth_posts SET posted_at=NULL")
    action = draft(store)
    approve(store, action)
    assert claim(store, action).reason == "unknown_history"


def turn(number, when):
    return dict(thread_id=str(number), parent_thread="root", speaker="other", author="public_handle",
                text="public context " + str(number), created_at=when.isoformat())


def test_conversation_bounds_and_read_expiry_do_not_delete_evidence(store):
    turns = [turn(n, NOW - timedelta(hours=10 - n)) for n in range(10)]
    turns.append(turn("expired", NOW - timedelta(days=8)))
    row = store.save_conversation("us28qt", "root", turns, now=NOW)
    assert [t["thread_id"] for t in row["turns"]] == [str(n) for n in range(4, 10)]
    assert store.load_conversation("us28qt", "root", now=NOW + timedelta(days=8)) is None
    with sqlite3.connect(store.db_path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM growth_conversations").fetchone()[0] == 1
    action = draft(store)
    approve(store, action)
    assert claim(store, action).allowed
    assert store.finish_action("a", "unconfirmed", account="us28qt")
    store.save_conversation("us28qt", "root", [], now=NOW + timedelta(days=30))
    assert len(store.unsettled("us28qt")) == 1


@pytest.mark.parametrize("change", [dict(email="private@example.test"), dict(religion="guessed"),
                                    dict(created_at=NOW.replace(tzinfo=None).isoformat()),
                                    dict(created_at=(NOW + timedelta(seconds=1)).isoformat())])
def test_conversation_rejects_enrichment_and_invalid_time(store, change):
    with pytest.raises(ValueError):
        store.save_conversation("us28qt", "root", [{**turn(1, NOW), **change}], now=NOW)


def test_conversation_stale_write_rejected_and_accounts_isolated(store):
    store.save_conversation("us28qt", "root", [turn(1, NOW)], now=NOW)
    assert store.load_conversation("other", "root", now=NOW) is None
    with pytest.raises(ValueError):
        store.save_conversation("us28qt", "root", [], now=NOW - timedelta(seconds=1))


@pytest.mark.parametrize("ref", ["growth_posts:1;DROP TABLE growth_posts", "arbitrary:1", "growth_posts:-1"])
def test_native_reference_is_allowlisted(store, ref):
    with pytest.raises(ValueError):
        draft(store, native_ref=ref)


def test_proof_and_receipt_are_json_serializable_and_no_hidden_ddl(store):
    action = draft(store)
    approve(store, action)
    claimed = claim(store, action).action
    assert store.finish_action("a", "posted", account="us28qt", proof=proof(claimed), now=NOW + timedelta(seconds=1))
    persisted = store.get_action("a")
    assert persisted["proof"]["verified"] is True
    assert json.loads(json.dumps(persisted))["state"] == "posted"



def test_repeated_unconfirmed_does_not_erase_initial_evidence(store):
    action = draft(store)
    approve(store, action)
    assert claim(store, action).allowed
    assert store.finish_action("a", "unconfirmed", account="us28qt", proof={"read_result": "initial partial evidence"}, error="initial timeout", now=NOW)
    before = store.get_action("a")
    assert not store.finish_action("a", "unconfirmed", account="us28qt", now=NOW + timedelta(days=20))
    assert store.get_action("a") == before


def test_failed_before_submit_requires_explicit_matching_attempt_evidence(store):
    action = draft(store)
    approve(store, action)
    submitted = claim(store, action).action
    assert not store.finish_action("a", "failed_before_submit", account="us28qt", proof={"not_submitted": True}, now=NOW)
    evidence = {k: submitted[k] for k in ("action_key", "account", "draft_sha256", "submitted_at")}
    evidence["not_submitted"] = True
    assert not store.finish_action("a", "failed_before_submit", account="us28qt", proof={**evidence, "draft_sha256": "wrong"}, now=NOW)
    assert store.finish_action("a", "failed_before_submit", account="us28qt", proof=evidence, now=NOW)
    assert not store.unsettled("us28qt")
    assert store.approve_action("a", bindings=action["bindings"], now=NOW)


@pytest.mark.parametrize("field,value", [("author", {"contact": "not a public handle"}), ("parent_thread", ["unexpected"]), ("author", "a" * 101)])
def test_public_turn_optional_fields_cannot_hide_enrichment(store, field, value):
    with pytest.raises(ValueError):
        store.save_conversation("us28qt", "root", [{**turn(1, NOW), field: value}], now=NOW)


@pytest.mark.parametrize("kind", ["nested_id", "credentials"])
def test_permalink_proof_requires_a_single_post_id_and_no_credentials(store, kind):
    action = draft(store)
    approve(store, action)
    submitted = claim(store, action).action
    evidence = proof(submitted)
    if kind == "nested_id":
        evidence["thread_id"] = "post_id/extra_path"
        evidence["url"] = "https://www.threads.com/@us28qt/post/post_id/extra_path"
    else:
        evidence["url"] = evidence["url"].replace("https://", "https://user:secret@")
    assert not store.finish_action("a", "posted", account="us28qt", proof=evidence, now=NOW + timedelta(seconds=1))


def test_conversation_metadata_allows_only_hash_bindings(store):
    with pytest.raises(ValueError):
        store.save_conversation("us28qt", "root", [turn(1, NOW)], bindings={"religion": "inferred"}, now=NOW)
    saved = store.save_conversation("us28qt", "root", [turn(1, NOW)], bindings={"voice_sha256": text_sha256("voice")}, now=NOW)
    assert saved["bindings"] == {"voice_sha256": text_sha256("voice")}


def test_boolean_is_not_a_clock_value(store):
    with pytest.raises(ValueError):
        store.budget("us28qt", now=False)



def test_fourth_opener_can_claim_within_shared_budget_after_three_older_openers(store):
    for index in range(3):
        historical(store, f"previous_opener_{index}", NOW - timedelta(hours=2, minutes=index), lane="opener")
    before = store.budget("us28qt", NOW)
    assert before["opener_24h"] == before["reply_24h"] == 3
    assert before["reply_1h"] == 0
    action = draft(store, "fourth_opener")
    approve(store, action)

    result = claim(store, action, min_spacing_seconds=60)

    assert result.allowed and result.reason == "claimed"
    assert result.action["state"] == "submitting"
    assert len(store.unsettled("us28qt")) == 1
    assert not claim(store, action).allowed


def test_opener_after_subcap_removal_still_obeys_shared_hourly_cap(store):
    for index in range(3):
        historical(store, f"recent_opener_{index}", NOW - timedelta(minutes=10 + index), lane="opener")
    action = draft(store, "fourth_recent_opener")
    approve(store, action)

    assert claim(store, action).reason == "reply_cap"
    assert store.get_action(action["action_key"])["state"] == "approved"
    assert not store.unsettled("us28qt")


def test_opener_after_subcap_removal_still_obeys_unknown_hold(store):
    for index in range(3):
        historical(store, f"older_opener_{index}", NOW - timedelta(hours=2, minutes=index), lane="opener")
    unknown = draft(store, "uncertain_acquisition", lane="acquisition")
    approve(store, unknown)
    assert claim(store, unknown).allowed
    assert store.finish_action(unknown["action_key"], "unconfirmed", account="us28qt", error="timeout", now=NOW)
    before = store.get_action(unknown["action_key"])
    action = draft(store, "next_opener")
    approve(store, action)

    assert claim(store, action).reason == "unsettled"
    assert store.get_action(unknown["action_key"]) == before
    assert store.get_action(action["action_key"])["state"] == "approved"


@pytest.mark.parametrize("configured_openers,expected_calls", [(0, 0), (1, 1), (3, 1)])
def test_worker_opener_preflight_uses_shared_budget_and_preserves_disabled_lane(
        store, monkeypatch, configured_openers, expected_calls):
    for index in range(3):
        historical(store, f"worker_previous_opener_{index}", NOW - timedelta(hours=2, minutes=index), lane="opener")
    # Opener giờ chỉ được đăng khi receipt mang reply_style đúng thế hệ hiện tại (đánh giá giọng trả lời);
    # test này kiểm hạn mức chung, nên giả một receipt hợp lệ và coi giọng là đạt (PLAN-261).
    receipt = {"reply_style": {"version": worker.conversation.REPLY_STYLE_VERSION},
               "conversation_draft": "nháp", "root": "bài gốc", "context": {}}
    action = store.create_action("worker_fourth_opener", account="us28qt", lane="opener",
                                 text="Góp một chi tiết đúng ngữ cảnh worker_fourth_opener",
                                 bindings=draft_bindings("worker_fourth_opener"), root_thread="root",
                                 parent_thread="parent", receipt=receipt, now=NOW)
    approve(store, action)
    monkeypatch.setattr(worker.conversation, "reply_style_valid", lambda *_args, **_kwargs: True)
    cfg = SimpleNamespace(enabled=True, social_enabled=True, quiet_hours=(),
                          social_openers_per_day=configured_openers)
    role = SimpleNamespace(enabled=True, max_per_day=20, max_per_hour=3)
    calls = []
    browser_visits = []
    snapshot = object()

    class FakeBrowser:
        def __enter__(self):
            browser_visits.append("opened_fake")
            return self

        def __exit__(self, *_args):
            browser_visits.append("closed_fake")

        def own_handle(self):
            return "us28qt"

    class FakePublisher:
        def __init__(self, actual_store, **_kwargs):
            assert actual_store.db_path == store.db_path

        def publish(self, action_key, browser, **kwargs):
            gate = kwargs["preflight"](store.get_action(action_key))
            assert gate.allowed
            calls.append(action_key)
            return SimpleNamespace(status="held", reason="test_does_not_submit")

    monkeypatch.setattr(worker, "load_worker_config", lambda: cfg)
    monkeypatch.setattr(worker, "load_account_roles", lambda: {"us28qt": role})
    monkeypatch.setattr(worker, "in_quiet_hours", lambda *_args: False)
    monkeypatch.setattr(worker, "pilot_active", lambda *_args: True)
    monkeypatch.setattr(worker, "PublicActionPublisher", FakePublisher)
    fake_worker = SimpleNamespace(
        now=lambda: NOW,
        runner=SimpleNamespace(storage=SimpleNamespace(db_path=store.db_path),
                               posting_quota=lambda *_args, **_kwargs: SimpleNamespace(allowed=True),
                               limits=SimpleNamespace(min_delay_sec=60)),
        browser_factory=lambda _profile: FakeBrowser(),
        _public_send_held=lambda *_args: False,
        _read_social_context=lambda *_args: snapshot,
        _visible_social_context=lambda *_args: snapshot,
        _social_receipt_valid=lambda *_args: True,
        _log_social_gate_hold=lambda *_args, **_kwargs: None,
        _publishable_social_actions=worker.GrowthWorker._publishable_social_actions,
        _reply_history=lambda *_args, **_kwargs: (),
    )
    report = worker.CycleReport()

    worker.GrowthWorker.publish_social_actions(fake_worker, "unused_fake_profile", cfg, report, "us28qt", role)

    assert len(calls) == expected_calls
    assert browser_visits == ["opened_fake", "closed_fake"]
    assert not report.errors
    assert store.get_action(action["action_key"])["state"] == "approved"
    assert not store.unsettled("us28qt")

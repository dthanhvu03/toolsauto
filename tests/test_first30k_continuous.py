"""PLAN-194 offline safety proof. No browser, vendor, production DB or sends."""
import hashlib
import importlib.util
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location("first30k_continuous", Path(__file__).resolve().parents[1] / "experiments/first-30k-20261125/continuous.py")
agent = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(agent)
AT = datetime(2026, 11, 25, 14, tzinfo=timezone.utc)


def policy():
    return {"enabled": True, "plan": "PLAN-194", "account": "us28qt", "source": "p30k_cb_20261125",
            "allowed_url": "https://t.me/zt_shopee_bot?start=p30k_cb_20261125", "max_actions_24h": 3,
            "min_spacing_seconds": 2700, "max_original_posts_24h": 1, "author_cooldown_days": 7,
            "context_max_age_seconds": 900, "per_cycle_actions": 1}


def proposal(kind="comment"):
    return {"kind": kind, "target_url": None if kind == "original" else "https://www.threads.com/@public_author/post/abc",
            "text": "Có sẵn nội dung rồi thì chia phần ra làm sẽ dễ nhìn hơn á.", "reason": "Specific inspected question",
            "context_read_at": AT.isoformat(), "parent_sha256": "a" * 64}


def event(age=4000, kind="p30k194_comment", status="posted", ref="PLAN-194", **extra):
    return {"slot": str(age), "kind": kind, "ref": ref, "status": status, "created_at": (AT - timedelta(seconds=age)).isoformat(), "text": "A previous distinct message", **extra}


@pytest.fixture
def env(tmp_path):
    p, s, db = tmp_path / "policy.json", tmp_path / "state.json", tmp_path / "growth.sqlite"
    p.write_text(json.dumps(policy())); s.write_text(json.dumps({"paused": False, "history": []}))
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE own_posts(slot TEXT UNIQUE,kind TEXT,ref TEXT,text TEXT,status TEXT,created_at TEXT,account TEXT,post_url TEXT,error_message TEXT)")
        conn.execute("CREATE TABLE growth_posts(id INTEGER PRIMARY KEY,author TEXT,status TEXT,posted_at TEXT,post_url TEXT,account TEXT)")
        conn.execute("CREATE TABLE followups(growth_post_id INTEGER,author TEXT,status TEXT,created_at TEXT)")
    return {"policy_path": p, "state_path": s, "db_path": db, "at": AT, "runtime_fn": lambda *_: {"checks": {"ok": True}, "blocked": []}}


def proof(claim, at=AT):
    return {"author": "us28qt", "author_verified": True, "body_matches": True,
            "caption_sha256": claim["caption_sha256"], "readback_at": at.isoformat(),
            "post_url": "https://www.threads.com/@us28qt/post/new_post", "parent_matches": True,
            "target_url": claim["target_url"], "parent_sha256": claim["parent_sha256"]}


def test_193_original_counts_in_campaign_and_original_cap():
    row = event(kind="owner_cashbot_first30k_trial", ref="PLAN-193")
    assert "original_24h_cap" in agent.guard_blocks(policy(), {}, [row], AT, proposal("original"))
    rows = [row, event(8000), event(12000)]
    assert "campaign_24h_cap" in agent.guard_blocks(policy(), {}, rows, AT)


def test_spacing_boundary_and_cycle():
    assert "campaign_spacing" in agent.guard_blocks(policy(), {}, [event(2699)], AT)
    assert not agent.guard_blocks(policy(), {}, [event(2700)], AT)
    assert "cycle_action_already_claimed" in agent.guard_blocks(policy(), {}, [event(0)], AT)


def test_verified_at_conservatively_controls_spacing_and_cycle():
    row = event(4000, verified_at=AT.isoformat())
    assert "campaign_spacing" in agent.guard_blocks(policy(), {}, [row], AT)
    assert "cycle_action_already_claimed" in agent.guard_blocks(policy(), {}, [row], AT)


def test_initial_publication_metadata_requires_matching_url_and_caption(env):
    text = "The original Cashbot post"
    with sqlite3.connect(env["db_path"]) as db:
        db.execute("INSERT INTO own_posts(slot,kind,ref,text,status,created_at,account,post_url) VALUES(?,?,?,?,?,?,?,?)",
                   ("initial", "trial", "PLAN-193", text, "posted", (AT - timedelta(hours=1)).isoformat(), "us28qt", "https://www.threads.com/@us28qt/post/initial"))
    publication = {"status": "posted_verified", "account": "us28qt", "post_url": "https://www.threads.com/@us28qt/post/initial", "caption_sha256": hashlib.sha256(text.encode()).hexdigest(), "verified_at": AT.isoformat()}
    with agent.connect(env["db_path"]) as db:
        rows = agent.campaign_rows(db, {}, publication)
        assert rows[0]["verified_at"] == AT.isoformat()
        assert "verified_at" not in agent.campaign_rows(db, {}, {**publication, "caption_sha256": "bad"})[0]


@pytest.mark.parametrize("key,value", [("enabled", False), ("paused", True)])
def test_disabled_and_paused(key, value):
    p, s = policy(), {}
    (p if key == "enabled" else s)[key] = value
    assert agent.guard_blocks(p, s, [], AT)


def test_unknown_blocks_even_old_attempt():
    assert "unknown_outcome_no_retry" in agent.guard_blocks(policy(), {}, [event(1000000, status="unknown")], AT)


def test_state_disable_is_honored():
    assert agent.guard_blocks(policy(), {"enabled": False}, [], AT) == ["disabled"]


def test_duplicate_target_text_and_author():
    p = proposal()
    row = event(target_url=p["target_url"], author_hash=agent.digest("public_author"), text=p["text"])
    blocked = agent.guard_blocks(policy(), {}, [row], AT, p)
    assert {"target_already_attempted", "author_cooldown", "duplicate_caption"} <= set(blocked)


@pytest.mark.parametrize("change", [{"context_read_at": (AT - timedelta(seconds=901)).isoformat()},
                                     {"context_read_at": (AT + timedelta(seconds=1)).isoformat()},
                                     {"text": "Mua https://evil.example/ ngay nè"}, {"text": "Xem t.me/foreign ngay nha"},
                                     {"parent_sha256": "missing"}, {"reason": ""}, {"target_url": "https://evil.example/@author/post/abc"}])
def test_bad_proposals_fail_closed(change):
    with pytest.raises((ValueError, KeyError)):
        agent.proposal_ok({**proposal(), **change}, policy(), AT)


def test_approved_link_accepted():
    p = proposal()
    p["text"] += " " + policy()["allowed_url"]
    agent.proposal_ok(p, policy(), AT)


@pytest.mark.parametrize("change", [{"max_actions_24h": 4}, {"min_spacing_seconds": 20}, {"per_cycle_actions": 2}, {"account": "anlinh"}])
def test_policy_cannot_silently_expand(change):
    with pytest.raises(ValueError):
        agent.policy_ok({**policy(), **change})


def test_claim_durable_unknown_and_no_replay(env):
    c = agent.claim(proposal(), **env)
    assert c["submit_permitted"] is True and c["status"] == "claimed_unknown"
    assert agent.claim(proposal(), **env)["submit_permitted"] is False
    with sqlite3.connect(env["db_path"]) as db:
        assert db.execute("SELECT ref,status,COUNT(*) FROM own_posts").fetchone() == ("PLAN-194", "unknown", 1)


def test_crash_after_db_commit_before_state_save_is_fenced(env, monkeypatch):
    monkeypatch.setattr(agent, "save", lambda *_: (_ for _ in ()).throw(OSError("simulated disk failure")))
    with pytest.raises(OSError):
        agent.claim(proposal(), **env)
    assert "unknown_outcome_no_retry" in agent.claim(proposal(), **env)["blocked"]


def test_existing_other_account_unknown_does_not_block_us28qt(env):
    with sqlite3.connect(env["db_path"]) as db:
        db.execute("INSERT INTO own_posts(slot,ref,status,account) VALUES('other','OTHER','unknown','anlinh')")
    assert agent.claim(proposal(), **env)["submit_permitted"] is True


def test_any_same_account_unknown_blocks(env):
    with sqlite3.connect(env["db_path"]) as db:
        db.execute("INSERT INTO own_posts(slot,ref,status,account) VALUES('old','OTHER','unknown','us28qt')")
    assert agent.claim(proposal(), **env)["blocked"] == ["account_has_unknown_own_post"]


@pytest.mark.parametrize("reason", ["outside_quiet_hours", "profile_unlocked", "account_active", "hour_quota", "role_enabled"])
def test_runtime_failure_blocks_without_claim(env, reason):
    env["runtime_fn"] = lambda *_: {"checks": {reason: False}, "blocked": [reason]}
    assert agent.claim(proposal(), **env)["blocked"] == [reason]
    with sqlite3.connect(env["db_path"]) as db:
        assert db.execute("SELECT COUNT(*) FROM own_posts").fetchone()[0] == 0


def test_record_requires_full_fresh_correct_proof_and_is_idempotent(env):
    c = agent.claim(proposal(), **env)
    args = {k: env[k] for k in ("state_path", "db_path", "at")}
    for change in ({"author": "other"}, {"author_verified": False}, {"body_matches": False},
                   {"parent_matches": False}, {"caption_sha256": "b" * 64}, {"parent_sha256": "b" * 64},
                   {"target_url": "https://www.threads.com/@other/post/abc"},
                   {"readback_at": (AT - timedelta(seconds=901)).isoformat()},
                   {"post_url": "https://www.threads.com/@other/post/abc"}):
        with pytest.raises(ValueError):
            agent.record(c["slot"], {**proof(c), **change}, **args)
    assert agent.record(c["slot"], proof(c), **args)["status"] == "posted_verified"
    assert agent.record(c["slot"], proof(c), **args)["submit_again"] is False
    assert json.loads(env["state_path"].read_text())["history"][0]["status"] == "posted"


def test_record_state_save_failure_keeps_db_unknown(env, monkeypatch):
    c = agent.claim(proposal(), **env)
    monkeypatch.setattr(agent, "save", lambda *_: (_ for _ in ()).throw(OSError("simulated disk failure")))
    with pytest.raises(OSError):
        agent.record(c["slot"], proof(c), **{k: env[k] for k in ("state_path", "db_path", "at")})
    with sqlite3.connect(env["db_path"]) as db:
        assert db.execute("SELECT status FROM own_posts WHERE slot=?", (c["slot"],)).fetchone()[0] == "unknown"
    assert "unknown_outcome_no_retry" in agent.status(**env)["blocked"]


def test_missing_database_does_not_create_file(env):
    env["db_path"] = env["db_path"].with_name("missing.sqlite")
    with pytest.raises(sqlite3.OperationalError):
        agent.status(**env)
    assert not env["db_path"].exists()


def test_status_does_not_mutate_state_or_ledger_and_never_invents_profit(env):
    before = env["state_path"].read_bytes(), env["db_path"].read_bytes()
    assert agent.status(**env)["realized_net_vnd"] is None
    assert (env["state_path"].read_bytes(), env["db_path"].read_bytes()) == before


def test_cooldown_does_not_stop_research_or_metrics(env):
    with sqlite3.connect(env["db_path"]) as db:
        db.execute("INSERT INTO own_posts(slot,kind,ref,text,status,created_at,account) VALUES('initial','trial','PLAN-193','first message','posted',?,'us28qt')", ((AT - timedelta(minutes=10)).isoformat(),))
    s = agent.status(**env)
    assert s["research_allowed"] and s["readonly_metrics_allowed"] and not s["public_action_allowed"]
    assert s["campaign_actions_24h"] == 1 and s["campaign_cap_24h"] == 3
    assert s["next_spacing_eligible_at"] == (AT + timedelta(minutes=35)).isoformat()


def test_invalid_auth_does_stop_browser_research_but_keeps_metrics(env):
    env["runtime_fn"] = lambda *_: {"blocked": ["account_active"]}
    s = agent.status(**env)
    assert not s["research_allowed"] and not s["public_action_allowed"] and s["readonly_metrics_allowed"]


@pytest.mark.parametrize("table,status,age", [("growth_posts", "approved", 100), ("growth_posts", "posted", 10), ("followups", "answered", 10)])
def test_legacy_author_and_stricter_runtime_cooldown(env, table, status, age):
    stamp = (AT - timedelta(days=age)).isoformat()
    with sqlite3.connect(env["db_path"]) as db:
        if table == "growth_posts":
            db.execute("INSERT INTO growth_posts(author,status,posted_at,post_url,account) VALUES(?,?,?,?,?)", ("public_author", status, stamp, "https://www.threads.com/@public_author/post/older", "us28qt"))
        else:
            db.execute("INSERT INTO followups(author,status,created_at) VALUES(?,?,?)", ("public_author", status, stamp))
    env["runtime_fn"] = lambda *_: {"blocked": [], "author_cooldown_days": 14}
    assert any("legacy" in block for block in agent.claim(proposal(), **env)["blocked"])


def test_metrics_are_readonly_exclude_admin_and_never_infer_net(tmp_path):
    cb, store = tmp_path / "cb.sqlite", tmp_path / "store.sqlite"
    with sqlite3.connect(cb) as db:
        db.executescript("CREATE TABLE telegram_users(telegram_user_id INTEGER); CREATE TABLE bot_state(key TEXT,value TEXT); CREATE TABLE link_requests(telegram_user_id INTEGER,link_status TEXT); CREATE TABLE shopee_conversions(telegram_user_id INTEGER,order_sn TEXT,conversion_id TEXT,order_status TEXT,validation_status TEXT,fraud_flag INTEGER,settlement_status TEXT);")
        for uid in (1, 2):
            db.execute("INSERT INTO telegram_users VALUES(?)", (uid,)); db.execute("INSERT INTO bot_state VALUES(?,?)", ("src:" + str(uid), "campaign")); db.execute("INSERT INTO link_requests VALUES(?,'created')", (uid,))
        db.execute("INSERT INTO shopee_conversions VALUES(2,'order','conv','COMPLETED','APPROVED',0,'NOT_VERIFIED')")
        db.execute("INSERT INTO shopee_conversions VALUES(2,'cancel','cancel','CANCELLED','APPROVED',0,'SETTLED')")
        for flag in ("PENDING", "UNKNOWN", "", "INVALID"):
            db.execute("INSERT INTO shopee_conversions VALUES(2,?,?,'COMPLETED',?,0,'NOT_VERIFIED')", (flag, flag, flag))
    with sqlite3.connect(store) as db:
        db.executescript("CREATE TABLE users(user_id INTEGER); CREATE TABLE orders(user_id INTEGER,status TEXT,total INTEGER,refunded INTEGER,created_at TEXT);")
        db.executemany("INSERT INTO users VALUES(?)", [(1,), (2,)])
        db.execute("INSERT INTO orders VALUES(2,'done',100,0,?)", (AT.isoformat(),))
    before = hashlib.sha256(cb.read_bytes()).hexdigest(), hashlib.sha256(store.read_bytes()).hexdigest()
    result = agent.source_metrics(cb, store, "campaign", cashbot_exclusions=(1,), store_exclusions=(1,), at=AT)
    assert result["cashbot"] == {"source_customers": 1, "created_links": 1, "recorded_non_rejected_orders": 4, "orders_with_approved_or_settled_conversion": 1}
    assert result["store"]["customers"] == 1 and result["store"]["delivered_orders_7d"] == 1
    assert result["realized_net_vnd"] is None and not result["errors"]
    assert before == (hashlib.sha256(cb.read_bytes()).hexdigest(), hashlib.sha256(store.read_bytes()).hexdigest())


def test_missing_metrics_is_unavailable_not_zero(tmp_path):
    result = agent.source_metrics(tmp_path / "cb", tmp_path / "store", "campaign", at=AT)
    assert result["cashbot"] is None and result["store"] is None and result["realized_net_vnd"] is None
    assert len(result["errors"]) == 2 and not list(tmp_path.iterdir())


def cycle_report():
    return {"plan": "PLAN-194", "trigger": "owner_continuation", "cycle_result": "research_no_qualified_need",
            "started_at": (AT - timedelta(minutes=5)).isoformat(), "finished_at": AT.isoformat(),
            "status_snapshot": {"at": AT.isoformat(), "status": "ready"},
            "metrics_snapshot": {"at": AT.isoformat(), "realized_net_vnd": None},
            "public_actions": 0, "claims": 0}


def test_checkpoint_preserves_controls_history_money_and_database(env):
    state = {"enabled": False, "paused": True, "pause_reason": "unknown", "history": [{"slot": "old", "status": "unknown"}],
             "automation_id": "existing", "new_realized_net_vnd": None, "target_status": "pending_not_achieved"}
    env["state_path"].write_text(json.dumps(state))
    report_path = env["state_path"].with_name("continuous-cycle-test.json")
    report_path.write_text(json.dumps(cycle_report()))
    before_db = env["db_path"].read_bytes()
    assert agent.checkpoint(report_path, env["state_path"], at=AT)["status"] == "checkpointed"
    after = json.loads(env["state_path"].read_text())
    assert all(after[key] == value for key, value in state.items())
    assert after["last_metrics"]["realized_net_vnd"] is None
    assert before_db == env["db_path"].read_bytes()
    assert agent.checkpoint(report_path, env["state_path"], at=AT)["status"] == "already_checkpointed"


@pytest.mark.parametrize("change", [{"plan": "OTHER"}, {"cycle_result": ""}, {"trigger": "invented"},
                                      {"finished_at": (AT + timedelta(seconds=1)).isoformat()},
                                      {"started_at": (AT + timedelta(seconds=1)).isoformat()},
                                      {"status_snapshot": {"at": (AT - timedelta(minutes=16)).isoformat()}},
                                      {"public_actions": 1}, {"claims": 2}, {"claims": True},
                                      {"claims": 1, "public_actions": 1, "action_slots": ["invented"]}])
def test_checkpoint_invalid_evidence_never_mutates_state(env, change):
    report_path = env["state_path"].with_name("continuous-cycle-test.json")
    report_path.write_text(json.dumps({**cycle_report(), **change}))
    before = env["state_path"].read_bytes()
    with pytest.raises(ValueError):
        agent.checkpoint(report_path, env["state_path"], at=AT)
    assert before == env["state_path"].read_bytes()


def test_checkpoint_rejects_stale_backdated_conflicting_or_wrong_path(env):
    report_path = env["state_path"].with_name("continuous-cycle-test.json")
    report_path.write_text(json.dumps(cycle_report()))
    with pytest.raises(ValueError):
        agent.checkpoint(report_path, env["state_path"], at=AT + timedelta(minutes=16))
    agent.checkpoint(report_path, env["state_path"], at=AT)
    before = env["state_path"].read_bytes()
    for change in ({"cycle_result": "different"}, {"finished_at": (AT - timedelta(seconds=1)).isoformat(),
                                                "status_snapshot": {"at": (AT - timedelta(minutes=1)).isoformat()},
                                                "metrics_snapshot": {"at": (AT - timedelta(minutes=1)).isoformat()}}):
        report_path.write_text(json.dumps({**cycle_report(), **change}))
        with pytest.raises(ValueError):
            agent.checkpoint(report_path, env["state_path"], at=AT)
    with pytest.raises(ValueError):
        agent.checkpoint(report_path.with_name("other.json"), env["state_path"], at=AT)
    assert before == env["state_path"].read_bytes()


def test_checkpoint_accepts_actual_current_cycle_claim_and_verified_action(env):
    claimed = agent.claim(proposal(), **env)
    agent.record(claimed["slot"], proof(claimed), **{k: env[k] for k in ("state_path", "db_path", "at")})
    report_path = env["state_path"].with_name("continuous-cycle-test.json")
    report_path.write_text(json.dumps({**cycle_report(), "claims": 1, "public_actions": 1, "action_slots": [claimed["slot"]]}))
    assert agent.checkpoint(report_path, env["state_path"], at=AT)["status"] == "checkpointed"
    later = {**cycle_report(), "started_at": AT.isoformat(), "finished_at": (AT + timedelta(seconds=1)).isoformat(),
             "claims": 1, "public_actions": 1, "action_slots": [claimed["slot"]]}
    report_path.write_text(json.dumps(later))
    before = env["state_path"].read_bytes()
    with pytest.raises(ValueError):
        agent.checkpoint(report_path, env["state_path"], at=AT + timedelta(seconds=1))
    assert before == env["state_path"].read_bytes()


@pytest.mark.parametrize("created,verified", [(AT - timedelta(days=5), AT),
                                            (AT, AT - timedelta(seconds=1)),
                                            (AT, AT + timedelta(seconds=1))])
def test_checkpoint_rejects_old_claim_or_out_of_cycle_verification(env, created, verified):
    entry = {"slot": "old", "status": "posted", "created_at": created.isoformat(), "verified_at": verified.isoformat()}
    env["state_path"].write_text(json.dumps({"paused": True, "history": [entry]}))
    report_path = env["state_path"].with_name("continuous-cycle-test.json")
    report_path.write_text(json.dumps({**cycle_report(), "claims": 1, "public_actions": 1, "action_slots": ["old"]}))
    before = env["state_path"].read_bytes()
    with pytest.raises(ValueError):
        agent.checkpoint(report_path, env["state_path"], at=AT)
    assert before == env["state_path"].read_bytes()


def test_claim_profile_owned_allows_open_morning_browser_without_relaxing_default(env):
    seen = {}
    def runtime_fn(_at, _proposal, *, profile_owned=False):
        seen["profile_owned"] = profile_owned
        return {"checks": {"profile_unlocked": profile_owned}, "blocked": [] if profile_owned else ["profile_unlocked"]}
    env["runtime_fn"] = runtime_fn
    assert agent.claim(proposal(), profile_owned=True, **env)["submit_permitted"] is True
    assert seen["profile_owned"] is True

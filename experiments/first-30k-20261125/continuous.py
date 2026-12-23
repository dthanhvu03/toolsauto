"""PLAN-194 operational ledger/guards; no browser, sender, vendor or money writes.

Run from the repository with its WSL venv.  ``status`` and ``metrics`` are
read-only; ``claim`` fences one intended CUA submit, and ``record`` requires
fresh read-back evidence. ``checkpoint`` saves cycle evidence without touching
the public-action ledger or clearing paused/unknown state.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import importlib
import json
import re
import runpy
import sqlite3
import sys
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
FOLDER = Path(__file__).resolve().parent
POLICY = FOLDER / "continuous-policy.json"
STATE = FOLDER / "continuous-state.json"
DB = ROOT / "storage/data/threads_growth.sqlite"
TARGET = re.compile(r"https://www\.threads\.com/@([A-Za-z0-9_.]+)/post/([A-Za-z0-9_-]+)")
HASH = re.compile(r"[0-9a-f]{64}")
KINDS = {"original", "comment", "reply"}


def moment(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00")) if isinstance(value, str) else value
    if not isinstance(parsed, datetime) or parsed.tzinfo is None:
        raise ValueError("Timezone-aware timestamp required")
    return parsed.astimezone(timezone.utc)


def utcnow():
    return datetime.now(timezone.utc)


def digest(value):
    return hashlib.sha256(" ".join(value.split()).encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, value):
    tmp = Path(path).with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


@contextmanager
def locked(state_path):
    with Path(state_path).with_suffix(".lock").open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def connect(path, *, write=False):
    db = sqlite3.connect(Path(path).resolve().as_uri() + ("?mode=rw" if write else "?mode=ro"), uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    if not write:
        db.execute("PRAGMA query_only=ON")
    return db


def policy_ok(policy):
    exact = {"plan": "PLAN-194", "account": "us28qt", "source": "p30k_cb_20261125",
             "allowed_url": "https://t.me/zt_shopee_bot?start=p30k_cb_20261125", "per_cycle_actions": 1}
    if any(policy.get(k) != v for k, v in exact.items()) or type(policy.get("enabled")) is not bool:
        raise ValueError("Unexpected campaign policy")
    for key, low, high in (("max_actions_24h", 1, 3), ("min_spacing_seconds", 2700, 86400),
                           ("max_original_posts_24h", 0, 1), ("author_cooldown_days", 7, 365),
                           ("context_max_age_seconds", 1, 900)):
        if type(policy.get(key)) is not int or not low <= policy[key] <= high:
            raise ValueError("Unsafe or missing policy limit: " + key)


def proposal_ok(proposal, policy, at):
    kind, text = proposal.get("kind"), proposal.get("text", "")
    if kind not in KINDS or not isinstance(text, str) or not 15 <= len(text) <= 470:
        raise ValueError("Invalid proposal kind or length")
    urls = re.findall(r"https?://[^\s]+", text)
    if any(url != policy["allowed_url"] for url in urls) or len(urls) > 1:
        raise ValueError("Unapproved outbound URL")
    # Reject common disguised URL forms rather than accidentally allowing them.
    if re.search(r"www\.|(?<!https://)t\.me/|canva\.com|shopee\.[a-z]+/", text, re.I):
        raise ValueError("Unapproved/disguised outbound URL")
    if not isinstance(proposal.get("reason"), str) or not proposal["reason"].strip():
        raise ValueError("Editorial reason required")
    age = (at - moment(proposal["context_read_at"])).total_seconds()
    if not 0 <= age <= policy["context_max_age_seconds"]:
        raise ValueError("Stale or future target context")
    if not HASH.fullmatch(proposal.get("parent_sha256", "")):
        raise ValueError("Inspected parent/source hash required")
    target = proposal.get("target_url")
    if kind != "original" and (not isinstance(target, str) or not TARGET.fullmatch(target)):
        raise ValueError("Exact inspected Threads target required")
    if kind == "original" and target:
        raise ValueError("Original must not have a reply target")


def campaign_rows(db, state, initial_publication=None):
    metadata = {item["slot"]: item for item in state.get("history", [])}
    rows = db.execute("SELECT slot,kind,ref,text,status,created_at,post_url FROM own_posts "
                      "WHERE COALESCE(account,'us28qt')='us28qt' AND ref IN ('PLAN-193','PLAN-194')").fetchall()
    result = [{**metadata.get(r["slot"], {}), **dict(r)} for r in rows]
    if initial_publication:
        for row in result:
            if (row["ref"] == "PLAN-193" and row["post_url"] == initial_publication.get("post_url")
                    and hashlib.sha256(row["text"].encode()).hexdigest() == initial_publication.get("caption_sha256")
                    and initial_publication.get("status") == "posted_verified"
                    and initial_publication.get("account") == "us28qt"):
                row["verified_at"] = initial_publication["verified_at"]
    return result


def initial_publication(db_path):
    return read(FOLDER / "publication.json") if Path(db_path).resolve() == DB.resolve() else None


def action_time(row):
    # A claim precedes the actual submit. Verification is a conservative upper
    # bound when no exact submission time was recorded (including PLAN-193).
    return max(moment(row["created_at"]), moment(row.get("verified_at") or row["created_at"]))


def guard_blocks(policy, state, rows, at, proposal=None):
    policy_ok(policy)
    blocked = []
    if not policy["enabled"] or state.get("enabled") is False:
        blocked.append("disabled")
    if state.get("paused"):
        blocked.append("paused")
    if any(r["status"] == "unknown" for r in rows):
        blocked.append("unknown_outcome_no_retry")
    attempted = [r for r in rows if r["status"] in {"posted", "unknown"}]
    recent = [r for r in attempted if action_time(r) >= at - timedelta(days=1)]
    if any(action_time(r) > at for r in attempted):
        blocked.append("future_history_timestamp")
    if len(recent) >= policy["max_actions_24h"]:
        blocked.append("campaign_24h_cap")
    if attempted and (at - max(action_time(r) for r in attempted)).total_seconds() < policy["min_spacing_seconds"]:
        blocked.append("campaign_spacing")
    if any(int(action_time(r).timestamp()) // 1800 == int(at.timestamp()) // 1800 for r in attempted):
        blocked.append("cycle_action_already_claimed")
    if proposal:
        proposal_ok(proposal, policy, at)
        if proposal["kind"] == "original" and sum(r["ref"] == "PLAN-193" or r["kind"] == "p30k194_original" for r in recent) >= policy["max_original_posts_24h"]:
            blocked.append("original_24h_cap")
        if any(digest(r["text"]) == digest(proposal["text"]) for r in attempted):
            blocked.append("duplicate_caption")
        target = proposal.get("target_url")
        if target:
            author_hash = digest(TARGET.fullmatch(target)[1].lower())
            if any(r.get("target_url") == target for r in attempted):
                blocked.append("target_already_attempted")
            if any(r.get("author_hash") == author_hash and action_time(r) >= at - timedelta(days=policy["author_cooldown_days"]) for r in attempted):
                blocked.append("author_cooldown")
    return sorted(set(blocked))


def runtime(at, proposal=None, *, profile_owned=False):
    h = runpy.run_path(str(ROOT / "experiments/threads-genz-20261121/publish_two_posts.py"))
    role = h["load_account_roles"]()["us28qt"]
    cfg, limits, pm2 = h["load_worker_config"](), h["load_limits"](), h["pm2_state"]()
    times = h["posted_rows"]()
    hour = sum(at - timedelta(hours=1) <= t <= at for t in times)
    day = sum(at - timedelta(days=1) <= t <= at for t in times)
    checks = {"growth_disabled": h["runtime_setting"]("growth.enabled") is False and not cfg.enabled,
              "old_agents_stopped": all(pm2.get(k, {}).get("status") == "stopped" for k in h["WORKER_NAMES"]),
              "account_active": h["login_active"](), "role_enabled": role.enabled and role.serves("cashbot"),
              "profile_unlocked": profile_owned or not h["profile_locked"](h["PROFILE"]),
              "outside_quiet_hours": not h["in_quiet_hours"](at, cfg.quiet_hours),
              "hour_quota": hour < (role.max_per_hour if role.max_per_hour is not None else limits.max_replies_per_hour),
              "day_quota": day < (role.max_per_day if role.max_per_day is not None else limits.max_replies_per_day),
              "configured_spacing": not times or (at - max(times)).total_seconds() >= limits.min_delay_sec}
    if proposal and proposal["kind"] == "original":
        checks["role_allows_original"] = role.own_posts
    # Same-account legacy followups also consume the real public-action quota.
    with closing(connect(h["DB_PATH"])) as db:
        followups = db.execute("SELECT f.created_at FROM followups f JOIN growth_posts p ON p.id=f.growth_post_id "
                               "WHERE f.status='answered' AND COALESCE(p.account,'us28qt')='us28qt'").fetchall()
    extra = [moment(r["created_at"]) for r in followups if r["created_at"]]
    all_times = times + extra
    hour = sum(at - timedelta(hours=1) <= t <= at for t in all_times)
    day = sum(at - timedelta(days=1) <= t <= at for t in all_times)
    checks["hour_quota"] = hour < (role.max_per_hour if role.max_per_hour is not None else limits.max_replies_per_hour)
    checks["day_quota"] = day < (role.max_per_day if role.max_per_day is not None else limits.max_replies_per_day)
    checks["configured_spacing"] = not all_times or (at - max(all_times)).total_seconds() >= limits.min_delay_sec
    return {"checks": checks, "blocked": [k for k, v in checks.items() if not v], "posts_last_hour": hour, "posts_last_24h": day,
            "author_cooldown_days": cfg.author_cooldown_days}


def db_blocks(db, proposal=None, at=None, cooldown_days=7):
    blocked = ["account_has_unknown_own_post"] if db.execute("SELECT 1 FROM own_posts WHERE COALESCE(account,'us28qt')='us28qt' AND status='unknown' LIMIT 1").fetchone() else []
    if proposal and proposal.get("target_url"):
        author = TARGET.fullmatch(proposal["target_url"])[1]
        since = (at - timedelta(days=cooldown_days)).isoformat()
        if db.execute("SELECT 1 FROM growth_posts WHERE lower(author)=lower(?) AND "
                      "((status='posted' AND julianday(posted_at)>=julianday(?)) OR status='approved') LIMIT 1", (author, since)).fetchone():
            blocked.append("legacy_author_cooldown_or_approved")
        if db.execute("SELECT 1 FROM growth_posts WHERE post_url=? AND status IN ('posted','approved') LIMIT 1", (proposal["target_url"],)).fetchone():
            blocked.append("legacy_target_already_attempted")
        if db.execute("SELECT 1 FROM followups WHERE lower(author)=lower(?) AND status='answered' "
                      "AND julianday(created_at)>=julianday(?) LIMIT 1", (author, since)).fetchone():
            blocked.append("legacy_followup_author_cooldown")
        old_own = db.execute("SELECT ref,created_at FROM own_posts WHERE status IN ('posted','unknown') AND ref LIKE 'https://www.threads.com/@%' AND julianday(created_at)>=julianday(?)", (since,)).fetchall()
        if any(TARGET.fullmatch(r["ref"]) and TARGET.fullmatch(r["ref"])[1].lower() == author.lower() for r in old_own):
            blocked.append("legacy_conversation_author_cooldown")
    return blocked


def status(policy_path=POLICY, state_path=STATE, db_path=DB, *, at=None, runtime_fn=runtime):
    at = moment(at or utcnow())
    policy, state = read(policy_path), read(state_path)
    with closing(connect(db_path)) as db:
        rows = campaign_rows(db, state, initial_publication(db_path))
        blocks = guard_blocks(policy, state, rows, at) + db_blocks(db)
    rt = runtime_fn(at)
    blocks += rt["blocked"]
    attempted = [r for r in rows if r["status"] in {"posted", "unknown"}]
    recent = [r for r in attempted if action_time(r) >= at - timedelta(days=1)]
    next_after = max((action_time(r) + timedelta(seconds=policy["min_spacing_seconds"]) for r in attempted), default=at)
    unknown = any("unknown" in b for b in blocks)
    research = (policy["enabled"] and state.get("enabled") is not False and not state.get("paused") and not unknown
                and not set(rt["blocked"]) & {"account_active", "profile_unlocked", "role_enabled", "old_agents_stopped", "growth_disabled", "outside_quiet_hours"})
    return {"at": at.isoformat(), "status": "blocked" if blocks else "ready", "blocked": sorted(set(blocks)),
            "public_action_allowed": not blocks, "research_allowed": bool(research), "readonly_metrics_allowed": True,
            "campaign_actions_24h": len(recent), "campaign_cap_24h": policy["max_actions_24h"],
            "next_spacing_eligible_at": max(at, next_after).isoformat(),
            "campaign_attempts": len(rows), "runtime": rt, "realized_net_vnd": None,
            "note": "Readiness is not revenue; target remains pending until attributable settled receipts and all costs are verified."}


def claim(proposal, policy_path=POLICY, state_path=STATE, db_path=DB, *,
          at=None, runtime_fn=runtime, profile_owned=False):
    at = moment(at or utcnow())
    with locked(state_path):
        policy, state = read(policy_path), read(state_path)
        rt = (runtime_fn(at, proposal, profile_owned=True)
              if profile_owned else runtime_fn(at, proposal))
        with closing(connect(db_path, write=True)) as db:
            db.execute("BEGIN IMMEDIATE")
            rows = campaign_rows(db, state, initial_publication(db_path))
            proposal_ok(proposal, policy, at)
            effective = {**policy, "author_cooldown_days": max(policy["author_cooldown_days"], rt.get("author_cooldown_days", 7))}
            blocks = guard_blocks(effective, state, rows, at, proposal) + db_blocks(db, proposal, at, effective["author_cooldown_days"]) + rt["blocked"]
            if blocks:
                db.rollback()
                return {"status": "blocked", "blocked": sorted(set(blocks)), "submit_permitted": False}
            slot = "p30k194-" + digest(proposal["kind"] + (proposal.get("target_url") or "") + proposal["text"])[:24]
            if db.execute("SELECT 1 FROM own_posts WHERE slot=?", (slot,)).fetchone():
                db.rollback()
                return {"status": "blocked", "blocked": ["slot_already_claimed"], "submit_permitted": False}
            entry = {"slot": slot, "kind": "p30k194_" + proposal["kind"], "ref": "PLAN-194", "status": "unknown",
                     "created_at": at.isoformat(), "target_url": proposal.get("target_url"),
                     "parent_sha256": proposal["parent_sha256"], "caption_sha256": hashlib.sha256(proposal["text"].encode()).hexdigest(),
                     "author_hash": digest(TARGET.fullmatch(proposal["target_url"])[1].lower()) if proposal.get("target_url") else None}
            db.execute("INSERT INTO own_posts(slot,kind,ref,text,status,created_at,account) VALUES(?,?,?,?,?,?,?)",
                       (slot, entry["kind"], "PLAN-194", proposal["text"], "unknown", at.isoformat(), "us28qt"))
            db.commit()  # Crash before state save leaves a durable unknown DB fence.
            state.setdefault("history", []).append(entry)
            save(state_path, state)
    return {**entry, "status": "claimed_unknown", "submit_permitted": True, "submit_budget": 1}


def record(slot, proof, state_path=STATE, db_path=DB, *, at=None):
    at = moment(at or utcnow())
    with locked(state_path):
        state = read(state_path)
        entry = next((r for r in state.get("history", []) if r["slot"] == slot), None)
        if not entry:
            raise ValueError("No durable proposal metadata; unknown outcome must remain paused")
        match = TARGET.fullmatch(proof.get("post_url", ""))
        checks = [proof.get("author") == "us28qt", proof.get("author_verified") is True,
                  proof.get("body_matches") is True, proof.get("caption_sha256") == entry["caption_sha256"],
                  match is not None and match[1] == "us28qt",
                  0 <= (at - moment(proof["readback_at"])).total_seconds() <= 900]
        if entry["kind"] != "p30k194_original":
            checks += [proof.get("parent_matches") is True, proof.get("target_url") == entry["target_url"],
                       proof.get("parent_sha256") == entry["parent_sha256"]]
        if not all(checks):
            raise ValueError("Incomplete/incorrect/future/stale readback; keep unknown and do not resubmit")
        with closing(connect(db_path, write=True)) as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT ref,status,text,post_url,account FROM own_posts WHERE slot=?", (slot,)).fetchone()
            if not row or row["ref"] != "PLAN-194" or row["account"] != "us28qt" or hashlib.sha256(row["text"].encode()).hexdigest() != entry["caption_sha256"]:
                raise ValueError("Claim row drift")
            if row["status"] == "posted" and row["post_url"] != proof["post_url"] or row["status"] not in {"unknown", "posted"}:
                raise ValueError("Conflicting ledger outcome")
            db.execute("UPDATE own_posts SET status='posted',post_url=?,error_message=NULL WHERE slot=?", (proof["post_url"], slot))
            entry.update(status="posted", post_url=proof["post_url"], verified_at=proof["readback_at"])
            # Persist the conservative timing proof before clearing DB unknown.
            # Any failure/crash before commit leaves the durable DB fence intact.
            save(state_path, state)
            db.commit()
    return {"status": "posted_verified", "slot": slot, "post_url": proof["post_url"], "submit_again": False}


def pause(reason, state_path=STATE):
    with locked(state_path):
        state = read(state_path)
        state.update(paused=True, pause_reason=str(reason)[:500], paused_at=utcnow().isoformat())
        save(state_path, state)
    return {"status": "paused", "public_action_allowed": False}


def source_metrics(cashback_path, store_path, source, *, cashbot_exclusions=(), store_exclusions=(), at=None):
    at = moment(at or utcnow())
    result = {"at": at.isoformat(), "source": source, "cashbot": None, "store": None, "realized_net_vnd": None, "errors": []}
    for bot, path, excluded in (("cashbot", cashback_path, cashbot_exclusions), ("store", store_path, store_exclusions)):
        try:
            with closing(connect(path)) as db:
                db.execute("BEGIN")
                placeholders = ",".join("?" for _ in excluded) or "NULL"
                if bot == "cashbot":
                    where = f"s.value=? AND u.telegram_user_id NOT IN ({placeholders})" if excluded else "s.value=?"
                    cohort = "SELECT DISTINCT u.telegram_user_id AS uid FROM telegram_users u JOIN bot_state s ON s.key='src:'||u.telegram_user_id WHERE " + where
                    params = (source, *excluded)
                    people = db.execute("SELECT COUNT(*) FROM (" + cohort + ")", params).fetchone()[0]
                    links = db.execute("WITH cohort AS (" + cohort + ") SELECT COUNT(*) FROM link_requests l JOIN cohort c ON c.uid=l.telegram_user_id WHERE l.link_status='created'", params).fetchone()[0]
                    orders = db.execute("WITH cohort AS (" + cohort + ") SELECT COUNT(DISTINCT COALESCE(NULLIF(o.order_sn,''),CAST(o.conversion_id AS TEXT))) FROM shopee_conversions o JOIN cohort c ON c.uid=o.telegram_user_id WHERE UPPER(COALESCE(o.order_status,'')) NOT IN ('CANCELLED','CANCELED','INVALID','REJECTED') AND UPPER(COALESCE(o.validation_status,'')) NOT IN ('FRAUD','REJECTED','INVALID') AND COALESCE(o.fraud_flag,0)=0", params).fetchone()[0]
                    approved = db.execute("WITH cohort AS (" + cohort + ") SELECT COUNT(DISTINCT COALESCE(NULLIF(o.order_sn,''),CAST(o.conversion_id AS TEXT))) FROM shopee_conversions o JOIN cohort c ON c.uid=o.telegram_user_id WHERE UPPER(COALESCE(o.order_status,'')) NOT IN ('CANCELLED','CANCELED','INVALID','REJECTED') AND (UPPER(COALESCE(o.validation_status,''))='APPROVED' OR UPPER(COALESCE(o.settlement_status,''))='SETTLED') AND COALESCE(o.fraud_flag,0)=0", params).fetchone()[0]
                    result[bot] = {"source_customers": people, "created_links": links, "recorded_non_rejected_orders": orders,
                                   "orders_with_approved_or_settled_conversion": approved}
                else:
                    where = f"user_id NOT IN ({placeholders})" if excluded else "1=1"
                    count = db.execute("SELECT COUNT(*) FROM users WHERE " + where, tuple(excluded)).fetchone()[0]
                    recent = (at - timedelta(days=7)).isoformat()
                    orders = db.execute("SELECT COUNT(*) FROM orders WHERE " + where + " AND status IN ('done','partial') AND total>COALESCE(refunded,0) AND julianday(created_at)>=julianday(?)", (*excluded, recent)).fetchone()[0]
                    result[bot] = {"customers": count, "delivered_orders_7d": orders, "paid_promotion": "held_by_policy"}
                db.rollback()
        except (OSError, sqlite3.Error) as exc:
            result["errors"].append(bot + ": " + type(exc).__name__)
    result["notes"] = ["Source is first-touch/new users only and now shared across the campaign, not per-post or causal attribution.",
                       "Historical balances/topups/pending commissions are not new profit; no settled campaign net is inferred."]
    return result


def metrics(policy_path=POLICY):
    policy = read(policy_path)
    policy_ok(policy)
    cb = importlib.import_module("cashback.config").load_settings(dotenv_path=ROOT / ".env")
    store = importlib.import_module("store.config").load_settings(dotenv_path=ROOT / ".env")
    admins = set(cb.admin_user_ids)
    if cb.admin_chat_id is not None:
        admins.add(cb.admin_chat_id)
    return source_metrics(cb.db_path, store.db_path, policy["source"], cashbot_exclusions=tuple(sorted(admins)), store_exclusions=tuple(store.admin_ids))


def checkpoint(report_path, state_path=STATE, *, at=None):
    at = moment(at or utcnow())
    report_path, state_path = Path(report_path).resolve(), Path(state_path).resolve()
    if report_path.parent != state_path.parent or not re.fullmatch(r"continuous-cycle-[A-Za-z0-9_-]+\.json", report_path.name):
        raise ValueError("Cycle report must be named continuous-cycle-*.json beside state")
    report = read(report_path)
    if report.get("plan") != "PLAN-194" or not isinstance(report.get("cycle_result"), str) or not report["cycle_result"].strip():
        raise ValueError("PLAN-194 cycle result required")
    if report.get("trigger") not in {"owner_continuation", "scheduler", "manual"}:
        raise ValueError("Actual cycle trigger required")
    finished = moment(report["finished_at"])
    if not moment(report["started_at"]) <= finished <= at or (at - finished).total_seconds() > 900:
        raise ValueError("Cycle report is future, stale or out of order")
    for key in ("status_snapshot", "metrics_snapshot"):
        snapshot = report.get(key)
        if not isinstance(snapshot, dict) or not 0 <= (finished - moment(snapshot["at"])).total_seconds() <= 900:
            raise ValueError("Fresh status and metrics evidence required")
    for key in ("public_actions", "claims"):
        if type(report.get(key)) is not int or not 0 <= report[key] <= 1:
            raise ValueError("At most one action/claim per cycle")
    if report["public_actions"] > report["claims"]:
        raise ValueError("Public action cannot exceed claims")
    checksum = hashlib.sha256(report_path.read_bytes()).hexdigest()
    with locked(state_path):
        state = read(state_path)
        previous = state.get("last_cycle_at")
        if previous and moment(previous) > finished:
            raise ValueError("Cannot overwrite a newer cycle")
        if previous and moment(previous) == finished:
            if state.get("last_cycle_report_sha256") != checksum:
                raise ValueError("Conflicting cycle at same timestamp")
            return {"status": "already_checkpointed", "report": report_path.name, "submit_permitted": False}
        if report["claims"]:
            slots = report.get("action_slots", [])
            entries = [r for r in state.get("history", []) if r.get("slot") in slots]
            if len(slots) != 1 or len(entries) != 1 or (report["public_actions"] and entries[0].get("status") != "posted"):
                raise ValueError("Claim/action requires existing helper ledger evidence")
            created = moment(entries[0]["created_at"])
            if not moment(report["started_at"]) <= created <= finished or (previous and created <= moment(previous)):
                raise ValueError("Claim belongs to an earlier/different cycle")
            if report["public_actions"]:
                verified = moment(entries[0]["verified_at"])
                if not created <= verified <= finished:
                    raise ValueError("Posted action requires verification within this cycle")
        state.update(last_cycle_at=finished.isoformat(), last_cycle_result=report["cycle_result"],
                     last_cycle_report=report_path.name, last_cycle_report_sha256=checksum,
                     last_cycle_trigger=report["trigger"], last_metrics=report["metrics_snapshot"],
                     last_runtime_status=report["status_snapshot"])
        save(state_path, state)
    return {"status": "checkpointed", "report": report_path.name, "sha256": checksum,
            "last_cycle_at": finished.isoformat(), "trigger": report["trigger"], "submit_permitted": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("status", "metrics", "claim", "record", "pause", "checkpoint"))
    parser.add_argument("--proposal", type=Path)
    parser.add_argument("--slot")
    parser.add_argument("--proof", type=Path)
    parser.add_argument("--reason")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "status":
            result = status()
        elif args.command == "metrics":
            result = metrics()
        elif args.command == "claim" and args.proposal:
            result = claim(read(args.proposal))
        elif args.command == "record" and args.slot and args.proof:
            result = record(args.slot, read(args.proof))
        elif args.command == "pause" and args.reason:
            result = pause(args.reason)
        elif args.command == "checkpoint" and args.report:
            result = checkpoint(args.report)
        else:
            parser.error("Missing command arguments")
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        result = {"status": "blocked", "error_type": type(exc).__name__, "error": str(exc) if isinstance(exc, ValueError) else "Required policy/state/runtime/DB evidence unavailable", "submit_permitted": False}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

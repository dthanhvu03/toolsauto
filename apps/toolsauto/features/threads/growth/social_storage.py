"""PLAN-201 durable public-action storage; constructing this object performs no I/O.

Call initialize_schema only at an approved schema gate. Writers may share the
connection yielded by transaction() with native Growth writes; never use a
second connection to project the same attempt. Publisher-supplied proof is
validated here, not inferred from a toast or a missing URL. Authorization and
current source/policy review remain the publisher's responsibility.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Mapping
from urllib.parse import urlsplit

from toolsauto.features.threads.growth.config import ACCOUNTS, DB_PATH, DEFAULT_ACCOUNT

ICT = timezone(timedelta(hours=7))
BINDING_KEYS = frozenset({"context_sha256", "voice_sha256", "policy_sha256", "draft_sha256"})
LANES = frozenset({"acquisition", "opener", "followup", "legacy_followup", "original"})
STATES = frozenset({"draft", "approved", "submitting", "posted", "unconfirmed", "held", "blocked", "failed_before_submit"})
SLOTS = frozenset({"11:45", "17:30", "20:15"})
_NATIVE = frozenset({"growth_posts", "own_posts", "followups"})
LEGACY_UNSETTLED = frozenset({"submitting", "unconfirmed", "unknown"})
# A missing permalink must not freeze the account for the rest of the day.
# The row stays submitting/unconfirmed, so claim never clicks it a second time.
PUBLIC_HOLD_LIMIT = timedelta(minutes=30)


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def native_hold_stamp(row: Mapping[str, Any]) -> str | None:
    """Lúc một dòng cũ (không có trong sổ) bắt đầu giữ tài khoản: lúc bấm gửi nếu có ghi, không thì lúc tạo."""
    return row.get("hold_at") or row.get("created_at")


def hold_still_blocks(row: Mapping[str, Any], now: datetime) -> bool:
    return _hold_still_blocks(dict(row), now)


def _hold_still_blocks(row: dict, now: datetime) -> bool:
    stamp = row.get("submitted_at")
    if not stamp:
        return True
    try:
        submitted = _at(stamp)
    except (TypeError, ValueError):
        return True
    return now - submitted < PUBLIC_HOLD_LIMIT


def _at(value: datetime | str | None = None) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value is None:
        value = datetime.now(timezone.utc)
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("timestamp must be timezone-aware")
    return value.astimezone(timezone.utc)


def _rows(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict]:
    cursor = conn.execute(sql, args)
    keys = [column[0] for column in cursor.description or ()]
    return [dict(zip(keys, row)) for row in cursor.fetchall()]


def _tables(conn: sqlite3.Connection) -> set[str]:
    return {row["name"] for row in _rows(conn, "SELECT name FROM sqlite_master WHERE type='table'")}


def _bindings(value: Mapping[str, str], text: str) -> dict[str, str]:
    if not isinstance(value, Mapping) or set(value) != BINDING_KEYS:
        raise ValueError("all four immutable bindings are required")
    result = dict(value)
    if any(not isinstance(v, str) or not re.fullmatch(r"[0-9a-f]{64}", v) for v in result.values()):
        raise ValueError("bindings must be sha256 digests")
    if result["draft_sha256"] != text_sha256(text):
        raise ValueError("draft binding does not match text")
    return result


def _decode(row: dict | None) -> dict | None:
    if row is not None:
        for key in ("bindings", "receipt", "proof", "turns"):
            if key in row and row[key] is not None:
                row[key] = json.loads(row[key])
    return row


def _url_key(url: str | None) -> str | None:
    if not url:
        return None
    parsed = urlsplit(url)
    if parsed.hostname in {"threads.net", "www.threads.net", "threads.com", "www.threads.com"}:
        return "threads:" + parsed.path.rstrip("/")
    return url


@dataclass(frozen=True)
class ClaimResult:
    allowed: bool
    reason: str
    action: dict | None = None


class SocialStorage:
    """Lazy additive store. Reads/writes never initialize or migrate implicitly."""

    def __init__(self, db_path: Path | str | None = None):
        self.db_path = Path(db_path) if db_path is not None else Path(DB_PATH)

    @contextmanager
    def _scope(self, conn: sqlite3.Connection | None = None, *, write: bool = False,
               create: bool = False) -> Iterator[sqlite3.Connection]:
        own = conn is None
        if own:
            if not create and not self.db_path.is_file():
                raise FileNotFoundError(self.db_path)
            conn = sqlite3.connect(str(self.db_path) if create else self.db_path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro"),
                                   uri=not create, timeout=30, isolation_level=None)
            if write:
                conn.execute("BEGIN IMMEDIATE")
            else:
                conn.execute("PRAGMA query_only=ON")
        elif write and not conn.in_transaction:
            raise ValueError("shared writes require an explicit outer transaction")
        savepoint = "social_storage_operation"
        try:
            if write:
                conn.execute("SAVEPOINT " + savepoint)
            yield conn
            if write:
                conn.execute("RELEASE " + savepoint)
                if own:
                    conn.commit()
        except BaseException:
            if write and conn.in_transaction:
                conn.execute("ROLLBACK TO " + savepoint)
                conn.execute("RELEASE " + savepoint)
                if own:
                    conn.rollback()
            raise
        finally:
            if own:
                conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """One BEGIN IMMEDIATE connection for ledger/native writes; rolls back on error."""
        with self._scope(write=True) as conn:
            yield conn

    def initialize_schema(self, *, conn: sqlite3.Connection | None = None) -> None:
        with self._scope(conn, write=True, create=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS growth_conversations (
                account TEXT NOT NULL, root_thread TEXT NOT NULL, turns TEXT NOT NULL,
                stage TEXT NOT NULL, bindings TEXT NOT NULL, bridge_state TEXT NOT NULL,
                last_seen TEXT NOT NULL, PRIMARY KEY(account, root_thread))""")
            db.execute("""CREATE TABLE IF NOT EXISTS growth_public_actions (
                action_key TEXT PRIMARY KEY, account TEXT NOT NULL, lane TEXT NOT NULL,
                root_thread TEXT, parent_thread TEXT, target_bot TEXT, slot TEXT,
                native_ref TEXT UNIQUE, text TEXT NOT NULL, draft_sha256 TEXT NOT NULL,
                bindings TEXT NOT NULL, receipt TEXT NOT NULL, state TEXT NOT NULL,
                created_at TEXT NOT NULL, approved_at TEXT, submitted_at TEXT, posted_at TEXT,
                proof TEXT, proof_url TEXT UNIQUE, error TEXT)""")
            db.execute("CREATE INDEX IF NOT EXISTS idx_growth_actions_account_state ON growth_public_actions(account,state)")

    def get_action(self, action_key: str, *, conn: sqlite3.Connection | None = None) -> dict | None:
        with self._scope(conn) as db:
            rows = _rows(db, "SELECT * FROM growth_public_actions WHERE action_key=?", (action_key,))
            return _decode(rows[0]) if rows else None

    def list_actions(self, account: str, states: tuple[str, ...] = ("approved",), limit: int = 20,
                     *, conn: sqlite3.Connection | None = None) -> list[dict]:
        if not states or not set(states) <= STATES or type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("invalid states or bounded limit")
        with self._scope(conn) as db:
            sql = "SELECT * FROM growth_public_actions WHERE account=? AND state IN (" + ",".join("?" for _ in states) + ") ORDER BY created_at,action_key LIMIT ?"
            return [_decode(row) for row in _rows(db, sql, (account, *states, limit))]

    def create_action(self, action_key: str, *, account: str, lane: str, text: str,
                      bindings: Mapping[str, str], root_thread: str | None = None,
                      parent_thread: str | None = None, target_bot: str | None = None,
                      slot: str | None = None, native_ref: str | None = None,
                      receipt: Mapping | None = None, now: datetime | None = None,
                      conn: sqlite3.Connection | None = None) -> dict:
        if not isinstance(action_key, str) or not action_key or len(action_key) > 200 or not isinstance(account, str) or not account or len(account) > 100 or lane not in LANES or not isinstance(text, str) or not text.strip() or len(text) > 10000:
            raise ValueError("action identity, lane and bounded nonempty text are required")
        if lane != "original" and not parent_thread:
            raise ValueError("a reply needs an exact parent")
        if target_bot not in {None, "cashbot", "ai_store"}:
            raise ValueError("invalid offer")
        bound = _bindings(bindings, text)
        if native_ref is not None:
            self._native_ref(native_ref)
        fields = dict(action_key=action_key, account=account, lane=lane, text=text,
                      root_thread=root_thread, parent_thread=parent_thread, target_bot=target_bot,
                      slot=slot, native_ref=native_ref, bindings=_json(bound),
                      draft_sha256=bound["draft_sha256"], receipt=_json(dict(receipt or {})))
        if len(fields["receipt"]) > 24000:
            raise ValueError("receipt too large")
        with self._scope(conn, write=True) as db:
            duplicate = _rows(db, "SELECT * FROM growth_public_actions WHERE action_key=?" + (" OR native_ref=?" if native_ref else ""),
                              (action_key, native_ref) if native_ref else (action_key,))
            if duplicate:
                existing = duplicate[0]
                if any(existing[k] != v for k, v in fields.items() if k != "action_key"):
                    raise ValueError("action/native identity already bound to another payload")
                return _decode(existing)
            keys = list(fields) + ["state", "created_at"]
            db.execute("INSERT INTO growth_public_actions (" + ",".join(keys) + ") VALUES (" + ",".join("?" for _ in keys) + ")",
                       (*fields.values(), "draft", _at(now).isoformat()))
            return self.get_action(action_key, conn=db)

    def approve_action(self, action_key: str, *, bindings: Mapping[str, str],
                       now: datetime | None = None, conn: sqlite3.Connection | None = None) -> bool:
        with self._scope(conn, write=True) as db:
            row = self.get_action(action_key, conn=db)
            if row is None or row["state"] not in {"draft", "failed_before_submit"} or not self._matches(row, bindings):
                return False
            return db.execute("UPDATE growth_public_actions SET state='approved',approved_at=?,error=NULL WHERE action_key=? AND state IN ('draft','failed_before_submit')",
                              (_at(now).isoformat(), action_key)).rowcount == 1

    @staticmethod
    def _matches(row: dict, bindings: Mapping[str, str]) -> bool:
        try:
            return _bindings(bindings, row["text"]) == row["bindings"] and row["draft_sha256"] == text_sha256(row["text"])
        except (ValueError, TypeError, KeyError):
            return False

    @staticmethod
    def _native_ref(value: str) -> tuple[str, int]:
        if not isinstance(value, str) or not re.fullmatch(r"(?:growth_posts|own_posts|followups):[1-9][0-9]*", value):
            raise ValueError("invalid native reference")
        table, key = value.split(":")
        return table, int(key)

    def _native_rows(self, db: sqlite3.Connection, account: str) -> list[dict]:
        tables = _tables(db)
        rows = []
        for table in sorted(_NATIVE & tables):
            for row in _rows(db, "SELECT * FROM " + table):
                owner = row.get("account") or DEFAULT_ACCOUNT
                if table == "followups":
                    parents = _rows(db, "SELECT account FROM growth_posts WHERE id=?", (row["growth_post_id"],)) if "growth_posts" in tables else []
                    owner = (parents[0].get("account") if parents else None) or DEFAULT_ACCOUNT
                if owner == account:
                    rows.append({**row, "native_ref": f"{table}:{row['id']}", "native_table": table, "account": owner})
        return rows

    def unsettled(self, account: str, *, now: datetime | None = None,
                  conn: sqlite3.Connection | None = None) -> list[dict]:
        """Ledger holds block new sends only until PUBLIC_HOLD_LIMIT.

        With ``now``, a submitting/unconfirmed ledger row older than the limit
        stops blocking. The row is not rewritten and cannot be claimed again.
        Omitting ``now`` returns every hold. A legacy native row (not in the
        ledger) expires the same way from ``native_hold_stamp`` (PLAN-261); one
        with no readable stamp keeps blocking.
        """
        instant = _at(now) if now is not None else None
        with self._scope(conn) as db:
            result = _rows(db, "SELECT action_key,account,lane,state,native_ref,submitted_at FROM growth_public_actions WHERE account=? AND state IN ('submitting','unconfirmed')", (account,)) if "growth_public_actions" in _tables(db) else []
            refs = {row["native_ref"] for row in result if row["native_ref"]}
            for row in self._native_rows(db, account):
                if row["status"] in LEGACY_UNSETTLED and row["native_ref"] not in refs:
                    result.append({"account": account, "state": row["status"], "native_ref": row["native_ref"], "action_key": None,
                                   "submitted_at": native_hold_stamp(row)})
            if instant is None:
                return result
            return [row for row in result if _hold_still_blocks(row, instant)]

    def budget(self, account: str, now: datetime | None = None, *, conn: sqlite3.Connection | None = None) -> dict:
        instant = _at(now)
        with self._scope(conn) as db:
            actions = _rows(db, "SELECT * FROM growth_public_actions WHERE account=? AND state='posted'", (account,)) if "growth_public_actions" in _tables(db) else []
            events = {}
            native_refs = {a["native_ref"] for a in actions if a["native_ref"]}
            for a in actions:
                events[_url_key(a["proof_url"]) or "action:" + a["action_key"]] = (a["lane"], a["posted_at"])
            for row in self._native_rows(db, account):
                if row["native_ref"] in native_refs or row["status"] not in {"posted", "answered"}:
                    continue
                table = row["native_table"]
                lane = "original" if table == "own_posts" else "legacy_followup" if table == "followups" else "acquisition"
                stamp = row.get("posted_at") if table == "growth_posts" else row.get("created_at")
                key = _url_key(row.get("post_url") if table == "own_posts" else row.get("reply_url")) or row["native_ref"]
                events.setdefault(key, (lane, stamp))
            out = dict(reply_24h=0, reply_1h=0, opener_24h=0, followup_24h=0, original_vn_day=0,
                       last_public_at=None, unknown_history=0, reservations=len(self.unsettled(account, now=instant, conn=db)))
            for lane, stamp in events.values():
                try:
                    if not stamp:
                        raise ValueError("missing history timestamp")
                    when = _at(stamp)
                    if when > instant:
                        raise ValueError("future history timestamp")
                except (ValueError, TypeError):
                    out["unknown_history"] += 1
                    continue
                if out["last_public_at"] is None or when > _at(out["last_public_at"]):
                    out["last_public_at"] = when.isoformat()
                if lane == "original":
                    out["original_vn_day"] += when.astimezone(ICT).date() == instant.astimezone(ICT).date()
                elif when >= instant - timedelta(hours=24):
                    out["reply_24h"] += 1
                    out["reply_1h"] += when >= instant - timedelta(hours=1)
                    out["opener_24h"] += lane == "opener"
                    out["followup_24h"] += lane == "followup"
            return out

    def _move_native(self, db: sqlite3.Connection, action: dict, state: str, stamp: str,
                     *, expected: tuple[str, ...], url: str | None = None, error: str | None = None) -> None:
        if not action["native_ref"]:
            return
        table, key = self._native_ref(action["native_ref"])
        rows = [x for x in self._native_rows(db, action["account"]) if x["native_ref"] == action["native_ref"]]
        if not rows or rows[0]["status"] not in expected:
            raise ValueError("native row missing, changed or belongs to another account")
        row = rows[0]
        current_text = row.get("actual_reply") or row.get("suggested_reply") if table == "growth_posts" else row.get("text") if table == "own_posts" else row.get("reply_text")
        if state == "submitting" and current_text != action["text"]:
            raise ValueError("native draft changed")
        columns = {x["name"] for x in _rows(db, "PRAGMA table_info(" + table + ")")}
        values = {"status": "answered" if state == "posted" and table == "followups" else state}
        for name, value in [("error_message", error), ("actual_reply", action["text"]), ("reply_text", action["text"]),
                            ("reply_url" if table != "own_posts" else "post_url", url)]:
            if name in columns and (state == "posted" or name in {"actual_reply", "reply_text", "error_message"}):
                values[name] = value
        # Keep the ledger's posted_at as the canonical send time. Native created_at
        # identifies when a draft/follow-up row was created and must remain immutable.
        if table == "growth_posts" and "posted_at" in columns and state == "posted":
            values["posted_at"] = stamp
        if "account" in columns:
            values["account"] = action["account"]
        sql = "UPDATE " + table + " SET " + ",".join(k + "=?" for k in values) + " WHERE id=? AND status IN (" + ",".join("?" for _ in expected) + ")"
        if db.execute(sql, (*values.values(), key, *expected)).rowcount != 1:
            raise ValueError("native CAS conflict")

    def claim_action(self, action_key: str, *, account: str, bindings: Mapping[str, str],
                     identity_account: str | None, role_allowed: bool, enabled: bool, quiet: bool,
                     now: datetime | None = None, min_spacing_seconds: float = 0,
                     preflight: Mapping | None = None,
                     conn: sqlite3.Connection | None = None) -> ClaimResult:
        instant = _at(now)
        try:
            with self._scope(conn, write=True) as db:
                row = self.get_action(action_key, conn=db)
                if row is None or row["state"] != "approved" or row["account"] != account:
                    return ClaimResult(False, "not_approved")
                if enabled is not True or role_allowed is not True or identity_account != account or quiet is not False:
                    return ClaimResult(False, "authorization")
                if not self._matches(row, bindings):
                    return ClaimResult(False, "stale_bindings")
                stored_preflight = None
                if row["lane"] == "original":
                    if not isinstance(preflight, Mapping) or preflight.get("baseline_read") is not True:
                        return ClaimResult(False, "original_baseline_required")
                    baseline = preflight.get("baseline_ids")
                    if (not isinstance(baseline, list) or len(baseline) > 4096
                            or any(not isinstance(item, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", item) for item in baseline)
                            or len(set(baseline)) != len(baseline)):
                        return ClaimResult(False, "invalid_original_baseline")
                    baseline_at = _at(preflight.get("baseline_read_at"))
                    if baseline_at > instant or baseline_at < instant - timedelta(seconds=60):
                        return ClaimResult(False, "stale_original_baseline")
                    stored_preflight = _json({"baseline_read": True, "baseline_ids": baseline,
                                              "baseline_read_at": baseline_at.isoformat()})
                elif preflight is not None:
                    return ClaimResult(False, "unexpected_preflight")
                if self.unsettled(account, now=instant, conn=db):
                    return ClaimResult(False, "unsettled")
                usage = self.budget(account, instant, conn=db)
                if usage["unknown_history"]:
                    return ClaimResult(False, "unknown_history")
                if usage["last_public_at"] and (instant - _at(usage["last_public_at"])).total_seconds() < min_spacing_seconds:
                    return ClaimResult(False, "spacing")
                if row["lane"] == "original":
                    local = instant.astimezone(ICT)
                    if not row["slot"] or not re.fullmatch(r"\d{4}-\d{2}-\d{2} (?:11:45|17:30|20:15)", row["slot"]):
                        return ClaimResult(False, "invalid_slot")
                    slot = datetime.fromisoformat(row["slot"]).replace(tzinfo=ICT)
                    if slot.date() != local.date() or slot > local:
                        return ClaimResult(False, "slot_not_due")
                    used = _rows(db, "SELECT action_key FROM growth_public_actions WHERE account=? AND lane='original' AND slot=? AND state IN ('submitting','unconfirmed','posted')", (account, row["slot"]))
                    legacy_slot = any(x.get("slot") == row["slot"] and x["status"] in ({"posted"} | LEGACY_UNSETTLED) for x in self._native_rows(db, account))
                    if usage["original_vn_day"] >= 3 or used or legacy_slot:
                        return ClaimResult(False, "original_cap_or_slot")
                else:
                    if usage["reply_24h"] >= 20 or usage["reply_1h"] >= 3:
                        return ClaimResult(False, "reply_cap")
                    if row["lane"] == "followup" and usage["followup_24h"] >= 2:
                        return ClaimResult(False, "followup_cap")
                self._move_native(db, row, "submitting", instant.isoformat(), expected=("approved",))
                changed = db.execute("UPDATE growth_public_actions SET state='submitting',submitted_at=?,proof=?,error=NULL WHERE action_key=? AND state='approved'", (instant.isoformat(), stored_preflight, action_key)).rowcount
                if changed != 1:
                    raise ValueError("action CAS conflict")
                return ClaimResult(True, "claimed", self.get_action(action_key, conn=db))
        except (ValueError, sqlite3.IntegrityError):
            return ClaimResult(False, "state_conflict")

    @staticmethod
    def _valid_proof(row: dict, proof: Mapping | None, instant: datetime) -> bool:
        """Accept only observations bound to this account, exact draft and real parent."""
        if not isinstance(proof, Mapping):
            return False
        try:
            account = row["account"]
            expected_handle = ACCOUNTS[account].handle.lstrip("@").casefold()
            author = proof.get("author")
            content = proof.get("content")
            if (not isinstance(author, str) or author.lstrip("@").casefold() != expected_handle
                    or not isinstance(content, str) or content != row["text"]
                    or text_sha256(content) != row["draft_sha256"]):
                return False
            thread_id = proof.get("thread_id")
            if not isinstance(thread_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", thread_id):
                return False
            parsed = urlsplit(proof.get("url", ""))
            expected_path = f"/@{expected_handle}/post/{thread_id}"
            if (parsed.username is not None or parsed.password is not None or parsed.port is not None
                    or parsed.query or parsed.fragment or parsed.scheme != "https"
                    or parsed.hostname not in {"threads.com", "www.threads.com", "threads.net", "www.threads.net"}
                    or parsed.path.rstrip("/").casefold() != expected_path.casefold()):
                return False
            submitted = _at(row["submitted_at"])
            observed = _at(proof["observed_at"])
            if observed < submitted or observed > instant:
                return False
            original = row["lane"] == "original"
            if proof.get("verified") is not True or proof.get("action_key") != row["action_key"]:
                return False
            if (proof.get("account") != account or proof.get("draft_sha256") != row["draft_sha256"]
                    or proof.get("submitted_at") != row["submitted_at"]
                    or proof.get("parent_thread") != row["parent_thread"]
                    or proof.get("is_original") is not original):
                return False
            if original:
                baseline = proof.get("baseline_ids")
                source = proof.get("source")
                saved = row.get("proof")
                if not isinstance(saved, Mapping):
                    return False
                if (proof.get("fresh") is not True or proof.get("baseline_read") is not True
                        or saved.get("baseline_read") is not True
                        or not isinstance(baseline, list) or len(baseline) > 4096
                        or any(not isinstance(item, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", item) for item in baseline)
                        or len(set(baseline)) != len(baseline) or thread_id in baseline
                        or baseline != saved.get("baseline_ids")
                        or proof.get("baseline_read_at") != saved.get("baseline_read_at")
                        or _at(saved.get("baseline_read_at")) > submitted
                        or source not in {"response_payload", "fresh_page_payload"}
                        or proof.get("parent_code") is not None):
                    return False
                created = _at(proof["created_at"])
                # Threads exposes second-resolution creation times; permit only that
                # documented precision while requiring a post-submit observation.
                if created < submitted - timedelta(seconds=1) or created > observed:
                    return False
            else:
                if (proof.get("parent_code") != row["parent_thread"]
                        or proof.get("parent_source") != "reply_relation"
                        or proof.get("is_original") is not False):
                    return False
            return True
        except (KeyError, ValueError, TypeError, OverflowError):
            return False

    def finish_action(self, action_key: str, outcome: str, *, account: str,
                      proof: Mapping | None = None, error: str | None = None,
                      now: datetime | None = None, conn: sqlite3.Connection | None = None) -> bool:
        if outcome not in {"posted", "unconfirmed", "failed_before_submit"}:
            raise ValueError("invalid terminal outcome")
        instant = _at(now)
        try:
            with self._scope(conn, write=True) as db:
                row = self.get_action(action_key, conn=db)
                if row is None or row["account"] != account or row["state"] not in {"submitting", "unconfirmed"}:
                    return False
                if row["state"] == "unconfirmed" and outcome != "posted":
                    return False  # Repeated absence must not erase the original unknown evidence.
                if outcome == "posted" and not self._valid_proof(row, proof, instant):
                    return False
                if outcome == "failed_before_submit":
                    identity = {k: row[k] for k in ("action_key", "account", "draft_sha256", "submitted_at")}
                    if not isinstance(proof, Mapping) or proof.get("not_submitted") is not True or any(proof.get(k) != value for k, value in identity.items()):
                        return False
                url = proof["url"] if outcome == "posted" else None
                persisted_proof = dict(proof or {})
                if row["lane"] == "original" and isinstance(row.get("proof"), Mapping):
                    preflight = row["proof"]
                    if any(key in persisted_proof and persisted_proof[key] != value for key, value in preflight.items()):
                        return False
                    persisted_proof = {**preflight, **persisted_proof}
                self._move_native(db, row, outcome, instant.isoformat(), expected=(row["state"],), url=url, error=error)
                db.execute("UPDATE growth_public_actions SET state=?,posted_at=?,proof=?,proof_url=?,error=? WHERE action_key=? AND state=?",
                           (outcome, instant.isoformat() if outcome == "posted" else None, _json(persisted_proof) if persisted_proof else None, url, error, action_key, row["state"]))
                return True
        except (ValueError, sqlite3.IntegrityError):
            return False

    def save_conversation(self, account: str, root_thread: str, turns: list[dict], *,
                          stage: str = "conversation", bindings: Mapping | None = None,
                          bridge_state: str = "", now: datetime | None = None,
                          conn: sqlite3.Connection | None = None) -> dict:
        instant = _at(now)
        allowed = {"thread_id", "parent_thread", "speaker", "author", "text", "created_at"}
        clean = {}
        if not isinstance(account, str) or not account or not isinstance(root_thread, str) or not root_thread or not isinstance(turns, list) or len(turns) > 100:
            raise ValueError("bounded public conversation is required")
        if not isinstance(stage, str) or len(stage) > 64 or not isinstance(bridge_state, str) or len(bridge_state) > 2000:
            raise ValueError("bounded conversation state is required")
        if bindings is not None and (not isinstance(bindings, Mapping) or set(bindings) - BINDING_KEYS or any(not isinstance(v, str) or not re.fullmatch(r"[0-9a-f]{64}", v) for v in bindings.values())):
            raise ValueError("conversation bindings contain only hash references")
        for turn in turns:
            if not isinstance(turn, dict) or set(turn) - allowed or not all(isinstance(turn.get(k), str) and turn[k] for k in ["thread_id", "speaker", "text", "created_at"]):
                raise ValueError("invalid public turn fields")
            if any(turn.get(k) is not None and not isinstance(turn[k], str) for k in ("parent_thread", "author")) or len(turn["speaker"]) > 100 or len(turn.get("author") or "") > 100 or len(turn.get("parent_thread") or "") > 200:
                raise ValueError("invalid public speaker/parent fields")
            stamp = _at(turn["created_at"])
            if stamp > instant or len(turn["text"]) > 10000:
                raise ValueError("invalid public turn time or length")
            if stamp >= instant - timedelta(days=7):
                clean[turn["thread_id"]] = {**turn, "created_at": stamp.isoformat()}
        bounded = sorted(clean.values(), key=lambda x: (x["created_at"], x["thread_id"]))[-6:]
        with self._scope(conn, write=True) as db:
            old = _rows(db, "SELECT last_seen FROM growth_conversations WHERE account=? AND root_thread=?", (account, root_thread))
            if old and _at(old[0]["last_seen"]) > instant:
                raise ValueError("conversation update is stale")
            db.execute("INSERT INTO growth_conversations(account,root_thread,turns,stage,bindings,bridge_state,last_seen) VALUES(?,?,?,?,?,?,?) ON CONFLICT(account,root_thread) DO UPDATE SET turns=excluded.turns,stage=excluded.stage,bindings=excluded.bindings,bridge_state=excluded.bridge_state,last_seen=excluded.last_seen",
                       (account, root_thread, _json(bounded), stage, _json(dict(bindings or {})), bridge_state, instant.isoformat()))
            return self.load_conversation(account, root_thread, now=instant, conn=db)

    def load_conversation(self, account: str, root_thread: str, *, now: datetime | None = None,
                          conn: sqlite3.Connection | None = None) -> dict | None:
        instant = _at(now)
        with self._scope(conn) as db:
            rows = _rows(db, "SELECT * FROM growth_conversations WHERE account=? AND root_thread=?", (account, root_thread))
            if not rows or _at(rows[0]["last_seen"]) < instant - timedelta(days=7):
                return None
            row = _decode(rows[0])
            row["turns"] = [t for t in row["turns"] if instant - timedelta(days=7) <= _at(t["created_at"]) <= instant][-6:]
            return row

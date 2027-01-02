"""PLAN-201 single-submit coordinator; storage owns atomic ledger/native fencing.

The caller supplies a fresh policy/copy/context/voice/deadline preflight. The
coordinator independently enforces identity, slot timing, immutable bindings and
observed browser evidence. It never initializes schema or opens a browser.
"""

from __future__ import annotations

import hashlib
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Mapping
from urllib.parse import urlsplit

from toolsauto.features.threads.growth.config import ACCOUNTS, SOCIAL_ACCOUNT
from toolsauto.features.threads.growth.scanner import ThreadsScanner
from toolsauto.features.threads.growth.social_storage import SocialStorage


ICT = timezone(timedelta(hours=7))


def _instant(value) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("aware time required")
    return value.astimezone(timezone.utc)


def _text(value: str) -> str:
    return " ".join(value.split())


def _permalink(value) -> tuple[str, str] | None:
    if not isinstance(value, str):
        return None
    try:
        p = urlsplit(value)
        target = ThreadsScanner.parse_post_url(p.path)
        if (p.scheme != "https" or p.hostname not in {"threads.com", "www.threads.com", "threads.net", "www.threads.net"}
                or p.username or p.password or p.port not in (None, 443) or not target
                or p.path.rstrip("/") != f"/@{target[0]}/post/{target[1]}"):
            return None
        return target[0].lower(), target[1]
    except ValueError:
        return None


@dataclass(frozen=True)
class PublicationGate:
    allowed: bool
    bindings: Mapping[str, str]
    identity_account: str | None
    role_allowed: bool
    enabled: bool
    quiet: bool
    reason: str = ""


@dataclass(frozen=True)
class PublishResult:
    status: str
    reason: str
    action_key: str
    url: str | None = None
    submitted: bool = False


class _NoSubmit(RuntimeError):
    pass


def strict_public_proof(action: dict, observation: Mapping, returned_url, now: datetime) -> dict | None:
    """Only observed exact copy/author/parent and a fresh original can become posted."""
    try:
        parsed = _permalink(returned_url)
        if (not isinstance(observation, Mapping) or not parsed
                or observation.get("post_url") != returned_url
                or parsed[0] != ACCOUNTS[action["account"]].handle.lower().lstrip("@")
                or parsed[1] != observation.get("thread_id")
                or not isinstance(observation.get("author"), str)
                or observation["author"].lower().lstrip("@") != ACCOUNTS[action["account"]].handle.lower().lstrip("@")
                or observation.get("content") != action["text"]
                or observation.get("submit_attempted") is not True
                or observation.get("submitted_at") != action["submitted_at"]):
            return None
        original = action["lane"] == "original"
        if observation.get("is_original") is not original:
            return None
        submitted = _instant(action["submitted_at"])
        observed = _instant(observation.get("observed_at"))
        instant = _instant(now)
        if not submitted <= observed <= instant:
            return None
        if original:
            baseline = observation.get("baseline_ids")
            preflight = action.get("proof")
            if (not isinstance(preflight, Mapping) or baseline != preflight.get("baseline_ids")
                    or observation.get("baseline_read") is not preflight.get("baseline_read")
                    or _instant(observation.get("baseline_read_at")) != _instant(preflight.get("baseline_read_at"))):
                return None
            created = _instant(observation.get("created_at"))
            # Threads taken_at may have whole-second precision. Baseline exclusion
            # and an observation made after submit are both still mandatory.
            floor = datetime.fromtimestamp(int(submitted.timestamp()), timezone.utc)
            if (observation.get("fresh") is not True or observation.get("baseline_read") is not True
                    or not isinstance(baseline, list) or len(baseline) > 4096
                    or any(not isinstance(item, str) for item in baseline)
                    or parsed[1] in baseline or not floor <= created <= observed
                    or observation.get("parent_code") is not None
                    or observation.get("source") not in {"response_payload", "fresh_page_payload"}):
                return None
        elif (observation.get("parent_code") != action["parent_thread"]
              or observation.get("parent_source") != "reply_relation"):
            return None
        proof = dict(verified=True, action_key=action["action_key"], account=action["account"],
                     draft_sha256=action["draft_sha256"], submitted_at=action["submitted_at"],
                     parent_thread=action["parent_thread"], is_original=original,
                     url=returned_url, thread_id=parsed[1], observed_at=observed.isoformat(),
                     author=observation["author"], content=observation["content"],
                     parent_code=observation.get("parent_code"))
        if original:
            proof.update(fresh=True, baseline_read=True, baseline_ids=baseline,
                         baseline_read_at=preflight["baseline_read_at"],
                         source=observation.get("source"), created_at=created.isoformat())
        else:
            proof["parent_source"] = observation.get("parent_source")
        return proof
    except (KeyError, ValueError, TypeError, AttributeError):
        return None


class PublicActionPublisher:
    def __init__(self, store: SocialStorage, *, now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
        self.store, self.now = store, now

    @staticmethod
    def _slot_due(action: dict, now: datetime) -> bool:
        if action["lane"] != "original":
            return True
        try:
            slot = datetime.fromisoformat(action["slot"]).replace(tzinfo=ICT)
            jitter = int(hashlib.md5(action["slot"].encode()).hexdigest(), 16) % 26
            return (slot.date() == now.astimezone(ICT).date()
                    and slot + timedelta(minutes=jitter) <= now < slot + timedelta(hours=2))
        except (ValueError, TypeError, KeyError):
            return False

    def publish(self, action_key: str, browser, *, account: str, bindings: Mapping[str, str],
                identity_account: str | None, role_allowed: bool, enabled: bool, quiet: bool,
                min_spacing_seconds: float = 0, target_url: str | None = None,
                preflight: Callable[[dict], PublicationGate | Mapping] | None = None) -> PublishResult:
        """Publish an approved action once; preflight must be fresh and read-only.

        preflight runs before composing and again at before_submit. It must not
        navigate the page or make a model call while the composer is open.
        """
        def held(reason):
            return PublishResult("held", reason, action_key)

        try:
            if self.store.unsettled(account, now=_instant(self.now())):
                return held("unsettled")  # Active through the hold window, including flags off.
            action = self.store.get_action(action_key)
        except Exception as exc:
            return held("storage_" + type(exc).__name__)
        if not action or action["state"] != "approved" or action["account"] != account:
            return held("not_approved")
        if account != SOCIAL_ACCOUNT or account not in ACCOUNTS or identity_account != account:
            return held("identity")
        if role_allowed is not True or enabled is not True or quiet is not False:
            return held("authorization")
        if not callable(preflight):
            return held("preflight_required")
        if action["lane"] != "original":
            target_url = target_url or action.get("receipt", {}).get("target_url")
            target = _permalink(target_url)
            if not target or target[1] != action["parent_thread"]:
                return held("parent_url_mismatch")
        raw, claimed, hook_calls = {}, None, 0

        def check():
            value = preflight(deepcopy(action))
            if isinstance(value, Mapping):
                try:
                    value = PublicationGate(**value)
                except TypeError:
                    raise _NoSubmit("invalid_preflight") from None
            if not isinstance(value, PublicationGate) or value.allowed is not True:
                raise _NoSubmit(value.reason if isinstance(value, PublicationGate) else "invalid_preflight")
            if (value.identity_account != account or value.role_allowed is not True
                    or value.enabled is not True or value.quiet is not False):
                raise _NoSubmit("authorization")
            if dict(value.bindings) != dict(bindings) or not self.store._matches(action, value.bindings):
                raise _NoSubmit("stale_bindings")
            live = browser.live_handle()
            if not isinstance(live, str) or live.lower().lstrip("@") != ACCOUNTS[account].handle.lower():
                raise _NoSubmit("identity")
            if not self._slot_due(action, _instant(self.now())):
                raise _NoSubmit("slot_not_due")
            return value

        def before_submit():
            nonlocal claimed, hook_calls
            hook_calls += 1
            if hook_calls != 1:
                raise _NoSubmit("duplicate_submit_hook")
            current = check()
            result = self.store.claim_action(
                action_key, account=account, bindings=current.bindings,
                identity_account=current.identity_account, role_allowed=current.role_allowed,
                enabled=current.enabled, quiet=current.quiet, now=_instant(self.now()),
                min_spacing_seconds=min_spacing_seconds,
                preflight=(
                    {key: raw.get(key) for key in ("baseline_read", "baseline_ids", "baseline_read_at")}
                    if action["lane"] == "original" else None
                ),
            )
            if not result.allowed:
                raise _NoSubmit(result.reason)
            claimed = result.action
            raw["before_submit_called"] = True
            raw["submitted_at"] = claimed["submitted_at"]

        def uncertain(reason, *, no_submit_evidence=False):
            if claimed is None:
                return held(reason)
            # A completed driver call with invalid/missing public evidence is
            # ambiguous even if its returned observation says no click.
            attempted = not (no_submit_evidence and raw.get("submit_attempted") is False)
            if not attempted:
                proof = {key: claimed[key] for key in ("action_key", "account", "draft_sha256", "submitted_at")}
                proof["not_submitted"] = True
                outcome = "failed_before_submit"
            else:
                proof, outcome = None, "unconfirmed"
            try:
                saved = self.store.finish_action(action_key, outcome, account=account, proof=proof,
                                                 error=reason, now=_instant(self.now()))
            except Exception:
                saved = False
            return PublishResult(outcome if saved else "held", reason if saved else "result_persist_failed",
                                 action_key, submitted=attempted)

        try:
            check()
            if action["lane"] == "original":
                url = browser.create_post(action["text"], before_submit=before_submit, proof=raw)
            else:
                url = browser.reply(target_url, action["text"], before_submit=before_submit, proof=raw)
            if claimed is None:
                return held("driver_skipped_fence")
            proof = strict_public_proof(claimed, raw, url, _instant(self.now()))
            if proof is None:
                return uncertain("unconfirmed_observation")
            if not self.store.finish_action(action_key, "posted", account=account, proof=proof, now=_instant(self.now())):
                return uncertain("proof_persistence_rejected")
            return PublishResult("posted", "verified", action_key, url, True)
        except BaseException as exc:
            result = uncertain(str(exc) if isinstance(exc, _NoSubmit) else type(exc).__name__,
                               no_submit_evidence=True)
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            return result

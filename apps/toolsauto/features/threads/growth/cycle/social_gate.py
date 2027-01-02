"""Chốt an toàn của tài khoản xã hội: ngữ cảnh, bằng chứng, lý do giữ lại."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import timedelta
from typing import Dict, Optional

from toolsauto.features.threads.growth import content, conversation, editorial, social_policy, social_storage
from toolsauto.features.threads.growth.browser import (
    SOCIAL_CONTEXT_BINDING_VERSION,
    screened_thread_context,
    social_context_binding,
)
from toolsauto.features.threads.growth.config import (
    ACCOUNTS,
    DEFAULT_ACCOUNT,
    SOCIAL_ACCOUNT,
    AccountRole,
    WorkerConfig,
    pilot_adopted,
)
from toolsauto.features.threads.growth.cycle.common import (
    OWN_POST_WINDOW,
    CycleReport,
    _reply_permalink,
    _social_reason_code,
    logger,
)
from toolsauto.features.threads.growth.social_storage import SocialStorage
from toolsauto.features.threads.growth.voice import VoiceLoadError, load_voice


class SocialGate:
    # ── bài riêng (PLAN-159) ───────────────────────────────────
    def _own_post_slot(self, cfg: WorkerConfig, account: str = DEFAULT_ACCOUNT) -> Optional[str]:
        """Khung giờ đang tới lượt mà chưa đăng: ``"2026-11-06 20:15"`` — lệch ngẫu nhiên cố định 0–25 phút / khung.

        Tài khoản không phải chính có tiền tố: ``"<tài khoản> 2026-11-06 20:15"`` (mỗi tài khoản một bài mỗi khung).
        """
        now_vn = self.now().astimezone(content.ICT)
        day = now_vn.date().isoformat()
        for raw in str(cfg.own_post_times).replace(";", ",").split(","):
            raw = raw.strip()
            try:
                hh, mm = (int(x) for x in raw.split(":"))
                base = now_vn.replace(hour=hh, minute=mm, second=0, microsecond=0)
            except ValueError:
                continue
            slot = f"{day} {hh:02d}:{mm:02d}"
            if account != DEFAULT_ACCOUNT:
                slot = f"{account} {slot}"
            jitter = int(hashlib.md5(slot.encode()).hexdigest(), 16) % 26
            if base + timedelta(minutes=jitter) <= now_vn < base + OWN_POST_WINDOW:
                if not self.runner.storage.own_post_slot_done(slot):
                    return slot
        return None

    def _public_send_held(self, account: str, report: CycleReport) -> bool:
        try:
            held = bool(SocialStorage(self.runner.storage.db_path).unsettled(account, now=self.now()))
        except (OSError, sqlite3.Error, ValueError, TypeError):
            held = True
        if held:
            report.quota_note = f"@{ACCOUNTS[account].handle}: chờ xác minh lần gửi trước"
        return held

    def _uses_public_ledger(self, account: str, cfg: WorkerConfig) -> bool:
        if account != SOCIAL_ACCOUNT:
            return False
        if pilot_adopted(cfg):
            return True
        # A provisioned ledger is a permanent safety adoption, even with flags off.
        try:
            path = self.runner.storage.db_path.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(path, uri=True)) as db:
                return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='growth_public_actions'").fetchone() is not None
        except (OSError, sqlite3.Error):
            return True

    def _social_context_hold_reason(self, snapshot, account: str) -> Optional[str]:
        now = self.now()
        if snapshot is None:
            return "snapshot_missing"
        if snapshot.status != "complete":
            return "reader_" + _social_reason_code(snapshot.reason)
        if snapshot.truncated:
            return "context_truncated"
        if not snapshot.root or not snapshot.target:
            return "context_post_missing"
        if not snapshot.observed_at:
            return "context_observation_missing"
        if not timedelta(0) <= now - snapshot.observed_at <= timedelta(seconds=60):
            return "context_observation_stale"
        if (snapshot.own_handle or "").lower().lstrip("@") != ACCOUNTS[account].handle.lower():
            return "profile_identity_mismatch"
        root, target = snapshot.root, snapshot.target
        if not root.created_at:
            return "root_timestamp_missing"
        if not now - timedelta(days=7) <= root.created_at <= now:
            return "root_outside_window"
        selected = [turn for turn in snapshot.turns if turn.post.thread_id != target.thread_id]
        for turn in selected:
            if not turn.post.created_at:
                return "turn_timestamp_missing"
            if not now - timedelta(days=7) <= turn.post.created_at <= now:
                return "turn_outside_window"
            if len(turn.post.content) > 1800:
                return "turn_text_too_long"
        incoming = target.content if target.thread_id != root.thread_id else ""
        speaker = ("self" if target.author.lower() == ACCOUNTS[account].handle.lower() else
                   "root_author" if target.author.lower() == root.author.lower() else "other")
        if incoming and speaker == "self":
            return "self_reply_target"
        return None

    def _social_context(self, snapshot, account: str, role: AccountRole):
        if self._social_context_hold_reason(snapshot, account) is not None:
            return None
        root, target = snapshot.root, snapshot.target
        selected = [turn for turn in snapshot.turns if turn.post.thread_id != target.thread_id]
        incoming = target.content if target.thread_id != root.thread_id else ""
        speaker = ("self" if target.author.lower() == ACCOUNTS[account].handle.lower() else
                   "root_author" if target.author.lower() == root.author.lower() else "other")
        context = dict(account=account, root_thread=root.thread_id, parent_thread=target.thread_id,
                       allowed_bots=tuple(role.bots), incoming=incoming,
                       incoming_speaker=speaker, turns=tuple(t.post.content for t in selected),
                       turn_speakers=tuple(t.speaker_role for t in selected),
                       media_state="none" if snapshot.media_presence is False else "unknown",
                       # Presence is not the same as semantic dependency. Let the policy
                       # assess whether the visible text is sufficient; required unread
                       # media still fails closed inside social_policy.
                       media_required=False, media_text="")
        return root.content, context

    @staticmethod
    def _hold_social_candidate(report: CycleReport, reason: str) -> None:
        report.social_held += 1
        logger.info("Threads social candidate held (%s)", _social_reason_code(reason))

    def _read_social_context(self, browser, target_url: str, root_id: str | None = None):
        target = _reply_permalink(target_url)
        if not target:
            return None
        return browser.read_thread_context(target_url, own_handle=ACCOUNTS[SOCIAL_ACCOUNT].handle,
                                           focus_thread_id=target[1], expected_root_id=root_id, max_turns=6)

    def _refresh_social_context(self, profile_path: str, target_url: str, root_id: str, account: str):
        expected = ACCOUNTS[account].handle.lower()
        with self.browser_factory(profile_path) as browser:
            if ((browser.own_handle() or "").lower().lstrip("@") != expected
                    or (browser.live_handle() or "").lower().lstrip("@") != expected):
                return None
            return self._read_social_context(browser, target_url, root_id)

    @staticmethod
    def _social_binding_media_required(receipt: Dict, *, record_valid: bool) -> bool:
        policies = receipt.get("conversation_draft", {}).get("policy_receipt", {})
        return not (record_valid and receipt.get("context", {}).get("media_required") is False
                    and all(isinstance(policies.get(kind), dict) and policies[kind].get("status") == "allowed"
                            and policies[kind].get("context_sufficient") is True for kind in ("source", "output")))

    def _social_reader_binding_matches(self, receipt: Dict, snapshot, *, record_valid: bool = False) -> bool:
        if "reader_binding_version" not in receipt and "reader_binding" not in receipt:
            return snapshot.context_hash == receipt["reader_hash"]
        if (receipt.get("reader_binding_version") != SOCIAL_CONTEXT_BINDING_VERSION
                or not isinstance(receipt.get("reader_binding"), str) or not record_valid):
            return False
        required = self._social_binding_media_required(receipt, record_valid=record_valid)
        return receipt["reader_binding"] == social_context_binding(snapshot, media_required=required)

    @staticmethod
    def _receipt_hash(value) -> str:
        return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                         separators=(",", ":")).encode()).hexdigest()

    def _reply_history(self, store: SocialStorage, account: str, exclude: str = "", *,
                       conn: sqlite3.Connection | None = None) -> tuple[str, ...]:
        """Read newest delivered/unknown and current-generation pending replies, not oldest actions."""
        groups = []
        with store._scope(conn) as db:
            for states in (("posted", "submitting", "unconfirmed"), ("approved", "draft")):
                marks = ",".join("?" for _ in states)
                eligible = ("" if states[0] == "posted" else
                            " AND CASE WHEN json_valid(receipt) THEN json_extract(receipt,'$.reply_style.version') END=?")
                args = (account, exclude, *states) + (() if states[0] == "posted" else (conversation.REPLY_STYLE_VERSION,))
                rows = db.execute("SELECT text,COALESCE(submitted_at,posted_at,created_at),action_key "
                    "FROM growth_public_actions WHERE account=? AND action_key<>? "
                    "AND lane IN ('acquisition','opener','followup') AND state IN (" + marks + ")" + eligible +
                    " ORDER BY COALESCE(submitted_at,posted_at,created_at) DESC,action_key DESC LIMIT 30", args).fetchall()
                groups.append(rows)
        # Reserve space for both actual sends and this generation's sibling drafts.
        selected = groups[0][:15] + groups[1][:15]
        selected += (groups[0][15:] + groups[1][15:])[:30 - len(selected)]
        selected.sort(key=lambda row: (row[1], row[2]), reverse=True)
        texts, size = [], 0
        for text, _when, _key in selected:
            if not isinstance(text, str) or not text.strip() or len(text) > 500:
                raise ValueError("reply_history_invalid")
            if text in texts:
                continue
            if size + len(text) > 12000:
                break
            texts.append(text)
            size += len(text)
        return tuple(texts)

    @staticmethod
    def _publishable_social_actions(store: SocialStorage, account: str) -> list[dict]:
        # Filter generation BEFORE LIMIT; legacy approvals remain unchanged, not a permanent head-of-line block.
        with store._scope() as db:
            keys = db.execute("SELECT action_key FROM growth_public_actions WHERE account=? AND state='approved' "
                "AND (lane NOT IN ('opener','followup') OR "
                "CASE WHEN json_valid(receipt) THEN json_extract(receipt,'$.reply_style.version') END=?) "
                "ORDER BY created_at,action_key LIMIT 20", (account, conversation.REPLY_STYLE_VERSION)).fetchall()
            return [store.get_action(row[0], conn=db) for row in keys]

    def _editorial_history(self, store: SocialStorage, account: str, exclude: str = "") -> tuple[str, ...]:
        actions = store.list_actions(account, states=("posted", "approved", "draft"), limit=100)
        texts = [a["text"] for a in actions if a["lane"] == "original" and a["action_key"] != exclude]
        texts.extend(row["text"] for row in self.runner.storage.list_own_posts(limit=100)
                     if (row.get("account") or DEFAULT_ACCOUNT) == account and row["status"] == "posted")
        return tuple(texts[-100:])

    def _log_social_gate_hold(self, stage: str, *, action: Dict, role=None, snapshot=None,
                              reason: str = "receipt_invalid") -> None:
        """Diagnostic only: fixed codes and bounded ages, never content or identifiers."""
        try:
            if stage not in {"autoapprove", "publish_receipt", "publish_preflight"}:
                stage = "unknown_stage"
            if reason not in {"receipt_invalid", "preflight_invalid", "activation_invalid", "bridge_invalid",
                              "feature_disabled", "role_denied", "quiet_hours", "approval_not_saved"}:
                reason = "unclassified_hold"
            age_ms = -1
            if snapshot is not None and snapshot.observed_at is not None:
                age_ms = max(-1, min(604800000, int((self.now() - snapshot.observed_at).total_seconds() * 1000)))
            if reason == "receipt_invalid" and action.get("receipt", {}).get("kind") in {"conversation", "acquisition"}:
                if snapshot is None:
                    reason = "snapshot_missing"
                elif snapshot.status != "complete":
                    reader_codes = {"context_budget_payloads", "context_budget_nodes", "context_budget_depth",
                                    "context_budget_posts", "context_budget_fanout", "context_budget_screen_chars",
                                    "context_screen_encoding", "context_text_budget_exceeded",
                                    "media_metadata_unavailable", "media_changed_during_read", "target_unavailable",
                                    "focus_unavailable", "parent_unavailable", "parent_ambiguous", "parent_cycle",
                                    "root_unavailable", "root_kind_unknown", "root_or_branch_mismatch",
                                    "root_relation_mismatch", "turn_order_ambiguous", "parent_author_mismatch",
                                    "turn_time_conflict", "conflicting_post_identity", "conflicting_post_kind",
                                    "conflicting_native_identity", "target_identity_mismatch"}
                    reason = "reader_" + (snapshot.reason if snapshot.reason in reader_codes else "unclassified_hold")
                else:
                    hold = self._social_context_hold_reason(snapshot, action["account"])
                    context_codes = {"context_truncated", "context_post_missing", "context_observation_missing",
                                     "context_observation_stale", "profile_identity_mismatch", "root_timestamp_missing",
                                     "root_outside_window", "turn_timestamp_missing", "turn_outside_window",
                                     "turn_text_too_long", "self_reply_target"}
                    if hold is not None:
                        reason = hold if hold in context_codes else "unclassified_context_hold"
                    elif role is not None:
                        material = self._social_context(snapshot, action["account"], role)
                        receipt = action["receipt"]
                        if material and material[0] != receipt["root"]:
                            reason = "root_text_changed"
                        elif material and self._receipt_hash(material[1]) != self._receipt_hash(receipt["context"]):
                            reason = "context_material_changed"
                        elif not self._social_reader_binding_matches(receipt, snapshot, record_valid=(
                                receipt.get("kind") == "conversation" and conversation.revalidate_draft(
                                    receipt["conversation_draft"], receipt["root"], text=action["text"], **receipt["context"]))):
                            reason = "reader_snapshot_changed"
            logger.info("Threads social gate held (stage=%s reason=%s snapshot_age_ms=%d)", stage, reason, age_ms)
        except Exception:
            # A failed diagnostic must never alter approval, publication or holds.
            pass

    def _social_receipt_valid(self, action: Dict, role: AccountRole, snapshot=None) -> bool:
        receipt = action.get("receipt") or {}
        kind = receipt.get("kind")
        try:
            if action["account"] != SOCIAL_ACCOUNT or not SocialStorage._matches(action, action["bindings"]):
                return False
            if kind in {"conversation", "acquisition"}:
                context = dict(receipt["context"])
                if (action["root_thread"] != context["root_thread"]
                        or action["parent_thread"] != context["parent_thread"]
                        or action["account"] != context["account"]
                        or sorted(role.bots) != sorted(context["allowed_bots"])):
                    return False
                target = _reply_permalink(receipt["target_url"])
                if not target or target[1] != action["parent_thread"]:
                    return False
                if snapshot is not None:
                    material = self._social_context(snapshot, action["account"], role)
                    if (not material or material[0] != receipt["root"]
                            or self._receipt_hash(material[1]) != self._receipt_hash(context)):
                        return False
                else:
                    return False
                context["allowed_bots"] = tuple(role.bots)
                context["turns"] = tuple(context.get("turns", ()))
                context["turn_speakers"] = tuple(context.get("turn_speakers", ()))
                if kind == "conversation":
                    record = receipt["conversation_draft"]
                    record_valid = (action["lane"] in {"opener", "followup"}
                                    and action["target_bot"] == record["target_bot"]
                                    and all(action[key] == record[key] for key in ("account", "root_thread", "parent_thread"))
                                    and action["bindings"] == {key: record[key] for key in social_storage.BINDING_KEYS}
                                    and conversation.revalidate_draft(record, receipt["root"], text=action["text"], **context))
                    return bool(record_valid and conversation.reply_style_valid(
                        receipt.get("reply_style"), record, receipt["root"], **context)
                        and self._social_reader_binding_matches(receipt, snapshot, record_valid=True))
                if snapshot.context_hash != receipt["reader_hash"]:
                    return False
                native = self.runner.storage.get_post_by_id(receipt["native_id"])
                if (not native or native["status"] != "approved" or action["lane"] != "acquisition"
                        or action["native_ref"] != f"growth_posts:{native['id']}"
                        or action["target_bot"] != native["target_bot"]
                        or native["thread_id"] != action["parent_thread"]
                        or native["content"] != receipt["root"]
                        or native["ai_analysis"] != receipt["native_analysis"]
                        or (native.get("actual_reply") or native["suggested_reply"]) != action["text"]
                        or not self._queue_copy_allowed(native, action["account"])):
                    return False
                voice = load_voice()
                policy = receipt["policy"]
                kwargs = receipt["policy_kwargs"]
                return (action["bindings"]["voice_sha256"] == voice.source_sha256
                        and action["bindings"]["context_sha256"] == conversation.context_fingerprint(receipt["root"], **context)
                        and action["bindings"]["policy_sha256"] == self._receipt_hash(policy)
                        and receipt["catalog_hash"] == self._receipt_hash(conversation._catalog(list(role.bots)))
                        and all((value := social_policy.restore_policy(policy[key], receipt["root"],
                                  draft=action["text"] if key == "output" else "", **kwargs)) is not None and value.allowed
                                for key in ("source", "output")))
            if kind == "review_compare":
                from cashback.product_review import same_post
                return (action["lane"] == "original" and action["target_bot"] is None
                        and action["parent_thread"] is None and same_post(action["text"], receipt)
                        and action["bindings"]["draft_sha256"] == social_storage.text_sha256(action["text"]))
            if kind == "editorial":
                if action["lane"] != "original" or action["target_bot"] is not None or action["parent_thread"] is not None:
                    return False
                record = dict(receipt["editorial_draft"])
                record["source_ids"] = tuple(record.get("source_ids", ()))
                draft = editorial.EditorialDraft(**record)
                if draft.text != action["text"] or draft.account != action["account"]:
                    return False
                return draft.bindings == action["bindings"] and editorial.revalidate_editorial(draft, allowed_bots=tuple(role.bots))
        except (KeyError, TypeError, ValueError, AttributeError, VoiceLoadError, OSError):
            return False
        return False

    def _visible_social_context(self, browser, action: Dict):
        receipt = action["receipt"]
        return screened_thread_context(
            [*browser._payloads, *browser._embedded_payloads(wide=True, strict=True)],
            receipt["target_url"], own_handle=ACCOUNTS[action["account"]].handle,
            focus_thread_id=action["parent_thread"], expected_root_id=action["root_thread"], max_turns=6,
        )

"""Bình luận và trả lời của tài khoản xã hội: soạn, duyệt, đăng."""

from __future__ import annotations

import random
import sqlite3
from datetime import timedelta
from functools import partial
from typing import Callable, Dict, List, Optional

from toolsauto.features.threads.adapter import ThreadsSessionInvalidError
from toolsauto.features.threads.growth import (
    comment_topic,
    contextual,
    conversation,
    editorial,
    social_policy,
    social_storage,
)
from toolsauto.features.threads.growth.acquisition import qualify_opportunity
from toolsauto.features.threads.growth.browser import (
    SOCIAL_CONTEXT_BINDING_VERSION,
    ReplyUnavailableError,
    social_context_binding,
)
from toolsauto.features.threads.growth.config import (
    ACCOUNTS,
    DEFAULT_ACCOUNT,
    SOCIAL_ACCOUNT,
    AccountRole,
    WorkerConfig,
    load_account_roles,
    load_worker_config,
    pilot_active,
)
from toolsauto.features.threads.growth.cycle.common import (
    FOLLOWUP_EVERY,
    FOLLOWUP_PAGES,
    FOLLOWUP_RECHECK,
    MAX_TOPIC_CHECKS,
    CycleReport,
    _browser_matches_account,
    _comment_style,
    _confirm_after_send,
    _parse_ts,
    _reply_permalink,
    _run_async,
    _social_reason_code,
    browser_dead,
    in_quiet_hours,
    logger,
    poke_watchdog,
)
from toolsauto.features.threads.growth.evaluator import link_for
from toolsauto.features.threads.growth.public_actions import PublicActionPublisher, PublicationGate
from toolsauto.features.threads.growth.scanner import ScannedPost
from toolsauto.features.threads.growth.search_strategy import plan_social_sources
from toolsauto.features.threads.growth.social_storage import SocialStorage
from toolsauto.features.threads.growth.voice import VoiceLoadError, load_voice


class Social:
    def publish_social_actions(self, profile_path: str, cfg: WorkerConfig, report: CycleReport,
                               account: str, role: AccountRole) -> None:
        if (account != SOCIAL_ACCOUNT or not cfg.enabled or not role.enabled
                or in_quiet_hours(self.now(), cfg.quiet_hours) or self._public_send_held(account, report)):
            return
        store = SocialStorage(self.runner.storage.db_path)
        try:
            actions = self._publishable_social_actions(store, account)
            if not actions:
                return
            with self.browser_factory(profile_path) as browser:
                if (browser.own_handle() or "").lower().lstrip("@") != ACCOUNTS[account].handle.lower():
                    report.errors.append("Threads profile identity mismatch")
                    return
                publisher = PublicActionPublisher(store, now=self.now)
                for index, action in enumerate(actions):
                    lane = action["lane"]
                    if lane not in {"acquisition", "opener", "followup", "original"}:
                        report.social_held += 1
                        continue
                    publication_style = None
                    if lane in {"opener", "followup"}:
                        receipt = action["receipt"]
                        history = self._reply_history(store, account, action["action_key"])
                        publication_style = receipt.get("reply_style")
                        if not conversation.reply_style_valid(publication_style, receipt["conversation_draft"],
                                receipt["root"], recent_replies=history, **receipt["context"]):
                            publication_style, style_error = _run_async(conversation.assess_reply_style(
                                receipt["conversation_draft"], receipt["root"], recent_replies=history, **receipt["context"]))
                            if publication_style is None:
                                self._hold_social_candidate(report, style_error or "reply_style_held")
                                continue
                    if lane != "original":
                        snapshot = self._read_social_context(browser, action["receipt"].get("target_url", ""), action["root_thread"])
                        if snapshot is None or not self._social_receipt_valid(action, role, snapshot):
                            report.social_held += 1
                            self._log_social_gate_hold("publish_receipt", action=action, role=role, snapshot=snapshot)
                            continue
                    elif not self._social_receipt_valid(action, role):
                        report.social_held += 1
                        self._log_social_gate_hold("publish_receipt", action=action, role=role)
                        continue

                    def preflight(current: Dict) -> PublicationGate:
                        current_cfg = load_worker_config()
                        current_role = load_account_roles().get(account)
                        quiet = in_quiet_hours(self.now(), current_cfg.quiet_hours)
                        enabled = bool(current_cfg.enabled)
                        allowed = bool(current_role and current_role.enabled)
                        if current["lane"] == "original":
                            enabled = enabled and current_cfg.own_posts_enabled and current_cfg.editorial_enabled and pilot_active(current_cfg, self.now())
                            allowed = allowed and bool(current_role and current_role.own_posts)
                            fresh = None
                        else:
                            fresh = self._visible_social_context(browser, current)
                            if current["lane"] != "acquisition":
                                enabled = enabled and current_cfg.social_enabled and pilot_active(current_cfg, self.now())
                                # Zero disables this lane; positive values no longer impose a subcap.
                                if current["lane"] == "opener":
                                    enabled = enabled and current_cfg.social_openers_per_day > 0
                                elif current["lane"] == "followup":
                                    enabled = enabled and current_cfg.followup_enabled
                        if current.get("target_bot") is not None:
                            allowed = allowed and bool(current_role and current_role.serves(current["target_bot"]))
                            memory = store.load_conversation(account, current["root_thread"], now=self.now()) if current["root_thread"] else None
                            allowed = allowed and not (memory and memory["bridge_state"] == "refused")
                        receipt_valid = bool(current_role and self._social_receipt_valid(current, current_role, fresh))
                        valid = receipt_valid
                        if current["lane"] in {"opener", "followup"}:
                            receipt = current["receipt"]
                            valid = valid and conversation.reply_style_valid(publication_style,
                                receipt["conversation_draft"], receipt["root"],
                                recent_replies=self._reply_history(store, account, current["action_key"]), **receipt["context"])
                        usage = store.budget(account, self.now())
                        if current["lane"] == "original":
                            valid = valid and usage["original_vn_day"] < current_cfg.social_originals_per_day
                            valid = valid and not editorial.near_duplicate(current["text"], self._editorial_history(store, account, current["action_key"]))
                        else:
                            quota = self.runner.posting_quota(self.now(), account=account,
                                max_per_day=current_role.max_per_day if current_role else 0,
                                max_per_hour=current_role.max_per_hour if current_role else 0)
                            valid = valid and quota.allowed
                            if current["lane"] == "followup":
                                valid = valid and usage["followup_24h"] < current_cfg.social_continuations_per_day
                        gate = PublicationGate(allowed=bool(enabled and allowed and not quiet and valid),
                            bindings=current["bindings"], identity_account=account, role_allowed=allowed,
                            enabled=enabled, quiet=quiet, reason="social_preflight")
                        if not gate.allowed:
                            reason = ("feature_disabled" if not enabled else "role_denied" if not allowed else
                                      "quiet_hours" if quiet else "receipt_invalid" if not receipt_valid else "preflight_invalid")
                            self._log_social_gate_hold("publish_preflight", action=current, role=current_role,
                                                       snapshot=fresh, reason=reason)
                        return gate

                    gate = preflight(action)
                    if not gate.allowed:
                        report.social_held += 1
                        continue
                    result = publisher.publish(action["action_key"], browser, account=account,
                        bindings=action["bindings"], identity_account=account, role_allowed=gate.role_allowed,
                        enabled=gate.enabled, quiet=gate.quiet, min_spacing_seconds=self.runner.limits.min_delay_sec,
                        target_url=action["receipt"].get("target_url"), preflight=preflight)
                    if result.reason == "ThreadsSessionInvalidError":
                        raise ThreadsSessionInvalidError("Threads social publication session invalid")
                    if result.status == "posted":
                        report.social_posted += 1
                        if lane == "original":
                            report.own_posts.append(dict(kind="editorial", url=result.url, text=action["text"], account=account))
                        elif lane == "acquisition":
                            report.posted += 1
                            report.posted_items.append(dict(id=action["receipt"]["native_id"], bot=action["target_bot"],
                                variant=action["receipt"]["variant"], account=account, author=action["receipt"]["author"],
                                post_url=action["receipt"]["target_url"], reply_url=result.url, text=action["text"]))
                        else:
                            report.followups.append(dict(url=result.url, text=action["text"], account=account,
                                bot=action["target_bot"], author=action["receipt"].get("author", ""),
                                comment=action["receipt"]["context"].get("incoming") or action["receipt"]["root"]))
                    else:
                        report.social_held += 1
                        report.quota_note = f"@{ACCOUNTS[account].handle}: {result.reason}"
                        if result.status == "unconfirmed" or result.reason in {"unsettled", "result_persist_failed"}:
                            break
                    if index < len(actions) - 1 and result.status == "posted":
                        self.sleep(self.runner.next_delay_sec())
        except ThreadsSessionInvalidError:
            raise
        except (OSError, sqlite3.Error, ValueError, TypeError, AttributeError, KeyError) as exc:
            report.social_held += 1
            report.errors.append("social publisher held: " + type(exc).__name__)

    def _approve_generated_social_action(self, store: SocialStorage, action: Dict, *,
                                         snapshot=None, conn: sqlite3.Connection) -> bool:
        """Approve only a newly inserted action under the owner's active pilot."""
        cfg = load_worker_config()
        role = load_account_roles().get(action["account"])
        now = self.now()
        lane = action["lane"]
        if (action["account"] != SOCIAL_ACCOUNT or action["state"] != "draft" or not cfg.enabled
                or role is None or not role.enabled or not pilot_active(cfg, now)
                or in_quiet_hours(now, cfg.quiet_hours)
                or store.unsettled(action["account"], now=now, conn=conn)):
            return False
        if lane == "original":
            if (not cfg.editorial_enabled or not cfg.own_posts_enabled or not role.own_posts
                    or cfg.social_originals_per_day <= 0):
                return False
        elif lane in {"opener", "followup"}:
            if (not cfg.social_enabled or lane == "opener" and cfg.social_openers_per_day <= 0
                    or lane == "followup" and (not cfg.followup_enabled or cfg.social_continuations_per_day <= 0)):
                return False
        else:
            return False
        target = action.get("target_bot")
        if target is not None:
            memory = store.load_conversation(action["account"], action["root_thread"], now=now, conn=conn)
            if not role.serves(target) or memory and memory["bridge_state"] == "refused":
                return False
        if not self._social_receipt_valid(action, role, snapshot):
            self._log_social_gate_hold("autoapprove", action=action, role=role, snapshot=snapshot)
            return False
        return store.approve_action(action["action_key"], bindings=action["bindings"], now=now, conn=conn)

    def _save_social_draft(self, store: SocialStorage, snapshot, account: str, role: AccountRole,
                           lane: str, report: CycleReport, *, refresh_context: Optional[Callable] = None) -> bool:
        material = self._social_context(snapshot, account, role)
        if material is None:
            reason = self._social_context_hold_reason(snapshot, account) or "context_unavailable"
            self._hold_social_candidate(report, "social_context_" + reason)
            return False
        root, context = material
        key = f"{lane}:{account}:{snapshot.target.thread_id}"
        if store.get_action(key) is not None:
            return False
        memory = store.load_conversation(account, snapshot.root.thread_id, now=self.now())
        refused = bool(memory and memory["bridge_state"] == "refused")
        history = self._reply_history(store, account, key)
        draft, error = _run_async(conversation.plan_conversation(root, recent_replies=history, **context))
        public_turns = [dict(thread_id=post.thread_id, parent_thread=post.parent_thread_id,
            speaker=speaker, author=post.author, text=post.content, created_at=post.created_at.isoformat())
            for post, speaker in [(snapshot.root, "self" if snapshot.root.author.lower() == ACCOUNTS[account].handle.lower() else "root_author"),
                                  *[(turn.post, turn.speaker_role) for turn in snapshot.turns]]
            if post.created_at is not None]
        store.save_conversation(account, snapshot.root.thread_id, public_turns,
            stage=draft.decision if draft else "hold", bridge_state="refused" if refused or draft and draft.marketing_refused else "",
            now=self.now())
        if not draft or not draft.sendable or refused and draft.target_bot is not None:
            if not draft:
                decision = "no_draft"
            elif not draft.source_policy.allowed:
                decision = "source_" + _social_reason_code(draft.source_policy.status)
            elif draft.output_policy is not None and not draft.output_policy.allowed:
                decision = "output_" + _social_reason_code(draft.output_policy.status)
            elif draft.decision in {"hold", "skip"}:
                decision = draft.decision
            else:
                decision = "not_sendable"
            self._hold_social_candidate(report, "planner_" + decision)
            if error:
                logger.info("Threads social planner diagnostic (%s)", _social_reason_code(error))
            return False
        style, style_error = _run_async(conversation.assess_reply_style(draft, root, recent_replies=history, **context))
        if style is None:
            self._hold_social_candidate(report, style_error or "reply_style_held")
            return False
        receipt = dict(kind="conversation", root=root, context=context, author=snapshot.target.author,
                       reader_hash=snapshot.context_hash, target_url=snapshot.target.post_url,
                       conversation_draft=draft.to_dict(), reply_style=style)
        record_valid = conversation.revalidate_draft(receipt["conversation_draft"], root, text=draft.text, **context)
        receipt["reader_binding_version"] = SOCIAL_CONTEXT_BINDING_VERSION
        receipt["reader_binding"] = social_context_binding(snapshot,
            media_required=self._social_binding_media_required(receipt, record_valid=record_valid))
        # Keep the AI's original semantic binding; a new read only supplies current
        # observation evidence and must match that binding before any approval.
        approval_snapshot = refresh_context() if refresh_context is not None else snapshot
        with store.transaction() as conn:
            # Never promote a preexisting backlog entry, including a concurrent insert.
            if store.get_action(key, conn=conn) is not None:
                return False
            if not conversation.reply_style_valid(style, draft, root,
                    recent_replies=self._reply_history(store, account, key, conn=conn), **context):
                self._hold_social_candidate(report, "reply_history_changed")
                return False
            action = store.create_action(key, account=account, lane=lane, text=draft.text,
                bindings={name: getattr(draft, name) for name in social_storage.BINDING_KEYS},
                root_thread=snapshot.root.thread_id, parent_thread=snapshot.target.thread_id,
                target_bot=draft.target_bot, receipt=receipt, now=self.now(), conn=conn)
            self._approve_generated_social_action(store, action, snapshot=approval_snapshot, conn=conn)
        report.social_drafts += 1
        return True

    def _screen_comment_topics(self, posts: List[Dict]) -> List[Dict]:
        """Bỏ bài nhạy cảm trước khi mở trình duyệt. Comment soạn trước khi có bộ lọc thì soát ở đây (PLAN-272)."""
        allowed: List[Dict] = []
        checks = 0
        for post in posts:
            if comment_topic.PASSED in (post.get("ai_analysis") or ""):
                allowed.append(post)
                continue
            if checks >= MAX_TOPIC_CHECKS:
                continue
            checks += 1
            poke_watchdog()
            topic = _run_async(comment_topic.blocked_topic(post.get("content") or ""))
            if topic:
                self.runner.reject(post["id"], comment_topic.reject_reason(topic))
                logger.info("Threads: bỏ comment #%s — %s.", post["id"], comment_topic.reject_reason(topic))
            elif topic == "":
                allowed.append(post)
        return allowed

    def _post_comment_replies(self, profile_path: str, cfg: WorkerConfig, report: CycleReport,
                              account: str, role: AccountRole) -> None:
        """Comment AI và câu xin phép quảng cáo đăng thẳng. Không chờ lần chấm chính sách thứ hai."""
        if in_quiet_hours(self.now(), cfg.quiet_hours):
            return
        saved_offset = self.queue_offsets.get(account, 0)
        self.queue_offsets[account] = 0
        posts = self._eligible_queue(account, role, report, kind="comment")
        self.queue_offsets[account] = saved_offset
        if not posts:
            return
        storage = self.runner.storage
        if storage.unsettled_replies(account, now=self.now()):
            report.quota_note = f"@{ACCOUNTS[account].handle}: chờ xác minh lần gửi trước"
            return
        quota = self.runner.posting_quota(
            self.now(), account=account, max_per_day=role.max_per_day, max_per_hour=role.max_per_hour,
        )
        if not quota.allowed:
            report.quota_note = f"@{ACCOUNTS[account].handle}: {quota.reason}"
            return
        posts = self._screen_comment_topics(posts)
        if not posts:
            return
        done_authors: set[str] = set()
        with self.browser_factory(profile_path) as browser:
            if not _browser_matches_account(browser, account):
                report.errors.append("Threads profile identity mismatch")
                return
            for post in posts:
                quota = self.runner.posting_quota(
                    self.now(), account=account, max_per_day=role.max_per_day, max_per_hour=role.max_per_hour,
                )
                if not quota.allowed:
                    report.quota_note = f"@{ACCOUNTS[account].handle}: {quota.reason}"
                    break
                post = storage.get_post_by_id(post["id"])
                if not post or post["status"] != "approved" or not _comment_style(post.get("ai_analysis") or ""):
                    continue
                if not self._queue_copy_allowed(post, account):
                    self.runner.reject(post["id"], "comment không đạt")
                    continue
                created = _parse_ts(post.get("post_created_at") or post.get("created_at"))
                if created and created < self.now() - timedelta(hours=cfg.max_post_age_hours):
                    self.runner.reject(post["id"], "bài đã cũ — quá thời gian tối đa trước khi tới lượt đăng")
                    continue
                author = (post.get("author") or "").lower()
                if author in done_authors or (cfg.author_cooldown_days and storage.posted_to_author_since(
                    post["author"], self.now() - timedelta(days=cfg.author_cooldown_days)
                )):
                    self.runner.reject(post["id"], "trùng tác giả — đã reply người này trong thời gian chờ")
                    continue
                text = post.get("actual_reply") or post.get("suggested_reply") or ""
                def before_submit(post_id: int = post["id"], body: str = text) -> None:
                    if not storage.begin_submission(post_id, body, account, now=self.now()):
                        raise RuntimeError("không lưu được trạng thái trước khi gửi — giữ hàng chờ")

                try:
                    proof: Dict = {}
                    browser.reply(post["post_url"], text, before_submit=before_submit, proof=proof)
                    url = _confirm_after_send(browser, post, account, text, proof)
                    if not url:
                        storage.finish_submission(
                            post["id"], account, "unconfirmed",
                            error_message="chưa đủ bằng chứng reply đã đăng — không tự gửi lại",
                        )
                        report.quota_note = f"@{ACCOUNTS[account].handle}: chờ xác minh lần gửi trước"
                        logger.warning("Threads: lượt gửi #%s chờ xác minh; tạm giữ hàng trả lời mới.", post["id"])
                        break
                    if not storage.finish_submission(post["id"], account, "posted", reply_url=url):
                        report.errors.append("trạng thái lượt gửi đã thay đổi; dừng để đối chiếu")
                        break
                except ThreadsSessionInvalidError:
                    raise
                except ReplyUnavailableError:
                    self._no_reply_box(post, account, report)
                    continue
                except Exception as exc:
                    if storage.unsettled_replies(account, now=self.now()):
                        report.quota_note = f"@{ACCOUNTS[account].handle}: chờ xác minh lần gửi trước"
                        logger.warning("growth: reply #%s chưa rõ kết quả: %s", post["id"], exc)
                        break
                    logger.warning("growth: chưa gửi comment #%s: %s", post["id"], exc)
                    if browser_dead(exc):
                        break
                    continue
                done_authors.add(author)
                self.last_sent[account] = self.now()
                report.posted += 1
                report.count_keyword(post.get("keyword"), "posted", post["thread_id"])
                report.posted_items.append({
                    "id": post["id"], "bot": post["target_bot"], "variant": post["variant"], "account": account,
                    "author": post["author"], "post_url": post["post_url"], "reply_url": url, "text": text,
                })
                logger.info("Threads: đã reply #%s bằng comment.", post["id"])
                self.sleep(random.uniform(20, 50))

    def _prepare_acquisition_actions(self, profile_path: str, cfg: WorkerConfig, report: CycleReport,
                                     account: str, role: AccountRole) -> None:
        if not cfg.enabled or in_quiet_hours(self.now(), cfg.quiet_hours):
            return
        store = SocialStorage(self.runner.storage.db_path)
        try:
            for post in self._eligible_queue(account, role, report):
                if _comment_style(post.get("ai_analysis") or ""):
                    continue
                key = f"acquisition:{account}:{post['id']}"
                if store.get_action(key) is not None:
                    continue
                if not self.runner.posting_quota(self.now(), account=account,
                        max_per_day=role.max_per_day, max_per_hour=role.max_per_hour).allowed:
                    break
                if cfg.author_cooldown_days and self.runner.storage.posted_to_author_since(
                        post["author"], self.now() - timedelta(days=cfg.author_cooldown_days)):
                    continue
                with self.browser_factory(profile_path) as browser:
                    if (browser.own_handle() or "").lower().lstrip("@") != ACCOUNTS[account].handle.lower():
                        report.errors.append("Threads profile identity mismatch")
                        return
                    snapshot = self._read_social_context(browser, post["post_url"], post["thread_id"])
                material = self._social_context(snapshot, account, role) if snapshot is not None else None
                if (not material or material[0] != post["content"] or snapshot.target.thread_id != snapshot.root.thread_id
                        or snapshot.root.created_at < self.now() - timedelta(hours=cfg.max_post_age_hours)):
                    report.hold_reply(post["id"])
                    continue
                root, context = material
                text = post.get("actual_reply") or post["suggested_reply"]
                decision = contextual.decision_from_post(post)
                old_lane = decision.lane if decision else qualify_opportunity(post["content"], post["target_bot"]).lane
                if old_lane not in ("help_first", "engagement") and "no_link" not in (post.get("ai_analysis") or ""):
                    text = link_for(text, post["target_bot"], post["variant"], account)
                if not self._queue_copy_allowed({**post, "actual_reply": text}, account):
                    continue
                catalog = conversation._catalog(list(role.bots))
                kwargs = conversation._policy_kwargs(context, catalog)
                kwargs.pop("draft")
                source, error = _run_async(social_policy.assess_policy(root, **kwargs))
                output, error = _run_async(social_policy.assess_policy(root, draft=text, **kwargs)) if source and source.allowed else (None, error)
                if not output or not output.allowed:
                    report.hold_reply(post["id"])
                    continue
                policy = dict(source=source.to_dict(), output=output.to_dict())
                bindings = dict(context_sha256=conversation.context_fingerprint(root, **context),
                    voice_sha256=load_voice().source_sha256, policy_sha256=self._receipt_hash(policy),
                    draft_sha256=social_storage.text_sha256(text))
                receipt = dict(kind="acquisition", root=root, context=context, policy=policy, policy_kwargs=kwargs,
                    catalog_hash=self._receipt_hash(catalog), native_id=post["id"], native_analysis=post["ai_analysis"],
                    target_url=post["post_url"], reader_hash=snapshot.context_hash, author=post["author"], variant=post["variant"])
                with store.transaction() as conn:
                    changed = conn.execute("UPDATE growth_posts SET actual_reply=?,account=? WHERE id=? AND status='approved' AND content=? AND COALESCE(actual_reply,suggested_reply)=?",
                        (text, account, post["id"], root, post.get("actual_reply") or post["suggested_reply"])).rowcount
                    if changed != 1:
                        raise ValueError("native acquisition draft changed")
                    store.create_action(key, account=account, lane="acquisition", text=text, bindings=bindings,
                        root_thread=post["thread_id"], parent_thread=post["thread_id"], target_bot=post["target_bot"],
                        native_ref=f"growth_posts:{post['id']}", receipt=receipt, now=self.now(), conn=conn)
                    # Retain the existing approved buyer/help authorization after fresh
                    # policy, voice, source, exact-copy and native-row checks.
                    if not store.approve_action(key, bindings=bindings, now=self.now(), conn=conn):
                        raise ValueError("canonical acquisition approval conflict")
                self.sleep(random.uniform(1, 3))
        except ThreadsSessionInvalidError:
            raise
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, VoiceLoadError) as exc:
            report.errors.append("canonical acquisition held: " + type(exc).__name__)

    def _draft_social_followups(self, profile_path: str, cfg: WorkerConfig, report: CycleReport,
                                account: str, role: AccountRole) -> None:
        now = self.now()
        if (not cfg.enabled or not role.enabled or not cfg.followup_enabled or not cfg.social_enabled
                or in_quiet_hours(now, cfg.quiet_hours) or not pilot_active(cfg, now)
                or report.social_drafts >= cfg.social_max_drafts_per_scan
                or account in self.last_followup and now - self.last_followup[account] < FOLLOWUP_EVERY):
            return
        self.last_followup[account] = now
        store = SocialStorage(self.runner.storage.db_path)
        try:
            canonical = store.list_actions(account, states=("posted",), limit=100)
            urls = [a["proof_url"] for a in canonical if a.get("proof_url")]
            urls.extend(row["post_url"] for row in self.runner.storage.list_own_posts(limit=50)
                        if row["status"] == "posted" and (row.get("account") or DEFAULT_ACCOUNT) == account and row.get("post_url"))
            urls.extend(row["reply_url"] for row in self.runner.storage.followup_targets(
                now - timedelta(days=7), now - FOLLOWUP_RECHECK, FOLLOWUP_PAGES, account=account))
            # Rotate one shared bounded page so legacy targets cannot starve own posts.
            urls = list(dict.fromkeys(urls))
            rotation_key = "social_followup:" + account
            offset = self.queue_offsets.get(rotation_key, 0) % max(1, len(urls))
            selected = (urls[offset:] + urls[:offset])[:FOLLOWUP_PAGES]
            self.queue_offsets[rotation_key] = (offset + len(selected)) % max(1, len(urls))
            for url in selected:
                if report.social_drafts >= cfg.social_max_drafts_per_scan:
                    break
                report.followup_checks += 1
                with self.browser_factory(profile_path) as browser:
                    if (browser.own_handle() or "").lower().lstrip("@") != ACCOUNTS[account].handle.lower():
                        report.errors.append("Threads profile identity mismatch")
                        return
                    incoming = browser.replies_to_me(url)
                parent = _reply_permalink(url)
                for comment in incoming[:6]:
                    if (report.social_drafts >= cfg.social_max_drafts_per_scan or not parent
                            or store.get_action(f"followup:{account}:{comment.thread_id}") is not None):
                        continue
                    with self.browser_factory(profile_path) as browser:
                        snapshot = self._read_social_context(browser, comment.post_url)
                    if (snapshot is None or snapshot.status != "complete" or snapshot.parent is None
                            or snapshot.parent.thread_id != parent[1]
                            or snapshot.parent.author.lower() != ACCOUNTS[account].handle.lower()
                            or snapshot.target.author.lower() != comment.author.lower()
                            or snapshot.target.content != comment.content):
                        report.social_held += 1
                        continue
                    self._save_social_draft(store, snapshot, account, role, "followup", report,
                        refresh_context=partial(self._refresh_social_context, profile_path,
                                                snapshot.target.post_url, snapshot.root.thread_id, account))
                    self.sleep(random.uniform(1, 3))
        except ThreadsSessionInvalidError:
            raise
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, AttributeError) as exc:
            report.social_held += 1
            report.errors.append("social followup held: " + type(exc).__name__)

    def scan_social(self, profile_path: str, cfg: WorkerConfig, report: CycleReport,
                    role: AccountRole, account: str = SOCIAL_ACCOUNT) -> None:
        if (account != SOCIAL_ACCOUNT or not cfg.enabled or not role.enabled or not cfg.social_enabled
                or in_quiet_hours(self.now(), cfg.quiet_hours) or not pilot_active(cfg, self.now())):
            return
        store = SocialStorage(self.runner.storage.db_path)
        limit = min(10, cfg.social_max_candidates_per_scan)
        turn_key = "social:" + account
        turn = self.search_rounds.get(turn_key, 0)
        max_sources = min(4, cfg.social_max_sources_per_scan,
                          cfg.max_searches_per_scan if cfg.max_searches_per_scan > 0 else 4)
        sources = plan_social_sources(turn=turn, max_sources=max_sources)
        self.search_rounds[turn_key] = turn + 1
        candidates: Dict[str, ScannedPost] = {}
        authors = set()
        try:
            # Read readiness only. Never initialize production schema from the worker.
            store.list_actions(account, limit=1)
            for kind, query in sources:
                if len(candidates) >= limit:
                    break
                with self.browser_factory(profile_path) as browser:
                    if (browser.own_handle() or "").lower().lstrip("@") != ACCOUNTS[account].handle.lower():
                        report.errors.append("Threads profile identity mismatch")
                        return
                    rows = (browser.search_recent(query, limit=limit, top=True) if kind == "search"
                            else browser.read_feed(limit=limit, max_scrolls=1))
                for post in rows:
                    report.scanned += 1
                    if (post.thread_id in candidates or post.author.lower() in authors or not self._fresh(post, cfg)
                            or store.get_action(f"opener:{account}:{post.thread_id}") is not None):
                        continue
                    candidates[post.thread_id] = post
                    authors.add(post.author.lower())
                    report.social_candidates += 1
                    if len(candidates) >= limit:
                        break
                self.sleep(random.uniform(4, 9))
            ranked = sorted(candidates.values(), key=lambda post: (post.reach, post.likes, post.replies), reverse=True)
            if ranked:
                logger.info("Threads — @%s: chọn %d bài tương tác cao để reply, độ phủ cao nhất %d.",
                            ACCOUNTS[account].handle, len(ranked), ranked[0].reach)
            for post in ranked:
                if report.social_drafts >= cfg.social_max_drafts_per_scan:
                    break
                with self.browser_factory(profile_path) as browser:
                    snapshot = self._read_social_context(browser, post.post_url, post.thread_id)
                if snapshot is None:
                    self._hold_social_candidate(report, "context_snapshot_missing")
                    continue
                if snapshot.target is None:
                    reason = _social_reason_code(getattr(snapshot, "reason", "target_missing"))
                    self._hold_social_candidate(report, "context_reader_" + reason)
                    continue
                if snapshot.target.content != post.content:
                    self._hold_social_candidate(report, "candidate_text_changed")
                    continue
                self._save_social_draft(store, snapshot, account, role, "opener", report,
                    refresh_context=partial(self._refresh_social_context, profile_path,
                                            snapshot.target.post_url, snapshot.root.thread_id, account))
                self.sleep(random.uniform(1, 3))
        except ThreadsSessionInvalidError:
            raise
        except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, AttributeError) as exc:
            report.social_held += 1
            report.errors.append("social discovery held: " + type(exc).__name__)

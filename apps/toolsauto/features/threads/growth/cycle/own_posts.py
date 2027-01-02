"""Bài tự đăng của tài khoản mình."""

from __future__ import annotations

import asyncio
import sqlite3
from dataclasses import asdict
from datetime import timedelta
from typing import Optional

from toolsauto.features.threads.adapter import ThreadsSessionInvalidError
from toolsauto.features.threads.growth import content, editorial, social_storage
from toolsauto.features.threads.growth.config import (
    SOCIAL_ACCOUNT,
    AccountRole,
    WorkerConfig,
    account_for_profile,
    load_account_roles,
    pilot_active,
    social_post_slots,
)
from toolsauto.features.threads.growth.cycle.common import (
    OWN_POST_RETRY,
    CycleReport,
    _run_async,
    browser_dead,
    in_quiet_hours,
    logger,
    poke_watchdog,
)
from toolsauto.features.threads.growth.public_actions import PublicActionPublisher
from toolsauto.features.threads.growth.social_storage import SocialStorage
from toolsauto.features.threads.growth.storage import OWN_CLICKED, OWN_UNVERIFIED


class OwnPosts:
    def _review_comparison(self, used_pairs: set):
        """Co tat hoac chua co cap shop thi giu bai editorial. Khong de loi review chan bai rieng."""
        try:
            from cashback.product_review import draft_comparison
            return draft_comparison(used_pair_keys=used_pairs, now=self.now())
        except Exception as exc:
            logger.info("Threads review comparison skipped (%s)", type(exc).__name__)
            return None

    def _draft_editorial_actions(self, cfg: WorkerConfig, report: CycleReport,
                                 account: str, role: AccountRole) -> None:
        if (account != SOCIAL_ACCOUNT or not cfg.enabled or not role.enabled or not role.own_posts
                or not cfg.own_posts_enabled or not cfg.editorial_enabled or cfg.social_originals_per_day <= 0
                or in_quiet_hours(self.now(), cfg.quiet_hours) or not pilot_active(cfg, self.now())):
            return
        store = SocialStorage(self.runner.storage.db_path)
        try:
            existing = store.list_actions(account, states=tuple(sorted(social_storage.STATES)), limit=200)
        except (OSError, sqlite3.Error, ValueError):
            report.quota_note = "sổ editorial draft chưa sẵn sàng"
            report.social_held += 1
            return
        occupied = {item.get("slot") for item in existing
                    if item.get("lane") == "original" and item.get("state") != "failed_before_submit"}
        used = {item.get("receipt", {}).get("editorial_draft", {}).get("idea_key")
                for item in existing if item.get("lane") == "original"}
        used_pairs = {item.get("receipt", {}).get("pair_key")
                      for item in existing if item.get("lane") == "original"}
        used_pairs.discard(None)
        now_vn = self.now().astimezone(social_storage.ICT)
        history = self._editorial_history(store, account)
        if store.budget(account, self.now())["original_vn_day"] >= cfg.social_originals_per_day:
            return
        for hhmm in social_post_slots(cfg):
            slot = f"{now_vn.date().isoformat()} {hhmm}"
            if (slot in occupied or report.social_drafts >= cfg.social_max_drafts_per_scan
                    or store.get_action(f"original:{account}:{slot}") is not None):
                continue
            candidate = {"lane": "original", "slot": slot}
            if not PublicActionPublisher._slot_due(candidate, self.now()):
                continue
            comparison = self._review_comparison(used_pairs)
            if comparison is not None:
                draft_text, draft_bindings, receipt = comparison.text, comparison.bindings, comparison.receipt
                marker = comparison.pair_key
            else:
                idea = editorial.pick_idea(slot, used_keys=used, allowed_bots=tuple(role.bots))
                draft, error = _run_async(editorial.generate_editorial(
                    idea, account=account, allowed_bots=tuple(role.bots), history=history,
                ))
                if not draft:
                    report.social_held += 1
                    if error:
                        logger.info("Threads editorial draft held (%s)", error)
                    continue
                draft_text, draft_bindings = draft.text, draft.bindings
                receipt = {"kind": "editorial", "editorial_draft": asdict(draft)}
                marker = idea.key
            action_key = f"original:{account}:{slot}"
            try:
                with store.transaction() as conn:
                    if store.get_action(action_key, conn=conn) is not None:
                        continue
                    action = store.create_action(
                        action_key, account=account, lane="original", text=draft_text,
                        bindings=draft_bindings, slot=slot, receipt=receipt, now=self.now(), conn=conn,
                    )
                    self._approve_generated_social_action(store, action, conn=conn)
                occupied.add(slot)
                used.add(marker)
                if receipt.get("pair_key"):
                    used_pairs.add(receipt["pair_key"])
                history = (*history, draft_text)[-100:]
                report.social_drafts += 1
            except (OSError, sqlite3.Error, TypeError, ValueError) as exc:
                report.social_held += 1
                report.errors.append("editorial draft persist failed: " + type(exc).__name__)
                break

    def post_own(self, profile_path: str, cfg: WorkerConfig, report: CycleReport, account: Optional[str] = None) -> None:
        account = account or account_for_profile(profile_path)
        if self._public_send_held(account, report):
            return
        if self._uses_public_ledger(account, cfg):
            role = self._agent_roles.get(account) or load_account_roles().get(account)
            if role is not None:
                self._draft_editorial_actions(cfg, report, account, role)
            return
        retry = self.own_retry_at.get(account)
        if not cfg.own_posts_enabled or (retry and self.now() < retry):
            return
        slot = self._own_post_slot(cfg, account)
        if not slot:
            return
        storage = self.runner.storage
        draft = asyncio.run(content.write_own_post(self.now(), storage.own_post_refs(self.now() - timedelta(days=3)),
                                                   account=account))
        if draft is None:
            self.own_retry_at[account] = self.now() + OWN_POST_RETRY  # AI lỗi / hết deal mới → thử lại trong khung
            logger.info("growth: bài riêng khung %s chưa viết được — thử lại sau", slot)
            return
        poke_watchdog()
        clicked = False

        def about_to_click() -> None:
            # Ghi trước cú bấm: tiến trình chết ngay sau đó thì khung vẫn bị khoá, không đăng bài thứ hai.
            nonlocal clicked
            storage.save_own_post(slot, draft.kind, draft.ref, draft.text, OWN_CLICKED, account=account)
            clicked = True

        try:
            with self.browser_factory(profile_path) as browser:
                browser.on_submit = about_to_click
                url = browser.create_post(draft.text)
        except ThreadsSessionInvalidError:
            raise
        except Exception as exc:
            if clicked and "publish error" not in str(exc).lower():
                # Đã bấm Đăng mà không xác nhận được: bài có thể đã lên. Khoá khung, không viết bài khác thay.
                storage.save_own_post(slot, draft.kind, draft.ref, draft.text, OWN_UNVERIFIED, error=str(exc),
                                      account=account)
                report.errors.append(f"bài riêng khung {slot}: đã bấm đăng nhưng chưa xác nhận được — không đăng lại")
                logger.warning("growth: bài riêng khung %s chưa xác nhận được sau khi bấm đăng: %s", slot, exc)
                return
            if browser_dead(exc):
                self.own_retry_at[account] = self.now() + OWN_POST_RETRY
                return
            storage.save_own_post(slot, draft.kind, draft.ref, draft.text, "failed", error=str(exc), account=account)
            report.errors.append(f"bài riêng: {exc}")
            logger.warning("growth: đăng bài riêng lỗi: %s", exc)
            return
        storage.save_own_post(slot, draft.kind, draft.ref, draft.text, "posted", post_url=url, account=account)
        report.own_posts.append({"kind": draft.kind, "url": url, "text": draft.text, "account": account})
        logger.info("growth: đã đăng bài riêng (%s) → %s", draft.kind, url)

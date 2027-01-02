"""Trả lời người hỏi lại, tin nhắn riêng, viết lại câu mẫu."""

from __future__ import annotations

import asyncio
import html
from datetime import timedelta
from typing import Dict, List, Optional

from toolsauto.features.threads.adapter import ThreadsSessionInvalidError
from toolsauto.features.threads.growth import content, contextual, director, dm_agent
from toolsauto.features.threads.growth.acquisition import qualify_opportunity, qualify_reply, qualify_reply_copy
from toolsauto.features.threads.growth.config import (
    ACCOUNTS,
    ABVariant,
    TargetBot,
    WorkerConfig,
    account_for_profile,
    channel_url,
    load_account_roles,
    pilot_active,
)
from toolsauto.features.threads.growth.cycle.common import (
    DM_EVERY,
    FOLLOWUP_EVERY,
    FOLLOWUP_FRESH,
    FOLLOWUP_PAGES,
    FOLLOWUP_RECHECK,
    REWRITE_EVERY,
    CycleReport,
    _browser_matches_account,
    _public_links_allowed,
    _run_async,
    browser_dead,
    logger,
)
from toolsauto.features.threads.growth.dm import DmBrowser


class Replies:
    # ── trả lời người hỏi lại (PLAN-159) ───────────────────────
    def followups(self, profile_path: str, cfg: WorkerConfig, report: CycleReport, account: Optional[str] = None) -> None:
        """Mở reply của CHÍNH tài khoản này (đúng profile mới thấy ai trả lời mình), hạn mức trả lời lại riêng."""
        account = account or account_for_profile(profile_path)
        if self._public_send_held(account, report):
            return
        if self._uses_public_ledger(account, cfg):
            if pilot_active(cfg, self.now()) and cfg.social_enabled:
                role = self._agent_roles.get(account) or load_account_roles().get(account)
                if role is not None:
                    self._draft_social_followups(profile_path, cfg, report, account, role)
            return
        now = self.now()
        last = self.last_followup.get(account)
        if not cfg.followup_enabled or (last and now - last < FOLLOWUP_EVERY):
            return
        role = self._agent_roles.get(account) or load_account_roles().get(account)
        if role is None or not role.enabled:
            return
        self.last_followup[account] = now
        storage = self.runner.storage
        left = cfg.followup_max_per_day - storage.count_followups_since(now - timedelta(days=1), account=account)
        targets = storage.followup_targets(now - timedelta(hours=cfg.followup_lookback_hours),
                                           now - FOLLOWUP_RECHECK, FOLLOWUP_PAGES, account=account,
                                           fresh=(now - FOLLOWUP_FRESH[0], now - FOLLOWUP_FRESH[1]))
        if not targets:
            return
        ai_unavailable = False
        logger.info("Threads — @%s: đang kiểm tra người hỏi lại dưới %d câu trả lời cũ.",
                    ACCOUNTS[account].handle, len(targets))
        with self.browser_factory(profile_path) as browser:
            if not _browser_matches_account(browser, account):
                report.errors.append("Threads profile identity mismatch")
                return
            for target in targets:
                report.followup_checks += 1
                self._publish_agents("working", report, active_role="engagement")
                try:
                    comments = browser.replies_to_me(target["reply_url"])
                except ThreadsSessionInvalidError:
                    raise
                except Exception as exc:
                    if browser_dead(exc):
                        return
                    logger.warning("growth: đọc trả lời dưới #%s lỗi: %s", target["id"], exc)
                    continue
                deferred = False
                for c in comments:
                    if storage.followup_seen(c.thread_id):
                        continue
                    handoff = dm_agent.interaction_handoff_reason(c.content)
                    if handoff:
                        if storage.save_followup(c.thread_id, target["id"], c.author, c.content, c.post_url,
                                                 "handoff", error=handoff):
                            report.support_handoffs += 1
                            if not self.notify.send("🙋 Khách cần chủ shop xử lý (bình luận công khai)\n"
                                                    + html.escape(c.post_url) + "\nLý do: " + html.escape(handoff)):
                                report.errors.append("public handoff notification failed")
                        continue
                    bot = TargetBot(target["target_bot"])
                    if not role.serves(bot):
                        continue
                    if left <= 0 or ai_unavailable:
                        deferred = True
                        continue
                    our = target.get("actual_reply") or target["suggested_reply"]
                    offer, facts = director.followup_facts(target)
                    extra = {"facts": facts} if facts else {}
                    links_ok = director.public_links()
                    if not links_ok:
                        extra["public_link"] = False
                    verdict, text = _run_async(content.write_followup(bot, our, c.content, account=account, **extra))
                    if verdict == "error":
                        report.errors.append("followup draft unavailable")
                        ai_unavailable = True
                        deferred = True
                        continue
                    if verdict == "skip":
                        storage.save_followup(c.thread_id, target["id"], c.author, c.content, c.post_url, "skipped")
                        continue
                    link = channel_url(bot, "conv", account)
                    if (not text or not (director.followup_ok(offer, text, link) if offer else
                                         qualify_reply_copy(bot, text).eligible)
                            or not _public_links_allowed(text, {link} if links_ok else set())):
                        storage.save_followup(c.thread_id, target["id"], c.author, c.content, c.post_url,
                                              "skipped", error="unapproved_followup_copy")
                        continue
                    claimed: List[bool] = []

                    def before_submit(c=c, text=text, claimed=claimed) -> None:
                        # Ghi sổ NGAY TRƯỚC cú bấm: bấm xong mà tiến trình chết thì vòng sau không trả lời lần hai.
                        if not storage.save_followup(c.thread_id, target["id"], c.author, c.content, c.post_url,
                                                     "sending", reply_text=text):
                            raise RuntimeError("followup already recorded")
                        claimed.append(True)

                    try:
                        url = browser.reply(c.post_url, text, before_submit=before_submit)
                    except ThreadsSessionInvalidError:
                        raise
                    except Exception as exc:
                        if claimed:
                            storage.finish_followup(c.thread_id, "failed", error=str(exc))
                        if browser_dead(exc):
                            return
                        if not claimed:
                            storage.save_followup(c.thread_id, target["id"], c.author, c.content, c.post_url,
                                                  "failed", reply_text=text, error=str(exc))
                        continue
                    if claimed:
                        storage.finish_followup(c.thread_id, "answered", reply_url=url)
                    else:
                        storage.save_followup(c.thread_id, target["id"], c.author, c.content, c.post_url, "answered",
                                              reply_text=text, reply_url=url)
                    left -= 1
                    report.followups.append({"author": c.author, "comment": c.content, "text": text,
                                             "url": url or c.post_url, "bot": target["target_bot"], "account": account})
                    logger.info("growth: đã trả lời lại @%s dưới #%s", c.author, target["id"])
                    self.sleep(self.runner.next_delay_sec())
                if not deferred:
                    storage.mark_followup_checked(target["id"], now)

    # ── PLAN-171: tin nhắn riêng ───────────────────────────────
    def dm_inbox(self, profile_path: str, report: CycleReport, account: Optional[str] = None) -> None:
        """AI agent đọc Inbox + Requests, trả lời / chuyển chủ bot. Việc cần chủ bot báo Telegram ngay."""
        account = account or account_for_profile(profile_path)
        role = self._agent_roles.get(account) or load_account_roles().get(account)
        if role is None or not role.enabled or not role.dm or not role.bots:
            return
        now = self.now()
        last = self.last_dm.get(account)
        if last and now - last < DM_EVERY:
            return
        self.last_dm[account] = now
        report.dm_checks += 1
        self._publish_agents("working", report, active_role="engagement")
        logger.info("Threads — @%s: đang kiểm tra hộp tin nhắn và tin nhắn chờ.", ACCOUNTS[account].handle)
        events: List[Dict] = []
        try:
            with self.browser_factory(profile_path) as browser:
                if not _browser_matches_account(browser, account):
                    report.errors.append("Threads profile identity mismatch")
                    return
                try:
                    returned = dm_agent.handle_inbox(
                        DmBrowser(browser), self.runner.storage, account, now, _run_async,
                        allowed_bots=role.bots, events=events,
                    )
                    if returned is not None and returned is not events:
                        events.extend(returned)
                except ThreadsSessionInvalidError:
                    raise
                except Exception as exc:
                    if browser_dead(exc):
                        return
                    logger.warning("growth: hộp tin @%s lỗi: %s", ACCOUNTS[account].handle, exc)
                    report.errors.append(f"inbox @{ACCOUNTS[account].handle}: {exc}")
                    return
        finally:
            # Cuộc đã xử lý được đánh dấu trong DB rồi: lượt đọc hỏng giữa chừng vẫn phải báo các việc đã có,
            # không thì khách cần chủ shop bị bỏ quên.
            for ev in events:
                ev["account"] = account
                logger.debug("growth.dm: @%s %s — %s", ev["handle"], ev["action"], (ev.get("note") or "")[:120])
                if ev["action"] in ("handoff", "handoff_more", "failed"):
                    self.notify.send(self.notify.dm_handoff_text(ev))
            report.dms.extend(events)
        logger.info("Threads — @%s: đã kiểm tra hộp tin; gửi %d tin nhắn; %d lượt cần chủ shop xử lý.",
                    ACCOUNTS[account].handle, sum(ev.get("sent") is True for ev in events),
                    sum(ev.get("action") in ("handoff", "handoff_more", "failed") for ev in events))

    # ── AI viết lại bài đang dùng câu mẫu ──────────────────────
    def rewrite_fallbacks(self, cfg: WorkerConfig, report: CycleReport) -> None:
        now = self.now()
        if self.last_rewrite and now - self.last_rewrite < REWRITE_EVERY:
            return
        self.last_rewrite = now
        for row in self.runner.storage.fallback_pending(limit=5):
            decision = contextual.decision_from_post(row)
            if contextual.has_context(row.get("ai_analysis") or ""):
                if decision is None or not decision.accepted:
                    continue
            elif not qualify_opportunity(row["content"], row["target_bot"]).eligible:
                continue
            post = asyncio.run(self.runner.switch_variant(row["id"], ABVariant(row["variant"])))
            if not post or str(post.get("ai_analysis") or "").startswith("Fallback"):
                return  # AI vẫn lỗi — đợi lượt sau
            report.rewritten += 1
            copy = (contextual.copy_check(decision, post["suggested_reply"]) if decision else
                    qualify_reply(post["content"], post["target_bot"], post["suggested_reply"]))
            if (not cfg.telegram_review and row["relevance_score"] >= cfg.auto_post_min_relevance
                    and bool(post["suggested_reply"].strip()) and copy.eligible):
                self.runner.approve_and_prepare(row["id"])

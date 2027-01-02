"""Đăng câu trả lời trong hàng chờ và xác nhận đã lên."""

from __future__ import annotations

from datetime import timedelta
from typing import Dict, List, Optional

from toolsauto.features.threads.adapter import ThreadsSessionInvalidError
from toolsauto.features.threads.growth import contextual, director
from toolsauto.features.threads.growth.acquisition import (
    matched_product,
    qualify_engagement_reply,
    qualify_opportunity,
    qualify_reply,
    qualify_reply_copy,
)
from toolsauto.features.threads.growth.browser import ReplyUnavailableError, posts_from_payload
from toolsauto.features.threads.growth.catalog import sellable
from toolsauto.features.threads.growth.config import (
    ACCOUNTS,
    CASHBOT_ZALO_URL,
    DEFAULT_ACCOUNT,
    ABVariant,
    AccountRole,
    TargetBot,
    WorkerConfig,
    account_code,
    account_for_profile,
    load_account_roles,
    load_worker_config,
    profile_code,
    telegram_url,
    variant_url,
)
from toolsauto.features.threads.growth.cycle.common import (
    NO_REPLY_BOX_MAX,
    SETTLE_EVERY,
    SETTLE_SCROLLS,
    SETTLE_WINDOW,
    CycleReport,
    _browser_matches_account,
    _comment_style,
    _confirm_after_send,
    _confirmed_reply_url,
    _parse_ts,
    _public_links_allowed,
    _reply_url_in,
    browser_dead,
    logger,
)
from toolsauto.features.threads.growth.evaluator import link_for


class Posting:
    # ── đăng ───────────────────────────────────────────────────
    def _queue_copy_allowed(self, post: Dict, account: str) -> bool:
        if director.is_muse(post):
            return director.queued_ok(post, account)
        text = post.get("actual_reply") or post.get("suggested_reply") or ""
        if _comment_style(post.get("ai_analysis") or ""):
            return qualify_engagement_reply(text).eligible and _public_links_allowed(text, set())
        decision = contextual.decision_from_post(post)
        if contextual.has_context(post.get("ai_analysis") or ""):
            if decision is None or not decision.accepted or not contextual.copy_check(decision, text).eligible:
                return False
            opportunity = decision
        else:
            if not qualify_reply(post.get("content") or "", post.get("target_bot"), text).eligible:
                return False
            opportunity = qualify_opportunity(post.get("content") or "", post.get("target_bot"))
        try:
            bot, variant = TargetBot(post["target_bot"]), ABVariant(post["variant"])
        except ValueError:
            return False
        if (bot == TargetBot.AI_STORE
                and getattr(opportunity, "lane", "buyer") not in ("help_first", "engagement")
                and not sellable(decision.product if decision else matched_product(post.get("content") or "") or "")):
            return False
        if getattr(opportunity, "lane", "buyer") == "help_first" or "no_link" in (post.get("ai_analysis") or ""):
            return _public_links_allowed(text, set())
        allowed = {variant_url(bot, variant), variant_url(bot, variant, account)}
        if bot == TargetBot.CASHBOT:
            allowed.update(filter(None, [CASHBOT_ZALO_URL]))
        else:  # câu soạn trước PLAN-279 còn link bot Telegram; ``link_for`` đổi sang web ngay trước khi gửi
            allowed |= {telegram_url(bot, account_code(profile_code(bot, variant), acc)) for acc in (DEFAULT_ACCOUNT, account)}
        return _public_links_allowed(text, allowed)

    def _reject_financial_copy(self, post: Dict) -> bool:
        text = post.get("actual_reply") or post.get("suggested_reply") or ""
        if (post.get("target_bot") == TargetBot.CASHBOT.value
                and qualify_reply_copy(TargetBot.CASHBOT, text).reason == "unsupported_financial_product"):
            self.runner.reject(post["id"], "unsupported_financial_product")
            logger.info("Threads: bỏ câu trả lời #%s vì nhắc tới sản phẩm tài chính ngoài phạm vi.", post["id"])
            return True
        return False

    def _eligible_queue(self, account: str, role: AccountRole, report: CycleReport,
                        kind: str = "offer") -> List[Dict]:
        """Bounded rotating reads: held rows cannot permanently hide valid rows behind them."""
        offset = self.queue_offsets.get(account, 0)
        eligible: List[Dict] = []
        for _ in range(10):
            page = self.runner.storage.approved_queue(limit=20, bots=role.bots, offset=offset)
            if not page:
                offset = 0
                break
            rejected = 0
            for post in page:
                if self.director_mode == "live" and not director.is_muse(post):
                    continue  # câu soạn theo luật cũ: để tự hết hạn, không tranh suất với Muse
                style = _comment_style(post.get("ai_analysis") or "")
                if kind == "offer" and style:
                    continue
                if kind == "comment" and not style:
                    continue
                if self._reject_financial_copy(post):
                    rejected += 1
                    continue
                if not self._queue_copy_allowed(post, account):
                    if kind == "comment":
                        self.runner.reject(post["id"], "comment không đạt")
                        rejected += 1
                    else:
                        report.hold_reply(post["id"])
                    continue
                eligible.append(post)
            offset += len(page) - rejected
            if len(page) < 20:
                offset = 0
                break
            if len(eligible) >= 20:
                break
        self.queue_offsets[account] = offset
        return eligible[:20]

    def post_queue(self, profile_path: str, report: CycleReport, account: Optional[str] = None,
                   role: Optional[AccountRole] = None) -> None:
        """Đăng hàng chờ bằng một tài khoản: chỉ bài của bot trong vai (``role.bots``), hạn mức riêng của tài khoản."""
        account = account or account_for_profile(profile_path)
        role = role or load_account_roles().get(account)
        if role is None or not role.enabled:
            return
        cfg = load_worker_config()
        if self._uses_public_ledger(account, cfg):
            if not self._public_send_held(account, report):
                self._prepare_acquisition_actions(profile_path, cfg, report, account, role)
                self._post_comment_replies(profile_path, cfg, report, account, role)
                # Draft the due editorial action before publishing the ledger.
                # Previously post_own() created it after this publish pass, so a
                # draft generated near a slot could wait another full cycle and
                # miss its two-hour slot window.
                self._draft_editorial_actions(cfg, report, account, role)
                self.publish_social_actions(profile_path, cfg, report, account, role)
            return
        # Dọn dần comment của bài quá tuổi: không gửi, và không để chúng chắn hàng chờ (PLAN-271).
        dropped = self.runner.storage.reject_stale_comments(self.now() - timedelta(hours=cfg.max_post_age_hours))
        if dropped:
            logger.info("Threads: bỏ %d comment của bài đã quá %d giờ.", dropped, cfg.max_post_age_hours)
        errors = len(report.errors)
        self._post_offer_replies(profile_path, cfg, report, account, role)
        # Trả lời khách trước, comment dùng phần suất còn lại. Lượt trên vừa lỗi thì để vòng sau.
        if role.comment_replies and len(report.errors) == errors:
            self._post_comment_replies(profile_path, cfg, report, account, role)

    def _post_offer_replies(self, profile_path: str, cfg: WorkerConfig, report: CycleReport,
                            account: str, role: AccountRole) -> None:
        """Hàng trả lời khách của tài khoản không dùng sổ gửi công khai."""
        storage = self.runner.storage

        def hold_unsettled():
            report.quota_note = f"@{ACCOUNTS[account].handle}: chờ xác minh lần gửi trước"

        def quota_now():
            return self.runner.posting_quota(self.now(), account=account,
                                             max_per_day=role.max_per_day, max_per_hour=role.max_per_hour)

        unsettled = storage.unsettled_replies(account, now=self.now())
        submitting = [post for post in unsettled if post["status"] == "submitting" and not post.get("safety_only")]
        if unsettled and not submitting:
            hold_unsettled()
            return
        queue = [] if submitting else self._eligible_queue(account, role, report)
        if not submitting:
            if not queue:
                return
            quota = quota_now()
            if not quota.allowed:
                report.quota_note = f"@{ACCOUNTS[account].handle}: {quota.reason}"
                return
        done_authors: set[str] = set()
        with self.browser_factory(profile_path) as browser:
            handle = browser.own_handle()
            if not handle or handle.lower().lstrip("@") != ACCOUNTS[account].handle.lower().lstrip("@"):
                report.errors.append("Threads profile identity mismatch")
                if unsettled:
                    hold_unsettled()
                return
            try:
                for post in submitting:
                    url = _confirmed_reply_url(browser, post, account, post.get("actual_reply") or "", recover=True)
                    changed = storage.finish_submission(
                        post["id"], account, "posted" if url else "unconfirmed", reply_url=url,
                        error_message=None if url else "lần gửi trước chưa đủ bằng chứng — không tự gửi lại",
                    )
                    if changed:
                        logger.info("Threads: đã đối chiếu lượt gửi #%s: %s.",
                                    post["id"], "đã đăng" if url else "chờ xác minh")
            except ThreadsSessionInvalidError:
                raise
            except Exception as exc:
                # Reader/DB lỗi không phải bằng chứng chưa đăng. Fence đã commit vẫn giữ nguyên.
                hold_unsettled()
                report.errors.append("chưa đối chiếu được lần gửi trước")
                logger.warning("growth: đối chiếu reply @%s lỗi: %s", ACCOUNTS[account].handle, exc)
                return
            if storage.unsettled_replies(account, now=self.now()):
                hold_unsettled()
                return
            if submitting:
                queue = self._eligible_queue(account, role, report)
            for i, post in enumerate(queue):
                quota = quota_now()
                if not quota.allowed:
                    report.quota_note = f"@{ACCOUNTS[account].handle}: {quota.reason}"
                    break
                post = self.runner.storage.get_post_by_id(post["id"])
                if not post or post["status"] != "approved" or not role.serves(post["target_bot"]):
                    continue
                if self._reject_financial_copy(post):
                    continue
                if not self._queue_copy_allowed(post, account):
                    report.hold_reply(post["id"])
                    continue
                created = _parse_ts(post.get("post_created_at"))
                if created and created < self.now() - timedelta(hours=cfg.max_post_age_hours):
                    # Bài nằm hàng chờ quá lâu (hết suất ngày) — reply muộn chìm dưới đáy, không đáng một suất.
                    self.runner.reject(post["id"], "bài đã cũ — quá thời gian tối đa trước khi tới lượt đăng")
                    continue
                author = (post["author"] or "").lower()
                if author in done_authors or (cfg.author_cooldown_days and self.runner.storage.posted_to_author_since(
                    post["author"], self.now() - timedelta(days=cfg.author_cooldown_days)
                )):
                    self.runner.reject(post["id"], "trùng tác giả — đã reply người này trong thời gian chờ")
                    logger.info("growth: bỏ #%s — đã reply @%s gần đây", post["id"], post["author"])
                    continue
                text = post.get("actual_reply") or post["suggested_reply"]
                self._publish_agents("working", report, active_role="acquisition")
                # Reply viết trước 12/11 nằm hàng chờ chưa có link: gắn link đúng mã nguồn trước khi đăng.
                # 14/11: Reply chỉ trò chuyện (no_link) thì không gắn link.
                decision = contextual.decision_from_post(post)
                if director.is_muse(post):
                    lane = "buyer" if "https://" in text else "help_first"  # link đã dựng và soát trong queued_ok
                else:
                    lane = decision.lane if decision else qualify_opportunity(post["content"], post["target_bot"]).lane
                if not director.is_muse(post) and lane not in ("help_first", "engagement") and "no_link" not in (post.get("ai_analysis") or ""):
                    text = link_for(text, post["target_bot"], post["variant"], account)
                    bot = TargetBot(post["target_bot"])
                    allowed = {variant_url(bot, ABVariant(post["variant"]), account)}
                    if bot == TargetBot.CASHBOT:
                        allowed.update(filter(None, [CASHBOT_ZALO_URL]))
                    if not _public_links_allowed(text, allowed):
                        report.hold_reply(post["id"])
                        continue
                def before_submit():
                    # Sau link_for: commit đúng text cuối cùng + account trước mọi thao tác gửi.
                    if not storage.begin_submission(post["id"], text, account, now=self.now()):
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
                        hold_unsettled()
                        logger.warning("Threads: lượt gửi #%s chờ xác minh; tạm giữ hàng trả lời mới.", post["id"])
                        break
                    if not storage.finish_submission(post["id"], account, "posted", reply_url=url):
                        hold_unsettled()
                        report.errors.append("trạng thái lượt gửi đã thay đổi; dừng để đối chiếu")
                        break
                except ThreadsSessionInvalidError:
                    raise
                except ReplyUnavailableError:
                    self._no_reply_box(post, account, report)
                except Exception as exc:
                    # DB là nguồn xác định fence, kể cả persist xong rồi callback bị ngắt.
                    if storage.unsettled_replies(account, now=self.now()):
                        hold_unsettled()
                        report.errors.append("lượt gửi chưa xác minh; tạm giữ hàng trả lời mới")
                        logger.warning("growth: reply #%s chưa rõ kết quả: %s", post["id"], exc)
                        break
                    report.errors.append("chưa tới bước gửi; giữ bài trong hàng chờ")
                    logger.warning("growth: chưa gửi reply #%s: %s", post["id"], exc)
                    if browser_dead(exc):
                        break
                else:
                    done_authors.add(author)
                    self.last_sent[account] = self.now()
                    report.posted += 1
                    report.count_keyword(post.get("keyword"), "posted", post["thread_id"])
                    if lane == "help_first":
                        report.help_replies_sent += 1
                    elif lane != "engagement":
                        report.buyer_replies_sent += 1
                    report.posted_items.append({
                        "id": post["id"], "bot": post["target_bot"], "variant": post["variant"], "account": account,
                        "author": post["author"], "post_url": post["post_url"], "reply_url": url, "text": text,
                    })
                    logger.info("growth: đã reply #%s → %s", post["id"], url)
                if i < len(queue) - 1:
                    self.sleep(self.runner.next_delay_sec())

    def _no_reply_box(self, post: Dict, account: str, report: CycleReport) -> None:
        """Bài không có ô trả lời thì thử lại vòng sau, đủ số lần thì bỏ hẳn (02/01: một bài bị mở lại 268 lần).
        Chỉ bỏ khi sau lần hỏng đầu đã có câu khác lên trang: Threads đổi giao diện thì mọi bài cùng hỏng, không được
        xoá sạch hàng chờ. Không tính là lỗi của vòng, để không chặn phần việc sau."""
        tries, first = self.no_reply_box.get(post["id"], (0, self.now()))
        tries += 1
        sent = self.last_sent.get(account)
        if tries >= NO_REPLY_BOX_MAX and sent and sent > first:
            self.no_reply_box.pop(post["id"], None)
            self.runner.reject(post["id"], f"không có ô trả lời sau {tries} lần mở — bài khoá bình luận hoặc đã xoá")
            report.no_reply_dropped += 1
            logger.info("growth: bỏ #%s — %d lần không có ô trả lời.", post["id"], tries)
            return
        self.no_reply_box[post["id"]] = (tries, first)
        report.no_reply_box += 1
        logger.warning("growth: #%s không có ô trả lời (lần %d), thử lại vòng sau.", post["id"], tries)

    def settle_unconfirmed(self, profile_path: str, report: CycleReport, account: str) -> None:
        """Soát lại câu «chưa xác minh» trên trang trả lời của mình. Chỉ đọc và đổi trạng thái, không gửi (PLAN-279)."""
        last = self.last_settle.get(account)
        if last and self.now() - last < SETTLE_EVERY:
            return
        storage = self.runner.storage
        rows = storage.unconfirmed_replies(account, self.now() - SETTLE_WINDOW)
        if not rows:
            return
        self.last_settle[account] = self.now()
        with self.browser_factory(profile_path) as browser:
            if not _browser_matches_account(browser, account):
                report.errors.append("Threads profile identity mismatch")
                return
            browser.load_own_replies(scrolls=SETTLE_SCROLLS)
            payloads = [*browser._payloads, *browser._embedded_payloads(wide=True, strict=True)]
        sent_at = {post.post_url: post.created_at for payload in payloads
                   for post in posts_from_payload(payload, "", keep_closed=True)}
        done = 0
        for row in rows:
            url = _reply_url_in(payloads, row, account, row.get("actual_reply") or "")
            when = (sent_at.get(url) or _parse_ts(row.get("hold_at")) or _parse_ts(row["created_at"])) if url else None
            if when and storage.confirm_sent(row["id"], account, url, when):
                done += 1
        if done:
            logger.info("Threads: đối chiếu lại, %d/%d câu chờ xác minh đã lên trang.", done, len(rows))

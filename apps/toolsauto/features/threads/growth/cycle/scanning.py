"""Quét từ khoá, chọn và viết câu trả lời (Muse điều hành), nhận bài vào hàng chờ."""

from __future__ import annotations

import asyncio
import random
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from typing import Callable, Dict, List, Optional

from toolsauto.features.threads.adapter import ThreadsSessionInvalidError
from toolsauto.features.threads.growth import comment_topic, conversions, director
from toolsauto.features.threads.growth.config import (
    ACCOUNTS,
    DEFAULT_ACCOUNT,
    SOCIAL_ACCOUNT,
    AccountRole,
    TargetBot,
    WorkerConfig,
    account_for_profile,
    load_profiles,
)
from toolsauto.features.threads.growth.cycle.common import (
    WRITE_PER_TICK,
    CycleReport,
    browser_dead,
    logger,
    poke_watchdog,
    search_watchdog,
)
from toolsauto.features.threads.growth.scanner import ScannedPost, high_engagement
from toolsauto.features.threads.growth.search_strategy import plan_searches


class Scanning:
    # ── quét ───────────────────────────────────────────────────
    def _collect_hot_feed(self, profile_path: str, cfg: WorkerConfig, report: CycleReport,
                          found: Dict[str, tuple[ScannedPost, TargetBot]], authors: set[str], handle: str) -> None:
        """Lấy vài bài đông trên bảng tin. Bài AI lẻ vẫn đi từ khóa, không lấy bài vắng."""
        if account_for_profile(profile_path) != SOCIAL_ACCOUNT:
            return
        try:
            with self.browser_factory(profile_path) as browser:
                read_feed = getattr(browser, "read_feed", None)
                if read_feed is None:
                    return
                posts = read_feed(limit=8, max_scrolls=1) or []
        except ThreadsSessionInvalidError:
            raise
        except Exception as exc:
            logger.info("Threads — @%s: chưa đọc được bảng tin bài đông (%s).", handle, type(exc).__name__)
            return
        added = 0
        for post in posts:
            if added >= 3:
                break
            if not high_engagement(post.likes, post.replies, post.author_followers):
                continue
            author = (post.author or "").lower()
            if post.thread_id in found or author in authors or not self._fresh(post, cfg):
                continue
            found[post.thread_id] = (replace(post, keyword="tương tác cao"), TargetBot.AI_STORE)
            authors.add(author)
            report.scanned += 1
            added += 1
        if added:
            logger.info("Threads — @%s: lấy %d bài tương tác cao trên bảng tin để xin phép quảng cáo.",
                        handle, added)

    def scan(self, profile_path: str, cfg: WorkerConfig, report: CycleReport,
             bots: Optional[set] = None,
             after_keyword: Optional[Callable[[], None]] = None) -> List[tuple[ScannedPost, TargetBot]]:
        """Quét từ khóa của các bot ``bots`` (bot mà ít nhất một tài khoản đang bật phục vụ); None = mọi bot."""
        found: Dict[str, tuple[ScannedPost, TargetBot]] = {}
        authors: set[str] = set()  # mỗi vòng tối đa 1 bài / tác giả (cooldown chỉ thấy bài đã lưu)
        turn = self.search_rounds.get(profile_path, self.first_round)
        jobs = plan_searches(load_profiles(), bots, turn=turn,
                             cap=cfg.max_searches_per_scan, search_top=cfg.search_top)
        if self.director_mode != "off":
            # Cụm gần như không ra khách: đổi sang cụm hỏi mua món AI. Chạy thử thì luật cũ không đọc các bài này.
            slots = [i for i, (_bot, query, _top) in enumerate(jobs) if query in director.WEAK_QUERIES]
            for i, query in zip(slots, director.seed_searches(turn, len(slots))):
                jobs[i] = (TargetBot.AI_STORE, query, False)
        if self.director_mode == "live":
            # Muse tự chọn món theo bài nên bot đi kèm từ khoá không còn ý nghĩa.
            planned = director.planned_searches(turn, len(jobs) or 6)
            jobs = [(TargetBot.CASHBOT, query, top) for query, top in planned] or jobs
        self.search_rounds[profile_path] = turn + 1
        consecutive_errors = 0
        handle = ACCOUNTS[account_for_profile(profile_path)].handle
        logger.info("Threads — @%s: bắt đầu tìm bài với %d lượt tìm từ khóa.", handle, len(jobs))
        for bot, kw, top in jobs:
            posts = None
            # Ngưỡng độ phủ > 0: đọc tab Hàng đầu để gặp bài nhiều người xem, không lấy bài mới nhất.
            use_top = bool(top or (cfg.search_top and cfg.min_reach > 0))
            logger.info("Threads — @%s: đang tìm «%s»%s.", handle, kw, " ở mục Hàng đầu" if use_top else "")
            with search_watchdog(), self.browser_factory(profile_path) as browser:
                try:
                    # Tìm tên món AI: hơn nửa kết quả là câu trả lời hoặc tiếng nước ngoài, phải đọc sâu hơn.
                    deeper = ({"usable": lambda p, kw=kw: not self._skip_reason(p, cfg, kw)}
                              if self.director_mode == "live" or kw in director.SEED_QUERIES else {})
                    posts = browser.search_recent(kw, limit=cfg.posts_per_keyword, top=use_top, **deeper)
                except ThreadsSessionInvalidError:
                    raise
                except Exception as exc:
                    if browser_dead(exc):
                        report.errors.append(f"trình duyệt bị đóng khi tìm «{kw}» — dừng quét vòng này")
                        logger.warning("growth: trình duyệt bị đóng khi tìm %r — dừng quét", kw)
                        break
                    report.errors.append(f"tìm «{kw}»: {exc}")
                    logger.warning("growth: tìm %r lỗi: %s", kw, exc)
                    consecutive_errors += 1
                    if consecutive_errors >= 2:
                        break
            if posts is not None:
                consecutive_errors = 0
                # Kết quả rỗng đã đọc thành công khác với chưa quét / lỗi đọc.
                report.keyword_stats.setdefault(kw, dict.fromkeys(("found", "qualified", "ingested", "posted"), 0))
                report.scanned += len(posts)
                logger.info("Threads — @%s: đã lấy %d bài từ «%s» để lọc.", handle, len(posts), kw)
                skipped: Counter[str] = Counter()
                for p in posts:
                    report.count_keyword(kw, "found", p.thread_id)
                    author = (p.author or "").lower()
                    reason = "trùng trong vòng" if p.thread_id in found or author in authors else self._skip_reason(p, cfg, kw)
                    if reason:
                        skipped[reason] += 1
                        continue
                    found[p.thread_id] = (replace(p, keyword=kw), bot)
                    authors.add(author)
                if skipped:
                    logger.info("Threads — @%s: «%s» bỏ %s.", handle, kw,
                                ", ".join(f"{n} bài {why}" for why, n in skipped.most_common()))
                self.sleep(random.uniform(4, 9))
            if after_keyword is not None:
                after_keyword()
        self._collect_hot_feed(profile_path, cfg, report, found, authors, handle)
        ranked = list(found.values())
        if cfg.min_reach > 0:
            ranked.sort(key=lambda item: (item[0].reach, item[0].likes, item[0].replies), reverse=True)
            ranked = ranked[:3]
            if ranked:
                logger.info("Threads — @%s: giữ %d bài độ phủ cao nhất, cao nhất %d.",
                            handle, len(ranked), ranked[0][0].reach)
        return ranked

    def _between_keywords(self, profile_path: str, cfg: WorkerConfig, report: CycleReport,
                          account: str, role: AccountRole) -> None:
        """Browser quét đã đóng; các tác vụ giữ nguyên interval và hạn mức riêng."""
        if role.dm:
            self.dm_inbox(profile_path, report, account=account)
        self.post_queue(profile_path, report, account=account, role=role)
        self.followups(profile_path, cfg, report, account=account)

    # ── Muse điều hành (PLAN-279) ─────────────────────────────
    def _write_slots(self, account: str, role: AccountRole) -> int:
        """Số câu còn đáng viết hôm nay = hạn mức trừ câu đã gửi và câu đang chờ gửi (chạy thử: trừ câu đã viết)."""
        cap = role.max_per_day if role.max_per_day is not None else self.runner.limits.max_replies_per_day
        since = self.now() - timedelta(days=1)
        if self.director_mode == "shadow":
            return cap - self.picks.written_since(account, since)
        queued = sum(director.is_muse(p) for p in self.runner.storage.approved_queue(limit=100, bots=role.bots))
        return cap - self.runner.storage.count_sent_since(since, account=account) - queued

    def direct_select(self, items: List[tuple[ScannedPost, TargetBot]], report: CycleReport,
                      account: str, role: AccountRole) -> None:
        posts = [post for post, _bot in items if not self.picks.seen(post.thread_id)]
        slots, chosen, missed = self._write_slots(account, role), 0, 0
        for start in range(0, len(posts), director.BATCH):
            poke_watchdog()
            batch = posts[start:start + director.BATCH]
            picks = asyncio.run(director.select(batch, bots=role.bots, now=self.now(), slots_left=slots))
            missed += len(batch) - len(picks)
            for post in batch:
                pick = picks.get(post.thread_id)
                if pick is None:
                    continue
                self.picks.add(post, pick, account, self.director_mode, self.now())
                chosen += pick.reply
                if self.director_mode == "live":
                    report.opportunities_reviewed += 1
                    if pick.reply:
                        report.count_keyword(post.keyword, "qualified", post.thread_id)
                    else:
                        report.opportunities_blocked += 1
        if posts:
            logger.info("Threads: Muse đọc %d bài, chọn %d%s%s.", len(posts) - missed, chosen,
                        f", {missed} bài để lượt sau" if missed else "",
                        " (chạy thử, không đăng)" if self.director_mode == "shadow" else "")

    def direct_write(self, cfg: WorkerConfig, report: CycleReport, account: str, role: AccountRole) -> None:
        """Viết câu cho các bài điểm cao nhất, chỉ khi còn suất. ``live`` thì đưa vào hàng chờ gửi."""
        take = min(WRITE_PER_TICK, self._write_slots(account, role))
        if take <= 0:
            return
        since = self.now() - timedelta(hours=cfg.max_post_age_hours)
        for row in self.picks.waiting(account, self.director_mode, since, take, director.MIN_SCORE):
            poke_watchdog()
            topic = asyncio.run(comment_topic.blocked_topic(row["content"]))
            if topic is None:
                return  # chưa soát được chủ đề: để vòng sau
            if topic:
                self.picks.finish(row["thread_id"], "dropped", self.now(), why=comment_topic.reject_reason(topic))
                continue
            pick = director.Pick(True, row["offer"], row["link"], row["score"], row["quote"], row["angle"], row["why"])
            bot = pick.bot if pick.offer != "none" else TargetBot(role.bots[0])
            variant = self.runner._next_variant_for(bot)
            text, reason = asyncio.run(director.write(
                row["content"], pick, variant, account, recent=self.picks.recent_replies(account)))
            if not text:
                if reason == "Muse không trả lời":
                    return
                self.picks.finish(row["thread_id"], "dropped", self.now(), why=reason)
                logger.info("Threads: bỏ câu Muse viết cho bài %s — %s.", row["thread_id"], reason)
                continue
            self.picks.finish(row["thread_id"], "written", self.now(), reply=text)
            if self.director_mode != "live":
                continue
            if self.runner.storage.save_post(
                thread_id=row["thread_id"], post_url=row["post_url"], author=row["author"], content=row["content"],
                target_bot=bot, variant=variant, suggested_reply=text, relevance_score=row["score"],
                ai_analysis=director.pack(pick, row["content"], account, variant), status="approved", auto_approved=True,
                post_created_at=row["post_created_at"], keyword=row["keyword"],
            ):
                report.ingested += 1
                report.auto += 1
                report.count_keyword(row["keyword"], "ingested", row["thread_id"])

    def evening_review(self) -> None:
        """Mỗi tối một lần: Muse xem số liệu, đổi từ khoá, rút kinh nghiệm, nhắn chủ bot vài dòng."""
        state, now = director.load_state(), self.now()
        if not director.review_due(now, state):
            return
        poke_watchdog()
        evidence = self.picks.evidence(now)
        try:
            customers = conversions.report()
        except Exception as exc:
            logger.warning("growth: đọc khách mới lỗi: %s", exc)
            customers = None
        current = [k["q"] for k in state.get("keywords", [])] or [
            kw for profile in load_profiles().values() for kw in profile.keywords]
        plan = asyncio.run(director.review(evidence, customers, state, now, current))
        if plan is None and now.astimezone(director.ICT).hour < 23:
            return  # Muse đang lỗi: vòng sau thử lại, 23 giờ thì báo số liệu trước
        director.save_state({**state, **(plan or {}), "reviewed_on": now.astimezone(director.ICT).date().isoformat()})
        self.notify.send(self.notify.director_text(self.director_mode, evidence, plan, customers))

    def ingest(self, items: List[tuple[ScannedPost, TargetBot]], cfg: WorkerConfig, report: CycleReport,
               account: str = DEFAULT_ACCOUNT, role: Optional[AccountRole] = None) -> None:
        logger.info("Threads: có %d bài chuyển sang bước đánh giá nội dung.", len(items))
        if self.director_mode != "off" and role is not None:
            try:
                self.direct_select(items, report, account, role)
            except Exception as exc:
                logger.exception("Threads: Muse chọn bài lỗi — bỏ lượt này")
                report.errors.append(f"Muse chọn bài lỗi: {type(exc).__name__}")
            if self.director_mode == "live":
                return
            items = [(post, bot) for post, bot in items if post.keyword not in director.SEED_QUERIES]

        async def _all():
            for post, kw_bot in items:
                poke_watchdog()  # mỗi bài AI có thể 10–20s; nhiều bài → vượt watchdog cũ 20'
                report.opportunities_reviewed += 1
                self._publish_agents("working", report, active_role="acquisition")
                pid, decision, error = await self.runner.ingest_contextual_post(
                    post, kw_bot, auto_post_min=cfg.auto_post_min_relevance,
                )
                if error:
                    report.errors.append(f"chưa phân tích được bài {post.thread_id}: {error}")
                    logger.warning("Threads: agent chưa đọc được bài %s (%s); không tự gửi.", post.thread_id, error)
                    continue
                if decision is None:
                    continue
                label = {"buyer": "nhu cầu phù hợp", "help": "có thể trợ giúp",
                         "irrelevant": "không phù hợp", "uncertain": "cần xem thêm",
                         "comment": "soạn comment"}[decision.decision]
                logger.info("Threads: agent đánh giá bài %s — %s (%s).",
                            post.thread_id, label, decision.reason)
                if not decision.accepted or decision.score < self.runner.limits.min_relevance:
                    report.opportunities_blocked += 1
                    continue
                report.count_keyword(post.keyword, "qualified", post.thread_id)
                if decision.decision in {"help", "comment"}:
                    report.help_opportunities += 1
                else:
                    report.buyer_opportunities += 1
                if not pid:
                    continue
                report.ingested += 1
                report.count_keyword(post.keyword, "ingested", post.thread_id)
                row = self.runner.storage.get_post_by_id(pid)
                if row and row["status"] == "approved":
                    report.auto += 1
                else:
                    report.pending += 1

        asyncio.run(_all())
        if not cfg.telegram_review:
            return  # tự động hoàn toàn: không hỏi duyệt từng bài, chỉ báo cáo sau vòng
        for row in self.runner.storage.unnotified_pending(limit=10):
            if self.notify.notify_pending(row):
                self.runner.storage.mark_notified(row["id"])

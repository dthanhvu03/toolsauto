"""Trình điều phối quét bài, phân tích và quản lý thử nghiệm A/B trên Threads.
"""

from __future__ import annotations

import logging
import random
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from toolsauto.features.threads.growth.config import (
    SOCIAL_ACCOUNT,
    ABVariant,
    GrowthLimits,
    TargetBot,
    load_limits,
)
from toolsauto.features.threads.growth import comment_topic, contextual
from toolsauto.features.threads.growth.evaluator import GrowthEvaluator
from toolsauto.features.threads.growth.acquisition import (
    mentions_ai,
    qualify_engagement_reply,
    qualify_opportunity,
    qualify_reply,
)
from toolsauto.features.threads.growth.scanner import ScannedPost, high_engagement
from toolsauto.features.threads.growth.storage import GrowthStorage
from toolsauto.features.threads.growth.social_storage import SocialStorage
import sqlite3

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PostingQuota:
    allowed: bool
    reason: str
    wait_sec: int
    posted_last_hour: int
    posted_last_day: int


class GrowthRunner:
    def __init__(
        self,
        storage: Optional[GrowthStorage] = None,
        limits: Optional[Callable[[], GrowthLimits]] = None,
    ):
        self.storage = storage or GrowthStorage()
        # Hàm đọc giới hạn (mặc định: cài đặt web) — gọi lại mỗi lần để đổi trên web là ăn ngay.
        self._limits = limits or load_limits

    @property
    def limits(self) -> GrowthLimits:
        return self._limits()

    def _next_variant_for(self, bot_type: TargetBot) -> ABVariant:
        """Chia đều A/B theo số bài đã lưu trong DB (bền qua các lần chạy CLI). Bằng nhau → A."""
        counts = self.storage.variant_counts(bot_type)
        return min(ABVariant, key=lambda v: (counts.get(v.value, 0), v.value))

    async def ingest_scanned_post(
        self,
        post: ScannedPost,
        forced_bot: Optional[TargetBot] = None,
        forced_variant: Optional[ABVariant] = None,
        auto_post_min: Optional[int] = None,
    ) -> Optional[int]:
        """Tiếp nhận bài viết đã quét, phân loại bot, gán biến thể A/B và sinh câu trả lời.

        ``auto_post_min``: điểm ≥ ngưỡng này → lưu thẳng ``approved`` (worker tự đăng); None = luôn chờ duyệt.
        Bài chỉ có câu mẫu (AI lỗi) vẫn chờ duyệt — không tự đăng câu mẫu lặp lại.
        """
        if self.storage.is_thread_scanned(post.thread_id):
            logger.debug("Thread %s already ingested. Skipping.", post.thread_id)
            return None

        # 1. Phân loại bot
        bot_type = forced_bot or GrowthEvaluator.classify_target_bot(post.content)
        if not bot_type:
            logger.debug("Thread %s does not match any bot target.", post.thread_id)
            return None

        opportunity = qualify_opportunity(post.content, bot_type)
        if not opportunity.eligible:
            logger.debug("Acquisition skipped thread %s (%s)", post.thread_id, opportunity.reason)
            return None

        # 2. Tính điểm liên quan
        relevance = GrowthEvaluator.calculate_relevance(post.content, bot_type)
        min_relevance = self.limits.min_relevance
        if relevance < min_relevance:
            logger.debug(
                "Thread %s relevance %s < %s. Skipping.", post.thread_id, relevance, min_relevance
            )
            return None

        # 2b. Bài chào hàng rõ ràng → bỏ, không tốn lượt gọi AI (PLAN-163)
        if GrowthEvaluator.looks_like_seller(post.content):
            logger.debug("Thread %s looks like a seller post. Skipping.", post.thread_id)
            return None

        # 2c. AI đọc tâm lý / nhu cầu / câu chữ. Đọc được thì điểm = khả năng thành khách, thay điểm từ khoá.
        if opportunity.lane in ("help_first", "engagement"):
            reading, read_fail = await GrowthEvaluator.read_post(post.content, bot_type, lane=opportunity.lane)
        else:
            reading, read_fail = await GrowthEvaluator.read_post(post.content, bot_type)
        if reading is not None:
            relevance = reading.buy_score

        # 3. Gán biến thể A/B
        variant = forced_variant or self._next_variant_for(bot_type)

        if reading is not None and (reading.is_seller or relevance < min_relevance):
            # Lưu «rejected» kèm lý do: không đọc lại bài này, không tốn suất reply, vẫn xem được trên web.
            why = "người bán / chào hàng" if reading.is_seller else f"ít khả năng thành khách ({relevance})"
            self.storage.save_post(
                thread_id=post.thread_id, post_url=post.post_url, author=post.author, content=post.content,
                target_bot=bot_type, variant=variant, relevance_score=relevance, ai_analysis=reading.summary(),
                suggested_reply="", status="rejected", auto_approved=False,
                post_created_at=post.created_at.isoformat() if post.created_at else None,
                like_count=post.likes, reply_count=post.replies, author_followers=post.author_followers,
                reach=post.reach,
                keyword=post.keyword or None,
            )
            logger.info("AI read thread %s: skip (%s)", post.thread_id, why)
            return None

        # 4. Sinh phản hồi AI theo góc độ A hoặc B, dựa trên bản đọc
        # 14/11: ~1/3 reply chỉ trò chuyện tự nhiên không gắn link (trừ khi bài có hỏi xin link)
        asks_link = bool(re.search(
            r"(xin link|cho mình link|link ở|mua ở đâu|chỗ nào|ai biết|xin chỗ|có link|gửi link|ib link|xin app|xin bot|dùng bot|dùng app)",
            post.content, re.IGNORECASE,
        ))
        # 16/11: ~15% reply chỉ trò chuyện (trước ~33%) — ưu tiên CTA có link khi đang cần đổ khách từ Threads.
        if bot_type == TargetBot.AI_STORE:
            include_link = opportunity.lane == "buyer"
        else:
            include_link = True if asks_link else (random.random() >= 0.15)

        suggested_reply, analysis = await GrowthEvaluator.generate_reply(
            content=post.content,
            bot_type=bot_type,
            variant=variant,
            reading=reading,
            include_link=include_link,
        )
        analysis = f"{analysis} | {reading.summary()}" if reading else f"{analysis} | Đọc AI lỗi: {read_fail}"
        analysis += f" | lane:{opportunity.lane}"
        copy_check = qualify_reply(post.content, bot_type, suggested_reply)
        if not copy_check.eligible:
            analysis += f" | Agent hold: {copy_check.reason}"

        # 5. Lưu vào database
        auto = (
            auto_post_min is not None
            and reading is not None  # AI chưa đọc được bài (lỗi / hết key) → không tự đăng theo điểm từ khoá (PLAN-163)
            and relevance >= auto_post_min
            and not analysis.startswith("Fallback")
            and copy_check.eligible
        )
        post_id = self.storage.save_post(
            thread_id=post.thread_id,
            post_url=post.post_url,
            author=post.author,
            content=post.content,
            target_bot=bot_type,
            variant=variant,
            relevance_score=relevance,
            ai_analysis=analysis,
            suggested_reply=suggested_reply,
            status="approved" if auto else "pending",
            auto_approved=auto,
            post_created_at=post.created_at.isoformat() if post.created_at else None,
            like_count=post.likes,
            reply_count=post.replies,
            author_followers=post.author_followers,
            reach=post.reach,
            keyword=post.keyword or None,
        )
        logger.info(
            "Ingested thread %s (ID=%s) for %s [Variant %s]%s",
            post.thread_id, post_id, bot_type.value, variant.value, " auto" if auto else "",
        )
        return post_id or None

    async def _comment_on_post(
        self, post: ScannedPost, bot: TargetBot, decision: contextual.ContextDecision,
    ) -> tuple[Optional[int], Optional[contextual.ContextDecision]]:
        """Bài có AI thì comment. Bài đông người tương tác thì xin phép quảng cáo, không gắn link."""
        if decision.is_seller:
            return None, None
        blocked = {"seller_or_promotion", "recruitment_or_job", "support_or_dispute",
                   "purchase_refusal", "empty_content"}
        if qualify_opportunity(post.content, bot).reason in blocked:
            return None, None
        if high_engagement(post.likes, post.replies, post.author_followers):
            style = "ask_permission"
        elif not decision.accepted and mentions_ai(post.content):
            style = "ai_comment"
        else:
            return None, None
        topic = await comment_topic.blocked_topic(post.content)
        if topic is None:
            return None, None
        variant = self._next_variant_for(bot)
        if topic:
            reason = comment_topic.reject_reason(topic)
            self.storage.save_post(
                thread_id=post.thread_id, post_url=post.post_url, author=post.author, content=post.content,
                target_bot=bot, variant=variant, relevance_score=decision.score, ai_analysis=reason,
                suggested_reply="", status="rejected", auto_approved=False,
                post_created_at=post.created_at.isoformat() if post.created_at else None,
                like_count=post.likes, reply_count=post.replies, author_followers=post.author_followers,
                reach=post.reach, keyword=post.keyword or None,
            )
            return None, contextual.ContextDecision(
                "irrelevant", bot, None, False, "", decision.evidence, (), reason, "", decision.score,
            )
        reply, analysis = await GrowthEvaluator.generate_reply(
            post.content, bot, variant, comment_style=style, include_link=False,
        )
        analysis += f" · {comment_topic.PASSED}"
        if not reply.strip() or not qualify_engagement_reply(reply).eligible:
            return None, None
        score = max(decision.score, self.limits.min_relevance, 80)
        pid = self.storage.save_post(
            thread_id=post.thread_id, post_url=post.post_url, author=post.author, content=post.content,
            target_bot=bot, variant=variant, relevance_score=score,
            ai_analysis=analysis, suggested_reply=reply, status="approved", auto_approved=True,
            post_created_at=post.created_at.isoformat() if post.created_at else None,
            like_count=post.likes, reply_count=post.replies, author_followers=post.author_followers,
            reach=post.reach, keyword=post.keyword or None,
        )
        if not pid:
            return None, None
        comment = contextual.ContextDecision(
            "comment", bot, None, False, "comment", decision.evidence, (),
            decision.reason or style, style, score,
        )
        logger.info("Threads: soạn comment %s cho bài %s.", "xin phép quảng cáo" if style == "ask_permission" else "về AI", post.thread_id)
        return pid, comment

    async def ingest_contextual_post(
        self, post: ScannedPost, bot: TargetBot, auto_post_min: Optional[int] = None,
    ) -> tuple[Optional[int], Optional[contextual.ContextDecision], str]:
        """Read once before semantic rejection; keep the scan mission's authorized offer."""
        if self.storage.is_thread_scanned(post.thread_id):
            return None, None, ""
        decision, error = await contextual.analyze_post(post.content, bot)
        if decision is None:
            return None, None, error
        comment_id, comment = await self._comment_on_post(post, bot, decision)
        if comment is not None:  # đã soạn comment, hoặc bài nhạy cảm đã bỏ hẳn
            return comment_id, comment, ""
        variant = self._next_variant_for(bot)
        summary = (
            f"Agent: {decision.decision} · {decision.reason} · cần: {decision.need}"
            f" · điểm phù hợp {decision.score} | lane:{decision.lane}"
        )
        rejected = decision.decision == "irrelevant" or (
            decision.accepted and decision.score < self.limits.min_relevance
        )
        if rejected or not decision.accepted:
            self.storage.save_post(
                thread_id=post.thread_id, post_url=post.post_url, author=post.author, content=post.content,
                target_bot=bot, variant=variant, relevance_score=decision.score,
                ai_analysis=contextual.pack_analysis(summary, decision, post.content), suggested_reply="",
                status="rejected" if rejected else "pending", auto_approved=False,
                post_created_at=post.created_at.isoformat() if post.created_at else None,
                like_count=post.likes, reply_count=post.replies, author_followers=post.author_followers,
                reach=post.reach, keyword=post.keyword or None,
            )
            return None, decision, ""
        asks_link = bool(re.search(
            r"(xin link|cho mình link|link ở|mua ở đâu|chỗ nào|ai biết|xin chỗ|có link|gửi link|ib link|xin app|xin bot|dùng bot|dùng app)",
            post.content, re.IGNORECASE,
        ))
        include_link = decision.decision == "buyer" and (
            bot == TargetBot.AI_STORE or asks_link or random.random() >= 0.15
        )
        reply, analysis = await GrowthEvaluator.generate_reply(
            post.content, bot, variant, reading=decision.reading(), include_link=include_link,
        )
        copy = contextual.copy_check(decision, reply)
        if not copy.eligible:
            analysis += f" | Agent hold: {copy.reason}"
        auto = (
            auto_post_min is not None and decision.score >= auto_post_min
            and bool(reply.strip()) and not analysis.startswith("Fallback") and copy.eligible
        )
        pid = self.storage.save_post(
            thread_id=post.thread_id, post_url=post.post_url, author=post.author, content=post.content,
            target_bot=bot, variant=variant, relevance_score=decision.score,
            ai_analysis=contextual.pack_analysis(f"{analysis} | {summary}", decision, post.content),
            suggested_reply=reply, status="approved" if auto else "pending", auto_approved=auto,
            post_created_at=post.created_at.isoformat() if post.created_at else None,
            like_count=post.likes, reply_count=post.replies, author_followers=post.author_followers,
            reach=post.reach, keyword=post.keyword or None,
        )
        return pid or None, decision, ""

    async def ingest_batch(self, posts: List[ScannedPost]) -> List[int]:
        ingested_ids: List[int] = []
        for p in posts:
            pid = await self.ingest_scanned_post(p)
            if pid:
                ingested_ids.append(pid)
        return ingested_ids

    async def switch_variant(self, post_id: int, new_variant: ABVariant) -> Optional[Dict[str, Any]]:
        """Đổi biến thể và sinh lại câu trả lời bằng AI (AI lỗi → câu mẫu của biến thể mới)."""
        post = self.storage.get_post_by_id(post_id)
        if not post:
            return None
        decision = contextual.decision_from_post(post)
        if contextual.has_context(post.get("ai_analysis") or ""):
            if decision is None or not decision.accepted:
                return post
            reply, analysis = await GrowthEvaluator.generate_reply(
                content=post["content"], bot_type=decision.target_bot, variant=new_variant,
                reading=decision.reading(),
                include_link=decision.decision == "buyer" and "no_link" not in (post.get("ai_analysis") or ""),
            )
            analysis = contextual.pack_analysis(analysis, decision, post["content"])
        else:
            reply, analysis = await GrowthEvaluator.generate_reply(
                content=post["content"],
                bot_type=TargetBot(post["target_bot"]),
                variant=new_variant,
            )
        self.storage.switch_variant(post_id, new_variant, reply, ai_analysis=analysis)
        return self.storage.get_post_by_id(post_id)

    def approve_and_prepare(
        self, post_id: int, override_reply: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        post = self.storage.get_post_by_id(post_id)
        if not post:
            return None
        actual_reply = override_reply or post["suggested_reply"]
        self.storage.update_status(post_id, "approved", actual_reply=actual_reply)
        return self.storage.get_post_by_id(post_id)

    def reject(self, post_id: int, reason: str = "user_rejected") -> bool:
        return self.storage.update_status(post_id, "rejected", error_message=reason)

    def posting_quota(
        self,
        now: Optional[datetime] = None,
        account: Optional[str] = None,
        max_per_day: Optional[int] = None,
        max_per_hour: Optional[int] = None,
    ) -> PostingQuota:
        """Có được đăng reply tiếp theo ngay bây giờ không (theo giới hạn trên web).

        ``account`` (PLAN-167): đếm riêng reply của tài khoản đó; ``max_per_*`` = hạn mức riêng của tài khoản
        (None → hạn mức chung). Không có ``account`` = tổng mọi tài khoản (hiển thị trên web).
        Bên đăng bài PHẢI gọi hàm này trước mỗi lần đăng; ``mark_posted`` chỉ ghi nhận sau khi đã đăng.
        """
        lim = self.limits
        now = now or datetime.now(timezone.utc)
        if account and account == SOCIAL_ACCOUNT:
            # PLAN-201: count canonical ledger events and legacy projections once; unknown
            # history or any unresolved attempt blocks every new public reply.
            per_day = min(20, max(0, lim.max_replies_per_day if max_per_day is None else max_per_day))
            per_hour = min(3, max(0, lim.max_replies_per_hour if max_per_hour is None else max_per_hour))
            try:
                usage = SocialStorage(self.storage.db_path).budget(account, now)
            except (OSError, sqlite3.Error, TypeError, ValueError):
                return PostingQuota(False, "không đọc được sổ gửi công khai", 600, 0, 0)
            hour, day = usage["reply_1h"], usage["reply_24h"]

            def deny_social(reason: str, wait: float) -> PostingQuota:
                return PostingQuota(False, reason, max(int(wait), 1), hour, day)

            if usage["reservations"] or usage["unknown_history"]:
                return deny_social("lần gửi trước chưa xác minh hoặc lịch sử quota không rõ", 600)
            if day >= per_day:
                return deny_social(f"đủ {per_day} reply / 24 giờ", 3600)
            if hour >= per_hour:
                return deny_social(f"đủ {per_hour} reply / giờ", 600)
            last_value = usage["last_public_at"]
            if last_value:
                last = datetime.fromisoformat(last_value.replace("Z", "+00:00"))
                gap = (now - last).total_seconds()
                if gap < lim.min_delay_sec:
                    return deny_social(f"mới đăng {int(gap)}s trước (tối thiểu {lim.min_delay_sec}s)", lim.min_delay_sec - gap)
            return PostingQuota(True, "", 0, hour, day)
        per_day = lim.max_replies_per_day if max_per_day is None else max_per_day
        per_hour = lim.max_replies_per_hour if max_per_hour is None else max_per_hour
        # Tính cả lượt chưa xác minh (PLAN-271); chặn 30 phút của PLAN-261 vẫn giữ riêng ở ``unsettled_replies``.
        hour = self.storage.count_sent_since(now - timedelta(hours=1), account=account)
        day = self.storage.count_sent_since(now - timedelta(days=1), account=account)

        def deny(reason: str, wait: float) -> PostingQuota:
            return PostingQuota(False, reason, max(int(wait), 1), hour, day)

        if day >= per_day:
            return deny(f"đủ {per_day} reply / 24 giờ", 3600)
        if hour >= per_hour:
            return deny(f"đủ {per_hour} reply / giờ", 600)
        last = self.storage.last_sent_at(account=account)
        if last is not None:
            gap = (now - last).total_seconds()
            if gap < lim.min_delay_sec:
                return deny(f"mới đăng {int(gap)}s trước (tối thiểu {lim.min_delay_sec}s)", lim.min_delay_sec - gap)
        return PostingQuota(True, "", 0, hour, day)

    def next_delay_sec(self) -> int:
        """Thời gian chờ ngẫu nhiên giữa hai reply (giữa min và max trên web)."""
        lim = self.limits
        return random.randint(lim.min_delay_sec, max(lim.min_delay_sec, lim.max_delay_sec))

    def mark_posted(self, post_id: int, reply_url: Optional[str] = None, account: Optional[str] = None,
                    actual_reply: Optional[str] = None) -> bool:
        return self.storage.update_status(post_id, "posted", reply_url=reply_url, account=account,
                                          actual_reply=actual_reply)

    def mark_failed(self, post_id: int, error: str, account: Optional[str] = None) -> bool:
        return self.storage.update_status(post_id, "failed", error_message=error[:500], account=account)

    def get_ab_summary(self) -> Dict[str, Any]:
        return self.storage.get_ab_stats()

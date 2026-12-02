"""Worker Threads Growth (PM2 ``Threads_Growth``, PLAN-158): quét Threads theo từ khóa → AI viết reply →
tự đăng bài đủ điểm trong hạn mức; bài điểm thấp hơn chờ duyệt (web / Telegram).

Mỗi nhịp (``TICK_SEC``):
- ``growth.enabled`` tắt hoặc chưa đăng nhập → nghỉ.
- Tới hạn ``growth.scan_interval_min`` → vòng quét (mở trình duyệt, tìm từng từ khóa, đóng trình duyệt) → nhận bài.
- Có bài ``approved`` + còn hạn mức → mở trình duyệt đăng lần lượt, giãn cách ngẫu nhiên.
Checkpoint / mất đăng nhập → tự tắt ``growth.enabled`` + báo Telegram; không thử vượt.

Chạy tay một vòng: ``python -m app.features.threads.growth.worker --once``.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import logging
import os
import random
import re
import signal
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from functools import partial
from typing import Callable, Dict, List, Optional
from urllib.parse import urlsplit

from app.core import settings
from app.core.database.core import SessionLocal
from app.features.threads.adapter import ThreadsSessionInvalidError
from app.features.threads.growth import content, contextual, conversation, conversions, dm_agent, editorial, notify, social_storage
from app.features.threads.growth import session as growth_session
from app.features.threads.growth.browser import GrowthBrowser, posts_from_payload, relation_parent
from app.features.threads.growth.acquisition import (
    matched_product,
    qualify_opportunity,
    qualify_reply,
    qualify_reply_copy,
)
from app.features.threads.growth.catalog import sellable
from app.features.threads.growth.customer_agents import CustomerAgentStatus
from app.features.threads.growth.dm import DmBrowser
from app.features.threads.growth.config import (
    ACCOUNTS,
    CASHBOT_ZALO_URL,
    DEFAULT_ACCOUNT,
    ABVariant,
    AccountRole,
    TargetBot,
    WorkerConfig,
    account_for_profile,
    channel_url,
    load_account_roles,
    load_profiles,
    load_worker_config,
    pilot_active,
    pilot_adopted,
    save_account_role,
    social_post_slots,
    variant_url,
)
from app.features.threads.growth.evaluator import link_for
from app.features.threads.growth.public_actions import PublicationGate, PublicActionPublisher
from app.features.threads.growth.runner import GrowthRunner
from app.features.threads.growth.scanner import ScannedPost, ThreadsScanner, is_vietnamese
from app.features.threads.growth.search_strategy import plan_social_sources
from app.features.threads.growth.search_strategy import plan_searches
from app.features.threads.growth.social_storage import SocialStorage
from app.utils.logger import setup_shared_logger

logger = logging.getLogger("threads_growth")

_DETAIL_LOGS = {
    "app.features.threads.adapter": (
        "ThreadsAdapter: Opening persistent context",
        "ThreadsAdapter: Loaded cached authenticated handle",
        "ThreadsAdapter: Session opened successfully.",
    ),
    "app.adapters.common.session": ("%s: launch_persistent headless=",),
    "app.features.threads.growth.browser": ("growth.search ",),
    "app.features.threads.growth.runner": ("AI read thread ",),
}


class _GrowthDetailFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if (record.levelno == logging.INFO and isinstance(record.msg, str)
                and record.msg.startswith(_DETAIL_LOGS.get(record.name, ()))):
            record.levelno = logging.DEBUG
            record.levelname = "DEBUG"
        return True


def _setup_growth_detail_logging() -> None:
    """Chỉ process Growth: giữ chi tiết trong file DEBUG, bớt ồn ở log INFO."""
    for name in _DETAIL_LOGS:
        detail_logger = logging.getLogger(name)
        if not any(isinstance(item, _GrowthDetailFilter) for item in detail_logger.filters):
            detail_logger.addFilter(_GrowthDetailFilter())


TICK_SEC = 60
FOLLOWUP_EVERY = timedelta(minutes=20)   # nhịp kiểm người hỏi lại
FOLLOWUP_RECHECK = timedelta(hours=3)    # mỗi reply của mình kiểm lại tối đa 3 giờ / lần
FOLLOWUP_PAGES = 6                       # số reply của mình mở mỗi nhịp
DM_EVERY = timedelta(minutes=10)         # PLAN-171: nhịp đọc hộp tin nhắn riêng
OWN_POST_WINDOW = timedelta(hours=2)     # khung giờ đăng bài riêng còn hiệu lực bao lâu
OWN_POST_RETRY = timedelta(minutes=15)   # AI lỗi → thử lại trong khung
REWRITE_EVERY = timedelta(minutes=30)    # thử cho AI viết lại bài đang dùng câu mẫu
# 06/11: Playwright treo ngay sau khi mở trình duyệt (16 phút không một dòng log, mọi lệnh đều có timeout 60s) — PM2 không
# biết để restart. Mọi vòng lặp của worker đều đi qua ``sleep`` → hẹn giờ lại ở đó; quá WATCHDOG_SEC không sleep = treo.
# 17/11: quét 2 acc + AI đọc bài thường >20 phút → watchdog 20' cắt giữa vòng. Nới 40'.
WATCHDOG_SEC = 40 * 60


def _hung(signum, frame) -> None:  # noqa: ARG001
    logger.error("growth: worker không tiến triển %s phút — thoát để PM2 khởi động lại", WATCHDOG_SEC // 60)
    os._exit(3)


def poke_watchdog() -> None:
    """Gia hạn chống treo giữa các bước dài (AI ingest / đăng) — không sleep."""
    try:
        signal.alarm(WATCHDOG_SEC)
    except Exception:
        pass


def watchdog_sleep(seconds: float) -> None:
    """``time.sleep`` có hẹn giờ chống treo (chỉ dùng khi chạy thật, không dùng trong test)."""
    signal.alarm(int(seconds) + WATCHDOG_SEC)
    time.sleep(seconds)
    signal.alarm(WATCHDOG_SEC)


_DEAD_BROWSER_HINTS = ("has been closed", "browser has disconnected", "target closed")
_PUBLIC_URL = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_BARE_DOMAIN = re.compile(r"(?<![\w.])[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}\b", re.IGNORECASE)


def _public_links_allowed(text: str, allowed: set[str]) -> bool:
    urls = [match.rstrip(".,;:!?)…") for match in _PUBLIC_URL.findall(text)]
    return len(urls) <= 1 and all(url in allowed for url in urls) and not _BARE_DOMAIN.search(
        _PUBLIC_URL.sub("", text)
    )


def _browser_matches_account(browser: GrowthBrowser, account: str) -> bool:
    identify = getattr(browser, "own_handle", None)
    handle = identify() if identify else None
    return not handle or handle.lower() == ACCOUNTS[account].handle.lower()


def _reply_permalink(url: str) -> Optional[tuple[str, str]]:
    """Chỉ permalink HTTPS thật của Threads, không nhận URL chứa một URL giả bên trong."""
    parts = urlsplit(url or '')
    if parts.scheme != 'https' or parts.netloc.lower() not in (
        'threads.com', 'www.threads.com', 'threads.net', 'www.threads.net',
    ):
        return None
    parsed = ThreadsScanner.parse_post_url(url)
    if parsed and parts.path.rstrip('/') == f'/@{parsed[0]}/post/{parsed[1]}':
        return parsed
    return None


def _reply_proof_url(post: Dict, account: str, text: str, proof: Dict) -> Optional[str]:
    """Permalink riêng lẻ / text prefix không chứng minh một reply đã tới đúng bài cha."""
    target = _reply_permalink(post.get('post_url') or '')
    reply = _reply_permalink(proof.get('post_url') or '')
    expected = ACCOUNTS[account].handle.lower().lstrip('@')
    full_text = ' '.join((text or '').split())
    if (not target or not reply or reply[1] == target[1] or reply[0].lower() != expected
            or str(proof.get('author') or '').lower().lstrip('@') != expected
            or not full_text or ' '.join(str(proof.get('content') or '').split()) != full_text
            or proof.get('parent_code') != target[1] or proof.get('parent_source') != 'reply_relation'):
        return None
    return ThreadsScanner.canonical_post_url(proof['post_url'])


def _confirmed_reply_url(browser: GrowthBrowser, post: Dict, account: str, text: str,
                         proof: Optional[Dict] = None, *, recover: bool = False) -> Optional[str]:
    if proof:
        confirmed = _reply_proof_url(post, account, text, proof)
        if confirmed:
            return confirmed
    target = _reply_permalink(post.get('post_url') or '')
    if not target or not text:
        return None
    if recover:
        # Hàm sẵn có chỉ tìm ứng viên / tải profile. Không tin kết quả fuzzy hay DOM-only của nó.
        browser._find_own_post(text, strict=True)
    payloads = [*browser._payloads, *browser._embedded_payloads(wide=True, strict=True)]
    for payload in payloads:
        for candidate in posts_from_payload(payload, '', keep_closed=True):
            confirmed = _reply_proof_url(post, account, text, {
                'author': candidate.author, 'content': candidate.content, 'post_url': candidate.post_url,
                'parent_code': relation_parent(payloads, candidate.author, candidate.thread_id, target[1]),
                'parent_source': 'reply_relation',
            })
            if confirmed:
                return confirmed
    return None


def browser_dead(exc: BaseException) -> bool:
    """Chromium đã chết (bị diệt / crash) — mọi thao tác sau đều lỗi, phải dừng vòng chứ không đánh lỗi từng bài."""
    text = str(exc).lower()
    return any(h in text for h in _DEAD_BROWSER_HINTS)


def _parse_ts(ts: Optional[str]) -> Optional[datetime]:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@dataclass
class CycleReport:
    scanned: int = 0
    ingested: int = 0
    auto: int = 0
    pending: int = 0
    posted: int = 0
    failed: int = 0
    quota_note: str = ""
    errors: List[str] = field(default_factory=list)
    posted_items: List[Dict] = field(default_factory=list)
    own_posts: List[Dict] = field(default_factory=list)
    followups: List[Dict] = field(default_factory=list)
    dms: List[Dict] = field(default_factory=list)  # PLAN-171
    rewritten: int = 0
    customers: Optional[Dict] = None
    opportunities_reviewed: int = 0
    opportunities_blocked: int = 0
    queue_replies_blocked: int = 0
    dm_checks: int = 0
    followup_checks: int = 0
    support_handoffs: int = 0
    buyer_opportunities: int = 0
    help_opportunities: int = 0
    buyer_replies_sent: int = 0
    help_replies_sent: int = 0
    social_candidates: int = 0
    social_drafts: int = 0
    social_posted: int = 0
    social_held: int = 0
    keyword_stats: Dict[str, Dict[str, int]] = field(default_factory=dict)
    _keyword_seen: set[tuple[str, str, str]] = field(default_factory=set, repr=False)
    _held_ids: set[int] = field(default_factory=set, repr=False)

    def hold_reply(self, post_id: int) -> None:
        self._held_ids.add(post_id)
        self.queue_replies_blocked = len(self._held_ids)

    def count_keyword(self, keyword: Optional[str], stage: str, thread_id: str) -> None:
        """Đếm bài duy nhất theo keyword/bước trong vòng; khóa rỗng là nguồn chưa biết, không phải khách."""
        stages = ("found", "qualified", "ingested", "posted")
        if stage not in stages:
            raise ValueError("unknown keyword measurement stage")
        key = keyword or ""
        seen = (stage, key, str(thread_id))
        if seen in self._keyword_seen:
            return
        self._keyword_seen.add(seen)
        counts = self.keyword_stats.setdefault(key, dict.fromkeys(stages, 0))
        counts[stage] += 1

    @property
    def acted(self) -> bool:
        return bool(self.posted or self.failed or self.own_posts or self.followups or self.social_posted
                    or any(d["action"] != "skip" for d in self.dms))

    def as_dict(self) -> Dict:
        return {**{k: v for k, v in self.__dict__.items() if not k.startswith("_")},
                "errors": list(self.errors), "posted_items": list(self.posted_items),
                "own_posts": list(self.own_posts), "followups": list(self.followups), "dms": list(self.dms)}

    def log_text(self) -> str:
        sent = sum(event.get("sent") is True for event in self.dms)
        dm_failed = sum(event.get("action") == "failed" for event in self.dms)
        parts = [
            f"nhận {self.scanned} lượt bài để lọc; nhận {self.ingested} bài để xử lý trả lời; đăng {self.posted} câu trả lời mới",
            f"hộp tin: kiểm tra {self.dm_checks} lượt, gửi {sent} tin",
            f"hỏi lại: kiểm tra {self.followup_checks} trả lời cũ, trả lời thêm {len(self.followups)} lượt",
            f"bài riêng: đăng {len(self.own_posts)} bài",
        ]
        if self.social_candidates or self.social_drafts or self.social_posted or self.social_held:
            parts.append(f"social: {self.social_candidates} bài đọc, {self.social_drafts} bản nháp, "
                         f"{self.social_posted} lượt đã xác minh, {self.social_held} lượt đang giữ")
        if self.quota_note:
            parts.append(f"tạm chờ: {self.quota_note}")
        if self.support_handoffs or any(event.get("action") in ("handoff", "handoff_more", "failed") for event in self.dms):
            parts.append("có cuộc trò chuyện cần chủ shop xử lý")
        if dm_failed:
            parts.append(f"gửi tin nhắn chưa thành công {dm_failed} lượt")
        if self.failed or self.errors:
            parts.append(f"đăng chưa thành công {self.failed} lượt; ghi nhận {len(self.errors)} cảnh báo")
        elif not dm_failed:
            parts.append("chưa ghi nhận lỗi trong lượt này")
        return " | ".join(parts)


def in_quiet_hours(now: datetime, spec: str) -> bool:
    """``spec`` «00:30-06:30» theo giờ VN (qua nửa đêm được, vd «23:30-06:00»); rỗng / sai dạng → không nghỉ."""
    try:
        start, end = ((int(h) * 60 + int(m)) for h, m in (part.strip().split(":") for part in spec.split("-")))
    except (ValueError, AttributeError):
        return False
    vn = now.astimezone(content.ICT)
    minute = vn.hour * 60 + vn.minute
    return start <= minute < end if start <= end else (minute >= start or minute < end)


def _run_async(coro):
    """Chạy coroutine từ trong khối trình duyệt Playwright (đã có event loop chạy ở luồng này → asyncio.run() lỗi).

    Lỗi 10–12/11: mỗi lần có người trả lời reply của mình, vòng worker văng «asyncio.run() cannot be called from a
    running event loop» (240 / 378 vòng) → không ai được trả lời lại, bảng followups = 0, tài khoản sau trong vòng
    bị bỏ lượt. Chạy ở luồng riêng có loop riêng."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


class GrowthWorker:
    def __init__(
        self,
        runner: Optional[GrowthRunner] = None,
        browser_factory: Callable[[str], GrowthBrowser] = GrowthBrowser,
        db_factory=SessionLocal,
        notifier=notify,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        agent_status: Optional[CustomerAgentStatus] = None,
    ):
        self.runner = runner or GrowthRunner()
        self.browser_factory = browser_factory
        self.db_factory = db_factory
        self.notify = notifier
        self.sleep = sleep
        self.now = now
        self.last_scan: Optional[datetime] = None
        self.last_followup: Dict[str, datetime] = {}   # theo tài khoản (PLAN-167)
        self.last_dm: Dict[str, datetime] = {}         # theo tài khoản (PLAN-171)
        self.last_rewrite: Optional[datetime] = None
        self.own_retry_at: Dict[str, datetime] = {}    # theo tài khoản
        self.agent_status = agent_status
        self.queue_offsets: Dict[str, int] = {}
        self.search_rounds: Dict[str, int] = {}
        self._agent_cfg = None
        self._agent_roles: Dict[str, AccountRole] = {}
        self._agent_report: Optional[CycleReport] = None

    def _publish_agents(self, phase: str, report: Optional[CycleReport] = None,
                        error_type: Optional[str] = None, active_role: Optional[str] = None) -> None:
        if self.agent_status is None or self._agent_cfg is None:
            return
        try:
            self.agent_status.update(
                phase=phase, now=self.now(), cfg=self._agent_cfg, roles=self._agent_roles,
                report=report, last_scan=self.last_scan, last_dm=self.last_dm,
                last_followup=self.last_followup, error_type=error_type, active_role=active_role,
            )
        except Exception as exc:
            logger.warning("customer-agent status update failed (%s)", type(exc).__name__)

    # ── tiện ích ───────────────────────────────────────────────
    def _profile_path(self, account: str = DEFAULT_ACCOUNT) -> Optional[str]:
        with self.db_factory() as db:
            st = growth_session.status(db, account)
        if not st.ready:
            logger.info("growth: @%s chưa đăng nhập Threads (%s) — nghỉ", ACCOUNTS[account].handle, st.login_status)
            return None
        if growth_session.profile_locked(growth_session.profile_dir(account)):
            logger.info("growth: profile @%s đang mở (cửa sổ đăng nhập?) — nghỉ", ACCOUNTS[account].handle)
            return None
        return st.profile_path

    def _disable(self, reason: str, account: str = DEFAULT_ACCOUNT) -> None:
        """Checkpoint / mất đăng nhập → chỉ tắt tài khoản đó (PLAN-167); tài khoản khác chạy tiếp."""
        handle = ACCOUNTS[account].handle
        logger.error("growth: @%s checkpoint / mất đăng nhập → tự tắt tài khoản này: %s", handle, reason)
        try:
            save_account_role(account, {"enabled": False})
        except OSError as exc:  # không ghi được file vai → tắt cả kéo khách cho an toàn
            logger.error("growth: không ghi được vai %s (%s) — tắt cả kéo khách", account, exc)
            with self.db_factory() as db:
                settings.upsert_setting(db, "growth.enabled", "false", updated_by="threads_growth_worker")
        with self.db_factory() as db:
            growth_session.mark(db, False, reason, account=account)
        self.notify.send(self.notify.checkpoint_text(f"@{handle}: {reason}"))

    def _fresh(self, post: ScannedPost, cfg: WorkerConfig) -> bool:
        if cfg.top_level_only and post.is_reply:
            return False
        if cfg.vietnamese_only and not is_vietnamese(post.content):
            return False
        if self.runner.storage.is_thread_scanned(post.thread_id):
            return False
        if post.created_at and post.created_at < self.now() - timedelta(hours=cfg.max_post_age_hours):
            return False
        if post.reach < cfg.min_reach:
            return False
        if cfg.author_cooldown_days and self.runner.storage.replied_author_since(
            post.author, self.now() - timedelta(days=cfg.author_cooldown_days)
        ):
            return False
        return True

    # ── quét ───────────────────────────────────────────────────
    def scan(self, profile_path: str, cfg: WorkerConfig, report: CycleReport,
             bots: Optional[set] = None,
             after_keyword: Optional[Callable[[], None]] = None) -> List[tuple[ScannedPost, TargetBot]]:
        """Quét từ khóa của các bot ``bots`` (bot mà ít nhất một tài khoản đang bật phục vụ); None = mọi bot."""
        found: Dict[str, tuple[ScannedPost, TargetBot]] = {}
        authors: set[str] = set()  # mỗi vòng tối đa 1 bài / tác giả (cooldown chỉ thấy bài đã lưu)
        turn = self.search_rounds.get(profile_path, 0)
        jobs = plan_searches(load_profiles(), bots, turn=turn,
                             cap=cfg.max_searches_per_scan, search_top=cfg.search_top)
        self.search_rounds[profile_path] = turn + 1
        consecutive_errors = 0
        handle = ACCOUNTS[account_for_profile(profile_path)].handle
        logger.info("Threads — @%s: bắt đầu tìm bài với %d lượt tìm từ khóa.", handle, len(jobs))
        for bot, kw, top in jobs:
            posts = None
            logger.info("Threads — @%s: đang tìm «%s»%s.", handle, kw, " ở mục Hàng đầu" if top else "")
            with self.browser_factory(profile_path) as browser:
                try:
                    posts = browser.search_recent(kw, limit=cfg.posts_per_keyword, top=top)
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
                for p in posts:
                    report.count_keyword(kw, "found", p.thread_id)
                    author = (p.author or "").lower()
                    if p.thread_id not in found and author not in authors and self._fresh(p, cfg):
                        found[p.thread_id] = (replace(p, keyword=kw), bot)
                        authors.add(author)
                self.sleep(random.uniform(4, 9))
            if after_keyword is not None:
                after_keyword()
        return list(found.values())

    def _between_keywords(self, profile_path: str, cfg: WorkerConfig, report: CycleReport,
                          account: str, role: AccountRole) -> None:
        """Browser quét đã đóng; các tác vụ giữ nguyên interval và hạn mức riêng."""
        if role.dm:
            self.dm_inbox(profile_path, report, account=account)
        self.post_queue(profile_path, report, account=account, role=role)
        self.followups(profile_path, cfg, report, account=account)

    def ingest(self, items: List[tuple[ScannedPost, TargetBot]], cfg: WorkerConfig, report: CycleReport) -> None:
        logger.info("Threads: có %d bài chuyển sang bước đánh giá nội dung.", len(items))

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
                         "irrelevant": "không phù hợp", "uncertain": "cần xem thêm"}[decision.decision]
                logger.info("Threads: agent đánh giá bài %s — %s (%s).",
                            post.thread_id, label, decision.reason)
                if not decision.accepted or decision.score < self.runner.limits.min_relevance:
                    report.opportunities_blocked += 1
                    continue
                report.count_keyword(post.keyword, "qualified", post.thread_id)
                if decision.decision == "help":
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

    # ── đăng ───────────────────────────────────────────────────
    def _queue_copy_allowed(self, post: Dict, account: str) -> bool:
        text = post.get("actual_reply") or post.get("suggested_reply") or ""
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
            allowed.add(CASHBOT_ZALO_URL)
        return _public_links_allowed(text, allowed)

    def _reject_financial_copy(self, post: Dict) -> bool:
        text = post.get("actual_reply") or post.get("suggested_reply") or ""
        if (post.get("target_bot") == TargetBot.CASHBOT.value
                and qualify_reply_copy(TargetBot.CASHBOT, text).reason == "unsupported_financial_product"):
            self.runner.reject(post["id"], "unsupported_financial_product")
            logger.info("Threads: bỏ câu trả lời #%s vì nhắc tới sản phẩm tài chính ngoài phạm vi.", post["id"])
            return True
        return False

    def _eligible_queue(self, account: str, role: AccountRole, report: CycleReport) -> List[Dict]:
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
                if self._reject_financial_copy(post):
                    rejected += 1
                    continue
                if not self._queue_copy_allowed(post, account):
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
        if account == "us28qt" and pilot_adopted(cfg):
            self.publish_social_actions(profile_path, cfg, report, account, role)
            return
        storage = self.runner.storage

        def hold_unsettled():
            report.quota_note = f"@{ACCOUNTS[account].handle}: chờ xác minh lần gửi trước"

        def quota_now():
            return self.runner.posting_quota(self.now(), account=account,
                                             max_per_day=role.max_per_day, max_per_hour=role.max_per_hour)

        unsettled = storage.unsettled_replies(account)
        submitting = [post for post in unsettled if post["status"] == "submitting"]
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
        cfg = load_worker_config()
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
            if storage.unsettled_replies(account):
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
                lane = decision.lane if decision else qualify_opportunity(post["content"], post["target_bot"]).lane
                if lane not in ("help_first", "engagement") and "no_link" not in (post.get("ai_analysis") or ""):
                    text = link_for(text, post["target_bot"], post["variant"], account)
                    bot = TargetBot(post["target_bot"])
                    allowed = {variant_url(bot, ABVariant(post["variant"]), account)}
                    if bot == TargetBot.CASHBOT:
                        allowed.add(CASHBOT_ZALO_URL)
                    if not _public_links_allowed(text, allowed):
                        report.hold_reply(post["id"])
                        continue
                def before_submit():
                    # Sau link_for: commit đúng text cuối cùng + account trước mọi thao tác gửi.
                    if not storage.begin_submission(post["id"], text, account):
                        raise RuntimeError("không lưu được trạng thái trước khi gửi — giữ hàng chờ")

                try:
                    proof: Dict = {}
                    browser.reply(post["post_url"], text, before_submit=before_submit, proof=proof)
                    url = _confirmed_reply_url(browser, post, account, text, proof)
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
                except Exception as exc:
                    # DB là nguồn xác định fence, kể cả persist xong rồi callback bị ngắt.
                    if storage.unsettled_replies(account):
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

    # ── bài riêng (PLAN-159) ───────────────────────────────────
    def _own_post_slot(self, cfg: WorkerConfig, account: str = DEFAULT_ACCOUNT) -> Optional[str]:
        """Khung giờ đang tới lượt mà chưa đăng: ``"2026-11-06 20:15"`` — lệch ngẫu nhiên cố định 0–25 phút / khung.

        Tài khoản khác @us28qt có tiền tố: ``"anlinh 2026-11-06 20:15"`` (mỗi tài khoản một bài mỗi khung).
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

    def _social_receipt_valid(self, action: Dict, role: AccountRole) -> bool:
        receipt = action.get("receipt") or {}
        kind = receipt.get("kind")
        try:
            if kind == "conversation":
                record = receipt["conversation_draft"]
                expected = {key: record[key] for key in ("context_sha256", "voice_sha256", "policy_sha256", "draft_sha256")}
                context = dict(receipt["context"])
                context["allowed_bots"] = tuple(role.bots)
                context["turns"] = tuple(context.get("turns", ()))
                context["turn_speakers"] = tuple(context.get("turn_speakers", ()))
                return expected == action["bindings"] and conversation.revalidate_draft(
                    record, receipt["root"], text=action["text"], **context,
                )
            if kind == "editorial":
                record = dict(receipt["editorial_draft"])
                record["source_ids"] = tuple(record.get("source_ids", ()))
                draft = editorial.EditorialDraft(**record)
                return draft.bindings == action["bindings"] and editorial.revalidate_editorial(
                    draft, allowed_bots=tuple(role.bots),
                )
        except (KeyError, TypeError, ValueError, AttributeError):
            return False
        return False

    def publish_social_actions(self, profile_path: str, cfg: WorkerConfig, report: CycleReport,
                               account: str, role: AccountRole) -> None:
        if account != "us28qt" or not role.enabled or not pilot_active(cfg, self.now()):
            return
        store = SocialStorage(self.runner.storage.db_path)
        try:
            actions = store.list_actions(account, states=("approved",), limit=20)
        except (OSError, sqlite3.Error, ValueError):
            report.quota_note = "sổ public-action chưa sẵn sàng; giữ mọi lượt gửi"
            report.social_held += 1
            return
        if not actions:
            return
        try:
            with self.browser_factory(profile_path) as browser:
                if not _browser_matches_account(browser, account):
                    report.errors.append("Threads profile identity mismatch")
                    return
                publisher = PublicActionPublisher(store, now=self.now)
                for index, action in enumerate(actions):
                    lane = action["lane"]
                    is_original = lane == "original"
                    feature_enabled = cfg.editorial_enabled if is_original else cfg.social_enabled
                    target_bot = action.get("target_bot")
                    role_allowed = (role.own_posts if is_original else role.enabled)
                    if target_bot is not None:
                        role_allowed = role_allowed and role.serves(target_bot)
                    if not feature_enabled or not role_allowed:
                        report.social_held += 1
                        continue

                    def preflight(current: Dict, *, original=is_original) -> PublicationGate:
                        current_cfg = load_worker_config()
                        current_role = load_account_roles().get(account)
                        active = pilot_active(current_cfg, self.now())
                        enabled = (current_cfg.enabled and
                                   (current_cfg.editorial_enabled if original else current_cfg.social_enabled))
                        allowed = bool(current_role and current_role.enabled)
                        if original:
                            allowed = allowed and bool(current_role and current_role.own_posts)
                        if current.get("target_bot") is not None:
                            allowed = allowed and bool(current_role and current_role.serves(current["target_bot"]))
                        quiet = not in_quiet_hours(self.now(), current_cfg.quiet_hours)
                        valid = bool(current_role and self._social_receipt_valid(current, current_role))
                        reason = "verified" if active and enabled and allowed and quiet and valid else "social_preflight"
                        return PublicationGate(
                            allowed=active and enabled and allowed and quiet and valid,
                            bindings=current["bindings"], identity_account=account,
                            role_allowed=allowed, enabled=enabled, quiet=quiet, reason=reason,
                        )

                    result = publisher.publish(
                        action["action_key"], browser, account=account, bindings=action["bindings"],
                        identity_account=account, role_allowed=role_allowed, enabled=feature_enabled,
                        quiet=not in_quiet_hours(self.now(), cfg.quiet_hours),
                        min_spacing_seconds=self.runner.limits.min_delay_sec,
                        target_url=(action.get("receipt") or {}).get("target_url"), preflight=preflight,
                    )
                    if result.status == "posted":
                        report.social_posted += 1
                        if is_original:
                            report.own_posts.append({"kind": "editorial", "url": result.url,
                                                     "action_key": action["action_key"], "account": account})
                        else:
                            report.followups.append({"url": result.url, "action_key": action["action_key"],
                                                     "bot": target_bot, "account": account})
                    elif result.status in {"unconfirmed", "held"}:
                        report.social_held += 1
                        report.quota_note = f"@{ACCOUNTS[account].handle}: {result.reason}"
                        if result.reason in {"unsettled", "result_persist_failed"}:
                            break
                    elif result.status == "failed_before_submit":
                        report.social_held += 1
                    if index < len(actions) - 1 and result.status == "posted":
                        self.sleep(self.runner.next_delay_sec())
        except ThreadsSessionInvalidError:
            raise
        except Exception as exc:
            if browser_dead(exc):
                return
            report.errors.append("social action publisher failed: " + type(exc).__name__)

    def scan_social(self, profile_path: str, cfg: WorkerConfig, report: CycleReport,
                    role: AccountRole, account: str = "us28qt") -> None:
        if (account != "us28qt" or not role.enabled or not cfg.social_enabled
                or not pilot_active(cfg, self.now())):
            return
        store = SocialStorage(self.runner.storage.db_path)
        try:
            known = store.list_actions(account, states=tuple(sorted(social_storage.STATES)), limit=200)
        except (OSError, sqlite3.Error, ValueError):
            report.quota_note = "sổ social draft chưa sẵn sàng"
            report.social_held += 1
            return
        seen_roots = {item.get("root_thread") for item in known if item.get("root_thread")}
        turn_key = "social:" + account
        turn = self.search_rounds.get(turn_key, 0)
        sources = plan_social_sources(turn=turn, max_sources=cfg.social_max_sources_per_scan)
        self.search_rounds[turn_key] = turn + 1
        candidates: Dict[str, ScannedPost] = {}
        limit = max(0, min(10, cfg.social_max_candidates_per_scan))
        for kind, query in sources:
            if len(candidates) >= limit:
                break
            try:
                with self.browser_factory(profile_path) as browser:
                    if not _browser_matches_account(browser, account):
                        report.errors.append("Threads profile identity mismatch")
                        return
                    rows = (browser.search_recent(query, limit=min(10, limit), top=False)
                            if kind == "search" else browser.read_feed(limit=min(10, limit), max_scrolls=1))
            except ThreadsSessionInvalidError:
                raise
            except Exception as exc:
                if browser_dead(exc):
                    report.errors.append("social scan browser stopped")
                    return
                report.errors.append("social scan source failed: " + type(exc).__name__)
                continue
            for post in rows or []:
                report.scanned += 1
                report.social_candidates += 1
                if post.thread_id in candidates or post.thread_id in seen_roots:
                    continue
                if not self._fresh(post, cfg):
                    continue
                candidates[post.thread_id] = replace(post, keyword=query or "newsfeed")
                if len(candidates) >= limit:
                    break
            self.sleep(random.uniform(4, 9))
        drafts = 0
        for post in list(candidates.values())[:limit]:
            if drafts >= max(0, min(3, cfg.social_max_drafts_per_scan)):
                break
            media_required = post.media_presence is not False
            media_state = "none" if not media_required else "unknown"
            context = {
                "account": account, "root_thread": post.thread_id, "parent_thread": post.thread_id,
                "allowed_bots": tuple(role.bots), "media_state": media_state,
                "media_required": media_required, "media_text": "", "incoming": "", "turns": (),
                "incoming_speaker": "root_author", "turn_speakers": (),
            }
            draft, error = _run_async(conversation.plan_conversation(
                post.content, account=account, root_thread=post.thread_id, parent_thread=post.thread_id,
                allowed_bots=tuple(role.bots), media_state=media_state, media_required=media_required,
                incoming_speaker="root_author",
            ))
            if not draft or not draft.sendable:
                report.social_held += 1
                if error:
                    logger.info("Threads social candidate held (%s)", error)
                continue
            receipt = {"kind": "conversation", "root": post.content, "context": context,
                       "target_url": post.post_url, "conversation_draft": draft.to_dict()}
            action_key = "opener:" + hashlib.sha256(
                f"{account}:{post.thread_id}:{draft.draft_sha256}".encode("utf-8")
            ).hexdigest()
            try:
                store.create_action(
                    action_key, account=account, lane="opener", text=draft.text,
                    bindings={"context_sha256": draft.context_sha256, "voice_sha256": draft.voice_sha256,
                              "policy_sha256": draft.policy_sha256, "draft_sha256": draft.draft_sha256},
                    root_thread=post.thread_id, parent_thread=post.thread_id, target_bot=draft.target_bot,
                    receipt=receipt, now=self.now(),
                )
                drafts += 1
                report.social_drafts += 1
            except (OSError, sqlite3.Error, TypeError, ValueError) as exc:
                report.social_held += 1
                report.errors.append("social draft persist failed: " + type(exc).__name__)
                break

    def _draft_editorial_actions(self, cfg: WorkerConfig, report: CycleReport,
                                 account: str, role: AccountRole) -> None:
        if (account != "us28qt" or not role.enabled or not role.own_posts
                or not cfg.editorial_enabled or not pilot_active(cfg, self.now())):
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
        now_vn = self.now().astimezone(social_storage.ICT)
        drafts = 0
        for hhmm in social_post_slots(cfg):
            slot = f"{now_vn.date().isoformat()} {hhmm}"
            if slot in occupied or drafts >= max(0, min(3, cfg.social_max_drafts_per_scan)):
                continue
            candidate = {"lane": "original", "slot": slot}
            if not PublicActionPublisher._slot_due(candidate, self.now()):
                continue
            idea = editorial.pick_idea(slot, used_keys=used, allowed_bots=tuple(role.bots))
            draft, error = _run_async(editorial.generate_editorial(
                idea, account=account, allowed_bots=tuple(role.bots),
            ))
            if not draft:
                report.social_held += 1
                if error:
                    logger.info("Threads editorial draft held (%s)", error)
                continue
            receipt = {"kind": "editorial", "editorial_draft": asdict(draft)}
            action_key = "original:" + hashlib.sha256(
                f"{account}:{slot}:{draft.bindings['draft_sha256']}".encode("utf-8")
            ).hexdigest()
            try:
                store.create_action(
                    action_key, account=account, lane="original", text=draft.text,
                    bindings=draft.bindings, slot=slot, receipt=receipt, now=self.now(),
                )
                occupied.add(slot)
                used.add(idea.key)
                drafts += 1
                report.social_drafts += 1
            except (OSError, sqlite3.Error, TypeError, ValueError) as exc:
                report.social_held += 1
                report.errors.append("editorial draft persist failed: " + type(exc).__name__)
                break

    def post_own(self, profile_path: str, cfg: WorkerConfig, report: CycleReport, account: Optional[str] = None) -> None:
        account = account or account_for_profile(profile_path)
        if account == "us28qt" and pilot_adopted(cfg):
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
        try:
            with self.browser_factory(profile_path) as browser:
                url = browser.create_post(draft.text)
        except ThreadsSessionInvalidError:
            raise
        except Exception as exc:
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

    # ── trả lời người hỏi lại (PLAN-159) ───────────────────────
    def followups(self, profile_path: str, cfg: WorkerConfig, report: CycleReport, account: Optional[str] = None) -> None:
        """Mở reply của CHÍNH tài khoản này (đúng profile mới thấy ai trả lời mình), hạn mức trả lời lại riêng."""
        account = account or account_for_profile(profile_path)
        if account == "us28qt" and pilot_adopted(cfg):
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
                                           now - FOLLOWUP_RECHECK, FOLLOWUP_PAGES, account=account)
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
                    verdict, text = _run_async(content.write_followup(bot, our, c.content, account=account))
                    if verdict == "error":
                        report.errors.append("followup draft unavailable")
                        ai_unavailable = True
                        deferred = True
                        continue
                    if verdict == "skip":
                        storage.save_followup(c.thread_id, target["id"], c.author, c.content, c.post_url, "skipped")
                        continue
                    if (not text or not qualify_reply_copy(bot, text).eligible
                            or not _public_links_allowed(text, {channel_url(bot, "conv", account)})):
                        storage.save_followup(c.thread_id, target["id"], c.author, c.content, c.post_url,
                                              "skipped", error="unapproved_followup_copy")
                        continue
                    try:
                        url = browser.reply(c.post_url, text)
                    except ThreadsSessionInvalidError:
                        raise
                    except Exception as exc:
                        if browser_dead(exc):
                            return
                        storage.save_followup(c.thread_id, target["id"], c.author, c.content, c.post_url, "failed",
                                              reply_text=text, error=str(exc))
                        continue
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
        with self.browser_factory(profile_path) as browser:
            if not _browser_matches_account(browser, account):
                report.errors.append("Threads profile identity mismatch")
                return
            try:
                events = dm_agent.handle_inbox(
                    DmBrowser(browser), self.runner.storage, account, now, _run_async,
                    allowed_bots=role.bots,
                )
            except ThreadsSessionInvalidError:
                raise
            except Exception as exc:
                if browser_dead(exc):
                    return
                logger.warning("growth: hộp tin @%s lỗi: %s", ACCOUNTS[account].handle, exc)
                report.errors.append(f"inbox @{ACCOUNTS[account].handle}: {exc}")
                return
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

    # ── nhịp ───────────────────────────────────────────────────
    def tick(self, force_scan: bool = False) -> Optional[CycleReport]:
        phase, error_type, report = "error", None, None
        self._agent_cfg = WorkerConfig()
        self._agent_roles = {}
        self._agent_report = None
        try:
            cfg = self._agent_cfg = load_worker_config()
            roles = self._agent_roles = load_account_roles()
            if not cfg.enabled and not force_scan:
                phase = "disabled"
                return None
            if not force_scan and in_quiet_hours(self.now(), cfg.quiet_hours):
                phase = "quiet_hours"
                return None
            self._publish_agents("working")
            report = self._tick(force_scan, cfg, roles)
            phase = "no_ready_account" if report is None else ("error" if report.errors else "waiting")
            return report
        except Exception as exc:
            error_type = type(exc).__name__
            raise
        finally:
            self._publish_agents(phase, report or self._agent_report, error_type)

    def _tick(self, force_scan: bool, cfg: WorkerConfig, roles: Dict[str, AccountRole]) -> Optional[CycleReport]:
        # Tài khoản đang bật + đã đăng nhập + profile rảnh, theo thứ tự ACCOUNTS (tài khoản đầu quét bài cho cả nhóm).
        ready: Dict[str, str] = {}
        for key, role in roles.items():
            if role.enabled:
                profile = self._profile_path(key)
                if profile:
                    ready[key] = profile
        if not ready:
            return None
        report = CycleReport()
        self._agent_report = report
        due = force_scan or self.last_scan is None or (
            self.now() - self.last_scan >= timedelta(minutes=cfg.scan_interval_min)
        )
        current = next(iter(ready))
        try:
            # PLAN-171: khách nhắn riêng chờ trả lời → đọc hộp tin TRƯỚC vòng quét (quét + AI đọc bài có khi > 20 phút).
            for current, profile in ready.items():
                if roles[current].dm:
                    self.dm_inbox(profile, report, account=current)
            current = next(iter(ready))
            # 16/11: đăng hàng chờ TRƯỚC khi quét — quét+AI đọc bài thường 10–20 phút; để approved ngồi thì mất khách.
            for current, profile in ready.items():
                self.post_queue(profile, report, account=current, role=roles[current])
            if due:
                self.last_scan = self.now()
                # 14/11: mỗi tài khoản tự quét từ khoá bot của mình (trước: tài khoản đầu quét cho cả nhóm).
                for current, profile in ready.items():
                    self._publish_agents("working", report, active_role="acquisition")
                    items = self.scan(
                        profile, cfg, report, bots=set(roles[current].bots),
                        after_keyword=partial(self._between_keywords, profile, cfg, report, current, roles[current]),
                    )
                    self.ingest(items, cfg, report)
                    if current == "us28qt" and cfg.social_enabled and pilot_active(cfg, self.now()):
                        self.scan_social(profile, cfg, report, roles[current], account=current)
            self.rewrite_fallbacks(cfg, report)
            for current, profile in ready.items():
                role = roles[current]
                self.post_queue(profile, report, account=current, role=role)  # bài vừa auto trong vòng quét
                if role.own_posts and (role.serves(TargetBot.CASHBOT)
                                       or current == "us28qt" and pilot_adopted(cfg)):
                    self.post_own(profile, cfg, report, account=current)
                self.followups(profile, cfg, report, account=current)
                if role.dm:
                    self.dm_inbox(profile, report, account=current)  # khách nhắn trong lúc quét (DM_EVERY chặn lặp)
        except ThreadsSessionInvalidError as exc:
            self._disable(str(exc), current)
            report.errors.append(f"@{ACCOUNTS[current].handle}: {exc}")
            return report
        if due or report.acted:
            logger.info("Threads: xong lượt xử lý — %s.", report.log_text())
            if report.acted:
                try:
                    report.customers = conversions.report()
                except Exception as exc:  # báo cáo khách không được làm hỏng vòng
                    logger.warning("growth: đọc khách mới lỗi: %s", exc)
            for keyword, counts in report.keyword_stats.items():
                logger.info(
                    "Threads: từ khóa «%s»: tìm thấy %d bài, qua lọc %d, nhận xử lý %d, đã trả lời %d.",
                    keyword or "chưa có nguồn từ khóa", counts["found"], counts["qualified"],
                    counts["ingested"], counts["posted"],
                )
            logger.debug("growth: vòng xong %s", report.as_dict())
            if report.acted:
                self.notify.send(self.notify.cycle_text(report.as_dict()))
        return report

    def run_forever(self) -> None:
        logger.info("Threads: bot tìm khách đã bắt đầu hoạt động.")
        logger.debug("Threads_Growth worker started")
        while True:
            try:
                self.tick()
            except KeyboardInterrupt:
                raise
            except Exception:
                logger.exception("growth: lỗi vòng — thử lại sau")
            self.sleep(TICK_SEC + random.uniform(0, 15))


def main(argv: Optional[List[str]] = None) -> int:
    setup_shared_logger("app")
    setup_shared_logger("threads_growth")
    _setup_growth_detail_logging()
    parser = argparse.ArgumentParser(description="Threads Growth worker")
    parser.add_argument("--once", action="store_true", help="Chạy đúng một vòng (quét + đăng) rồi thoát")
    args = parser.parse_args(argv)
    if args.once:
        worker = GrowthWorker()
        report = worker.tick(force_scan=True)
        print(report.as_dict() if report else "Không chạy (chưa đăng nhập / profile đang mở)")
        return 0
    signal.signal(signal.SIGALRM, _hung)
    signal.alarm(WATCHDOG_SEC)
    GrowthWorker(sleep=watchdog_sleep, agent_status=CustomerAgentStatus()).run_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())

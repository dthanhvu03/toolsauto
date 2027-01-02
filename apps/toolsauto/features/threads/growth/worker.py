"""Worker Threads Growth (PM2 ``Threads_Growth``, PLAN-158): quét Threads theo từ khóa → AI viết reply →
tự đăng bài đủ điểm trong hạn mức; bài điểm thấp hơn chờ duyệt (web / Telegram).

Mỗi nhịp (``TICK_SEC``):
- ``growth.enabled`` tắt hoặc chưa đăng nhập → nghỉ.
- Tới hạn ``growth.scan_interval_min`` → vòng quét (mở trình duyệt, tìm từng từ khóa, đóng trình duyệt) → nhận bài.
- Có bài ``approved`` + còn hạn mức → mở trình duyệt đăng lần lượt, giãn cách ngẫu nhiên.
Checkpoint / mất đăng nhập → tự tắt ``growth.enabled`` + báo Telegram; không thử vượt.

Chạy tay một vòng: ``python -m toolsauto.features.threads.growth.worker --once``.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import html
import json
import logging
import os
import random
import re
import signal
import sqlite3
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from functools import partial
from typing import Callable, Dict, List, Optional
from urllib.parse import urlsplit

from toolsauto.core import settings
from toolsauto.core.database.core import SessionLocal
from toolsauto.features.threads.adapter import ThreadsSessionInvalidError
from toolsauto.features.threads.growth import (
    comment_topic, content, contextual, conversation, conversions, director, dm_agent, editorial, notify, social_policy,
    social_storage,
)
from toolsauto.features.threads.growth import session as growth_session
from toolsauto.features.threads.growth.browser import (
    ThreadsBrowserUnavailableError,
    SOCIAL_CONTEXT_BINDING_VERSION,
    GrowthBrowser,
    ReplyUnavailableError,
    posts_from_payload,
    relation_parent,
    screened_thread_context,
    social_context_binding,
)
from toolsauto.features.threads.growth.acquisition import (
    matched_product,
    qualify_engagement_reply,
    qualify_opportunity,
    qualify_reply,
    qualify_reply_copy,
)
from toolsauto.features.threads.growth.catalog import sellable
from toolsauto.features.threads.growth.customer_agents import CustomerAgentStatus
from toolsauto.features.threads.growth.dm import DmBrowser
from toolsauto.features.threads.growth.config import (
    ACCOUNTS,
    CASHBOT_ZALO_URL,
    DEFAULT_ACCOUNT,
    SOCIAL_ACCOUNT,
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
    account_code,
    profile_code,
    telegram_url,
    variant_url,
)
from toolsauto.features.threads.growth.evaluator import link_for
from toolsauto.features.threads.growth.public_actions import PublicationGate, PublicActionPublisher
from toolsauto.features.threads.growth.runner import GrowthRunner
from toolsauto.features.threads.growth.scanner import ScannedPost, ThreadsScanner, high_engagement, is_vietnamese
from toolsauto.features.threads.growth.search_strategy import plan_social_sources
from toolsauto.features.threads.growth.search_strategy import plan_searches
from toolsauto.features.threads.growth.social_storage import SocialStorage
from toolsauto.features.threads.growth.storage import OWN_CLICKED, OWN_UNVERIFIED
from toolsauto.features.threads.growth.voice import VoiceLoadError, load_voice
from toolsauto.utils.logger import setup_shared_logger

logger = logging.getLogger("threads_growth")

_DETAIL_LOGS = {
    "toolsauto.features.threads.adapter": (
        "ThreadsAdapter: Opening persistent context",
        "ThreadsAdapter: Loaded cached authenticated handle",
        "ThreadsAdapter: Session opened successfully.",
    ),
    "toolsauto.adapters.common.session": ("%s: launch_persistent headless=",),
    "toolsauto.features.threads.growth.browser": ("growth.search ",),
    "toolsauto.features.threads.growth.runner": ("AI read thread ",),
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
FOLLOWUP_EVERY = timedelta(minutes=10)   # nhịp kiểm người hỏi lại
FOLLOWUP_FRESH = (timedelta(hours=6), timedelta(minutes=30))  # câu đăng trong 6 giờ: kiểm lại mỗi 30 phút
FOLLOWUP_RECHECK = timedelta(hours=3)    # mỗi reply của mình kiểm lại tối đa 3 giờ / lần
FOLLOWUP_PAGES = 6                       # số reply của mình mở mỗi nhịp
DM_EVERY = timedelta(minutes=10)         # PLAN-171: nhịp đọc hộp tin nhắn riêng
OWN_POST_WINDOW = timedelta(hours=2)     # khung giờ đăng bài riêng còn hiệu lực bao lâu
OWN_POST_RETRY = timedelta(minutes=15)   # AI lỗi → thử lại trong khung
BROWSER_MISS_ALERT = 5                   # số vòng liền không mở được trình duyệt thì báo chủ bot một lần
MAX_TOPIC_CHECKS = 3                     # số comment cũ nhờ AI soát chủ đề mỗi nhịp gửi
SETTLE_EVERY = timedelta(hours=2)        # PLAN-279: nhịp soát lại câu «chưa xác minh»
NO_REPLY_BOX_MAX = 3                     # số lần mở mà không có ô trả lời thì bỏ bài
SETTLE_WINDOW = timedelta(days=7)
SETTLE_SCROLLS = 10
WRITE_PER_TICK = 4                       # PLAN-279: số câu Muse viết mỗi vòng, để vòng không quá dài
REWRITE_EVERY = timedelta(minutes=30)    # thử cho AI viết lại bài đang dùng câu mẫu
# 06/11: Playwright treo ngay sau khi mở trình duyệt (16 phút không một dòng log, mọi lệnh đều có timeout 60s) — PM2 không
# biết để restart. Mọi vòng lặp của worker đều đi qua ``sleep`` → hẹn giờ lại ở đó; quá WATCHDOG_SEC không sleep = treo.
# 17/11: quét 2 acc + AI đọc bài thường >20 phút → watchdog 20' cắt giữa vòng. Nới 40'.
WATCHDOG_SEC = 40 * 60
# 31/12: 67 lần treo, mỗi lần đứng im 40 phút, nhiều lần ngay lúc tìm từ khoá. Một lượt tìm bình thường dưới 1 phút.
SEARCH_WATCHDOG_SEC = 4 * 60


def _hung(signum, frame) -> None:  # noqa: ARG001
    logger.error("growth: worker không tiến triển — thoát để PM2 khởi động lại")
    os._exit(3)


def poke_watchdog(seconds: int = WATCHDOG_SEC) -> None:
    """Gia hạn chống treo giữa các bước dài (AI ingest / đăng) — không sleep."""
    try:
        signal.alarm(seconds)
    except Exception:
        pass


@contextmanager
def search_watchdog():
    """Hẹn giờ ngắn cho một lượt tìm; xong hay lỗi đều trả về mức thường."""
    poke_watchdog(SEARCH_WATCHDOG_SEC)
    try:
        yield
    finally:
        poke_watchdog()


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


def _comment_style(analysis: str) -> str:
    if "comment_style:ask_permission" in analysis:
        return "ask_permission"
    if "comment_style:ai_comment" in analysis:
        return "ai_comment"
    return ""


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


def _social_reason_code(value: object) -> str:
    """Keep social hold diagnostics to bounded internal reason codes only."""
    if isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,63}", value):
        return value
    return "unknown"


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
        browser.load_own_replies()
    return _reply_url_in([*browser._payloads, *browser._embedded_payloads(wide=True, strict=True)], post, account, text)


def _reply_url_in(payloads: List, post: Dict, account: str, text: str) -> Optional[str]:
    target = _reply_permalink(post.get('post_url') or '')
    if not target or not text:
        return None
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


def _confirm_after_send(browser: GrowthBrowser, post: Dict, account: str, text: str, proof: Dict) -> Optional[str]:
    """Trang bài thường chưa kịp hiện câu vừa gửi → xem thêm trang trả lời của mình (PLAN-279)."""
    return (_confirmed_reply_url(browser, post, account, text, proof)
            or _confirmed_reply_url(browser, post, account, text, recover=True))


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
    no_reply_box: int = 0  # câu không mở được ô trả lời vòng này, thử lại vòng sau
    no_reply_dropped: int = 0  # câu đã bỏ hẳn vì nhiều lần không có ô trả lời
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
        first_round: int = 0,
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
        self.last_settle: Dict[str, datetime] = {}     # theo tài khoản (PLAN-279)
        self.director_mode = "off"                     # đọc lại đầu mỗi vòng
        self._picks: Optional[director.PickStore] = None
        self.last_rewrite: Optional[datetime] = None
        self.no_reply_box: Dict[int, tuple[int, datetime]] = {}  # bài: (số lần không có ô trả lời, lần đầu)
        self.last_sent: Dict[str, datetime] = {}       # theo tài khoản: lần cuối một câu lên trang
        self.own_retry_at: Dict[str, datetime] = {}    # theo tài khoản
        self.browser_misses: Dict[str, int] = {}       # số vòng liền không mở được trình duyệt, theo tài khoản
        self.agent_status = agent_status
        self.queue_offsets: Dict[str, int] = {}
        self.search_rounds: Dict[str, int] = {}
        self.first_round = first_round  # chạy lại sau khi treo thì đi tiếp cụm khác, không quay về cụm đầu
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

    @property
    def picks(self) -> director.PickStore:
        if self._picks is None:
            self._picks = director.PickStore(self.runner.storage.db_path)
        return self._picks

    def _fresh(self, post: ScannedPost, cfg: WorkerConfig) -> bool:
        return not self._skip_reason(post, cfg)

    def _skip_reason(self, post: ScannedPost, cfg: WorkerConfig, query: str = "") -> str:
        """'' = bài còn dùng được; ngược lại là lý do bỏ, để nhật ký nói rõ từ khoá hỏng ở đâu."""
        if cfg.top_level_only and post.is_reply:
            return "là câu trả lời"
        if cfg.vietnamese_only and not is_vietnamese(post.content):
            return "không phải tiếng Việt"
        if query in director.SEED_QUERIES and not director.names_ai_product(post.content):
            return "không nhắc món AI"
        if self.runner.storage.is_thread_scanned(post.thread_id):
            return "đã đọc"
        if self.director_mode == "live" and self.picks.seen(post.thread_id):
            return "đã đọc"
        if post.created_at and post.created_at < self.now() - timedelta(hours=cfg.max_post_age_hours):
            return "quá cũ"
        if post.reach < cfg.min_reach:
            return "ít người xem"
        if cfg.author_cooldown_days and self.runner.storage.replied_author_since(
            post.author, self.now() - timedelta(days=cfg.author_cooldown_days),
            pending_since=self.now() - timedelta(hours=cfg.max_post_age_hours),
        ):
            return "mới trả lời người này"
        return ""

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
        # Tài khoản vừa không mở được trình duyệt đi sau cùng, để không chặn các tài khoản khác vòng nào cũng vậy.
        ready = dict(sorted(ready.items(), key=lambda item: self.browser_misses.get(item[0], 0) > 0))
        report = CycleReport()
        self._agent_report = report
        due = force_scan or self.last_scan is None or (
            self.now() - self.last_scan >= timedelta(minutes=cfg.scan_interval_min)
        )
        self.director_mode = director.mode()
        out: set[str] = set()  # tài khoản đã lỗi trong vòng này: bỏ các bước còn lại của nó, tài khoản khác vẫn chạy

        def step(key: str, fn: Callable, *args, **kwargs) -> None:
            if key in out:
                return
            handle = ACCOUNTS[key].handle
            try:
                fn(*args, **kwargs)
            except ThreadsBrowserUnavailableError as exc:
                # Máy / mạng trục trặc, không phải checkpoint: giữ tài khoản bật, vòng sau thử lại.
                out.add(key)
                misses = self.browser_misses[key] = self.browser_misses.get(key, 0) + 1
                report.errors.append(f"@{handle}: {exc} (lần {misses}, vòng sau thử lại)")
                logger.warning("growth: @%s không mở được trình duyệt lần %d — không tắt tài khoản", handle, misses)
                if misses == BROWSER_MISS_ALERT:
                    self.notify.send(
                        f"⚠️ Threads @{handle}: {misses} vòng liền không mở được trình duyệt. "
                        "Tài khoản vẫn bật, bot tự thử lại; nếu kéo dài thì xem máy / mạng."
                    )
            except ThreadsSessionInvalidError as exc:
                out.add(key)
                self._disable(str(exc), key)
                report.errors.append(f"@{handle}: {exc}")
            except Exception as exc:
                out.add(key)
                report.errors.append(f"@{handle}: {type(exc).__name__}: {exc}")
                logger.exception("growth: @%s lỗi giữa vòng — bỏ phần còn lại của tài khoản này, vòng sau thử lại", handle)

        def scan_account(key: str, profile: str) -> None:
            self._publish_agents("working", report, active_role="acquisition")
            if key == SOCIAL_ACCOUNT and cfg.social_enabled and pilot_active(cfg, self.now()):
                self.scan_social(profile, cfg, report, roles[key], account=key)
                return
            items = self.scan(
                profile, cfg, report, bots=set(roles[key].bots),
                after_keyword=partial(self._between_keywords, profile, cfg, report, key, roles[key]),
            )
            self.ingest(items, cfg, report, account=key, role=roles[key])

        # PLAN-171: khách nhắn riêng chờ trả lời → đọc hộp tin TRƯỚC vòng quét (quét + AI đọc bài có khi > 20 phút).
        for key, profile in ready.items():
            if roles[key].dm:
                step(key, self.dm_inbox, profile, report, account=key)
        # 16/11: đăng hàng chờ TRƯỚC khi quét — quét+AI đọc bài thường 10–20 phút; để approved ngồi thì mất khách.
        for key, profile in ready.items():
            step(key, self.post_queue, profile, report, account=key, role=roles[key])
        if due:
            self.last_scan = self.now()
            # 14/11: mỗi tài khoản tự quét từ khoá bot của mình (trước: tài khoản đầu quét cho cả nhóm).
            for key, profile in ready.items():
                step(key, scan_account, key, profile)
        if self.director_mode != "live":
            self.rewrite_fallbacks(cfg, report)
        for key, profile in ready.items():
            role = roles[key]
            if self.director_mode != "off":
                step(key, self.direct_write, cfg, report, key, role)
            step(key, self.post_queue, profile, report, account=key, role=role)  # bài vừa auto trong vòng quét
            if role.own_posts and (role.serves(TargetBot.CASHBOT) or key == SOCIAL_ACCOUNT and pilot_adopted(cfg)):
                step(key, self.post_own, profile, cfg, report, account=key)
            step(key, self.settle_unconfirmed, profile, report, account=key)
            step(key, self.followups, profile, cfg, report, account=key)
            if role.dm:
                step(key, self.dm_inbox, profile, report, account=key)  # khách nhắn trong lúc quét (DM_EVERY chặn lặp)
        for key in ready:
            if key not in out:
                self.browser_misses.pop(key, None)
        if self.director_mode != "off":
            try:
                self.evening_review()
            except Exception:
                logger.exception("Threads: Muse xem lại buổi tối lỗi")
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
    setup_shared_logger("toolsauto")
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
    GrowthWorker(sleep=watchdog_sleep, agent_status=CustomerAgentStatus(), first_round=int(time.time() // 600)).run_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())

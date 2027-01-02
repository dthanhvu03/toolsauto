"""Nhịp chạy, log, canh treo và hàm dò link dùng chung cho các bước của worker Threads."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import signal
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
from urllib.parse import urlsplit

from toolsauto.features.threads.growth import content
from toolsauto.features.threads.growth.browser import GrowthBrowser, posts_from_payload, relation_parent
from toolsauto.features.threads.growth.config import ACCOUNTS
from toolsauto.features.threads.growth.scanner import ThreadsScanner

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

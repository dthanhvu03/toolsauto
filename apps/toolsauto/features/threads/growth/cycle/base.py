"""Khởi tạo worker và tiện ích: hồ sơ trình duyệt, tắt tài khoản, lọc bài."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Callable, Dict, Optional

from toolsauto.core import settings
from toolsauto.core.database.core import SessionLocal
from toolsauto.features.threads.growth import director, notify
from toolsauto.features.threads.growth import session as growth_session
from toolsauto.features.threads.growth.browser import GrowthBrowser
from toolsauto.features.threads.growth.config import (
    ACCOUNTS,
    DEFAULT_ACCOUNT,
    AccountRole,
    WorkerConfig,
    save_account_role,
)
from toolsauto.features.threads.growth.customer_agents import CustomerAgentStatus
from toolsauto.features.threads.growth.cycle.common import CycleReport, logger
from toolsauto.features.threads.growth.runner import GrowthRunner
from toolsauto.features.threads.growth.scanner import ScannedPost, is_vietnamese


class Base:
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

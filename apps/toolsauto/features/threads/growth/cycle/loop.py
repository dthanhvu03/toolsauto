"""Một vòng chạy và vòng lặp."""

from __future__ import annotations

import random
from datetime import timedelta
from functools import partial
from typing import Callable, Dict, Optional

from toolsauto.features.threads.adapter import ThreadsSessionInvalidError
from toolsauto.features.threads.growth import conversions, director
from toolsauto.features.threads.growth.browser import ThreadsBrowserUnavailableError
from toolsauto.features.threads.growth.config import (
    ACCOUNTS,
    SOCIAL_ACCOUNT,
    AccountRole,
    TargetBot,
    WorkerConfig,
    load_account_roles,
    load_worker_config,
    pilot_active,
    pilot_adopted,
)
from toolsauto.features.threads.growth.cycle.common import (
    BROWSER_MISS_ALERT,
    TICK_SEC,
    CycleReport,
    in_quiet_hours,
    logger,
)


class Loop:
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

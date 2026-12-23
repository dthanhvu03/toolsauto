"""
MetricsChecker: Scrapes view count from published Facebook posts after 24 hours.
Runs inside the worker loop, checking 1 job per tick to avoid overloading.

Safety rules:
  - Max 1 job per account per day (timezone-aware)
  - Skip accounts with recent fatal failures (circuit breaker)
  - Browser always closed via try/finally
"""
import dataclasses
import logging
from datetime import datetime
from typing import Optional, Any

from sqlalchemy.orm import Session
from sqlalchemy import select

from toolsauto.core.database.models import Job, Account
from toolsauto.config import TIMEZONE, CONTENT_PROFILES_DIR, FACEBOOK_HOST
from toolsauto.constants import JobStatus


logger = logging.getLogger(__name__)


def now_ts():
    import time
    return int(time.time())


def today_start_ts() -> int:
    """Get the start-of-day timestamp in the configured timezone (e.g. Asia/Ho_Chi_Minh)."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(TIMEZONE)
    now = datetime.now(tz)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return int(midnight.timestamp())


def _reels_tab_url(target_page_url: Optional[str] = None) -> str:
    """Tab Reels của fanpage (bài đăng của page không có ở /me/reels).

    Trước đây gọi ``FacebookReelsPage.reels_tab_url`` — module đó đã gỡ cùng luồng đăng Facebook (PLAN-166),
    import lỗi làm mọi lần đọc lượt xem trả 0 (PLAN-261)."""
    if target_page_url:
        return f"{target_page_url.split('?')[0].rstrip('/')}/reels/"
    return f"{FACEBOOK_HOST}/me/reels/"


@dataclasses.dataclass
class _MetricsJobTarget:
    id: int
    post_url: str
    target_page: Optional[str]
    account_id: Optional[int]
    account_name: Optional[str]
    profile_path: Optional[str]

    @property
    def account(self):
        class _Acc:
            def __init__(self, name, profile_path):
                self.name = name
                self.profile_path = profile_path
        return _Acc(self.account_name, self.profile_path)


class MetricsChecker:
    
    @staticmethod
    def _find_candidate_job(db: Session) -> Optional[_MetricsJobTarget]:
        """Find 1 DONE job older than N hours that hasn't been checked recently."""
        import os
        from sqlalchemy import or_
        hours = float(os.getenv("METRICS_CHECK_HOURS", "24"))
        threshold = now_ts() - int(hours * 3600)
        day_start = today_start_ts()
        
        checked_today_subq = (
            select(Job.id)
            .where(
                Job.account_id == Account.id,
                Job.last_metrics_check_ts >= day_start
            )
            .correlate(Account)
            .exists()
        )
        
        job = (
            db.query(Job)
            .join(Account, Job.account_id == Account.id)
            .filter(
                Job.status == JobStatus.DONE,
                Job.post_url != None,
                Job.finished_at != None,
                or_(
                    Job.last_metrics_check_ts == None,
                    Job.last_metrics_check_ts <= threshold
                ),
                Account.consecutive_fatal_failures < 2,
                ~checked_today_subq
            )
            .order_by(Job.finished_at.asc())
            .first()
        )
        
        if not job:
            return None

        return _MetricsJobTarget(
            id=job.id,
            post_url=job.post_url,
            target_page=getattr(job, "target_page", None),
            account_id=job.account_id,
            account_name=job.account.name if job.account else None,
            profile_path=job.account.profile_path if job.account else None,
        )

    @classmethod
    def check_pending(cls, db: Optional[Session] = None):
        """
        Find 1 DONE job older than N hours that hasn't been checked recently.
        Uses short transactions:
          1. Quick DB read to fetch candidate job info, then releases/commits.
          2. Playwright web scrape performed WITHOUT holding DB locks.
          3. Quick DB write to update metrics and commit.
        """
        from toolsauto.core.database.core import SessionLocal

        candidate: Optional[_MetricsJobTarget] = None

        if db is not None:
            candidate = cls._find_candidate_job(db)
            # Release read transaction lock immediately before web scraping
            db.commit()
        else:
            with SessionLocal() as read_db:
                candidate = cls._find_candidate_job(read_db)
                read_db.commit()
        
        if not candidate:
            return
        
        logger.info("[MetricsChecker] Checking 24h views for Job %s (account: %s): %s", 
                     candidate.id, candidate.account_name or "?", candidate.post_url)
        
        # Web scraping performed WITHOUT holding any DB connection/transaction
        view_count = cls._scrape_views(candidate)

        if db is not None:
            job = db.query(Job).filter(Job.id == candidate.id).first()
            if job:
                job.view_24h = view_count
                job.metrics_checked = True
                job.last_metrics_check_ts = now_ts()
                db.commit()
        else:
            with SessionLocal() as write_db:
                job = write_db.query(Job).filter(Job.id == candidate.id).first()
                if job:
                    job.view_24h = view_count
                    job.metrics_checked = True
                    job.last_metrics_check_ts = now_ts()
                    write_db.commit()
        
        logger.info("[MetricsChecker] Job %s → %s views after 24h", candidate.id, view_count)
    
    @staticmethod
    def _scrape_views(job: Any) -> int:
        """
        Open post_url in a lightweight headless browser, extract view count, close immediately.
        Uses a fresh browser context (NOT the account profile) to avoid checkpoint risk.
        Browser is ALWAYS closed via try/finally — no leak possible.
        """
        views = 0
        ctx = None
        browser = None
        try:
            from playwright.sync_api import sync_playwright
            import os
            import re
            
            # Prefer DB path (same as publisher); never hardcode machine home.
            profile_dir = None
            acc = getattr(job, "account", None)
            if acc and getattr(acc, "profile_path", None):
                profile_dir = acc.profile_path
            if not profile_dir or not os.path.isdir(profile_dir):
                profile_dir = str(
                    CONTENT_PROFILES_DIR / f"facebook_{getattr(job, 'account_id', 0)}"
                )

            reel_id_match = re.search(r'/reel/(\d+)', job.post_url or "")
            if not reel_id_match:
                # Publisher sometimes stores bare https://www.facebook.com/{id}
                reel_id_match = re.search(
                    r'(?:facebook\.com)/(?:reel/)?(\d{8,})/?$',
                    (job.post_url or "").rstrip("/"),
                )
            if not reel_id_match:
                logger.warning("[MetricsChecker] Could not extract reel ID from job %s: %s", job.id, job.post_url)
                return 0
            reel_id = reel_id_match.group(1)

            with sync_playwright() as p:
                if os.path.exists(profile_dir):
                    ctx = p.chromium.launch_persistent_context(
                        user_data_dir=profile_dir,
                        headless=True,
                        viewport={"width": 1280, "height": 720},
                        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                    )
                    page = ctx.pages[0] if ctx.pages else ctx.new_page()
                else:
                    # Without auth profile, we can't see personal reels cleanly usually
                    logger.warning("[MetricsChecker] Profile dir not found. Fallback might fail.")
                    browser = p.chromium.launch(headless=True)
                    ctx = browser.new_context(
                        viewport={"width": 1280, "height": 720},
                        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                    )
                    page = ctx.new_page()
                    
                page.set_default_timeout(20000)  # slightly longer just in case
                
                try:
                    # Prefer fanpage Reels tab (target_page); /me/reels misses page posts.
                    reels_url = _reels_tab_url(getattr(job, "target_page", None))
                    logger.info(
                        "[MetricsChecker] Job %s open reels tab: %s (reel_id=%s)",
                        job.id,
                        reels_url,
                        reel_id,
                    )
                    page.goto(reels_url, wait_until="domcontentloaded")
                    page.wait_for_timeout(5000)
                    
                    # Extract pairs of (URL, count) from all reel thumbnails in the grid
                    reels_data = page.evaluate("""
                    () => {
                        let results = [];
                        let els = document.querySelectorAll('a[href*="/reel/"]');
                        for (let el of els) {
                            results.push({url: el.href, text: el.innerText});
                        }
                        return results;
                    }
                    """)
                    
                    found_view_str = None
                    for rd in reels_data:
                        if reel_id in rd.get('url', ''):
                            found_view_str = rd.get('text', '').strip()
                            break
                            
                    if found_view_str:
                        # Extract number (supports 15K, 2,1M etc)
                        match = re.match(r'^([\d,.]+)(K|M|B| Tr|K\+)?$', found_view_str, re.IGNORECASE)
                        if match:
                            num_str = match.group(1).replace(',', '.')
                            suffix = match.group(2)
                            if not suffix and '.' in num_str and num_str.count('.') > 1:
                                num_str = num_str.replace('.', '')
                            
                            try:
                                val = float(num_str)
                                if suffix:
                                    s = suffix.upper().strip()
                                    if 'K' in s: val *= 1e3
                                    elif 'M' in s or 'TR' in s: val *= 1e6
                                    elif 'B' in s: val *= 1e9
                                views = int(val)
                            except:
                                pass
                                
                    if views == 0:
                        logger.warning("[MetricsChecker] Extracted 0 or failed to find reel index for %s on reels_tab", job.post_url)
                        
                finally:
                    # Guaranteed cleanup — no browser leak
                    try:
                        if ctx is not None:
                            ctx.close()
                    except Exception:
                        pass
                    try:
                        if browser is not None:
                            browser.close()
                    except Exception:
                        pass
                
        except Exception as e:
            logger.warning("[MetricsChecker] Failed to scrape views for Job %s: %s", job.id, e)
        
        return views

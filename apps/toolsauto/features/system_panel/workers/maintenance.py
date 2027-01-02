import os
import time
import signal
import subprocess
import sys
from pathlib import Path

# Repo root on sys.path so this worker works without PYTHONPATH=.
_root = Path(__file__).resolve().parents[5] / "apps"  # PLAN-262: package nằm trong apps/
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

# Setup Logging before importing app.* modules
from toolsauto.utils.logger import setup_shared_logger
setup_shared_logger("toolsauto")
logger = setup_shared_logger(__name__ if __name__ != "__main__" else "maintenance")

from sqlalchemy.orm import Session
from toolsauto.core.database.core import SessionLocal
from toolsauto.core.queue.worker import WorkerService
from toolsauto.core.queue.cleanup import CleanupService
from toolsauto.core.observability import heartbeat
from toolsauto.core.notifier.service import NotifierService, TelegramNotifier
from toolsauto.core.observability.system_monitor import SystemMonitorService
from toolsauto.core import feature_hooks
from toolsauto.core import shutdown
from toolsauto.bootstrap_hooks import register_feature_hooks
import toolsauto.config as config
from toolsauto.core import settings as runtime_settings
from toolsauto.constants import JobStatus, ViralStatus
from toolsauto.features.buffer import video_page, view_watch
from toolsauto.features.buffer.muse_folder import sync_folder

RUNNING = True
CURRENT_POLLER = None
DAILY_SUMMARY_HOUR = 23
_last_summary_date = None

MAINT_SKIP_HEAVY_WHEN_PENDING = int(os.getenv("MAINT_SKIP_HEAVY_WHEN_PENDING", "10"))

_last_insights_ts = 0
_last_summary_ts = 0
_last_discovery_ts = 0
_last_boost_ts = 0


def _pending_backlog(db: Session) -> int:
    """Count Facebook-pipeline backlog only.

    Why: the heavy tasks gated below (viral ingest, tiktok scan, competitor discovery)
    only feed the Facebook pipeline. Threads has its own independent producer
    (threads_news) that bypasses this gate, so counting Threads jobs here would
    starve FB whenever Threads backlog alone crossed the threshold.
    """
    from toolsauto.core.database.models import Job
    return db.query(Job).filter(
        Job.platform == "facebook",
        Job.status.in_([JobStatus.PENDING, JobStatus.RUNNING, JobStatus.DRAFT, JobStatus.AI_PROCESSING, JobStatus.AWAITING_STYLE])
    ).count()


def handle_sigterm(signum, frame):
    """Graceful shutdown handler for SIGTERM/SIGINT."""
    global RUNNING, CURRENT_POLLER
    logger.warning("Received termination signal. Preparing to shut down Maintenance Worker...")
    RUNNING = False
    # Chỉ bật cờ (PLAN-261). `sys.exit` ở đây từng cắt ngang lúc đang cắt video / đang gọi Buffer;
    # vòng lặp tự thoát ở chỗ an toàn, pm2 chờ tối đa kill_timeout (60 giây).
    shutdown.request()

    if CURRENT_POLLER:
        logger.info("Stopping TelegramPoller gracefully...")
        CURRENT_POLLER.stop()

def register_signals():
    signal.signal(signal.SIGINT, handle_sigterm)
    signal.signal(signal.SIGTERM, handle_sigterm)
    # Windows: the local supervisor stops children with CTRL_BREAK_EVENT (SIGBREAK).
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, handle_sigterm)

_last_orphan_cleanup_ts: float = 0

_last_source_cleanup_ts: float = 0

_last_storage_cleanup_ts: float = 0
STORAGE_CLEANUP_INTERVAL_SEC: float = 6 * 3600  # 6 hours


def _viral_id_from_name(name: str) -> int | None:
    import re

    matched = re.search(r"viral_(\d+)_", name or "", re.IGNORECASE)
    if not matched:
        return None
    return int(matched.group(1))


def _reup_still_on_disk(material_id: int) -> bool:
    from toolsauto.features.viral_intake.service import ViralService

    return bool(ViralService.find_reup_path(material_id))


def drop_ready_without_file(db: Session) -> int:
    """READY không còn bản cắt lẫn bản gốc thì ra khỏi hàng đăng.

    ``/sansang`` chỉ giấu những video này. Trạng thái vẫn READY nên gắn page và
    xếp lịch vẫn coi là chưa đăng. Chỗ dọn file phải đổi trạng thái cùng lúc.
    NEW, BOOST_PENDING, REUP chưa có file là chưa tải — không đụng.
    """
    try:
        from toolsauto.core.database.models import ViralMaterial
        from toolsauto.features.viral_intake.processor import VIRAL_PROCESS_MAX_TRIES
        from toolsauto.features.viral_intake.service import ViralService

        have_reup = ViralService._index_reup_ids_from_disk()
        rows = (
            db.query(ViralMaterial)
            .filter(ViralMaterial.status == ViralStatus.READY)
            .all()
        )
        dropped = 0
        for mat in rows:
            if mat.id in have_reup:
                continue
            if ViralService.find_source_path(mat.id, mat.platform):
                continue
            mat.status = ViralStatus.FAILED
            mat.process_tries = VIRAL_PROCESS_MAX_TRIES
            mat.last_error = "Không còn file video, bỏ khỏi hàng đăng."
            dropped += 1
        if dropped:
            db.commit()
            logger.info("Đã bỏ %d video READY không còn file khỏi hàng đăng.", dropped)
        return dropped
    except Exception as exc:
        db.rollback()
        logger.warning("Bỏ video READY mất file lỗi (%s) — bỏ qua.", exc)
        return 0


def cleanup_old_source_files(db: Session) -> int:
    """
    ADR-032 — xoá bản tải GỐC quá hạn giữ (`viral.keep_source_days`).

    Bản gốc giữ lại để đổi mốc cắt là cắt lại ngay, khỏi tải lại cả trăm MB. Nhưng mỗi file
    50-150 MB nên phải có hạn. Chỉ đụng file gốc — bản ``_reup`` và thư mục ``frames`` giữ
    nguyên: ``_reup`` là thứ Owner đăng, còn khung hình vẫn cần để chọn mốc về sau.

    Không bao giờ ném: đây là việc dọn dẹp nền.
    """
    import glob as _glob
    import time as _time

    removed = 0
    try:
        keep_days = int(runtime_settings.get_int("viral.keep_source_days", 7, db=db))
        if keep_days <= 0:
            return 0  # 0 = xoá ngay lúc xử lý, không còn gì để dọn ở đây
        cutoff = _time.time() - keep_days * 86400
        base = str(config.REUP_DIR)
        for path in _glob.glob(os.path.join(base, "*", "viral_*_*.*")):
            name = os.path.basename(path)
            if "_reup" in name.lower():
                continue
            if os.path.splitext(path)[1].lower() not in (".mp4", ".mkv", ".webm", ".mov"):
                continue
            # Bản gốc là bản cuối để cắt lại. Bản đã cắt đã mất thì không xóa nốt gốc.
            material_id = _viral_id_from_name(name)
            if material_id is not None and not _reup_still_on_disk(material_id):
                logger.info("Giữ file gốc #%s vì không còn bản đã cắt: %s", material_id, name)
                continue
            try:
                if os.path.getmtime(path) < cutoff:
                    os.remove(path)
                    removed += 1
            except OSError:
                pass
        if removed:
            logger.info("🗑️ Đã xoá %d file video gốc quá %d ngày (ADR-032).", removed, keep_days)
    except Exception as exc:
        logger.warning("Dọn file gốc quá hạn lỗi (%s) — bỏ qua.", exc)
    return removed


def _cleanup_orphaned_virals(db: Session):
    """
    Check if any ViralMaterial with target_page is pointing to a deleted page.
    If so, reset target_page to NULL so they get reassigned via round-robin.
    Runs every 1 hour to save performance.
    """
    global _last_orphan_cleanup_ts
    now = time.time()
    if (now - _last_orphan_cleanup_ts) < 3600:
        return
        
    _last_orphan_cleanup_ts = now
    
    try:
        from toolsauto.core.database.models import Account, ViralMaterial
        accounts = db.query(Account).filter(Account.is_active == True).all()
        
        active_pages = set()
        for acc in accounts:
            for p in (acc.managed_pages_list or []):
                if p.get("url"):
                    active_pages.add(p["url"])
            for t in (acc.target_pages_list or []):
                active_pages.add(t)
                
        if not active_pages:
            return  # Safety fallback: don't cleanup if no active pages at all
            
        virals = db.query(ViralMaterial).filter(
            ViralMaterial.status.in_([ViralStatus.NEW, ViralStatus.REUP]),
            ViralMaterial.target_page.isnot(None),
            ViralMaterial.target_page != ""
        ).all()
        
        orphans_fixed = 0
        for v in virals:
            if v.target_page not in active_pages:
                v.target_page = None
                orphans_fixed += 1
                
        if orphans_fixed > 0:
            logger.info("🧹 Auto-Cleaned %d orphaned viral materials (target page deleted).", orphans_fixed)

        # 2. Smart Cleanup: Tự động đào thải video ế
        import os
        stale_threshold = int(time.time()) - (runtime_settings.get_int('worker.maintenance.stale_threshold_hours', 48, db=db) * 3600)
        stale_virals = db.query(ViralMaterial).filter(
            ViralMaterial.status == ViralStatus.NEW,
            ViralMaterial.created_at < stale_threshold
        ).all()
        
        stale_count = 0
        for v in stale_virals:
            # Construction path based on deterministic naming: content/reup/<platform>/viral_<id>_*
            try:
                platform_subdir = os.path.join(str(config.REUP_DIR), v.platform or "unknown")
                if os.path.exists(platform_subdir):
                    import glob
                    pattern = os.path.join(platform_subdir, f"viral_{v.id}_*")
                    for matching_file in glob.glob(pattern):
                        try:
                            os.remove(matching_file)
                        except OSError:
                            pass
            except Exception:
                pass
            db.delete(v)
            stale_count += 1
            
        if stale_count > 0:
            logger.info("🗑️ Smart Cleanup: Đã xóa %d video ế quá hạn để dọn dung lượng.", stale_count)

        if orphans_fixed > 0 or stale_count > 0:
            db.commit()

    except Exception as e:
        db.rollback()
        logger.error("Error cleaning orphaned/stale virals: %s", e)

def _check_daily_summary(db):
    """Gửi báo cáo tổng hợp ngày nếu đến giờ."""
    global _last_summary_date
    from datetime import datetime
    from zoneinfo import ZoneInfo

    now_dt = datetime.now(ZoneInfo(config.TIMEZONE))
    today = now_dt.strftime("%Y-%m-%d")

    if now_dt.hour == DAILY_SUMMARY_HOUR and _last_summary_date != today:
        logger.info("Sending daily summary report...")
        try:
            NotifierService.notify_daily_summary(db)
            _last_summary_date = today
            logger.info("Daily summary sent successfully.")
        except Exception as e:
            db.rollback()
            logger.error("Daily summary failed: %s", e)


# Hourly tracker cho TikTok scraping (chạy mỗi 1 giờ, không mỗi 5 phút)
_last_tiktok_scrape_ts: float = 0
TIKTOK_SCRAPE_INTERVAL_SEC = runtime_settings.get_int('worker.maintenance.tiktok_scrape_sec', 3600)  # 1 giờ


def _scrape_tiktok_competitors(db):
    """
    Quét kênh TikTok đối thủ từ Account.competitor_urls.
    Chỉ chạy mỗi 1 giờ để tránh rate limit TikTok.
    """
    global _last_tiktok_scrape_ts

    now = time.time()
    if (now - _last_tiktok_scrape_ts) < TIKTOK_SCRAPE_INTERVAL_SEC:
        return

    _last_tiktok_scrape_ts = now
    logger.info("[TIKTOK] Running hourly TikTok competitor scan...")

    total_found, num_channels, *_rest = feature_hooks.call("viral.tiktok_scan", db)

    try:
        if total_found > 0:
            NotifierService._broadcast(
                f"🎵 <b>TikTok Auto-Discovery</b>\n"
                f"🔍 Quét {num_channels} kênh đối thủ\n"
                f"✅ Tìm thấy <b>{total_found}</b> video viral mới!"
            )
        elif num_channels > 0:
            # Không quét kênh nào thì KHÔNG nhắn: đường này đọc `competitor_urls` của account,
            # mà Owner đang có 0 account nên nó luôn quét 0 kênh — nhắn mỗi giờ là spam thuần,
            # và tin rác làm người ta bỏ qua cả những tin thật.
            min_views = feature_hooks.call("viral.min_views", db)
            # Lệnh thật là `/viral <min_views> <max_videos>`. `/viral_settings` CHƯA BAO GIỜ
            # tồn tại — bot trả "❓ Lệnh không hỗ trợ". Quảng cáo lệnh không có cũng là một
            # kiểu nhãn nói dối (ADR-033).
            NotifierService._broadcast(
                f"🎵 <b>TikTok Auto-Discovery</b>\n"
                f"🔍 Quét {num_channels} kênh đối thủ\n"
                f"📭 0 video đạt ngưỡng <b>{min_views:,}</b> views.\n"
                f"Đổi ngưỡng: nhắn <code>/viral {min_views} 50</code> hoặc Dashboard → Viral"
            )
    except Exception:
        pass

# Hourly Zombie Purge
_last_purge_ts: float = 0
PURGE_INTERVAL_SEC = runtime_settings.get_int('worker.maintenance.purge_interval_sec', 3600)  # 1 giờ

def _purge_zombies(db: Session | None = None):
    global _last_purge_ts

    now = time.time()
    if (now - _last_purge_ts) < PURGE_INTERVAL_SEC:
        return

    _last_purge_ts = now
    logger.info("Càn quét dọn dẹp Zombie Chrome/Xvfb / orphan ToolsAuto browsers...")
    if os.name != "nt":
        try:
            subprocess.run("pkill -9 -f 'chrome.*defunct'", shell=True, check=False)
        except OSError as e:
            logger.warning("Failed to purge linux zombies: %s", e)

    try:
        killed = SystemMonitorService().purge_orphan_toolsauto_browsers(db=db)
        if killed:
            logger.info("Orphan ToolsAuto browsers purged: %s", killed)
    except Exception as e:
        logger.warning("Failed to purge ToolsAuto orphan browsers: %s", e)

# ── Competitor Discovery (chạy 24h/lần, ban đêm) ──────────────────────
_last_discovery_ts: float = 0
DISCOVERY_INTERVAL_SEC = runtime_settings.get_int('worker.maintenance.discovery_interval_sec', 86400)  # 24 giờ
DISCOVERY_NIGHT_START = 2   # 2 AM
DISCOVERY_NIGHT_END = 5     # 5 AM
DISCOVERY_MAX_KEYWORDS = 3
DISCOVERY_DELAY_BETWEEN_SEC = 600  # 10 phút giữa mỗi keyword

# ── DRAFT Sweeper: chuyển DRAFT (caption done) → PENDING ──────────────
def _take_exit_command(db, state) -> bool:
    """Nhận lệnh khởi động lại đúng một lần: xoá lệnh trước khi thoát. Không xoá thì tiến trình mới đọc lại đúng lệnh đó
    và thoát tiếp, tới khi pm2 bỏ cuộc (PLAN-271)."""
    command = state.pending_command
    if command not in ("REQUEST_EXIT", "RESTART_REQUESTED"):
        return False
    WorkerService.clear_command(db)
    logger.warning("Received pending command: %s. Graceful exit requested.", command)
    return True


def _sweep_orphaned_drafts(db):
    """Move DRAFT jobs without [AI_GENERATE] marker to PENDING.
    These are jobs where AI already finished caption but status wasn't transitioned."""
    from sqlalchemy import text as _sql_text
    try:
        result = db.execute(_sql_text("""
            UPDATE jobs
            SET status = 'PENDING'
            WHERE status = 'DRAFT'
              AND (caption IS NULL OR caption NOT LIKE '%[AI_GENERATE]%')
              AND tries < max_tries
              AND (last_error IS NULL OR last_error = '')
        """))
        db.commit()
        count = result.rowcount
        if count > 0:
            logger.info("[MAINT] Swept %d orphaned DRAFT jobs -> PENDING", count)
        return count
    except Exception as e:
        db.rollback()
        logger.error("[MAINT] DRAFT sweep failed: %s", e)
        return 0


# ── Zombie Cleanup: DRAFT/PENDING exhausted tries → FAILED ────────────
def _sweep_zombie_jobs(db):
    """Move exhausted-tries DRAFT/PENDING jobs to FAILED."""
    from sqlalchemy import text as _sql_text
    try:
        result = db.execute(_sql_text("""
            UPDATE jobs
            SET status = 'FAILED',
                last_error = COALESCE(NULLIF(last_error, ''), 'Exhausted max tries without success')
            WHERE status IN ('DRAFT', 'PENDING')
              AND tries >= max_tries
              AND max_tries > 0
        """))
        db.commit()
        count = result.rowcount
        if count > 0:
            logger.info("[MAINT] Moved %d zombie jobs (exhausted tries) -> FAILED", count)
        return count
    except Exception as e:
        db.rollback()
        logger.error("[MAINT] Zombie sweep failed: %s", e)
        return 0


# ── Page Insights Scraper (chạy 12h/lần, managed subprocess) ──────────
_last_insights_ts: float = 0
INSIGHTS_INTERVAL_SEC = 43200  # 12 giờ
_insights_process = None  # Track subprocess PID
INSIGHTS_TIMEOUT_SEC = 1800  # 30 phút max

def _scrape_page_insights():
    global _last_insights_ts, _insights_process
    now = time.time()

    # Check if previous process is still running
    if _insights_process is not None:
        poll = _insights_process.poll()
        if poll is None:
            # Still running — check timeout
            start_time = getattr(_insights_process, '_start_time', now)
            if (now - start_time) > INSIGHTS_TIMEOUT_SEC:
                logger.warning("[INSIGHTS] Subprocess timed out after %ds. Killing.", INSIGHTS_TIMEOUT_SEC)
                try:
                    _insights_process.kill()
                    try:
                        _insights_process.wait(timeout=5)
                    except Exception:
                        pass
                except Exception:
                    pass
                _insights_process = None
            else:
                return  # Still running within timeout
        else:
            if poll != 0:
                logger.warning("[INSIGHTS] Subprocess exited with code %d", poll)
            else:
                logger.info("[INSIGHTS] Subprocess completed successfully")
            _insights_process = None

    if (now - _last_insights_ts) < INSIGHTS_INTERVAL_SEC:
        return
    _last_insights_ts = now
    logger.info("Starting Page Insights Scraper (managed subprocess)...")
    try:
        scraper_path = str(config.BASE_DIR / "scripts" / "archive" / "scrape_insights.py")
        proc = subprocess.Popen([sys.executable, scraper_path])
        proc._start_time = now  # Track start time for timeout
        _insights_process = proc
        logger.info("[INSIGHTS] Started subprocess PID=%d", proc.pid)
    except Exception as e:
        logger.error("Failed to start scrape_insights.py: %s", e)


def _run_competitor_discovery(db=None):
    """Scan TikTok hashtags to discover new competitor channels.

    Runs once per 24h, during nighttime hours (02:00-05:00).
    Picks 2-3 random keywords per account, delays 10min between searches.
    """
    global _last_discovery_ts
    import random
    import datetime
    from zoneinfo import ZoneInfo

    now = time.time()
    if (now - _last_discovery_ts) < DISCOVERY_INTERVAL_SEC:
        return

    try:
        tz = ZoneInfo(config.TIMEZONE)
    except Exception:
        tz = ZoneInfo("Asia/Ho_Chi_Minh")
    current_hour = datetime.datetime.now(tz).hour
    if not (DISCOVERY_NIGHT_START <= current_hour < DISCOVERY_NIGHT_END):
        return

    _last_discovery_ts = now
    logger.info("[DISCOVERY] Starting nightly competitor discovery scan...")

    from toolsauto.core.database.models import Account
    from toolsauto.core.account import get_discovery_keywords

    with SessionLocal() as s:
        accounts = s.query(Account).filter(Account.is_active == True).all()
        account_data = [(acc.id, acc.name, get_discovery_keywords(acc)) for acc in accounts]

    if not account_data:
        logger.info("[DISCOVERY] No active accounts.")
        return

    total_found = 0

    for acc_id, acc_name, keywords in account_data:
        if not keywords:
            continue

        selected = random.sample(keywords, min(DISCOVERY_MAX_KEYWORDS, len(keywords)))
        logger.info("[DISCOVERY] Account '%s': scanning %d/%d keywords: %s",
                    acc_name, len(selected), len(keywords), selected)

        for kw in selected:
            if not RUNNING:
                return
            try:
                with SessionLocal() as kw_db:
                    found = feature_hooks.call("viral.discover_keyword", kw, acc_id, kw_db)
                    kw_db.commit()
                total_found += found
                logger.info("[DISCOVERY] Keyword '%s' for '%s': %d new channels", kw, acc_name, found)
            except Exception as e:
                logger.error("[DISCOVERY] Error scanning keyword '%s': %s", kw, str(e)[:200])

            if DISCOVERY_DELAY_BETWEEN_SEC > 0 and RUNNING:
                logger.info("[DISCOVERY] Sleeping %ds before next keyword...", DISCOVERY_DELAY_BETWEEN_SEC)
                shutdown.wait(DISCOVERY_DELAY_BETWEEN_SEC)

    if total_found > 0:
        logger.info("[DISCOVERY] Nightly scan complete. %d new channels discovered.", total_found)
        try:
            NotifierService._broadcast(
                f"🔍 <b>Competitor Discovery</b>\n"
                f"🌙 Quét đêm hoàn tất\n"
                f"✅ Phát hiện <b>{total_found}</b> kênh đối thủ mới!\n"
                f"📋 Vào Dashboard → Kênh Đối Thủ Mới Khám Phá để duyệt."
            )
        except Exception:
            pass
    else:
        logger.info("[DISCOVERY] Nightly scan complete. No new channels above threshold.")


def _run_strategic_boost(db):
    """
    Autonomous Boosting: Detect exploding pages and trigger reups.
    Runs every 2 hours.
    """
    global _last_boost_ts
    now = time.time()
    if (now - _last_boost_ts) < config.STRATEGIC_BOOST_INTERVAL_SEC:
        return
    _last_boost_ts = now
    logger.info("🕒 Starting Autonomous Strategic Boosting Scan...")
    try:
        feature_hooks.call("facebook.strategic_boost", db)
    except Exception as e:
        logger.error(f"[STRATEGIC] Auto-boost failed: {e}")


def _run_storage_cleanup() -> None:
    """Periodic 6-hour storage cleanup task (Milestone 1).

    Executes StorageCleanupService.run_all with comprehensive failure isolation.
    """
    global _last_storage_cleanup_ts
    now = time.time()
    if (now - _last_storage_cleanup_ts) < STORAGE_CLEANUP_INTERVAL_SEC:
        return

    _last_storage_cleanup_ts = now
    logger.info("[MAINT] Bat dau chay don dep luu tru dinh ky (6 gio)...")
    try:
        from toolsauto.features.maintenance.storage_cleanup_service import StorageCleanupService

        res = StorageCleanupService.run_all(dry_run=False, retention_days=7)
        reclaimed_mb = res.reclaimed_bytes / (1024 * 1024)
        logger.info(
            "[MAINT] Don dep luu tru hoan tat: Giai phong %.2f MB | Videos: %d | Profiles: %d | Logs: %d",
            reclaimed_mb,
            res.media_files_deleted,
            res.profiles_cleaned,
            res.logs_cleaned,
        )
        if res.errors:
            logger.warning("[MAINT] Co %d canh bao/loi khi don dep: %s", len(res.errors), res.errors[:3])
    except Exception as exc:
        logger.exception("[MAINT] Loi khi chay don dep luu tru dinh ky: %s", exc)


def run_loop():
    """Main Maintenance loop."""
    global RUNNING, CURRENT_POLLER
    logger.info("Maintenance Worker started. Press Ctrl+C to stop.")

    register_feature_hooks()
    register_signals()
    
    if config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID:
        NotifierService.register(TelegramNotifier(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHAT_ID))
        logger.info("Telegram notifier registered.")
        
        # Start polling thread cho inline button callbacks
        CURRENT_POLLER = feature_hooks.call(
            "telegram.make_poller",
            config.TELEGRAM_BOT_TOKEN,
            config.TELEGRAM_CHAT_ID,
        )
        CURRENT_POLLER.start()

        # ADR-034: bộ nhận lệnh CHỈ sống trong tiến trình này. Chạy `start.ps1` thường là
        # không có bot mà không có gì báo — Owner nhắn vào chat, không ai trả lời, thế thôi.
        # Một dòng chào lúc khởi động biến cái chết âm thầm đó thành thấy được.
        try:
            NotifierService.notify_bot_ready()
        except Exception as exc:
            logger.debug("Không gửi được lời chào bot: %s", exc)
        
    logger.info(
        "Entering Maintenance polling loop. Tick=%ss (%.1f minutes)",
        config.MAINT_LOOP_SLEEP_SEC,
        config.MAINT_LOOP_SLEEP_SEC / 60.0,
    )
    
    while RUNNING:
        try:
            should_exit = False
            is_paused = False
            backlog = 0

            with SessionLocal() as db:
                try:
                    state = WorkerService.get_or_create_state(db)

                    # Apply runtime overrides from DB (/console/cai-dat) so cap values take effect immediately.
                    try:
                        from toolsauto.core.settings import apply_runtime_overrides_to_config
                        apply_runtime_overrides_to_config(db)
                    except Exception:
                        db.rollback()

                    if _take_exit_command(db, state):
                        should_exit = True
                    elif state.worker_status == "PAUSED":
                        is_paused = True
                    else:
                        logger.info("Running routine maintenance tasks...")

                        # 1. Cleanup old media files and temp files
                        CleanupService.run(db)
                        SystemMonitorService().cleanup_temp_files()

                        # 2a. Buffer đã gửi thì đánh dấu video đã đăng (cùng nút Đã đăng).
                        try:
                            from toolsauto.features.buffer.sync_posted import sync_sent_marks
                            sync_sent_marks(db)
                        except Exception as exc:
                            db.rollback()
                            logger.error("[Buffer] sync da dang failed: %s", exc)

                        # Món trong video → trang trên web. Ghi trước khi xếp lịch để lời bài có link sống.
                        try:
                            video_page.export(db)
                        except Exception as exc:
                            db.rollback()
                            logger.error("[Video-Page] ghi trang video failed: %s", exc)

                        # Trang mất kết nối / key hết lượt → thông báo ở trang Key Buffer.
                        try:
                            from toolsauto.features.buffer.health import refresh as refresh_buffer_health
                            refresh_buffer_health()
                        except Exception as exc:
                            logger.error("[Buffer] kiem tra tinh trang key failed: %s", exc)

                        # Video lên view → báo Telegram (PLAN-256). Không gọi Buffer.
                        try:
                            view_watch.check(db)
                        except Exception as exc:
                            logger.error("[View] kiem tra view failed: %s", exc)

                        # Video READY đã có caption nhưng lần hỏi suất bị 429 nên chưa thành job.
                        # Chỉ xếp 1 bài/vòng, và chỉ khi còn key chưa cooldown.
                        try:
                            from toolsauto.features.buffer.client import any_key_can_publish, soonest_cooldown_seconds
                            from toolsauto.features.buffer.manager import get_buffer_manager
                            from toolsauto.features.buffer.queue_job import sweep_unscheduled_ready

                            keys = get_buffer_manager().get_keys()
                            if any_key_can_publish(keys):
                                scheduled = sweep_unscheduled_ready(db, limit=1)
                                if scheduled:
                                    logger.info("[Buffer] Tu xep lich %s video READY", scheduled)
                            else:
                                logger.info(
                                    "[Buffer] Tam dung tu xep lich — moi key dang cooldown, con %ss",
                                    soonest_cooldown_seconds(keys),
                                )
                        except Exception as exc:
                            db.rollback()
                            logger.error("[Buffer] sweep schedule failed: %s", exc)

                        # 2b. Cleanup orphaned virals (hourly)
                        _cleanup_orphaned_virals(db)
                        cleanup_old_source_files(db)
                        drop_ready_without_file(db)

                        # Thư mục video cho Muse AI (PLAN-222)
                        try:
                            muse = sync_folder(db)
                            if muse["added"] or muse["removed"] or muse["taken"]:
                                logger.info("[Muse] thu muc: %s", muse)
                        except Exception as exc:
                            db.rollback()
                            logger.error("[Muse] dong bo thu muc failed: %s", exc)

                        # 2c. Sweep orphaned DRAFTs → PENDING (every tick)
                        _sweep_orphaned_drafts(db)

                        # 2d. Sweep zombie jobs (exhausted tries) → FAILED
                        _sweep_zombie_jobs(db)

                        # 3. Recover crashed/stale jobs (Self-healing)
                        logger.info("Checking for crashed/stale jobs to recover...")
                        from toolsauto.core.queue.queue import QueueService
                        recovered = QueueService.recover_crashed_jobs(db, config.WORKER_CRASH_THRESHOLD_SECONDS)
                        if recovered > 0:
                            logger.warning(f"Self-healing: Recovered {recovered} stale jobs.")

                        # 4. Daily Summary Report
                        _check_daily_summary(db)

                        # 5. Autonomous Strategic Boosting (Auto-Push)
                        _run_strategic_boost(db)

                        # Alerts (queue pressure + resources) with cooldown
                        SystemMonitorService().maybe_alert_queue_and_resources(db)

                        backlog = _pending_backlog(db)
                    db.commit()
                except Exception:
                    db.rollback()
                    raise

            if should_exit:
                break
            if is_paused:
                shutdown.wait(config.MAINT_LOOP_SLEEP_SEC)
                continue
            if not RUNNING:
                break

            # 2. Kiểm view 24h bài FB (MetricsChecker) — TẮT (PLAN-166 đợt 4): chỉ chọn job FB có tài khoản +
            # post_url; job Buffer không có nên không bao giờ chạy. Đăng trực tiếp FB đã gỡ.

            # Heavy tasks executed in isolated short transactions
            if backlog >= MAINT_SKIP_HEAVY_WHEN_PENDING:
                logger.info(
                    "[MAINT] FB backlog=%d >= %d. Skipping heavy tasks (viral ingest/tiktok scan/discovery) this sweep.",
                    backlog,
                    MAINT_SKIP_HEAVY_WHEN_PENDING,
                )
            else:
                # 4. Process viral materials → AWAITING_STYLE jobs (yt-dlp heavy)
                try:
                    with SessionLocal() as db:
                        feature_hooks.call("viral.process_all", db)
                        db.commit()
                except Exception as e:
                    logger.error("[MAINT] viral.process_all failed: %s", e)

                if not RUNNING:
                    break

                # 5. Auto-discover TikTok competitor videos (hourly)
                try:
                    with SessionLocal() as db:
                        _scrape_tiktok_competitors(db)
                        db.commit()
                except Exception as e:
                    logger.error("[MAINT] _scrape_tiktok_competitors failed: %s", e)

                if not RUNNING:
                    break

                # 5b. Nguồn tự động (ADR-019) — độc lập account; tự giãn 1 lần/giờ mỗi nguồn
                try:
                    with SessionLocal() as db:
                        feature_hooks.call("viral.scan_sources", db)
                        db.commit()
                except Exception as e:
                    logger.error("[VIRAL_SOURCES] scan_sources failed: %s", e)

                if not RUNNING:
                    break

                # 7. Competitor Discovery (nightly, 24h interval)
                _run_competitor_discovery()

            if not RUNNING:
                break

            # 6. Purge Zombie Chrome processes (hourly) — keep, but cheap.
            try:
                with SessionLocal() as db:
                    _purge_zombies(db)
                    db.commit()
            except Exception as e:
                logger.error("[MAINT] _purge_zombies failed: %s", e)

            # 8. Page Insights Scraper — TẮT (PLAN-165, chủ bot duyệt 08/11): cào insights page FB bằng các
            # tài khoản FB đã bỏ (đều INVALID), không còn ai đọc kết quả. Hàm giữ lại cho test / bật lại.

            # 9. Storage retention & cleanup (6h interval)
            _run_storage_cleanup()

            logger.info("Hoan tat mot vong maintenance dinh ky.")
            with SessionLocal() as db:
                heartbeat.ping(heartbeat.KEY_MAINTENANCE, db=db)  # ADR-014
                db.commit()

            if RUNNING:
                # Sleep between maintenance sweeps
                shutdown.wait(config.MAINT_LOOP_SLEEP_SEC)

        except Exception:
            logger.exception("Maintenance Worker encountered a core loop error. Will retry.")
            shutdown.wait(config.MAINT_LOOP_SLEEP_SEC)
            
    logger.info("Maintenance Worker process completed gracefully.")

if __name__ == "__main__":
    run_loop()

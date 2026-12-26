import os
import shutil
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Load .env from repo root only; never override existing process env (PM2/system).
load_dotenv(BASE_DIR / ".env", override=False)

# Storage Layout (PLAN-003)
STORAGE_DIR = Path(os.getenv("STORAGE_DIR", str(BASE_DIR / "storage")))

# --- Sao luu ngoai vi sang thu muc dong bo dam may (ADR-012) ---
# Backup nam cung o dia voi du lieu thi hong o la mat ca hai. DRIVE_ROOT_DIR tro
# toi thu muc Google Drive for Desktop da gan (vi du "G:/My Drive/ToolsAuto").
# CHI chep ban dump va video da xu ly. TUYET DOI khong chep DB dang chay hay
# profile trinh duyet: Drive dong bo lien tuc se lam hong chung.
DRIVE_COPY_ENABLED = os.getenv("DRIVE_COPY_ENABLED", "false").strip().lower() in ("1", "true", "yes")
DRIVE_ROOT_DIR = os.getenv("DRIVE_ROOT_DIR", "").strip()
DRIVE_COPY_BACKUPS = os.getenv("DRIVE_COPY_BACKUPS", "true").strip().lower() in ("1", "true", "yes")
DRIVE_COPY_VIDEOS = os.getenv("DRIVE_COPY_VIDEOS", "false").strip().lower() in ("1", "true", "yes")
STORAGE_DB_DIR = STORAGE_DIR / "db"
# Runtime JSON/state (ADR: not at repo root — survives deploy git reset on untracked storage/)
RUNTIME_CONFIG_DIR = STORAGE_DB_DIR / "config"
GEMINI_COOKIES_FILE = RUNTIME_CONFIG_DIR / "gemini_cookies.json"
GEMINI_COOKIES_INVALID_FLAG = RUNTIME_CONFIG_DIR / "gemini_cookies_invalid"
AI_PERSONA_FILE = RUNTIME_CONFIG_DIR / "ai_persona.json"
NINE_ROUTER_CONFIG_FILE = RUNTIME_CONFIG_DIR / "9router_config.json"
NINE_ROUTER_RUNTIME_FILE = RUNTIME_CONFIG_DIR / "9router_runtime.json"
DRM_EVIDENCE_FILE = RUNTIME_CONFIG_DIR / "drm_evidence.json"
TIKTOK_RATE_LIMITS_FILE = RUNTIME_CONFIG_DIR / "tiktok_rate_limits.json"
VIRAL_SOURCE_REST_FILE = RUNTIME_CONFIG_DIR / "viral_source_rest.json"  # PLAN-161

STORAGE_PROFILES_DIR = STORAGE_DIR / "profiles"
STORAGE_MEDIA_DIR = STORAGE_DIR / "media"
STORAGE_REUP_DIR = STORAGE_MEDIA_DIR / "reup"
STORAGE_THUMBS_DIR = STORAGE_MEDIA_DIR / "thumbs"
STORAGE_CONTENT_DIR = STORAGE_MEDIA_DIR / "content"
STORAGE_INTROS_DIR = STORAGE_MEDIA_DIR / "intros"
STORAGE_OUTROS_DIR = STORAGE_MEDIA_DIR / "outros"
THREADS_MEDIA_DIR = STORAGE_MEDIA_DIR / "threads"
# ADR-043: kho TẢI VỀ (bản gốc, không reup) — tách hẳn khỏi REUP_DIR để không lọt vào luồng viral.
DOWNLOADS_DIR = STORAGE_MEDIA_DIR / "tai-ve"

LEGACY_DATA_DIR = BASE_DIR / "data"
LEGACY_CONTENT_DIR = BASE_DIR / "content"
LEGACY_REUP_DIR = BASE_DIR / "reup_videos"
LEGACY_PROFILES_DIR = BASE_DIR / "profiles"
LEGACY_THUMB_DIR = BASE_DIR / "thumbnails"
LEGACY_OUTPUTS_DIR = BASE_DIR / "outputs"

# Storage cutover mode:
# - legacy (default): keeps current runtime paths stable.
# - storage: routes runtime to storage/ layout.
STORAGE_LAYOUT_MODE = (os.getenv("STORAGE_LAYOUT_MODE", "storage") or "storage").strip().lower()
if STORAGE_LAYOUT_MODE not in {"legacy", "storage"}:
    STORAGE_LAYOUT_MODE = "legacy"

if STORAGE_LAYOUT_MODE == "storage":
    DATA_DIR = STORAGE_DB_DIR
    CONTENT_DIR = STORAGE_CONTENT_DIR
    REUP_DIR = STORAGE_REUP_DIR
    PROFILES_DIR = STORAGE_PROFILES_DIR
    THUMB_DIR = STORAGE_THUMBS_DIR
    OUTPUTS_DIR = CONTENT_DIR / "outputs"
else:
    DATA_DIR = LEGACY_DATA_DIR
    CONTENT_DIR = LEGACY_CONTENT_DIR
    REUP_DIR = LEGACY_REUP_DIR
    PROFILES_DIR = LEGACY_PROFILES_DIR
    THUMB_DIR = LEGACY_THUMB_DIR
    OUTPUTS_DIR = LEGACY_OUTPUTS_DIR

# Backward-compatible aliases used across the codebase.
# DONE_DIR / FAILED_DIR: legacy archive folders — cleanup deletes media in place (no move).
# Not mkdir'd; kept for path/docs compat only.
DONE_DIR = CONTENT_DIR / "done"
FAILED_DIR = CONTENT_DIR / "failed"
CONTENT_PROFILES_DIR = PROFILES_DIR
LOGS_DIR = BASE_DIR / "storage" / "logs"  # PLAN-263: log nằm cùng dữ liệu chạy, không ở gốc kho
DEBUG_STEPS_DIR = LOGS_DIR / "debug_steps"
CONTENT_MEDIA_DIR = CONTENT_DIR / "media"
# Legacy alias only — no job inbox/watcher. Do not drop files here expecting jobs.
# Prefer CONTENT_MEDIA_DIR (UI upload) or REUP_DIR (viral). Kept for path compat; not mkdir'd.
CONTENT_VIDEO_DIR = CONTENT_DIR / "videos"
CONTENT_PROCESSED_DIR = CONTENT_DIR / "processed"

# Database
DB_PATH = os.environ.get("DB_PATH") or str(DATA_DIR / "auto_publisher.db")
# Change default to PostgreSQL, but allow env override
DATABASE_URL = os.environ.get("DATABASE_URL") or "postgresql+psycopg2://admin:admin@localhost/toolsauto_db"

# Local dev web (start.ps1 / manage.py serve)
WEB_PORT = int(os.getenv("WEB_PORT", "8002"))

# Authentication & Security
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "").strip()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "").strip()
SECRET_KEY = os.getenv("SECRET_KEY", "").strip()
COOKIE_SYNC_SECRET = os.getenv("COOKIE_SYNC_SECRET", "").strip()
# Opt-in only: GET /login?username=&password= (leaks to logs/Referer). Keep off in production.
ALLOW_QUERY_LOGIN = os.getenv("ALLOW_QUERY_LOGIN", "false").strip().lower() in {"1", "true", "yes"}
# SQL console: SELECT always allowed (auth); writes require explicit opt-in.
SQL_CONSOLE_WRITES_ENABLED = os.getenv("SQL_CONSOLE_WRITES_ENABLED", "false").strip().lower() in {"1", "true", "yes"}
# System panel: git reset / pm2 delete all / restart-all require explicit opt-in.
SYSPANEL_DESTRUCTIVE_ENABLED = os.getenv("SYSPANEL_DESTRUCTIVE_ENABLED", "false").strip().lower() in {"1", "true", "yes"}

if not ADMIN_USERNAME or not ADMIN_PASSWORD or not SECRET_KEY:
    import sys
    print(
        "CRITICAL: ADMIN_USERNAME, ADMIN_PASSWORD, and SECRET_KEY must be set in .env.",
        file=sys.stderr,
    )
    sys.exit(1)

# Worker Settings
WORKER_TICK_SECONDS = int(os.getenv("WORKER_TICK_SECONDS", "20"))
# PHAI lon hon PUBLISHER_PUBLISH_DEADLINE_SEC. Nguong nay tung la 120s trong khi
# deadline mot job la 900s, nen mot job KHOE dang giu browser (PLAN-056 cho phep
# cho upload toi 420s cho video dai) chi can lo 2 nhip heartbeat la bi dat ve
# PENDING roi bi worker khac claim -> dang trung bai (AUDIT-001 P0-1C).
# Danh doi co chu y: job crash that nam lau hon truoc khi duoc recover, doi lay
# viec khong bao gio cuop job dang chay khoe.
WORKER_CRASH_THRESHOLD_SECONDS = int(os.getenv("WORKER_CRASH_THRESHOLD_SECONDS", "1200")) # 20 minutes
WORKER_MAX_BATCH_SIZE = int(os.getenv("WORKER_MAX_BATCH_SIZE", "3"))
MAX_FILES_PER_BATCH = int(os.getenv("MAX_FILES_PER_BATCH", "50"))
SAFE_MODE = os.getenv("SAFE_MODE", "false").lower() == "true"
TIMEZONE = os.getenv("TIMEZONE", "Asia/Ho_Chi_Minh")

# FFmpeg Media Processing
FFMPEG_ENABLED = os.getenv("FFMPEG_ENABLED", "true").lower() == "true"
FFMPEG_PROFILE = os.getenv("FFMPEG_PROFILE", "reels")  # reels | feed | compress_only
FFMPEG_CRF = int(os.getenv("FFMPEG_CRF", "28"))

# FFmpeg Watermark (auto-enabled when file exists)
FFMPEG_WATERMARK_PATH = os.getenv(
    "FFMPEG_WATERMARK_PATH", str(CONTENT_DIR / "watermark.png")
)
FFMPEG_WATERMARK_POSITION = os.getenv("FFMPEG_WATERMARK_POSITION", "bottom_right")  # top_left|top_right|bottom_left|bottom_right
FFMPEG_WATERMARK_OPACITY = float(os.getenv("FFMPEG_WATERMARK_OPACITY", "0.4"))  # 0.0 - 1.0

# VideoProtector (DRM)
DRM_ENABLED = os.getenv("DRM_ENABLED", "true").lower() == "true"
DRM_WATERMARK_TEXT = os.getenv("DRM_WATERMARK_TEXT", "z")

def iter_pm2_log_directories():
    seen = set()
    for p in (
        Path.home() / ".pm2" / "logs",
        Path("/root/.pm2/logs"),
    ):
        s = str(p)
        if s not in seen:
            seen.add(s)
            yield p
    try:
        for entry in os.scandir("/home"):
            if entry.is_dir():
                p = Path(entry.path) / ".pm2" / "logs"
                s = str(p)
                if s not in seen:
                    seen.add(s)
                    yield p
    except Exception:
        pass


# Facebook / Playwright Settings
# Default false = headed (mở cửa sổ) — posting integrity. Env true/false still overrides.
FACEBOOK_PLAYWRIGHT_HEADLESS = os.getenv('FACEBOOK_PLAYWRIGHT_HEADLESS', 'false').lower() == 'true'
PLAYWRIGHT_DEFAULT_TIMEOUT_MS = int(os.getenv('PLAYWRIGHT_DEFAULT_TIMEOUT_MS', '60000'))

# AI / Google AI Studio (Gemini)
# Buffer GraphQL (https://api.buffer.com). Key: Buffer Settings → API. Không log giá trị.
BUFFER_API_KEY = os.getenv("BUFFER_API_KEY", "")
BUFFER_API_KEYS = os.getenv("BUFFER_API_KEYS", "")

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY", "")
GOOGLE_API_KEY = GEMINI_API_KEY  # alias

# OpenRouter (OpenAI-compatible; use free models e.g. openrouter/free or *:free)
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = (os.getenv("OPENROUTER_BASE_URL") or "https://openrouter.ai/api/v1").strip()
OPENROUTER_MODEL = (os.getenv("OPENROUTER_MODEL") or "openrouter/free").strip()

# When pipeline (9Router + native) fails, fall back to Gemini Web RPA (cookies).
USE_RPA_FALLBACK = os.getenv("USE_RPA_FALLBACK", "true").lower() == "true"

# 9Router Gateway (centralized; avoid hardcoded fallbacks in services)
ROUTER_BASE_URL = (os.getenv("ROUTER_BASE_URL") or "http://localhost:20128/v1").strip()

# muse2api: dịch vụ riêng, chỉ nghe trong máy (systemd `muse2api`).
MUSE2API_URL = (os.getenv("MUSE2API_URL") or "http://127.0.0.1:18610").strip().rstrip("/")
MUSE2API_KEY_FILE = Path(os.getenv("MUSE2API_KEY_FILE") or "/home/vu/muse2api/data/api_key")
MUSE_LOGIN_STATE_FILE = Path(os.getenv("MUSE_LOGIN_STATE_FILE") or RUNTIME_CONFIG_DIR / "muse_login.json")
MUSE_LOGIN_PROFILE_DIR = Path(os.getenv("MUSE_LOGIN_PROFILE_DIR") or STORAGE_PROFILES_DIR / "muse_login")
MUSE_LOGIN_CODE_FILE = Path(os.getenv("MUSE_LOGIN_CODE_FILE") or RUNTIME_CONFIG_DIR / "muse_login_code.txt")


# AI / Prompts (BrainFactory)
PERSONA_PROMPT_BEAUTY = os.getenv("PERSONA_PROMPT_BEAUTY", """Bạn là Chuyên gia Tư vấn Chăm sóc Da & Làm đẹp (Beauty Expert). 
Giọng văn: Tận tâm, am hiểu kiến thức chuyên môn nhưng dễ hiểu, tập trung vào sự tự tin và vẻ đẹp tự nhiên.
Ưu tiên: Phân tích thành phần, công dụng và cảm giác khi sử dụng trên da.""")

PERSONA_PROMPT_FASHION = os.getenv("PERSONA_PROMPT_FASHION", """Bạn là Stylist/Fashion Blogger nổi tiếng. 
Giọng văn: Gu thẩm mỹ cao, cập nhật xu hướng, năng động, gợi cảm hứng về phong cách cá nhân.
Ưu tiên: Cách phối đồ, chất liệu, tính ứng dụng và sự tự tin khi diện trang phục.""")

PERSONA_PROMPT_TECH = os.getenv("PERSONA_PROMPT_TECH", """Bạn là Reviewer Công nghệ (Tech Geek). 
Giọng văn: Khách quan, tập trung vào tính năng thực tế, thông số nổi bật và trải nghiệm người dùng.
Ưu tiên: Giải quyết vấn đề (pain-point), sự tiện lợi và tính đột phá của sản phẩm.""")

PERSONA_PROMPT_HOME = os.getenv("PERSONA_PROMPT_HOME", """Bạn là Chuyên gia Chăm sóc Nhà cửa & Đời sống (Home Expert). 
Giọng văn: Ấm áp, ngăn nắp, tập trung vào sự tiện nghi và niềm vui khi chăm sóc tổ ấm.
Ưu tiên: Tính năng tiết kiệm thời gian, sự bền bỉ và vẻ đẹp của không gian sống.""")

PERSONA_PROMPT_FUNNY = os.getenv("PERSONA_PROMPT_FUNNY", """Bạn là Content Creator mảng Giải trí (Gen-Z Creative). 
Giọng văn: Lầy lội, hài hước, dùng nhiều tiếng lóng trending, bắt trend cực nhanh.
Ưu tiên: Sự bất ngờ (punchline), khả năng gây tranh luận hoặc chia sẻ mạnh (viral factor).""")

PERSONA_PROMPT_GENERAL = os.getenv("PERSONA_PROMPT_GENERAL", """Bạn là Chuyên gia Marketing & Copywriter thực chiến with 10 years experience.
Giọng văn: Chuyên nghiệp, thu hút, tối ưu tỷ lệ chuyển đổi.
Ưu tiên: Sự rõ ràng, hook mạnh và thông điệp súc tích.
Yêu cầu bổ sung: Luôn giải thích ngắn gọn lý do tại sao chọn hướng tiếp cận này (reasoning).""")

VISUAL_HOOK_INSTRUCTION = os.getenv("VISUAL_HOOK_INSTRUCTION", """[VISUAL HOOK ANALYSIS]
Hãy soi kỹ 2 khung hình đầu tiên trong ảnh Collage (tương ứng với 3 giây đầu của video). 
1. Visual Hook là gì? (Ví dụ: Một hành động bất ngờ, một gương mặt đẹp, một hiệu ứng lạ).
2. Hãy viết 1 câu HOOK (Tiêu đề) cực mạnh để CỘNG HƯỞNG với visual hook đó. Mục tiêu: Người dùng không thể lướt qua.
3. Giải thích tại sao visual hook này lại hiệu quả (reasoning).""")

ENGAGEMENT_SECRETS = os.getenv("ENGAGEMENT_SECRETS", """[ALGORITHM SECRETS - TĂNG TƯƠNG TÁC]
- Không bao giờ bắt đầu bằng lời chào. Vào thẳng vấn đề (The Hook).
- Sử dụng các kỹ thuật Curiosity Gap (Khoảng trống tò mò). Thách thức người xem bằng một câu hỏi hoặc khẳng định gây sốc.
- Hashtag tối ưu: Sử dụng công thức [Niche] + [Keyword] + [Trending] để lọt vào đúng tệp khách hàng.""")

# AI / Whisper Settings
WHISPER_MODEL_SIZE = os.getenv("WHISPER_MODEL_SIZE", "medium")  # tiny|base|small|medium

# Content Length Limits (production-optimized)
MAX_CAPTION_LENGTH = int(os.getenv("MAX_CAPTION_LENGTH", "600"))
MAX_TRANSCRIPT_LENGTH = int(os.getenv("MAX_TRANSCRIPT_LENGTH", "1500"))
MAX_HASHTAGS = int(os.getenv("MAX_HASHTAGS", "6"))
MAX_KEYWORDS = int(os.getenv("MAX_KEYWORDS", "6"))

# Idle Engagement (Account Warming)
IDLE_ENGAGEMENT_ENABLED = os.getenv("IDLE_ENGAGEMENT_ENABLED", "true").lower() == "true"
IDLE_ENGAGEMENT_PROBABILITY = float(os.getenv("IDLE_ENGAGEMENT_PROBABILITY", "0.30"))  # 30% chance when idle
IDLE_MAX_DURATION_SECONDS = int(os.getenv("IDLE_MAX_DURATION_SECONDS", "90"))  # Hard timeout per session

# Telegram Notifications (set via env — no secrets in repo)
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# Redirect Service (Vercel) — no unsafe default; set VERCEL_REDIRECT_URL in .env when using hosted redirect
VERCEL_REDIRECT_URL = (os.getenv("VERCEL_REDIRECT_URL") or "").strip().rstrip("/")

# TikWM fallback API (viral_processor when yt-dlp fails on TikTok); defaults preserve prior behavior
TIKWM_API_BASE = (os.getenv("TIKWM_API_BASE") or "https://www.tikwm.com/api").strip().rstrip("/")
TIKWM_API_TIMEOUT_SEC = float(os.getenv("TIKWM_API_TIMEOUT_SEC", "15"))
TIKWM_VIDEO_DOWNLOAD_TIMEOUT_SEC = float(os.getenv("TIKWM_VIDEO_DOWNLOAD_TIMEOUT_SEC", "60"))

# Viral scan (TikTok competitor)
VIRAL_MIN_VIEWS = int(os.getenv("VIRAL_MIN_VIEWS", "10000"))  # Ngưỡng view tối thiểu
VIRAL_MAX_VIDEOS_PER_CHANNEL = int(os.getenv("VIRAL_MAX_VIDEOS_PER_CHANNEL", "50"))  # Số video tối đa mỗi kênh (0 = lấy hết, nên ≤ 200)

# Rate Limiting & Safety — hard floors (Owner/UI cannot undercut)
MIN_DELAY_BETWEEN_POSTS = 1800  # account cooldown floor, seconds
MAX_ACCOUNT_COOLDOWN_SECONDS = 86400
MAX_CONCURRENT_ACCOUNTS_MAX = 2
POST_DELAY_MIN_FLOOR = 30
MAX_CONCURRENT_ACCOUNTS = max(
    1, min(MAX_CONCURRENT_ACCOUNTS_MAX, int(os.getenv("MAX_CONCURRENT_ACCOUNTS", "2")))
)
POST_DELAY_MIN_SEC = max(POST_DELAY_MIN_FLOOR, int(os.getenv("POST_DELAY_MIN_SEC", "30")))
POST_DELAY_MAX_SEC = max(POST_DELAY_MIN_SEC, int(os.getenv("POST_DELAY_MAX_SEC", "90")))

# Per-page daily throughput caps (runtime-overridable via app/settings)
# 0 = disable cap (use account.daily_limit / no intake limit)
POSTS_PER_PAGE_PER_DAY = int(os.getenv("POSTS_PER_PAGE_PER_DAY", "2"))  # Page moi: 2 bai/ngay (docs/notes/2026-09-07-rate-limit-hai-tang.md)
REUP_VIDEOS_PER_PAGE_PER_DAY = int(os.getenv("REUP_VIDEOS_PER_PAGE_PER_DAY", "0"))

# Maintenance: viral processing & alert thresholds
MAINT_VIRAL_LIMIT = int(os.getenv("MAINT_VIRAL_LIMIT", "10"))           # Số video viral xử lý mỗi cycle
ALERT_PENDING_THRESHOLD = int(os.getenv("ALERT_PENDING_THRESHOLD", "30"))
ALERT_DRAFT_THRESHOLD = int(os.getenv("ALERT_DRAFT_THRESHOLD", "50"))
ALERT_VIRAL_NEW_THRESHOLD = int(os.getenv("ALERT_VIRAL_NEW_THRESHOLD", "500"))

# External Platform Hosts
FACEBOOK_HOST = (os.getenv("FACEBOOK_HOST") or "https://www.facebook.com").strip().rstrip("/")
INSTAGRAM_HOST = (os.getenv("INSTAGRAM_HOST") or "https://www.instagram.com").strip().rstrip("/")
TIKTOK_HOST = (os.getenv("TIKTOK_HOST") or "https://www.tiktok.com").strip().rstrip("/")

# Common Platform Endpoints
FB_REELS_CREATE_URL = f"{FACEBOOK_HOST}/reels/create"
TIKTOK_UPLOAD_URL = f"{TIKTOK_HOST}/upload"

# Local Infrastructure & Service Hosts
VNC_HOST = (os.getenv("VNC_HOST") or "localhost").strip()
VNC_PORT = int(os.getenv("VNC_PORT", "6080"))
MCP_PROXY_PORT = int(os.getenv("MCP_PROXY_PORT", "6274"))

# Frontend Assets (CDN Hub)
CDN_HTMX = (os.getenv("CDN_HTMX") or "https://unpkg.com/htmx.org@1.9.10").strip()
CDN_TAILWIND = (os.getenv("CDN_TAILWIND") or "https://cdn.tailwindcss.com").strip()
CDN_CHARTJS = (os.getenv("CDN_CHARTJS") or "https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js").strip()
CDN_APEXCHARTS = (os.getenv("CDN_APEXCHARTS") or "https://cdn.jsdelivr.net/npm/apexcharts").strip()
CDN_GOOGLE_FONTS = (os.getenv("CDN_GOOGLE_FONTS") or "https://fonts.googleapis.com/css2?family=Figtree:wght@400;500;600;700&family=Syne:wght@600;700;800&display=swap").strip()
CDN_CODEMIRROR_CSS = (os.getenv("CDN_CODEMIRROR_CSS") or "https://cdnjs.cloudflare.com/ajax/libs/codemirror/5.65.13/codemirror.min.css").strip()
CDN_CODEMIRROR_THEME = (os.getenv("CDN_CODEMIRROR_THEME") or "https://cdnjs.cloudflare.com/ajax/libs/codemirror/5.65.13/theme/dracula.min.css").strip()
CDN_CODEMIRROR_JS = (os.getenv("CDN_CODEMIRROR_JS") or "https://cdnjs.cloudflare.com/ajax/libs/codemirror/5.65.13/codemirror.min.js").strip()
CDN_CODEMIRROR_SQL = (os.getenv("CDN_CODEMIRROR_SQL") or "https://cdnjs.cloudflare.com/ajax/libs/codemirror/5.65.13/mode/sql/sql.min.js").strip()
CDN_ALPINEJS = (os.getenv("CDN_ALPINEJS") or "https://cdn.jsdelivr.net/npm/alpinejs@3.x.x/dist/cdn.min.js").strip()
CDN_PAPAPARSE = (os.getenv("CDN_PAPAPARSE") or "https://cdnjs.cloudflare.com/ajax/libs/PapaParse/5.4.1/papaparse.min.js").strip()
CDN_SORTABLE = (os.getenv("CDN_SORTABLE") or "https://cdnjs.cloudflare.com/ajax/libs/Sortable/1.15.2/Sortable.min.js").strip()

# Runtime timing (defaults match prior hardcoded literals in workers / Playwright / job service)
PUBLISHER_PUBLISH_DEADLINE_SEC = int(os.getenv("PUBLISHER_PUBLISH_DEADLINE_SEC", "900"))
PUBLISHER_IDLE_ENGAGEMENT_DEADLINE_SEC = int(
    os.getenv("PUBLISHER_IDLE_ENGAGEMENT_DEADLINE_SEC", "1200")
)
MAINT_LOOP_SLEEP_SEC = int(os.getenv("MAINT_LOOP_SLEEP_SEC", "300"))
STRATEGIC_BOOST_INTERVAL_SEC = int(os.getenv("STRATEGIC_BOOST_INTERVAL_SEC", "7200"))
COMMENT_JOB_DELAY_MIN_SEC = int(os.getenv("COMMENT_JOB_DELAY_MIN_SEC", "120"))
COMMENT_JOB_DELAY_MAX_SEC = int(os.getenv("COMMENT_JOB_DELAY_MAX_SEC", "300"))
IDLE_ENGAGEMENT_COOLDOWN_MINUTES = int(os.getenv("IDLE_ENGAGEMENT_COOLDOWN_MINUTES", "45"))


def _migrate_runtime_file(target: Path, *legacy: Path) -> None:
    """Copy legacy runtime JSON into RUNTIME_CONFIG_DIR once (backward compatible)."""
    if target.exists():
        return
    for leg in legacy:
        if not leg or leg == target or not leg.exists():
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(leg, target)
            return
        except OSError:
            continue


def migrate_legacy_runtime_config_files() -> None:
    legacy_data_config = DATA_DIR / "config"
    _migrate_runtime_file(
        GEMINI_COOKIES_FILE,
        BASE_DIR / "gemini_cookies.json",
    )
    _migrate_runtime_file(
        GEMINI_COOKIES_INVALID_FLAG,
        BASE_DIR / "gemini_cookies_invalid",
    )
    _migrate_runtime_file(AI_PERSONA_FILE, legacy_data_config / "ai_persona.json")
    _migrate_runtime_file(NINE_ROUTER_CONFIG_FILE, legacy_data_config / "9router_config.json")
    _migrate_runtime_file(NINE_ROUTER_RUNTIME_FILE, legacy_data_config / "9router_runtime.json")
    _migrate_runtime_file(DRM_EVIDENCE_FILE, DATA_DIR / "drm_evidence.json")
    _migrate_runtime_file(TIKTOK_RATE_LIMITS_FILE, Path("/tmp/tiktok_rate_limits.json"))


# Ensure directories exist
for d in [
    STORAGE_DIR,
    STORAGE_DB_DIR,
    RUNTIME_CONFIG_DIR,
    STORAGE_PROFILES_DIR,
    STORAGE_MEDIA_DIR,
    STORAGE_REUP_DIR,
    STORAGE_THUMBS_DIR,
    STORAGE_CONTENT_DIR,
    STORAGE_INTROS_DIR,
    STORAGE_OUTROS_DIR,
    THREADS_MEDIA_DIR,
    CONTENT_DIR,
    REUP_DIR,
    PROFILES_DIR,
    LOGS_DIR,
    DEBUG_STEPS_DIR,
    THUMB_DIR,
    CONTENT_MEDIA_DIR,
    CONTENT_PROCESSED_DIR,
    OUTPUTS_DIR,
]:
    d.mkdir(parents=True, exist_ok=True)

migrate_legacy_runtime_config_files()

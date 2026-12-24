from enum import StrEnum

class JobStatus(StrEnum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"
    CHECKPOINT = "CHECKPOINT"
    DRAFT = "DRAFT"
    AI_PROCESSING = "AI_PROCESSING"
    AWAITING_STYLE = "AWAITING_STYLE"
    CANCELLED = "CANCELLED"

class AccountStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ENGAGING = "ENGAGING"
    INVALID = "INVALID"
    
class ViralStatus(StrEnum):
    NEW = "NEW"
    PROCESSING = "PROCESSING"  # Đang download/reup — tránh double-pick
    REUP = "REUP"
    BOOST_PENDING = "BOOST_PENDING"  # Strategic đề xuất — chờ Approve trên Insights
    DRAFTED = "DRAFTED"
    READY = "READY"  # tai + reup xong, chua co job — dang tay (ADR-018)
    DUPLICATE = "DUPLICATE"  # trung noi dung voi material da co — khong reup, khong tao job (ADR-024)
    POSTED = "POSTED"  # Owner bam "Da dang" sau khi dang tay (ADR-042) — chong trung van soi
    STUDIO = "STUDIO"  # kenh da chuyen sang Studio — Studio edit, khong qua ReupProcessor (ADR-061)
    FAILED = "FAILED"

# Số lần thử tải / cắt một video; đủ số này thì vòng tự làm lại bỏ qua.
VIRAL_PROCESS_MAX_TRIES = 3


class JobType(StrEnum):
    POST = "POST"          # Facebook: Reels — bắt buộc video
    FEED = "FEED"          # Facebook: bài feed — chữ thuần hoặc chữ + ảnh
    COMMENT = "COMMENT"
    STORY = "STORY"
    VERIFY_THREADS = "VERIFY_THREADS"

class Platform(StrEnum):
    FACEBOOK = "facebook"
    THREADS = "threads"
    TIKTOK = "tiktok"
    INSTAGRAM = "instagram"
    BUFFER = "buffer"

class WorkflowAction(StrEnum):
    """Action types supported by GenericAdapter.ActionExecutor."""
    NAVIGATE = "navigate"
    CLICK = "click"
    FILL = "fill"
    UPLOAD_FILE = "upload_file"
    WAIT = "wait"
    WAIT_VISIBLE = "wait_visible"
    VERIFY = "verify"
    CHECK_AUTH = "check_auth"

# Sentinel marker for content orchestrator & queue
AI_GENERATE_MARKER = "[AI_GENERATE]"

# Error classification markers
GEMINI_INFRA_MARKERS = [
    "HTTPConnectionPool(host='localhost'",
    "Read timed out",
    "cannot connect to chrome",
    "undetected_chromedriver unexpectedly exited",
]

GEMINI_AUTH_MARKERS = [
    "cookies expired",
    "signin",
    "ServiceLogin",
    "Captcha",
]

# Anti-hallucination guard markers
HALLUCINATION_MARKERS = [
    "chuyên gia content facebook ads",
    "chuyên gia digital marketing",
    "accesstrade đã sẵn sàng",
    "hỗ trợ bạn tối ưu ngân sách",
    "cho tôi thông tin",
    "lên ngay dàn bài",
    "bạn muốn vít ads",
    "chiến dịch affiliate",
    "tư duy a/b testing",
    "chào vũ",
]

# Vietnamese stop words for keyword extraction
VI_STOP_WORDS = {
    "và", "là", "của", "cho", "với", "một", "những", "các", "đang", "đã", "sẽ",
    "thì", "mà", "khi", "nhưng", "để", "lại", "rồi", "người", "có", "không", "này"
}

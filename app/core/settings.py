import os
import time
from dataclasses import dataclass
from typing import Any, Callable

from sqlalchemy.orm import Session

import app.config as config
from app.core.database.models import RuntimeSetting, RuntimeSettingAudit


@dataclass(frozen=True)
class SettingSpec:
    key: str
    type: str  # int|float|bool|str|enum
    default_getter: Callable[[], Any]
    title: str
    section: str
    description: str = ""
    min: float | None = None
    max: float | None = None
    choices: list[str] | None = None
    enum_labels: dict[str, str] | None = None
    unit: str | None = None
    # UX / policy (optional)
    is_secret: bool = False
    restart_required: bool = False
    env_only: bool = False  # legacy: if True, UI read-only and not persisted (prefer False + DB override)
    pair_with: str | None = None  # render this row as a paired min/max with the other key
    env_var_name: str | None = None  # os.environ key for source badge (default: key.upper() + overrides)
    studio_only: bool = False  # edit on AI Studio only; hidden from /app/settings form
    # When True and form submits empty string, keep existing DB/env value (password fields).
    keep_blank: bool = False


def _getattr_default(name: str) -> Callable[[], Any]:
    return lambda: getattr(config, name)


# Snapshot process env at import (before dashboard overrides mutate os.environ).
_ENV_BOOTSTRAP: dict[str, str] = {
    "TELEGRAM_BOT_TOKEN": (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip(),
    "TELEGRAM_CHAT_ID": (os.environ.get("TELEGRAM_CHAT_ID") or "").strip(),
    "GOOGLE_API_KEY": (
        (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    ),
    "OPENROUTER_API_KEY": (os.environ.get("OPENROUTER_API_KEY") or "").strip(),
    "OPENROUTER_MODEL": (os.environ.get("OPENROUTER_MODEL") or "openrouter/free").strip(),
}


SETTINGS: dict[str, SettingSpec] = {
    "DRIVE_COPY_ENABLED": SettingSpec(
        key="DRIVE_COPY_ENABLED",
        type="bool",
        default_getter=_getattr_default("DRIVE_COPY_ENABLED"),
        title="Bật sao lưu ngoại vi",
        section="Sao lưu Google Drive",
        description=(
            "Chép thêm một bản sang thư mục Google Drive đã gắn. Backup hiện nằm cùng ổ đĩa "
            "với dữ liệu, hỏng ổ là mất cả hai. Drive chưa gắn ổ thì chỉ ghi cảnh báo, "
            "không làm hỏng backup local."
        ),
    ),
    "DRIVE_ROOT_DIR": SettingSpec(
        key="DRIVE_ROOT_DIR",
        type="str",
        default_getter=_getattr_default("DRIVE_ROOT_DIR"),
        title="Thư mục Drive",
        section="Sao lưu Google Drive",
        description=(
            "Đường dẫn thư mục Google Drive for Desktop, ví dụ G:/My Drive/ToolsAuto. "
            "Kiểm tra trước bằng: python manage.py drive check"
        ),
    ),
    "DRIVE_COPY_BACKUPS": SettingSpec(
        key="DRIVE_COPY_BACKUPS",
        type="bool",
        default_getter=_getattr_default("DRIVE_COPY_BACKUPS"),
        title="Chép bản dump database",
        section="Sao lưu Google Drive",
        description="Mỗi lần backup xong thì chép thêm một bản vào Drive/backups.",
    ),
    "DRIVE_COPY_VIDEOS": SettingSpec(
        key="DRIVE_COPY_VIDEOS",
        type="bool",
        default_getter=_getattr_default("DRIVE_COPY_VIDEOS"),
        title="Chép video đã xử lý",
        section="Sao lưu Google Drive",
        description=(
            "Chép bản video _reup (đã ghép intro/outro, chống trùng) sang Drive/videos ngay sau khi xử lý xong, để mở được từ điện thoại. "
            "Video nặng, bật cái này sẽ tốn băng thông tải lên."
        ),
    ),
    # ADR-014: dead man's switch — worker ping deu dan, qua han thi healthchecks.io bao.
    "monitor.hc_url_backup": SettingSpec(
        key="monitor.hc_url_backup",
        env_var_name="HC_URL_BACKUP",
        type="str",
        default_getter=lambda: "",
        title="Ping: backup database",
        section="Giám sát",
        description="URL ping healthchecks.io (hc-ping.com/<uuid>). Để trống = tắt.",
    ),
    "monitor.hc_url_maintenance": SettingSpec(
        key="monitor.hc_url_maintenance",
        env_var_name="HC_URL_MAINTENANCE",
        type="str",
        default_getter=lambda: "",
        title="Ping: worker bảo trì",
        section="Giám sát",
        description="URL ping healthchecks.io (hc-ping.com/<uuid>). Để trống = tắt.",
    ),
    "monitor.hc_url_publisher": SettingSpec(
        key="monitor.hc_url_publisher",
        env_var_name="HC_URL_PUBLISHER",
        type="str",
        default_getter=lambda: "",
        title="Ping: worker đăng Facebook",
        section="Giám sát",
        description="URL ping healthchecks.io (hc-ping.com/<uuid>). Để trống = tắt.",
    ),
    "worker.tick_seconds": SettingSpec(
        key="worker.tick_seconds",
        env_var_name="WORKER_TICK_SECONDS",
        type="int",
        default_getter=_getattr_default("WORKER_TICK_SECONDS"),
        title="Tần suất quét Job (Worker)",
        section="Hệ thống Worker",
        description="Khoảng cách giữa mỗi lần worker kiểm tra hàng đợi job (giây). Giá trị nhỏ = phản hồi nhanh hơn nhưng tốn CPU hơn.",
        min=1,
        max=300,
        unit="giây",
    ),
    "worker.crash_threshold_seconds": SettingSpec(
        key="worker.crash_threshold_seconds",
        env_var_name="WORKER_CRASH_THRESHOLD_SECONDS",
        type="int",
        default_getter=_getattr_default("WORKER_CRASH_THRESHOLD_SECONDS"),
        title="Ngưỡng coi Worker 'chết'",
        section="Hệ thống Worker",
        description="Nếu không nhận heartbeat trong khoảng thời gian này, hệ thống có thể coi worker gặp sự cố (phục vụ cảnh báo / health).",
        min=30,
        max=3600,
        unit="giây",
    ),
    "worker.max_batch_size": SettingSpec(
        key="worker.max_batch_size",
        env_var_name="WORKER_MAX_BATCH_SIZE",
        type="int",
        default_getter=_getattr_default("WORKER_MAX_BATCH_SIZE"),
        title="Số job xử lý tối đa mỗi vòng",
        section="Hệ thống Worker",
        description="Giới hạn số lần thử claim job khác khi hit daily-cap trong 1 tick (map WORKER_MAX_BATCH_SIZE).",
        min=1,
        max=50,
        unit="lần",
    ),
    "worker.max_files_per_batch": SettingSpec(
        key="worker.max_files_per_batch",
        env_var_name="MAX_FILES_PER_BATCH",
        type="int",
        default_getter=_getattr_default("MAX_FILES_PER_BATCH"),
        title="Số file tối đa mỗi đợt upload",
        section="Hệ thống Worker",
        description="Giới hạn số file media xử lý trong một batch (upload hàng loạt), giúp ổn định RAM và ổ đĩa.",
        min=1,
        max=500,
        unit="file",
    ),
    "system.timezone": SettingSpec(
        key="system.timezone",
        env_var_name="TIMEZONE",
        type="str",
        default_getter=_getattr_default("TIMEZONE"),
        title="Múi giờ hệ thống",
        section="Hệ thống Worker",
        description="Múi giờ dùng cho lịch đăng, báo cáo ngày và khung giờ ngủ đông tài khoản (vd: Asia/Ho_Chi_Minh).",
    ),
    "viral.min_views": SettingSpec(
        key="viral.min_views",
        env_var_name="VIRAL_MIN_VIEWS",
        type="int",
        default_getter=_getattr_default("VIRAL_MIN_VIEWS"),
        title="Lượt xem tối thiểu (quét TikTok)",
        section="Quét TikTok & Viral",
        description="Video TikTok từ kênh đối thủ phải đạt ít nhất số view này mới được thêm vào kho viral (có thể ghi đè bởi system_state).",
        min=0,
        max=10_000_000,
        unit="view",
    ),
    "viral.max_videos_per_channel": SettingSpec(
        key="viral.max_videos_per_channel",
        env_var_name="VIRAL_MAX_VIDEOS_PER_CHANNEL",
        type="int",
        default_getter=_getattr_default("VIRAL_MAX_VIDEOS_PER_CHANNEL"),
        title="Tối đa video mỗi kênh mỗi lần quét",
        section="Quét TikTok & Viral",
        description="Giới hạn số video lấy từ mỗi kênh TikTok trong một lần quét (0 = dùng logic mặc định trong code, thường cap 500).",
        min=0,
        max=500,
        unit="video",
    ),
    "viral.source_scan_interval_min": SettingSpec(
        key="viral.source_scan_interval_min",
        type="int",
        default_getter=lambda: 60,
        title="Khoảng cách quét mỗi nguồn tự động",
        section="Quét TikTok & Viral",
        description="Mỗi nguồn trong bảng 'Nguồn tự động' (ADR-019) chỉ được quét lại sau ít nhất số phút này (worker maintenance).",
        min=5,
        max=1440,
        unit="phút",
    ),
    "viral.source_skip_ready_per_page": SettingSpec(
        key="viral.source_skip_ready_per_page",
        type="int",
        default_getter=lambda: 15,
        title="Ngừng quét khi page đủ video",
        section="Quét TikTok & Viral",
        description="Nguồn tự động bỏ quét khi mọi page đích của nó đã có ít nhất số video sẵn sàng (READY) này. Quét tay vẫn chạy. 0 = luôn quét.",
        min=0,
        max=1000,
        unit="video",
    ),
    "viral.diversify_enabled": SettingSpec(
        key="viral.diversify_enabled",
        env_var_name="VIRAL_DIVERSIFY_ENABLED",
        type="bool",
        default_getter=lambda: True,
        title="Đa dạng nguồn (Source Diversify)",
        section="Quét TikTok & Viral",
        description="Bật quota theo handle, cảnh báo mono-source và lọc/đánh dấu clip mega-views.",
    ),
    "viral.max_clips_per_handle_per_day": SettingSpec(
        key="viral.max_clips_per_handle_per_day",
        env_var_name="VIRAL_MAX_CLIPS_PER_HANDLE_PER_DAY",
        type="int",
        default_getter=lambda: 3,
        title="Tối đa clip / handle / ngày",
        section="Quét TikTok & Viral",
        description="Số video tối đa thêm vào kho từ cùng một @handle trong một ngày (0 = tắt quota).",
        min=0,
        max=50,
        unit="clip",
    ),
    "viral.quota_scope": SettingSpec(
        key="viral.quota_scope",
        env_var_name="VIRAL_QUOTA_SCOPE",
        type="str",
        default_getter=lambda: "page",
        title="Phạm vi quota handle",
        section="Quét TikTok & Viral",
        description="Đếm quota theo target page hoặc toàn hệ thống.",
        choices=["page", "global"],
    ),
    "viral.mono_source_warn_pct": SettingSpec(
        key="viral.mono_source_warn_pct",
        env_var_name="VIRAL_MONO_SOURCE_WARN_PCT",
        type="int",
        default_getter=lambda: 70,
        title="Cảnh báo mono-source (%)",
        section="Quét TikTok & Viral",
        description="Hiện banner khi một @handle chiếm ≥ tỷ lệ này trong cửa sổ đếm (mặc định: status NEW).",
        min=50,
        max=100,
        unit="%",
    ),
    "viral.mono_source_window": SettingSpec(
        key="viral.mono_source_window",
        env_var_name="VIRAL_MONO_SOURCE_WINDOW",
        type="str",
        default_getter=lambda: "new",
        title="Cửa sổ đếm mono-source",
        section="Quét TikTok & Viral",
        description="new = chỉ status NEW; 24h / 7d = theo created_at.",
        choices=["new", "24h", "7d"],
    ),
    "viral.mega_views_threshold": SettingSpec(
        key="viral.mega_views_threshold",
        env_var_name="VIRAL_MEGA_VIEWS_THRESHOLD",
        type="int",
        default_getter=lambda: 2_000_000,
        title="Ngưỡng mega-views",
        section="Quét TikTok & Viral",
        description="Clip đạt số view này bị skip hoặc gắn badge Mega (0 = tắt).",
        min=0,
        max=50_000_000,
        unit="view",
    ),
    "viral.mega_views_action": SettingSpec(
        key="viral.mega_views_action",
        env_var_name="VIRAL_MEGA_VIEWS_ACTION",
        type="str",
        default_getter=lambda: "flag",
        title="Hành động mega-views",
        section="Quét TikTok & Viral",
        description="skip = không thêm vào kho; flag = vẫn thêm và hiện badge trên UI.",
        choices=["skip", "flag"],
    ),
    "viral.keep_source_days": SettingSpec(
        key="viral.keep_source_days",
        type="int",
        default_getter=lambda: 7,
        title="Giữ file video gốc bao nhiêu ngày",
        section="Quét TikTok & Viral",
        description=(
            "ADR-032: giữ bản tải gốc lại sau khi cắt, để đổi mốc bắt đầu là cắt lại NGAY, không "
            "phải tải lại cả trăm MB. Giá phải trả là dung lượng: mỗi video gốc thường 50-150 MB. "
            "Đặt 0 = xoá ngay sau khi cắt như trước (tiết kiệm đĩa, nhưng đổi mốc là tải lại)."
        ),
        min=0,
        max=90,
    ),
    "reup.max_duration_sec": SettingSpec(
        key="reup.max_duration_sec",
        type="int",
        default_getter=lambda: 90,
        title="Độ dài tối đa video sau xử lý (giây)",
        section="Quét TikTok & Viral",
        description=(
            "ADR-031/036: video nguồn thường dài 6-11 phút, tool cắt còn số giây này. "
            "Đặt 0 = KHÔNG CẮT — Meta đã bỏ giới hạn độ dài Reels từ 6/2025, nhưng Facebook xếp "
            "hạng theo TỶ LỆ XEM HẾT chứ không phải tổng thời gian xem, nên video dài thường bị "
            "dìm; khoảng hiệu quả nhất là 15-60 giây. Từng video có thể đặt độ dài riêng ở khối "
            "'Chọn đoạn cắt'. Preset reels_short vẫn ghi đè bằng 45 giây."
        ),
        min=0,
        max=600,
    ),
    "viral.auto_caption_on_ready": SettingSpec(
        key="viral.auto_caption_on_ready",
        type="bool",
        default_getter=lambda: True,
        title="Tự viết caption khi video sẵn sàng đăng tay",
        section="Quét TikTok & Viral",
        description=(
            "ADR-027: video xào chẻ xong mà không có tài khoản (đăng tay) thì cho AI viết caption "
            "ngay, rồi bắn MỘT tin Telegram có cả file video lẫn caption bấm-là-chép — không phải "
            "mở web nữa. Mỗi video tốn thêm một lượt Whisper + AI (vài chục giây tới vài phút) và "
            "tính vào key AI của bạn. Tắt ⇒ quay về báo video xong rồi tự bấm Viết caption trên web."
        ),
    ),
    "viral.phash_max_distance": SettingSpec(
        key="viral.phash_max_distance",
        type="int",
        default_getter=lambda: 8,
        title="Ngưỡng coi là video trùng (pHash)",
        section="Quét TikTok & Viral",
        description=(
            "ADR-024: video mới tải về được so dấu vân tay hình ảnh với các video đã có trong kho. "
            "Khoảng cách càng nhỏ nghĩa là hai video càng giống nhau; từ ngưỡng này trở xuống thì "
            "coi là trùng, bỏ qua không xử lý. Đặt 0 = chỉ chặn khi file giống hệt từng byte "
            "(sha256); càng đặt lớn càng dễ coi là trùng (dễ chặn nhầm video khác)."
        ),
        min=0,
        max=32,
        unit="bit",
    ),
    "publish.delay_min_sec": SettingSpec(
        key="publish.delay_min_sec",
        env_var_name="POST_DELAY_MIN_SEC",
        type="int",
        default_getter=_getattr_default("POST_DELAY_MIN_SEC"),
        title="Delay đăng bài — tối thiểu",
        section="Giới hạn đăng bài",
        description="Khoảng chờ ngẫu nhiên giữa các lần đăng: giới hạn dưới (giây). Giúp giảm hành vi giống bot.",
        min=config.POST_DELAY_MIN_FLOOR,
        max=3600,
        unit="giây",
    ),
    "publish.delay_max_sec": SettingSpec(
        key="publish.delay_max_sec",
        env_var_name="POST_DELAY_MAX_SEC",
        type="int",
        default_getter=_getattr_default("POST_DELAY_MAX_SEC"),
        title="Delay đăng bài — tối đa",
        section="Giới hạn đăng bài",
        description="Khoảng chờ ngẫu nhiên giữa các lần đăng: giới hạn trên (giây). Phải ≥ delay tối thiểu.",
        min=config.POST_DELAY_MIN_FLOOR,
        max=3600,
        unit="giây",
    ),
    "publish.posts_per_page_per_day": SettingSpec(
        key="publish.posts_per_page_per_day",
        env_var_name="POSTS_PER_PAGE_PER_DAY",
        type="int",
        default_getter=_getattr_default("POSTS_PER_PAGE_PER_DAY"),
        title="Giới hạn bài đăng / Page / ngày",
        section="Giới hạn đăng bài",
        description=(
            "Gate #2 lúc publish (sau cooldown claim). >0: đếm DONE hôm nay theo target_page + platform "
            "(FB + Threads nếu có page). =0: fallback account.daily_limit. "
            "Thứ tự gate: (1) cooldown_seconds claim → (2) daily này → (3) sleep window → (4) post_delay."
        ),
        min=0,
        max=200,
        unit="bài",
    ),
    "publish.reup_videos_per_page_per_day": SettingSpec(
        key="publish.reup_videos_per_page_per_day",
        env_var_name="REUP_VIDEOS_PER_PAGE_PER_DAY",
        type="int",
        default_getter=_getattr_default("REUP_VIDEOS_PER_PAGE_PER_DAY"),
        title="Giới hạn Reup / Page / ngày",
        section="Giới hạn đăng bài",
        description=(
            "Gate intake (trước khi tạo job viral→pipeline), tách với daily publish. "
            "0 = tắt. Nên ≤ posts_per_page/daily_limit để tránh backlog job PENDING."
        ),
        min=0,
        max=200,
        unit="video",
    ),
    "publish.max_concurrent_accounts": SettingSpec(
        key="publish.max_concurrent_accounts",
        env_var_name="MAX_CONCURRENT_ACCOUNTS",
        type="int",
        default_getter=_getattr_default("MAX_CONCURRENT_ACCOUNTS"),
        title="Số tài khoản chạy song song",
        section="Giới hạn đăng bài",
        description="Số browser/account có thể hoạt động đồng thời khi đăng. Hard max 2 / IP (không cho lưu trên 2).",
        min=1,
        max=config.MAX_CONCURRENT_ACCOUNTS_MAX,
        unit="account",
    ),
    "ai.whisper_model_size": SettingSpec(
        key="ai.whisper_model_size",
        env_var_name="WHISPER_MODEL_SIZE",
        type="enum",
        default_getter=_getattr_default("WHISPER_MODEL_SIZE"),
        title="Cỡ model Whisper",
        section="AI & Whisper",
        description="Độ lớn model nhận dạng giọng nói: model lớn hơn thường chính xác hơn nhưng chậm và nặng RAM.",
        choices=[
            "tiny", "base", "small", "medium",
            "large-v3-turbo", "erax-ai/EraX-WoW-Turbo-V1.1-CT2",
        ],
        enum_labels={
            "tiny": "Tiny — nhanh, nhẹ",
            "base": "Base — cân bằng",
            "small": "Small — chất lượng tốt hơn",
            "medium": "Medium — chi tiết cao nhất",
            "large-v3-turbo": "Large-v3-turbo — chinh xac nhat, nang RAM (~1.6GB)",
            "erax-ai/EraX-WoW-Turbo-V1.1-CT2": "EraX-WoW-Turbo — fine-tune tieng Viet, MIT",
        },
    ),
    # ADR-016: lop them cho video reup (phu de dot). Mac dinh TAT — tat het => reup y nhu cu.
    "reup.subtitle_enabled": SettingSpec(
        key="reup.subtitle_enabled",
        type="bool",
        default_getter=lambda: False,
        title="Đốt phụ đề tiếng Việt",
        section="Reup — lớp thêm",
        description="Đốt phụ đề tiếng Việt (Whisper) vào video reup. Mặc định tắt.",
    ),
    "reup.subtitle_font_size": SettingSpec(
        key="reup.subtitle_font_size",
        type="int",
        default_getter=lambda: 64,
        title="Cỡ chữ phụ đề",
        section="Reup — lớp thêm",
        description="Cỡ chữ tính trên khung 1080×1920 (libass tự scale theo video).",
        min=24,
        max=120,
        unit="px",
    ),
    "reup.subtitle_margin_v": SettingSpec(
        key="reup.subtitle_margin_v",
        type="int",
        default_getter=lambda: 260,
        title="Khoảng cách đáy phụ đề",
        section="Reup — lớp thêm",
        description="Lề dưới (MarginV) trên khung 1080×1920 để phụ đề không đè lên thanh caption TikTok/Reels.",
        min=40,
        max=800,
        unit="px",
    ),
    # ADR-060: thuyết minh lại (tách giọng → nhận ngôn ngữ → dịch → đọc lại). Mặc định TẮT.
    "reup.dub_enabled": SettingSpec(
        key="reup.dub_enabled",
        type="bool",
        default_getter=lambda: False,
        title="Thuyết minh lại (dịch + lồng tiếng)",
        section="Reup — lớp thêm",
        description=(
            "Tách giọng khỏi nhạc nền (Demucs), nhận ngôn ngữ, AI dịch từng câu, đọc lại bằng giọng mới "
            "khớp thời gian. Video đã đúng ngôn ngữ đích thì bỏ qua. Bật cùng phụ đề thì phụ đề là câu đã dịch. "
            "Chạy CPU mất khoảng 3–4 lần độ dài video (video 35 giây ≈ 2 phút). Mặc định tắt."
        ),
    ),
    "reup.dub_target_lang": SettingSpec(
        key="reup.dub_target_lang",
        type="enum",
        default_getter=lambda: "vi",
        title="Thuyết minh sang",
        section="Reup — lớp thêm",
        description="Ngôn ngữ của giọng đọc mới.",
        choices=["vi", "en", "ja", "ko", "zh", "es", "th", "id", "fr", "de", "pt", "ru", "hi"],
        enum_labels={
            "vi": "Tiếng Việt", "en": "Tiếng Anh", "ja": "Tiếng Nhật", "ko": "Tiếng Hàn",
            "zh": "Tiếng Trung (giản thể)", "es": "Tiếng Tây Ban Nha", "th": "Tiếng Thái",
            "id": "Tiếng Indonesia", "fr": "Tiếng Pháp", "de": "Tiếng Đức",
            "pt": "Tiếng Bồ Đào Nha", "ru": "Tiếng Nga", "hi": "Tiếng Hindi",
        },
    ),
    "reup.dub_voice_gender": SettingSpec(
        key="reup.dub_voice_gender",
        type="enum",
        default_getter=lambda: "female",
        title="Giọng thuyết minh",
        section="Reup — lớp thêm",
        description="Giọng edge-tts của ngôn ngữ đích.",
        choices=["female", "male"],
        enum_labels={"female": "Nữ", "male": "Nam"},
    ),
    "reup.dub_background_volume": SettingSpec(
        key="reup.dub_background_volume",
        type="str",
        default_getter=lambda: "1.0",
        title="Âm lượng nhạc nền khi thuyết minh",
        section="Reup — lớp thêm",
        description="Nhạc nền đã tách giọng, 0.0 – 1.0. Demucs hỏng thì dùng audio gốc ở 0.15.",
    ),
    "reup.audio_voice_enabled": SettingSpec(
        key="reup.audio_voice_enabled",
        type="bool",
        default_getter=lambda: False,
        title="Voice-over đọc hook text",
        section="Reup — lớp thêm",
        description="Đọc hook text bằng TTS tiếng Việt (edge-tts, dự phòng piper offline) trộn vào video. Mặc định tắt.",
    ),
    "reup.audio_voice_name": SettingSpec(
        key="reup.audio_voice_name",
        type="enum",
        default_getter=lambda: "vi-VN-HoaiMyNeural",
        title="Giọng đọc",
        section="Reup — lớp thêm",
        description="Giọng edge-tts. HoaiMy = nữ, NamMinh = nam.",
        choices=["vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural"],
    ),
    "reup.audio_voice_engine": SettingSpec(
        key="reup.audio_voice_engine",
        type="enum",
        default_getter=lambda: "auto",
        title="Engine TTS",
        section="Reup — lớp thêm",
        description="auto = edge-tts trước, hỏng thì piper offline (model trong storage/media/tts_models/).",
        choices=["auto", "edge", "piper"],
    ),
    "reup.audio_voice_rate": SettingSpec(
        key="reup.audio_voice_rate",
        type="str",
        default_getter=lambda: "+0%",
        title="Tốc độ đọc",
        section="Reup — lớp thêm",
        description="Ví dụ -20% … +50%.",
    ),
    "reup.audio_original_volume": SettingSpec(
        key="reup.audio_original_volume",
        type="str",
        default_getter=lambda: "0.25",
        title="Âm lượng tiếng gốc khi có voice-over",
        section="Reup — lớp thêm",
        description="0.0 – 1.0",
    ),
    "reup.audio_music_enabled": SettingSpec(
        key="reup.audio_music_enabled",
        type="bool",
        default_getter=lambda: False,
        title="Nhạc nền",
        section="Reup — lớp thêm",
        description="Chọn ngẫu nhiên 1 file trong storage/media/music/ (tự tải — Meta Sound Collection chỉ dùng trên Facebook). Mặc định tắt.",
    ),
    "reup.audio_music_volume": SettingSpec(
        key="reup.audio_music_volume",
        type="str",
        default_getter=lambda: "0.12",
        title="Âm lượng nhạc nền",
        section="Reup — lớp thêm",
        description="0.0 – 1.0",
    ),
    "ai.fallback_caption_pool": SettingSpec(
        key="ai.fallback_caption_pool",
        env_var_name="FALLBACK_CAPTION_POOL",
        type="str",
        default_getter=_getattr_default("FALLBACK_CAPTION_POOL"),
        title="Template Fallback Caption",
        section="AI & Whisper",
        description="Mẫu caption dự phòng. Các mẫu cách nhau bởi dấu |",
        studio_only=True,
    ),
    "ai.fallback_hashtag_pool": SettingSpec(
        key="ai.fallback_hashtag_pool",
        env_var_name="FALLBACK_HASHTAG_POOL",
        type="str",
        default_getter=_getattr_default("FALLBACK_HASHTAG_POOL"),
        title="Template Fallback Hashtag",
        section="AI & Whisper",
        description="Mẫu bộ tag dự phòng. Cụm bộ tag cách nhau bởi dấu |, trong mỗi bộ các tag cách nhau bởi dấu phẩy",
        studio_only=True,
    ),
    "ai.prompt.beauty": SettingSpec(
        key="ai.prompt.beauty",
        env_var_name="PERSONA_PROMPT_BEAUTY", type="text", default_getter=_getattr_default("PERSONA_PROMPT_BEAUTY"),
        title="Prompt: Hệ Beauty/Skincare", section="AI Prompt Personas",
        studio_only=True,
    ),
    "ai.prompt.fashion": SettingSpec(
        key="ai.prompt.fashion",
        env_var_name="PERSONA_PROMPT_FASHION", type="text", default_getter=_getattr_default("PERSONA_PROMPT_FASHION"),
        title="Prompt: Hệ Fashion/Outfit", section="AI Prompt Personas",
        studio_only=True,
    ),
    "ai.prompt.tech": SettingSpec(
        key="ai.prompt.tech",
        env_var_name="PERSONA_PROMPT_TECH", type="text", default_getter=_getattr_default("PERSONA_PROMPT_TECH"),
        title="Prompt: Hệ Tech/Công nghệ", section="AI Prompt Personas",
        studio_only=True,
    ),
    "ai.prompt.home": SettingSpec(
        key="ai.prompt.home",
        env_var_name="PERSONA_PROMPT_HOME", type="text", default_getter=_getattr_default("PERSONA_PROMPT_HOME"),
        title="Prompt: Hệ Gia dụng/Nhà cửa", section="AI Prompt Personas",
        studio_only=True,
    ),
    "ai.prompt.funny": SettingSpec(
        key="ai.prompt.funny",
        env_var_name="PERSONA_PROMPT_FUNNY", type="text", default_getter=_getattr_default("PERSONA_PROMPT_FUNNY"),
        title="Prompt: Hệ Hài hước/Meme", section="AI Prompt Personas",
        studio_only=True,
    ),
    "ai.prompt.general": SettingSpec(
        key="ai.prompt.general",
        env_var_name="PERSONA_PROMPT_GENERAL", type="text", default_getter=_getattr_default("PERSONA_PROMPT_GENERAL"),
        title="Prompt: Khung chuẩn (General)", section="AI Prompt Personas",
        studio_only=True,
    ),
    "ai.prompt.visual_hook": SettingSpec(
        key="ai.prompt.visual_hook",
        env_var_name="VISUAL_HOOK_INSTRUCTION", type="text", default_getter=_getattr_default("VISUAL_HOOK_INSTRUCTION"),
        title="Prompt: Luật phân tích Visual Hook", section="AI Prompt Configs",
        description="Quy tắc phân tích hook hình ảnh 3s đầu.",
        studio_only=True,
    ),
    "ai.prompt.engagement_secrets": SettingSpec(
        key="ai.prompt.engagement_secrets",
        env_var_name="ENGAGEMENT_SECRETS", type="text", default_getter=_getattr_default("ENGAGEMENT_SECRETS"),
        title="Prompt: Bí mật thuật toán (Engagement)", section="AI Prompt Configs",
        description="Luật viết để tăng tương tác (tò mò, hashtag...).",
        studio_only=True,
    ),
    "ai.caption_style": SettingSpec(
        key="ai.caption_style",
        type="enum",
        default_getter=lambda: "short",
        title="Phong cách caption mặc định",
        section="AI & Whisper",
        description="Phong cách mặc định cho caption AI mới; caller có thể truyền style riêng.",
        choices=["short", "conversation", "daily", "humor", "sales", "general"],
        enum_labels={
            "short": "Ngắn",
            "conversation": "Trò chuyện",
            "daily": "Đời thường",
            "humor": "Hài hước",
            "sales": "Bán hàng",
            "general": "Trung tính",
        },
        studio_only=True,
    ),
    "ai.max_caption_length": SettingSpec(
        key="ai.max_caption_length",
        env_var_name="MAX_CAPTION_LENGTH",
        type="int",
        default_getter=_getattr_default("MAX_CAPTION_LENGTH"),
        title="Độ dài caption tối đa",
        section="AI & Whisper",
        description="Giới hạn ký tự cho caption do AI sinh ra (tránh bài quá dài).",
        min=50,
        max=5000,
        unit="ký tự",
    ),
    "ai.max_transcript_length": SettingSpec(
        key="ai.max_transcript_length",
        env_var_name="MAX_TRANSCRIPT_LENGTH",
        type="int",
        default_getter=_getattr_default("MAX_TRANSCRIPT_LENGTH"),
        title="Độ dài transcript tối đa",
        section="AI & Whisper",
        description="Cắt bớt phần transcript từ Whisper trước khi đưa vào pipeline caption.",
        min=100,
        max=20000,
        unit="ký tự",
    ),
    "MAX_HASHTAGS": SettingSpec(
        key="MAX_HASHTAGS",
        type="int",
        default_getter=_getattr_default("MAX_HASHTAGS"),
        title="Số hashtag tối đa",
        section="AI & Whisper",
        description="Giới hạn số hashtag AI được phép gắn vào caption.",
        min=0,
        max=50,
        unit="hashtag",
    ),
    "MAX_KEYWORDS": SettingSpec(
        key="MAX_KEYWORDS",
        type="int",
        default_getter=_getattr_default("MAX_KEYWORDS"),
        title="Số từ khóa SEO tối đa",
        section="AI & Whisper",
        description="Giới hạn số keyword SEO kèm theo nội dung AI.",
        min=0,
        max=50,
        unit="từ",
    ),
    "SAFE_MODE": SettingSpec(
        key="SAFE_MODE",
        type="bool",
        default_getter=_getattr_default("SAFE_MODE"),
        title="Chế độ an toàn (Safe mode)",
        section="Bật / tắt tính năng",
        description="Khi bật, worker có thể hạn chế hành vi rủi ro (tùy logic worker). Dùng khi cần giảm tốc độ / thử nghiệm.",
    ),
    "IDLE_ENGAGEMENT_ENABLED": SettingSpec(
        key="IDLE_ENGAGEMENT_ENABLED",
        type="bool",
        default_getter=_getattr_default("IDLE_ENGAGEMENT_ENABLED"),
        title="Tương tác khi rảnh (Idle engagement)",
        section="Bật / tắt tính năng",
        description="Cho phép worker thỉnh thoảng tương tác nhẹ (scroll, xem feed) khi không có job, mô phỏng người dùng thật.",
    ),
    "IDLE_ENGAGEMENT_PROBABILITY": SettingSpec(
        key="IDLE_ENGAGEMENT_PROBABILITY",
        type="float",
        default_getter=_getattr_default("IDLE_ENGAGEMENT_PROBABILITY"),
        title="Xác suất bắt đầu phiên tương tác",
        section="Tương tác khi rảnh",
        description="Xác suất (0–1) mỗi lần kiểm tra sẽ khởi động một phiên tương tác khi đang rảnh.",
        min=0.0,
        max=1.0,
        unit="0–1",
    ),
    "IDLE_MAX_DURATION_SECONDS": SettingSpec(
        key="IDLE_MAX_DURATION_SECONDS",
        type="int",
        default_getter=_getattr_default("IDLE_MAX_DURATION_SECONDS"),
        title="Thời lượng tối đa mỗi phiên tương tác",
        section="Tương tác khi rảnh",
        description="Giới hạn thời gian một phiên idle engagement chạy tối đa bao lâu.",
        min=5,
        max=600,
        unit="giây",
    ),
    "FFMPEG_ENABLED": SettingSpec(
        key="FFMPEG_ENABLED",
        type="bool",
        default_getter=_getattr_default("FFMPEG_ENABLED"),
        title="Bật xử lý video FFmpeg",
        section="Bật / tắt tính năng",
        description="Tắt nếu không muốn nén/resize/watermark video trước khi đăng (chỉ dùng file gốc).",
    ),
    "FFMPEG_PROFILE": SettingSpec(
        key="FFMPEG_PROFILE",
        type="enum",
        default_getter=_getattr_default("FFMPEG_PROFILE"),
        title="Kiểu xuất video (profile)",
        section="Xử lý video (FFmpeg)",
        description="reels: dọc 9:16; feed: vuông 1:1; compress_only: chỉ nén, không đổi khung hình.",
        choices=["reels", "feed", "compress_only"],
        enum_labels={
            "reels": "Reels (dọc 9:16)",
            "feed": "Feed (vuông 1:1)",
            "compress_only": "Chỉ nén (giữ tỉ lệ gần gốc)",
        },
    ),
    "FFMPEG_CRF": SettingSpec(
        key="FFMPEG_CRF",
        type="int",
        default_getter=_getattr_default("FFMPEG_CRF"),
        title="Chất lượng nén (CRF)",
        section="Xử lý video (FFmpeg)",
        description="CRF thấp = chất lượng cao, file lớn hơn; CRF cao = file nhỏ hơn, nhiều nén.",
        min=10,
        max=40,
        unit="CRF",
    ),
    "FFMPEG_WATERMARK_PATH": SettingSpec(
        key="FFMPEG_WATERMARK_PATH",
        type="str",
        default_getter=_getattr_default("FFMPEG_WATERMARK_PATH"),
        title="Đường dẫn ảnh logo watermark",
        section="Xử lý video (FFmpeg)",
        description="File PNG logo đè lên video. Để trống hoặc file không tồn tại thì bỏ watermark tĩnh.",
    ),
    "FFMPEG_WATERMARK_POSITION": SettingSpec(
        key="FFMPEG_WATERMARK_POSITION",
        type="enum",
        default_getter=_getattr_default("FFMPEG_WATERMARK_POSITION"),
        title="Vị trí logo watermark",
        section="Xử lý video (FFmpeg)",
        description="Góc đặt logo trên khung hình.",
        choices=["top_left", "top_right", "bottom_left", "bottom_right"],
        enum_labels={
            "top_left": "Trên — trái",
            "top_right": "Trên — phải",
            "bottom_left": "Dưới — trái",
            "bottom_right": "Dưới — phải",
        },
    ),
    "FFMPEG_WATERMARK_OPACITY": SettingSpec(
        key="FFMPEG_WATERMARK_OPACITY",
        type="float",
        default_getter=_getattr_default("FFMPEG_WATERMARK_OPACITY"),
        title="Độ mờ logo watermark",
        section="Xử lý video (FFmpeg)",
        description="Độ trong suốt của logo: 0 = trong suốt hoàn toàn, 1 = đậm hoàn toàn.",
        min=0.0,
        max=1.0,
        unit="0–1",
    ),
    "DRM_ENABLED": SettingSpec(
        key="DRM_ENABLED",
        type="bool",
        default_getter=_getattr_default("DRM_ENABLED"),
        title="Bật watermark động / bảo vệ (DRM nhẹ)",
        section="Bật / tắt tính năng",
        description="Bật lớp watermark động và metadata bảo vệ nội dung (theo VideoProtector).",
    ),
    "DRM_WATERMARK_TEXT": SettingSpec(
        key="DRM_WATERMARK_TEXT",
        type="str",
        default_getter=_getattr_default("DRM_WATERMARK_TEXT"),
        title="Chữ watermark động",
        section="Bảo vệ video (DRM)",
        description="Chuỗi hiển thị trong watermark động trên video (nếu DRM bật).",
    ),
    "VERCEL_REDIRECT_URL": SettingSpec(
        key="VERCEL_REDIRECT_URL",
        type="str",
        default_getter=_getattr_default("VERCEL_REDIRECT_URL"),
        title="URL dịch vụ redirect (tracking)",
        section="Hệ thống & liên kết",
        description="Base URL dịch vụ rút gọn/redirect click (affiliate tracking), nếu dùng.",
    ),
    "PUBLISHER_PUBLISH_DEADLINE_SEC": SettingSpec(
        key="PUBLISHER_PUBLISH_DEADLINE_SEC",
        type="int",
        default_getter=_getattr_default("PUBLISHER_PUBLISH_DEADLINE_SEC"),
        title="Deadline đăng bài (Publish job)",
        section="Publisher & Playwright",
        description="Thời gian tối đa (giây) cho một lần đăng Reels trước khi coi là timeout.",
        min=60,
        max=86400,
        unit="giây",
    ),
    "PUBLISHER_IDLE_ENGAGEMENT_DEADLINE_SEC": SettingSpec(
        key="PUBLISHER_IDLE_ENGAGEMENT_DEADLINE_SEC",
        type="int",
        default_getter=_getattr_default("PUBLISHER_IDLE_ENGAGEMENT_DEADLINE_SEC"),
        title="Deadline phiên idle engagement",
        section="Publisher & Playwright",
        description="Giới hạn thời gian một phiên tương tác khi rảnh trong publisher (giây).",
        min=60,
        max=86400,
        unit="giây",
    ),
    "PLAYWRIGHT_DEFAULT_TIMEOUT_MS": SettingSpec(
        key="PLAYWRIGHT_DEFAULT_TIMEOUT_MS",
        type="int",
        default_getter=_getattr_default("PLAYWRIGHT_DEFAULT_TIMEOUT_MS"),
        title="Playwright default timeout",
        section="Publisher & Playwright",
        description="Timeout mặc định cho thao tác trình duyệt (ms). Tăng nếu máy chậm hoặc mạng lag.",
        min=5000,
        max=600000,
        unit="ms",
        restart_required=True,
    ),
    "COMMENT_JOB_DELAY_MIN_SEC": SettingSpec(
        key="COMMENT_JOB_DELAY_MIN_SEC",
        type="int",
        default_getter=_getattr_default("COMMENT_JOB_DELAY_MIN_SEC"),
        title="Delay job comment — tối thiểu",
        section="Publisher & Playwright",
        description="Khoảng chờ ngẫu nhiên trước khi chạy job comment (giây).",
        min=0,
        max=3600,
        unit="giây",
        pair_with="COMMENT_JOB_DELAY_MAX_SEC",
    ),
    "COMMENT_JOB_DELAY_MAX_SEC": SettingSpec(
        key="COMMENT_JOB_DELAY_MAX_SEC",
        type="int",
        default_getter=_getattr_default("COMMENT_JOB_DELAY_MAX_SEC"),
        title="Delay job comment — tối đa",
        section="Publisher & Playwright",
        description="Giới hạn trên của delay ngẫu nhiên cho job comment (giây).",
        min=0,
        max=7200,
        unit="giây",
    ),
    "MAINT_VIRAL_LIMIT": SettingSpec(
        key="MAINT_VIRAL_LIMIT",
        type="int",
        default_getter=_getattr_default("MAINT_VIRAL_LIMIT"),
        title="Số viral xử lý mỗi chu kỳ bảo trì",
        section="Bảo trì & cảnh báo",
        description="Giới hạn số material viral worker bảo trì xử lý mỗi vòng, tránh một lần tải quá nhiều.",
        min=1,
        max=50,
        unit="video",
    ),
    "cleanup.log_retention_days": SettingSpec(
        key="cleanup.log_retention_days",
        type="int",
        default_getter=lambda: 30,
        title="Số ngày giữ log thô",
        section="Bảo trì & cảnh báo",
        description="Tự động xóa job_events và incident_logs cũ hơn số ngày này. Không xóa incident_groups.",
        min=1,
        max=365,
        unit="ngày",
    ),
    "ALERT_PENDING_THRESHOLD": SettingSpec(
        key="ALERT_PENDING_THRESHOLD",
        type="int",
        default_getter=_getattr_default("ALERT_PENDING_THRESHOLD"),
        title="Cảnh báo: ngưỡng job PENDING",
        section="Bảo trì & cảnh báo",
        description="Khi số job PENDING vượt ngưỡng, gửi cảnh báo Telegram (theo SystemMonitor).",
        min=1,
        max=500,
        unit="job",
    ),
    "ALERT_DRAFT_THRESHOLD": SettingSpec(
        key="ALERT_DRAFT_THRESHOLD",
        type="int",
        default_getter=_getattr_default("ALERT_DRAFT_THRESHOLD"),
        title="Cảnh báo: ngưỡng job DRAFT",
        section="Bảo trì & cảnh báo",
        description="Khi số bản nháp chờ duyệt vượt ngưỡng, cảnh báo để xử lý kịp.",
        min=1,
        max=500,
        unit="job",
    ),
    "ALERT_VIRAL_NEW_THRESHOLD": SettingSpec(
        key="ALERT_VIRAL_NEW_THRESHOLD",
        type="int",
        default_getter=_getattr_default("ALERT_VIRAL_NEW_THRESHOLD"),
        title="Cảnh báo: ngưỡng viral trạng thái NEW",
        section="Bảo trì & cảnh báo",
        description="Khi kho viral NEW quá đầy (vượt ngưỡng), cảnh báo để kịp download/xử lý.",
        min=1,
        max=1000,
        unit="mục",
    ),
    "MAINT_LOOP_SLEEP_SEC": SettingSpec(
        key="MAINT_LOOP_SLEEP_SEC",
        type="int",
        default_getter=_getattr_default("MAINT_LOOP_SLEEP_SEC"),
        title="Chu kỳ nghỉ worker bảo trì",
        section="Bảo trì & cảnh báo",
        description="Khoảng chờ giữa các vòng lặp maintenance (giây).",
        min=30,
        max=86400,
        unit="giây",
    ),
    "STRATEGIC_BOOST_INTERVAL_SEC": SettingSpec(
        key="STRATEGIC_BOOST_INTERVAL_SEC",
        type="int",
        default_getter=_getattr_default("STRATEGIC_BOOST_INTERVAL_SEC"),
        title="Khoảng cách strategic boost",
        section="Bảo trì & cảnh báo",
        description="Tối thiểu thời gian giữa các lần boost chiến lược trong maintenance (giây).",
        min=60,
        max=86400 * 7,
        unit="giây",
    ),
    "IDLE_ENGAGEMENT_COOLDOWN_MINUTES": SettingSpec(
        key="IDLE_ENGAGEMENT_COOLDOWN_MINUTES",
        type="int",
        default_getter=_getattr_default("IDLE_ENGAGEMENT_COOLDOWN_MINUTES"),
        title="Cooldown giữa các phiên idle engagement",
        section="Tương tác khi rảnh",
        description="Sau một phiên tương tác khi rảnh, chờ tối thiểu bao nhiêu phút trước khi có thể chạy lại.",
        min=1,
        max=1440,
        unit="phút",
    ),
    "PUBLIC_BASE_URL": SettingSpec(
        key="PUBLIC_BASE_URL",
        type="str",
        default_getter=lambda: "",
        title="Địa chỉ mở tool từ điện thoại",
        section="Tích hợp",
        description=(
            "ADR-044: ví dụ http://192.168.1.10:8002 — IP của máy chạy tool trong mạng nhà (chạy "
            "start.ps1 -Lan để web nghe trên mạng). Đặt rồi thì tin video Telegram có dòng "
            "'Mở trên điện thoại' tải thẳng file về Files → Chia sẻ vào Facebook/TikTok/Threads. "
            "Ra ngoài nhà cần Tailscale (dùng IP Tailscale ở đây). Bỏ trống = không in link."
        ),
    ),
    "BUFFER_API_KEYS": SettingSpec(
        key="BUFFER_API_KEYS",
        type="text",
        default_getter=lambda: "",
        title="Danh sách nhiều Buffer API Key",
        section="Tích hợp",
        description=(
            "Hỗ trợ kết nối nhiều tài khoản Buffer (vượt giới hạn 3 kênh của gói Free). "
            "Nhập các API key phân cách bằng dấu phẩy, dòng mới hoặc JSON array [\"key1\", \"key2\"]. "
            "Nếu để trống, hệ thống sẽ sử dụng BUFFER_API_KEY trong file .env."
        ),
    ),
    "BUFFER_CHANNELS": SettingSpec(
        key="BUFFER_CHANNELS",
        type="text",
        default_getter=lambda: "",
        title="Kênh Buffer gắn nút Telegram",
        section="Tích hợp",
        description=(
            "JSON [{\"id\",\"name\"}]. Mỗi phần tử là một nút trên tin video sẵn sàng: "
            "bấm là xếp video reup và caption AI vào hàng chờ page đó. Để trống = không hiện nút."
        ),
    ),
    "BUFFER_MEDIA_BASE_URL": SettingSpec(
        key="BUFFER_MEDIA_BASE_URL",
        type="str",
        default_getter=lambda: "",
        title="Địa chỉ https để Buffer tải video",
        section="Tích hợp",
        description=(
            "Ví dụ https://media.example.com — gốc https công khai trỏ tới tool này, không đăng nhập. "
            "Buffer tải file reup lúc tới slot, nên địa chỉ phải cố định (không dùng link hết hạn). "
            "Bỏ trống = không phát video qua Buffer. http hoặc IP mạng nhà không dùng được."
        ),
    ),
    "TIKWM_API_BASE": SettingSpec(
        key="TIKWM_API_BASE",
        type="str",
        default_getter=_getattr_default("TIKWM_API_BASE"),
        title="TikWM API base URL",
        section="Quét TikTok & Viral",
        description="Endpoint API TikWM khi tải TikTok fallback (không dấu / cuối).",
    ),
    "TIKWM_API_TIMEOUT_SEC": SettingSpec(
        key="TIKWM_API_TIMEOUT_SEC",
        type="float",
        default_getter=_getattr_default("TIKWM_API_TIMEOUT_SEC"),
        title="TikWM API timeout",
        section="Quét TikTok & Viral",
        description="Timeout HTTP khi gọi API TikWM (giây).",
        min=1.0,
        max=120.0,
        unit="giây",
    ),
    "TELEGRAM_BOT_TOKEN": SettingSpec(
        key="TELEGRAM_BOT_TOKEN",
        type="str",
        default_getter=_getattr_default("TELEGRAM_BOT_TOKEN"),
        title="Telegram bot token",
        section="Tích hợp",
        description="Token từ @BotFather. Lưu trên web (DB) ưu tiên hơn .env; để trống khi lưu = giữ giá trị hiện tại.",
        is_secret=True,
        keep_blank=True,
        restart_required=True,
        env_var_name="TELEGRAM_BOT_TOKEN",
    ),
    "GOOGLE_API_KEY": SettingSpec(
        key="GOOGLE_API_KEY",
        type="str",
        default_getter=_getattr_default("GOOGLE_API_KEY"),
        title="Google / Gemini API key",
        section="AI Keys",
        description=(
            "Key từ https://aistudio.google.com/apikey — caption native (ưu tiên). "
            "Lưu trên web ưu tiên hơn .env. Để trống khi Lưu = giữ giá trị hiện tại."
        ),
        is_secret=True,
        keep_blank=True,
        env_var_name="GOOGLE_API_KEY",
    ),
    "OPENROUTER_API_KEY": SettingSpec(
        key="OPENROUTER_API_KEY",
        type="str",
        default_getter=_getattr_default("OPENROUTER_API_KEY"),
        title="OpenRouter API key (free)",
        section="AI Keys",
        description=(
            "Key free từ https://openrouter.ai/keys — dùng khi Gemini hết quota. "
            "Model mặc định openrouter/free (tự chọn model miễn phí, có vision nếu cần)."
        ),
        is_secret=True,
        keep_blank=True,
        env_var_name="OPENROUTER_API_KEY",
    ),
    "OPENROUTER_MODEL": SettingSpec(
        key="OPENROUTER_MODEL",
        type="str",
        default_getter=_getattr_default("OPENROUTER_MODEL"),
        title="OpenRouter model",
        section="AI Keys",
        description=(
            "Ví dụ: openrouter/free | google/gemma-4-31b-it:free | "
            "meta-llama/llama-3.2-11b-vision-instruct:free"
        ),
        keep_blank=True,
        env_var_name="OPENROUTER_MODEL",
    ),
    "TELEGRAM_CHAT_ID": SettingSpec(
        key="TELEGRAM_CHAT_ID",
        type="str",
        default_getter=_getattr_default("TELEGRAM_CHAT_ID"),
        title="Telegram chat ID",
        section="Tích hợp",
        description="ID chat/channel nhận thông báo (@userinfobot). Có thể sửa trên web.",
        keep_blank=True,
        restart_required=True,
        env_var_name="TELEGRAM_CHAT_ID",
    ),
    "THREADS_AUTO_MODE": SettingSpec(
        key="THREADS_AUTO_MODE",
        type="bool",
        default_getter=lambda: False,
        title="Bật Auto Threads News",
        section="Threads Auto",
        description="Tự động thu thập và đăng báo mới lên Threads.",
    ),
    "THREADS_POST_INTERVAL_MIN": SettingSpec(
        key="THREADS_POST_INTERVAL_MIN",
        type="int",
        default_getter=lambda: 180,
        title="Giới hạn thời gian (Cooldown)",
        section="Threads Auto",
        description=(
            "Chặn TẠO job news (global mọi Threads), không thay daily_limit lúc publish. "
            "Publish vẫn qua: claim cooldown_seconds → account.daily_limit / posts_per_page → post_delay. "
            "Đơn vị phút; đếm theo job.created_at."
        ),
        min=10,
        max=1440,
        unit="phút",
    ),
    "THREADS_MAX_ARTICLE_AGE_HOURS": SettingSpec(
        key="THREADS_MAX_ARTICLE_AGE_HOURS",
        type="int",
        default_getter=lambda: 6,
        title="Tuổi tối đa của bài tin",
        section="Threads Auto",
        description="Chỉ lấy bài tin còn mới trong số giờ này để tránh đăng lại tin đã nguội.",
        min=1,
        max=72,
        unit="giờ",
    ),
    "THREADS_TOPIC_DEDUP_HOURS": SettingSpec(
        key="THREADS_TOPIC_DEDUP_HOURS",
        type="int",
        default_getter=lambda: 24,
        title="Cửa sổ dedup chủ đề",
        section="Threads Auto",
        description="Nếu đã có bài Threads cùng `topic_key` trong số giờ này thì bỏ qua bài mới.",
        min=1,
        max=168,
        unit="giờ",
    ),
    "THREADS_ACCOUNT_CATEGORY_MAP": SettingSpec(
        key="THREADS_ACCOUNT_CATEGORY_MAP",
        type="text",
        default_getter=lambda: "{}",
        title="Map category theo account",
        section="Threads Auto",
        description="JSON map `account_id -> category` để route từng account Threads theo nhóm tin.",
    ),
    "THREADS_SCRAPE_CYCLE_MIN": SettingSpec(
        key="THREADS_SCRAPE_CYCLE_MIN",
        type="int",
        default_getter=lambda: 30,
        title="Chu kỳ quét tin mới",
        section="Threads Auto",
        description="Worker quét nguồn tin tức mỗi bao nhiêu phút. Giảm = cập nhật nhanh hơn, tăng tải hệ thống.",
        min=5,
        max=360,
        unit="phút",
    ),
    "THREADS_MAX_CHARS_PER_SEGMENT": SettingSpec(
        key="THREADS_MAX_CHARS_PER_SEGMENT",
        type="int",
        default_getter=lambda: 450,
        title="Ký tự tối đa mỗi bài trong thread",
        section="Threads Auto",
        description="Giới hạn ký tự cho mỗi bài đăng trong chuỗi thread (Threads giới hạn ~500 ký tự).",
        min=100,
        max=500,
        unit="ký tự",
    ),
    "THREADS_MAX_CAPTION_LENGTH": SettingSpec(
        key="THREADS_MAX_CAPTION_LENGTH",
        type="int",
        default_getter=lambda: 500,
        title="Ký tự tối đa caption (cắt cuối)",
        section="Threads Auto",
        description="Giới hạn cuối cùng cho caption sau khi thêm nguồn. Bài vượt quá sẽ bị cắt bớt.",
        min=200,
        max=600,
        unit="ký tự",
    ),
    "THREADS_AI_PROMPT": SettingSpec(
        key="THREADS_AI_PROMPT",
        type="text",
        default_getter=lambda: """Hãy đóng vai chuyên gia sáng tạo nội dung cho Threads.
Viết lại tin tức này thành bài đăng Threads cực thu hút.

YÊU CẦU ĐẶC BIỆT (Threading):
- Nếu tin tức dài hoặc có nhiều ý hay, hãy chia thành một chuỗi (thread) gồm 2-4 bài đăng.
- Bài đầu tiên (Head) phải cực kỳ "giật gân" (Hook).
- Các bài sau bổ sung chi tiết.
- Mỗi bài dưới {max_chars} ký tự.

QUY TẮC STYLE:
1. TIÊU ĐỀ VIẾT HOA (Hook), dùng emoji biểu cảm ‼️🔥.
2. Cấu trúc: 2-5 dòng, không hashtag.
3. Cung cấp nội dung cô đọng nhất.

TIN GỐC:
Tiêu đề: {title}
Tóm tắt: {summary}
Nguồn: {source_name}

TRẢ VỀ JSON LIST (Mảng các object):
[
  {{"caption": "Nội dung bài 1...", "reasoning": "..."}},
  {{"caption": "Nội dung bài 2...", "reasoning": "..."}}
]""",
        title="AI Prompt viết bài Threads",
        section="Threads Auto",
        description="Template prompt gửi cho Gemini. Dùng {title}, {summary}, {source_name}, {max_chars} làm biến thay thế.",
        studio_only=True,
    ),
    # PLAN-157: video toàn ảnh nhiều cảnh → dựng từng cảnh rồi ghép, mỗi lần ffmpeg chỉ mở 1 ảnh (~40 MB / input mở cùng lúc).
    "studio.segment_render_over": SettingSpec(
        key="studio.segment_render_over",
        type="int",
        default_getter=lambda: 12,
        title="Studio: dựng theo từng cảnh khi quá N ảnh",
        section="Xử lý video (FFmpeg)",
        description="Video chỉ gồm ảnh tĩnh (vd Audio→Doc) có nhiều hơn N cảnh thì dựng từng cảnh rồi ghép — đỡ RAM (mỗi ảnh mở cùng lúc tốn ~40 MB). 0 = luôn dựng một lượt.",
        min=0,
        max=1000,
        unit="cảnh",
    ),
    # ── Studio — Audio→Doc (PLAN-157 / ADR-065): mọi tham số chỉnh trên web, đọc qua studio/doc/config.py ──
    "doc.default_language": SettingSpec(
        key="doc.default_language",
        type="enum",
        default_getter=lambda: 'auto',
        title="Ngôn ngữ audio mặc định",
        section="Studio — Audio→Doc",
        description="Ô chọn ngôn ngữ khi tải audio lên. «Tự nhận» = Whisper tự đoán.",
        choices=['auto', 'vi', 'en', 'zh', 'ja', 'ko', 'th', 'id', 'fr', 'es', 'de', 'pt'],
        enum_labels={'auto': 'Tự nhận', 'vi': 'Tiếng Việt', 'en': 'English', 'zh': '中文', 'ja': '日本語', 'ko': '한국어', 'th': 'ไทย', 'id': 'Bahasa Indonesia', 'fr': 'Français', 'es': 'Español', 'de': 'Deutsch', 'pt': 'Português'},
    ),
    "doc.preview_sec": SettingSpec(
        key="doc.preview_sec",
        type="int",
        default_getter=lambda: 0,
        title="Độ dài bản dựng",
        section="Studio — Audio→Doc",
        description="Số giây đầu audio đem dựng. 0 = toàn bộ audio.",
        min=0,
        max=7200,
        unit='giây',
    ),
    "doc.shot_sec": SettingSpec(
        key="doc.shot_sec",
        type="float",
        default_getter=lambda: 7.0,
        title="Độ dài cảnh mong muốn",
        section="Studio — Audio→Doc",
        description="Gộp các câu lời thoại liền nhau tới gần độ dài này thành một cảnh (một ảnh).",
        min=2,
        max=60,
        unit='giây',
    ),
    "doc.shot_min_sec": SettingSpec(
        key="doc.shot_min_sec",
        type="float",
        default_getter=lambda: 2.0,
        title="Cảnh ngắn nhất",
        section="Studio — Audio→Doc",
        description="Cảnh ngắn hơn thì gộp vào cảnh bên cạnh.",
        min=0.5,
        max=30,
        unit='giây',
    ),
    "doc.shot_max_sec": SettingSpec(
        key="doc.shot_max_sec",
        type="float",
        default_getter=lambda: 12.0,
        title="Cảnh dài nhất",
        section="Studio — Audio→Doc",
        description="Câu dài hơn thì cắt đều thành nhiều cảnh.",
        min=2,
        max=120,
        unit='giây',
    ),
    "doc.beat_pause_sec": SettingSpec(
        key="doc.beat_pause_sec",
        type="float",
        default_getter=lambda: 1.2,
        title="Khoảng lặng tách đoạn ý",
        section="Studio — Audio→Doc",
        description="Hai câu cách nhau lâu hơn mức này thì sang đoạn ý mới.",
        min=0.2,
        max=10,
        unit='giây',
    ),
    "doc.beat_max_sec": SettingSpec(
        key="doc.beat_max_sec",
        type="float",
        default_getter=lambda: 90.0,
        title="Đoạn ý dài nhất",
        section="Studio — Audio→Doc",
        description="Đoạn ý dài hơn thì tự tách.",
        min=15,
        max=900,
        unit='giây',
    ),
    "doc.canvas": SettingSpec(
        key="doc.canvas",
        type="enum",
        default_getter=lambda: '1920x1080',
        title="Khung hình",
        section="Studio — Audio→Doc",
        description="Kích thước video dựng ra.",
        choices=['1920x1080', '1280x720', '1080x1920'],
        enum_labels={'1920x1080': '1920×1080 ngang (Full HD)', '1280x720': '1280×720 ngang (nhẹ máy)', '1080x1920': '1080×1920 dọc'},
    ),
    "doc.fps": SettingSpec(
        key="doc.fps",
        type="int",
        default_getter=lambda: 30,
        title="Số khung hình / giây",
        section="Studio — Audio→Doc",
        description="",
        min=24,
        max=60,
        unit='fps',
    ),
    "doc.fit": SettingSpec(
        key="doc.fit",
        type="enum",
        default_getter=lambda: 'crop',
        title="Ảnh lệch khung",
        section="Studio — Audio→Doc",
        description="crop = cắt cho đầy khung; blur_pad = giữ nguyên ảnh, nền mờ.",
        choices=['crop', 'blur_pad'],
        enum_labels={'crop': 'Cắt cho đầy khung', 'blur_pad': 'Giữ ảnh, nền mờ'},
    ),
    "doc.subtitles": SettingSpec(
        key="doc.subtitles",
        type="bool",
        default_getter=lambda: True,
        title="Đốt phụ đề",
        section="Studio — Audio→Doc",
        description="Phụ đề lấy từ lời đã chép (đúng ngôn ngữ audio).",
    ),
    "doc.subtitle_font_size": SettingSpec(
        key="doc.subtitle_font_size",
        type="int",
        default_getter=lambda: 48,
        title="Cỡ chữ phụ đề",
        section="Studio — Audio→Doc",
        description="",
        min=16,
        max=120,
        unit='px',
    ),
    "doc.subtitle_margin_v": SettingSpec(
        key="doc.subtitle_margin_v",
        type="int",
        default_getter=lambda: 80,
        title="Khoảng cách đáy phụ đề",
        section="Studio — Audio→Doc",
        description="",
        min=0,
        max=800,
        unit='px',
    ),
    "doc.subtitle_max_chars": SettingSpec(
        key="doc.subtitle_max_chars",
        type="int",
        default_getter=lambda: 180,
        title="Độ dài tối đa một câu phụ đề",
        section="Studio — Audio→Doc",
        description="Câu lời thoại dài hơn thì tách thành nhiều câu phụ đề nối tiếp (chia theo thời gian). Xuống dòng tự theo bề ngang khung.",
        min=40,
        max=500,
    ),
    "doc.voice_volume": SettingSpec(
        key="doc.voice_volume",
        type="float",
        default_getter=lambda: 1.0,
        title="Âm lượng giọng đọc",
        section="Studio — Audio→Doc",
        description="1 = giữ nguyên.",
        min=0,
        max=2,
    ),
    "doc.credit": SettingSpec(
        key="doc.credit",
        type="str",
        default_getter=lambda: '',
        title="Dòng ghi công",
        section="Studio — Audio→Doc",
        description="Chữ ghi công trên video. Để trống = không ghi.",
    ),
    "doc.motions": SettingSpec(
        key="doc.motions",
        type="str",
        default_getter=lambda: 'slow_zoom_in,pan_left,slow_zoom_out,pan_right,static',
        title="Hiệu ứng ảnh (luân phiên)",
        section="Studio — Audio→Doc",
        description="Danh sách cách nhau dấu phẩy: slow_zoom_in, slow_zoom_out, pan_left, pan_right, static. Tên sai bị bỏ qua.",
    ),
    "doc.kb_zoom_max": SettingSpec(
        key="doc.kb_zoom_max",
        type="float",
        default_getter=lambda: 1.2,
        title="Zoom tối đa",
        section="Studio — Audio→Doc",
        description="1.2 = phóng 20%.",
        min=1.0,
        max=1.6,
    ),
    "doc.kb_zoom_per_sec": SettingSpec(
        key="doc.kb_zoom_per_sec",
        type="float",
        default_getter=lambda: 0.045,
        title="Tốc độ zoom",
        section="Studio — Audio→Doc",
        description="Mức phóng thêm mỗi giây.",
        min=0.005,
        max=0.3,
    ),
    "doc.kb_pan_zoom": SettingSpec(
        key="doc.kb_pan_zoom",
        type="float",
        default_getter=lambda: 1.15,
        title="Mức phóng khi lia",
        section="Studio — Audio→Doc",
        description="Lia trái/phải cần phóng nhẹ để có chỗ lia.",
        min=1.0,
        max=1.6,
    ),
    "doc.kb_upscale": SettingSpec(
        key="doc.kb_upscale",
        type="float",
        default_getter=lambda: 2.0,
        title="Độ nét khi zoom",
        section="Studio — Audio→Doc",
        description="Phóng ảnh trước khi zoom để không vỡ hạt. RAM tăng theo bình phương — máy yếu để 1.5.",
        min=1.0,
        max=3.0,
        unit='×',
    ),
    "doc.src_wikimedia": SettingSpec(
        key="doc.src_wikimedia",
        type="bool",
        default_getter=lambda: True,
        title="Nguồn ảnh: Wikimedia Commons",
        section="Studio — Audio→Doc",
        description="Miễn phí, không cần key, có giấy phép từng ảnh.",
    ),
    "doc.src_openverse": SettingSpec(
        key="doc.src_openverse",
        type="bool",
        default_getter=lambda: True,
        title="Nguồn ảnh: Openverse",
        section="Studio — Audio→Doc",
        description="Miễn phí, không cần key, ảnh Creative Commons.",
    ),
    "doc.src_pexels": SettingSpec(
        key="doc.src_pexels",
        type="bool",
        default_getter=lambda: False,
        title="Nguồn ảnh: Pexels",
        section="Studio — Audio→Doc",
        description="Cần Pexels API key.",
    ),
    "doc.src_pixabay": SettingSpec(
        key="doc.src_pixabay",
        type="bool",
        default_getter=lambda: False,
        title="Nguồn ảnh: Pixabay",
        section="Studio — Audio→Doc",
        description="Cần Pixabay API key.",
    ),
    "doc.src_google": SettingSpec(
        key="doc.src_google",
        type="bool",
        default_getter=lambda: False,
        title="Nguồn ảnh: Google Images",
        section="Studio — Audio→Doc",
        description="Cần Google API key + Search engine ID. Ảnh Google không rõ quyền → luôn phải tự kiểm.",
    ),
    "doc.pexels_key": SettingSpec(
        key="doc.pexels_key",
        type="str",
        default_getter=lambda: '',
        title="Pexels API key",
        section="Studio — Audio→Doc",
        description="Lấy ở pexels.com/api. Để trống khi lưu = giữ giá trị hiện tại.",
        is_secret=True,
        keep_blank=True,
    ),
    "doc.pixabay_key": SettingSpec(
        key="doc.pixabay_key",
        type="str",
        default_getter=lambda: '',
        title="Pixabay API key",
        section="Studio — Audio→Doc",
        description="Lấy ở pixabay.com/api/docs. Để trống khi lưu = giữ giá trị hiện tại.",
        is_secret=True,
        keep_blank=True,
    ),
    "doc.google_key": SettingSpec(
        key="doc.google_key",
        type="str",
        default_getter=lambda: '',
        title="Google Custom Search API key",
        section="Studio — Audio→Doc",
        description="100 lượt tìm/ngày miễn phí. Để trống khi lưu = giữ giá trị hiện tại.",
        is_secret=True,
        keep_blank=True,
    ),
    "doc.google_cx": SettingSpec(
        key="doc.google_cx",
        type="str",
        default_getter=lambda: '',
        title="Google Search engine ID (cx)",
        section="Studio — Audio→Doc",
        description="Tạo ở programmablesearchengine.google.com, bật tìm ảnh.",
    ),
    "doc.candidates_per_source": SettingSpec(
        key="doc.candidates_per_source",
        type="int",
        default_getter=lambda: 6,
        title="Số ảnh gợi ý mỗi nguồn",
        section="Studio — Audio→Doc",
        description="",
        min=1,
        max=30,
    ),
    "doc.image_min_width": SettingSpec(
        key="doc.image_min_width",
        type="int",
        default_getter=lambda: 1280,
        title="Bề ngang ảnh tối thiểu",
        section="Studio — Audio→Doc",
        description="Ảnh nhỏ hơn bị bỏ khỏi gợi ý.",
        min=0,
        max=8000,
        unit='px',
    ),
    "doc.image_max_mb": SettingSpec(
        key="doc.image_max_mb",
        type="int",
        default_getter=lambda: 25,
        title="Dung lượng ảnh tối đa khi tải về",
        section="Studio — Audio→Doc",
        description="",
        min=1,
        max=200,
        unit='MB',
    ),
    "doc.search_timeout_sec": SettingSpec(
        key="doc.search_timeout_sec",
        type="int",
        default_getter=lambda: 10,
        title="Thời gian chờ mỗi nguồn ảnh",
        section="Studio — Audio→Doc",
        description="",
        min=2,
        max=60,
        unit='giây',
    ),
    # ── Threads — Kéo khách về bot (threads/growth): giới hạn an toàn, đọc qua growth/config.load_limits() ──
    "growth.max_replies_per_hour": SettingSpec(
        key="growth.max_replies_per_hour",
        type="int",
        default_getter=lambda: 5,
        title="Kéo khách: tối đa reply / giờ",
        section="Threads — Kéo khách",
        description="Quá số này trong 60 phút gần nhất thì chưa cho đăng reply mới (chống checkpoint).",
        min=0,
        max=100,
        unit="reply",
    ),
    "growth.max_replies_per_day": SettingSpec(
        key="growth.max_replies_per_day",
        type="int",
        default_getter=lambda: 25,
        title="Kéo khách: tối đa reply / ngày",
        section="Threads — Kéo khách",
        description="Tính trong 24 giờ gần nhất.",
        min=0,
        max=1000,
        unit="reply",
    ),
    "growth.min_delay_sec": SettingSpec(
        key="growth.min_delay_sec",
        type="int",
        default_getter=lambda: 180,
        title="Kéo khách: giãn cách tối thiểu",
        section="Threads — Kéo khách",
        description="Khoảng cách ngắn nhất giữa hai reply. Lần chờ thực tế bốc ngẫu nhiên tới mức tối đa.",
        min=0,
        max=86400,
        unit="giây",
        pair_with="growth.max_delay_sec",
    ),
    "growth.max_delay_sec": SettingSpec(
        key="growth.max_delay_sec",
        type="int",
        default_getter=lambda: 420,
        title="Kéo khách: giãn cách tối đa",
        section="Threads — Kéo khách",
        min=0,
        max=86400,
        unit="giây",
    ),
    "growth.min_relevance": SettingSpec(
        key="growth.min_relevance",
        type="int",
        default_getter=lambda: 40,
        title="Kéo khách: điểm phù hợp tối thiểu",
        section="Threads — Kéo khách",
        description="Bài dưới điểm này bị bỏ qua, không sinh reply (0–99).",
        min=0,
        max=99,
    ),
    "growth.enabled": SettingSpec(
        key="growth.enabled",
        type="bool",
        default_getter=lambda: False,
        title='Kéo khách: bật quét + tự đăng',
        section="Threads — Kéo khách",
        description='Bật thì worker Threads_Growth quét Threads theo từ khóa và tự reply. Gặp checkpoint / mất đăng nhập bot tự tắt mục này.',
    ),
    "growth.scan_interval_min": SettingSpec(
        key="growth.scan_interval_min",
        type="int",
        default_getter=lambda: 60,
        title='Kéo khách: quét mỗi',
        section="Threads — Kéo khách",
        description='Khoảng cách giữa hai vòng quét.',
        min=10,
        max=1440,
        unit='phút',
    ),
    "growth.auto_post_min_relevance": SettingSpec(
        key="growth.auto_post_min_relevance",
        type="int",
        default_getter=lambda: 40,
        title='Kéo khách: điểm tự đăng',
        section="Threads — Kéo khách",
        description='Bài đạt điểm này trở lên thì bot tự reply. Đặt bằng «điểm phù hợp tối thiểu» = tự động hoàn toàn (mặc định); cao hơn thì bài ở giữa chờ duyệt trên web. 100 = không tự đăng bài nào.',
        min=0,
        max=100,
    ),
    "growth.telegram_review": SettingSpec(
        key="growth.telegram_review",
        type="bool",
        default_getter=lambda: False,
        title="Kéo khách: gửi bài chờ duyệt lên Telegram",
        section="Threads — Kéo khách",
        description="Bật: mỗi bài chờ duyệt gửi Telegram kèm nút Đăng / Bỏ / Đổi A-B. Tắt (mặc định): chỉ báo cáo reply đã đăng sau mỗi vòng.",
    ),
    "growth.max_post_age_hours": SettingSpec(
        key="growth.max_post_age_hours",
        type="int",
        default_getter=lambda: 48,
        title='Kéo khách: bỏ bài cũ hơn',
        section="Threads — Kéo khách",
        description='Chỉ reply bài đăng trong khoảng này.',
        min=1,
        max=720,
        unit='giờ',
    ),
    "growth.author_cooldown_days": SettingSpec(
        key="growth.author_cooldown_days",
        type="int",
        default_getter=lambda: 14,
        title='Kéo khách: không reply lại cùng người trong',
        section="Threads — Kéo khách",
        description='Đã reply một người thì bỏ qua bài khác của người đó trong số ngày này.',
        min=0,
        max=365,
        unit='ngày',
    ),
    "growth.posts_per_keyword": SettingSpec(
        key="growth.posts_per_keyword",
        type="int",
        default_getter=lambda: 10,
        title='Kéo khách: số bài đọc mỗi từ khóa',
        section="Threads — Kéo khách",
        description='Mỗi vòng, mỗi từ khóa đọc tối đa bấy nhiêu bài mới nhất.',
        min=1,
        max=50,
        unit='bài',
    ),
    "growth.vietnamese_only": SettingSpec(
        key="growth.vietnamese_only",
        type="bool",
        default_getter=lambda: True,
        title="Kéo khách: chỉ bài tiếng Việt",
        section="Threads — Kéo khách",
        description="Tìm «voucher shopee» ra nhiều bài Indonesia / Thái — bật để bỏ bài không phải tiếng Việt.",
    ),
    "growth.search_top": SettingSpec(
        key="growth.search_top",
        type="bool",
        default_getter=lambda: True,
        title="Kéo khách: quét thêm tab «Hàng đầu»",
        section="Threads — Kéo khách",
        description="Ngoài bài mới nhất, đọc thêm bài đang được nhiều người xem — reply ở đó nhiều người thấy hơn "
                    "(mỗi vòng mở gấp đôi số trang tìm kiếm).",
    ),
    "growth.min_reach": SettingSpec(
        key="growth.min_reach",
        type="int",
        default_getter=lambda: 175,
        title="Kéo khách: độ phủ tối thiểu",
        section="Threads — Kéo khách",
        description="Chỉ reply bài có độ phủ từ mức này trở lên. Độ phủ = 3×số reply + số like lúc quét. "
                    "175 là mức cao đo trên 875 bài quét trong 14 ngày tới 2026-12-02: khoảng 10% bài đạt. 0 = không lọc.",
        min=0,
        max=200,
        unit="điểm",
    ),
    # PLAN-201: default-off proposed capabilities; registration never writes runtime overrides.
    "growth.social_enabled": SettingSpec(
        key="growth.social_enabled", type="bool", default_getter=lambda: False,
        title="Bật tương tác hội thoại thử nghiệm", section="Threads — Hội thoại và Content",
        description="Mặc định tắt. Chỉ us28qt theo plan đã duyệt; vẫn cần thời gian pilot hợp lệ, quyền tài khoản và mọi chốt gửi.",
    ),
    "growth.editorial_enabled": SettingSpec(
        key="growth.editorial_enabled", type="bool", default_getter=lambda: False,
        title="Bật content hội thoại thử nghiệm", section="Threads — Hội thoại và Content",
        description="Mặc định tắt. Thay chế độ sale/deal trong pilot được duyệt, không cộng thêm lịch hoặc tự bật lại sale khi hết hạn.",
    ),
    "growth.social_pilot_start": SettingSpec(
        key="growth.social_pilot_start", type="str", default_getter=lambda: "",
        title="Pilot: thời điểm bắt đầu có múi giờ", section="Threads — Hội thoại và Content",
        description="ISO8601 có múi giờ; chưa cấu hình hoặc sai định dạng thì không kích hoạt.",
    ),
    "growth.social_pilot_end": SettingSpec(
        key="growth.social_pilot_end", type="str", default_getter=lambda: "",
        title="Pilot: thời điểm kết thúc có múi giờ", section="Threads — Hội thoại và Content",
        description="ISO8601 có múi giờ, sau bắt đầu và không quá 7 ngày. Hết hạn ngừng nhánh mới; không khôi phục lịch cũ.",
    ),
    "growth.social_post_times": SettingSpec(
        key="growth.social_post_times", type="str", default_getter=lambda: "11:45,17:30,20:15",
        title="Content: ba khung giờ thử ban đầu", section="Threads — Hội thoại và Content",
        description="Giờ Việt Nam, chọn trong 11:45,17:30,20:15; tối đa 3 bài/ngày. Đây là lịch thử hiện có, chưa chứng minh giờ tối ưu.",
    ),
    "growth.social_originals_per_day": SettingSpec(
        key="growth.social_originals_per_day", type="int", default_getter=lambda: 3,
        title="Content: tối đa bài gốc / ngày VN", section="Threads — Hội thoại và Content",
        description="Trần con 3 bài/ngày VN theo slot đã duyệt; vẫn chịu hold chưa xác minh.", min=0, max=3,
    ),
    "growth.social_openers_per_day": SettingSpec(
        key="growth.social_openers_per_day", type="int", default_getter=lambda: 3,
        title="Hội thoại: tối đa lời mở / rolling 24h", section="Threads — Hội thoại và Content",
        description="Trần con trong ngân sách reply chung 20/24h,3/1h; không cộng thêm allowance.", min=0, max=3,
    ),
    "growth.social_continuations_per_day": SettingSpec(
        key="growth.social_continuations_per_day", type="int", default_getter=lambda: 2,
        title="Hội thoại: tối đa lượt nối mới / rolling 24h", section="Threads — Hội thoại và Content",
        description="Trần con 2 lượt mới trong ngân sách chung, không thay quyền hoặc bỏ hold.", min=0, max=2,
    ),
    "growth.social_max_candidates_per_scan": SettingSpec(
        key="growth.social_max_candidates_per_scan", type="int", default_getter=lambda: 10,
        title="Hội thoại: tối đa bài đánh giá / vòng", section="Threads — Hội thoại và Content",
        description="Giới hạn tài nguyên; không đồng nghĩa số người hoặc số khách.", min=0, max=10,
    ),
    "growth.social_max_drafts_per_scan": SettingSpec(
        key="growth.social_max_drafts_per_scan", type="int", default_getter=lambda: 3,
        title="Hội thoại: tối đa nháp / vòng", section="Threads — Hội thoại và Content",
        description="Nháp chưa phải hành động gửi; vẫn phải qua topic/fact/voice/quyền và bằng chứng.", min=0, max=3,
    ),
    "growth.social_max_sources_per_scan": SettingSpec(
        key="growth.social_max_sources_per_scan", type="int", default_getter=lambda: 4,
        title="Hội thoại: tối đa nguồn đọc / vòng", section="Threads — Hội thoại và Content",
        description="Tối đa 3 query và 1 lượt feed theo plan; không tăng trần quét hiện có.", min=0, max=4,
    ),
    "growth.own_posts_enabled": SettingSpec(
        key="growth.own_posts_enabled",
        type="bool",
        default_getter=lambda: True,
        title="Kéo khách: tự đăng bài riêng",
        section="Threads — Kéo khách",
        description="Tự đăng bài trên tài khoản Threads theo các khung giờ bên dưới: deal Shopee đang rẻ thật (kho deal "
                    "Cashbot) hoặc bài nhắc dịp sale lớn sắp tới. AI lỗi thì bỏ khung đó, không đăng câu mẫu.",
    ),
    "growth.own_post_times": SettingSpec(
        key="growth.own_post_times",
        type="str",
        default_getter=lambda: "11:45, 20:15",
        title="Kéo khách: giờ đăng bài riêng",
        section="Threads — Kéo khách",
        description="Giờ Việt Nam, cách nhau dấu phẩy — mỗi khung 1 bài (đăng lệch ngẫu nhiên tới 25 phút). "
                    "Trưa và tối là lúc nhiều người lướt nhất.",
    ),
    "growth.followup_enabled": SettingSpec(
        key="growth.followup_enabled",
        type="bool",
        default_getter=lambda: True,
        title="Kéo khách: trả lời người hỏi lại",
        section="Threads — Kéo khách",
        description="Kiểm các reply mình đã đăng; ai trả lời lại mình (hỏi bot gì, dùng sao, có thật không…) thì AI trả "
                    "lời đúng câu hỏi. Cảm ơn / chê / spam thì bỏ qua.",
    ),
    "growth.followup_max_per_day": SettingSpec(
        key="growth.followup_max_per_day",
        type="int",
        default_getter=lambda: 15,
        title="Kéo khách: tối đa trả lời lại / ngày",
        section="Threads — Kéo khách",
        description="Tính riêng, không trừ vào hạn mức reply bài mới.",
        min=0,
        max=100,
        unit="lần",
    ),
    "growth.followup_lookback_hours": SettingSpec(
        key="growth.followup_lookback_hours",
        type="int",
        default_getter=lambda: 48,
        title="Kéo khách: kiểm reply đăng trong",
        section="Threads — Kéo khách",
        description="Chỉ kiểm người hỏi lại dưới các reply đăng trong bấy nhiêu giờ gần đây (mỗi reply kiểm lại tối đa "
                    "3 giờ / lần).",
        min=6,
        max=240,
        unit="giờ",
    ),
    "growth.top_level_only": SettingSpec(
        key="growth.top_level_only",
        type="bool",
        default_getter=lambda: True,
        title="Kéo khách: chỉ reply bài gốc",
        section="Threads — Kéo khách",
        description="Bỏ các bài là reply trong cuộc trò chuyện của người khác.",
    ),
    "growth.keywords_cashbot": SettingSpec(
        key="growth.keywords_cashbot",
        type="str",
        default_getter=lambda: 'săn sale shopee, mã giảm giá shopee, voucher shopee, áp mã shopee, mua shopee hoàn tiền, voucher tiktok shop, tiết kiệm tiền shopee',
        title='Kéo khách: từ khóa Cashbot',
        section="Threads — Kéo khách",
        description='Cách nhau bằng dấu phẩy. Dùng để tìm bài trên Threads và cộng điểm phù hợp.',
    ),
    "growth.keywords_ai_store": SettingSpec(
        key="growth.keywords_ai_store",
        type="str",
        default_getter=lambda: 'mua capcut pro, capcut pro 7 ngày, tài khoản capcut, muse ai, tài khoản muse, gemini plus, gemini 6 tháng',
        title='Kéo khách: từ khóa AI Pass Store',
        section="Threads — Kéo khách",
        description='Cách nhau bằng dấu phẩy. Mỗi reply một món đang bán: CapCut 7 ngày, Muse 1B, Gemini 6 tháng.',
    ),
    "growth.cashbot_a_angle": SettingSpec(
        key="growth.cashbot_a_angle",
        type="str",
        default_getter=lambda: 'Mua Shopee / TikTok Shop thì dán link qua bot là được hoàn lại tiền, tiền về thẳng tài khoản ngân hàng chứ không phải xu.',
        title='Cashbot A: góc tiếp cận',
        section="Threads — Kéo khách",
        description='AI dựa vào đây để viết reply cho biến thể A.',
    ),
    "growth.cashbot_a_hook": SettingSpec(
        key="growth.cashbot_a_hook",
        type="str",
        default_getter=lambda: 'ủa b mua shopee mà chưa dán link qua @zt_shopee_bot hả, nó hoàn lại tiền về thẳng tài khoản luôn á, t xài mấy đơn rồi đỡ đc kha khá',
        title='Cashbot A: câu mẫu',
        section="Threads — Kéo khách",
        description='Dùng khi AI lỗi.',
    ),
    "growth.cashbot_b_angle": SettingSpec(
        key="growth.cashbot_b_angle",
        type="str",
        default_getter=lambda: 'Nhấn mạnh vào tích lũy hạng Đồng/Bạc/Vàng để nhận thêm tỷ lệ hoàn tiền và săn voucher hot.',
        title='Cashbot B: góc tiếp cận',
        section="Threads — Kéo khách",
        description='',
    ),
    "growth.cashbot_b_hook": SettingSpec(
        key="growth.cashbot_b_hook",
        type="str",
        default_getter=lambda: 'b thử @zt_shopee_bot xem, mua nhiều lên hạng Vàng là đc hoàn thêm % á, săn voucher cũng tiện nữa',
        title='Cashbot B: câu mẫu',
        section="Threads — Kéo khách",
        description='',
    ),
    "growth.ai_store_a_angle": SettingSpec(
        key="growth.ai_store_a_angle",
        type="str",
        default_getter=lambda: 'Đúng một món khớp bài: CapCut Pro 7 ngày, hoặc Muse AI 1 tỷ token bảo hành 2 ngày, hoặc Gemini Plus 6 tháng. Quét QR xong bot gửi hàng. Không nói CapCut 30 ngày, Muse 2 tỷ, Gemini 12/18 tháng, GPT hay Canva. Không hứa số giây.',
        title='AI Store A: góc tiếp cận',
        section="Threads — Kéo khách",
        description='Một món đang bán, đúng bài.',
    ),
    "growth.ai_store_a_hook": SettingSpec(
        key="growth.ai_store_a_hook",
        type="str",
        default_getter=lambda: 'b cần thì xem trong bot tele, CapCut là bản 7 ngày, Muse 1 tỷ bảo hành 2 ngày, Gemini Plus 6 tháng — mỗi bài chỉ nói đúng một món, giá xem trong bot',
        title='AI Store A: câu mẫu',
        section="Threads — Kéo khách",
        description='',
    ),
    "growth.ai_store_b_angle": SettingSpec(
        key="growth.ai_store_b_angle",
        type="str",
        default_getter=lambda: 'Giá xem trong bot, chỉ một món khớp bài: CapCut Pro 7 ngày, Muse AI 1 tỷ token bảo hành 2 ngày, hoặc Gemini Plus 6 tháng. Không nói CapCut 30 ngày hay bảo hành 1 đổi 1. Không kéo GPT/Canva vào cùng reply.',
        title='AI Store B: góc tiếp cận',
        section="Threads — Kéo khách",
        description='Một món đang bán, giá trong bot.',
    ),
    "growth.ai_store_b_hook": SettingSpec(
        key="growth.ai_store_b_hook",
        type="str",
        default_getter=lambda: 'giá CapCut 7 ngày, Muse 1 tỷ và Gemini Plus 6 tháng ghi trong bot trước khi chuyển khoản, mỗi bài chỉ nhắc đúng một món',
        title='AI Store B: câu mẫu',
        section="Threads — Kéo khách",
        description='',
    ),
    "doc.ai_keywords": SettingSpec(
        key="doc.ai_keywords",
        type="bool",
        default_getter=lambda: True,
        title="AI rút từ khóa tìm ảnh",
        section="Studio — Audio→Doc",
        description="Sau khi chép lời, AI đề xuất từ khóa cho từng cảnh. Tắt = tự gõ.",
    ),
    "doc.rights_ok": SettingSpec(
        key="doc.rights_ok",
        type="enum",
        default_getter=lambda: 'verified_or_approved',
        title="Ảnh được phép dựng",
        section="Studio — Audio→Doc",
        description="Trạng thái quyền nào được đưa vào video.",
        choices=['verified_or_approved', 'approved_only'],
        enum_labels={'verified_or_approved': 'Đã kiểm quyền hoặc đã duyệt', 'approved_only': 'Chỉ ảnh đã duyệt'},
    ),
    "doc.rights_need_proof": SettingSpec(
        key="doc.rights_need_proof",
        type="bool",
        default_getter=lambda: True,
        title="Bắt buộc có bằng chứng quyền",
        section="Studio — Audio→Doc",
        description="Ảnh phải có giấy phép / ghi chú bằng chứng, hoặc đánh dấu là ảnh minh họa.",
    ),
    "doc.auto_verify_licenses": SettingSpec(
        key="doc.auto_verify_licenses",
        type="str",
        default_getter=lambda: 'cc0,pdm,cc-by,cc-by-sa,pexels,pixabay',
        title="Giấy phép tự coi là đã kiểm quyền",
        section="Studio — Audio→Doc",
        description="Ảnh internet có giấy phép trong danh sách → tự đánh dấu RIGHTS_VERIFIED (kèm link nguồn). NC/ND luôn bị hạn chế.",
    ),
}


_ENV_KEY_OVERRIDES: dict[str, str] = {
    "viral_min_views": "VIRAL_MIN_VIEWS",
    "viral_max_videos_per_channel": "VIRAL_MAX_VIDEOS_PER_CHANNEL",
}


def env_var_name_for(spec: SettingSpec) -> str:
    if spec.env_var_name:
        return spec.env_var_name
    return _ENV_KEY_OVERRIDES.get(spec.key, spec.key.upper())


def resolve_setting_source(spec: SettingSpec, has_db_override: bool) -> str:
    """
    Where the UI should describe the effective value as coming from:
    database (runtime override), environment (.env / process env), or default (built-in fallback).
    """
    if spec.env_only:
        if spec.key == "GOOGLE_API_KEY":
            has_env = bool(
                (os.environ.get("GEMINI_API_KEY") or "").strip()
                or (os.environ.get("GOOGLE_API_KEY") or "").strip()
            )
            return "environment" if has_env else "default"
        ev = env_var_name_for(spec)
        val = os.environ.get(ev)
        return "environment" if val not in (None, "") else "default"
    if has_db_override:
        return "database"
    ev = env_var_name_for(spec)
    if os.environ.get(ev) is not None and os.environ.get(ev) != "":
        return "environment"
    return "default"


def pair_secondary_keys() -> frozenset[str]:
    """Keys that are rendered inside their partner row (pair_with)."""
    return frozenset(s.pair_with for s in SETTINGS.values() if s.pair_with)


AI_STUDIO_TEMPLATE_KEYS: tuple[str, ...] = tuple(
    k for k, s in SETTINGS.items() if s.studio_only
)


def is_studio_only(spec: SettingSpec) -> bool:
    return spec.studio_only


def list_specs_for_settings_ui() -> dict[str, list[SettingSpec]]:
    """Settings page sections — excludes AI Studio–only prompt/template keys."""
    grouped: dict[str, list[SettingSpec]] = {}
    for spec in SETTINGS.values():
        if spec.studio_only:
            continue
        grouped.setdefault(spec.section, []).append(spec)
    for sec in grouped:
        grouped[sec].sort(key=lambda s: s.title.lower())
    return dict(sorted(grouped.items(), key=lambda kv: kv[0].lower()))


def section_visible_count(specs: list[SettingSpec]) -> int:
    """Card count after collapsing pair_with secondaries."""
    sec = pair_secondary_keys()
    return len(specs) - sum(1 for s in specs if s.key in sec)


_CACHE_TTL_SEC = 3.0
_cache_ts: float = 0.0
_cache_values: dict[str, Any] = {}


def _cast_value(spec: SettingSpec, raw: str | None) -> Any:
    if raw is None:
        return None
    s = str(raw).strip()
    if spec.type == "int":
        return int(float(s))  # support "10.0" submissions
    if spec.type == "float":
        return float(s)
    if spec.type == "bool":
        return s.lower() in ("1", "true", "yes", "on")
    if spec.type == "enum":
        if spec.choices and s not in spec.choices:
            raise ValueError(f"Invalid choice for {spec.key}")
        return s
    return s


def _validate(spec: SettingSpec, value: Any) -> Any:
    if value is None:
        return value
    if spec.type in ("int", "float"):
        if spec.min is not None and float(value) < float(spec.min):
            raise ValueError(f"{spec.key} must be >= {spec.min}")
        if spec.max is not None and float(value) > float(spec.max):
            raise ValueError(f"{spec.key} must be <= {spec.max}")
    if spec.type == "enum":
        if spec.choices and value not in spec.choices:
            raise ValueError(f"{spec.key} must be one of: {', '.join(spec.choices)}")
    return value


def get_overrides(db: Session, use_cache: bool = True) -> dict[str, Any]:
    global _cache_ts, _cache_values
    now = time.time()
    if use_cache and _cache_values and (now - _cache_ts) < _CACHE_TTL_SEC:
        return dict(_cache_values)

    rows = db.query(RuntimeSetting).all()
    values: dict[str, Any] = {}
    for r in rows:
        spec = SETTINGS.get(r.key)
        if not spec:
            continue
        try:
            values[r.key] = _validate(spec, _cast_value(spec, r.value))
        except Exception:
            # ignore invalid stored values (do not break runtime)
            continue
    _cache_values = dict(values)
    _cache_ts = now
    return dict(values)


def get_effective(db: Session, key: str) -> Any:
    spec = SETTINGS.get(key)
    if not spec:
        raise KeyError(key)
    if spec.env_only:
        return spec.default_getter()
    overrides = get_overrides(db, use_cache=True)
    if key in overrides:
        return overrides[key]
    return spec.default_getter()


def get(key: str, db: Session = None, default: Any = None) -> Any:
    """Safe getter that can instantiate its own DB session if needed, avoiding boilerplate in workers."""
    spec = SETTINGS.get(key)
    if not spec:
        return default
        
    def _fetch(session: Session):
        if spec.env_only:
            return spec.default_getter()
        overrides = get_overrides(session, use_cache=True)
        return overrides.get(key, spec.default_getter())

    from app.core.database.core import SessionLocal
    if db is not None:
        return _fetch(db)
    else:
        with SessionLocal() as new_db:
            return _fetch(new_db)

def get_int(key: str, default: int = 0, db: Session = None) -> int:
    try:
        val = get(key, db=db, default=default)
        return int(val) if val is not None else default
    except (ValueError, TypeError):
        return default

def get_bool(key: str, default: bool = False, db: Session = None) -> bool:
    val = get(key, db=db, default=default)
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.lower() in ('true', '1', 't', 'y', 'yes')
    return default

def get_str(key: str, default: str = "", db: Session = None) -> str:
    val = get(key, db=db, default=default)
    return str(val) if val is not None else default
    
def get_json(key: str, default: Any = None, db: Session = None) -> Any:
    import json
    val = get(key, db=db, default=None)
    if not val:
        return default
    try:
        if isinstance(val, str):
            return json.loads(val)
        return val
    except Exception:
        return default

def apply_runtime_overrides_to_config(db: Session) -> dict[str, Any]:
    """
    Apply DB overrides to this process's in-memory config module + os.environ.
    Returns the effective overrides applied.
    """
    overrides = get_overrides(db, use_cache=True)
    for key, value in overrides.items():
        sp = SETTINGS.get(key)
        if sp and sp.env_only:
            continue
        _push_config_value(key, value)
    _enforce_publish_hard_floors()
    return overrides


def _enforce_publish_hard_floors() -> None:
    """Defense in depth: even stale env/DB cannot undercut antiban floors."""
    conc = max(
        1,
        min(
            int(config.MAX_CONCURRENT_ACCOUNTS_MAX),
            int(getattr(config, "MAX_CONCURRENT_ACCOUNTS", 2) or 2),
        ),
    )
    config.MAX_CONCURRENT_ACCOUNTS = conc
    os.environ["MAX_CONCURRENT_ACCOUNTS"] = str(conc)

    floor = int(config.POST_DELAY_MIN_FLOOR)
    dmin = max(floor, int(getattr(config, "POST_DELAY_MIN_SEC", floor) or floor))
    dmax = max(dmin, int(getattr(config, "POST_DELAY_MAX_SEC", 90) or 90))
    config.POST_DELAY_MIN_SEC = dmin
    config.POST_DELAY_MAX_SEC = dmax
    os.environ["POST_DELAY_MIN_SEC"] = str(dmin)
    os.environ["POST_DELAY_MAX_SEC"] = str(dmax)


def _push_config_value(key: str, value: Any) -> None:
    """Write override into config module and matching process env vars."""
    if value is None:
        return
    sp = SETTINGS.get(key)
    ev = env_var_name_for(sp) if sp else key.upper()
    # Flat keys (SAFE_MODE) and dotted keys (worker.tick_seconds → WORKER_TICK_SECONDS)
    attr_candidates = [key]
    if ev and ev not in attr_candidates:
        attr_candidates.append(ev)

    if key == "GOOGLE_API_KEY":
        s = str(value)
        setattr(config, "GOOGLE_API_KEY", s)
        setattr(config, "GEMINI_API_KEY", s)
        os.environ["GOOGLE_API_KEY"] = s
        os.environ["GEMINI_API_KEY"] = s
        return

    if key in ("OPENROUTER_API_KEY", "OPENROUTER_MODEL", "OPENROUTER_BASE_URL"):
        s = str(value)
        setattr(config, key, s)
        os.environ[key] = s
        return

    for attr in attr_candidates:
        if hasattr(config, attr):
            setattr(config, attr, value)
            break

    if ev:
        os.environ[ev] = str(value)
    if key in (
        "publish.max_concurrent_accounts",
        "publish.delay_min_sec",
        "publish.delay_max_sec",
        "MAX_CONCURRENT_ACCOUNTS",
        "POST_DELAY_MIN_SEC",
        "POST_DELAY_MAX_SEC",
    ):
        _enforce_publish_hard_floors()


def refresh_integration_notifiers() -> None:
    """Re-bind Telegram notifier from current config (after dashboard save)."""
    try:
        from app.core.notifier.service import NotifierService, TelegramNotifier

        token = (getattr(config, "TELEGRAM_BOT_TOKEN", None) or "").strip()
        chat = (getattr(config, "TELEGRAM_CHAT_ID", None) or "").strip()
        if token and chat:
            NotifierService.replace(TelegramNotifier(token, chat))
        else:
            NotifierService.unregister_prefix("telegram:")
    except Exception:
        logger = __import__("logging").getLogger(__name__)
        logger.exception("refresh_integration_notifiers failed")


def load_runtime_settings_into_process(db: Session) -> dict[str, Any]:
    """Startup / after-save: DB overrides → config → notifier."""
    applied = apply_runtime_overrides_to_config(db)
    refresh_integration_notifiers()
    return applied


def upsert_setting(db: Session, key: str, raw_value: str | None, updated_by: str | None = None) -> Any:
    spec = SETTINGS.get(key)
    if not spec:
        raise ValueError("Unsupported key")
    if spec.env_only:
        raise ValueError("This setting is environment-only and cannot be changed from the dashboard")
    value = _validate(spec, _cast_value(spec, raw_value))
    if key in ("publish.delay_min_sec", "publish.delay_max_sec") and value is not None:
        other_key = "publish.delay_max_sec" if key == "publish.delay_min_sec" else "publish.delay_min_sec"
        other = get_int(
            other_key,
            config.POST_DELAY_MAX_SEC if other_key.endswith("max_sec") else config.POST_DELAY_MIN_SEC,
            db=db,
        )
        if key == "publish.delay_min_sec" and int(value) > int(other):
            raise ValueError("publish.delay_min_sec must be <= publish.delay_max_sec")
        if key == "publish.delay_max_sec" and int(value) < int(other):
            raise ValueError("publish.delay_max_sec must be >= publish.delay_min_sec")
    stored_value = str(value) if value is not None else None

    row = db.query(RuntimeSetting).filter(RuntimeSetting.key == key).first()
    old_value = row.value if row else None
    if row:
        row.value = stored_value
        row.type = spec.type
        row.updated_by = updated_by
    else:
        row = RuntimeSetting(key=key, value=stored_value, type=spec.type, updated_by=updated_by)
        db.add(row)

    db.add(
        RuntimeSettingAudit(
            key=key,
            old_value=old_value,
            new_value=stored_value,
            action="UPSERT",
            updated_by=updated_by,
        )
    )
    db.commit()
    # bust cache
    global _cache_ts, _cache_values
    _cache_ts = 0.0
    _cache_values = {}
    _push_config_value(key, value)
    if key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        refresh_integration_notifiers()
    return value


def reset_setting(db: Session, key: str, updated_by: str | None = None) -> None:
    spec = SETTINGS.get(key)
    if not spec:
        raise ValueError("Unsupported key")
    if spec.env_only:
        raise ValueError("This setting is environment-only and cannot be reset from the dashboard")
    row = db.query(RuntimeSetting).filter(RuntimeSetting.key == key).first()
    old_value = row.value if row else None
    if row:
        db.delete(row)
    db.add(
        RuntimeSettingAudit(
            key=key,
            old_value=old_value,
            new_value=None,
            action="RESET",
            updated_by=updated_by,
        )
    )
    db.commit()
    global _cache_ts, _cache_values
    _cache_ts = 0.0
    _cache_values = {}
    _restore_config_after_reset(key)
    if key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GOOGLE_API_KEY", "OPENROUTER_API_KEY", "OPENROUTER_MODEL"):
        apply_runtime_overrides_to_config(db)
        refresh_integration_notifiers()


def _restore_config_after_reset(key: str) -> None:
    """After deleting DB override, put config/env back to process-boot .env snapshot."""
    if key not in _ENV_BOOTSTRAP and not hasattr(config, key):
        return
    boot = _ENV_BOOTSTRAP.get(key, "")
    if key == "GOOGLE_API_KEY":
        setattr(config, "GOOGLE_API_KEY", boot)
        setattr(config, "GEMINI_API_KEY", boot)
        if boot:
            os.environ["GOOGLE_API_KEY"] = boot
            os.environ["GEMINI_API_KEY"] = boot
        else:
            os.environ.pop("GOOGLE_API_KEY", None)
            os.environ.pop("GEMINI_API_KEY", None)
        return
    if key in ("OPENROUTER_API_KEY", "OPENROUTER_MODEL"):
        default = "openrouter/free" if key == "OPENROUTER_MODEL" else ""
        val = boot or default
        setattr(config, key, val)
        if boot:
            os.environ[key] = boot
        else:
            os.environ.pop(key, None)
            if key == "OPENROUTER_MODEL":
                setattr(config, key, default)
        return
    if hasattr(config, key):
        setattr(config, key, boot)
    ev = env_var_name_for(SETTINGS[key]) if key in SETTINGS else key
    if boot:
        os.environ[ev] = boot
    else:
        os.environ.pop(ev, None)


def list_sections() -> list[str]:
    return sorted({spec.section for spec in SETTINGS.values()})


def list_specs_by_section() -> dict[str, list[SettingSpec]]:
    grouped: dict[str, list[SettingSpec]] = {}
    for spec in SETTINGS.values():
        grouped.setdefault(spec.section, []).append(spec)
    for sec in grouped:
        grouped[sec].sort(key=lambda s: s.title.lower())
    return dict(sorted(grouped.items(), key=lambda kv: kv[0].lower()))


def normalize_for_compare(key: str, raw_value: str | None) -> Any:
    """Cast+validate a raw form value to python type for stable comparisons."""
    spec = SETTINGS.get(key)
    if not spec:
        raise ValueError("Unsupported key")
    return _validate(spec, _cast_value(spec, raw_value))


def default_value(key: str) -> Any:
    spec = SETTINGS.get(key)
    if not spec:
        raise ValueError("Unsupported key")
    return spec.default_getter()

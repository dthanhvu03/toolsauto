"""
Viral material ingestion: yt-dlp download, ReupProcessor, AWAITING_STYLE job creation.
Extracted from workers/maintenance.py (TASK-20260329-04).
"""
from __future__ import annotations

import json
import logging
import os
import random
import re
import subprocess
import time
from glob import glob

from sqlalchemy import func
from sqlalchemy.orm import Session

import toolsauto.config as config
from toolsauto.constants import VIRAL_PROCESS_MAX_TRIES, AccountStatus, JobStatus, ViralStatus
from toolsauto.core.media.content_hash import sha256_file
from toolsauto.core.media.video_protector import VideoProtector
from toolsauto.core.notifier import notices
from toolsauto.core.observability.metrics_checker import today_start_ts
from toolsauto.core import feature_hooks
from toolsauto.core import shutdown
from toolsauto.core import settings as runtime_settings
from toolsauto.features.viral_intake.dedup import find_duplicate
from toolsauto.features.viral_intake.product_links import link_next
from toolsauto.features.viral_intake.service import ViralService, _clean_title_for_context
from toolsauto.features.viral_intake.source_stop import failed_after_stop, stopped_midway


logger = logging.getLogger(__name__)

YT_DLP_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

ALLOWED_VIDEO_EXTS = {".mp4", ".webm", ".mkv", ".mov"}

def _get_runtime_int(db, key: str, fallback: int) -> int:
    """Read a runtime setting from DB; fallback to config default."""
    try:
        from toolsauto.core import settings as runtime_settings
        return int(runtime_settings.get_effective(db, key))
    except Exception:
        return fallback

def _resolve_yt_dlp_binary():
    """Prefer PATH / venv Scripts / python -m yt_dlp (Windows-safe)."""
    from toolsauto.core.yt_dlp_path import yt_dlp_binary

    return yt_dlp_binary()


def _yt_dlp_argv(*args: str) -> list[str]:
    from toolsauto.core.yt_dlp_path import yt_dlp_cmd

    return yt_dlp_cmd(*args)


def _platform_args(platform: str | None) -> tuple[str, ...]:
    """
    TikTok chặn IP lạ bằng trang kiểm tra bot ("Unexpected response from webpage request").
    Giả Chrome qua được — CHỈ khi có curl_cffi (xem `impersonate_args`). 2026-09-11 chiều: quét
    kênh đã có cờ nên ra video, nhưng đường TẢI ở đây chưa có ⇒ bấm Xử lý là FAILED.
    """
    from toolsauto.core.yt_dlp_path import impersonate_args

    return impersonate_args() if (platform or "") == "tiktok" else ()


def _entry_has_video_stream(entry: dict) -> bool:
    if not isinstance(entry, dict):
        return False

    vcodec = str(entry.get("vcodec") or "").lower()
    if vcodec and vcodec != "none":
        return True

    ext = str(entry.get("ext") or "").lower()
    if ext and f".{ext}" in ALLOWED_VIDEO_EXTS and entry.get("width") and entry.get("height"):
        return True

    return False


def _metadata_has_video_stream(info_data: dict) -> bool:
    """Detect whether yt-dlp metadata contains at least one video stream."""
    if not isinstance(info_data, dict):
        return False

    for key in ("requested_downloads", "requested_formats", "formats"):
        entries = info_data.get(key) or []
        if any(_entry_has_video_stream(entry) for entry in entries):
            return True

    if _entry_has_video_stream(info_data):
        return True

    ext = str(info_data.get("ext") or "").lower()
    if (
        info_data.get("_type") in {"video", "multi_video"}
        and ext
        and f".{ext}" in ALLOWED_VIDEO_EXTS
    ):
        return True

    return False


def _extract_view_count(info_data: dict) -> int:
    if not isinstance(info_data, dict):
        return 0

    candidates = [
        info_data.get("view_count"),
        info_data.get("play_count"),
    ]

    entries = info_data.get("entries") or []
    if entries and isinstance(entries[0], dict):
        candidates.extend([
            entries[0].get("view_count"),
            entries[0].get("play_count"),
        ])

    for value in candidates:
        if value is None:
            continue
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            continue
        if parsed > 0:
            return parsed

    return 0


def _apply_material_metadata(mat, info_data: dict) -> None:
    """Fill missing material metadata from yt-dlp info."""
    if not isinstance(info_data, dict):
        return

    if mat.views == 0:
        view_count = _extract_view_count(info_data)
        if view_count > 0:
            mat.views = view_count
    title_now = (mat.title or "").strip()
    if (not title_now or title_now == "Manual reup via Telegram") and info_data.get("title"):
        mat.title = info_data.get("title")


def _put_back_on_shutdown(db, mat) -> bool:
    """Tiến trình đang dừng (PLAN-261): video đang làm dở trả về trạng thái trước đó, không tính một lần hỏng.

    pm2 gửi tín hiệu dừng cho cả ffmpeg / yt-dlp con nên bước đang chạy báo lỗi — đó không phải lỗi của video.
    """
    prior = getattr(mat, "_prior_status", None)
    if not shutdown.requested() or prior not in _CLAIMABLE or mat.status != ViralStatus.PROCESSING:
        return False
    mat.status = prior
    mat.process_tries = max(0, int(mat.process_tries or 0) - 1)
    db.commit()
    logger.info("[VIRAL] Dang dung tien trinh: tra material #%s ve %s", mat.id, prior)
    return True


def _mark_material_failed(db, mat, reason: str) -> None:
    # Nguồn đã tắt xét trước: trả video về hàng chờ lúc dừng tiến trình thì dấu dừng mất ở lượt sau.
    if failed_after_stop(db, mat, reason) or _put_back_on_shutdown(db, mat):
        return
    was_manual_reup = bool(getattr(mat, "_was_manual_reup", False)) or False
    # Prefer flag set at begin; fallback if REUP somehow still set
    if mat.status == ViralStatus.REUP:
        was_manual_reup = True
    mat.status = ViralStatus.FAILED
    mat.last_error = (reason or "Unknown error")[:255]
    db.commit()

    # Nhắn Telegram ngay nếu đây là job manual reup do user gửi
    if was_manual_reup:
        from toolsauto.core.notifier.service import NotifierService
        error_vi = reason
        if "timed out" in reason.lower() or "timeout" in reason.lower():
            error_vi = "Tải video từ CDN TikTok bị đứt giữa chừng. Gửi lại đúng link này để thử lần nữa."
        elif "no downloadable video stream" in reason.lower() or "slideshow" in reason.lower():
            error_vi = "Link này là dạng Ảnh trượt (Slideshow) hoặc Audio-only, bot chỉ hỗ trợ tải Video Mp4 tiêu chuẩn."
        elif "private" in reason.lower():
            error_vi = "Video này bị riêng tư (Private) hoặc cần follow mới xem được."

        try:
            NotifierService._broadcast(notices.video_failed(
                mat.id, str(getattr(mat, "title", None) or ""), str(mat.url or ""), error_vi,
                may_retry=error_vi == reason))
        except Exception as e:
            logger.error("Failed to notify user about reup error: %s", e)


def _clear_material_error(mat) -> None:
    mat.last_error = None


def _finish_ready_material(db, mat, media_path: str, drive_dest) -> None:
    """
    ADR-018/027/035 — không có account ⇒ material dừng ở ``READY``, Owner tải file đăng tay.

    Tách khỏi ``_process_viral_materials`` (ADR-040): đây là khối bị sửa 5 lần trong hai ngày
    (caption tự động, đường dẫn Drive, dòng thời lượng) và nằm giữa một hàm 770 dòng — chỗ đó
    không ai đọc hết được, kể cả người đang sửa nó.

    KHÔNG raise: material đã ``READY`` và file đã có; mọi thứ dưới đây là việc phụ.
    """
    from toolsauto.core.notifier.service import NotifierService
    from toolsauto.core.storage import offsite as _offsite

    if stopped_midway(db, mat):
        return
    mat.status = ViralStatus.READY
    _clear_material_error(mat)
    db.commit()
    logger.info("[VIRAL] Material #%s READY (no account, no job) — file: %s", mat.id, media_path)

    # ADR-027: viết caption TRƯỚC khi báo, để Owner nhận đúng MỘT tin có cả file lẫn caption và
    # không phải mở web. Chạy thẳng (không nền): tin nhắn phải đợi caption mới gộp được, và
    # vòng này vốn đã tải + ffmpeg hàng phút. `notify=False` để không bắn thêm tin caption rời.
    # try/except phải bọc CẢ lượt đọc ô cài đặt, không riêng lời gọi AI: đọc `runtime_settings`
    # cũng đụng DB, hỏng ở đó mà để ngoại lệ thoát ra là đánh FAILED một video đã xử lý xong.
    try:
        if runtime_settings.get_bool("viral.auto_caption_on_ready", default=True, db=db):
            try:
                ok_cap, cap_msg = ViralService.generate_caption_for_material(db, mat.id, notify=False)
                logger.info("[VIRAL] Caption tự động cho #%s: %s — %s", mat.id, ok_cap, cap_msg)
                report = getattr(mat, "schedule_report", "")
                db.refresh(mat)
                if report:
                    mat.schedule_report = report
            finally:
                from toolsauto.core.orchestrator import release_whisper_model
                release_whisper_model()
    except Exception as cap_err:
        logger.warning("[VIRAL] Caption tự động cho #%s lỗi (%s) — vẫn báo video.", mat.id, cap_err)
        # Lỗi DB làm session hỏng; rollback để vòng lặp sau còn dùng được.
        try:
            db.rollback()
        except Exception:
            pass

    # ADR-035: độ dài GỐC đo từ file gốc — chỉ biết khi nó còn trên đĩa (ADR-032 giữ 7 ngày).
    # Không biết thì truyền None, tin sẽ không đoán bừa.
    src = ViralService.find_source_path(mat.id, mat.platform)
    NotifierService.notify_material_ready(
        mat,
        media_path,
        drive_path=_offsite.relative_to_root(drive_dest),
        source_duration=ViralService.probe_duration(src) if src else None,
    )


# AI hỏng thì cả loạt video cùng hỏng: thử 1 video mỗi 30 phút, viết được thì vòng sau làm tiếp ngay.
CAPTION_RETRY_SEC = 30 * 60


def retry_failed_caption(db: Session) -> int | None:
    """Viết lại lời cho một video READY mà lượt viết trước bị lỗi. Trả mã video đã thử, None nếu chưa tới lượt."""
    from toolsauto.core.database.models import ViralMaterial

    if not runtime_settings.get_bool("viral.auto_caption_on_ready", default=True, db=db):
        return None
    waiting = db.query(ViralMaterial).filter(
        ViralMaterial.status == ViralStatus.READY,
        ViralMaterial.ai_caption_error.isnot(None),
        func.trim(func.coalesce(ViralMaterial.ai_caption, "")) == "",
    )
    last_try = waiting.with_entities(func.max(ViralMaterial.ai_caption_at)).scalar() or 0
    if time.time() - last_try < CAPTION_RETRY_SEC:
        return None
    mat = waiting.order_by(func.coalesce(ViralMaterial.ai_caption_at, 0), ViralMaterial.id).first()
    if mat is None:
        return None

    from toolsauto.core.notifier.service import NotifierService
    from toolsauto.core.orchestrator import release_whisper_model

    mat_id = mat.id
    try:
        ok, msg = ViralService.generate_caption_for_material(db, mat_id, notify=False)
    finally:
        release_whisper_model()
    logger.info("[VIRAL] Viết lại caption #%s: %s — %s", mat_id, ok, msg)
    if ok:
        NotifierService.notify_caption_ready(mat)
    else:
        # Lỗi trước khi tới AI (mất file…) không ghi giờ; không đóng dấu thì video này chặn mãi các video sau.
        mat.ai_caption_at = int(time.time())
        db.commit()
    return mat_id


_BOOST_MARKER_RE = re.compile(r"###\s*BOOST_CONTEXT:\s*(.+?)\s*###")
# Bản để XOÁ khác bản để ĐỌC đúng một chỗ: nó ăn luôn khoảng trắng hai bên, nếu không tiêu đề
# còn lại hai dấu cách dính nhau ở giữa.
_BOOST_MARKER_STRIP_RE = re.compile(r"\s*###\s*BOOST_CONTEXT:.*?###\s*")


def _caption_metadata_for(mat) -> tuple[str, str | None]:
    """
    Dựng chuỗi ``[AI_GENERATE] …`` cắm vào Job DRAFT, và bóc BOOST_CONTEXT đã persist trên
    ``mat.title`` (ADR-020 — marker do luồng Strategic ghi vào tiêu đề).

    Trả về ``(caption_metadata, boost_from_title)``. ``boost_from_title`` khác ``None`` nghĩa là
    material đã tự mang ngữ cảnh, **không** lấy thêm BOOST_CONTEXT theo từng Page nữa.
    """
    safe_title = (mat.title or "").replace('"', "'").strip()
    caption_metadata = (
        f"[AI_GENERATE] ### ORIGINAL_VIRAL_TITLE: {safe_title} ###"
        if safe_title
        else f"[AI_GENERATE] Context: Video {mat.platform} {mat.views} views."
    )

    boost_from_title = None
    if mat.title:
        m = _BOOST_MARKER_RE.search(mat.title)
        if m:
            boost_from_title = m.group(1).strip()
            # Làm sạch title trước khi đưa vào ORIGINAL_VIRAL_TITLE
            safe_title = _BOOST_MARKER_STRIP_RE.sub(" ", safe_title).strip()
            if safe_title:
                caption_metadata = f"[AI_GENERATE] ### ORIGINAL_VIRAL_TITLE: {safe_title} ###"
    if boost_from_title:
        caption_metadata += f" ### BOOST_CONTEXT: {boost_from_title} ###"
    return caption_metadata, boost_from_title


def _resolve_target_page(db, mat, target_account) -> str:
    """
    Chọn Page đích cho material KHÔNG có sẵn danh sách Page.

    Không round-robin bừa: tài khoản nhiều Page khác niche mà chia đều là đẩy video sai chỗ
    (ADR-020). Chỉ chia đều khi mọi Page cùng một niche; khác niche thì chấm điểm từ khoá,
    không khớp thì khoá về Page chính.
    """
    if mat.target_page:
        return mat.target_page

    acc_pages = target_account.target_pages_list
    if not acc_pages:
        return target_account.target_page
    if len(acc_pages) == 1:
        return acc_pages[0]

    niche_map = target_account.page_niches_map or {}
    can_round_robin = True
    if niche_map:
        first_niche = set(niche_map.get(acc_pages[0], []))
        for p in acc_pages[1:]:
            if set(niche_map.get(p, [])) != first_niche:
                can_round_robin = False
                break

    if can_round_robin:
        resolved = target_account.pick_next_target_page(db)
        logger.info("[VIRAL] Safe round-robin → page '%s' for acc '%s'", resolved, target_account.name)
        return resolved

    # Niche khác nhau ⇒ chấm điểm từ khoá thay vì chia đều.
    title_lower = (mat.title or "").lower()
    best_page = acc_pages[0]
    best_score = -1
    if title_lower and niche_map:
        for p in acc_pages:
            score = 0
            for n in niche_map.get(p, []):
                n_lower = n.lower()
                if n_lower in title_lower:
                    score += 3
                for w in n_lower.split():
                    if len(w) > 3 and w in title_lower:
                        score += 1
            if score > best_score:
                best_score = score
                best_page = p

    if best_score > 0:
        logger.info("[VIRAL] Keyword Match (score %d) → page '%s' for acc '%s'", best_score, best_page, target_account.name)
        return best_page

    logger.info("[VIRAL] No keyword match. Locked generic video to primary page '%s' for acc '%s'", acc_pages[0], target_account.name)
    return acc_pages[0]


def _page_boost_context(db, account_id: int, page_url: str) -> str | None:
    """
    BOOST_CONTEXT của MỘT Page (niche + top posts) — ADR-020 mỗi Page một niche riêng
    nên phải tính lại theo từng Page, không dùng chung.
    """
    if not account_id or not page_url:
        return None
    try:
        from toolsauto.core.strategic import PageStrategicService

        page_niches = PageStrategicService._lookup_page_niches(db, account_id, page_url)
        top_posts_summary = PageStrategicService._get_top_posts_summary(db, page_url)
        if not page_niches and not top_posts_summary:
            return None
        niches_str = ",".join(page_niches) if page_niches else "general"
        boost_ctx = f"niche={niches_str}"
        if top_posts_summary:
            boost_ctx += f", top_posts=[{top_posts_summary}]"
        return boost_ctx
    except Exception as bc_err:
        logger.warning("[VIRAL] Could not build BOOST_CONTEXT: %s", bc_err)
        return None


STALE_PROCESSING_SEC = 30 * 60
STALE_NOTE = "Tiến trình dừng giữa chừng (stale PROCESSING recovered)"
# ffmpeg còn ghi file tạm trong khoảng này = video vẫn đang được cắt.
ENCODE_ALIVE_SEC = 10 * 60
_CLAIMABLE = (ViralStatus.NEW, ViralStatus.REUP, ViralStatus.FAILED)

_NON_RETRYABLE_MARKERS = (
    "slideshow",
    "no downloadable video stream",
    "audio-only",
    "private",
    "cross-account guard",
    "media guard",
    "cannot read video dimensions",
    "ffprobe",
    "ffmpeg",
    "không còn file",
)


def _is_retryable_error(reason: str | None) -> bool:
    text = (reason or "").lower()
    if not text:
        return True
    return not any(m in text for m in _NON_RETRYABLE_MARKERS)


def _still_encoding(mat) -> bool:
    """Có file tạm của video này vừa được ghi? Video dài cắt quá 30 phút (``encode_timeout_sec`` chờ gấp 4 lần độ dài)
    mà bị coi là chết thì tiến trình thứ hai cắt đè lên cùng một file tạm (PLAN-271)."""
    cutoff = time.time() - ENCODE_ALIVE_SEC
    for path in glob(os.path.join(str(config.REUP_DIR), "*", f"viral_{mat.id}_*.tmp.*")):
        try:
            if os.path.getmtime(path) >= cutoff:
                return True
        except OSError:  # vừa đổi tên xong
            continue
    return False


def _downloaded_file(platform_dir: str, material_id: int) -> str | None:
    """File yt-dlp vừa tải về. Bỏ bản đã cắt và file tạm như ``find_source_path``: còn ``_reup`` cũ trong thư mục mà
    lấy nhầm thì cắt lại trên bản đã cắt, không có lỗi nào báo (PLAN-271). Giữ đuôi lạ để bước sau nhận ra ảnh / nhạc."""
    names = [
        f for f in os.listdir(platform_dir)
        if f.startswith(f"viral_{material_id}_") and "_reup" not in f and ".tmp." not in f
        and not f.endswith((".info.json", ".part", ".ytdl"))
    ]
    names.sort(key=lambda f: os.path.splitext(f)[1].lower() not in ALLOWED_VIDEO_EXTS)
    return os.path.join(platform_dir, names[0]) if names else None


def _recover_stale_processing(db) -> int:
    """PROCESSING quá lâu (tiến trình chết giữa chừng) → FAILED; còn lượt thử thì vòng sau tự lấy lại.

    Trước PLAN-261 trả về NEW bất kể đã thử mấy lần: một video làm tràn bộ nhớ bị thử lại mãi, và video đã xong
    đang cắt lại thì rơi vào NEW rồi bị bước dọn «NEW quá 48 giờ» xoá cả file. FAILED giữ nguyên số lần thử
    (``VIRAL_PROCESS_MAX_TRIES``) và không nằm trong diện bị dọn đó.
    """
    from toolsauto.core.database.models import ViralMaterial
    from toolsauto.core.database.models.base import now_ts

    cutoff = int(now_ts()) - STALE_PROCESSING_SEC
    rows = (
        db.query(ViralMaterial)
        .filter(
            ViralMaterial.status == ViralStatus.PROCESSING,
            ViralMaterial.updated_at < cutoff,
        )
        .all()
    )
    recovered = 0
    for mat in rows:
        if _still_encoding(mat):
            continue
        recovered += 1
        if failed_after_stop(db, mat, STALE_NOTE):
            continue
        mat.status = ViralStatus.FAILED
        mat.last_error = STALE_NOTE
    if recovered:
        db.commit()
        logger.warning("[VIRAL] Recovered %d stale PROCESSING → FAILED", recovered)
    return recovered


def _begin_processing(db, mat) -> bool:
    """Nhận video bằng một lệnh UPDATE có điều kiện rồi mới làm việc nặng. False = nơi khác đã nhận, bỏ qua.

    Danh sách video được gom từ trước (có khi vài phút), và trang web cũng xử lý video ở tiến trình riêng. Ghi
    thẳng PROCESSING như trước thì hai nơi cùng cắt một video vào cùng một file tạm.
    """
    from toolsauto.core.database.models import ViralMaterial
    from toolsauto.core.database.models.base import now_ts

    prior = mat.status
    if prior not in _CLAIMABLE:
        return False
    claimed = (
        db.query(ViralMaterial)
        .filter(ViralMaterial.id == mat.id, ViralMaterial.status == prior)
        .update(
            {
                ViralMaterial.status: ViralStatus.PROCESSING,
                ViralMaterial.process_tries: func.coalesce(ViralMaterial.process_tries, 0) + 1,
                ViralMaterial.last_error: None,
                ViralMaterial.updated_at: int(now_ts()),
            },
            synchronize_session=False,
        )
    )
    db.commit()
    db.refresh(mat)
    if not claimed:
        return False
    mat._prior_status = prior  # type: ignore[attr-defined]
    mat._was_manual_reup = prior == ViralStatus.REUP  # type: ignore[attr-defined]
    return True


def _get_download_source_account(db, mat, accounts_by_id=None, platform_fallback=None):
    """Pick an active account whose browser profile can provide source cookies."""
    from toolsauto.core.database.models import Account

    # Facebook public reels and Meta CDN downloads are 100% anonymous.
    # Never leak posting account session cookies to yt-dlp.
    if mat.platform == "facebook":
        return None

    if mat.platform not in {"instagram"}:
        return None

    preferred = None
    if mat.scraped_by_account_id:
        if accounts_by_id is not None:
            cand = accounts_by_id.get(mat.scraped_by_account_id)
            if (
                cand
                and cand.is_active
                and cand.login_status == AccountStatus.ACTIVE
                and cand.platform == mat.platform
            ):
                preferred = cand
        else:
            preferred = db.query(Account).filter(
                Account.id == mat.scraped_by_account_id,
                Account.is_active == True,
                Account.login_status == AccountStatus.ACTIVE,
                Account.platform == mat.platform,
            ).first()
    if preferred:
        return preferred

    if platform_fallback is not None:
        return platform_fallback.get(mat.platform)

    return db.query(Account).filter(
        Account.is_active == True,
        Account.login_status == AccountStatus.ACTIVE,
        Account.platform == mat.platform,
    ).first()


def _extend_yt_dlp_with_cookies(cmd: list[str], account) -> list[str]:
    if not account or getattr(account, "platform", None) == "facebook" or not getattr(account, "profile_path", None):
        return cmd
    return [
        *cmd,
        "--cookies-from-browser",
        f"chromium:{account.profile_path}",
    ]


def _facebook_session_args(platform: str | None) -> tuple[str, ...]:
    """Phiên của tài khoản chuyên quét Facebook. Không đăng nhập thì Facebook chỉ đưa bản SD rộng 360px, cắt viền xong
    dưới chuẩn TikTok; có phiên thì ra bản HD 720–1080 (PLAN-255). Chỉ đọc cookie, không mở trình duyệt."""
    if platform != "facebook":
        return ()
    from toolsauto.features.viral_intake.facebook_scraper import PROFILE_DIR

    if not any(os.path.isfile(os.path.join(PROFILE_DIR, "Default", *p)) for p in (("Cookies",), ("Network", "Cookies"))):
        return ()
    return ("--cookies-from-browser", f"chromium:{PROFILE_DIR}")


def _humanize_yt_dlp_error(platform: str, stderr: str, source_account) -> str:
    stderr = (stderr or "Unknown error").strip()
    lowered = stderr.lower()

    if platform == "instagram":
        if "unavailable for certain audiences" in lowered or "login" in lowered:
            if source_account:
                return (
                    "Instagram blocked access to this reel even with the current session. "
                    "Re-login the Instagram account or verify the reel is viewable in browser."
                )
            return (
                "Instagram reel requires a logged-in Instagram session or is age/audience restricted. "
                "Create an ACTIVE instagram account and login first."
            )
        if "private" in lowered:
            return "Instagram reel is private; only a logged-in authorized account can access it."

    if platform == "tiktok":
        # Cùng câu dịch với /nguon: bỏ id, nói vì sao, tự khai bản yt-dlp + gợi ý curl_cffi.
        from toolsauto.features.viral_intake.sources import humanize_scan_error

        return humanize_scan_error("tiktok", stderr)
    return f"yt-dlp failed: {stderr[:180]}"

def _remove_partial(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _expand_tiktok_short_url(url: str) -> str:
    """Mở vt/vm.tiktok.com thành link /video/ trước khi yt-dlp đọc. Link khác giữ nguyên."""
    from urllib.parse import urlsplit, urlunsplit

    parts = urlsplit(url or "")
    host = (parts.hostname or "").lower()
    if host not in ("vt.tiktok.com", "vm.tiktok.com"):
        return url
    import requests

    try:
        resp = requests.get(
            url,
            allow_redirects=True,
            timeout=10,
            headers={"User-Agent": YT_DLP_USER_AGENT},
            stream=True,
        )
        final = resp.url or url
        resp.close()
    except Exception as exc:
        logger.warning("[VIRAL] Could not expand TikTok short link: %s", exc)
        return url
    final_parts = urlsplit(final)
    final_host = (final_parts.hostname or "").lower()
    if not final_host.endswith("tiktok.com") or "/video/" not in (final_parts.path or ""):
        return url
    return urlunsplit((
        final_parts.scheme or "https",
        final_parts.netloc,
        final_parts.path,
        "",
        "",
    ))


def _download_tiktok_fallback(url: str, output_path: str) -> str | None:
    """None khi file đã ghi xong. Chuỗi là lý do thất bại. Ảnh trượt chứa chữ slideshow."""
    import requests
    from requests import exceptions as req_exc

    from toolsauto.config import (
        TIKWM_API_BASE,
        TIKWM_API_TIMEOUT_SEC,
        TIKWM_VIDEO_DOWNLOAD_TIMEOUT_SEC,
    )

    try:
        resp = requests.get(f"{TIKWM_API_BASE}/?url={url}", timeout=TIKWM_API_TIMEOUT_SEC)
        if resp.status_code != 200:
            return "TikWM API did not return a video URL."
        data = resp.json()
    except Exception as exc:
        logger.error("[VIRAL] TikWM fallback failed: %s", exc)
        return f"TikWM fallback failed: {exc}"

    if data.get("code") != 0 or "data" not in data:
        logger.warning("[VIRAL] TikWM API did not return a valid video URL for %s", url)
        return "TikWM API did not return a video URL."

    video_data = data["data"]
    images = video_data.get("images")
    if isinstance(images, list) and len(images) > 0:
        logger.warning("[VIRAL] TikWM confirmed this is an image slideshow, not a video.")
        return "TikWM confirmed this is an image slideshow, not a video."

    play_url = video_data.get("play") or video_data.get("wmplay")
    if not play_url:
        logger.warning("[VIRAL] TikWM API did not return a valid video URL for %s", url)
        return "TikWM API did not return a video URL."

    base_timeout = float(TIKWM_VIDEO_DOWNLOAD_TIMEOUT_SEC)
    timeouts = (base_timeout, max(base_timeout, 180.0))
    last_error = "TikWM CDN read timed out while downloading the video."
    for attempt, timeout in enumerate(timeouts, start=1):
        try:
            logger.info("[VIRAL] TikWM returned a valid video URL, downloading (attempt %s)...", attempt)
            video_resp = requests.get(play_url, stream=True, timeout=timeout)
            if video_resp.status_code != 200:
                _remove_partial(output_path)
                return f"TikWM CDN download failed: HTTP {video_resp.status_code}"
            with open(output_path, "wb") as handle:
                for chunk in video_resp.iter_content(chunk_size=8192):
                    if chunk:
                        handle.write(chunk)
            if os.path.getsize(output_path) <= 0:
                _remove_partial(output_path)
                return "TikWM CDN download failed: empty file"
            return None
        except req_exc.Timeout as exc:
            _remove_partial(output_path)
            last_error = "TikWM CDN read timed out while downloading the video."
            logger.warning("[VIRAL] TikWM CDN read timed out (attempt %s): %s", attempt, exc)
        except Exception as exc:
            _remove_partial(output_path)
            logger.error("[VIRAL] TikWM fallback failed: %s", exc)
            return f"TikWM fallback failed: {exc}"
    return last_error


def _take_tikwm(material_id: int, platform_dir: str, url: str) -> tuple[str, str]:
    """(đường file, "") khi tải xong. ("", lý do) khi thất bại."""
    path = os.path.join(platform_dir, f"viral_{material_id}_tikwm.mp4")
    reason = _download_tiktok_fallback(url, path)
    if reason is None:
        return path, ""
    return "", reason or ""


def _process_viral_materials(db: Session, only_material_id: int | None = None) -> None:
    """
    Downstream consumer cho bảng viral_materials.
    - status=ViralStatus.NEW (từ scraper): đã qua filter views >= ngưỡng (cài đặt Viral), tải + tạo DRAFT.
    - status=ViralStatus.REUP (từ lệnh /reup): manual input, luôn xử lý bất kể views.
    Tải video vào content/reup/<platform>/ để phân loại rõ ràng.
    If only_material_id is set, skip fair-queue gathering and process that row only.
    """
    from toolsauto.core.database.models import ViralMaterial, Job, Account

    if only_material_id is not None:
        mat = db.query(ViralMaterial).filter(ViralMaterial.id == only_material_id).first()
        if not mat:
            logger.warning("[VIRAL] No viral_material id=%s", only_material_id)
            return
        allowed = (ViralStatus.NEW, ViralStatus.REUP, ViralStatus.FAILED)
        if mat.status not in allowed:
            logger.info("[VIRAL] Skip material id=%s status=%s", only_material_id, mat.status)
            return
        materials = [mat]
    else:
        _recover_stale_processing(db)

        # Use a fair per-account distribution rather than a global limit
        # This prevents an account with 1M+ view videos from starving other accounts
        active_accounts = db.query(Account).filter(Account.is_active == True).all()
        active_acc_ids = [acc.id for acc in active_accounts]
        active_accounts_by_id = {acc.id: acc for acc in active_accounts}

        limit_per_acc = max(1, _get_runtime_int(db, "MAINT_VIRAL_LIMIT", config.MAINT_VIRAL_LIMIT)) // max(1, len(active_acc_ids))
        if limit_per_acc < 2:
            limit_per_acc = 2

        materials = []
        # First, always grab REUP materials (manual/boosted) since they are high priority
        reups = db.query(ViralMaterial).filter(ViralMaterial.status == ViralStatus.REUP).all()
        materials.extend(reups)

        # Retryable FAILED (tries remaining) — limited, after REUP
        failed_retry = (
            db.query(ViralMaterial)
            .filter(
                ViralMaterial.status == ViralStatus.FAILED,
                ViralMaterial.process_tries < VIRAL_PROCESS_MAX_TRIES,
            )
            .order_by(ViralMaterial.views.desc())
            .limit(max(2, limit_per_acc))
            .all()
        )
        for fm in failed_retry:
            if _is_retryable_error(fm.last_error):
                materials.append(fm)

        # Prefetch NEW theo account (A queries, không A×P) — mỗi acc cắt trần để tránh load cả bảng.
        from collections import defaultdict

        new_by_acc_page: dict = defaultdict(list)
        new_by_acc_general: dict = defaultdict(list)
        new_by_acc_all: dict = defaultdict(list)
        per_acc_fetch = max(limit_per_acc * 4, 24)
        for acc in active_accounts:
            new_mats = (
                db.query(ViralMaterial)
                .filter(
                    ViralMaterial.status == ViralStatus.NEW,
                    ViralMaterial.scraped_by_account_id == acc.id,
                )
                .order_by(ViralMaterial.views.desc())
                .limit(per_acc_fetch)
                .all()
            )
            for m in new_mats:
                new_by_acc_all[acc.id].append(m)
                if m.target_page:
                    new_by_acc_page[(acc.id, m.target_page)].append(m)
                else:
                    new_by_acc_general[acc.id].append(m)

        for acc in active_accounts:
            pages = set()
            if acc.target_pages_list:
                pages.update(acc.target_pages_list)
            if acc.target_page:
                pages.add(acc.target_page)

            if not pages:
                materials.extend(new_by_acc_all.get(acc.id, [])[:limit_per_acc])
            else:
                limit_per_page = max(1, limit_per_acc // len(pages))
                for page_url in pages:
                    materials.extend(
                        new_by_acc_page.get((acc.id, page_url), [])[:limit_per_page]
                    )
                materials.extend(new_by_acc_general.get(acc.id, [])[:limit_per_acc])

        # ADR-019: NEW không thuộc account (nguồn tự động / dán tay) — gom riêng, chạy cả khi
        # active_accounts rỗng; không account thì về READY (ADR-018).
        orphan_new = (
            db.query(ViralMaterial)
            .filter(
                ViralMaterial.status == ViralStatus.NEW,
                ViralMaterial.scraped_by_account_id.is_(None),
            )
            .order_by(ViralMaterial.views.desc())
            .limit(per_acc_fetch)
            .all()
        )
        materials.extend(orphan_new)

        # Sort the final combined list by views so the highest views across the picked batch get processed first
        materials.sort(key=lambda m: (m.status != ViralStatus.REUP, -m.views))

    if not materials:
        return

    logger.info("[VIRAL] Found %d materials to process (fair distribution).", len(materials))

    # Lấy account mặc định (fallback nếu material không chỉ định acc)
    if only_material_id is not None:
        active_accounts_by_id = {
            acc.id: acc for acc in db.query(Account).filter(Account.is_active == True).all()
        }

    default_account = next(
        (
            acc
            for acc in active_accounts_by_id.values()
            if acc.login_status == AccountStatus.ACTIVE and acc.platform == "facebook"
        ),
        None,
    )
    if not default_account:
        default_account = db.query(Account).filter(
            Account.is_active == True,
            Account.login_status == AccountStatus.ACTIVE,
            Account.platform == "facebook",
        ).first()

    platform_fallback = {}
    for acc in active_accounts_by_id.values():
        if (
            acc.login_status == AccountStatus.ACTIVE
            and acc.platform in {"instagram", "facebook"}
            and acc.platform not in platform_fallback
        ):
            platform_fallback[acc.platform] = acc

    if not default_account:
        logger.info("[VIRAL] No active Facebook account — van tai + reup, material se ve READY (ADR-018).")

    # Batch REUP daily caps by target_page (2 GROUP BY thay vì 2 count/material)
    reup_cap = _get_runtime_int(
        db,
        "publish.reup_videos_per_page_per_day",
        int(getattr(config, "REUP_VIDEOS_PER_PAGE_PER_DAY", 0) or 0),
    )
    reup_active_today: dict = {}
    reup_posted_today: dict = {}
    today_start = None
    if reup_cap > 0:
        today_start = today_start_ts()
        active_statuses = [
            JobStatus.AWAITING_STYLE,
            JobStatus.AI_PROCESSING,
            JobStatus.DRAFT,
            JobStatus.PENDING,
            JobStatus.RUNNING,
        ]
        reup_active_today = dict(
            db.query(Job.target_page, func.count(Job.id))
            .filter(
                Job.target_page.isnot(None),
                Job.status.in_(active_statuses),
                Job.created_at >= today_start,
            )
            .group_by(Job.target_page)
            .all()
        )
        reup_posted_today = dict(
            db.query(Job.target_page, func.count(Job.id))
            .filter(
                Job.target_page.isnot(None),
                Job.status == JobStatus.DONE,
                Job.finished_at >= today_start,
            )
            .group_by(Job.target_page)
            .all()
        )

    reup_base = str(config.REUP_DIR)

    for mat in materials:
        try:
            # Tạo thư mục theo platform: reup/tiktok/, reup/facebook/, reup/youtube/...
            platform_dir = os.path.join(reup_base, mat.platform or "unknown")
            os.makedirs(platform_dir, exist_ok=True)
            source_account = _get_download_source_account(
                db, mat, accounts_by_id=active_accounts_by_id, platform_fallback=platform_fallback
            )

            # If this sweep is processing REUP materials, optionally cap intake per target_page/day.
            # This prevents lag spikes by limiting how many REUP-derived jobs can enter the pipeline.
            if mat.status == ViralStatus.REUP and reup_cap > 0:
                target_account = default_account
                if mat.scraped_by_account_id:
                    specified_acc = active_accounts_by_id.get(mat.scraped_by_account_id)
                    if specified_acc:
                        target_account = specified_acc

                resolved_target = mat.target_page
                if not resolved_target and target_account and target_account.target_pages_list:
                    resolved_target = target_account.pick_next_target_page(db)

                if resolved_target:
                    used = int(reup_active_today.get(resolved_target, 0)) + int(
                        reup_posted_today.get(resolved_target, 0)
                    )
                    if used >= reup_cap:
                        logger.info(
                            "[REUP CAP] Skip material #%s (%s) for page '%s': active+posted today=%s >= cap=%s",
                            mat.id,
                            mat.url,
                            resolved_target,
                            used,
                            reup_cap,
                        )
                        continue
                    # Local bump so same sweep không vượt cap khi nhiều REUP cùng page
                    reup_active_today[resolved_target] = int(
                        reup_active_today.get(resolved_target, 0)
                    ) + 1

            if shutdown.requested():
                logger.info("[VIRAL] Co lenh dung tien trinh, de cac video con lai cho vong sau")
                break
            if not _begin_processing(db, mat):
                logger.info("[VIRAL] Material #%s da duoc noi khac nhan, bo qua", mat.id)
                continue

            download_success = False
            media_path = None
            fallback_used_successfully = False
            tikwm_reason = ""
            download_url = mat.url

            # ADR-041: phần con của một video đã chia — file gốc được NỐI CỨNG sang tên của con
            # lúc chia, nên KHÔNG tải, KHÔNG preflight (URL của con là `<url cha>#phanN`, yt-dlp
            # không biết), và bên dưới KHÔNG chống trùng với anh em (giống nhau là cố ý).
            session_args: tuple[str, ...] = ()
            is_part = bool(getattr(mat, "parent_material_id", None))
            if is_part:
                media_path = ViralService.find_source_path(mat.id, mat.platform)
                if not media_path:
                    _mark_material_failed(
                        db, mat,
                        "Không còn file gốc để cắt phần này — xử lý lại video gốc rồi chia lại.",
                    )
                    continue
                download_success = True
                logger.info("[VIRAL] Phần %s/%s của #%s — dùng file gốc: %s",
                            mat.part_index, mat.part_total, mat.parent_material_id, media_path)
            else:
                if mat.platform == "tiktok":
                    expanded = _expand_tiktok_short_url(mat.url)
                    if expanded != mat.url:
                        logger.info("[VIRAL] Opened TikTok short link for #%s", mat.id)
                        download_url = expanded
                session_args = _facebook_session_args(mat.platform)
                preflight_cmd = _extend_yt_dlp_with_cookies(
                    _yt_dlp_argv(
                        "--no-playlist",
                        "--skip-download",
                        "--dump-single-json",
                        "--no-warnings",
                        "--add-header",
                        f"User-Agent: {YT_DLP_USER_AGENT}",
                        *_platform_args(mat.platform),
                        download_url,
                    ),
                    source_account,
                )
                logger.info("[VIRAL] Preflight metadata [%s]: %s", mat.platform, download_url)
                cached_source = ViralService.find_source_path(mat.id, mat.platform)
                try:
                    preflight = subprocess.run([*preflight_cmd, *session_args], capture_output=True, text=True, timeout=60)
                    if session_args and preflight.returncode != 0:
                        logger.warning("[VIRAL] Phiên Facebook không tải được #%s, thử lại không đăng nhập (bản SD).", mat.id)
                        session_args = ()
                        preflight = subprocess.run(preflight_cmd, capture_output=True, text=True, timeout=60)
                except (subprocess.TimeoutExpired, OSError) as exc:
                    if not cached_source:
                        raise
                    preflight = subprocess.CompletedProcess(preflight_cmd, 1, "", str(exc))

                if preflight.returncode != 0:
                    # Nếu preflight yt-dlp thất bại hoàn toàn (vd: HTTP Error 403 của TikTok)
                    if cached_source:
                        media_path, download_success = cached_source, True
                        logger.warning("[VIRAL] Preflight failed; using cached source #%s: %s", mat.id, media_path)
                    elif mat.platform == "tiktok":
                        logger.warning("[VIRAL] yt-dlp preflight failed for TikTok. Attempting TikWM fallback...")
                        media_path, tikwm_reason = _take_tikwm(mat.id, platform_dir, download_url)
                        if media_path:
                            download_success = True
                            fallback_used_successfully = True
                            logger.info("[VIRAL] Downloaded (tikwm fallback after preflight fail): %s", media_path)
                        
                    if not download_success:
                        reason = tikwm_reason or _humanize_yt_dlp_error(mat.platform or "", preflight.stderr or "", source_account)
                        logger.error("[VIRAL] %s", reason)
                        _mark_material_failed(db, mat, reason)
                        continue
                else:
                    try:
                        preflight_info = json.loads(preflight.stdout)
                    except json.JSONDecodeError as exc:
                        reason = f"Invalid yt-dlp metadata: {exc}"
                        logger.error("[VIRAL] %s", reason)
                        if not cached_source:
                            _mark_material_failed(db, mat, reason)
                            continue
                        preflight_info = {}

                    _apply_material_metadata(mat, preflight_info)
                    if mat.platform == "instagram" and mat.views == 0:
                        logger.warning(
                            "[VIRAL] Instagram metadata has no usable view_count/play_count for %s",
                            mat.url,
                        )
                
                    if not _metadata_has_video_stream(preflight_info):
                        # preflight thành công nhưng báo là slideshow/audio-only
                        if cached_source:
                            media_path, download_success = cached_source, True
                            logger.warning("[VIRAL] Metadata has no video stream; using cached source #%s: %s", mat.id, media_path)
                        elif mat.platform == "tiktok":
                            logger.warning("[VIRAL] yt-dlp missed video stream for TikTok. Attempting TikWM fallback...")
                            media_path, tikwm_reason = _take_tikwm(mat.id, platform_dir, download_url)
                            if media_path:
                                download_success = True
                                fallback_used_successfully = True
                                logger.info("[VIRAL] Downloaded (tikwm fallback after missing stream): %s", media_path)
                    
                        if not download_success:
                            reason = tikwm_reason or "Source has no downloadable video stream; likely TikTok slideshow or audio-only."
                            logger.error("[VIRAL] %s url=%s", reason, mat.url)
                            _mark_material_failed(db, mat, reason)
                            continue

            # ADR-032: file gốc còn trên đĩa ⇒ bỏ lượt tải nặng (cả trăm MB) khi Owner chỉ
            # đổi mốc cắt. Preflight ở trên VẪN chạy (~2 giây) để làm mới views/tiêu đề —
            # bỏ nó tiết kiệm 2 giây mà mất dữ liệu mới, không đáng.
            if not download_success and not fallback_used_successfully:
                _cached = ViralService.find_source_path(mat.id, mat.platform)
                if _cached:
                    download_success = True
                    media_path = _cached
                    logger.info("[VIRAL] Dùng lại file gốc có sẵn #%s: %s", mat.id, _cached)

            if not download_success and not fallback_used_successfully:
                # Tải video bằng yt-dlp vào thư mục platform riêng
                output_template = os.path.join(platform_dir, f"viral_{mat.id}_%(id)s.%(ext)s")
                cmd = _extend_yt_dlp_with_cookies(
                    _yt_dlp_argv(
                        "--no-playlist",
                        "--max-filesize",
                        "100M",
                        "--write-info-json",
                        "--add-header",
                        f"User-Agent: {YT_DLP_USER_AGENT}",
                        *_platform_args(mat.platform),
                        "-o",
                        output_template,
                        download_url,
                    ),
                    source_account,
                )
                logger.info("[VIRAL] Downloading [%s]: %s", mat.platform, download_url)
                result = subprocess.run([*cmd, *session_args], capture_output=True, text=True, timeout=120)

                if result.returncode != 0:
                    reason = _humanize_yt_dlp_error(mat.platform or "", result.stderr or "", source_account)
                    logger.error("[VIRAL] %s", reason)
                    _mark_material_failed(db, mat, reason)
                    continue
                    
                # --- Extract Metadata from .info.json ---
                import glob
                info_files = glob.glob(os.path.join(platform_dir, f"viral_{mat.id}_*.info.json"))
                if info_files:
                    try:
                        with open(info_files[0], 'r', encoding='utf-8') as f:
                            info_data = json.load(f)
                        _apply_material_metadata(mat, info_data)
                            
                        # Clean up json file
                        os.remove(info_files[0])
                        db.commit()
                    except Exception as e:
                        logger.warning("[VIRAL] Could not read info json for %s: %s", mat.url, e)

                # Tìm file vừa tải
                media_path = _downloaded_file(platform_dir, mat.id)
                if not media_path:
                    reason = "yt-dlp reported success but no media file was found."
                    logger.error("[VIRAL] %s url=%s", reason, mat.url)
                    _mark_material_failed(db, mat, reason)
                    continue

                logger.info("[VIRAL] Downloaded: %s", media_path)

            # --- Check if downloaded file is actually a video ---
            _, ext = os.path.splitext(media_path)
            if ext.lower() not in ALLOWED_VIDEO_EXTS:
                logger.warning("[VIRAL] Downloaded media is not a video file (%s). Path: %s", ext.lower(), media_path)
                try:
                    os.remove(media_path)
                except OSError:
                    pass
                
                # Try TikWM fallback for TikTok if it hasn't been used yet
                if mat.platform == "tiktok" and not fallback_used_successfully:
                    logger.warning("[VIRAL] Attempting TikWM fallback because yt-dlp downloaded a non-video file...")
                    media_path, tikwm_reason = _take_tikwm(mat.id, platform_dir, download_url)
                    if media_path:
                        fallback_used_successfully = True
                        logger.info("[VIRAL] Downloaded (tikwm fallback after non-video dl): %s", media_path)

                if not fallback_used_successfully:
                    reason = tikwm_reason or f"Downloaded media is not a video file ({ext.lower() or 'unknown'}); likely slideshow/audio-only."
                    logger.error("[VIRAL] %s path=%s", reason, media_path)
                    _mark_material_failed(db, mat, reason)
                    continue

            # === ADR-024: chan video trung noi dung TRUOC khi ton ffmpeg ===
            mat.content_hash = sha256_file(media_path)
            try:
                frames = VideoProtector.extract_phash(media_path)
                if frames:
                    mat.phash = json.dumps(frames, ensure_ascii=False)
            except Exception as ph_err:  # pHash hong chi mat kha nang bat ca ma hoa lai
                logger.warning("[VIRAL] extract_phash failed #%s: %s", mat.id, ph_err)
            # ADR-041: phần con giống cha và giống anh em là CỐ Ý — không chống trùng. Vẫn ghi
            # hash ở trên để lượt quét sau bắt được một bản copy lạ của cùng nội dung.
            dup = None if is_part else find_duplicate(
                db,
                content_hash=mat.content_hash,
                phash_map=mat.phash_map,
                exclude_id=mat.id,
                max_distance=_get_runtime_int(db, "viral.phash_max_distance", 8),
            )
            if dup:
                _, reason = dup
                mat.status = ViralStatus.DUPLICATE
                mat.last_error = reason[:255]
                try:
                    os.remove(media_path)
                except OSError:
                    pass
                db.commit()
                logger.info("[VIRAL] Material #%s DUPLICATE — %s (bo qua reup)", mat.id, reason)
                continue

            # ADR-061: kênh đích đã chuyển sang Studio thì Studio edit (file chuyển sang hộp thư Studio).
            # Phần con (ADR-041) vẫn đi đường cũ: Studio chưa có chia phần.
            if not is_part and feature_hooks.call_optional(
                "studio.take_reup", db,
                channel_ids=mat.target_pages_list, path=media_path, url=mat.url,
                title=_clean_title_for_context(mat.title), material_id=mat.id, default=False,
            ):
                mat.status = ViralStatus.STUDIO
                mat.last_error = None
                db.commit()
                logger.info("[VIRAL] Material #%s chuyển sang Studio", mat.id)
                continue

            # Chọn account sớm để resolve anti-dupe preset theo page/niche
            target_account = default_account
            if mat.scraped_by_account_id:
                specified_acc = active_accounts_by_id.get(mat.scraped_by_account_id)
                if specified_acc:
                    target_account = specified_acc

            # === Post-processing: watermark removal + anti-duplicate ===
            from toolsauto.features.viral_intake.reup_config import resolve_preset
            from toolsauto.features.viral_intake.reup_processor import ReupProcessor
            from toolsauto.features.viral_intake.reup_variants import record_reup_variant

            preset_page = mat.target_page
            preset_niches: list[str] = []
            if preset_page and target_account:
                try:
                    from toolsauto.core.strategic import PageStrategicService
                    preset_niches = PageStrategicService._lookup_page_niches(
                        db, target_account.id, preset_page,
                    ) or []
                except Exception:
                    preset_niches = []
            reup_preset = resolve_preset(
                page_url=preset_page,
                niches=preset_niches,
                material_id=mat.id,
            )
            reup_result = ReupProcessor.process(
                input_path=media_path,
                platform=mat.platform or "unknown",
                preset=reup_preset,
                page_url=preset_page,
                niches=preset_niches,
                account_id=target_account.id if target_account else None,
                # ADR-031: mốc Owner chọn trong video GỐC. 0/None ⇒ cắt từ đầu như trước.
                clip_start=float(getattr(mat, "clip_start_sec", None) or 0),
                clip_length=float(getattr(mat, "clip_length_sec", None) or 0),
                # BẮT BUỘC: `process` có chốt `skip_existing` — thấy `_reup.mp4` cũ là trả lại
                # ngay và báo THÀNH CÔNG. Xử lý lại để đổi mốc cắt thì file cũ luôn còn đó, nên
                # thiếu `force` là tính năng chọn đoạn bị vô hiệu HOÀN TOÀN mà không ai biết.
                # `reprocess_reup` vốn đã truyền `force=True`; đường chính thì quên.
                # Lúc này status đã là PROCESSING, nên phải xét trạng thái TRƯỚC khi nhận video.
                force=bool(
                    getattr(mat, "_prior_status", None) in (ViralStatus.REUP, ViralStatus.FAILED)
                    or getattr(mat, "clip_start_sec", None)
                    or getattr(mat, "clip_length_sec", None)
                ),
            )
            if reup_result.success and reup_result.output_path:
                logger.info(
                    "[VIRAL] Post-processed preset=%s: %s",
                    reup_preset,
                    reup_result.output_path,
                )
                try:
                    record_reup_variant(
                        material_id=mat.id,
                        preset=reup_preset,
                        platform=mat.platform,
                        target_page=preset_page,
                        metrics=reup_result.metrics,
                        source="ingest",
                    )
                except Exception as rec_err:
                    logger.warning("[VIRAL] record_reup_variant failed: %s", rec_err)
                # ADR-032: trích 12 khung từ bản GỐC — phải làm TRƯỚC khi có thể xoá nó.
                # Đây là thứ cho Owner chọn mốc mà không phải xem hết video 9 phút.
                try:
                    ViralService.ensure_source_frames(mat.id, media_path)
                except Exception as fr_err:
                    logger.debug("[VIRAL] trích khung #%s bỏ qua: %s", mat.id, fr_err)

                # Giữ hay xoá bản gốc: giữ thì đổi mốc cắt là cắt lại NGAY, không tải lại.
                # Đọc cài đặt hỏng ⇒ coi như 0 (xoá) để không bao giờ phình đĩa ngoài ý muốn.
                try:
                    _keep_days = int(runtime_settings.get_int("viral.keep_source_days", 7, db=db))
                except Exception:
                    _keep_days = 0
                if _keep_days <= 0:
                    try:
                        os.remove(media_path)
                    except OSError:
                        pass
                else:
                    logger.info("[VIRAL] Giữ file gốc #%s thêm %d ngày: %s", mat.id, _keep_days, media_path)
                media_path = reup_result.output_path
                try:
                    from toolsauto.features.viral_intake.service import ViralService as _VS

                    _VS.ensure_reup_thumbnail(
                        mat.id, mat.platform, video_path=media_path
                    )
                except Exception as thumb_err:
                    logger.debug("[VIRAL] reup thumb skip #%s: %s", mat.id, thumb_err)
            else:
                reason = f"Reup anti-dupe failed: {reup_result.error or 'unknown'}"
                logger.error("[VIRAL] %s — không dùng file gốc (VIP hard-fail).", reason)
                # Phần con không tải lại được: xoá file gốc của nó thì lần thử sau chắc chắn hỏng (PLAN-271).
                keep_source = is_part and (shutdown.requested() or (
                    _is_retryable_error(reason) and int(mat.process_tries or 0) < VIRAL_PROCESS_MAX_TRIES
                ))
                if not keep_source:
                    try:
                        os.remove(media_path)
                    except OSError:
                        pass
                _mark_material_failed(db, mat, reason)
                continue

            # ADR-023: chep ban _reup sang Drive khi Owner bat "Chep video da xu ly".
            # Dat o day de CA hai nhanh (READY dang tay va nhanh tao job) deu duoc chep.
            # Loi Drive chi ghi log, khong duoc lam hong viec xu ly video (ADR-012).
            from toolsauto.core.storage import offsite as _offsite

            # ADR-030: đặt tên bản chép theo tiêu đề + xếp thư mục theo tháng. Tiêu đề phải
            # bóc marker Ở ĐÂY: `offsite` nằm ở app/core nên không được biết `[AI_GENERATE]`
            # hay `### … ###` là gì (import-linter chặn core -> features).
            _drive_dest = _offsite.copy_video_if_enabled(
                media_path,
                material_id=mat.id,
                title=_clean_title_for_context(mat.title),
            )

            # ADR-018: khong co account -> khong tao Job; Owner tai file _reup dang tay.
            if target_account is None:
                # `continue` phải ở LẠI đây: hàm tách ra không điều khiển được vòng lặp này.
                _finish_ready_material(db, mat, media_path, _drive_dest)
                continue

            # Tạo Job DRAFT với AI_GENERATE và cắm cờ ORIGINAL_VIRAL_TITLE để truyền context.
            # BOOST_CONTEXT theo từng Page tính ở vòng lặp dưới (mỗi Page một niche — ADR-020).
            caption_metadata, boost_from_title = _caption_metadata_for(mat)

            # ADR-020: material có danh sách Page ⇒ nhân bản mỗi Page một Job (cùng media,
            # cùng content_hash, khác target_page). Rỗng ⇒ một Job vào Page tự chọn.
            pages = mat.target_pages_list
            if pages:
                job_pages = pages
                # Nới guard đúng một nấc: job của CHÍNH material này không tự chặn nhau
                sibling_id = mat.id
            else:
                job_pages = [_resolve_target_page(db, mat, target_account)]
                sibling_id = None

            from toolsauto.core.media.content_hash import assert_media_not_blocked  # sha256_file: import dau file

            media_hash = sha256_file(media_path)
            created_jobs = []
            blocked_reasons: list[str] = []

            # Caption của từng Page dựng TRƯỚC vòng lặp: mốc giờ nền phải tính một lần cho
            # cả material, nếu không mỗi Page tự bốc một mốc rồi cộng giãn cách thì thứ tự
            # đảo lộn và hai Page có thể trùng đúng một giây — hỏng đúng thứ giãn cách sinh
            # ra để tránh (ADR-020).
            page_captions = []
            for page in job_pages:
                caption_for_page = caption_metadata
                if pages and not boost_from_title:
                    page_boost = _page_boost_context(db, target_account.id, page)
                    if page_boost:
                        caption_for_page += f" ### BOOST_CONTEXT: {page_boost} ###"
                page_captions.append(caption_for_page)

            # Accelerated Freshness Pipeline (2026 Algo Upgrade)
            # Nếu là Auto-Boost (có BOOST_CONTEXT) -> Đăng gần như ngay lập tức để bắt sóng
            # Chú ý: Cần cộng thêm jitter (1-5 phút) để tránh bị Meta đánh cờ 'Spam/Bot' vì đăng quá chính xác.
            if any("BOOST_CONTEXT" in c for c in page_captions):
                jitter = random.randint(60, 300)
                base_schedule = int(time.time()) + jitter
                logger.info(f"[VIRAL] Using Accelerated Freshness scheduling for BOOST job (+{jitter}s)")
            else:
                base_schedule = int(time.time()) + random.randint(300, 3600)

            page_offset = 0
            for idx, page in enumerate(job_pages):
                caption_for_page = page_captions[idx]
                if idx:
                    # ADR-020: giãn giờ giữa các Page — cùng nội dung đăng cùng một phút dễ bị
                    # đánh spam. Cộng DỒN chứ không nhân idx: nhân idx thì Page 2 bốc 5400 vẫn
                    # có thể muộn hơn Page 3 bốc 1800×2, tức lại mất thứ tự.
                    page_offset += random.randint(1800, 5400)
                calc_schedule = base_schedule + page_offset

                try:
                    assert_media_not_blocked(
                        db,
                        platform="facebook",
                        content_hash=media_hash,
                        viral_material_id=mat.id,
                        sibling_material_id=sibling_id,
                    )
                except ValueError as guard_err:
                    reason = str(guard_err)
                    # Chỉ bỏ Page này, các Page còn lại vẫn tạo được job
                    logger.warning("[VIRAL] Skip material #%s page '%s': %s", mat.id, page, reason)
                    blocked_reasons.append(reason)
                    continue

                new_job = Job(
                    platform="facebook",
                    account_id=target_account.id,
                    media_path=media_path,
                    caption=caption_for_page,
                    status=JobStatus.AWAITING_STYLE,
                    schedule_ts=calc_schedule,
                    target_page=page,
                    content_hash=media_hash,
                    viral_material_id=mat.id,
                )
                db.add(new_job)
                created_jobs.append(new_job)

            if not created_jobs:
                reason = "; ".join(blocked_reasons) or "Không tạo được Job nào cho material này."
                _mark_material_failed(db, mat, reason[:200])
                continue

            mat.status = ViralStatus.DRAFTED
            _clear_material_error(mat)
            db.commit()

            logger.info("[VIRAL] Created %d AWAITING_STYLE Job(s) %s from %s material #%s → acc '%s'",
                        len(created_jobs), [j.id for j in created_jobs], mat.platform, mat.id, target_account.name)

            from toolsauto.core.notifier.service import NotifierService
            for job in created_jobs:
                NotifierService.notify_style_selection(job)

        except subprocess.TimeoutExpired:
            reason = "yt-dlp timed out while fetching media."
            logger.error("[VIRAL] %s url=%s", reason, mat.url)
            _mark_material_failed(db, mat, reason)
        except Exception as e:
            reason = f"Processing error: {str(e).strip()[:200]}"
            logger.error("[VIRAL] Error processing material #%s: %s", mat.id, e)
            _mark_material_failed(db, mat, reason)


class ViralProcessorService:
    """Viral materials ingestion: delegates to module-level pipeline (yt-dlp + jobs)."""

    def process_all(self, db: Session) -> None:
        _process_viral_materials(db)
        retry_failed_caption(db)
        link_next(db)

    def download_and_queue(self, db: Session, material_id: int) -> bool:
        from toolsauto.core.database.models import ViralMaterial

        mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
        if not mat:
            logger.warning("[VIRAL] download_and_queue: unknown material id=%s", material_id)
            return False
        if mat.status not in (ViralStatus.NEW, ViralStatus.REUP, ViralStatus.FAILED):
            logger.info("[VIRAL] download_and_queue: skip id=%s status=%s", material_id, mat.status)
            return False
        _process_viral_materials(db, only_material_id=material_id)
        return True

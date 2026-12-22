"""Chặn bot gửi lặp lệnh mà Buffer từ chối (PLAN-229).

Lệnh bị từ chối vẫn trừ lượt gọi: tối 11/12 gửi 741 lệnh hỏng làm key YouTube bị khoá tới 05/01. Đếm từ bảng Job nên
restart không mất mốc. Chỉ chặn luồng tự xếp; chủ bot bấm hẹn tay vẫn gửi được.
"""
from __future__ import annotations

import logging
import os
from datetime import datetime
from functools import lru_cache

from sqlalchemy import func, or_

from app.constants import JobStatus
from app.core.database.models import Job
from app.core.database.models.base import now_ts
from app.features.buffer.client import BufferClient
from app.features.buffer.when import ICT, format_ict
from app.features.viral_intake.reup_processor import ReupProcessor
from app.features.viral_intake.service import ViralService

logger = logging.getLogger(__name__)

# Bắt đầu tính từ 17/12 07:00 VN: các đợt lặp trước đó là lỗi hệ thống cũ, không tính vào video hay trang.
GUARD_SINCE = 1797465600
VIDEO_REST_SEC = 24 * 3600
VIDEO_MAX_REJECTS = 3
CHANNEL_STREAK = 3
CHANNEL_REST_SEC = 3600
CHANNEL_REST_MAX_SEC = 6 * 3600
DAILY_CAP = 30
# Điều kiện của TikTok, theo lời từ chối thật của Buffer (PLAN-254: 780 lệnh hỏng ở trnvp89 vì hai lỗi này).
TIKTOK_MIN_WIDTH = 360
TIKTOK_MIN_FPS = 23

# Không phải lỗi của video: ngày đã đủ bài.
_DAY_FULL = "%maximum number of posts%in a day%"
# Lỗi hệ thống / mạng: video được nghỉ nhưng không bị bỏ hẳn.
_SYSTEM = ("%could not be read%", "%Khong goi duoc Buffer%", "%Buffer HTTP%", "%khong phai JSON%", "%GraphQL error%")


def _rejected():
    """Lệnh tạo bài bị từ chối. 429 đã có cooldown của key; bài hỏng lúc đăng có external_post_id nên không lọt vào."""
    return (
        (Job.platform == "buffer")
        & (Job.status == JobStatus.FAILED)
        & Job.external_post_id.is_(None)
        & Job.last_error.isnot(None)
        & Job.last_error.notlike("%HTTP 429%")
        & Job.last_error.notlike("Kẹt RUNNING%")
        & (Job.created_at >= GUARD_SINCE)
    )


def _video_rejects(db, material_id: int, channel_id: str):
    return db.query(Job).filter(
        _rejected(), Job.viral_material_id == material_id, Job.target_page == channel_id, Job.last_error.notlike(_DAY_FULL)
    )


def _gave_up(db, material_id: int, channel_id: str) -> bool:
    own_fault = _video_rejects(db, material_id, channel_id).filter(~or_(*(Job.last_error.like(p) for p in _SYSTEM)))
    return own_fault.count() >= VIDEO_MAX_REJECTS


def video_block(db, material_id: int, channel_id: str) -> str | None:
    if _gave_up(db, material_id, channel_id):
        return f"Video bị Buffer từ chối {VIDEO_MAX_REJECTS} lần, bot không tự gửi nữa."
    last = _video_rejects(db, material_id, channel_id).with_entities(func.max(Job.created_at)).scalar()
    if last and now_ts() < last + VIDEO_REST_SEC:
        return f"Video vừa bị Buffer từ chối, thử lại sau {format_ict(last + VIDEO_REST_SEC)}."
    return None


@lru_cache(maxsize=512)
def _probe(path: str, _mtime: float) -> tuple[int, float]:
    info = ReupProcessor._get_video_info(path)
    return int(info.get("width") or 0), float(info.get("fps") or 0)


def misfit(db, mat, channel_id: str) -> str | None:
    """Video không đạt chuẩn TikTok: lý do, để khỏi gửi đi cho Buffer từ chối và trừ lượt. Báo chủ bot một lần mỗi video.
    Không đo được thì cho qua, Buffer tự quyết."""
    if BufferClient.infer_channel_service(channel_id) != "tiktok":
        return None
    path = ViralService.find_reup_path(int(mat.id))
    try:
        width, fps = _probe(path, os.path.getmtime(path)) if path else (0, 0.0)
    except OSError:
        return None
    if 0 < width < TIKTOK_MIN_WIDTH:
        reason = f"Video rộng {width}px, TikTok cần ít nhất {TIKTOK_MIN_WIDTH}px. Bot không gửi."
    elif 0 < fps < TIKTOK_MIN_FPS:
        reason = f"Video {fps:.0f} hình/giây, TikTok cần ít nhất {TIKTOK_MIN_FPS}. Bot không gửi."
    else:
        return None
    if mat.last_error != reason:
        mat.last_error = reason
        db.commit()
        logger.info("[Buffer] video #%s: %s", mat.id, reason)
        _tell(f"⚠️ [Buffer] Video #{mat.id}: {reason}")
    return reason


def full_days(db, channel_id: str) -> set:
    """Những ngày Buffer vừa báo đã đủ bài: lần sau thử thẳng ngày khác, không gửi lại vào ngày cũ."""
    rows = db.query(Job.schedule_ts).filter(
        _rejected(), Job.target_page == channel_id, Job.last_error.like(_DAY_FULL), Job.created_at >= now_ts() - VIDEO_REST_SEC
    )
    return {datetime.fromtimestamp(int(ts), ICT).date() for (ts,) in rows if ts}


def last_rejected_id(db, channel_id: str) -> int:
    return db.query(func.max(Job.id)).filter(_rejected(), Job.target_page == channel_id).scalar() or 0


def _streak(db, channel_id: str) -> tuple[int, int, str]:
    """(số lệnh bị từ chối liên tiếp kể từ lệnh được nhận gần nhất, giờ lệnh cuối, lý do cuối)."""
    last_ok = (
        db.query(func.max(Job.id))
        .filter(Job.platform == "buffer", Job.target_page == channel_id, Job.external_post_id.isnot(None))
        .scalar()
    )
    rows = db.query(Job).filter(_rejected(), Job.target_page == channel_id, Job.id > (last_ok or 0))
    last = rows.order_by(Job.id.desc()).first()
    return (rows.count(), int(last.created_at or 0), last.last_error) if last else (0, 0, "")


def channel_block(db, channel_id: str) -> str | None:
    """Trang bị từ chối liên tiếp: nghỉ 1 giờ, vẫn hỏng thì 2, 4, tối đa 6 giờ. Hết giờ nghỉ chỉ thử một lệnh."""
    count, last, reason = _streak(db, channel_id)
    if count < CHANNEL_STREAK:
        return None
    until = last + min(CHANNEL_REST_SEC * 2 ** min(count - CHANNEL_STREAK, 10), CHANNEL_REST_MAX_SEC)
    if now_ts() >= until:
        return None
    return f"Tạm ngừng xếp bài tới {format_ict(until)}: Buffer từ chối {count} lệnh liên tiếp. Lỗi gần nhất: {reason}"


def _key_channels(channel_id: str) -> list[str]:
    """Các trang dùng chung key với trang này."""
    from app.features.buffer.channel_sync import scanned_channels

    rows = scanned_channels()
    slot = next((row["slot"] for row in rows if row["id"] == channel_id), None)
    return [row["id"] for row in rows if row["slot"] == slot] if slot is not None else [channel_id]


def cap_block(db, channel_id: str) -> str | None:
    """Trần số lệnh tạo bài mỗi key mỗi ngày (giờ Việt Nam)."""
    midnight = datetime.fromtimestamp(now_ts(), ICT).replace(hour=0, minute=0, second=0, microsecond=0)
    sent = (
        db.query(Job)
        .filter(
            Job.platform == "buffer",
            Job.target_page.in_(_key_channels(channel_id)),
            Job.created_at >= int(midnight.timestamp()),
        )
        .count()
    )
    return f"Tạm ngừng xếp bài: key này đã gửi {sent} lệnh hôm nay (trần {DAILY_CAP}), mai chạy tiếp." if sent >= DAILY_CAP else None


def block_reason(db, channel_id: str) -> str | None:
    return channel_block(db, channel_id) or cap_block(db, channel_id)


def notify_rejected(db, material_id: int, channel_id: str, name: str) -> None:
    """Gọi ngay sau một lệnh bị từ chối: báo đúng lúc trang bắt đầu nghỉ hoặc video bị bỏ, không nhắc lại."""
    import html

    messages = []
    count, _last, reason = _streak(db, channel_id)
    if count == CHANNEL_STREAK:
        messages.append(
            f"⏸ <b>[Buffer] Trang {html.escape(name)} tạm ngừng xếp bài</b>\n"
            f"{html.escape(channel_block(db, channel_id) or '')}\n"
            "👉 Anh mở Buffer xem trang này còn kết nối không. "
            "Hết giờ nghỉ bot tự thử lại một bài."
        )
    if _gave_up(db, material_id, channel_id) and _video_rejects(db, material_id, channel_id).count() == VIDEO_MAX_REJECTS:
        messages.append(
            f"⚠️ <b>[Buffer] Video #{material_id} không lên được trang {html.escape(name)}</b>\n"
            f"{_video_title(db, material_id)}"
            f"Buffer từ chối {VIDEO_MAX_REJECTS} lần nên bot không tự gửi video này lên trang đó nữa.\n"
            f"Lý do Buffer báo: {html.escape(reason)}\n"
            "👉 Đăng tay video này, hoặc xếp nó sang trang khác."
        )
    for message in messages:
        _tell(message)


def _video_title(db, material_id: int) -> str:
    """Dòng tiêu đề video để anh nhận ra bài nào; không đọc được thì bỏ qua."""
    import html

    from app.core.database.models import ViralMaterial

    try:
        mat = db.get(ViralMaterial, material_id)
    except Exception:
        return ""
    title = " ".join(str(getattr(mat, "ai_caption", None) or getattr(mat, "title", None) or "").split())
    if "###" in title:
        title = title.split("###", 1)[0].strip()
    return f"📝 <i>{html.escape(title[:100])}</i>\n" if title else ""


def _tell(message: str) -> None:
    from app.core.notifier.service import NotifierService

    try:
        NotifierService._broadcast(message)
    except Exception as exc:
        logger.warning("[Buffer] khong gui duoc tin bao: %s", exc)

"""Khi Buffer báo bài đã gửi, đánh dấu video đã đăng như nút Telegram.

Không tạo trạng thái mới. Bài còn lịch hoặc lỗi thì để yên. Một video nhiều kênh:
kênh đầu đã gửi là đủ để dời file, vì file trong thư mục đã đăng vẫn được tìm thấy.
"""
from __future__ import annotations

import html
import logging
import time
from datetime import datetime, timedelta, timezone

from app.constants import JobStatus, ViralStatus
from app.core.database.models import Job, ViralMaterial
from app.features.buffer.client import BufferError, sent_detail
from app.features.buffer.queue_job import PUBLISH_ERROR_PREFIX, channel_failing, channel_name

logger = logging.getLogger(__name__)

INTERVAL_SEC = 60 * 60  # 250 request/ngày mỗi key: hỏi trạng thái 24 lần/ngày là đủ
_STATUS_BATCH = 25
_FRESH_SEC = 24 * 60 * 60  # bài mới tới giờ: hỏi mỗi vòng; cũ hơn mà chưa rõ kết quả: mỗi ngày hỏi lại một lần
_MAX_MESSAGES = 3
_VN = timezone(timedelta(hours=7))
_CAPTION_CHARS = 90
_last_sync_ts = 0.0
_status_offset = 0
_answered_at: dict[str, float] = {}


def ready_post_ids(db) -> dict[int, list[str]]:
    """Video đang READY và có mã bài Buffer thật."""
    rows = (
        db.query(Job.viral_material_id, Job.external_post_id)
        .join(ViralMaterial, ViralMaterial.id == Job.viral_material_id)
        .filter(
            Job.platform == "buffer",
            Job.status == JobStatus.DONE,
            Job.viral_material_id.isnot(None),
            Job.external_post_id.isnot(None),
            Job.external_post_id != "",
            Job.external_post_id != "safe_mode_dry_run",
            ViralMaterial.status == ViralStatus.READY,
        )
        .all()
    )
    grouped: dict[int, list[str]] = {}
    for material_id, post_id in rows:
        pid = str(post_id or "").strip()
        if not pid:
            continue
        grouped.setdefault(int(material_id), []).append(pid)
    return grouped


def apply_sent(db, grouped: dict[int, list[str]], status_of, marker) -> list[tuple[int, str]]:
    """Trả các video vừa đánh dấu, kèm câu của nút Đã đăng."""
    done: list[tuple[int, str]] = []
    for material_id, post_ids in grouped.items():
        sent = False
        for post_id in post_ids:
            try:
                status = str(status_of(post_id) or "").strip().lower()
            except Exception as exc:
                logger.warning("[Buffer][material_%s] không đọc được bài %s: %s", material_id, post_id, exc)
                continue
            if status == "sent":
                sent = True
                break
        if not sent:
            continue
        ok, msg = marker(db, material_id)
        if ok:
            logger.info("[Buffer][material_%s] tu danh dau da dang", material_id)
            done.append((material_id, msg))
    return done


def _when(sent_at: str, schedule_ts) -> str:
    """Giờ Việt Nam lúc bài lên trang: lấy giờ Buffer gửi, không có thì giờ hẹn."""
    moment = None
    try:
        moment = datetime.fromisoformat(sent_at.replace("Z", "+00:00")) if sent_at else None
    except ValueError:
        moment = None
    if moment is None and schedule_ts:
        moment = datetime.fromtimestamp(int(schedule_ts), timezone.utc)
    if moment is None:
        return ""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(_VN).strftime("%H:%M %d/%m")


def _sent_pages(db, material_id: int, status_of) -> list[tuple[str, str, str]]:
    """[(tên trang, giờ đăng, link bài)] của các kênh Buffer đã gửi video này. Chỉ đọc kết quả vừa hỏi, không gọi mạng."""
    jobs = (
        db.query(Job.external_post_id, Job.target_page, Job.schedule_ts)
        .filter(Job.platform == "buffer", Job.viral_material_id == material_id, Job.status == JobStatus.DONE)
        .order_by(Job.schedule_ts, Job.id)
        .all()
    )
    pages = []
    for post_id, page, schedule_ts in jobs:
        try:
            sent = str(status_of(post_id) or "").strip().lower() == "sent"
        except Exception:
            sent = False
        if sent:
            detail = sent_detail(post_id)
            pages.append((channel_name(page or "") or "Buffer", _when(detail.get("sent_at", ""), schedule_ts),
                          detail.get("link", "")))
    return pages


def _page_line(name: str, when: str, link: str) -> str:
    line = f"📄 <b>{html.escape(name)}</b>" + (f" · {when}" if when else "")
    if link.startswith(("https://", "http://")):
        line += f' · <a href="{html.escape(link, quote=True)}">Xem bài</a>'
    return line


def _short_caption(mat) -> str:
    text = " ".join(str(getattr(mat, "ai_caption", None) or "").split())
    return text if len(text) <= _CAPTION_CHARS else text[: _CAPTION_CHARS - 1].rstrip() + "…"


def _file_warning(mark_msg: str) -> str:
    return "⚠️ Chưa dời được file trên máy (xem log)." if "CHƯA dời" in (mark_msg or "") else ""


def posted_message(db, material_id: int, mark_msg: str, status_of) -> str:
    """Tin báo một video vừa lên trang: video nào, trang nào, giờ nào, link bài, đầu lời đăng."""
    mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
    part = ""
    if mat is not None and getattr(mat, "parent_material_id", None) and mat.part_index:
        part = f" (phần {mat.part_index}/{mat.part_total})"
    lines = [f"✅ <b>Đã đăng video #{material_id}</b>{part}"]
    lines += [_page_line(*page) for page in _sent_pages(db, material_id, status_of)]
    caption = _short_caption(mat) if mat is not None else ""
    if caption:
        lines.append(f"📝 {html.escape(caption)}")
    warning = _file_warning(mark_msg)
    if warning:
        lines.append(warning)
    return "\n".join(lines)


def posted_summary(db, marked: list[tuple[int, str]], status_of) -> str:
    """Nhiều video một lượt: một tin gộp, mỗi video một dòng có trang, giờ và link."""
    lines = [f"✅ <b>[Buffer] {len(marked)} video đã đăng</b>"]
    for material_id, mark_msg in marked:
        pages = _sent_pages(db, material_id, status_of)
        if not pages:
            lines.append(f"• #{material_id}")
        for name, when, link in pages:
            line = f"• #{material_id} — {html.escape(name)}" + (f" · {when}" if when else "")
            if link.startswith(("https://", "http://")):
                line += f' · <a href="{html.escape(link, quote=True)}">xem</a>'
            lines.append(line)
        if _file_warning(mark_msg):
            lines.append(f"  ⚠️ #{material_id} chưa dời được file trên máy")
    return "\n".join(lines)


def apply_errors(db, grouped: dict[int, list[str]], status_of, deleter=None) -> list[tuple[int, str]]:
    """Xử lý bài Buffer bị lỗi (status == 'error'): đánh dấu Job FAILED và xóa bài trên Buffer để giải phóng slot."""
    errors: list[tuple[int, str]] = []
    for material_id, post_ids in grouped.items():
        for post_id in post_ids:
            try:
                st, _, reason = str(status_of(post_id) or "").strip().partition(":")
            except Exception:
                continue
            if st.strip().lower() != "error":
                continue
            job = (
                db.query(Job)
                .filter(
                    Job.platform == "buffer",
                    Job.external_post_id == post_id,
                    Job.status == JobStatus.DONE,
                )
                .first()
            )
            if not job:
                continue
            job.status = JobStatus.FAILED
            reason = " ".join(reason.split())[:250] or "Buffer không cho biết lý do"
            job.last_error = f"{PUBLISH_ERROR_PREFIX}: {reason}"
            db.commit()
            if deleter:
                try:
                    deleter(post_id)
                    logger.info("[Buffer][job_%s] Da xoa post loi %s de nha slot", job.id, post_id)
                except Exception as exc:
                    logger.warning("[Buffer][job_%s] Khong xoa duoc post loi %s: %s", job.id, post_id, exc)
            msg = (f"⚠️ [Buffer] Bài đăng Job #{job.id} (Video #{material_id}) thất bại trên Buffer\n"
                   f"Trang: {html.escape(channel_name(job.target_page or ''))}\nLý do: {html.escape(reason)}")
            if channel_failing(db, job.target_page):
                msg += ("\n⏸ Trang này hỏng liên tiếp nên bot tạm ngừng xếp thêm bài, chỉ thử lại từng bài một. "
                        "Anh xem kết nối của trang trên Buffer.")
            logger.warning(msg)
            errors.append((material_id, msg))
    return errors


def _posts_to_ask(db, post_ids: list[str], now: float) -> list[str]:
    """Bài chưa tới giờ thì chưa có kết quả, hỏi chỉ tốn suất. Bài vừa tới giờ hỏi trước, chỗ còn lại cho bài cũ."""
    due = dict(
        db.query(Job.external_post_id, Job.schedule_ts)
        .filter(Job.platform == "buffer", Job.external_post_id.in_(post_ids))
        .all()
    )
    fresh: list[tuple[int, str]] = []
    old: list[str] = []
    for post_id in post_ids:
        ts = int(due.get(post_id) or 0)
        if ts > now:
            continue
        if not ts or ts > now - _FRESH_SEC:  # không rõ giờ hẹn thì hỏi mỗi vòng
            fresh.append((ts, post_id))
        elif now - _answered_at.get(post_id, 0.0) >= _FRESH_SEC:
            old.append(post_id)
    first = _status_slice([post_id for _ts, post_id in fresh]) if len(fresh) > _STATUS_BATCH else [
        post_id for _ts, post_id in fresh
    ]
    room = _STATUS_BATCH - len(first)
    return first + (_status_slice(old, room) if room > 0 and old else [])


def _broadcast_all(messages: list[str], summary: str) -> None:
    """Hỏi bù ra cả chục kết quả một lúc thì gửi một tin gộp, không dội từng tin."""
    from app.core.notifier.service import NotifierService

    for msg in messages if len(messages) <= _MAX_MESSAGES else [summary]:
        try:
            NotifierService._broadcast(msg)
        except Exception as exc:
            logger.warning("[Buffer] khong gui duoc tin ket qua dang: %s", exc)


def _error_summary(db, material_ids: list[int]) -> str:
    rows = (
        db.query(Job.target_page, Job.last_error)
        .filter(
            Job.platform == "buffer",
            Job.status == JobStatus.FAILED,
            Job.viral_material_id.in_(material_ids),
            Job.last_error.like(f"{PUBLISH_ERROR_PREFIX}%"),
        )
        .order_by(Job.schedule_ts.desc(), Job.id.desc())
        .all()
    )
    latest: dict[str, str] = {}
    for page, error in rows:
        latest.setdefault(page or "", error)
    lines = [f"⚠️ [Buffer] {len(material_ids)} video đăng hỏng: " + ", ".join(f"#{mid}" for mid in material_ids)]
    for page, error in latest.items():
        line = f"• {html.escape(channel_name(page))}, lỗi gần nhất: {html.escape(error[len(PUBLISH_ERROR_PREFIX) + 2:])}"
        if channel_failing(db, page):
            line += " ⏸ đang tạm ngừng xếp thêm bài"
        lines.append(line)
    return "\n".join(lines)


def _status_slice(post_ids: list[str], size: int | None = None) -> list[str]:
    """Một vòng chỉ hỏi một cụm, rồi vòng sau hỏi cụm kế. Không bắn hết một lúc."""
    global _status_offset
    batch = size or _STATUS_BATCH
    if len(post_ids) <= batch:
        _status_offset = 0
        return post_ids
    start = _status_offset % len(post_ids)
    _status_offset = end = start + batch
    if end <= len(post_ids):
        return post_ids[start:end]
    return post_ids[start:] + post_ids[: end - len(post_ids)]


def sync_sent_marks(db, *, now: float | None = None, force: bool = False) -> list[int]:
    """Gọi từ vòng bảo trì. Không có khóa hoặc chưa tới lượt thì không gọi mạng."""
    global _last_sync_ts
    moment = time.time() if now is None else float(now)
    if not force and (moment - _last_sync_ts) < INTERVAL_SEC:
        return []

    from app.features.buffer.client import any_key_ready
    from app.features.buffer.manager import get_buffer_manager
    manager = get_buffer_manager()
    if not manager.has_keys():
        return []
    if not any_key_ready(manager.get_keys()):
        logger.info("[Buffer] Bo qua hoi trang thai bai — moi key dang cooldown")
        return []

    _last_sync_ts = moment
    from app.features.viral_intake.service import ViralService

    grouped = ready_post_ids(db)
    flat: list[str] = []
    seen: set[str] = set()
    for post_ids in grouped.values():
        for post_id in post_ids:
            if post_id in seen:
                continue
            seen.add(post_id)
            flat.append(post_id)
    asked = _posts_to_ask(db, flat, moment)
    if not asked:
        return []
    try:
        found = manager.post_statuses(asked, db=db)
    except BufferError as exc:
        if exc.status_code == 429:
            _last_sync_ts = moment + INTERVAL_SEC
            logger.warning("[Buffer] dung hoi trang thai vi Buffer HTTP 429")
            return []
        raise

    # Chỉ ghi bài Buffer có trả lời. Key bị chặn thì vòng sau hỏi lại, không phải đợi một ngày.
    for post_id in found:
        _answered_at[post_id] = moment
    for post_id in set(_answered_at) - seen:
        del _answered_at[post_id]

    asked_set = set(asked)
    limited = {
        material_id: [post_id for post_id in post_ids if post_id in asked_set]
        for material_id, post_ids in grouped.items()
    }
    limited = {material_id: post_ids for material_id, post_ids in limited.items() if post_ids}

    def status_of(post_id: str) -> str:
        return found.get(post_id, "")

    marked = apply_sent(db, limited, status_of, ViralService.mark_posted)
    if marked:
        _broadcast_all(
            [posted_message(db, mid, msg, status_of) for mid, msg in marked],
            posted_summary(db, marked, status_of),
        )

    def delete_fn(pid: str):
        try:
            manager.delete_post(pid, db=db)
        except Exception as exc:
            logger.warning("[Buffer] Loi khi xoa post %s: %s", pid, exc)

    errors = apply_errors(db, limited, status_of, delete_fn)
    if errors:
        _broadcast_all([msg for _mid, msg in errors], _error_summary(db, [mid for mid, _msg in errors]))

    return [material_id for material_id, _msg in marked]

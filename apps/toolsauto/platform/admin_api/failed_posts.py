"""Bài Buffer lỗi: bài nào còn cần chủ bot xem, bài nào đã có kết cục (PLAN-265 đợt 11)."""
from __future__ import annotations

from typing import Any

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session, aliased

from toolsauto.constants import JobStatus, ViralStatus
from toolsauto.core.database.models import Job, ViralMaterial
from toolsauto.features.buffer import queue_job, send_guard

# Video đã dừng, trùng hoặc đã đăng tay thì không còn gì để gửi lại.
_CLOSED = (ViralStatus.FAILED, ViralStatus.DUPLICATE, ViralStatus.POSTED)


def _tool_retries(db: Session, jobs: list[Job]) -> set[int]:
    """Bài mà ``sweep_unscheduled_ready`` sẽ tự xếp lại khi kênh có chỗ hoặc key mở khoá: video sẵn sàng, còn gắn đúng
    kênh đang dùng, có caption, chưa bị bot bỏ (Buffer từ chối đủ lần, hoặc không đạt chuẩn TikTok)."""
    allowed = {row["id"] for row in queue_job._channels()}
    videos = {m.id: m for m in db.query(ViralMaterial).filter(
        ViralMaterial.id.in_({j.viral_material_id for j in jobs}), ViralMaterial.status == ViralStatus.READY
    )}
    kept = set()
    for job in jobs:
        mat = videos.get(job.viral_material_id)
        if (
            mat and job.target_page in allowed and mat.target_page == job.target_page and queue_job.caption_of(mat)
            and not (mat.last_error or "").endswith("Bot không gửi.")
            and not send_guard._gave_up(db, mat.id, job.target_page)
        ):
            kept.add(job.id)
    return kept


def needs_owner(db: Session) -> Any:
    """Điều kiện lọc: bài lỗi chưa có lượt gửi nào sau đó, video còn dùng được và tool không tự gửi lại."""
    later = aliased(Job)
    newer = db.query(later.id).filter(
        later.platform == "buffer",
        later.viral_material_id == Job.viral_material_id,
        later.target_page == Job.target_page,
        later.id > Job.id,
        later.status != JobStatus.CANCELLED,
    ).correlate(Job).exists()
    settled = db.query(ViralMaterial.id).filter(
        ViralMaterial.id == Job.viral_material_id,
        or_(ViralMaterial.status.in_(_CLOSED), ViralMaterial.id.in_(queue_job.requeue_first(db))),
    ).correlate(Job).exists()
    unresolved = and_(Job.platform == "buffer", Job.status == JobStatus.FAILED, ~newer, ~settled)
    retried = _tool_retries(db, db.query(Job).filter(unresolved, Job.viral_material_id.isnot(None)).all())
    return and_(unresolved, Job.id.notin_(retried))


def outcomes(db: Session, jobs: list[Job]) -> dict[int, dict[str, Any]]:
    """Kết cục của từng bài lỗi: ``state`` = again | waiting | queued | failed_again | posted | stopped. Không có mặt = cần xem."""
    failed = [j for j in jobs if j.platform == "buffer" and j.status == JobStatus.FAILED and j.viral_material_id]
    if not failed:
        return {}
    ids = {j.viral_material_id for j in failed}
    tries: dict[tuple[int, str | None], list[Job]] = {}
    for row in db.query(Job).filter(
        Job.platform == "buffer", Job.viral_material_id.in_(ids), Job.status != JobStatus.CANCELLED
    ).order_by(Job.id):
        tries.setdefault((row.viral_material_id, row.target_page), []).append(row)
    video = dict(db.query(ViralMaterial.id, ViralMaterial.status).filter(ViralMaterial.id.in_(ids)).all())
    waiting = queue_job.requeue_first(db)
    retried = _tool_retries(db, failed)
    found: dict[int, dict[str, Any]] = {}
    for job in failed:
        last = tries[(job.viral_material_id, job.target_page)][-1]
        if last.id > job.id and last.status != JobStatus.FAILED:
            found[job.id] = {"state": "again", "job_id": last.id, "status": last.status, "at": last.schedule_ts}
        elif job.viral_material_id in waiting:
            found[job.id] = {"state": "waiting"}
        elif video.get(job.viral_material_id) == ViralStatus.POSTED:
            found[job.id] = {"state": "posted"}
        elif video.get(job.viral_material_id) in _CLOSED:
            found[job.id] = {"state": "stopped"}
        elif last.id > job.id:
            found[job.id] = {"state": "failed_again", "job_id": last.id}
        elif job.id in retried:
            found[job.id] = {"state": "queued"}
    return found

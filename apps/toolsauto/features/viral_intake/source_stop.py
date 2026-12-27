"""Tắt nguồn thì video chưa đăng của nguồn đó cũng dừng; bật lại thì chạy tiếp (PLAN-265).

Trước đây tắt nguồn chỉ thôi quét: video đã tải về vẫn READY nên Maintenance xếp lịch đăng tiếp (24/12: hai bài
Thùy An Shop lên kênh Sống Nhẹ dù nguồn đã tắt từ 19/12).
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from toolsauto.constants import VIRAL_PROCESS_MAX_TRIES, JobStatus, ViralStatus
from toolsauto.core.database.models import Job, ViralMaterial
from toolsauto.core.database.models.base import now_ts
from toolsauto.features.buffer.queue_job import cancel_schedule
from toolsauto.features.viral_intake.service import ViralService

logger = logging.getLogger(__name__)

STOP_NOTE = "Dừng: nguồn đã tắt"
_PRIOR = re.compile(r"Trạng thái trước: (\w+)")
_PRIOR_FAILED = re.compile(r"Trạng thái trước: FAILED \(đã thử (\d+)\)(?:\. Lỗi trước: (.*))?", re.DOTALL)


@dataclass
class Stopped:
    videos: int = 0
    unscheduled: int = 0
    stuck: list[int] = field(default_factory=list)  # video còn lịch trên Buffer mà không gỡ được

    @property
    def text(self) -> str:
        parts = []
        if self.videos:
            parts.append(f"Đã dừng {self.videos} video chưa đăng" + (f", gỡ {self.unscheduled} bài khỏi lịch." if self.unscheduled else "."))
        if self.stuck:
            ids = ", ".join(f"#{i}" for i in self.stuck)
            parts.append(f"Còn {len(self.stuck)} bài chưa gỡ được khỏi Buffer, vẫn sẽ đăng: video {ids}. Gỡ tay ở màn Lịch đăng.")
        return " ".join(parts)


def _stop(mat: ViralMaterial) -> None:
    note = f"{STOP_NOTE}. Trạng thái trước: {mat.status}"
    if mat.status == ViralStatus.FAILED:  # bật lại nguồn thì trả đúng số lượt đã thử và lỗi cũ (PLAN-271)
        note += f" (đã thử {int(mat.process_tries or 0)})" + (f". Lỗi trước: {mat.last_error}" if mat.last_error else "")
    mat.last_error = note[:255]
    mat.status = ViralStatus.FAILED
    mat.process_tries = VIRAL_PROCESS_MAX_TRIES  # vòng làm lại video FAILED không nhặt


def stop_videos(db: Session, source_id: int) -> Stopped:
    """Dừng video NEW / READY / FAILED còn lượt thử của nguồn. Bài đang hẹn thì gỡ khỏi Buffer; gỡ không được thì để
    nguyên và báo ra."""
    out = Stopped()
    now = int(now_ts())
    scheduled: list[tuple[int, str]] = []
    mats = db.query(ViralMaterial).filter(
        ViralMaterial.source_id == source_id,
        or_(
            ViralMaterial.status.in_([ViralStatus.NEW, ViralStatus.PROCESSING, ViralStatus.READY]),
            # Vòng xử lý tự làm lại FAILED còn lượt, nên bỏ sót thì video của nguồn đã tắt vẫn lên lịch (PLAN-271).
            # Video đã dừng / bỏ vì lý do khác («Dừng: …») thì không đụng.
            and_(ViralMaterial.status == ViralStatus.FAILED, ViralMaterial.process_tries < VIRAL_PROCESS_MAX_TRIES,
                 func.coalesce(ViralMaterial.last_error, "").notlike("Dừng:%")),
        ),
    )
    for mat in mats.all():
        if mat.status == ViralStatus.PROCESSING:
            mat.last_error = STOP_NOTE  # đang cắt dở: ``stopped_midway`` chặn khi cắt xong
            out.videos += 1
            continue
        if mat.status == ViralStatus.FAILED:
            _stop(mat)  # chỉ chặn làm lại
            out.videos += 1
            continue
        jobs = db.query(Job).filter(
            Job.platform == "buffer", Job.viral_material_id == mat.id, Job.status.in_([JobStatus.DONE, JobStatus.RUNNING]),
        ).all()
        if any(j.status == JobStatus.RUNNING for j in jobs):
            out.stuck.append(mat.id)  # đang gửi lên Buffer, chưa có mã bài để gỡ
            continue
        ahead = [j for j in jobs if int(j.schedule_ts or 0) > now]
        if jobs and not ahead:
            continue  # đã tới giờ đăng, chỉ chờ đánh dấu «đã đăng»
        _stop(mat)
        out.videos += 1
        scheduled += [(mat.id, str(j.external_post_id or "")) for j in ahead]
    db.commit()

    # Dừng video trước rồi mới gỡ lịch: ngược lại thì vòng tự xếp chen vào giữa và hẹn lại bài vừa gỡ.
    for mat_id, post_id in scheduled:
        ok, msg = cancel_schedule(db, post_id)
        if ok:
            out.unscheduled += 1
            continue
        logger.warning("[VIRAL_SOURCES] Không gỡ được lịch video #%s: %s", mat_id, msg)
        mat = db.get(ViralMaterial, mat_id)
        mat.status, mat.last_error = ViralStatus.READY, None
        db.commit()
        out.videos -= 1
        out.stuck.append(mat_id)
    return out


def resume_videos(db: Session, source_id: int) -> int:
    """Bật lại nguồn: video dừng vì tắt nguồn về trạng thái cũ. Video dừng vì lý do khác thì giữ nguyên.

    File của video dừng quá 7 ngày bị bước dọn đĩa xoá: video đó về NEW để tải lại.
    """
    mats = db.query(ViralMaterial).filter(ViralMaterial.source_id == source_id, ViralMaterial.last_error.like(f"{STOP_NOTE}%")).all()
    back = 0
    for mat in mats:
        if mat.status == ViralStatus.PROCESSING:
            mat.last_error = None
            continue
        failed = _PRIOR_FAILED.search(mat.last_error or "")
        if mat.status == ViralStatus.FAILED and failed:
            mat.last_error, mat.process_tries = failed.group(2), int(failed.group(1))
            back += mat.process_tries < VIRAL_PROCESS_MAX_TRIES
            continue
        prior = _PRIOR.search(mat.last_error or "")
        if mat.status != ViralStatus.FAILED or not prior or prior.group(1) not in (ViralStatus.NEW, ViralStatus.READY):
            continue
        has_file = ViralService.find_reup_path(mat.id, mat.platform) or ViralService.find_source_path(mat.id, mat.platform)
        mat.status = ViralStatus.READY if prior.group(1) == ViralStatus.READY and has_file else ViralStatus.NEW
        mat.last_error, mat.process_tries = None, 0
        back += 1
    db.commit()
    return back


def _stop_requested(db: Session, mat: ViralMaterial) -> bool:
    """Đọc thẳng DB vì tiến trình khác ghi."""
    note = db.query(ViralMaterial.last_error).filter(ViralMaterial.id == mat.id).scalar()
    return str(note or "").startswith(STOP_NOTE)


def failed_after_stop(db: Session, mat: ViralMaterial, reason: str) -> bool:
    """Video đang xử lý thì nguồn tắt, rồi bước đó lại hỏng → giữ dấu dừng thay vì để vòng sau làm lại (PLAN-271)."""
    if mat.status != ViralStatus.PROCESSING or not _stop_requested(db, mat):
        return False
    mat.status, mat.last_error = ViralStatus.FAILED, reason
    _stop(mat)
    db.commit()
    logger.info("[VIRAL] Material #%s hỏng sau khi nguồn đã tắt, không làm lại: %s", mat.id, reason)
    return True


def stopped_midway(db: Session, mat: ViralMaterial) -> bool:
    """Nguồn bị tắt trong lúc video đang cắt → dừng luôn thay vì về READY."""
    if not _stop_requested(db, mat):
        return False
    mat.status = ViralStatus.READY
    _stop(mat)
    db.commit()
    logger.info("[VIRAL] Material #%s: nguồn đã tắt trong lúc xử lý, không đưa vào hàng đăng", mat.id)
    return True

"""API chi tiết một video trong Kho video của /console (PLAN-265 đợt 10).

Việc nặng (AI viết caption, ffmpeg, Whisper) chạy nền; trạng thái lượt chạy gần nhất giữ trong bộ nhớ để màn
đang mở biết xong hay lỗi. Web khởi động lại thì mất dòng trạng thái đó, còn kết quả đã nằm trong DB.
"""
from __future__ import annotations

import json
import logging
import re
import threading
from typing import Any, Callable

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from toolsauto.constants import ViralStatus
from toolsauto.core.database.core import SessionLocal, get_db
from toolsauto.core.database.models import ViralMaterial
from toolsauto.features.buffer import video_page
from toolsauto.features.viral_intake import product_links
from toolsauto.features.viral_intake.fetch import _known_host_but_not_video
from toolsauto.features.viral_intake.reup_processor import ReupProcessor
from toolsauto.features.viral_intake.router import _fetch_in_background
from toolsauto.features.viral_intake.service import ViralService
from toolsauto.features.viral_intake.split import MAX_PARTS, MIN_PARTS, apply_split, propose_split

logger = logging.getLogger(__name__)
router = APIRouter()

_tasks: dict[int, dict[str, Any]] = {}
_tasks_lock = threading.Lock()


def _video(db: Session, material_id: int) -> ViralMaterial:
    mat = db.get(ViralMaterial, material_id)
    if mat is None:
        raise HTTPException(404, f"Không tìm thấy video #{material_id}")
    return mat


def _claim(material_id: int, label: str) -> None:
    """Mỗi video chỉ chạy một việc một lúc: hai lượt ffmpeg cùng ghi một file là hỏng file."""
    with _tasks_lock:
        now = _tasks.get(material_id)
        if now and now["running"]:
            raise HTTPException(409, f"#{material_id} đang bận: {now['label']}. Đợi xong rồi bấm lại.")
        _tasks[material_id] = {"label": label, "running": True, "ok": None, "message": ""}


def _run(material_id: int, work: Callable[[Session], tuple[bool, str]]) -> None:
    ok, message = False, "Lỗi bất ngờ, xem Nhật ký."
    try:
        with SessionLocal() as db:
            ok, message = work(db)
        logger.info("[ADMIN][video] #%s ok=%s — %s", material_id, ok, message)
    except Exception:
        logger.exception("[ADMIN][video] Lỗi chạy nền #%s", material_id)
    finally:
        with _tasks_lock:
            _tasks[material_id].update(running=False, ok=bool(ok), message=str(message))


def _started(material_id: int, message: str) -> dict[str, Any]:
    return {"ok": True, "message": message, "id": material_id}


def _need_processed(mat: ViralMaterial) -> None:
    if mat.status == ViralStatus.PROCESSING:
        raise HTTPException(409, f"#{mat.id} đang xử lý, đợi xong rồi bấm lại.")
    if not ViralService.find_reup_path(mat.id, mat.platform):
        raise HTTPException(400, "Chưa có file đã xử lý. Bấm «Xử lý» trước.")


@router.get("/viral/{material_id}")
def video_detail(material_id: int, db: Session = Depends(get_db)):
    mat = _video(db, material_id)
    job = ViralService.batch_jobs_by_material(db, {mat.id}).get(mat.id) or {}
    # File của video trùng đã bị xoá nên mọi nút dựa trên file đều vô nghĩa (ADR-024).
    ready = mat.status != ViralStatus.DUPLICATE and bool(ViralService.find_reup_path(mat.id, mat.platform))
    with _tasks_lock:
        task = dict(_tasks[mat.id]) if mat.id in _tasks else None
    return {
        "id": mat.id,
        "url": mat.url,
        "title": mat.title or "",
        "platform": mat.platform,
        "status": mat.status,
        "views": mat.views,
        "created_at": mat.created_at,
        "error": mat.last_error or "",
        "tries": mat.process_tries or 0,
        "has_file": ready,
        "has_source": bool(ViralService.find_source_path(mat.id, mat.platform)),
        "caption": mat.ai_caption or "",
        "hashtags": mat.ai_hashtags_list,
        "caption_error": mat.ai_caption_error or "",
        "clip_start": mat.clip_start_sec or 0,
        "clip_length": mat.clip_length_sec or 0,
        "max_length": int(ReupProcessor._configured_max_duration()),
        "frames": [{"idx": idx, "sec": sec} for idx, sec in ViralService.list_source_frames(mat.id)],
        "plan": mat.split_plan_dict or None,
        "parent_id": mat.parent_material_id,
        "part_index": mat.part_index,
        "part_total": mat.part_total,
        "job_id": job.get("job_id"),
        "job_status": job.get("job_status"),
        "job_schedule_ts": job.get("job_schedule_ts"),
        "product": mat.product_info_dict or None,
        "task": task,
    }


class CaptionBody(BaseModel):
    caption: str = Field("", max_length=5000)
    hashtags: str = Field("", max_length=1000)


@router.put("/viral/{material_id}/caption")
def save_caption(material_id: int, body: CaptionBody, db: Session = Depends(get_db)):
    mat = _video(db, material_id)
    caption = body.caption.strip()
    if not caption:
        raise HTTPException(400, "Caption đang trống.")
    tags = list(dict.fromkeys("#" + t.lstrip("#") for t in re.split(r"[\s,]+", body.hashtags) if t.strip("#")))
    mat.ai_caption = caption
    mat.ai_hashtags = json.dumps(tags, ensure_ascii=False)
    mat.ai_caption_error = None
    db.commit()
    return _started(material_id, f"Đã lưu caption cho video #{material_id}.")


@router.post("/viral/{material_id}/caption")
def write_caption(material_id: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    _need_processed(_video(db, material_id))
    _claim(material_id, "AI đang viết caption")
    background.add_task(_run, material_id, lambda s: ViralService.generate_caption_for_material(s, material_id))
    return _started(material_id, "AI đang viết caption, thường mất vài chục giây.")


class ProductBody(BaseModel):
    text: str = Field("", max_length=4000)


def _export_pages(db: Session) -> None:
    """Ghi trang món ngay, khỏi chờ lượt bảo trì. Lỗi thì lượt bảo trì sau ghi lại."""
    try:
        video_page.export(db)
    except Exception:
        db.rollback()
        logger.exception("[ADMIN][video] ghi trang món lỗi")


@router.post("/viral/{material_id}/product")
def paste_product(material_id: int, body: ProductBody, background: BackgroundTasks, db: Session = Depends(get_db)):
    """Gắn link món chủ bot dán (Shopee, TikTok Shop), thay cho món tool tự tìm."""
    _video(db, material_id)
    if not any(product_links.read_links(body.text)):
        raise HTTPException(400, "Không thấy link sản phẩm Shopee hay TikTok Shop nào.")
    _claim(material_id, "đang đọc món từ link")

    def work(session: Session) -> tuple[bool, str]:
        ok, message = product_links.paste(session, material_id, body.text)
        if ok:
            _export_pages(session)
        return ok, message

    background.add_task(_run, material_id, work)
    return _started(material_id, "Đang đọc món từ link, thường mất vài giây.")


@router.post("/viral/{material_id}/product/auto")
def restore_product(material_id: int, db: Session = Depends(get_db)):
    mat = _video(db, material_id)
    if not mat.product_info_dict.get("manual"):
        raise HTTPException(400, "Video này không có link dán tay.")
    product_links.unpaste(db, mat)
    _export_pages(db)
    return _started(material_id, "Đã bỏ link dán tay, dùng lại món tool tự tìm.")


class ClipBody(BaseModel):
    start: int = Field(0, ge=0)
    length: int = Field(0, ge=0)


@router.post("/viral/{material_id}/clip")
def recut(material_id: int, body: ClipBody, background: BackgroundTasks, db: Session = Depends(get_db)):
    mat = _video(db, material_id)
    if mat.status == ViralStatus.POSTED:
        raise HTTPException(400, "Video đã đánh dấu đã đăng. Bỏ dấu đó trước khi cắt lại.")
    _need_processed(mat)
    if not ViralService.ffmpeg_available():
        raise HTTPException(400, "Máy đang thiếu ffmpeg nên chưa cắt được.")
    _claim(material_id, "đang cắt lại video")
    # length = 0 → "" nghĩa là về độ dài chung, không phải «giữ nguyên».
    ok, message = ViralService.set_clip_start(db, material_id, body.start or None, body.length or "")
    if not ok:
        with _tasks_lock:
            _tasks.pop(material_id, None)
        raise HTTPException(400, message)
    background.add_task(_run, material_id, lambda s: ViralService.process_material(s, material_id))
    return _started(material_id, "Đang cắt lại video, có thể mất vài phút.")


class PresetBody(BaseModel):
    preset: str = Field("", pattern="^(|safe|aggressive|reels_short)$")


@router.post("/viral/{material_id}/reprocess")
def reprocess(material_id: int, body: PresetBody, background: BackgroundTasks, db: Session = Depends(get_db)):
    _need_processed(_video(db, material_id))
    _claim(material_id, "đang làm lại bản chống trùng")
    background.add_task(
        _run, material_id, lambda s: ViralService.reprocess_reup(s, material_id, preset=body.preset or None)
    )
    return _started(material_id, "Đang làm lại bản chống trùng, có thể mất vài phút.")


class SplitBody(BaseModel):
    n: int = Field(3, ge=MIN_PARTS, le=MAX_PARTS)


@router.post("/viral/{material_id}/split/propose")
def split_propose(material_id: int, body: SplitBody, background: BackgroundTasks, db: Session = Depends(get_db)):
    mat = _video(db, material_id)
    if mat.parent_material_id:
        raise HTTPException(400, f"#{material_id} đã là một phần, chia từ video gốc #{mat.parent_material_id}.")
    if not ViralService.find_source_path(mat.id, mat.platform):
        raise HTTPException(400, "File gốc không còn trên máy (giữ 7 ngày). Bấm «Cắt lại» một lần để tải lại.")
    _claim(material_id, "đang tính chỗ cắt")

    def work(session: Session) -> tuple[bool, str]:
        res = propose_split(session, material_id, body.n)
        return bool(res["ok"]), str(res["msg"])

    background.add_task(_run, material_id, work)
    return _started(material_id, "Đang nghe lời thoại để tính chỗ cắt, mất khoảng bằng độ dài video.")


@router.post("/viral/{material_id}/split/apply")
def split_apply(material_id: int, background: BackgroundTasks, db: Session = Depends(get_db)):
    _video(db, material_id)
    _claim(material_id, "đang cắt từng phần")
    try:
        res = apply_split(db, material_id)
    except Exception:
        with _tasks_lock:
            _tasks.pop(material_id, None)
        raise
    if not res.get("ok"):
        with _tasks_lock:
            _tasks.pop(material_id, None)
        raise HTTPException(400, str(res.get("msg")))
    children = [int(c) for c in res.get("child_ids") or []]

    def work(session: Session) -> tuple[bool, str]:
        # Lần lượt từng phần: chạy ffmpeg song song là nghẽn máy (ADR-041).
        done = [ViralService.process_material(session, child) for child in children]
        failed = [message for ok, message in done if not ok]
        if failed:
            return False, f"{len(failed)}/{len(done)} phần lỗi: {failed[0]}"
        return True, f"Đã cắt xong {len(done)} phần."

    background.add_task(_run, material_id, work)
    return _started(material_id, f"Đã tạo {len(children)} phần, đang cắt lần lượt.")


class FetchBody(BaseModel):
    url: str


@router.post("/viral-fetch")
def fetch_original(body: FetchBody, background: BackgroundTasks):
    """Chỉ tải bản gốc về máy để xem, không vào kho (ADR-043)."""
    url = body.url.strip()
    if not url.lower().startswith(("http://", "https://")):
        raise HTTPException(400, "Cần một link http(s).")
    if _known_host_but_not_video(url):
        raise HTTPException(400, "Đây là link kênh hoặc danh sách. Chỉ nhận link một video.")
    background.add_task(_fetch_in_background, url)
    return {"ok": True, "message": "Đang tải bản gốc về máy, xong sẽ báo Telegram kèm đường dẫn."}

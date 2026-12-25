"""Phát file reup cho Buffer. Không cần đăng nhập — Buffer không gửi cookie.

Chỉ trả file khi chữ ký đúng và file `_reup.mp4` tồn tại. Không nhận đường dẫn từ client.
"""
from __future__ import annotations

import logging
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy.orm import Session

from toolsauto.core.database.core import get_db
from toolsauto.features.buffer import video_page
from toolsauto.features.buffer.media import sig_ok
from toolsauto.features.buffer.muse_feed import done_page, done_sig_ok, feed_sig_ok, feed_url, ready_items, render_rss
from toolsauto.features.buffer.muse_feed import file_name as muse_file_name
from toolsauto.features.buffer.muse_folder import mark_posted, taken_ids, undo_posted
from toolsauto.features.viral_intake.service import ViralService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/buffer-media", tags=["buffer-media"])


@router.api_route("/feed/{sig}.xml", methods=["GET", "HEAD"])
def muse_feed(sig: str, request: Request, db: Session = Depends(get_db)):
    """Feed RSS video sẵn sàng đăng (PLAN-222). Chữ ký sai thì 404 như file."""
    logger.info("[Buffer-Media] feed %s client=%s", request.method, getattr(request.client, "host", "unknown"))
    if not feed_sig_ok(sig):
        raise HTTPException(status_code=404, detail="Khong thay feed")
    xml = render_rss(ready_items(db, exclude=taken_ids()), feed_url() or str(request.url))
    return Response(content=xml, media_type="application/rss+xml; charset=utf-8")


def _check_done(material_id: int, sig: str) -> None:
    if material_id < 1 or not done_sig_ok(material_id, sig):
        raise HTTPException(status_code=404, detail="Khong thay video")


@router.get("/done/{material_id}/{sig}")
def muse_done_page(material_id: int, sig: str):
    _check_done(material_id, sig)
    page = done_page(material_id, sig, material_id in taken_ids())
    return HTMLResponse(page, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.post("/done/{material_id}/{sig}")
def muse_done(material_id: int, sig: str):
    """Muse báo đã đăng: video rời feed và thư mục, không đưa lại (PLAN-222)."""
    _check_done(material_id, sig)
    mark_posted(material_id)
    logger.info("[Muse] da dang #%s", material_id)
    return RedirectResponse(f"/buffer-media/done/{material_id}/{sig}", status_code=303)


@router.post("/done/{material_id}/{sig}/undo")
def muse_done_undo(material_id: int, sig: str):
    _check_done(material_id, sig)
    undo_posted(material_id)
    logger.info("[Muse] hoan tac da dang #%s", material_id)
    return RedirectResponse(f"/buffer-media/done/{material_id}/{sig}", status_code=303)


def _check_comments(sig: str) -> None:
    if not video_page.comments_sig_ok(sig):
        raise HTTPException(status_code=404, detail="Khong thay trang")


@router.get("/comments/{sig}.json")
def muse_comments_json(sig: str, db: Session = Depends(get_db)):
    """Cùng danh sách, cho Muse gọi bằng API. Bình luận xong thì POST vào `done_url` của bài đó."""
    _check_comments(sig)
    base = video_page.comments_url() or f"/buffer-media/comments/{sig}"
    tasks = [{"id": t["job_id"], "page": video_page.NAMES[t["page"]], "post_url": t["post"], "comment": t["text"],
              "done_url": f"{base}/{t['job_id']}"} for t in video_page.comment_tasks(db)]
    return JSONResponse({"count": len(tasks), "tasks": tasks}, headers={"Cache-Control": "no-store"})


@router.get("/comments/{sig}")
def muse_comments(sig: str, db: Session = Depends(get_db)):
    """Bài Facebook đang chờ Muse bình luận link web."""
    _check_comments(sig)
    page = video_page.comments_page(video_page.comment_tasks(db), sig)
    return HTMLResponse(page, headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@router.post("/comments/{sig}/{job_id}")
def muse_commented(sig: str, job_id: int):
    _check_comments(sig)
    video_page.mark_commented(job_id)
    logger.info("[Muse] da binh luan bai job #%s", job_id)
    return RedirectResponse(f"/buffer-media/comments/{sig}", status_code=303)


@router.api_route("/v/{material_id}/{sig}/{name}.mp4", methods=["GET", "HEAD"])
def serve_named(material_id: int, sig: str, name: str, request: Request):
    """Cùng file với link Buffer nhưng tên tải về đọc được (feed Muse, PLAN-222)."""
    logger.info("[Buffer-Media] %s %s client=%s", request.method, request.url.path, getattr(request.client, "host", "unknown"))
    if material_id < 1 or not sig_ok(material_id, sig):
        raise HTTPException(status_code=404, detail="Khong thay file")
    path = ViralService.find_reup_path(material_id)
    if not path:
        raise HTTPException(status_code=404, detail="Chua co file")
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=muse_file_name(material_id, name.replace("-", " ").removesuffix(f" {material_id}")),
        content_disposition_type="inline",
    )


@router.api_route("/{material_id}/{sig}.mp4", methods=["GET", "HEAD"])
def serve_reup(material_id: int, sig: str, request: Request):
    logger.info("[Buffer-Media] %s %s client=%s", request.method, request.url.path, getattr(request.client, "host", "unknown"))
    if material_id < 1 or not sig_ok(material_id, sig):
        raise HTTPException(status_code=404, detail="Khong thay file")
    path = ViralService.find_reup_path(material_id)
    if not path:
        raise HTTPException(status_code=404, detail="Chua co file reup")
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=f"viral_{material_id}_reup.mp4",
        content_disposition_type="inline",
    )

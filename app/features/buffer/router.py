"""Phát file reup cho Buffer. Không cần đăng nhập — Buffer không gửi cookie.

Chỉ trả file khi chữ ký đúng và file `_reup.mp4` tồn tại. Không nhận đường dẫn từ client.
"""
from __future__ import annotations

import logging
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from app.core.database.core import get_db
from app.features.buffer.media import sig_ok
from app.features.buffer.muse_feed import feed_sig_ok, feed_url, ready_items, render_rss
from app.features.buffer.muse_feed import file_name as muse_file_name
from app.features.buffer.muse_folder import taken_ids
from app.features.viral_intake.service import ViralService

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

"""Ảnh và file video cho Kho video ở /console. Các nút bấm nằm ở platform/admin_api."""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
import logging
from toolsauto.core.database.core import SessionLocal, get_db
from toolsauto.core.database.models import ViralMaterial
from toolsauto.features.viral_intake.service import ViralService


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/viral", tags=["viral"])


def _fetch_in_background(url: str) -> None:
    """ADR-043 — tải bản gốc (không reup) ngoài request; xong thì báo Telegram."""
    from toolsauto.core.notifier.service import NotifierService
    from toolsauto.features.viral_intake.fetch import fetch_original

    try:
        with SessionLocal() as db:
            res = fetch_original(db, url)
        if res.get("ok") and res.get("reup_token"):
            buttons = [[{
                "text": "♻️ Đưa vào reup",
                "callback_data": f"treup:{res['reup_token']}",
            }]]
            NotifierService._broadcast_with_buttons(str(res.get("msg")), buttons)
        else:
            NotifierService._broadcast(str(res.get("msg")) if res.get("ok") else "⚠️ Tải về hỏng: " + str(res.get("msg")))
        logger.info("[VIRAL][fetch] %s ok=%s", url, res.get("ok"))
    except Exception:
        logger.exception("[VIRAL][fetch] Lỗi tải về %s", url)


@router.get("/{material_id}/frame/{idx}")
def source_frame(material_id: int, idx: int, db: Session = Depends(get_db)):
    """ADR-032 — một khung trong dải 12 khung trích từ video GỐC."""
    if not 0 <= idx <= 99:
        raise HTTPException(status_code=404, detail="Khung không hợp lệ")
    path = ViralService.source_frame_path(material_id, idx)
    if not path:
        raise HTTPException(status_code=404, detail="Chưa có khung hình")
    return FileResponse(
        path,
        media_type="image/jpeg",
        filename=f"viral_{material_id}_f{idx:02d}.jpg",
        content_disposition_type="inline",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.get("/{material_id}/reup-thumb")
def reup_thumb(material_id: int, db: Session = Depends(get_db)):
    """Serve 1-frame jpeg from _reup (cached). Lightweight table thumbnail."""
    mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
    if not mat:
        raise HTTPException(status_code=404, detail="Không tìm thấy material")
    path = ViralService.ensure_reup_thumbnail(mat.id, mat.platform)
    if not path:
        raise HTTPException(status_code=404, detail="Chưa có thumbnail reup")
    return FileResponse(
        path,
        media_type="image/jpeg",
        filename=f"viral_{material_id}_reup.jpg",
        content_disposition_type="inline",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.get("/{material_id}/phone")
def phone_download(material_id: int, db: Session = Depends(get_db)):
    """
    ADR-044 — tải file `_reup` về ĐIỆN THOẠI để Chia sẻ vào app Facebook/TikTok/Threads.

    Khác `reup-preview` ở `attachment`: phát inline thì Safari mở trình phát, share sheet không
    thấy file; attachment thì Safari lưu vào Files. Tên theo tiêu đề để trong Files nhận ra.
    """
    from toolsauto.core.storage.offsite import safe_video_name
    from toolsauto.features.viral_intake.service import _clean_title_for_context

    mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
    if not mat:
        raise HTTPException(status_code=404, detail="Không tìm thấy material")
    path = ViralService.find_reup_path(mat.id, mat.platform)
    if not path:
        raise HTTPException(status_code=404, detail="Chưa có file đã xử lý — bấm Xử lý trước")
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=safe_video_name("reup.mp4", material_id, _clean_title_for_context(mat.title)),
        content_disposition_type="attachment",
    )


@router.get("/{material_id}/reup-preview")
def reup_preview(material_id: int, db: Session = Depends(get_db)):
    """Stream anti-dupe (_reup) video for Viral UI preview."""
    mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
    if not mat:
        raise HTTPException(status_code=404, detail="Không tìm thấy material")
    path = ViralService.find_reup_path(mat.id, mat.platform)
    if not path:
        raise HTTPException(status_code=404, detail="Chưa có file _reup (anti-dupe)")
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=f"viral_{material_id}_reup.mp4",
        content_disposition_type="inline",
    )

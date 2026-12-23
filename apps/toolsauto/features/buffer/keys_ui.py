"""API sổ key Buffer cho trang React /app/go/buffer-keys. Không đụng nguồn video.

Trang Jinja cũ /app/buffer/keys đã bỏ (anh 06/12: Buffer chỉ dùng giao diện mới) — đường cũ chuyển hướng sang trang mới.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Body, Depends
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from toolsauto.features.buffer import key_registry
from toolsauto.core.database.core import get_db
from toolsauto.features.buffer import health
from toolsauto.features.buffer.channel_sync import sync_channel_setting

logger = logging.getLogger(__name__)

router = APIRouter(tags=["buffer-keys"])


@router.get("/app/buffer/keys")
def buffer_keys_classic():
    return RedirectResponse(url="/app/go/buffer-keys", status_code=302)


@router.get("/api/buffer/keys")
def list_buffer_keys(db: Session = Depends(get_db)):
    """Danh sách tài khoản — key đã che, không bao giờ trả key thật.

    Kèm đồng bộ kênh đã quét vào danh sách kênh dùng chung (không gọi Buffer), để kênh của key mới hiện ở trang Nguồn.
    """
    key_registry.ensure_buffer_seeded()
    synced = sync_channel_setting(db)
    states = health.overview(db)
    accounts = [
        {**{k: v for k, v in row.items() if k != "sources"}, "health": states.get(row["slot"])}
        for row in key_registry.board()
    ]
    return {"accounts": accounts, "unsupported": synced["unsupported"]}


@router.get("/api/buffer/keys/alerts")
def buffer_key_alerts(db: Session = Depends(get_db)):
    """Số lỗi cần xử lý, cho huy hiệu ở menu. Không gọi Buffer."""
    return {"errors": sum(n["level"] == "error" for s in health.overview(db).values() for n in s["notices"])}


@router.post("/api/buffer/keys/check")
def check_buffer_keys():
    """Nút «Kiểm tra lại»: hỏi Buffer ngay, mỗi key một request. Key đang bị khoá thì bỏ qua."""
    checked = health.refresh(force=True)
    return {"ok": True, "message": f"Đã kiểm tra {checked} key." if checked else "Chưa hỏi được key nào. Đợi 30 giây rồi thử lại."}


def _scan_and_sync(db: Session) -> list[dict]:
    """Key vừa thêm / đổi: quét kênh (key chưa có bảng kênh thì quét một lần) rồi đưa vào danh sách dùng chung."""
    from toolsauto.features.buffer.manager import get_buffer_manager

    try:
        get_buffer_manager().refresh_channels_map()
    except Exception as exc:  # quét hỏng không được làm hỏng việc lưu key
        logger.warning("[Buffer] Quét kênh sau khi lưu key lỗi: %s", exc)
    return sync_channel_setting(db)["added"]


@router.post("/api/buffer/keys")
def save_buffer_key(payload: dict = Body(...), db: Session = Depends(get_db)):
    """Không có slot: thêm key mới vào slot kế tiếp. Có slot: chỉ thay key của slot đó (giữ số slot, tên, nguồn)."""
    label = str(payload.get("label") or "")
    secret = str(payload.get("secret") or "")
    chosen = str(payload.get("slot") or "").strip()
    try:
        if chosen:
            account = key_registry.replace_buffer_key(int(chosen), secret)
            message = f"Đã đổi key slot {account['slot']} · {account['label']}."
        else:
            account, status = key_registry.add_buffer_key(label, secret)
            if status == "exists":
                message = f"Key này đã có, slot {account['slot']} · {account['label']}."
            else:
                message = f"Đã thêm slot {account['slot']} · {account['label']}."
    except KeyError:
        return JSONResponse({"ok": False, "message": "Không thấy slot này trong sổ."}, status_code=404)
    except ValueError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)
    added = _scan_and_sync(db)
    if added:
        message += " Kênh mới: " + ", ".join(c["name"] for c in added) + "."
    return {"ok": True, "message": message, "account": account}


@router.patch("/api/buffer/keys/{slot}")
def rename_buffer_key(slot: int, payload: dict = Body(...)):
    """Đổi tên tài khoản cho dễ theo dõi. Không đụng key."""
    try:
        account = key_registry.rename_buffer_key(slot, str(payload.get("label") or ""))
    except KeyError:
        return JSONResponse({"ok": False, "message": "Không thấy slot này trong sổ."}, status_code=404)
    except ValueError as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=400)
    return {"ok": True, "message": f"Đã đổi tên slot {account['slot']} thành {account['label']}.", "account": account}

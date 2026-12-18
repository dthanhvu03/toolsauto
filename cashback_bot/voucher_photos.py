"""PLAN-240: ảnh bài mã cho khu «Mã mới» trên web.

sale_relay đã tải ảnh bài nhóm săn sale để đăng kênh ZT báo mã; ở đây giữ một bản nhỏ (WebP, rộng tối đa 720px)
theo post_id để web hiện trên thẻ mã. Ảnh quá `KEEP_FOR` bị xoá mỗi lần lưu ảnh mới. Lỗi ảnh không bao giờ chặn relay.
"""

from __future__ import annotations

import io
import logging
import time
from pathlib import Path

from PIL import Image

logger = logging.getLogger("cashback_bot")

PHOTO_DIR = Path(__file__).resolve().parents[1] / "storage" / "media" / "voucher_img"
MAX_WIDTH = 720
QUALITY = 74
KEEP_FOR = 2 * 86400
MAX_PIXELS = 40_000_000


def path_of(post_id: int, folder: Path | None = None) -> Path:
    return (folder or PHOTO_DIR) / f"{int(post_id)}.webp"


def cleanup(folder: Path | None = None, now: float | None = None) -> int:
    folder = folder or PHOTO_DIR
    cutoff = (now or time.time()) - KEEP_FOR
    removed = 0
    for file in folder.glob("*.webp"):
        try:
            if file.stat().st_mtime < cutoff:
                file.unlink()
                removed += 1
        except OSError:
            continue
    return removed


def save(post_id: int, data: bytes, folder: Path | None = None) -> bool:
    """Ảnh gốc → WebP nhỏ. False nếu không đọc được ảnh (không ném lỗi)."""
    folder = folder or PHOTO_DIR
    try:
        Image.MAX_IMAGE_PIXELS = MAX_PIXELS
        with Image.open(io.BytesIO(data)) as img:
            img = img.convert("RGB")
            if img.width > MAX_WIDTH:
                img = img.resize((MAX_WIDTH, round(img.height * MAX_WIDTH / img.width)), Image.LANCZOS)
            folder.mkdir(parents=True, exist_ok=True)
            target = path_of(post_id, folder)
            temp = target.with_suffix(".tmp")
            img.save(temp, "WEBP", quality=QUALITY, method=4)
            temp.replace(target)
        cleanup(folder)
        return True
    except Exception as exc:
        logger.debug("[SaleRelay] lưu ảnh web lỗi post=%s: %s", post_id, type(exc).__name__)
        return False

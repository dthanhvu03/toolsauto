"""Thư mục video sẵn sàng đăng cho Muse AI chọn file trên máy (PLAN-222).

``storage/media/muse`` chứa liên kết cứng tới file reup (không tốn thêm ổ) và file .txt caption cùng tên.
Cùng bộ lọc với feed RSS. Video biến mất khỏi thư mục (Muse hoặc anh xoá / chuyển đi) được ghi là
«đã lấy» và không bao giờ đưa lại, tránh đăng trùng. File gốc không bị đụng tới.
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import app.config as config
from app.features.buffer.muse_feed import FEED_LIMIT, file_name, ready_items

logger = logging.getLogger(__name__)

MUSE_DIR = Path(config.STORAGE_MEDIA_DIR) / "muse"
STATE_FILE = Path(config.RUNTIME_CONFIG_DIR) / "muse_folder.json"


def _load() -> dict:
    """File hỏng thì báo lỗi, không coi như rỗng: mất danh sách «đã lấy» là đăng trùng."""
    if not STATE_FILE.exists():
        return {"placed": {}, "taken": []}
    data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"placed": dict(data["placed"]), "taken": list(data["taken"])}


def _save(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STATE_FILE)


def taken_ids() -> set[int]:
    return {int(i) for i in _load()["taken"]}


def _give_to_owner(path: Path) -> None:
    """Worker chạy root; chủ thư mục dự án (tài khoản Windows mở qua WSL) cần quyền xoá / chuyển file."""
    try:
        st = os.stat(config.BASE_DIR)
        os.chown(path, st.st_uid, st.st_gid)
    except OSError as exc:
        logger.warning("[Muse] khong doi duoc chu so huu %s: %s", path.name, exc)


def sync_folder(db, limit: int = FEED_LIMIT) -> dict:
    """Ghi nhận video đã lấy, gỡ video không còn đủ điều kiện, thêm video mới."""
    state = _load()
    placed: dict[str, str] = state["placed"]
    taken = {int(i) for i in state["taken"]}

    if MUSE_DIR.is_dir():
        gone = [mid for mid, name in placed.items() if not (MUSE_DIR / name).exists()]
        for mid in gone:
            (MUSE_DIR / placed.pop(mid)).with_suffix(".txt").unlink(missing_ok=True)
            taken.add(int(mid))
    else:  # cả thư mục bị xoá không có nghĩa là mọi video đã được đăng
        gone = []
        placed.clear()
        MUSE_DIR.mkdir(parents=True)
        _give_to_owner(MUSE_DIR)
    state["taken"] = sorted(taken)
    _save(state)  # ghi «đã lấy» trước khi làm tiếp, lỗi giữa chừng cũng không mất

    items = {str(it["id"]): it for it in ready_items(db, limit=limit, exclude=taken)}
    removed = [mid for mid in placed if mid not in items]
    for mid in removed:
        video = MUSE_DIR / placed.pop(mid)
        video.unlink(missing_ok=True)
        video.with_suffix(".txt").unlink(missing_ok=True)

    added = 0
    for mid, item in items.items():
        if mid in placed:
            continue
        video = MUSE_DIR / file_name(item["id"], item["caption"])
        text = video.with_suffix(".txt")
        text.write_text(item["caption"], encoding="utf-8")  # caption có trước, Muse thấy video là có chữ
        _give_to_owner(text)
        if not video.exists():
            os.link(item["path"], video)
        placed[mid] = video.name
        added += 1
    _save(state)
    return {"total": len(placed), "added": added, "removed": len(removed), "taken": len(gone)}

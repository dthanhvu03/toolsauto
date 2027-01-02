"""Đưa kênh của các key Buffer vào danh sách kênh dùng chung (cài đặt BUFFER_CHANNELS).

Trang Nguồn video, Studio, nút Telegram và hàng chờ đều đọc BUFFER_CHANNELS. Trước đây danh sách này chỉ sửa tay, nên thêm key
mới thì kênh của key đó không hiện ở đâu (anh 06/12). Hàm ở đây đọc bảng kênh đã quét (buffer_channels.json, không gọi mạng)
và thêm kênh còn thiếu. Chỉ thêm, không bao giờ xoá hay đổi tên kênh đã có (tên trong danh sách có thể anh đã sửa tay).

Kênh thuộc nền tảng mà code đăng bài chưa hỗ trợ (vd YouTube cần tiêu đề, danh mục) thì không thêm — gắn nguồn vào sẽ chỉ tạo
bài lỗi. Những kênh này trả về trong `unsupported` để trang Key Buffer báo cho anh.
"""
from __future__ import annotations

import json
import logging
import re
import unicodedata

from toolsauto.features.buffer import key_registry
from toolsauto.core import settings as runtime_settings

logger = logging.getLogger(__name__)

# Nền tảng mà BufferClient.create_post gửi đúng metadata.
SUPPORTED_SERVICES = {"facebook", "tiktok", "instagram", "youtube"}
_PREFIX = {"tiktok": "TikTok: ", "instagram": "Instagram: ", "youtube": "YouTube: "}


def _display_name(channel: dict) -> str:
    name = str(channel.get("displayName") or channel.get("name") or channel.get("id")).strip()
    service = str(channel.get("service") or "").strip().lower()
    return f"{_PREFIX.get(service, '')}{name}"


def page_slug(name: str) -> str:
    """Mã trang trong số liệu web: «TikTok: trnvp89» → «trnvp89», «Kênh Đồ Gỗ» → «kenh-do-go»."""
    for prefix in _PREFIX.values():
        name = name.removeprefix(prefix)
    plain = unicodedata.normalize("NFD", name.lower().replace("đ", "d"))
    return re.sub(r"[^a-z0-9]+", "-", "".join(c for c in plain if not unicodedata.combining(c))).strip("-")


def scanned_channels() -> list[dict]:
    """Kênh đã quét của các key đang bật, theo thứ tự slot. Không gọi Buffer."""
    from toolsauto.features.buffer.manager import _read_channels_file

    stored = _read_channels_file()
    out: list[dict] = []
    seen: set[str] = set()
    for row in key_registry.enabled_buffer_rows():
        entry = stored.get(str(row.get("key_id") or ""))
        if not isinstance(entry, dict):
            continue
        for channel in entry.get("channels") or []:
            if not isinstance(channel, dict):
                continue
            cid = str(channel.get("id") or "").strip()
            if not cid or cid in seen:
                continue
            seen.add(cid)
            out.append({
                "id": cid,
                "name": _display_name(channel),
                "service": str(channel.get("service") or "").strip().lower(),
                "slot": row.get("slot"),
            })
    return out


def sync_channel_setting(db) -> dict:
    """Thêm kênh còn thiếu vào BUFFER_CHANNELS. Trả {"added": [...], "unsupported": [...]}."""
    current = runtime_settings.get_json("BUFFER_CHANNELS", db=db) or []
    if not isinstance(current, list):
        logger.warning("[Buffer] BUFFER_CHANNELS không phải danh sách — không tự thêm kênh")
        return {"added": [], "unsupported": []}
    have = {str(item.get("id") or "").strip() for item in current if isinstance(item, dict)}
    added: list[dict] = []
    unsupported: list[dict] = []
    for channel in scanned_channels():
        if channel["id"] in have:
            continue
        if channel["service"] not in SUPPORTED_SERVICES:
            unsupported.append(channel)
            continue
        added.append(channel)
    if added:
        rows = list(current) + [{"id": c["id"], "name": c["name"], "service": c["service"]} for c in added]
        runtime_settings.upsert_setting(
            db, "BUFFER_CHANNELS", json.dumps(rows, ensure_ascii=False), updated_by="buffer-key-sync"
        )
        logger.info("[Buffer] Thêm kênh vào danh sách: %s", ", ".join(c["name"] for c in added))
    return {"added": added, "unsupported": unsupported}

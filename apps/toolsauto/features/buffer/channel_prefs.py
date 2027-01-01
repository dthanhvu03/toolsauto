"""Cài đặt riêng từng kênh Buffer: khung giờ đăng, ngôn ngữ caption, gắn link món. Không gọi Buffer.

Lưu trong cài đặt BUFFER_CHANNEL_PREFS, JSON {"<id kênh>": {"hours": ["07:00", "11:45"], "language": "en", "link": false}}.
Kênh không có ở đây thì dùng mặc định: bảng giờ trong `slots.py`, ngôn ngữ theo `DEFAULT_LANGUAGE_BY_NAME`.
Chỉnh ở trang Key Buffer (mục «Cài đặt từng kênh»); đổi giờ không dời các bài đã hẹn.
"""
from __future__ import annotations

import json
import re

from toolsauto.core import settings as runtime_settings

KEY = "BUFFER_CHANNEL_PREFS"
LANGUAGES: dict[str, str] = {"vi": "Tiếng Việt", "en": "Tiếng Anh"}
MAX_SLOTS = 8
# Buffer chỉ cho hẹn trước 2 bài YouTube mỗi ngày (xem ghi chú ở slots.CHANNEL_HOURS).
YOUTUBE_MAX_SLOTS = 2
# Ngôn ngữ mặc định theo một đoạn tên kênh (không phân biệt hoa thường). Kênh khác: tiếng Việt.
DEFAULT_LANGUAGE_BY_NAME: tuple[tuple[str, str], ...] = (
    ("trump dump", "en"),
)
_TIME_RE = re.compile(r"^(\d{1,2})[:hH](\d{2})?$")


def default_language(name: str | None) -> str:
    key = (name or "").casefold()
    for fragment, language in DEFAULT_LANGUAGE_BY_NAME:
        if fragment in key:
            return language
    return "vi"


def parse_hours(text: str) -> list[tuple[int, int]]:
    """«07:00, 11:45 18h30» → [(7, 0), (11, 45), (18, 30)], sớm tới muộn, bỏ giờ trùng. Sai thì ValueError (câu cho người đọc)."""
    found: set[tuple[int, int]] = set()
    for part in re.split(r"[,;\s]+", str(text or "").strip()):
        if not part:
            continue
        match = _TIME_RE.match(part)
        if not match:
            raise ValueError(f"Giờ «{part}» không đọc được. Viết dạng 07:00, 11:45, 18:30.")
        hour, minute = int(match.group(1)), int(match.group(2) or 0)
        if hour > 23 or minute > 59:
            raise ValueError(f"Giờ «{part}» không có thật.")
        found.add((hour, minute))
    if len(found) > MAX_SLOTS:
        raise ValueError(f"Tối đa {MAX_SLOTS} khung giờ mỗi ngày.")
    return sorted(found)


def format_hours(hours: list[tuple[int, int]]) -> str:
    return ", ".join(f"{hour:02d}:{minute:02d}" for hour, minute in hours)


def _load(db=None) -> dict[str, dict]:
    data = runtime_settings.get_json(KEY, default={}, db=db)
    return data if isinstance(data, dict) else {}


def hours_for(channel_id: str | None, db=None) -> list[tuple[int, int]] | None:
    """Khung giờ admin đã đặt cho kênh; None = chưa đặt (dùng mặc định). Dữ liệu hỏng coi như chưa đặt."""
    entry = _load(db).get(str(channel_id or "").strip())
    if not isinstance(entry, dict) or not entry.get("hours"):
        return None
    try:
        return parse_hours(" ".join(str(item) for item in entry["hours"])) or None
    except (ValueError, TypeError):
        return None


def language_for(channel_id: str | None, db=None) -> str | None:
    entry = _load(db).get(str(channel_id or "").strip())
    language = entry.get("language") if isinstance(entry, dict) else None
    return language if language in LANGUAGES else None


def link_on(channel_id: str | None, db=None) -> bool:
    """Bài của kênh có gắn link món không. Chưa đặt = có (kênh nào gắn được thì `video_page` quyết)."""
    entry = _load(db).get(str(channel_id or "").strip())
    return not (isinstance(entry, dict) and entry.get("link") is False)


def save(db, channel_id: str, name: str, *, hours_text: str, language: str, default_hours: list[tuple[int, int]],
         updated_by: str, link: bool = True) -> dict:
    """Lưu cài đặt một kênh. Giá trị trùng mặc định (hoặc ô giờ để trống) thì không lưu riêng — kênh đi theo mặc định."""
    if language not in LANGUAGES:
        raise ValueError("Ngôn ngữ không hợp lệ.")
    hours = parse_hours(hours_text)
    if "youtube:" in (name or "").casefold() and len(hours) > YOUTUBE_MAX_SLOTS:
        raise ValueError(f"Kênh YouTube chỉ đặt được tối đa {YOUTUBE_MAX_SLOTS} khung giờ mỗi ngày (giới hạn của Buffer).")
    entry: dict = {}
    if hours and hours != list(default_hours):
        entry["hours"] = [f"{hour:02d}:{minute:02d}" for hour, minute in hours]
    if language != default_language(name):
        entry["language"] = language
    if not link:
        entry["link"] = False
    data = dict(_load(db))
    if entry:
        data[channel_id] = entry
    else:
        data.pop(channel_id, None)
    runtime_settings.upsert_setting(db, KEY, json.dumps(data, ensure_ascii=False), updated_by=updated_by)
    return entry

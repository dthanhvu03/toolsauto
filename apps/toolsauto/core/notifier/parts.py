"""Mảnh dùng chung của tin Telegram: mọi tin nói về một video đều nhận diện nó cùng một kiểu.

Tin đi với ``parse_mode="HTML"``: chữ người khác viết (tiêu đề, caption, lỗi) phải qua ``html.escape``.
Thuần dựng chuỗi, không đọc DB, không gọi mạng — ``toolsauto.core`` không được biết tới ``toolsauto.features``.
"""
from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone

VN = timezone(timedelta(hours=7))

# Bóc ``[AI_GENERATE]`` và mọi cụm ``### … ###`` (ORIGINAL_VIRAL_TITLE, BOOST_CONTEXT…). Chép lại thay vì import
# ``_clean_title_for_context`` của ``toolsauto.features.viral_intake.service``: contract ``core-isolated`` cấm.
_MARKER_BLOCK_RE = re.compile(r"\s*###.*?###\s*", re.DOTALL)
_AI_GENERATE_RE = re.compile(r"\[AI_GENERATE\]", re.IGNORECASE)

_PLATFORM_LABELS = {"tiktok": "TikTok", "youtube": "YouTube", "facebook": "Facebook", "douyin": "Douyin",
                    "instagram": "Instagram", "threads": "Threads"}


def clean_title(title: str | None) -> str:
    text = _AI_GENERATE_RE.sub(" ", title or "")
    text = _MARKER_BLOCK_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def cut(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def platform_label(platform) -> str:
    raw = str(platform or "").strip()
    return _PLATFORM_LABELS.get(raw.lower(), raw or "không rõ nguồn")


def link(url, label: str) -> str:
    """Thẻ <a> khi url là http(s); không thì chỉ còn chữ (``label`` đã escape sẵn)."""
    url = str(url or "").strip()
    if url.startswith(("https://", "http://")):
        return f'<a href="{html.escape(url, quote=True)}">{label}</a>'
    return label


def title_line(title: str, limit: int = 120) -> str:
    """«📝 <i>tiêu đề</i>» — rỗng thì bỏ cả dòng."""
    title = clean_title(title)
    return f"📝 <i>{html.escape(title[:limit])}</i>\n" if title else ""


def source_line(mat) -> str:
    """«🆔 Video #68 · nguồn TikTok» — chữ nguồn bấm được để mở video gốc."""
    label = link(getattr(mat, "url", None), html.escape(platform_label(getattr(mat, "platform", None))))
    return f"🆔 Video #{getattr(mat, 'id', '?')} · nguồn {label}\n"


def vn_time(iso: str = "", ts=None) -> str:
    """«09:00 22/12» giờ Việt Nam, từ chuỗi ISO (giờ Buffer gửi) hoặc dấu giờ; không có thì rỗng."""
    moment = None
    try:
        moment = datetime.fromisoformat(iso.replace("Z", "+00:00")) if iso else None
    except ValueError:
        moment = None
    if moment is None and ts:
        moment = datetime.fromtimestamp(int(ts), timezone.utc)
    if moment is None:
        return ""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(VN).strftime("%H:%M %d/%m")

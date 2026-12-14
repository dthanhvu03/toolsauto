"""Feed RSS video sẵn sàng đăng cho công cụ ngoài (Muse AI) tự vào lấy (PLAN-222).

Một link cố định có chữ ký HMAC; không đăng nhập. Mỗi mục có link mp4 ký sẵn
(cùng /buffer-media) và caption AI. Chỉ đọc DB, không ghi gì.
"""
from __future__ import annotations

import hashlib
import hmac
import os
from datetime import datetime, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

from sqlalchemy import exists

import app.config as config
from app.constants import JobStatus
from app.core.database.models import Job, ViralMaterial
from app.features.buffer.media import media_base, media_sig
from app.features.buffer.queue_job import caption_of
from app.features.viral_intake.service import ViralService

FEED_LIMIT = 50
_SCAN_LIMIT = 200


def feed_sig() -> str:
    key = (getattr(config, "SECRET_KEY", None) or "").encode()
    if not key:
        return ""
    return hmac.new(key, b"muse-feed:v1", hashlib.sha256).hexdigest()[:32]


def feed_sig_ok(sig: str) -> bool:
    expected = feed_sig()
    given = (sig or "").strip()
    if not expected or len(given) != len(expected):
        return False
    return hmac.compare_digest(given, expected)


def feed_url() -> str | None:
    base = media_base()
    sig = feed_sig()
    if not base.startswith("https://") or not sig:
        return None
    return f"{base}/buffer-media/feed/{sig}.xml"


def ready_items(db, limit: int = FEED_LIMIT) -> list[dict]:
    """Video READY, có caption, có file reup, chưa có lịch Buffer (job DONE). Mới nhất trước."""
    scheduled = exists().where(
        Job.viral_material_id == ViralMaterial.id,
        Job.platform == "buffer",
        Job.status == JobStatus.DONE,
    )
    rows = (
        db.query(ViralMaterial)
        .filter(ViralMaterial.status == "READY")
        .filter(ViralMaterial.ai_caption.isnot(None), ViralMaterial.ai_caption != "")
        .filter(~scheduled)
        .order_by(ViralMaterial.id.desc())
        .limit(_SCAN_LIMIT)
        .all()
    )
    base = media_base()
    items: list[dict] = []
    for mat in rows:
        caption = caption_of(mat)
        path = ViralService.find_reup_path(int(mat.id))
        sig = media_sig(int(mat.id))
        if not caption or not path or not sig:
            continue
        ts = mat.ai_caption_at or int(os.path.getmtime(path))
        items.append(
            {
                "id": int(mat.id),
                "caption": caption,
                "url": f"{base}/buffer-media/{int(mat.id)}/{sig}.mp4",
                "size": os.path.getsize(path),
                "ts": int(ts),
            }
        )
        if len(items) >= limit:
            break
    return items


def _title(caption: str) -> str:
    first = caption.strip().splitlines()[0] if caption.strip() else ""
    return first[:100]


def render_rss(items: list[dict], self_url: str) -> str:
    now = format_datetime(datetime.now(timezone.utc))
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:atom="http://www.w3.org/2005/Atom">',
        "<channel>",
        "<title>Video sẵn sàng đăng</title>",
        f"<link>{escape(self_url)}</link>",
        f'<atom:link href="{escape(self_url)}" rel="self" type="application/rss+xml"/>',
        "<description>Video reup đã có caption, chưa xếp lịch Buffer.</description>",
        "<language>vi</language>",
        f"<lastBuildDate>{now}</lastBuildDate>",
    ]
    for it in items:
        url = escape(it["url"])
        pub = format_datetime(datetime.fromtimestamp(it["ts"], timezone.utc))
        parts += [
            "<item>",
            f"<title>{escape(_title(it['caption']))}</title>",
            f"<description>{escape(it['caption'])}</description>",
            f"<link>{url}</link>",
            f'<guid isPermaLink="false">viral-{it["id"]}</guid>',
            f"<pubDate>{pub}</pubDate>",
            f'<enclosure url="{url}" length="{it["size"]}" type="video/mp4"/>',
            f'<media:content url="{url}" type="video/mp4" medium="video" fileSize="{it["size"]}"/>',
            "</item>",
        ]
    parts += ["</channel>", "</rss>"]
    return "\n".join(parts)

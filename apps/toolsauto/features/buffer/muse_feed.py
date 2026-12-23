"""Feed RSS video sẵn sàng đăng cho công cụ ngoài (Muse AI) tự vào lấy (PLAN-222).

Một link cố định có chữ ký HMAC; không đăng nhập. Chỉ lấy video CHƯA gắn page Buffer
(cả video lẫn nguồn của nó) — video đã gắn để Buffer đăng. Link mp4 mang tên đọc được
theo caption, không còn chữ «reup». Chỉ đọc DB, không ghi gì.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import unicodedata
from datetime import datetime, timezone
from email.utils import format_datetime
from xml.sax.saxutils import escape

from sqlalchemy import exists, func

import toolsauto.config as config
from toolsauto.constants import JobStatus
from toolsauto.core.database.models import Job, ViralMaterial, ViralSource
from toolsauto.features.buffer.media import media_base, media_sig
from toolsauto.features.buffer.queue_job import caption_of
from toolsauto.features.viral_intake.service import ViralService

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


def done_sig(material_id: int) -> str:
    """Khác chữ ký link video: ai chỉ có link video thì không đánh dấu được."""
    key = (getattr(config, "SECRET_KEY", None) or "").encode()
    if not key:
        return ""
    return hmac.new(key, f"muse-done:{int(material_id)}".encode(), hashlib.sha256).hexdigest()[:32]


def done_sig_ok(material_id: int, sig: str) -> bool:
    expected = done_sig(material_id)
    return bool(expected) and hmac.compare_digest((sig or "").encode(), expected.encode())


def feed_url() -> str | None:
    base = media_base()
    sig = feed_sig()
    if not base.startswith("https://") or not sig:
        return None
    return f"{base}/buffer-media/feed/{sig}.xml"


def _no_pages(model):
    return (
        func.coalesce(model.target_page, "") == "",
        func.coalesce(model.target_pages, "").in_(["", "[]"]),
    )


def file_name(material_id: int, caption: str) -> str:
    """Tên file theo dòng đầu caption, bỏ dấu: «ky-nay-lap-lanh-nhat-dem-2441.mp4»."""
    raw = _title(caption).replace("đ", "d").replace("Đ", "D")
    plain = "".join(c for c in unicodedata.normalize("NFD", raw) if unicodedata.category(c) != "Mn")
    words = re.findall(r"[a-z0-9]+", plain.lower())[:8]
    slug = "-".join(words) or "video"
    return f"{slug}-{int(material_id)}.mp4"


def ready_items(db, limit: int = FEED_LIMIT, exclude: set[int] | None = None) -> list[dict]:
    """Video READY, có caption, có file, chưa gắn page Buffer, chưa có lịch Buffer. Mới nhất trước.

    ``exclude``: id video Muse đã lấy khỏi thư mục.
    """
    scheduled = exists().where(
        Job.viral_material_id == ViralMaterial.id,
        Job.platform == "buffer",
        Job.status == JobStatus.DONE,
    )
    rows = (
        db.query(ViralMaterial)
        .outerjoin(ViralSource, ViralSource.id == ViralMaterial.source_id)
        .filter(ViralMaterial.status == "READY")
        .filter(*_no_pages(ViralMaterial))
        .filter(*_no_pages(ViralSource))  # không có nguồn thì outer join ra NULL → coi như chưa gắn
        .filter(ViralMaterial.ai_caption.isnot(None), ViralMaterial.ai_caption != "")
        .filter(~scheduled)
        .filter(ViralMaterial.id.notin_(exclude or ()))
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
                "url": f"{base}/buffer-media/v/{int(mat.id)}/{sig}/{file_name(mat.id, caption)}",
                "done_url": f"{base}/buffer-media/done/{int(mat.id)}/{done_sig(mat.id)}",
                "path": path,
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
        '<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:atom="http://www.w3.org/2005/Atom" xmlns:ta="urn:toolsauto:muse">',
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
            f"<ta:postedUrl>{escape(it['done_url'])}</ta:postedUrl>",
            f'<enclosure url="{url}" length="{it["size"]}" type="video/mp4"/>',
            f'<media:content url="{url}" type="video/mp4" medium="video" fileSize="{it["size"]}"/>',
            "</item>",
        ]
    parts += ["</channel>", "</rss>"]
    return "\n".join(parts)


def done_page(material_id: int, sig: str, posted: bool) -> str:
    """Trang một nút. Mở trang không ghi gì; chỉ bấm nút (POST) mới ghi."""
    action = f"/buffer-media/done/{int(material_id)}/{escape(sig)}"
    if posted:
        status, label, action = "Đã ghi nhận: video này đã đăng.", "Hoàn tác", action + "/undo"
    else:
        status, label = "Video này chưa được đánh dấu đã đăng.", "Đã đăng"
    return f"""<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Video {int(material_id)}</title><style>
body{{font:18px/1.5 system-ui,sans-serif;background:#e6f2ea;color:#12304a;display:grid;place-items:center;min-height:100vh;margin:0}}
main{{padding:24px;text-align:center}}
button{{font:600 18px system-ui,sans-serif;padding:14px 32px;border:0;border-radius:10px;background:#17693f;color:#fff;cursor:pointer}}
</style></head><body><main><h1>Video {int(material_id)}</h1><p role="status">{status}</p>
<form method="post" action="{action}"><button type="submit">{label}</button></form></main></body></html>"""

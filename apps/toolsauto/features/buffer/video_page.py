"""Trang «món trong video» trên web chondogiadung.id.vn và cách kéo người xem vào đó.

- `export`: ghi món của từng video ra `site_videos.json`, store-api đọc để dựng /danh-muc/video/<số>.
- `with_line`: nối dòng dẫn vào cuối lời bài. Trang Facebook: mọi video có link trong lời bài (31/12: trước đó số lẻ chờ
  Muse bình luận, 9 bài Uyển Nhi không bài nào được báo xong). Kênh TikTok không bấm được link nên ghi mã để khách gõ vào
  ô tìm trên web.
- `comment_tasks`: bài Facebook đã lên mà lời bài chưa có link, chờ Muse bình luận. Chỉ là danh sách, không tự đăng gì.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
from datetime import datetime
from html import escape
from pathlib import Path

import toolsauto.config as config
from toolsauto.constants import JobStatus
from toolsauto.core import settings as runtime_settings
from toolsauto.core.database.models import Job, ViralMaterial
from toolsauto.features.buffer import channel_prefs
from toolsauto.features.buffer.media import media_base
from toolsauto.features.buffer.when import ICT

SETTING = "buffer.video_page_line"
SITE = "https://chondogiadung.id.vn"
FACEBOOK = {"6ad24d45778b240e2f2b6865": "hoa-le-day", "6adb578c778b240e2f9cde9b": "uyen-nhi"}
NAMES = {"hoa-le-day": "Hoa Lệ Đây", "uyen-nhi": "Uyển Nhi"}
TIKTOK = {"6ad72561778b240e2f66d584": "trnvp89"}
PAGES_FILE = Path(config.RUNTIME_CONFIG_DIR) / "site_videos.json"
COMMENTS_FILE = Path(config.RUNTIME_CONFIG_DIR) / "muse_comments.json"
COMMENT_DAYS = 3  # bài cũ hơn thì bình luận không còn mấy người thấy
COMMENT_MAX = 20
_TAGS = re.compile(r"\[[^\]]*\]|【[^】]*】|^\s*\([^)]*\)")


def can_link(channel_id: str) -> bool:
    return channel_id in FACEBOOK or channel_id in TIKTOK


def links_on(db=None) -> bool:
    """Nút chung ở Cài đặt. Từng kênh còn có nút riêng: `channel_prefs.link_on`."""
    return runtime_settings.get_bool(SETTING, default=True, db=db)


def page_url(material_id: int) -> str:
    return f"{SITE}/danh-muc/video/{int(material_id)}"


def _name(title: str) -> str:
    """Bỏ nhãn quảng cáo đầu tên: «[MỞ BÁN TẾT]Quần Jean…» → «Quần Jean…»."""
    clean = " ".join(_TAGS.sub(" ", title or "").split()).strip(" -–")
    return clean or (title or "").strip()


def _offer(part: dict | None, price_key: str, **extra) -> dict | None:
    if not part or not part.get("link"):
        return None
    return {"name": _name(part.get("title") or ""), "image": part.get("image") or "", "price": part.get(price_key),
            "rate_bps": part.get("rate_bps"), "link": part["link"], **extra}


def _row(mat: ViralMaterial, commented: frozenset[int] | set[int] = frozenset()) -> dict | None:
    """Món của một video cho trang web; video không có link nào thì None."""
    info = mat.product_info_dict
    if info.get("state") != "ok":
        return None
    shopee, tiktok = info.get("shopee"), info.get("tiktok")
    offers = {
        "shopee": _offer(shopee, "price", page=(shopee or {}).get("page"), shop=(shopee or {}).get("shop") or ""),
        "tiktok": _offer(tiktok, "price_low", product_id=(tiktok or {}).get("product_id")),
    }
    if not any(offers.values()):
        return None
    channel = (mat.target_page or "").strip()
    source, page = (("facebook", FACEBOOK[channel]) if channel in FACEBOOK
                    else ("tiktok", TIKTOK[channel]) if channel in TIKTOK else ("", ""))
    way = "" if not source else "ma" if source == "tiktok" else "binh-luan" if mat.id in commented else "caption"
    return {"id": mat.id, "at": info.get("at"), "source": source, "page": page, "way": way, **offers}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")  # web và Maintenance có thể ghi cùng lúc
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _posted_without_link(db) -> set[int]:
    """Video đã lên Facebook mà lời bài không có link: khách vào từ bình luận, báo cáo đếm riêng."""
    jobs = (db.query(Job.viral_material_id, Job.caption)
            .filter(Job.platform == "buffer", Job.status == JobStatus.DONE, Job.target_page.in_(FACEBOOK),
                    Job.viral_material_id.isnot(None), Job.schedule_ts <= int(time.time())))
    return {mid for mid, caption in jobs if page_url(mid) not in (caption or "")}


def export(db) -> int:
    """Ghi lại toàn bộ khi có thay đổi. Trả số video có trang."""
    rows = db.query(ViralMaterial).filter(ViralMaterial.product_info.isnot(None)).order_by(ViralMaterial.id).all()
    old, commented = _pages(), _posted_without_link(db)
    # Video bị dọn khỏi kho thì trang vẫn sống: bài đã đăng còn mang link đó.
    videos = {**old, **{str(row["id"]): row for row in (_row(mat, commented) for mat in rows) if row}}
    # Anh bỏ link đã dán mà video gốc không có món: gỡ trang, trừ khi đã có bài đăng / hẹn mang link đó.
    gone = {mat.id for mat in rows if str(mat.id) in old and mat.product_info_dict.get("state") == "none"}
    if gone:
        gone -= {mid for (mid,) in db.query(Job.viral_material_id).filter(Job.viral_material_id.in_(gone))}
        videos = {key: row for key, row in videos.items() if int(key) not in gone}
    if videos != old:
        _write(PAGES_FILE, {"videos": videos})
    return len(videos)


def _pages() -> dict:
    try:
        return json.loads(PAGES_FILE.read_text(encoding="utf-8"))["videos"]
    except (OSError, ValueError, KeyError):
        return {}


def with_line(text: str, material_id: int, channel_id: str) -> str:
    """Lời bài kèm dòng dẫn sang web. Chỉ thêm khi trang của video đã được ghi ra, để không có link chết."""
    facebook = channel_id in FACEBOOK
    if not text or not can_link(channel_id) or not links_on() or not channel_prefs.link_on(channel_id):
        return text
    if str(material_id) not in _pages():
        return text
    line = (f"Món trong video, xem giá và tiền hoàn: {page_url(material_id)}" if facebook
            else f"Mã món: {material_id}. Gõ mã vào ô tìm trên chondogiadung.id.vn")
    return f"{text}\n\n{line}"


# ---------- việc bình luận cho Muse ----------

def comments_sig() -> str:
    key = (getattr(config, "SECRET_KEY", None) or "").encode()
    return hmac.new(key, b"muse-comments:v1", hashlib.sha256).hexdigest()[:32] if key else ""


def comments_sig_ok(sig: str) -> bool:
    expected = comments_sig()
    return bool(expected) and hmac.compare_digest((sig or "").encode(), expected.encode())


def comments_url() -> str | None:
    base, sig = media_base(), comments_sig()
    return f"{base}/buffer-media/comments/{sig}" if base.startswith("https://") and sig else None


def _done() -> dict[str, int]:
    """Bài đã bình luận: {mã bài: epoch}. File hỏng thì báo lỗi, không coi như rỗng: mất sổ là bình luận trùng."""
    if not COMMENTS_FILE.exists():
        return {}
    return dict(json.loads(COMMENTS_FILE.read_text(encoding="utf-8"))["done"])


def mark_commented(job_id: int) -> None:
    done = _done()
    done.setdefault(str(int(job_id)), int(time.time()))
    _write(COMMENTS_FILE, {"done": done})


def comment_tasks(db, now: float | None = None) -> list[dict]:
    """Bài Facebook không có link trong lời, lên trong COMMENT_DAYS ngày, có địa chỉ bài, chưa bình luận. Mới nhất trước."""
    channels = [channel for channel in FACEBOOK if channel_prefs.link_on(channel, db)]
    if not links_on(db) or not channels:
        return []
    moment, pages, done = int(now or time.time()), _pages(), _done()
    jobs = (
        db.query(Job)
        .filter(Job.platform == "buffer", Job.status == JobStatus.DONE, Job.target_page.in_(channels),
                Job.post_url.isnot(None), Job.schedule_ts > moment - COMMENT_DAYS * 86400, Job.schedule_ts <= moment)
        .order_by(Job.schedule_ts.desc())
        .all()
    )
    return [
        {"job_id": job.id, "post": job.post_url, "at": job.schedule_ts, "page": FACEBOOK[job.target_page],
         "text": f"Món trong video, xem giá và tiền hoàn ở đây nha: {page_url(job.viral_material_id)}"}
        for job in jobs
        if str(job.viral_material_id) in pages and str(job.id) not in done
        and page_url(job.viral_material_id) not in (job.caption or "")
        and str(job.post_url).startswith("https://")
    ][:COMMENT_MAX]


def comments_page(tasks: list[dict], sig: str) -> str:
    """Trang việc cho Muse: mở từng bài, dán câu bình luận, bấm «Đã bình luận»."""
    items = "".join(
        f'<li><p><b>{escape(NAMES[t["page"]])}</b> · {datetime.fromtimestamp(t["at"], ICT):%H:%M %d/%m}</p>'
        f'<p><a href="{escape(t["post"])}" target="_blank" rel="noopener">Mở bài viết</a></p>'
        f'<textarea readonly rows="2" aria-label="Câu bình luận">{escape(t["text"])}</textarea>'
        f'<form method="post" action="/buffer-media/comments/{escape(sig)}/{t["job_id"]}">'
        '<button type="submit">Đã bình luận</button></form></li>' for t in tasks)
    body = (f"<p>Với từng bài: mở bài, bình luận đúng câu trong khung bằng tên Trang, rồi bấm «Đã bình luận». "
            f"Mỗi bài một bình luận.</p><ol>{items}</ol>" if tasks else "<p role=\"status\">Không còn bài nào cần bình luận.</p>")
    return f"""<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Bài cần bình luận: {len(tasks)}</title><style>
body{{font:17px/1.5 system-ui,sans-serif;background:#e6f2ea;color:#12304a;margin:0;padding:20px}}
main{{max-width:720px;margin:auto}}ol{{padding:0;list-style:none;display:grid;gap:14px}}
li{{background:#f7fcf9;border:1px solid #b9d9c6;border-radius:12px;padding:14px}}li p{{margin:0 0 8px}}
textarea{{width:100%;box-sizing:border-box;font:inherit;padding:8px;border:1px solid #b9d9c6;border-radius:8px}}
button{{font:600 16px system-ui,sans-serif;margin-top:8px;padding:11px 22px;border:0;border-radius:10px;background:#17693f;color:#fff;cursor:pointer}}
</style></head><body><main><h1>Bài cần bình luận: {len(tasks)}</h1>{body}</main></body></html>"""

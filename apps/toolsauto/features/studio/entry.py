"""
Cửa vào Studio (ADR-061): file từ bên ngoài → ``inbox/`` → bắt đầu một flow.

- ``take_reup``: hệ cũ tải + chống trùng xong một video reup; kênh đích đã chuyển sang Studio
  (``studio_channels.take_reup``) thì Studio nhận. Gọi qua hook ``studio.take_reup`` (ADR-007).
- ``accept_file``: upload web. Không chọn kênh = **đăng tay** (PLAN-113): duyệt xong không sang Buffer, anh tải
  video về đăng rồi bấm «Đã đăng» (``mark_posted``).
- ``take_links``: video chọn trên trang «Lấy từ TikTok» → flow ``link`` (tải → như reup).
- ``scan_inbox``: hộp thư Drive ``<DRIVE_ROOT_DIR>/Studio/Inbox/<tên kênh>/`` — worker làn light
  quét định kỳ. Thư mục ``_Kho`` = nguyên liệu (logo, intro, nhạc), không thành dự án.
- ``approve`` / ``reject``: cổng duyệt tay (web, Telegram). Duyệt → flow ``publish`` → Buffer; các bản cùng nhóm
  biến thể chưa sang Buffer thành REJECTED.

File luôn được **chuyển** vào ``inbox/`` trước khi xếp việc: lần quét sau không thấy lại nó, và
intake (``move``) dọn nó sau khi đưa vào kho.
"""
from __future__ import annotations

import logging
import re
import shutil
import time
import unicodedata
import uuid
from pathlib import Path
from typing import BinaryIO

from sqlalchemy.orm import Session

from toolsauto.core.database.models import StudioAsset, StudioChannel, StudioProject, StudioTask, StudioTemplate
from toolsauto.core.storage import offsite
from toolsauto.features.studio import paths, pipeline, source, store
from toolsauto.features.studio.contracts import ProjectStatus, Stage, TaskStatus
from toolsauto.features.studio.intake import kind_for
from toolsauto.features.studio.remake import plan as remake_plan

logger = logging.getLogger(__name__)

BRAND_FOLDER = "_Kho"
INBOX_MIN_AGE_SEC = 120  # Drive còn đang đồng bộ thì file chưa đủ — chờ file đứng yên 2 phút
_HANDLE_RE = re.compile(r"/@([A-Za-z0-9._-]+)")
_PLATFORM_CREDIT = {"douyin.com": "Douyin", "tiktok.com": "TikTok", "youtube.com": "YouTube", "facebook.com": "Facebook"}


def credit_from_url(url: str | None) -> str | None:
    """``…tiktok.com/@abc/video/1`` → ``@abc``; không có handle → tên nền tảng; không rõ → None."""
    url = str(url or "")
    m = _HANDLE_RE.search(url)
    if m:
        return f"@{m.group(1)}"
    return next((name for domain, name in _PLATFORM_CREDIT.items() if domain in url), None)


def _park(src: Path, prefix: str) -> Path:
    dest = paths.inbox_dir() / f"{prefix}-{uuid.uuid4().hex[:10]}{src.suffix.lower()}"
    shutil.move(str(src), dest)
    return dest


def take_reup(
    db: Session,
    *,
    channel_ids: list[str],
    path: str,
    url: str | None = None,
    title: str | None = None,
    material_id: int | None = None,
) -> bool:
    """
    ``True`` = Studio đã nhận (file đã chuyển đi, hệ cũ dừng xử lý material này).

    Chỉ nhận video có **đúng một** kênh đích và kênh đó bật ``take_reup``: video nhắm nhiều kênh vẫn
    đi đường cũ để không kênh nào bị bỏ sót.
    """
    ids = {str(x).strip() for x in channel_ids or [] if str(x or "").strip()}
    if len(ids) != 1 or not Path(path).is_file():
        return False
    channel = db.query(StudioChannel).filter(
        StudioChannel.buffer_channel_id == next(iter(ids)),
        StudioChannel.take_reup.is_(True),
        StudioChannel.active.is_(True),
    ).first()
    if channel is None:
        return False
    parked = _park(Path(path), f"reup{material_id or 0}")
    pipeline.start(db, "reup", payload={
        "path": str(parked), "origin": "reup", "move": True, "channel_id": channel.id,
        "source_url": url, "credit": credit_from_url(url), "title": title, "viral_material_id": material_id,
    })
    logger.info("[STUDIO] nhận reup material #%s cho kênh %s", material_id, channel.name)
    return True


def accept_audio_doc(
    db: Session,
    stream: BinaryIO,
    filename: str,
    *,
    channel_id: int | None = None,
    title: str = "",
    language: str = "",
) -> StudioTask:
    """
    ADR-064: upload MP3/WAV/M4A → flow ``audio_doc`` (intake → analyze → doc_plan).
    ``language``: mã ngôn ngữ audio cho Whisper (PLAN-157); trống / ``auto`` = tự nhận.
    Không tự render; người gắn ảnh + quyền rồi gọi ``queue_doc_preview``.
    """
    suffix = Path(filename or "").suffix.lower()
    if kind_for(Path(f"x{suffix}")) != "audio":
        raise ValueError(f"audio_doc chỉ nhận audio, nhận {suffix or '(không đuôi)'}")
    dest = paths.inbox_dir() / f"audiodoc-{uuid.uuid4().hex[:10]}{suffix}"
    with dest.open("wb") as out:
        shutil.copyfileobj(stream, out, length=1024 * 1024)
    payload: dict = {
        "path": str(dest),
        "origin": "upload",
        "move": True,
        "kind": "audio",
        "title": (title or Path(filename).stem)[:200],
    }
    if channel_id is not None:
        payload["channel_id"] = channel_id
    lang = (language or "").strip().lower()
    if lang and lang != "auto":
        payload["language"] = lang[:8]
    return pipeline.start(db, "audio_doc", payload=payload)


def queue_doc_preview(db: Session, project_id: int, *, require_rights: bool = True) -> dict:
    """Chuẩn bị spec documentary rồi xếp flow ``doc_preview`` (chỉ bước render)."""
    from toolsauto.features.studio.doc import service as doc_service

    prepared = doc_service.prepare_preview(db, project_id, require_rights=require_rights)
    task = pipeline.start(db, "doc_preview", project_id=project_id, payload={"doc_preview": True})
    return {**prepared, "task_id": task.id}


def accept_file(
    db: Session,
    stream: BinaryIO,
    filename: str,
    *,
    channel_id: int | None = None,
    template_id: int | None = None,
    brand: bool = False,
    collected: bool = False,
    credit: str = "",
    has_text: bool = False,
    techniques: dict | None = None,
) -> StudioTask:
    """
    Upload web: ghi luồng vào ``inbox/`` rồi bắt đầu flow ``upload`` (hoặc ``brand``).

    ``collected``: video sưu tầm (của người khác) → origin ``reup``: ghi nguồn ``credit``, không lật / biến thể
    (ADR-061 mục 11). ``has_text``: video đã có chữ / phụ đề sẵn → không đốt thêm phụ đề. Không có kênh = đăng tay.
    ``techniques``: ô tick kỹ thuật (PLAN-116) — xem ``technique_params``.
    """
    suffix = Path(filename or "").suffix.lower()
    if kind_for(Path(f"x{suffix}")) is None:
        raise ValueError(f"không nhận loại file {suffix or '(không đuôi)'}")
    params = technique_params(db, techniques, collected=collected) if not brand else {}
    if has_text:
        params["subtitles"] = False
    dest = paths.inbox_dir() / f"upload-{uuid.uuid4().hex[:10]}{suffix}"
    with dest.open("wb") as out:
        shutil.copyfileobj(stream, out, length=1024 * 1024)
    origin = "brand" if brand else ("reup" if collected else "upload")
    payload: dict = {"path": str(dest), "origin": origin, "move": True, "title": Path(filename).stem[:200]}
    if not brand:
        payload.update(channel_id=channel_id, template_id=template_id)
        if credit.strip():
            payload["credit"] = credit.strip()[:120]
        if params:
            payload["params"] = params
    return pipeline.start(db, "brand" if brand else "upload", payload=payload)


def start_remake(
    db: Session, *, character: str, outfit: str, setting: str = "", keep_audio: bool = True, channel_id: int | None = None,
    url: str = "", stream: BinaryIO | None = None, filename: str = "",
) -> StudioTask:
    """«Tạo lại bằng Muse» (PLAN-285): video mẫu là file tải lên hoặc link (``source.one_video``). Kết quả là video mới nên không ghi nguồn,
    không nghe lời thoại (``analyze``, ``listen``), không phụ đề; có caption AI rồi chờ duyệt như mọi video."""
    if character not in remake_plan.CHARACTERS or outfit not in remake_plan.OUTFITS:
        raise ValueError("chọn nhân vật và trang phục trong danh sách")
    if channel_id is not None and db.get(StudioChannel, channel_id) is None:
        raise ValueError(f"không có kênh #{channel_id}")
    payload: dict = {
        "origin": "upload", "channel_id": channel_id, "params": {"subtitles": False}, "analyze": ["probe", "silences", "scenes"], "listen": False,
        "remake": {"character": character, "outfit": outfit, "setting": " ".join(setting.split())[:120], "keep_audio": bool(keep_audio)},
    }
    url = url.strip()
    if stream is None:
        platform = source.one_video(url)
        if platform is None:
            raise ValueError("cần link một video TikTok, YouTube Shorts hoặc Facebook Reels, hoặc chọn file trên máy")
        return pipeline.start(db, "remake_link", payload={**payload, "url": url, "title": f"Tạo lại từ {platform}"})
    suffix = Path(filename or "").suffix.lower()
    if kind_for(Path(f"x{suffix}")) != "video":
        raise ValueError(f"cần file video, không nhận {suffix or '(không đuôi)'}")
    dest = paths.inbox_dir() / f"mau-{uuid.uuid4().hex[:10]}{suffix}"
    with dest.open("wb") as out:
        shutil.copyfileobj(stream, out, length=1024 * 1024)
    return pipeline.start(db, "remake", payload={**payload, "path": str(dest), "title": Path(filename).stem[:200]})


MAX_LINKS = source.MAX_SCAN


def technique_params(db: Session, raw: dict | None, *, collected: bool) -> dict:
    """
    Ô tick kỹ thuật trên web (PLAN-116) → ``params`` ghi đè mẫu. Chỉ nhận khoá đã biết, đúng kiểu:
    ``subtitles``, ``dub`` (lồng tiếng Việt), ``vieneu_voice``, ``hook``, ``music_asset_id`` (+ ``music_volume``),
    ``mirror``, ``lut``. Video sưu tầm (``collected``): không nhận lật / LUT (ADR-061 mục 11).
    """
    raw = raw or {}
    params: dict = {}
    if "subtitles" in raw:
        params["subtitles"] = bool(raw["subtitles"])
    if raw.get("dub"):
        params.update(dub=True, dub_lang="vi")
        voice = unicodedata.normalize("NFC", str(raw.get("vieneu_voice") or "")).strip()[:64]
        if voice:
            params["vieneu_voice"] = voice
    hook = str(raw.get("hook") or "").strip()[:120]
    if hook:
        params["hook"] = hook
    if raw.get("music_asset_id"):
        music = db.get(StudioAsset, int(raw["music_asset_id"]))
        if music is None or music.kind != "audio":
            raise ValueError(f"nhạc nền #{raw['music_asset_id']} không phải file nhạc trong kho")
        if not music.has_audio:
            raise ValueError(f"nhạc nền #{music.id} chưa phân tích xong (hoặc không có tiếng) — chờ chút rồi gửi lại")
        params["music_asset_id"] = music.id
        params["music_volume"] = min(1.0, max(0.0, float(raw.get("music_volume") or 0.12)))
    mirror = raw.get("mirror") in (True, "on")
    lut = str(raw.get("lut") or "").strip()
    if mirror:
        params["mirror"] = "on"
    if lut:
        if lut not in paths.lut_names():
            raise ValueError(f"không có tông màu «{lut}» trong storage/media/luts")
        params["lut"] = lut
    return params


def take_links(
    db: Session,
    items: list[dict],
    *,
    channel_id: int | None = None,
    template_id: int | None = None,
    techniques: dict | None = None,
) -> list[StudioTask]:
    """
    Video chọn từ trang «Lấy từ TikTok» → mỗi video một flow ``link``. Là video sưu tầm (origin ``reup``, ghi nguồn
    ``@kênh`` từ link) → không lật / LUT / biến thể (ADR-061 mục 11). ``channel_id`` None = đăng tay.
    ``techniques``: ô tick kỹ thuật chung cả lô (``technique_params``).
    """
    if channel_id is not None and db.get(StudioChannel, channel_id) is None:
        raise ValueError(f"không có kênh #{channel_id}")
    if template_id is not None and db.get(StudioTemplate, template_id) is None:
        raise ValueError(f"không có mẫu #{template_id}")
    picked: dict[str, str] = {}
    for it in items or []:
        url = str((it or {}).get("url") or "").strip()
        if url and source.is_tiktok(url) and url not in picked:
            picked[url] = str(it.get("title") or "").strip()[:200]
    if not picked:
        raise ValueError("chưa chọn video TikTok nào")
    if len(picked) > MAX_LINKS:
        raise ValueError(f"tối đa {MAX_LINKS} video mỗi lần")
    params = technique_params(db, techniques, collected=True)
    tasks = []
    for url, title in picked.items():
        payload = {"url": url, "origin": "reup", "credit": credit_from_url(url), "title": title or None,
                   "channel_id": channel_id, "template_id": template_id}
        if params:
            payload["params"] = params
        tasks.append(pipeline.start(db, "link", payload=payload))
    logger.info("[STUDIO] nhận %s link TikTok%s", len(tasks), "" if channel_id else " (đăng tay)")
    return tasks


def taken_urls(db: Session, urls: list[str]) -> set[str]:
    """Link đã có trong kho Studio hoặc đang chờ tải — trang chọn đánh dấu «đã lấy»."""
    urls = [u for u in urls if u]
    if not urls:
        return set()
    have = {u for (u,) in db.query(StudioAsset.source_url).filter(StudioAsset.source_url.in_(urls))}
    waiting = db.query(StudioTask.payload).filter(
        StudioTask.flow == "link", StudioTask.stage == Stage.FETCH.value,
        StudioTask.status.in_([TaskStatus.QUEUED.value, TaskStatus.RUNNING.value]),
    )
    for (payload,) in waiting:
        if (payload or {}).get("url") in urls:
            have.add(payload["url"])
    return have


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").strip().casefold()


def accept_local_file(db: Session, path: str, filename: str, *, channel_hint: str = "") -> dict:
    """
    File đã nằm trên máy (Telegram tải về) → hộp thư → flow ``upload``. ``channel_hint`` (chữ kèm theo
    file) khớp tên / id kênh thì gắn kênh; không khớp thì để trống, gắn trên web trước khi duyệt.
    """
    src = Path(path)
    if kind_for(Path(f"x{Path(filename).suffix}")) != "video":
        raise ValueError(f"Studio chỉ nhận video ({filename})")
    channels = db.query(StudioChannel).filter(StudioChannel.active.is_(True)).all()
    channel = _channel_for_folder(channels, channel_hint) if channel_hint.strip() else None
    parked = _park(src, "tg")
    payload = {"path": str(parked), "origin": "upload", "move": True, "title": Path(filename).stem[:200]}
    if channel is not None:
        payload["channel_id"] = channel.id
    task = pipeline.start(db, "upload", payload=payload)
    note = f" · kênh {channel.name}" if channel else " · đăng tay (muốn gửi Buffer: ghi tên kênh kèm file)"
    return {"task_id": task.id, "note": note}


def _channel_for_folder(channels: list[StudioChannel], name: str) -> StudioChannel | None:
    """Tên thư mục = tên kênh (không phân biệt hoa thường, NFC/NFD) hoặc id kênh Buffer."""
    key = _fold(name)
    return next((c for c in channels if key in (_fold(c.name), _fold(c.buffer_channel_id))), None)


def scan_inbox(db: Session, *, root: Path | None = None, now: float | None = None) -> int:
    """Một lượt quét hộp thư Drive. Trả số file đã nhận. Drive tắt / chưa gắn → 0."""
    root = root if root is not None else offsite.get_root()
    inbox = Path(root) / "Studio" / "Inbox" if root else None
    if inbox is None or not inbox.is_dir():
        return 0
    now = time.time() if now is None else now
    channels = db.query(StudioChannel).filter(StudioChannel.active.is_(True)).all()
    taken = 0
    for folder in sorted(p for p in inbox.iterdir() if p.is_dir()):
        brand = folder.name == BRAND_FOLDER
        channel = None if brand else _channel_for_folder(channels, folder.name)
        if not brand and channel is None:
            continue
        for f in sorted(folder.iterdir()):
            if not f.is_file() or f.name.startswith((".", "~")) or kind_for(f) is None:
                continue
            try:
                if now - f.stat().st_mtime < INBOX_MIN_AGE_SEC:
                    continue
                parked = _park(f, "drive")
            except OSError as exc:  # Drive đang khoá file / mất kết nối: lượt sau thử lại
                logger.warning("[STUDIO] hộp thư: chưa lấy được %s: %s", f.name, exc)
                continue
            payload = {"path": str(parked), "origin": "brand" if brand else "upload", "move": True, "title": f.stem[:200]}
            if channel is not None:
                payload["channel_id"] = channel.id
            pipeline.start(db, "brand" if brand else "upload", payload=payload)
            taken += 1
    if taken:
        logger.info("[STUDIO] hộp thư Drive: nhận %s file", taken)
    return taken


class ReviewError(ValueError):
    """Duyệt / bỏ không hợp lệ — thông điệp đưa thẳng cho người duyệt."""


def _reviewable(db: Session, project_id: int) -> StudioProject:
    project = db.get(StudioProject, project_id)
    if project is None:
        raise ReviewError(f"không có dự án #{project_id}")
    if project.status != ProjectStatus.REVIEW:
        raise ReviewError(f"dự án #{project_id} đang {project.status}, không ở chờ duyệt")
    return project


def approve(
    db: Session, project_id: int, *, caption: str | None = None, hashtags: list[str] | None = None,
) -> StudioTask:
    """Duyệt (sửa caption / hashtag cùng lúc nếu có) → APPROVED → flow ``publish``."""
    project = _reviewable(db, project_id)
    if caption is not None:
        project.caption = caption.strip()
    if hashtags is not None:
        project.hashtags = [t if t.startswith("#") else f"#{t}" for t in (x.strip() for x in hashtags) if t]
    if not (project.caption or "").strip():
        raise ReviewError("chưa có caption — viết caption rồi duyệt")
    project.status = ProjectStatus.APPROVED
    project.approved_at = int(time.time())
    # A/B: chọn 1 bản là xong nhóm — bản khác chưa sang Buffer thành REJECTED (không đăng trùng lên kênh).
    _root, members = store.group_of(db, project)
    for other in members:
        if other.id != project.id and other.status not in (ProjectStatus.APPROVED, ProjectStatus.SCHEDULED, ProjectStatus.POSTED):
            other.status = ProjectStatus.REJECTED
            other.error = f"đã chọn bản #{project.id}"
    db.commit()
    return pipeline.start(db, "publish", project_id=project.id)


def mark_posted(db: Session, project_id: int) -> StudioProject:
    """Video đăng tay (không kênh Buffer) đã duyệt → anh đăng xong bấm «Đã đăng» → POSTED."""
    project = db.get(StudioProject, project_id)
    if project is None:
        raise ReviewError(f"không có dự án #{project_id}")
    if project.channel_id:
        raise ReviewError("dự án có kênh Buffer — trạng thái đăng do Buffer báo về")
    if project.status != ProjectStatus.APPROVED:
        raise ReviewError(f"dự án #{project_id} đang {project.status}, chỉ đánh dấu được video đã duyệt")
    project.status = ProjectStatus.POSTED
    db.commit()
    return project


def reject(db: Session, project_id: int, *, reason: str = "") -> StudioProject:
    project = _reviewable(db, project_id)
    project.status = ProjectStatus.REJECTED
    project.error = (reason or "").strip()[:500] or None
    db.commit()
    return project


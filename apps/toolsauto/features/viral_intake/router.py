from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, FileResponse
from sqlalchemy.orm import Session
import logging
import time
from toolsauto.constants import ViralStatus
from toolsauto.core.database.core import SessionLocal, get_db
from toolsauto.core.database.models import ViralMaterial
from toolsauto.utils.htmx import htmx_toast_response
from toolsauto.main_templates import templates
from toolsauto.features.viral_intake.service import ViralService


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/viral", tags=["viral"])

# HX-Trigger báo cho trang biết pipeline đã được đẩy xuống nền → bật polling nhẹ tới khi hết PROCESSING.
_BG_STARTED_TRIGGERS = {"refreshViralTable": True, "viralBackgroundStarted": True}

# Viết caption (ADR-021) KHÔNG đổi status material sang PROCESSING, nên polling của
# ``viralBackgroundStarted`` sẽ tự tắt ngay nhịp đầu (nó dừng khi bảng hết PROCESSING).
# Dùng lại ``viralSourcesScanStarted`` — trang làm mới thêm ở 20s/60s/120s, đúng khoảng
# thời gian Whisper + LLM chạy xong. Xem app_viral.html.
_CAPTION_TRIGGERS = {"refreshViralTable": True, "viralSourcesScanStarted": True}


def _process_material_in_background(material_id: int) -> None:
    """
    Chạy pipeline nặng (yt-dlp + ffmpeg) ngoài request.
    Mở session riêng vì session của request đã đóng khi response trả về.
    Lỗi không được nuốt im lặng: log đầy đủ stack.
    """
    try:
        with SessionLocal() as db:
            ok, msg = ViralService.process_material(db, material_id)
            logger.info("[VIRAL][bg] material #%s ok=%s — %s", material_id, ok, msg)
    except Exception:
        logger.exception("[VIRAL][bg] Lỗi xử lý nền material #%s", material_id)


def _generate_caption_in_background(material_id: int, style: str | None = None) -> None:
    """
    ADR-021 mục 4: AI viết caption (Whisper + LLM) mất hàng chục giây tới vài phút → ngoài request.
    Session riêng như _process_material_in_background; lỗi log đủ stack, không nuốt im lặng.
    """
    try:
        with SessionLocal() as db:
            ok, msg = ViralService.generate_caption_for_material(db, material_id, style=style)
            logger.info(
                "[VIRAL][caption][bg] material #%s style=%s ok=%s — %s",
                material_id, style, ok, msg,
            )
    except Exception:
        logger.exception("[VIRAL][caption][bg] Lỗi viết caption nền material #%s", material_id)


def _process_new_batch_in_background(limit: int) -> None:
    """Như trên, cho lô NEW (process_new_batch tự clamp limit)."""
    try:
        with SessionLocal() as db:
            ok, fail, msg = ViralService.process_new_batch(db, limit=limit)
            logger.info("[VIRAL][bg] batch limit=%s ok=%s fail=%s — %s", limit, ok, fail, msg)
    except Exception:
        logger.exception("[VIRAL][bg] Lỗi xử lý nền lô NEW (limit=%s)", limit)


def _accept_material(
    db: Session, background: BackgroundTasks, material_id: int
) -> HTMLResponse:
    """Kiểm tra đồng bộ (toast lỗi ngay nếu không hợp lệ), hợp lệ thì đẩy pipeline xuống nền."""
    reason = ViralService.check_processable(db, material_id)
    if reason:
        return htmx_toast_response(
            reason, type="error", extra_triggers={"refreshViralTable": True}
        )
    background.add_task(_process_material_in_background, material_id)
    return htmx_toast_response(
        f"Đã nhận #{material_id}, đang xử lý nền (tải + reup)… bảng tự làm mới khi xong.",
        type="success",
        extra_triggers=_BG_STARTED_TRIGGERS,
    )


def _render_viral_tbody(request: Request, db: Session, scan_message: str | None = None) -> str:
    data = ViralService.get_viral_table_data(db)
    now = int(time.time())
    parts = []
    if scan_message:
        parts.append(
            f'<tr class="bg-green-50 border-b">'
            f'<td colspan="7" class="p-3 text-sm text-green-800">{scan_message}</td></tr>'
        )
    if data["total_count"] > 0:
        showing = len(data["materials"])
        parts.append(
            f'<tr class="bg-gray-50 border-b"><td colspan="7" class="p-2 text-xs text-gray-500">'
            f'Hiển thị {showing} / {data["total_count"]} video (sắp theo views giảm dần, tối đa {ViralService.VIRAL_TABLE_LIMIT})'
            f'</td></tr>'
        )
    reup_by_id = data.get("reup_by_id") or {}
    for item in data["materials"]:
        acc_name = data["accounts"].get(item.scraped_by_account_id, "—")
        parts.append(
            templates.get_template("fragments/viral_row.html").render(
                {
                    "request": request,
                    "item": item,
                    "account_name": acc_name,
                    "now": now,
                    "has_reup": bool(reup_by_id.get(item.id)),
                }
            )
        )
    if not parts:
        parts.append(
            '<tr><td colspan="7" class="p-4 text-center text-sm text-gray-500">Chưa có video viral nào.</td></tr>'
        )
    return "".join(parts)


@router.get("/table", response_class=HTMLResponse)
def get_viral_table(request: Request, db: Session = Depends(get_db)):
    return HTMLResponse(content=_render_viral_tbody(request, db))


@router.post("/force-scan", response_class=HTMLResponse)
def force_scan(request: Request, db: Session = Depends(get_db)):
    _, _, msg = ViralService.force_scan(db)
    toast_type = "error" if msg.startswith("❌") else "success"
    return htmx_toast_response(
        msg, type=toast_type, extra_triggers={"refreshViralTable": True}
    )


@router.post("/process-new", response_class=HTMLResponse)
def process_new(
    background: BackgroundTasks, limit: int = Form(3), db: Session = Depends(get_db)
):
    """Manual Smart bridge: download/reup/queue up to N NEW materials — chạy nền, trả toast ngay."""
    if not ViralService.ffmpeg_available():
        return htmx_toast_response(
            "Thiếu ffmpeg/ffprobe trên PATH — không thể reup. Cài rồi thử lại.",
            type="error",
        )
    new_count = (
        db.query(ViralMaterial).filter(ViralMaterial.status == ViralStatus.NEW).count()
    )
    if new_count == 0:
        return htmx_toast_response(
            "Không còn video mới (NEW) để xử lý.",
            type="error",
            extra_triggers={"refreshViralTable": True},
        )
    background.add_task(_process_new_batch_in_background, limit)
    return htmx_toast_response(
        f"Đã nhận, đang xử lý nền tối đa {limit} video NEW… bảng tự làm mới khi xong.",
        type="success",
        extra_triggers=_BG_STARTED_TRIGGERS,
    )


@router.post("/add-link", response_class=HTMLResponse)
def add_link(
    background: BackgroundTasks,
    url: str = Form(...),
    target_page: str = Form(""),
    process_now: bool = Form(False),
    db: Session = Depends(get_db),
):
    """Dán tay 1 link TikTok/YouTube/Facebook/Instagram (ADR-017) → material NEW; tuỳ chọn xử lý nền ngay."""
    ok, msg, material_id = ViralService.add_material_from_url(db, url, target_page=target_page)
    if not ok:
        return htmx_toast_response(msg, type="error", extra_triggers={"refreshViralTable": True})
    if process_now:
        reason = ViralService.check_processable(db, material_id)
        if reason:
            return htmx_toast_response(
                f"{msg} — chưa xử lý: {reason}", type="error",
                extra_triggers={"refreshViralTable": True},
            )
        background.add_task(_process_material_in_background, material_id)
        return htmx_toast_response(
            f"{msg}, đang xử lý nền (tải + reup)… bảng tự làm mới khi xong.",
            type="success",
            extra_triggers=_BG_STARTED_TRIGGERS,
        )
    return htmx_toast_response(msg, type="success", extra_triggers={"refreshViralTable": True})


# ── Nguồn tự động (ADR-019) ──────────────────────────────────────────────────
# SourceService do backend làm song song theo hợp đồng ADR-019 mục 2 → import lười trong hàm
# để router (và test UI) không chết khi sources.py chưa có.

_SOURCES_TRIGGERS = {"refreshViralSources": True}
# Quét nền: làm mới cả bảng nguồn (last_scanned_at) lẫn bảng video (material NEW mới).
# viralSourcesScanStarted: trang tự làm mới thêm vài nhịp vì quét yt-dlp kéo dài hơn 1 request.
_SOURCES_SCAN_TRIGGERS = {
    "refreshViralSources": True,
    "refreshViralTable": True,
    "viralSourcesScanStarted": True,
}


def _source_service():
    from toolsauto.features.viral_intake.sources import SourceService

    return SourceService


def _sources_error_toast(action: str, exc: Exception) -> HTMLResponse:
    logger.exception("[VIRAL][sources] Lỗi %s", action)
    return htmx_toast_response(
        f"Lỗi {action}: {exc}", type="error", extra_triggers=_SOURCES_TRIGGERS
    )


def _ago_label(ts, now: int | None = None) -> str:
    """Epoch (int/float) hoặc datetime → 'x phút trước'. None → 'Chưa quét'."""
    if not ts:
        return "Chưa quét"
    if hasattr(ts, "timestamp"):
        ts = ts.timestamp()
    diff = max(0, int((now or time.time()) - ts))
    if diff < 60:
        return f"{diff} giây trước"
    if diff < 3600:
        return f"{diff // 60} phút trước"
    if diff < 86400:
        return f"{diff // 3600} giờ trước"
    return f"{diff // 86400} ngày trước"


def _parse_target_pages(raw: str) -> list[str]:
    """
    Textarea "Page đích" → danh sách URL: mỗi dòng một Page, bỏ khoảng trắng thừa,
    bỏ dòng rỗng, bỏ trùng nhưng GIỮ thứ tự người dùng gõ (ADR-020 mục 6).
    """
    pages: list[str] = []
    for line in (raw or "").splitlines():
        page = line.strip()
        if page and page not in pages:
            pages.append(page)
    return pages


def _scan_source_in_background(source_id: int) -> None:
    """Quét 1 nguồn ngoài request; session riêng như _process_material_in_background."""
    try:
        with SessionLocal() as db:
            svc = _source_service()
            source = next((s for s in svc.list_sources(db) if s.id == source_id), None)
            if source is None:
                logger.warning("[VIRAL][sources][bg] Không tìm thấy nguồn #%s", source_id)
                return
            found, skipped, error = svc.scan_source(db, source)
            logger.info(
                "[VIRAL][sources][bg] nguồn #%s found=%s skipped=%s error=%s",
                source_id, found, skipped, error,
            )
    except Exception:
        logger.exception("[VIRAL][sources][bg] Lỗi quét nền nguồn #%s", source_id)


def _scan_all_sources_in_background() -> None:
    try:
        with SessionLocal() as db:
            res = _source_service().scan_all(db, only_due=False)
            logger.info("[VIRAL][sources][bg] scan_all → %s", res)
    except Exception:
        logger.exception("[VIRAL][sources][bg] Lỗi quét nền tất cả nguồn")


@router.get("/sources", response_class=HTMLResponse)
def list_sources(request: Request, db: Session = Depends(get_db)):
    """Fragment htmx: bảng nguồn. Vỏ trang là `GET /app/viral/sources`
    (`apps/toolsauto/platform/dashboard_shell/router.py:app_viral_sources`, ADR-025)."""
    try:
        sources = _source_service().list_sources(db)
    except Exception:
        logger.exception("[VIRAL][sources] Lỗi liệt kê nguồn")
        sources = []
    html = templates.get_template("fragments/viral_sources.html").render(
        {"request": request, "sources": sources, "ago": _ago_label}
    )
    return HTMLResponse(content=html)


@router.post("/sources/add", response_class=HTMLResponse)
def add_source(
    url: str = Form(...),
    min_views: Optional[int] = Form(None),
    max_videos: Optional[int] = Form(None),
    target_page: str = Form(""),
    target_pages: str = Form(""),
    db: Session = Depends(get_db),
):
    """
    Thêm kênh TikTok / YouTube làm nguồn quét tự động (ADR-019).

    Ô "Page đích" nay là textarea nhiều dòng (ADR-020 mục 6). Form cũ chỉ gửi
    ``target_page`` vẫn chạy y như trước: chỉ khi textarea có dòng thì mới truyền
    ``target_pages`` xuống service.
    """
    pages = _parse_target_pages(target_pages)
    kwargs: dict = {
        "min_views": min_views,
        "max_videos": max_videos,
        "target_page": target_page.strip() or None,
    }
    if pages:
        kwargs["target_pages"] = pages
    try:
        ok, msg, _source_id = _source_service().add_source(db, url, **kwargs)
    except Exception as exc:
        return _sources_error_toast("thêm nguồn", exc)
    if ok and pages:
        msg = f"{msg} ({len(pages)} Page đích)"
    return htmx_toast_response(
        msg, type="success" if ok else "error", extra_triggers=_SOURCES_TRIGGERS
    )


@router.post("/sources/{source_id}/update", response_class=HTMLResponse)
def update_source(
    source_id: int,
    min_views: str = Form(""),
    max_videos: str = Form(""),
    target_pages: str = Form(""),
    db: Session = Depends(get_db),
):
    """
    Sửa tại chỗ Min views / Max video / Page đích của một nguồn (ADR-026).

    Ba trường nhận kiểu ``str`` chứ không phải ``Optional[int]``: số sai phải ra **toast đỏ
    tiếng Việt** từ service (ADR-026 mục 3), chứ không phải 422 JSON của FastAPI. Ô để trống
    ⇒ về mặc định chung, không phải giữ số cũ.
    """
    try:
        ok, msg = _source_service().update_source(
            db,
            source_id,
            min_views=min_views,
            max_videos=max_videos,
            target_pages=_parse_target_pages(target_pages),
        )
    except Exception as exc:
        return _sources_error_toast("sửa nguồn", exc)
    return htmx_toast_response(
        msg, type="success" if ok else "error", extra_triggers=_SOURCES_TRIGGERS
    )


@router.post("/sources/scan-all", response_class=HTMLResponse)
def scan_all_sources(background: BackgroundTasks):
    background.add_task(_scan_all_sources_in_background)
    return htmx_toast_response(
        "Đang quét nền tất cả nguồn đang bật… bảng tự làm mới khi xong.",
        type="success",
        extra_triggers=_SOURCES_SCAN_TRIGGERS,
    )


@router.post("/sources/{source_id}/toggle", response_class=HTMLResponse)
def toggle_source(source_id: int, enabled: bool = Form(False), db: Session = Depends(get_db)):
    try:
        ok = _source_service().set_enabled(db, source_id, enabled)
    except Exception as exc:
        return _sources_error_toast(f"bật/tắt nguồn #{source_id}", exc)
    if not ok:
        return htmx_toast_response(
            f"Không tìm thấy nguồn #{source_id}", type="error", extra_triggers=_SOURCES_TRIGGERS
        )
    return htmx_toast_response(
        f"Nguồn #{source_id} đã {'bật' if enabled else 'tắt'}.",
        type="success",
        extra_triggers=_SOURCES_TRIGGERS,
    )


@router.post("/sources/{source_id}/delete", response_class=HTMLResponse)
def delete_source(source_id: int, db: Session = Depends(get_db)):
    try:
        ok = _source_service().delete_source(db, source_id)
    except Exception as exc:
        return _sources_error_toast(f"xoá nguồn #{source_id}", exc)
    if not ok:
        return htmx_toast_response(
            f"Không tìm thấy nguồn #{source_id}", type="error", extra_triggers=_SOURCES_TRIGGERS
        )
    return htmx_toast_response(
        f"Đã xoá nguồn #{source_id}.", type="success", extra_triggers=_SOURCES_TRIGGERS
    )


@router.post("/sources/{source_id}/scan", response_class=HTMLResponse)
def scan_source(source_id: int, background: BackgroundTasks):
    background.add_task(_scan_source_in_background, source_id)
    return htmx_toast_response(
        f"Đang quét nền nguồn #{source_id}… bảng tự làm mới khi xong.",
        type="success",
        extra_triggers=_SOURCES_SCAN_TRIGGERS,
    )


def _fetch_in_background(url: str) -> None:
    """ADR-043 — tải bản gốc (không reup) ngoài request; xong thì báo Telegram."""
    from toolsauto.core.notifier.service import NotifierService
    from toolsauto.features.viral_intake.fetch import fetch_original

    try:
        with SessionLocal() as db:
            res = fetch_original(db, url)
        if res.get("ok") and res.get("reup_token"):
            buttons = [[{
                "text": "♻️ Đưa vào reup",
                "callback_data": f"treup:{res['reup_token']}",
            }]]
            NotifierService._broadcast_with_buttons(str(res.get("msg")), buttons)
        else:
            NotifierService._broadcast(str(res.get("msg")) if res.get("ok") else "⚠️ Tải về hỏng: " + str(res.get("msg")))
        logger.info("[VIRAL][fetch] %s ok=%s", url, res.get("ok"))
    except Exception:
        logger.exception("[VIRAL][fetch] Lỗi tải về %s", url)


@router.post("/fetch", response_class=HTMLResponse)
def fetch_original_route(background: BackgroundTasks, url: str = Form(...)):
    """ADR-043 — chỉ tải bản gốc về máy để xem. Không tạo material."""
    from toolsauto.features.viral_intake.fetch import _known_host_but_not_video

    url = (url or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        return htmx_toast_response("Cần một link http(s).", type="error")
    if _known_host_but_not_video(url):
        return htmx_toast_response("Đây là link kênh / danh sách — chỉ nhận link MỘT video.", type="error")
    background.add_task(_fetch_in_background, url)
    return htmx_toast_response(
        "Đang tải bản gốc về storage/media/tai-ve/… xong sẽ báo Telegram (kèm đường dẫn).",
        type="success",
    )


@router.post("/{material_id}/process", response_class=HTMLResponse)
def process_one(
    material_id: int, background: BackgroundTasks, db: Session = Depends(get_db)
):
    return _accept_material(db, background, material_id)


@router.post("/{material_id}/retry", response_class=HTMLResponse)
def retry_one(
    material_id: int, background: BackgroundTasks, db: Session = Depends(get_db)
):
    """Alias VIP: Thử lại FAILED (cùng pipeline process)."""
    return _accept_material(db, background, material_id)


@router.post("/{material_id}/caption", response_class=HTMLResponse)
def generate_caption(
    material_id: int, background: BackgroundTasks, style: str = Form("")
):
    """
    ADR-021 mục 4: AI viết caption cho material đã có file ``_reup`` — chạy nền, trả toast ngay.

    Không kiểm tra đồng bộ gì thêm: mọi lý do từ chối (chưa có file _reup, chưa có key AI)
    đều do ``generate_caption_for_material`` quyết và ghi vào ``ai_caption_error`` để bảng
    hiện ra, tránh đôi chỗ cùng giữ một luật.
    """
    try:
        background.add_task(
            _generate_caption_in_background, material_id, style.strip() or None
        )
    except Exception as exc:
        logger.exception("[VIRAL][caption] Lỗi xếp việc viết caption material #%s", material_id)
        return htmx_toast_response(
            f"Lỗi xếp việc viết caption #{material_id}: {exc}",
            type="error",
            extra_triggers={"refreshViralTable": True},
        )
    return htmx_toast_response(
        f"Đang viết caption cho #{material_id}… bảng tự làm mới khi xong.",
        type="success",
        extra_triggers=_CAPTION_TRIGGERS,
    )


def _render_viral_settings(viral_min_views: int, viral_max_videos: int, saved: bool = False) -> str:
    msg = ' <span class="text-green-600 text-xs">Đã lưu.</span>' if saved else ''
    return (
        f'<div id="viral-settings" class="flex items-center gap-3 flex-wrap">'
        f'<label class="text-sm text-gray-600 flex items-center gap-2">'
        f'Ngưỡng view tối thiểu: '
        f'<input type="number" name="viral_min_views" value="{viral_min_views}" min="500" max="10000000" step="500" '
        f'class="w-24 border border-gray-300 rounded px-2 py-1 text-sm"> '
        f'<span class="text-gray-400 text-xs">views</span></label>'
        f'<label class="text-sm text-gray-600 flex items-center gap-2">'
        f'Số video tối đa mỗi kênh: '
        f'<input type="number" name="viral_max_videos_per_channel" value="{viral_max_videos}" min="0" max="500" '
        f'class="w-20 border border-gray-300 rounded px-2 py-1 text-sm" title="0 = lấy tối đa (cap 500)">'
        f'</label>'
        f'<button type="button" hx-post="/viral/settings" hx-include="[name=\'viral_min_views\'], [name=\'viral_max_videos_per_channel\']" '
        f'hx-target="#viral-settings" hx-swap="outerHTML" '
        f'class="text-sm bg-gray-600 hover:bg-gray-700 text-white px-3 py-1 rounded">Lưu</button>'
        f'{msg}</div>'
    )


@router.post("/settings", response_class=HTMLResponse)
def save_viral_settings(viral_min_views: int = Form(10000), viral_max_videos_per_channel: int = Form(50), db: Session = Depends(get_db)):
    res = ViralService.save_settings(db, viral_min_views, viral_max_videos_per_channel)
    return HTMLResponse(content=_render_viral_settings(res["min_views"], res["max_videos"], saved=True))


@router.post("/{material_id}/delete", response_class=HTMLResponse)
def delete_material(material_id: int, db: Session = Depends(get_db)):
    ViralService.delete_material(db, material_id)
    return HTMLResponse(content="")


@router.post("/{material_id}/clip-start", response_class=HTMLResponse)
def set_clip_start(
    material_id: int,
    background: BackgroundTasks,
    clip_start_sec: str = Form(""),
    clip_length_sec: str = Form(""),
    process_now: bool = Form(False),
    db: Session = Depends(get_db),
):
    """
    ADR-031 — đặt mốc bắt đầu cắt rồi (tuỳ chọn) tải lại và cắt luôn.

    Nhận ``str`` chứ không ``Optional[int]`` để số sai ra toast đỏ tiếng Việt từ service,
    không phải 422 JSON của FastAPI (cùng lý do ADR-026).
    """
    # Truyền `clip_length_sec` NGUYÊN VẸN: "" nghĩa là Owner xoá trắng ô ⇒ về số chung.
    # Đổi "" thành None ở đây thì service hiểu là "giữ nguyên" và ô không bao giờ xoá được.
    ok, msg = ViralService.set_clip_start(
        db, material_id, clip_start_sec or None, clip_length_sec
    )
    if ok and process_now:
        background.add_task(_process_material_in_background, material_id)
        msg = f"{msg.rsplit('—', 1)[0].strip()} — đang tải lại và cắt trong nền…"
    return htmx_toast_response(
        msg, type="success" if ok else "error", refresh_page=True,
    )


def _propose_split_in_background(material_id: int, n: int) -> None:
    """ADR-041 — tính kế hoạch chia (Whisper: chậm) ngoài request; xong thì báo Telegram."""
    from toolsauto.core.notifier.service import NotifierService
    from toolsauto.features.viral_intake.split import describe_plan, propose_split

    try:
        with SessionLocal() as db:
            res = propose_split(db, material_id, n)
        if res.get("ok"):
            NotifierService._broadcast(
                describe_plan(material_id, res["plan"]) + "\n\nDuyệt trên web: bấm ✅ Cắt."
            )
        else:
            NotifierService._broadcast("⚠️ " + str(res.get("msg")))
        logger.info("[VIRAL][bg] propose_split #%s ok=%s — %s", material_id, res.get("ok"), res.get("msg"))
    except Exception:
        logger.exception("[VIRAL][bg] Lỗi tính kế hoạch chia #%s", material_id)


def _process_parts_in_background(child_ids: list[int]) -> None:
    """ADR-041 — xử lý các phần con LẦN LƯỢT (ffmpeg song song là nghẽn máy)."""
    for cid in child_ids:
        _process_material_in_background(cid)


@router.post("/{material_id}/split/propose", response_class=HTMLResponse)
def split_propose(
    material_id: int,
    background: BackgroundTasks,
    n: str = Form("3"),
    db: Session = Depends(get_db),
):
    """ADR-041 — bước 1: tính kế hoạch chia N phần (nền), Owner duyệt sau."""
    from toolsauto.features.viral_intake.split import MAX_PARTS, MIN_PARTS

    if not str(n).isdigit() or not MIN_PARTS <= int(n) <= MAX_PARTS:
        return htmx_toast_response(f"Số phần phải từ {MIN_PARTS} tới {MAX_PARTS}.", type="error")
    mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
    if not mat:
        return htmx_toast_response("Không tìm thấy material", type="error")
    if not ViralService.find_source_path(material_id, mat.platform):
        return htmx_toast_response(
            f"#{material_id} chưa có file gốc trên máy — bấm Xử lý một lần trước.", type="error",
        )
    background.add_task(_propose_split_in_background, material_id, int(n))
    return htmx_toast_response(
        f"Đang nghe lời thoại #{material_id} để tính chỗ cắt {n} phần — mất khoảng bằng độ dài video (Whisper). "
        "Xong sẽ báo Telegram; tải lại trang để duyệt.",
        type="success",
    )


@router.post("/{material_id}/split/apply", response_class=HTMLResponse)
def split_apply(
    material_id: int,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
):
    """ADR-041 — bước 2: tạo các phần con theo kế hoạch đã duyệt rồi cắt lần lượt ở nền."""
    from toolsauto.features.viral_intake.split import apply_split

    res = apply_split(db, material_id)
    if not res.get("ok"):
        return htmx_toast_response(str(res.get("msg")), type="error")
    child_ids = [int(c) for c in res.get("child_ids") or []]
    background.add_task(_process_parts_in_background, child_ids)
    return htmx_toast_response(
        f"Đã tạo {len(child_ids)} phần từ #{material_id} — đang cắt lần lượt, mỗi phần xong sẽ báo Telegram.",
        type="success",
        refresh_page=True,
    )


@router.post("/{material_id}/posted", response_class=HTMLResponse)
def mark_posted(material_id: int, db: Session = Depends(get_db)):
    """ADR-042 — Owner đăng tay xong: POSTED, dời file cục bộ + bản Drive sang 'Đã đăng'."""
    ok, msg = ViralService.mark_posted(db, material_id)
    return htmx_toast_response(msg, type="success" if ok else "error", refresh_page=True)


@router.post("/{material_id}/unposted", response_class=HTMLResponse)
def unmark_posted(material_id: int, db: Session = Depends(get_db)):
    """ADR-042 — bấm nhầm: về READY, dời file ngược lại."""
    ok, msg = ViralService.unmark_posted(db, material_id)
    return htmx_toast_response(msg, type="success" if ok else "error", refresh_page=True)


@router.post("/{material_id}/reprocess", response_class=HTMLResponse)
def reprocess_material(
    material_id: int,
    preset: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    ok, message = ViralService.reprocess_reup(db, material_id, preset=preset)
    return htmx_toast_response(
        message,
        type="success" if ok else "error",
        refresh_page=True,
    )


@router.get("/{material_id}/frames", response_class=HTMLResponse)
def source_frames_strip(request: Request, material_id: int, db: Session = Depends(get_db)):
    """ADR-032 — dải khung hình để bấm chọn mốc cắt. Nạp theo yêu cầu, không nạp sẵn cho
    cả trăm dòng trong bảng (12 ảnh × 100 dòng = 1200 lượt tải vô ích)."""
    mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
    if not mat:
        raise HTTPException(status_code=404, detail="Không tìm thấy material")
    from toolsauto.features.viral_intake.reup_processor import ReupProcessor

    html = templates.get_template("fragments/viral_frames.html").render({
        "request": request,
        "item": mat,
        "frames": ViralService.list_source_frames(material_id),
        "has_source": bool(ViralService.find_source_path(material_id, mat.platform)),
        "max_duration": int(ReupProcessor._configured_max_duration()),
    })
    return HTMLResponse(content=html)


@router.get("/{material_id}/frame/{idx}")
def source_frame(material_id: int, idx: int, db: Session = Depends(get_db)):
    """ADR-032 — một khung trong dải 12 khung trích từ video GỐC."""
    if not 0 <= idx <= 99:
        raise HTTPException(status_code=404, detail="Khung không hợp lệ")
    path = ViralService.source_frame_path(material_id, idx)
    if not path:
        raise HTTPException(status_code=404, detail="Chưa có khung hình")
    return FileResponse(
        path,
        media_type="image/jpeg",
        filename=f"viral_{material_id}_f{idx:02d}.jpg",
        content_disposition_type="inline",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.get("/{material_id}/reup-thumb")
def reup_thumb(material_id: int, db: Session = Depends(get_db)):
    """Serve 1-frame jpeg from _reup (cached). Lightweight table thumbnail."""
    mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
    if not mat:
        raise HTTPException(status_code=404, detail="Không tìm thấy material")
    path = ViralService.ensure_reup_thumbnail(mat.id, mat.platform)
    if not path:
        raise HTTPException(status_code=404, detail="Chưa có thumbnail reup")
    return FileResponse(
        path,
        media_type="image/jpeg",
        filename=f"viral_{material_id}_reup.jpg",
        content_disposition_type="inline",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.get("/{material_id}/phone")
def phone_download(material_id: int, db: Session = Depends(get_db)):
    """
    ADR-044 — tải file `_reup` về ĐIỆN THOẠI để Chia sẻ vào app Facebook/TikTok/Threads.

    Khác `reup-preview` ở `attachment`: phát inline thì Safari mở trình phát, share sheet không
    thấy file; attachment thì Safari lưu vào Files. Tên theo tiêu đề để trong Files nhận ra.
    """
    from toolsauto.core.storage.offsite import safe_video_name
    from toolsauto.features.viral_intake.service import _clean_title_for_context

    mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
    if not mat:
        raise HTTPException(status_code=404, detail="Không tìm thấy material")
    path = ViralService.find_reup_path(mat.id, mat.platform)
    if not path:
        raise HTTPException(status_code=404, detail="Chưa có file đã xử lý — bấm Xử lý trước")
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=safe_video_name("reup.mp4", material_id, _clean_title_for_context(mat.title)),
        content_disposition_type="attachment",
    )


@router.get("/{material_id}/reup-preview")
def reup_preview(material_id: int, db: Session = Depends(get_db)):
    """Stream anti-dupe (_reup) video for Viral UI preview."""
    mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
    if not mat:
        raise HTTPException(status_code=404, detail="Không tìm thấy material")
    path = ViralService.find_reup_path(mat.id, mat.platform)
    if not path:
        raise HTTPException(status_code=404, detail="Chưa có file _reup (anti-dupe)")
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=f"viral_{material_id}_reup.mp4",
        content_disposition_type="inline",
    )

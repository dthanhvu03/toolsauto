import logging
import os
import re
import shutil
import subprocess
import time
from glob import glob
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

import toolsauto.config as config
from toolsauto.constants import ViralStatus
from toolsauto.core.media import ffmpeg_path
from toolsauto.core.database.models import Account, Job, ViralMaterial
from toolsauto.core.notifier.service import NotifierService
from toolsauto.core.queue.worker import WorkerService
from toolsauto.features.viral_intake.intake import detect_platform, normalize_source_url
from toolsauto.features.viral_intake.scan import get_default_min_views, run_tiktok_competitor_scan

logger = logging.getLogger(__name__)

_REUP_ID_RE = re.compile(r"viral_(\d+)_", re.IGNORECASE)


class ViralService:
    VIRAL_TABLE_LIMIT = 500

    @staticmethod
    def find_source_path(material_id: int, platform: str | None = None) -> Optional[str]:
        """
        ADR-032 — bản tải GỐC còn trên đĩa (chưa cắt), hoặc None.

        Tên file gốc là ``viral_<id>_<ytid>.<ext>``; bản đã cắt là ``…_reup.mp4``. Phải loại
        ``_reup`` ra, không thì cắt lại sẽ cắt trên chính bản đã cắt — tức mất đúng đoạn Owner
        muốn, mà không có lỗi nào báo.
        """
        base = str(config.REUP_DIR)
        plat = platform or "tiktok"
        hits: list[str] = []
        for pat in (
            os.path.join(base, plat, f"viral_{material_id}_*.*"),
            os.path.join(base, "**", f"viral_{material_id}_*.*"),
        ):
            hits.extend(glob(pat, recursive=True))
        # Loại MỌI thứ dính "_reup" và mọi file tạm: sau một lần crash, `…_reup.tmp.mp4` hoặc
        # `…with_intro.tmp.mp4` còn nằm đó, mtime mới nhất nên thắng ở bước sort — và bản
        # "gốc" đem đi cắt lại hoá ra là bản ĐÃ cắt.
        hits = [
            h for h in hits
            if os.path.isfile(h)
            and os.path.getsize(h) > 0
            and "_reup" not in os.path.basename(h)
            and ".tmp." not in os.path.basename(h)
            and os.path.splitext(h)[1].lower() in (".mp4", ".mkv", ".webm", ".mov")
        ]
        if not hits:
            return None
        hits.sort(key=os.path.getmtime, reverse=True)
        return hits[0]

    @staticmethod
    def source_frames_dir(material_id: int) -> str:
        return os.path.join(str(config.REUP_DIR), "frames", str(material_id))

    @staticmethod
    def list_source_frames(material_id: int) -> list[tuple[int, int]]:
        """``[(chỉ_số, giây), …]`` từ tên file ``f<idx>_<sec>.jpg``. Không có ⇒ rỗng."""
        out: list[tuple[int, int]] = []
        try:
            for path in sorted(glob(os.path.join(ViralService.source_frames_dir(material_id), "f*_*.jpg"))):
                stem = os.path.splitext(os.path.basename(path))[0]
                idx_raw, _, sec_raw = stem[1:].partition("_")
                if idx_raw.isdigit() and sec_raw.isdigit() and os.path.getsize(path) > 0:
                    out.append((int(idx_raw), int(sec_raw)))
        except OSError:
            return []
        return out

    @staticmethod
    def source_frame_path(material_id: int, idx: int) -> Optional[str]:
        hits = glob(os.path.join(ViralService.source_frames_dir(material_id), f"f{idx:02d}_*.jpg"))
        hits = [h for h in hits if os.path.isfile(h) and os.path.getsize(h) > 0]
        return hits[0] if hits else None

    @staticmethod
    def source_frame_seconds(duration: float, count: int = 12) -> list[int]:
        """Mốc giây của từng khung: trải đều, bỏ 2% đầu/cuối cho khỏi dính màn đen."""
        if duration <= 0 or count <= 0:
            return []
        lo, hi = duration * 0.02, duration * 0.98
        step = (hi - lo) / count
        return [int(lo + step * i) for i in range(count)]

    @staticmethod
    def build_frame_sheet(material_id: int) -> Optional[str]:
        """
        ADR-037 — ghép 12 khung đã trích thành MỘT ảnh lưới 4×3 để gửi vào Telegram.

        Ở web dùng 12 ảnh rời vì bấm thẳng vào ảnh được. Telegram **không cho bấm vào một
        vùng trong ảnh** nên phải một ảnh + nút riêng ⇒ cần ảnh ghép. Mỗi nơi một cách, theo
        đúng cách tương tác của nơi đó.

        Chép sang tên tuần tự trước khi ghép: tên thật mang số giây (`f00_11.jpg`) nên không
        dùng được với `-i f%02d.jpg`, mà `-pattern_type glob` thì bản ffmpeg trên Windows hay
        thiếu. Không bao giờ ném — hỏng thì trả None, chat vẫn có nút.
        """
        import shutil
        import tempfile

        frames = ViralService.list_source_frames(material_id)
        if not frames:
            return None
        out = os.path.join(ViralService.source_frames_dir(material_id), "sheet.jpg")
        try:
            src_dir = ViralService.source_frames_dir(material_id)
            if os.path.isfile(out) and os.path.getsize(out) > 0:
                newest = max(os.path.getmtime(os.path.join(src_dir, f"f{i:02d}_{s}.jpg")) for i, s in frames)
                if os.path.getmtime(out) >= newest:
                    return out

            tmp = tempfile.mkdtemp()
            try:
                for order, (idx, sec) in enumerate(frames):
                    shutil.copy2(os.path.join(src_dir, f"f{idx:02d}_{sec}.jpg"),
                                 os.path.join(tmp, f"s{order:02d}.jpg"))
                cols = 4 if len(frames) >= 4 else len(frames)
                rows = (len(frames) + cols - 1) // cols
                subprocess.run(
                    [ViralService.resolve_ffmpeg(), "-y", "-loglevel", "error",
                     "-i", os.path.join(tmp, "s%02d.jpg"),
                     "-vf", f"scale=200:-2,tile={cols}x{rows}", "-frames:v", "1", out],
                    capture_output=True, timeout=60,
                )
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
            return out if os.path.isfile(out) and os.path.getsize(out) > 0 else None
        except Exception as exc:
            logger.warning("[VIRAL] Ghép ảnh lưới #%s thất bại (%s) — bỏ qua.", material_id, exc)
            return None

    @staticmethod
    def ensure_source_frames(
        material_id: int,
        video_path: str,
        count: int = 12,
    ) -> list[tuple[int, int]]:
        """
        ADR-032 — trích ``count`` khung trải đều video GỐC → ``[(chỉ_số, giây), …]``.

        Lưu 12 file jpg RỜI chứ không một ảnh ghép: ảnh ghép phải dựng lưới CSS chồng lên để
        bắt chỗ bấm, dễ lệch; mỗi ảnh rời tự nó là một nút.

        KHÔNG đốt số giây vào ảnh bằng ``drawtext`` — nó cần fontconfig, mà máy Owner đang báo
        thiếu file cấu hình. Số giây để HTML hiện, luôn đúng.

        Không bao giờ raise: đây là tiện ích phụ, hỏng thì trả danh sách rỗng.
        """
        out_dir = ViralService.source_frames_dir(material_id)
        try:
            if not video_path or not os.path.isfile(video_path):
                return []
            duration = ViralService.probe_duration(video_path)
            seconds = ViralService.source_frame_seconds(duration, count)
            if not seconds:
                return []

            os.makedirs(out_dir, exist_ok=True)
            ffmpeg = ViralService.resolve_ffmpeg()
            made: list[tuple[int, int]] = []
            for idx, sec in enumerate(seconds):
                # Số giây nằm ngay trong TÊN FILE: đọc lại được kể cả khi video gốc đã bị dọn,
                # khỏi phải lưu thêm cột hay đo lại độ dài.
                dest = os.path.join(out_dir, f"f{idx:02d}_{sec}.jpg")
                if not (os.path.isfile(dest) and os.path.getsize(dest) > 0):
                    subprocess.run(
                        [ffmpeg, "-y", "-loglevel", "error", "-ss", str(sec),
                         "-i", video_path, "-frames:v", "1", "-vf", "scale=160:-2", dest],
                        capture_output=True, timeout=30,
                    )
                if os.path.isfile(dest) and os.path.getsize(dest) > 0:
                    made.append((idx, sec))
            return made
        except Exception as exc:
            logger.warning("[VIRAL] Trích khung hình #%s thất bại (%s) — bỏ qua.", material_id, exc)
            return []

    @staticmethod
    def probe_duration(video_path: str) -> float:
        """Độ dài video (giây); 0 nếu không đọc được. Không raise."""
        # ADR-035: gọi lại bản ở core thay vì giữ bản riêng — repo đã có sẵn một cặp hàm
        # trùng việc (hai bộ làm sạch tiêu đề), không đẻ thêm cặp nữa.
        from toolsauto.core.media.thumbnail import media_info

        return float(media_info(video_path).get("duration") or 0.0)

    @staticmethod
    def find_reup_path(material_id: int, platform: str | None = None) -> Optional[str]:
        """Locate anti-dupe output viral_{id}*_reup.mp4 under REUP_DIR (single-item)."""
        reup_base = str(config.REUP_DIR)
        plat = platform or "tiktok"
        patterns = [
            os.path.join(reup_base, plat, f"viral_{material_id}_*_reup.mp4"),
            os.path.join(reup_base, plat, f"viral_{material_id}_reup.mp4"),
            os.path.join(reup_base, "**", f"viral_{material_id}_*_reup.mp4"),
        ]
        hits: list[str] = []
        for pat in patterns:
            hits.extend(glob(pat, recursive=True))
        hits = [h for h in hits if os.path.isfile(h) and os.path.getsize(h) > 0]
        if hits:
            hits.sort(key=os.path.getmtime, reverse=True)
            return hits[0]

        try:
            from toolsauto.core.database.core import SessionLocal
            from toolsauto.core.storage_paths import resolve_media_path

            with SessionLocal() as db:
                needle = f"viral_{material_id}_"
                job = (
                    db.query(Job)
                    .filter(Job.media_path.isnot(None), Job.media_path.contains(needle))
                    .order_by(Job.id.desc())
                    .first()
                )
                if job and job.media_path and "_reup" in (job.media_path or "").replace("\\", "/"):
                    resolved = resolve_media_path(job.media_path)
                    if resolved and os.path.isfile(resolved):
                        return resolved
        except Exception as e:
            logger.debug("[VIRAL] reup job lookup failed: %s", e)
        return None

    @staticmethod
    def reup_thumb_path(material_id: int) -> str:
        """Cached jpeg path for table thumbnail (one frame from _reup)."""
        thumb_dir = str(config.THUMB_DIR)
        os.makedirs(thumb_dir, exist_ok=True)
        return os.path.join(thumb_dir, f"viral_{material_id}_reup.jpg")

    @staticmethod
    def ensure_reup_thumbnail(
        material_id: int,
        platform: str | None = None,
        video_path: str | None = None,
    ) -> Optional[str]:
        """Extract 1 frame (~1s) from reup mp4 → small jpeg. Cache if newer than video."""
        out = ViralService.reup_thumb_path(material_id)
        src = video_path or ViralService.find_reup_path(material_id, platform)
        if not src or not os.path.isfile(src):
            return out if os.path.isfile(out) and os.path.getsize(out) > 0 else None

        try:
            if os.path.isfile(out) and os.path.getsize(out) > 0:
                if os.path.getmtime(out) >= os.path.getmtime(src):
                    return out
        except OSError:
            pass

        ffmpeg = ViralService.resolve_ffmpeg()
        if not ffmpeg:
            logger.warning("[VIRAL] ensure_reup_thumbnail: ffmpeg missing for #%s", material_id)
            return None

        tmp = out + ".tmp.jpg"
        try:
            cmd = [
                ffmpeg,
                "-y",
                "-ss",
                "1",
                "-i",
                src,
                "-frames:v",
                "1",
                "-vf",
                "scale=160:-2",
                "-q:v",
                "5",
                tmp,
            ]
            subprocess.run(cmd, capture_output=True, timeout=20, check=False)
            if os.path.isfile(tmp) and os.path.getsize(tmp) > 0:
                os.replace(tmp, out)
                return out
        except Exception as e:
            logger.debug("[VIRAL] thumb extract failed #%s: %s", material_id, e)
        finally:
            try:
                if os.path.isfile(tmp):
                    os.remove(tmp)
            except OSError:
                pass
        return out if os.path.isfile(out) and os.path.getsize(out) > 0 else None

    @staticmethod
    def _index_reup_ids_from_disk() -> Set[int]:
        """One-pass filesystem index: material ids that have a non-empty _reup.mp4."""
        found: Set[int] = set()
        reup_base = str(config.REUP_DIR)
        if not os.path.isdir(reup_base):
            return found
        for root, _dirs, files in os.walk(reup_base):
            for name in files:
                if "_reup" not in name.lower() or not name.lower().endswith(".mp4"):
                    continue
                m = _REUP_ID_RE.search(name)
                if not m:
                    continue
                path = os.path.join(root, name)
                try:
                    if os.path.getsize(path) > 0:
                        found.add(int(m.group(1)))
                except OSError:
                    continue
        return found

    @staticmethod
    def _index_reup_ids_from_jobs(db: Session, candidate_ids: Set[int]) -> Set[int]:
        """Batch Job lookup for remaining ids (media_path contains viral_{id}_ and _reup)."""
        if not candidate_ids:
            return set()
        from toolsauto.core.storage_paths import resolve_media_path

        found: Set[int] = set()
        # Limit scan: only jobs whose path mentions viral_ and _reup
        rows = (
            db.query(Job.media_path)
            .filter(
                Job.media_path.isnot(None),
                Job.media_path.contains("viral_"),
                Job.media_path.contains("_reup"),
            )
            .order_by(Job.id.desc())
            .limit(2000)
            .all()
        )
        for (media_path,) in rows:
            if not media_path:
                continue
            m = _REUP_ID_RE.search(os.path.basename(media_path.replace("\\", "/")))
            if not m:
                m = _REUP_ID_RE.search(media_path.replace("\\", "/"))
            if not m:
                continue
            mid = int(m.group(1))
            if mid not in candidate_ids or mid in found:
                continue
            resolved = resolve_media_path(media_path)
            if resolved and os.path.isfile(resolved) and os.path.getsize(resolved) > 0:
                found.add(mid)
        return found

    @staticmethod
    def batch_reup_by_id(db: Session, materials: List[ViralMaterial]) -> Dict[int, bool]:
        """Build reup presence map without per-row glob/SessionLocal."""
        candidates = {m.id for m in materials if m.status != "NEW"}
        if not candidates:
            return {}
        on_disk = ViralService._index_reup_ids_from_disk()
        present = candidates & on_disk
        missing = candidates - present
        if missing:
            present |= ViralService._index_reup_ids_from_jobs(db, missing)
        return {mid: True for mid in present}

    @staticmethod
    def get_viral_materials(db: Session, limit: int = 500) -> List[ViralMaterial]:
        return (
            db.query(ViralMaterial)
            .order_by(ViralMaterial.views.desc())
            .limit(limit)
            .all()
        )

    @staticmethod
    def get_viral_table_data(db: Session) -> Dict[str, Any]:
        materials = ViralService.get_viral_materials(db, ViralService.VIRAL_TABLE_LIMIT)
        total_count = db.query(ViralMaterial).count()
        accounts = {acc.id: acc.name for acc in db.query(Account).all()}
        reup_by_id = ViralService.batch_reup_by_id(db, materials)

        return {
            "materials": materials,
            "total_count": total_count,
            "accounts": accounts,
            "reup_by_id": reup_by_id,
        }

    @staticmethod
    def batch_jobs_by_material(
        db: Session, material_ids: Set[int]
    ) -> Dict[int, Dict[str, Any]]:
        """Latest job snapshot per viral_material_id (id, status, affiliate flag)."""
        if not material_ids:
            return {}
        rows = (
            db.query(Job)
            .filter(Job.viral_material_id.in_(material_ids))
            .order_by(Job.id.desc())
            .all()
        )
        out: Dict[int, Dict[str, Any]] = {}
        for job in rows:
            mid = job.viral_material_id
            if mid is None or mid in out:
                continue
            out[mid] = {
                "job_id": job.id,
                "job_status": job.status,
                "has_affiliate": bool(job.affiliate_url or job.auto_comment_text),
            }
        return out

    @staticmethod
    def pipeline_banner(db: Session) -> Dict[str, Any]:
        """UI hint when NEW exists but no viral-linked jobs yet (local Web-only)."""
        from toolsauto.constants import ViralStatus

        counts = dict(
            db.query(ViralMaterial.status, func.count(ViralMaterial.id))
            .group_by(ViralMaterial.status)
            .all()
        )
        new_count = int(counts.get(ViralStatus.NEW, 0) or 0)
        processing_count = int(counts.get(ViralStatus.PROCESSING, 0) or 0)
        failed_count = int(counts.get(ViralStatus.FAILED, 0) or 0)
        drafted_count = int(counts.get(ViralStatus.DRAFTED, 0) or 0)
        ready_count = int(counts.get(ViralStatus.READY, 0) or 0)
        duplicate_count = int(counts.get(ViralStatus.DUPLICATE, 0) or 0)  # ADR-024
        jobs_viral = (
            db.query(Job)
            .filter(Job.viral_material_id.isnot(None))
            .count()
        )
        return {
            "status_counts": {
                "NEW": new_count,
                "PROCESSING": processing_count,
                "DRAFTED": drafted_count,
                "READY": ready_count,
                "FAILED": failed_count,
                "DUPLICATE": duplicate_count,
            },
            "new_count": new_count,
            "processing_count": processing_count,
            "failed_count": failed_count,
            "drafted_count": drafted_count,
            "ready_count": ready_count,
            "duplicate_count": duplicate_count,
            "jobs_viral": jobs_viral,
            "show_worker_banner": new_count > 0 and jobs_viral == 0,
            "ffmpeg_ok": ViralService.ffmpeg_available(),
            "diversity": ViralService.source_diversity_stats(db),
        }

    @staticmethod
    def source_diversity_stats(db: Session) -> Dict[str, Any]:
        """Handle distribution for NEW (or window) — mono-source warn for UI banner."""
        from toolsauto.core import settings as runtime_settings
        from toolsauto.core.account import AccountService
        from toolsauto.constants import ViralStatus

        enabled = True
        warn_pct = 70
        window = "new"
        mega_th = 2_000_000
        try:
            ev = runtime_settings.get_effective(db, "viral.diversify_enabled")
            if ev is not None:
                enabled = bool(ev) if isinstance(ev, bool) else str(ev).lower() in ("1", "true", "yes", "on")
            wp = runtime_settings.get_effective(db, "viral.mono_source_warn_pct")
            if wp is not None:
                warn_pct = max(50, min(100, int(wp)))
            w = runtime_settings.get_effective(db, "viral.mono_source_window")
            if w:
                window = str(w).strip().lower()
            mt = runtime_settings.get_effective(db, "viral.mega_views_threshold")
            if mt is not None:
                mega_th = int(mt)
        except Exception:
            pass

        q = db.query(ViralMaterial.url, ViralMaterial.views)
        if window == "new":
            q = q.filter(ViralMaterial.status == ViralStatus.NEW)
        elif window == "24h":
            q = q.filter(ViralMaterial.created_at >= int(time.time()) - 86400)
        elif window == "7d":
            q = q.filter(ViralMaterial.created_at >= int(time.time()) - 7 * 86400)
        else:
            q = q.filter(ViralMaterial.status == ViralStatus.NEW)

        rows = q.all()
        counts: Dict[str, int] = {}
        for url, _views in rows:
            h = AccountService.extract_tiktok_handle(url) or "unknown"
            counts[h] = counts.get(h, 0) + 1
        total = sum(counts.values())
        top_handle = ""
        top_count = 0
        top_pct = 0.0
        if counts:
            top_handle, top_count = max(counts.items(), key=lambda x: x[1])
            top_pct = round(100.0 * top_count / total, 1) if total else 0.0
        distribution = sorted(
            [{"handle": h, "count": c, "pct": round(100.0 * c / total, 1) if total else 0.0} for h, c in counts.items()],
            key=lambda x: -x["count"],
        )[:8]
        warn = bool(enabled and total >= 3 and top_pct >= warn_pct)
        return {
            "enabled": enabled,
            "total": total,
            "window": window,
            "warn_pct": warn_pct,
            "warn": warn,
            "top_handle": top_handle,
            "top_count": top_count,
            "top_pct": top_pct,
            "distribution": distribution,
            "mega_threshold": mega_th,
            "unique_handles": len(counts),
        }

    # ffmpeg discovery lives in toolsauto.core.media.ffmpeg_path (shared with the
    # Facebook MediaProcessor); these stay as thin, backwards-compatible shims.
    @staticmethod
    def _winget_links_dir() -> Optional[str]:
        return ffmpeg_path.winget_links_dir()

    @staticmethod
    def _ensure_ffmpeg_on_path() -> None:
        ffmpeg_path.ensure_ffmpeg_on_path()

    @staticmethod
    def resolve_ffmpeg() -> Optional[str]:
        return ffmpeg_path.resolve_ffmpeg()

    @staticmethod
    def resolve_ffprobe() -> Optional[str]:
        return ffmpeg_path.resolve_ffprobe()

    @staticmethod
    def ffmpeg_available() -> bool:
        """True if ffprobe/ffmpeg resolvable (PATH or WinGet Links on Windows)."""
        return ffmpeg_path.ffmpeg_available()

    @staticmethod
    def add_material_from_url(
        db: Session, url: str, *, target_page: str | None = None
    ) -> Tuple[bool, str, Optional[int]]:
        """
        Dán tay 1 link (ADR-017): nhận diện nền tảng → chuẩn hoá → từ chối trùng → tạo NEW.
        Material dán tay có views=0, scraped_by_account_id=None; đường xử lý không lọc theo views.
        """
        from toolsauto.constants import ViralStatus

        platform = detect_platform(url)
        if platform is None:
            return False, "Không nhận diện được nền tảng: chỉ TikTok/YouTube/Facebook/Instagram", None

        norm_url = normalize_source_url(url)
        # Scan cũ lưu dạng "https://www.tiktok.com/…" — so cả biến thể www. để không tạo bản trùng
        www_variant = norm_url.replace("https://", "https://www.", 1)
        existing = db.query(ViralMaterial).filter(ViralMaterial.url.in_([norm_url, www_variant])).first()
        if existing:
            if existing.status == ViralStatus.FAILED:
                return True, f"Thử lại #{existing.id} ({existing.platform})", existing.id
            return False, f"#{existing.id} đã có (trạng thái {existing.status})", existing.id

        mat = ViralMaterial(
            platform=platform,
            url=norm_url,
            title="",
            views=0,
            scraped_by_account_id=None,
            target_page=(target_page or "").strip() or None,
            status=ViralStatus.NEW,
        )
        db.add(mat)
        db.commit()
        db.refresh(mat)
        return True, f"Đã thêm #{mat.id} ({platform})", mat.id

    @staticmethod
    def check_processable(db: Session, material_id: int) -> Optional[str]:
        """
        Lý do KHÔNG thể xử lý material (None = được phép).
        Tách riêng để router kiểm tra đồng bộ (toast lỗi ngay) trước khi đẩy pipeline nặng xuống nền.
        """
        from toolsauto.constants import ViralStatus

        mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
        if not mat:
            return f"Không tìm thấy material #{material_id}."
        if mat.status == ViralStatus.PROCESSING:
            return f"#{material_id} đang xử lý (PROCESSING) — đợi xong hoặc chờ recover stale."
        if mat.status == ViralStatus.READY:
            return f"#{material_id} đã xử lý xong (READY) — bấm Tải file để đăng tay."
        if mat.status not in (ViralStatus.NEW, ViralStatus.REUP, ViralStatus.FAILED):
            return f"#{material_id} trạng thái={mat.status} — chỉ xử lý NEW/REUP/FAILED."
        if not ViralService.ffmpeg_available():
            return "Thiếu ffmpeg/ffprobe trên PATH — cài rồi thử lại (reup cần ffprobe)."
        return None

    @staticmethod
    def process_material(db: Session, material_id: int) -> Tuple[bool, str]:
        """Download + reup + queue one NEW/REUP/FAILED material (manual Smart bridge)."""
        from toolsauto.constants import ViralStatus
        from toolsauto.features.viral_intake.processor import ViralProcessorService

        reason = ViralService.check_processable(db, material_id)
        if reason:
            return False, reason
        mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()

        ViralProcessorService().download_and_queue(db, material_id)
        db.refresh(mat)
        tries = int(getattr(mat, "process_tries", 0) or 0)
        if mat.status == ViralStatus.DRAFTED:
            job = (
                db.query(Job)
                .filter(Job.viral_material_id == material_id)
                .order_by(Job.id.desc())
                .first()
            )
            jid = f" → Job #{job.id} ({job.status})" if job else ""
            return True, f"✅ #{material_id} đã tạo job{jid} (lần thử={tries})"
        if mat.status == ViralStatus.READY:
            return True, f"✅ #{material_id} READY — reup xong, chưa có job; bấm Tải file để đăng tay (lần thử={tries})"
        if mat.status == ViralStatus.FAILED:
            err = (mat.last_error or "không rõ")[:100]
            return False, f"❌ #{material_id} lỗi (FAILED, lần thử={tries}): {err}"
        return True, f"#{material_id} xong — trạng thái={mat.status} lần thử={tries}"

    @staticmethod
    def process_new_batch(db: Session, limit: int = 3) -> Tuple[int, int, str]:
        """Process up to ``limit`` NEW materials (views desc)."""
        from toolsauto.constants import ViralStatus

        if not ViralService.ffmpeg_available():
            return 0, 0, "Thiếu ffmpeg/ffprobe trên PATH — không thể reup. Cài rồi thử lại."

        limit = max(1, min(10, int(limit or 3)))
        mats = (
            db.query(ViralMaterial)
            .filter(ViralMaterial.status == ViralStatus.NEW)
            .order_by(ViralMaterial.views.desc())
            .limit(limit)
            .all()
        )
        if not mats:
            return 0, 0, "Không còn video mới (NEW) để xử lý."

        ok = 0
        fail = 0
        notes: list[str] = []
        for mat in mats:
            success, msg = ViralService.process_material(db, mat.id)
            notes.append(msg)
            if success:
                ok += 1
            else:
                fail += 1
        summary = f"Đã xử lý {ok + fail}/{len(mats)} (thành công={ok}, lỗi={fail})."
        detail = " | ".join(notes[:3])
        return ok, fail, f"{summary} {detail}"[:280]

    @staticmethod
    def force_scan(db: Session) -> Tuple[int, int, str]:
        try:
            total_found, num_channels, skipped_quota, skipped_mega = run_tiktok_competitor_scan(db)
            skip_bits = []
            if skipped_quota:
                skip_bits.append(f"quota={skipped_quota}")
            if skipped_mega:
                skip_bits.append(f"mega={skipped_mega}")
            skip_suffix = f" · bỏ qua ({', '.join(skip_bits)})" if skip_bits else ""
            if num_channels == 0:
                msg = "Không có kênh TikTok đối thủ nào trong cấu hình account."
            elif total_found > 0:
                msg = f"✅ Đã quét thủ công: {total_found} video mới từ {num_channels} kênh.{skip_suffix}"
            else:
                default_min = get_default_min_views(db)
                msg = f"Đã quét {num_channels} kênh. 0 video đạt ngưỡng {default_min:,} views.{skip_suffix}"
            return total_found, num_channels, msg
        except FileNotFoundError as e:
            msg = f"❌ Lỗi quét: {str(e)[:160]}"
            return 0, 0, msg
        except Exception as e:
            msg = f"❌ Lỗi quét: {str(e)[:120]}"
            return 0, 0, msg

    @staticmethod
    def save_settings(db: Session, viral_min_views: int, viral_max_videos_per_channel: int) -> Dict[str, int]:
        vmin = max(500, min(10_000_000, int(viral_min_views)))
        vmax_raw = int(viral_max_videos_per_channel) if viral_max_videos_per_channel is not None else 50
        vmax = max(0, min(500, vmax_raw))

        state = WorkerService.get_or_create_state(db)
        state.viral_min_views = vmin
        state.viral_max_videos_per_channel = vmax
        db.commit()
        return {"min_views": vmin, "max_videos": vmax}

    @staticmethod
    def delete_material(db: Session, material_id: int):
        material = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
        if material:
            db.delete(material)
            db.commit()

    # ── ADR-042: Đã đăng / Chưa đăng ────────────────────────────────────────

    POSTED_LOCAL_SUBDIR = "da-dang"

    @staticmethod
    def _move_reup_local(material_id: int, platform: str | None, *, posted: bool) -> Optional[str]:
        """Dời bản ``_reup`` cục bộ vào/ra ``<platform>/da-dang/``. Không có file ⇒ None, không ném."""
        path = ViralService.find_reup_path(material_id, platform)
        if not path or not os.path.isfile(path):
            return None
        cur_dir = os.path.dirname(path)
        in_posted = os.path.basename(cur_dir) == ViralService.POSTED_LOCAL_SUBDIR
        if posted == in_posted:
            return path
        dest_dir = os.path.join(cur_dir, ViralService.POSTED_LOCAL_SUBDIR) if posted else os.path.dirname(cur_dir)
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, os.path.basename(path))
        shutil.move(path, dest)
        return dest

    @staticmethod
    def mark_posted(db: Session, material_id: int) -> Tuple[bool, str]:
        """
        ADR-042 — Owner đã đăng tay xong. Thứ tự: **trạng thái trước, file là hệ quả**.

        Trạng thái ghi xong mới dời file; dời hỏng thì trạng thái vẫn đúng và tin nói rõ phần
        nào chưa dời được — không được vì Drive chưa gắn ổ mà từ chối ghi nhận "đã đăng".
        """
        from toolsauto.core.storage import offsite as _offsite

        mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
        if not mat:
            return False, f"Không tìm thấy material #{material_id}"
        if mat.status == ViralStatus.POSTED:
            return False, f"#{material_id} đã được đánh dấu đăng rồi."
        if mat.status != ViralStatus.READY:
            return False, f"#{material_id} đang ở trạng thái {mat.status}, chưa phải video sẵn sàng đăng tay."

        mat.status = ViralStatus.POSTED
        mat.posted_at = int(time.time())
        db.commit()

        notes: list[str] = []
        try:
            local = ViralService._move_reup_local(material_id, mat.platform, posted=True)
            notes.append(f"file máy: {os.path.relpath(local, str(config.REUP_DIR))}" if local else "không thấy file _reup trên máy")
        except Exception as exc:
            logger.warning("[VIRAL] Dời _reup #%s sang da-dang hỏng: %s", material_id, exc)
            notes.append("CHƯA dời được file trên máy (xem log)")
        moved = _offsite.move_video_copies(material_id, posted=True)
        if moved:
            notes.append("Drive: " + ", ".join(_offsite.relative_to_root(m) or m.name for m in moved))
        elif _offsite.get_root() is not None:
            notes.append("Drive: không thấy bản chép để dời")
        phan = ""
        if getattr(mat, "parent_material_id", None) and mat.part_index:
            phan = f" (Phần {mat.part_index}/{mat.part_total})"
        return True, f"✅ #{material_id}{phan} đã đăng — " + " · ".join(notes)

    @staticmethod
    def unmark_posted(db: Session, material_id: int) -> Tuple[bool, str]:
        """ADR-042 — bấm nhầm: về READY, dời file ngược lại."""
        from toolsauto.core.storage import offsite as _offsite

        mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
        if not mat:
            return False, f"Không tìm thấy material #{material_id}"
        if mat.status != ViralStatus.POSTED:
            return False, f"#{material_id} không ở trạng thái đã đăng ({mat.status})."

        mat.status = ViralStatus.READY
        mat.posted_at = None
        db.commit()
        try:
            ViralService._move_reup_local(material_id, mat.platform, posted=False)
        except Exception as exc:
            logger.warning("[VIRAL] Dời _reup #%s ra khỏi da-dang hỏng: %s", material_id, exc)
        _offsite.move_video_copies(material_id, posted=False)
        return True, f"↩️ #{material_id} về lại 'sẵn sàng đăng tay'."

    @staticmethod
    def list_posted(db: Session, limit: int = 10) -> List[ViralMaterial]:
        return (
            db.query(ViralMaterial)
            .filter(ViralMaterial.status == ViralStatus.POSTED)
            .order_by(ViralMaterial.posted_at.desc().nullslast(), ViralMaterial.id.desc())
            .limit(max(1, min(int(limit), 25)))
            .all()
        )

    @staticmethod
    def set_clip_start(
        db: Session,
        material_id: int,
        clip_start_sec: Optional[int],
        clip_length_sec: Optional[int] = None,
    ) -> Tuple[bool, str]:
        """
        ADR-031 — đặt mốc bắt đầu cắt, rồi đưa material về ``REUP`` để xử lý lại.

        **Phải tải lại chứ không cắt lại tại chỗ**: file gốc đã bị xoá sau lần xử lý trước,
        cái còn lại chỉ là bản ``_reup`` đã cắt còn 90 giây — không chứa đoạn Owner muốn.
        Giữ file gốc thì tốn ~117 MB mỗi video, trái nguyên tắc dọn file tạm của RULES.

        ``REUP`` là status đúng nghĩa: "manual input, luôn xử lý bất kể views".
        Không raise: mọi lỗi trả ``(False, msg)``.
        """
        try:
            mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
            if not mat:
                return False, f"Không tìm thấy material #{material_id}"

            if clip_start_sec in (None, ""):
                new_value = None
            else:
                try:
                    new_value = int(clip_start_sec)
                except (TypeError, ValueError):
                    return False, "Mốc bắt đầu phải là số giây."
                if new_value < 0:
                    return False, "Mốc bắt đầu không được âm."

            # ADR-036/037: phân biệt "không truyền" với "truyền rỗng".
            #   None ⇒ GIỮ NGUYÊN độ dài đang có (nút khung hình trong Telegram chỉ gửi mốc)
            #   ""   ⇒ Owner đã xoá trắng ô trên web ⇒ về dùng số chung
            # Gộp hai thứ này làm một thì mỗi lần bấm khung là mất độ dài đã đặt công phu.
            if clip_length_sec is None:
                new_length = mat.clip_length_sec
            elif clip_length_sec == "":
                new_length = None
            else:
                try:
                    new_length = int(clip_length_sec)
                except (TypeError, ValueError):
                    return False, "Độ dài phải là số giây."
                if new_length < 0:
                    return False, "Độ dài không được âm."
                if 0 < new_length < 5:
                    return False, "Độ dài dưới 5 giây thì gần như không xem được — đặt lớn hơn."

            mat.clip_length_sec = new_length or None
            mat.clip_start_sec = new_value or None
            mat.status = ViralStatus.REUP
            mat.last_error = None
            db.commit()
        except Exception as exc:
            logger.exception("[VIRAL] Đặt mốc cắt cho #%s thất bại", material_id)
            try:
                db.rollback()
            except Exception:
                pass
            return False, f"Lỗi khi đặt mốc: {exc}"[:200]

        moc = f"giây {new_value}" if new_value else "từ đầu"
        dai = f", dài {new_length} giây" if new_length else ""
        return True, f"Đã đặt mốc {moc}{dai} cho #{material_id} — bấm Xử lý để tải lại và cắt."

    @staticmethod
    def reprocess_reup(
        db: Session,
        material_id: int,
        preset: Optional[str] = None,
    ) -> Tuple[bool, str]:
        """Re-run anti-dupe on the latest _reup file, keeping old output if new pass fails."""
        material = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
        if not material:
            return False, "Không tìm thấy viral material."

        source_path = ViralService.find_reup_path(material.id, material.platform)
        if not source_path or not os.path.isfile(source_path):
            return False, "Chưa có file _reup để chạy lại."

        from toolsauto.features.viral_intake.reup_config import resolve_preset
        from toolsauto.features.viral_intake.reup_processor import ReupProcessor
        from toolsauto.features.viral_intake.reup_variants import record_reup_variant

        niches: list[str] = []
        if material.target_page and material.scraped_by_account_id:
            try:
                from toolsauto.core.strategic import PageStrategicService
                niches = PageStrategicService._lookup_page_niches(
                    db, material.scraped_by_account_id, material.target_page,
                ) or []
            except Exception:
                niches = []
        resolved_preset = resolve_preset(
            page_url=material.target_page,
            niches=niches,
            explicit=preset,
            material_id=material.id,
        )

        work_path = f"{source_path}.reprocess-src.mp4"
        try:
            shutil.copy2(source_path, work_path)
        except OSError as e:
            return False, f"Không thể chuẩn bị file để chạy lại reup: {e}"

        try:
            result = ReupProcessor.process(
                input_path=work_path,
                platform=material.platform or "unknown",
                output_dir=os.path.dirname(source_path),
                preset=resolved_preset,
                force=True,
                output_path=source_path,
                page_url=material.target_page,
                niches=niches,
                account_id=material.scraped_by_account_id,
            )
            if not result.success or not result.output_path:
                return False, result.error or "Chạy lại anti-dupe thất bại."

            try:
                record_reup_variant(
                    material_id=material.id,
                    preset=resolved_preset,
                    platform=material.platform,
                    target_page=material.target_page,
                    metrics=result.metrics,
                    source="reprocess",
                )
            except Exception:
                pass

            material.last_error = None
            db.commit()
            return True, f"Đã chạy lại anti-dupe (preset={resolved_preset})."
        finally:
            try:
                if os.path.exists(work_path):
                    os.remove(work_path)
            except OSError:
                pass

    @staticmethod
    def generate_caption_for_material(
        db: Session,
        material_id: int,
        *,
        style: Optional[str] = None,
        notify: bool = True,
    ) -> Tuple[bool, str]:
        """
        ADR-021 — AI viết caption thẳng cho một material, không mượn Job, không cần account.

        ``notify=False`` (ADR-027): processor gọi hàm này ngay sau khi video xào chẻ xong rồi
        tự bắn **một tin gộp** có cả file lẫn caption — bắn thêm tin caption rời ở đây thì
        Owner nhận hai tin cho cùng một video. Mọi caller cũ không truyền gì nên giữ nguyên.

        Thứ tự chặn (rẻ trước, đắt sau): material tồn tại → có file ``_reup`` → có key AI →
        mới chạy ``ContentOrchestrator`` (collage + Whisper + Gemini, hàng chục giây tới vài phút).

        KHÔNG BAO GIỜ raise: mọi lỗi đều ghi vào ``ai_caption_error`` và trả ``(False, msg)``,
        vì endpoint gọi hàm này chạy nền — raise ở đó thì lỗi chỉ nằm trong log.
        """
        import json

        # ADR-029 mục 6: cả khối chuẩn bị này phải nằm trong `try`. `db.query`,
        # `find_reup_path`, `ai_provider_ready` (đọc cài đặt từ DB) và `db.commit()` đều đụng
        # DB hoặc đĩa — trước đây chúng nằm ngoài mọi `try` trong khi docstring hứa KHÔNG BAO
        # GIỜ raise. Chưa nổ ra hậu quả chỉ vì cả hai người gọi đều tự bọc, tức "đúng nhờ may
        # mắn của người gọi" — đúng thứ vừa phải đi vá ở ADR-030.
        try:
            mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
            if not mat:
                return False, f"Không tìm thấy material #{material_id}"

            video_path = ViralService.find_reup_path(mat.id, mat.platform)
            if not video_path:
                # Chưa có file thì không có gì cho AI xem — báo luôn, không đụng AI.
                return False, "Chưa có file _reup — xử lý lại video trước."

            ok, reason = ai_provider_ready(db)
            if not ok:
                mat.ai_caption_error = reason[:300]
                mat.ai_caption_at = int(time.time())
                db.commit()
                if notify:
                    NotifierService.notify_caption_ready(mat)  # ADR-022
                return False, reason

            context = _clean_title_for_context(mat.title)
            # ADR-041: phần con phải tự biết mình là phần mấy — caption không nói "Phần 2/3" và
            # không mời xem tiếp thì chia phần mất một nửa ý nghĩa.
            if getattr(mat, "parent_material_id", None) and mat.part_index and mat.part_total:
                cuoi = mat.part_index >= mat.part_total
                context += (
                    f" | ĐÂY LÀ PHẦN {mat.part_index}/{mat.part_total} của một video dài. Caption phải ghi rõ "
                    f"'Phần {mat.part_index}/{mat.part_total}'"
                    + (" và đây là phần KẾT." if cuoi else f" và mời xem Phần {mat.part_index + 1} tiếp theo.")
                )
            page_niches = []
            if mat.scraped_by_account_id and mat.target_page:
                source_account = db.get(Account, mat.scraped_by_account_id)
                if source_account:
                    page_niches = (
                        source_account.page_niches_map or {}
                    ).get(mat.target_page, [])

            recent_captions = None
            if mat.target_page:
                recent_rows = (
                    db.query(ViralMaterial.ai_caption)
                    .filter(
                        ViralMaterial.target_page == mat.target_page,
                        ViralMaterial.id != mat.id,
                        ViralMaterial.ai_caption.isnot(None),
                        func.trim(ViralMaterial.ai_caption) != "",
                    )
                    .order_by(
                        func.coalesce(ViralMaterial.ai_caption_at, 0).desc(),
                        ViralMaterial.id.desc(),
                    )
                    .limit(5)
                    .all()
                )
                recent_captions = [
                    str(row[0]).strip()
                    for row in recent_rows
                    if str(row[0] or "").strip()
                ]

            if not style:
                from toolsauto.core import settings as runtime_settings
                style = runtime_settings.get_str("ai.caption_style", default="short", db=db) or "short"
        except Exception as exc:
            logger.exception("[VIRAL] Chuẩn bị viết caption cho #%s thất bại", material_id)
            try:
                db.rollback()  # lỗi DB làm session hỏng; không rollback thì vòng sau hỏng theo
            except Exception:
                pass
            return False, f"Lỗi khi chuẩn bị viết caption: {exc}"[:300]

        try:
            from toolsauto.core.orchestrator import ContentOrchestrator

            result = ContentOrchestrator().generate_caption(
                video_path,
                style=style,
                context=context,
                page_name=page_name_for_caption(
                    getattr(mat, "target_page", None),
                    _buffer_channels(db),
                ),
                page_niches=page_niches,
                recent_captions=recent_captions,
                language=caption_language(
                    page_name_for_caption(getattr(mat, "target_page", None), _buffer_channels(db))
                ),
            ) or {}
            caption = str(result.get("caption", "") or "").strip()
            if not caption:
                msg = "AI không trả về caption (đã thử hết các lớp dự phòng)"
                mat.ai_caption_error = msg
                mat.ai_caption_at = int(time.time())
                db.commit()
                if notify:
                    NotifierService.notify_caption_ready(mat)  # ADR-022
                return False, msg

            hashtags = result.get("hashtags") or []
            if not isinstance(hashtags, list):
                hashtags = []
            caption, hashtags = drop_foreign_channel_names(
                caption,
                hashtags,
                fallback=_clean_title_for_context(mat.title),
            )
            mat.ai_caption = caption
            mat.ai_hashtags = json.dumps(
                [str(h).strip() for h in hashtags if str(h or "").strip()],
                ensure_ascii=False,
            )
            mat.ai_caption_at = int(time.time())
            mat.ai_caption_error = None
            db.commit()
            page = (getattr(mat, "target_page", None) or "").strip()
            if page:
                try:
                    from toolsauto.features.buffer.queue_job import auto_schedule_ready

                    ok_slot, slot_msg = auto_schedule_ready(db, mat.id)
                    mat.schedule_report = slot_msg or ("Đã xếp lịch." if ok_slot else "Chưa tự đăng.")
                    if not ok_slot and slot_msg and not slot_msg.startswith("Đã"):
                        mat.schedule_report = f"Chưa tự đăng: {slot_msg}"
                    logger.info("[VIRAL] Tự xếp lịch #%s: %s — %s", mat.id, ok_slot, slot_msg)
                except Exception:
                    logger.exception("[VIRAL] Tự xếp lịch #%s lỗi", mat.id)
                    mat.schedule_report = "Chưa tự đăng: lỗi khi xếp lịch."
                    try:
                        db.rollback()
                    except Exception:
                        pass
            else:
                mat.schedule_report = "Chưa chọn page cho nguồn này, nên chưa tự đăng."
            if notify:
                NotifierService.notify_caption_ready(mat)  # ADR-022
            return True, f"Đã viết caption cho #{material_id}"
        except Exception as e:
            logger.exception("[VIRAL] Viết caption cho material #%s thất bại", material_id)
            msg = f"Lỗi khi chạy AI: {e}"[:300]
            try:
                mat.ai_caption_error = msg
                mat.ai_caption_at = int(time.time())
                db.commit()
            except Exception:
                db.rollback()
            if notify:
                NotifierService.notify_caption_ready(mat)  # ADR-022
            return False, msg


# ─── ADR-021: caption AI cho material READY (không cần account, không cần Job) ───

# Bóc mọi cụm ``### … ###`` (ORIGINAL_VIRAL_TITLE, BOOST_CONTEXT…) — khớp cách
# ``processor.py`` làm sạch title trước khi nhét vào caption metadata.
_MARKER_BLOCK_RE = re.compile(r"\s*###.*?###\s*", re.DOTALL)
_AI_GENERATE_RE = re.compile(r"\[AI_GENERATE\]", re.IGNORECASE)


# AI hay bịa tên kênh giải trí nổi tiếng vào caption thời trang của @nhung_1410tn.
# Prompt đã cấm, model vẫn viết. Gỡ ở đây trước khi lưu.
_FOREIGN_CHANNEL_PHRASE = re.compile(
    r"ghiền\s*mì\s*gõ|ghien\s*mi\s*go|lala\s*school",
    re.IGNORECASE,
)
_FOREIGN_CHANNEL_KEYS = ("ghienmigo", "lalaschool")
_HASHTAG_TOKEN = re.compile(r"#[^\s#]+")
_CHANNEL_CTA = re.compile(r"ghé\s+thăm\s+kênh|bấm\s+subscribe|\bsubscribe\b", re.IGNORECASE)


def _fold_channel_key(text: str) -> str:
    import unicodedata

    norm = unicodedata.normalize("NFD", text or "")
    norm = "".join(ch for ch in norm if unicodedata.category(ch) != "Mn")
    norm = norm.replace("đ", "d").replace("Đ", "d")
    return re.sub(r"[^a-z0-9]", "", norm.lower())


def _is_foreign_channel_token(token: str) -> bool:
    key = _fold_channel_key(token)
    return any(brand in key for brand in _FOREIGN_CHANNEL_KEYS)


# Kênh viết caption bằng ngôn ngữ khác tiếng Việt: (một đoạn tên kênh, không phân biệt hoa thường) → mã ngôn ngữ.
# Kênh không có trong bảng viết tiếng Việt. Thêm kênh tiếng Anh mới thì thêm một dòng ở đây.
CHANNEL_CAPTION_LANGUAGE: tuple[tuple[str, str], ...] = (
    ("trump dump", "en"),
)


def caption_language(page_name: str | None) -> str:
    key = (page_name or "").casefold()
    for fragment, language in CHANNEL_CAPTION_LANGUAGE:
        if fragment in key:
            return language
    return "vi"


def page_name_for_caption(target_page: str | None, channels: list | None = None) -> str:
    """Id kênh Buffer → tên page. Không có tên thì trả chuỗi rỗng, không đưa id thô cho AI."""
    value = str(target_page or "").strip()
    if not value:
        return ""
    for item in channels or []:
        if isinstance(item, dict) and str(item.get("id") or "").strip() == value:
            return str(item.get("name") or "").strip()
    if value.startswith("http"):
        tail = value.rstrip("/").rsplit("/", 1)[-1]
        return (tail or "")[:40]
    return ""


def _buffer_channels(db: Session) -> list:
    from toolsauto.core import settings as runtime_settings

    data = runtime_settings.get_json("BUFFER_CHANNELS", db=db) or []
    return data if isinstance(data, list) else []


def drop_foreign_channel_names(
    caption: str,
    hashtags: list | None = None,
    *,
    fallback: str = "",
) -> tuple[str, list[str]]:
    """Bỏ tên kênh AI tự bịa (Ghiền Mì Gõ, Lala School) khỏi caption và hashtag.

    Câu chỉ còn lời mời ghé kênh / subscribe thì thay bằng tiêu đề gốc, đã bỏ hashtag.
    """
    kept: list[str] = []
    for raw in hashtags or []:
        tag = str(raw or "").strip()
        if not tag or _is_foreign_channel_token(tag):
            continue
        kept.append(tag if tag.startswith("#") else f"#{tag}")

    text = _HASHTAG_TOKEN.sub(
        lambda m: "" if _is_foreign_channel_token(m.group(0)) else m.group(0),
        caption or "",
    )
    text = _FOREIGN_CHANNEL_PHRASE.sub("", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()

    spare = _clean_title_for_context(fallback)
    spare = _HASHTAG_TOKEN.sub("", spare)
    spare = re.sub(r"\s+", " ", spare).strip()
    if not text or _CHANNEL_CTA.search(text):
        text = spare
    return text, kept


def _clean_title_for_context(title: str | None) -> str:
    """``title`` của material → context sạch cho AI: bỏ ``[AI_GENERATE]`` và mọi ``### … ###``."""
    text = title or ""
    text = _AI_GENERATE_RE.sub(" ", text)
    text = _MARKER_BLOCK_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def _nine_router_enabled() -> bool:
    """9Router có đang bật không — đọc thẳng ``9router_config.json``, KHÔNG dựng pipeline (nhanh).

    Lặp lại đúng guard của ``AICaptionPipeline.reload_config``: model ``if/*`` mà không có
    api_key thì coi như tắt.
    """
    import json

    try:
        path = str(config.NINE_ROUTER_CONFIG_FILE)
        if not os.path.exists(path):
            return False
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not bool(data.get("enabled", False)):
            return False
        model = str(data.get("default_model", "") or "")
        if model.startswith("if/") and not str(data.get("api_key", "") or "").strip():
            return False
        return True
    except Exception as e:
        logger.debug("[VIRAL] đọc 9router_config lỗi: %s", e)
        return False


def ai_provider_ready(db: Optional[Session] = None) -> Tuple[bool, str]:
    """
    ADR-021 §3 — có provider AI nào dùng được không? Trả ``(ok, lý_do_nếu_không)``.

    CHỈ kiểm hình dạng key / cờ khai báo, **không gọi mạng** — hàm này chạy trước khi bấm
    "Viết caption" nên phải trả lời tức thì. Không có bước này thì mỗi lần bấm sẽ chạy
    Whisper vài phút rồi mới rơi xuống fallback, người dùng tưởng tool treo.

    Đọc từ ``toolsauto.config`` (config.py đã gộp ``GEMINI_API_KEY`` / ``GOOGLE_API_KEY`` lúc
    import, và ``settings._push_config_value`` ghi đè thẳng vào config khi Owner lưu ở
    ``/app/settings``) — nên không cần đọc lại ``os.environ``.
    """
    # Key có thể nằm trong runtime_settings (Owner lưu ở /app/settings) chứ không phải .env.
    # Tiến trình web áp override lúc khởi động nên thấy, còn CLI/script thì không — trước bản
    # vá này cùng một hàm cho hai kết quả khác nhau tuỳ tiến trình gọi (ADR-021).
    if db is not None:
        try:
            from toolsauto.core import settings as _runtime_settings

            _runtime_settings.apply_runtime_overrides_to_config(db)
        except Exception:  # pragma: no cover - đọc setting hỏng không được chặn caption
            logger.warning("[AI] Không đọc được runtime settings, chỉ dựa vào .env", exc_info=True)

    gemini = (getattr(config, "GEMINI_API_KEY", "") or getattr(config, "GOOGLE_API_KEY", "") or "").strip()
    openrouter = (getattr(config, "OPENROUTER_API_KEY", "") or "").strip()

    if gemini.startswith("AIza"):
        return True, ""
    if openrouter:
        return True, ""
    if _nine_router_enabled():
        return True, ""

    if gemini:
        return False, (
            "Key Gemini sai dạng — key thật bắt đầu bằng AIza… (giá trị hiện tại bắt đầu "
            f"bằng “{gemini[:5]}…”, giống access token chứ không phải API key). "
            "Lấy key ở Google AI Studio, đặt GEMINI_API_KEY trong .env rồi chạy: "
            "python manage.py ai check"
        )
    return False, (
        "Chưa cấu hình key AI — đặt GEMINI_API_KEY (dạng AIza…) trong .env rồi chạy: "
        "python manage.py ai check"
    )

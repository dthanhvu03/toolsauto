"""Explicitly adopt a raw `/tai` download into the existing viral intake pipeline."""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

import toolsauto.config as config
from toolsauto.constants import ViralStatus
from toolsauto.core.database.models import ViralMaterial
from toolsauto.features.viral_intake.intake import detect_platform, normalize_source_url
from toolsauto.features.viral_intake.service import ViralService
from filelock import FileLock, Timeout

_TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")
_VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov"}
_ACTION_TTL_SEC = 7 * 24 * 60 * 60


def _claim_lock(token: str) -> FileLock:
    lock_dir = Path(tempfile.gettempdir()) / "toolsauto-reup-claims"
    lock_dir.mkdir(parents=True, exist_ok=True)
    return FileLock(str(lock_dir / f"{token}.lock"))


def _contained_file(root: Path, value: str) -> Path | None:
    if not value or Path(value).name != value:
        return None
    path = (root / value).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return None
    return path if path.is_file() and path.stat().st_size > 0 and path.suffix.lower() in _VIDEO_EXTENSIONS else None


def _write_used(claim: Path, token: str, material_id: int) -> None:
    used = claim.parent / f".reup-{token}.used.json"
    tmp = used.with_suffix(".tmp")
    tmp.write_text(json.dumps({"material_id": material_id, "consumed_at": int(time.time())}), encoding="utf-8")
    os.replace(tmp, used)


def _copy_source(source: Path, platform: str, material_id: int, token: str) -> Path:
    directory = Path(str(config.REUP_DIR)).resolve() / platform
    directory.mkdir(parents=True, exist_ok=True)
    canonical = directory / f"viral_{material_id}_{token[:8]}{source.suffix.lower()}"
    temporary = canonical.with_suffix(f".tmp{canonical.suffix}")
    try:
        shutil.copy2(source, temporary)
        os.replace(temporary, canonical)
    finally:
        temporary.unlink(missing_ok=True)
    return canonical


def adopt_download(db, token: str) -> dict:
    """Consume a one-use action, create its material, and copy the cached source in place."""
    if not _TOKEN_RE.fullmatch(str(token or "")):
        return {"ok": False, "msg": "Nút reup không hợp lệ hoặc đã hết hạn."}

    downloads_root = Path(str(config.DOWNLOADS_DIR)).resolve()
    used_matches = list(downloads_root.rglob(f".reup-{token}.used.json"))
    if used_matches:
        try:
            used = json.loads(used_matches[0].read_text(encoding="utf-8"))
            if time.time() - int(used["consumed_at"]) <= _ACTION_TTL_SEC:
                material_id = int(used["material_id"])
                material = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
                return {
                    "ok": True,
                    "id": material_id,
                    "replayed": True,
                    "status": material.status if material else None,
                }
            return {"ok": False, "msg": "Nút reup đã hết hạn; hãy tải lại video nếu vẫn muốn xử lý."}
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
            return {"ok": False, "msg": "Yêu cầu reup này đã được nhận; hãy kiểm tra danh sách video."}

    candidates = list(downloads_root.rglob(f".reup-{token}.json"))
    claims = list(downloads_root.rglob(f".reup-{token}.claimed"))
    if len(candidates) > 1 or len(claims) > 1 or (candidates and claims):
        return {"ok": False, "msg": "Không tìm thấy file tải hoặc nút reup không còn hiệu lực."}
    if not candidates and not claims:
        return {"ok": False, "msg": "Không tìm thấy file tải hoặc nút reup không còn hiệu lực."}
    sidecar = candidates[0] if candidates else claims[0].with_suffix(".json")
    try:
        sidecar.relative_to(downloads_root)
    except ValueError:
        return {"ok": False, "msg": "Nút reup không hợp lệ."}

    claim = sidecar.with_suffix(".claimed")
    if candidates:
        try:
            os.replace(sidecar, claim)
        except OSError:
            return {"ok": False, "msg": "Yêu cầu reup đang được xử lý hoặc đã hết hiệu lực."}

    canonical = None
    used = claim.parent / f".reup-{token}.used.json"
    committed = False
    claim_file = None
    claim_lock = _claim_lock(token)
    lock_acquired = False

    def release_claim_lock() -> None:
        nonlocal claim_file, lock_acquired
        if claim_file is not None:
            claim_file.close()
            claim_file = None
        if lock_acquired:
            claim_lock.release()
            lock_acquired = False

    try:
        claim_file = claim.open("r+", encoding="utf-8")
        try:
            claim_lock.acquire(timeout=0)
            lock_acquired = True
        except Timeout:
            return {"ok": False, "retryable": True, "msg": "Yêu cầu reup đang được xử lý; hãy thử lại sau."}

        try:
            claim.resolve().relative_to(downloads_root)
        except ValueError:
            raise ValueError("Nút reup không hợp lệ.")
        meta = json.load(claim_file)
        created_at = int(meta.get("created_at") or 0)
        if not created_at or time.time() - created_at > _ACTION_TTL_SEC:
            raise ValueError("Nút reup đã hết hạn; hãy tải lại video nếu vẫn muốn xử lý.")
        month_root = claim.parent.resolve()
        source = _contained_file(month_root, str(meta.get("path") or ""))
        url = str(meta.get("url") or "").strip()
        platform = detect_platform(url)
        if not source or not platform or platform != meta.get("platform"):
            raise ValueError("File tải không hợp lệ hoặc không còn tồn tại.")

        normalized_url = normalize_source_url(url)
        www_variant = normalized_url.replace("https://", "https://www.", 1)
        existing = db.query(ViralMaterial).filter(ViralMaterial.url.in_([normalized_url, www_variant])).first()
        if existing:
            if existing.status == ViralStatus.NEW and not ViralService.find_source_path(existing.id, existing.platform):
                canonical = _copy_source(source, platform, existing.id, token)
            _write_used(claim, token, existing.id)
            release_claim_lock()
            claim.unlink(missing_ok=True)
            return {"ok": True, "id": existing.id, "replayed": True, "status": existing.status}

        material = ViralMaterial(
            platform=platform,
            url=normalized_url,
            title=str(meta.get("title") or source.stem)[:500],
            views=0,
            status=ViralStatus.NEW,
        )
        db.add(material)
        db.flush()

        canonical = _copy_source(source, platform, material.id, token)

        db.commit()
        committed = True
        # A committed material is discoverable by URL if the process stops before this marker.
        _write_used(claim, token, material.id)
        release_claim_lock()
        try:
            claim.unlink(missing_ok=True)
        except OSError:
            pass
        return {"ok": True, "id": material.id, "replayed": False}
    except Exception as exc:
        db.rollback()
        if canonical and not committed:
            try:
                canonical.unlink(missing_ok=True)
            except OSError:
                pass
        if not committed:
            try:
                if used.exists():
                    used.unlink()
                if claim.exists():
                    os.replace(claim, sidecar)
            except OSError:
                pass
        return {"ok": False, "msg": f"Không đưa được file vào hàng reup: {str(exc)[:160]}"}
    finally:
        release_claim_lock()

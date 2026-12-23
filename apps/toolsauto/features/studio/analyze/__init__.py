"""
Bước ``analyze`` — đúng một việc: đọc một asset **một lần** rồi lưu vào ``studio_analysis``.

- ``probe``: thời lượng, khung, có tiếng hay không (ghi luôn lên asset — compose / render cần).
- ``transcript``: ``{"lang", "lines"}`` — ngôn ngữ Whisper nhận ra + lời thoại kèm mốc giây, đã lọc câu
  bịa. Phụ đề, lồng tiếng, chia đoạn đều đọc lại đây.
- ``silences`` / ``scenes``: ranh giới để cắt gọn và chia đoạn.

Kết quả đã có thì bỏ qua — chạy lại bước này không tốn thêm Whisper.
payload ``analyze``: danh sách kind muốn chạy (mặc định theo loại asset).
"""
from __future__ import annotations

from dataclasses import asdict

from sqlalchemy.orm import Session

from toolsauto.core.database.models import StudioAnalysis, StudioAsset, StudioTask
from toolsauto.core.media import segments, speech
from toolsauto.core.media.video import VideoMediaError, probe_video
from toolsauto.features.studio.contracts import StageError, StageResult

DEFAULT_KINDS = {
    "video": ("probe", "transcript", "silences", "scenes"),
    "audio": ("probe", "transcript"),
    "image": ("probe",),
}


def probe(path: str) -> dict:
    """``{"duration", "width", "height", "has_audio"}`` từ ffprobe. Hỏng thì ném — không đoán số."""
    try:
        info = probe_video(path, timeout=60)
    except VideoMediaError as exc:
        raise StageError(f"ffprobe hỏng: {exc}") from exc
    return {
        "duration": info.duration,
        "width": info.width,
        "height": info.height,
        "has_audio": info.has_audio,
    }


def _compute(kind: str, asset: StudioAsset, language: str | None = None) -> object:
    if kind == "probe":
        return probe(asset.path)
    if kind == "transcript":
        if not asset.has_audio:
            return {"lang": None, "lines": []}
        lines, lang = speech.transcribe(asset.path, language=language)  # None = Whisper tự nhận
        return {"lang": lang, "lines": [{"start": x["start"], "end": x["end"], "text": x["text"]} for x in lines]}
    if kind == "silences":
        return [asdict(s) for s in segments.silences(asset.path)] if asset.has_audio else []
    if kind == "scenes":
        return segments.scene_changes(asset.path)
    raise StageError(f"không có kiểu phân tích {kind!r}", retryable=False)


def run(db: Session, task: StudioTask) -> StageResult:
    asset = db.get(StudioAsset, task.asset_id) if task.asset_id else None
    if asset is None:
        raise StageError(f"không có asset #{task.asset_id}", retryable=False)
    kinds = (task.payload or {}).get("analyze") or DEFAULT_KINDS.get(asset.kind, ("probe",))
    if "probe" in kinds:  # probe trước: transcript / silences cần biết có tiếng hay không
        kinds = ["probe", *[k for k in kinds if k != "probe"]]

    # PLAN-157: ngôn ngữ audio chọn lúc tải lên (Audio→Doc); trống / "auto" → Whisper tự nhận.
    language = str((task.payload or {}).get("language") or "").strip().lower() or None
    if language == "auto":
        language = None
    done = {r.kind for r in db.query(StudioAnalysis.kind).filter_by(asset_id=asset.id)}
    ran = []
    for kind in kinds:
        if kind in done:
            continue
        data = _compute(kind, asset, language)
        if kind == "probe":
            asset.duration = data["duration"] or None
            asset.width = data["width"] or None
            asset.height = data["height"] or None
            asset.has_audio = data["has_audio"]
        db.add(StudioAnalysis(asset_id=asset.id, kind=kind, data=data))
        db.commit()
        ran.append(kind)
    return StageResult(asset_id=asset.id, note=("đã chạy " + ", ".join(ran)) if ran else "đã có sẵn")

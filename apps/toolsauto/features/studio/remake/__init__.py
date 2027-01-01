"""
Bước ``remake`` (PLAN-285) — đúng một việc: video mẫu → video mới do Muse tạo, cùng nhịp cảnh và động tác.

Lượt đầu: đo video mẫu, chia đoạn, nhờ AI đọc từng dải khung hình để ghi **động tác, góc máy** (không ghi mặt, dáng,
trang phục). Mỗi lượt sau tạo tối đa ``AT_ONCE`` đoạn cùng lúc rồi trả ``again`` để hàng việc xen được việc khác và
bot tắt giữa chừng thì làm tiếp. Đoạn nối cảnh phải chờ đoạn trước vì cần khung cuối của nó. Lượt cuối ghép các
đoạn, đưa file cho ``intake``.

Khung hình của người trong video mẫu không bao giờ được gửi làm ảnh đầu vào để tạo video: nhân vật luôn là người mới
(``plan.CHARACTERS``). Ảnh đầu vào duy nhất là khung cuối của chính đoạn AI vừa tạo.

Hỏng hẳn thì giữ video mẫu và các đoạn đã xong trong ``KEEP_SEC`` để bấm «Làm tiếp» (``resume``), khỏi tốn hạn mức làm lại.
"""
from __future__ import annotations

import logging
import shutil
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy.orm import Session

from toolsauto.core.ai.use_cases import AIUseCases
from toolsauto.core.database.models import StudioTask
from toolsauto.core.media import ffmpeg_path, segments
from toolsauto.core.media.video import VideoInfo, VideoMediaError, probe_video
from toolsauto.features.studio import notify, paths
from toolsauto.features.studio.contracts import Stage, StageError, StageResult, TaskStatus
from toolsauto.features.studio.remake import muse, plan

logger = logging.getLogger(__name__)

SHEET_FRAMES = 8
AT_ONCE = 2  # mỗi tài khoản Muse làm một việc một lúc (đọc ảnh cũng vậy); đang có hai tài khoản
FPS = 30
KEEP_SEC = 7 * 86400


def _ffmpeg(*args: str) -> None:
    cmd = [ffmpeg_path.ffmpeg_bin(), "-hide_banner", "-loglevel", "error", "-y", *args]
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=True)
    except subprocess.CalledProcessError as exc:
        raise StageError(f"ffmpeg hỏng: {(exc.stderr or '').strip()[-300:]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise StageError("ffmpeg chạy quá 5 phút") from exc


def _probe(path: Path) -> VideoInfo:
    try:
        return probe_video(path, timeout=60)
    except VideoMediaError as exc:
        raise StageError(f"không đọc được video: {exc}", retryable=False) from exc


def _describe(sample: Path, seg: dict, work: Path) -> dict:
    sheet = work / f"sheet{seg['start']}.jpg"
    _ffmpeg("-ss", str(seg["start"]), "-t", str(seg["len"]), "-i", str(sample),
            "-vf", f"fps={SHEET_FRAMES / seg['len']:.4f},scale=270:-2,tile=4x2", "-frames:v", "1", str(sheet))
    ask = plan.ASK.format(n=SHEET_FRAMES, sec=seg["len"])
    text, _meta = AIUseCases.describe_image(ask, str(sheet))
    found = plan.parse(text or "") or plan.parse(muse.read_image(ask, sheet))
    if found is None:
        raise StageError("AI không đọc được động tác trong video mẫu")
    return found


def _start(state: dict, sample: Path, work: Path) -> dict:
    info = _probe(sample)
    if not info.has_video or info.duration < plan.MIN_SCENE_SEC:
        raise StageError("video mẫu quá ngắn hoặc không có hình", retryable=False)
    segs = plan.split(info.duration, segments.scene_changes(str(sample)))
    with ThreadPoolExecutor(AT_ONCE) as pool:
        segs = [{**s, **seen} for s, seen in zip(segs, pool.map(lambda s: _describe(sample, s, work), segs))]
    ratio, width, height = plan.size_for(info.width, info.height)
    return {**state, "sample": str(sample), "segments": segs, "size": ratio, "width": width, "height": height,
            "audio": bool(state.get("keep_audio") and info.has_audio), "cut": info.duration > plan.MAX_SEC}


def _make(state: dict, i: int, work: Path) -> None:
    seg = state["segments"][i]
    frame = None
    if seg["cont"]:
        # Khung cuối phần được dùng của đoạn trước, không phải khung cuối của file 5 giây.
        frame = work / f"last{i - 1}.jpg"
        _ffmpeg("-ss", f"{max(0.0, state['segments'][i - 1]['len'] - 0.1):.3f}", "-i", str(work / f"c{i - 1}.mp4"),
                "-frames:v", "1", "-q:v", "2", str(frame))
    text = plan.prompt(seg, character=state["character"], outfit=state["outfit"], setting=state.get("setting") or "",
                       has_person=seg["has_person"])
    out = work / f"c{i}.mp4"
    muse.make_clip(text, state["size"], out, frame)
    if _probe(out).duration < seg["len"] - 0.5:
        out.unlink()
        raise StageError(f"đoạn {i + 1} Muse trả ngắn hơn cần")


def _join(state: dict, work: Path, out: Path) -> None:
    segs, w, h = state["segments"], state["width"], state["height"]
    inputs = [x for i in range(len(segs)) for x in ("-i", str(work / f"c{i}.mp4"))]
    chains = [
        f"[{i}:v]fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,"
        f"tpad=stop_mode=clone:stop_duration=1,trim=duration={s['len']},setpts=PTS-STARTPTS[v{i}]"
        for i, s in enumerate(segs)
    ]
    graph = ";".join(chains) + ";" + "".join(f"[v{i}]" for i in range(len(segs))) + f"concat=n={len(segs)}:v=1[v]"
    sound = ["-i", state["sample"]] if state["audio"] else []
    total = sum(s["len"] for s in segs)
    _ffmpeg(*inputs, *sound, "-filter_complex", graph, "-map", "[v]",
            *(["-map", f"{len(segs)}:a:0", "-c:a", "aac", "-b:a", "160k"] if state["audio"] else []),
            "-t", f"{total:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(out))


def _step(task: StudioTask, state: dict, work: Path) -> StageResult:
    if not state.get("segments"):
        sample = Path(str((task.payload or {}).get("path") or ""))
        if not sample.is_file():
            raise StageError("không thấy file video mẫu", retryable=False)
        state = _start(state, sample, work)
        note = f"chia {len(state['segments'])} đoạn" + (f", chỉ làm {plan.MAX_SEC:.0f} giây đầu" if state["cut"] else "")
        return StageResult(payload={"remake": state}, again=True, note=note)
    total = len(state["segments"])
    have = {i for i in range(total) if (work / f"c{i}.mp4").is_file()}
    ready = [i for i in range(total) if i not in have and (not state["segments"][i]["cont"] or i - 1 in have)][:AT_ONCE]
    with ThreadPoolExecutor(AT_ONCE) as pool:
        made = [pool.submit(_make, state, i, work) for i in ready]
    for job in made:  # đoạn kia đã xong thì file còn đó, lượt thử lại chỉ làm đoạn hỏng
        job.result()
    done = len(have) + len(ready)
    if done < total:
        return StageResult(payload={"remake": {**state, "done": done}}, again=True, note=f"đã tạo {done}/{total} đoạn")
    out = paths.inbox_dir() / f"muse{task.id}-{uuid.uuid4().hex[:8]}.mp4"
    _join(state, work, out)
    Path(state["sample"]).unlink(missing_ok=True)
    shutil.rmtree(work, ignore_errors=True)
    return StageResult(payload={"path": str(out), "move": True, "remake": None}, note=f"đã ghép {total} đoạn")


def _files(task: StudioTask) -> tuple[Path, Path | None]:
    """(thư mục các đoạn, video mẫu) của việc này."""
    payload = task.payload or {}
    state = payload.get("remake") or {}
    sample = state.get("sample") or payload.get("path")
    return paths.work_dir() / (state.get("work") or f"remake{task.id}"), Path(str(sample)) if sample else None


def _drop(task: StudioTask) -> None:
    work, sample = _files(task)
    shutil.rmtree(work, ignore_errors=True)
    if sample:
        sample.unlink(missing_ok=True)


def _made(task: StudioTask) -> tuple[int, int]:
    total = len(((task.payload or {}).get("remake") or {}).get("segments") or [])
    work, _sample = _files(task)
    return sum((work / f"c{i}.mp4").is_file() for i in range(total)), total


def _failed(db: Session):
    return db.query(StudioTask).filter(StudioTask.stage == str(Stage.REMAKE), StudioTask.status == TaskStatus.FAILED)


def sweep(db: Session, now: float | None = None) -> None:
    """Xoá file của việc hỏng quá ``KEEP_SEC`` mà không ai bấm làm tiếp."""
    for old in _failed(db).filter(StudioTask.finished_at < (time.time() if now is None else now) - KEEP_SEC):
        _drop(old)


def can_resume(task: StudioTask) -> bool:
    if task.stage != str(Stage.REMAKE) or task.status != TaskStatus.FAILED:
        return False
    work, sample = _files(task)
    return bool(work.is_dir() and sample and sample.is_file())


def resume(db: Session, root_id: int) -> StudioTask:
    """«Làm tiếp»: xếp lại đúng bước đã hỏng của việc gốc ``root_id``; đoạn nào có file rồi thì không làm lại."""
    task = db.get(StudioTask, root_id)
    while task is not None:
        child = db.query(StudioTask).filter(StudioTask.parent_id == task.id).order_by(StudioTask.id).first()
        if child is None:
            break
        task = child
    if task is None or not can_resume(task):
        raise ValueError("việc này không làm tiếp được: chưa hỏng hẳn hoặc file đã dọn")
    # Điều kiện trạng thái nằm trong câu lệnh: bấm hai lần liền cũng chỉ xếp lại một lần.
    _failed(db).filter(StudioTask.id == task.id).update(
        {StudioTask.status: TaskStatus.QUEUED, StudioTask.attempts: 0, StudioTask.error: None, StudioTask.finished_at: None,
         StudioTask.claimed_by: None, StudioTask.claimed_at: None, StudioTask.run_after: int(time.time())},
        synchronize_session=False)
    db.commit()
    db.refresh(task)
    return task


def run(db: Session, task: StudioTask) -> StageResult:
    state = dict((task.payload or {}).get("remake") or {})
    if state.get("character") not in plan.CHARACTERS or state.get("outfit") not in plan.OUTFITS:
        raise StageError("thiếu nhân vật hoặc trang phục", retryable=False)
    state.setdefault("work", f"remake{task.id}")
    work = paths.work_dir() / state["work"]
    work.mkdir(exist_ok=True)
    if not state.get("segments"):
        sweep(db)
    try:
        return _step(task, state, work)
    except StageError as exc:
        if not exc.retryable or int(task.attempts or 0) >= int(task.max_attempts or 1):
            keep = exc.retryable  # lỗi không thử lại được là do chính video mẫu, giữ cũng vô ích
            made = _made(task) if keep else None
            if not keep:
                _drop(task)
            notify.remake_failed((task.payload or {}).get("title"), str(exc), made)
        raise

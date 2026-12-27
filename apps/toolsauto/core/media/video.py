"""Feature-neutral ffprobe and output-file helpers for video features."""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from toolsauto.core.media import ffmpeg_path


class VideoMediaError(RuntimeError):
    """Probe, validation, or promotion failed for a media file."""


@dataclass(frozen=True)
class VideoInfo:
    duration: float = 0.0
    width: int = 0
    height: int = 0
    has_video: bool = False
    has_audio: bool = False
    fps: float = 30.0
    sample_rate: int = 44100

    def as_dict(self) -> dict[str, Any]:
        """Return a serialization-friendly metadata mapping."""
        return {
            "duration": self.duration,
            "width": self.width,
            "height": self.height,
            "has_video": self.has_video,
            "has_audio": self.has_audio,
            "fps": self.fps,
            "sample_rate": self.sample_rate,
        }


@dataclass(frozen=True)
class VideoOutputPolicy:
    """Explicit output thresholds selected by the calling feature."""

    min_bytes: int = 1
    min_width: int = 1
    min_height: int = 1
    min_duration_sec: float = 0.0
    max_duration_sec: float | None = None
    source_duration_sec: float | None = None
    max_duration_tolerance_sec: float = 1.0
    expected_duration_sec: float | None = None
    min_expected_duration_ratio: float | None = None


class VideoProbeTimeout(VideoMediaError):
    """ffprobe quá giờ: máy bận, chưa kết luận được gì về file (PLAN-271)."""


def _rate(value: Any, default: float) -> float:
    if value is None or value == "" or value == "0/0":
        return default
    try:
        raw = str(value).strip()
        if "/" in raw:
            numerator, denominator = raw.split("/", 1)
            den = float(denominator)
            if den == 0:
                return default
            return float(numerator) / den
        return float(raw)
    except (TypeError, ValueError, ZeroDivisionError):
        return default


def probe_video(path: str | Path, *, timeout: int = 15, ffprobe: str | None = None) -> VideoInfo:
    """Read media metadata, raising a useful error instead of guessing on probe failure."""
    media_path = Path(path)
    if not media_path.is_file():
        raise VideoMediaError(f"Video file not found: {media_path}")
    cmd = [
        ffprobe or ffmpeg_path.ffprobe_bin(), "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(media_path),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        raise VideoProbeTimeout(f"ffprobe failed: {exc}") from exc
    except OSError as exc:
        raise VideoMediaError(f"ffprobe failed: {exc}") from exc
    if proc.returncode != 0:
        raise VideoMediaError(f"ffprobe failed: {(proc.stderr or '').strip()[-500:]}")
    try:
        data = json.loads(proc.stdout or "{}")
    except (TypeError, json.JSONDecodeError) as exc:
        raise VideoMediaError(f"ffprobe returned invalid JSON: {exc}") from exc

    streams = data.get("streams") or []
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    try:
        duration = float((data.get("format") or {}).get("duration") or 0.0)
        width = int((video or {}).get("width") or 0)
        height = int((video or {}).get("height") or 0)
        sample_rate = int((audio or {}).get("sample_rate") or 44100)
    except (TypeError, ValueError) as exc:
        raise VideoMediaError(f"ffprobe returned invalid metadata: {exc}") from exc

    fps = _rate((video or {}).get("avg_frame_rate") or (video or {}).get("r_frame_rate"), 30.0)
    if fps < 12 or fps > 60:
        fps = 30.0
    if sample_rate < 8000 or sample_rate > 96000:
        sample_rate = 44100
    return VideoInfo(
        duration=max(0.0, duration), width=max(0, width), height=max(0, height),
        has_video=video is not None, has_audio=audio is not None,
        fps=round(fps, 3), sample_rate=sample_rate,
    )


def validate_video_info(path: str | Path, info: VideoInfo, policy: VideoOutputPolicy) -> None:
    """Raise ``VideoMediaError`` when a probed file misses its caller's quality gate."""
    media_path = Path(path)
    if not media_path.is_file():
        raise VideoMediaError("Output file missing after processing")
    size = media_path.stat().st_size
    if size < policy.min_bytes:
        raise VideoMediaError(f"Output too small ({size} bytes)")
    if not info.has_video:
        raise VideoMediaError("Output has no video stream")
    if info.width < policy.min_width or info.height < policy.min_height:
        raise VideoMediaError(f"Output resolution too small ({info.width}x{info.height})")
    if info.duration < policy.min_duration_sec:
        raise VideoMediaError(f"Output duration too short ({info.duration:.2f}s)")
    if (
        policy.max_duration_sec is not None
        and policy.source_duration_sec is not None
        and policy.source_duration_sec > policy.max_duration_sec
        and info.duration > policy.max_duration_sec + policy.max_duration_tolerance_sec
    ):
        raise VideoMediaError(
            f"Output duration exceeds cap ({info.duration:.2f}s > {policy.max_duration_sec}s)"
        )
    if (
        policy.expected_duration_sec is not None
        and policy.min_expected_duration_ratio is not None
        and info.duration < policy.expected_duration_sec * policy.min_expected_duration_ratio
    ):
        raise VideoMediaError(
            f"Output too short ({info.duration:.1f}s / {policy.expected_duration_sec:.1f}s expected)"
        )


def promote_video_output(
    temp_path: str | Path,
    output_path: str | Path,
    policy: VideoOutputPolicy,
    *,
    info: VideoInfo | None = None,
    timeout: int = 15,
    ffprobe: str | None = None,
) -> VideoInfo:
    """Validate a temporary output and atomically replace the final path only on success."""
    temp = Path(temp_path)
    output = Path(output_path)
    try:
        info = info or probe_video(temp, timeout=timeout, ffprobe=ffprobe)
        validate_video_info(temp, info, policy)
        os.replace(temp, output)
    except (VideoMediaError, OSError) as exc:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        if isinstance(exc, VideoMediaError):
            raise
        raise VideoMediaError(f"Cannot replace output: {exc}") from exc
    return info

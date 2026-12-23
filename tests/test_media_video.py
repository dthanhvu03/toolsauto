from __future__ import annotations

import json
import subprocess

import pytest

from toolsauto.core.media import video


def _probe_result(payload: dict, *, returncode: int = 0, stderr: str = ""):
    return subprocess.CompletedProcess([], returncode, json.dumps(payload), stderr)


def test_probe_video_parses_stream_metadata(tmp_path, monkeypatch):
    path = tmp_path / "source.mp4"
    path.write_bytes(b"source")
    monkeypatch.setattr(
        video.subprocess,
        "run",
        lambda *args, **kwargs: _probe_result({
            "format": {"duration": "12.5"},
            "streams": [
                {"codec_type": "video", "width": 1080, "height": 1920, "avg_frame_rate": "30000/1001"},
                {"codec_type": "audio", "sample_rate": "48000"},
            ],
        }),
    )

    info = video.probe_video(path)

    assert info.duration == 12.5
    assert (info.width, info.height, info.fps, info.sample_rate) == (1080, 1920, 29.97, 48000)
    assert info.has_video and info.has_audio


def test_probe_video_rejects_ffprobe_failure(tmp_path, monkeypatch):
    path = tmp_path / "source.mp4"
    path.write_bytes(b"source")
    monkeypatch.setattr(video.subprocess, "run", lambda *a, **k: _probe_result({}, returncode=1, stderr="bad media"))

    with pytest.raises(video.VideoMediaError, match="bad media"):
        video.probe_video(path)


def test_validate_video_info_reports_quality_gate(tmp_path):
    path = tmp_path / "short.mp4"
    path.write_bytes(b"x" * 128)
    policy = video.VideoOutputPolicy(
        min_bytes=64, min_width=180, min_height=180, min_duration_sec=1.5,
        max_duration_sec=10, source_duration_sec=20,
    )

    with pytest.raises(video.VideoMediaError, match="duration exceeds cap"):
        video.validate_video_info(
            path,
            video.VideoInfo(duration=12, width=640, height=360, has_video=True),
            policy,
        )


def test_promote_video_output_replaces_only_after_validation(tmp_path, monkeypatch):
    temp = tmp_path / "output.tmp.mp4"
    final = tmp_path / "output.mp4"
    temp.write_bytes(b"x" * 128)
    final.write_bytes(b"old")
    monkeypatch.setattr(
        video,
        "probe_video",
        lambda *a, **k: video.VideoInfo(duration=3, width=640, height=360, has_video=True),
    )

    info = video.promote_video_output(
        temp, final, video.VideoOutputPolicy(min_bytes=64, min_width=180, min_height=180, min_duration_sec=1.5)
    )

    assert info.duration == 3
    assert final.read_bytes() == b"x" * 128
    assert not temp.exists()


def test_promote_video_output_keeps_previous_file_when_gate_fails(tmp_path, monkeypatch):
    temp = tmp_path / "output.tmp.mp4"
    final = tmp_path / "output.mp4"
    temp.write_bytes(b"x" * 128)
    final.write_bytes(b"old")
    monkeypatch.setattr(
        video,
        "probe_video",
        lambda *a, **k: video.VideoInfo(duration=0.5, width=640, height=360, has_video=True),
    )

    with pytest.raises(video.VideoMediaError, match="too short"):
        video.promote_video_output(
            temp, final, video.VideoOutputPolicy(min_bytes=64, min_width=180, min_height=180, min_duration_sec=1.5)
        )

    assert final.read_bytes() == b"old"
    assert not temp.exists()


def test_reup_fallback_marks_skipped_transform_stages(tmp_path, monkeypatch):
    from toolsauto.features.viral_intake import reup_processor
    from toolsauto.features.viral_intake.reup_processor import ReupProcessor

    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    info = {"duration": 5.0, "width": 640, "height": 360, "has_video": True, "has_audio": True}
    calls = {"count": 0}

    monkeypatch.setattr(reup_processor, "load_reup_config", lambda: {})
    monkeypatch.setattr(ReupProcessor, "_configured_max_duration", classmethod(lambda cls: 90.0))
    monkeypatch.setattr(ReupProcessor, "_get_video_info", staticmethod(lambda path: info))
    monkeypatch.setattr(ReupProcessor, "_resolve_logo_path", classmethod(lambda cls: None))
    monkeypatch.setattr(
        ReupProcessor,
        "_build_filter_chain",
        classmethod(lambda cls, *args, **kwargs: ("null", 1.0, {})),
    )

    def fake_run(command, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            return subprocess.CompletedProcess(command, 1, "", "encode failed")
        from pathlib import Path

        Path(command[-1]).write_bytes(b"fallback output")
        return subprocess.CompletedProcess(command, 0, "", "")

    def fake_promote(cls, temp_path, output_path, input_info, max_duration):
        from pathlib import Path

        Path(temp_path).replace(output_path)
        return info, None

    monkeypatch.setattr(reup_processor.subprocess, "run", fake_run)
    monkeypatch.setattr(ReupProcessor, "_promote_temp", classmethod(fake_promote))

    result = ReupProcessor.process(str(source), platform="tiktok")

    assert result.success is True
    assert result.metrics["mode"] == "fast_trim"
    assert result.metrics["fallback"] is True
    assert "subtitle" in result.metrics["skipped_stages"]
    assert result.metrics["head_trim_applied_sec"] == 0.0
    assert result.metrics["warnings"]

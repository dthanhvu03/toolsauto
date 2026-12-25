"""Lượt nén chính của video reup: file phải đủ nhẹ để Buffer tải, video dài không bị hết giờ giữa chừng."""

from types import SimpleNamespace

import toolsauto.features.viral_intake.reup_processor as rp


def test_thoi_gian_cho_theo_do_dai():
    assert rp.encode_timeout_sec(0) == 300
    assert rp.encode_timeout_sec(60) == 300
    assert rp.encode_timeout_sec(600) == 2400


def test_luot_nen_chinh_dung_veryfast_va_cho_theo_do_dai(monkeypatch, tmp_path):
    source = tmp_path / "viral_1_a.mp4"
    source.write_bytes(b"x")
    monkeypatch.setattr(rp.ReupProcessor, "_get_video_info", staticmethod(
        lambda path: {"duration": 600.0, "width": 1080, "height": 1920, "has_audio": True}))
    monkeypatch.setattr(rp.ReupProcessor, "_configured_max_duration", classmethod(lambda cls: float(cls.NO_CUT_DURATION)))
    monkeypatch.setattr(rp, "load_reup_config", lambda: {})
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return SimpleNamespace(returncode=1, stderr="dừng ở đây", stdout="")

    monkeypatch.setattr(rp.subprocess, "run", fake_run)
    rp.ReupProcessor.process(str(source), platform="tiktok", preset="safe", force=True)

    cmd, kwargs = calls[0]
    assert cmd[cmd.index("-preset") + 1] == "veryfast"
    assert kwargs["timeout"] == 2400

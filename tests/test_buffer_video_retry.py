"""Buffer không đọc được video thì chờ, kiểm link rồi gửi lại; video chủ bot bảo xếp lại được đi trước. Không gọi mạng."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import toolsauto.features.buffer.adapter as adapter
import toolsauto.features.buffer.queue_job as qj
from toolsauto.constants import JobStatus, ViralStatus
from toolsauto.core.database.models import Base, Job, ViralMaterial
from toolsauto.features.buffer.client import BufferError

UNREADABLE = "Invalid post: Video could not be read from its URL."


class _Client:
    def __init__(self, *errors):
        self.errors = list(errors)
        self.calls = 0

    def create_post(self, **_fields):
        self.calls += 1
        if self.errors:
            raise BufferError(self.errors.pop(0))
        return {"id": "p1"}


@pytest.fixture
def waits(monkeypatch):
    seen: list[int] = []
    monkeypatch.setattr(adapter.time, "sleep", seen.append)
    monkeypatch.setattr(adapter, "media_alive", lambda _url: True)
    return seen


def _send(client):
    return adapter.create_post_with_retry(client, SimpleNamespace(id=1), text="x", media_url="https://v/1.mp4")


def test_gui_lai_khi_link_song_lai(waits):
    client = _Client(UNREADABLE)
    assert _send(client) == {"id": "p1"}
    assert (client.calls, waits) == (2, [15])


def test_gui_lai_toi_da_hai_lan(waits):
    client = _Client(*[UNREADABLE] * 5)
    with pytest.raises(BufferError, match="could not be read"):
        _send(client)
    assert (client.calls, waits) == (3, [15, 45])


def test_link_con_chet_thi_khong_ton_luot_goi(waits, monkeypatch):
    monkeypatch.setattr(adapter, "media_alive", lambda _url: False)
    client = _Client(UNREADABLE)
    with pytest.raises(BufferError):
        _send(client)
    assert (client.calls, waits) == (1, [15, 45])


@pytest.mark.parametrize("error", ["Buffer HTTP 429.", "Khong goi duoc Buffer: ReadTimeout", "Video width must be at least 360px"])
def test_loi_khac_khong_gui_lai(waits, error):
    client = _Client(error)
    with pytest.raises(BufferError):
        _send(client)
    assert (client.calls, waits) == (1, [])


def test_video_duoc_bao_xep_lai_di_truoc(monkeypatch, tmp_path):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    for n in range(1, 5):
        db.add(ViralMaterial(id=n, platform="tiktok", url=f"https://t/{n}", status=ViralStatus.READY, ai_caption="chữ", target_page="ch"))
    # 3 và 4 từng hỏng lúc đăng; 4 hỏng thêm lần nữa sau khi ghi danh sách nên về cuối hàng.
    for n, created in ((3, 50), (4, 150)):
        db.add(Job(platform="buffer", viral_material_id=n, external_post_id=f"p{n}", status=JobStatus.FAILED, target_page="ch",
                   schedule_ts=1, created_at=created, last_error=f"{qj.PUBLISH_ERROR_PREFIX}: x"))
    db.commit()
    order: list[int] = []
    monkeypatch.setattr(qj, "_channel_blocked_quietly", lambda _cid: None)
    monkeypatch.setattr(qj, "auto_schedule_ready", lambda _db, mid: (order.append(mid) or True, "ok"))
    monkeypatch.setattr(qj, "REQUEUE_FILE", tmp_path / "buffer_requeue.json")

    qj.sweep_unscheduled_ready(db)
    assert order == [1, 2, 3, 4]

    order.clear()
    qj.REQUEUE_FILE.write_text(json.dumps({"set_at": 100, "ids": [3, 4]}), encoding="utf-8")
    qj.sweep_unscheduled_ready(db)
    assert order == [3, 1, 2, 4]

    qj.REQUEUE_FILE.write_text("hỏng", encoding="utf-8")
    assert qj.requeue_first(db) == set()

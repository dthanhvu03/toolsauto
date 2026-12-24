"""AI hỏng thì không chế lời mẫu; video nằm chờ và được viết lại sau."""
from __future__ import annotations

import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from toolsauto.core import orchestrator as orch
from toolsauto.core import settings as runtime_settings
from toolsauto.core.database.core import Base
from toolsauto.core.database.models import ViralMaterial
from toolsauto.core.notifier.service import NotifierService
from toolsauto.features.viral_intake import processor
from toolsauto.features.viral_intake.processor import CAPTION_RETRY_SEC, retry_failed_caption
from toolsauto.features.viral_intake.service import ViralService


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(runtime_settings, "get_bool", lambda *a, **k: True)
    monkeypatch.setattr(orch, "release_whisper_model", lambda *a, **k: None)
    with sessionmaker(bind=engine)() as session:
        yield session


@pytest.fixture
def told(monkeypatch):
    sent: list[int] = []
    monkeypatch.setattr(NotifierService, "notify_caption_ready", classmethod(lambda cls, mat: sent.append(mat.id)))
    return sent


def _mat(db, n, **over):
    row = dict(platform="tiktok", url=f"https://t/{n}", title=f"v{n}", status="READY",
               ai_caption_error="hỏng", ai_caption_at=int(time.time()) - CAPTION_RETRY_SEC - 100 + n)
    row.update(over)
    mat = ViralMaterial(**row)
    db.add(mat)
    db.commit()
    return mat


def _writer(monkeypatch, ok, *, stamp=True):
    calls: list[int] = []

    def write(db, mat_id, notify=True):
        calls.append(mat_id)
        mat = db.get(ViralMaterial, mat_id)
        if ok:
            mat.ai_caption, mat.ai_caption_error = "lời thật", None
        if stamp:
            mat.ai_caption_at = int(time.time())
        db.commit()
        return ok, "x"

    monkeypatch.setattr(ViralService, "generate_caption_for_material", staticmethod(write))
    return calls


def test_success_moves_straight_to_the_next_video(db, told, monkeypatch):
    a, b = _mat(db, 1), _mat(db, 2)
    calls = _writer(monkeypatch, True)
    assert [retry_failed_caption(db) for _ in range(3)] == [a.id, b.id, None]
    assert calls == told == [a.id, b.id]


def test_failure_waits_then_tries_another_video(db, told, monkeypatch):
    a, b = _mat(db, 1), _mat(db, 2)
    _writer(monkeypatch, False, stamp=False)
    assert retry_failed_caption(db) == a.id
    assert retry_failed_caption(db) is None
    now = time.time()
    monkeypatch.setattr(processor.time, "time", lambda: now + CAPTION_RETRY_SEC + 5)
    assert retry_failed_caption(db) == b.id
    assert told == []


def test_only_ready_videos_whose_last_try_failed(db, told, monkeypatch):
    _mat(db, 1, status="FAILED")
    _mat(db, 2, ai_caption="đã có lời")
    _mat(db, 3, ai_caption_error=None)
    calls = _writer(monkeypatch, True)
    assert retry_failed_caption(db) is None
    assert calls == []


def test_every_ai_down_raises_instead_of_a_stock_line():
    class Dead:
        def ask_with_file(self, *a):
            return None

    writer = orch.ContentOrchestrator.__new__(orch.ContentOrchestrator)
    writer.gemini = Dead()
    with pytest.raises(orch.OutputContractViolation):
        writer._fallback_rpa_generation("p", "x.jpg", {"caption": ""})

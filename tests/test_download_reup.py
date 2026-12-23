import json
import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import toolsauto.config as config
from toolsauto.core.database.models import ViralMaterial
from toolsauto.features.viral_intake.download_reup import adopt_download
from toolsauto.features.viral_intake import download_reup
from toolsauto.features.viral_intake.intake import normalize_source_url
from toolsauto.features.viral_intake.service import ViralService


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'viral.sqlite'}")
    ViralMaterial.__table__.create(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture
def roots(tmp_path, monkeypatch):
    downloads = tmp_path / "tai-ve"
    month = downloads / "2026-11"
    month.mkdir(parents=True)
    reup = tmp_path / "reup"
    monkeypatch.setattr(config, "DOWNLOADS_DIR", downloads)
    monkeypatch.setattr(config, "REUP_DIR", reup)
    return downloads, month, reup


def _metadata(month, token="a" * 32, name="source.mp4", url="https://youtu.be/abc"):
    source = month / name
    source.write_bytes(b"cached-video")
    (month / f".reup-{token}.json").write_text(json.dumps({
        "path": name, "url": url, "platform": "youtube", "title": "Cached title", "created_at": int(time.time()),
    }), encoding="utf-8")
    return source, token


def test_adopt_creates_material_and_reuses_existing_file_once(db, roots):
    _, month, reup = roots
    original, token = _metadata(month)

    result = adopt_download(db, token)

    assert result == {"ok": True, "id": 1, "replayed": False}
    material = db.query(ViralMaterial).one()
    assert material.status == "NEW" and material.platform == "youtube"
    canonical = reup / "youtube" / f"viral_{material.id}_{token[:8]}.mp4"
    assert canonical.read_bytes() == original.read_bytes()
    assert original.is_file(), "raw download remains available"
    assert not (reup / "youtube" / f"viral_{material.id}_{token[:8]}.mp4").name.endswith("_reup.mp4")

    replay = adopt_download(db, token)
    assert replay == {"ok": True, "id": 1, "replayed": True, "status": "NEW"}
    assert db.query(ViralMaterial).count() == 1


@pytest.mark.parametrize("path", ["../escape.mp4", "/tmp/escape.mp4"])
def test_invalid_metadata_path_cannot_escape_download_root(db, roots, path):
    _, month, reup = roots
    token = "b" * 32
    outside = month.parent / "escape.mp4"
    outside.write_bytes(b"outside")
    (month / f".reup-{token}.json").write_text(json.dumps({
        "path": path, "url": "https://youtu.be/abc", "platform": "youtube", "title": "Bad", "created_at": int(time.time()),
    }), encoding="utf-8")

    result = adopt_download(db, token)

    assert not result["ok"]
    assert db.query(ViralMaterial).count() == 0
    assert not reup.exists()
    assert outside.read_bytes() == b"outside"


def test_invalid_or_missing_token_has_no_db_or_filesystem_side_effect(db, roots):
    _, _, reup = roots
    assert not adopt_download(db, "../bad")["ok"]
    assert not adopt_download(db, "c" * 32)["ok"]
    assert db.query(ViralMaterial).count() == 0
    assert not reup.exists()


def test_existing_new_material_adopts_download_without_changing_its_metadata(db, roots):
    _, month, reup = roots
    original, token = _metadata(month)
    material = ViralMaterial(
        url=normalize_source_url("https://youtu.be/abc"), platform="youtube", status="NEW",
        title="Existing title", views=900, target_page="https://example.test/page",
    )
    db.add(material)
    db.commit()

    result = adopt_download(db, token)

    assert result == {"ok": True, "id": material.id, "replayed": True, "status": "NEW"}
    assert db.query(ViralMaterial).count() == 1
    db.refresh(material)
    assert (material.title, material.views, material.target_page, material.status) == (
        "Existing title", 900, "https://example.test/page", "NEW",
    )
    canonical = reup / "youtube" / f"viral_{material.id}_{token[:8]}.mp4"
    assert ViralService.find_source_path(material.id, material.platform) == str(canonical)
    assert canonical.read_bytes() == original.read_bytes() == b"cached-video"


def test_existing_new_material_keeps_its_current_source(db, roots):
    _, month, reup = roots
    original, token = _metadata(month)
    material = ViralMaterial(url=normalize_source_url("https://youtu.be/abc"), platform="youtube", status="NEW")
    db.add(material)
    db.commit()
    canonical = reup / "youtube" / f"viral_{material.id}_existing.mp4"
    canonical.parent.mkdir(parents=True)
    canonical.write_bytes(b"existing-source")

    result = adopt_download(db, token)

    assert result["ok"] and result["replayed"]
    assert canonical.read_bytes() == b"existing-source"
    assert list(reup.rglob("*.mp4")) == [canonical]
    assert original.read_bytes() == b"cached-video"


def test_existing_processing_material_is_not_modified_by_download_action(db, roots):
    _, month, reup = roots
    original, token = _metadata(month)
    material = ViralMaterial(url=normalize_source_url("https://youtu.be/abc"), platform="youtube", status="PROCESSING")
    db.add(material)
    db.commit()

    result = adopt_download(db, token)

    assert result == {"ok": True, "id": material.id, "replayed": True, "status": "PROCESSING"}
    assert not reup.exists()
    assert original.read_bytes() == b"cached-video"


def test_existing_new_material_copy_failure_rolls_back_only_the_new_copy(db, roots, monkeypatch):
    _, month, reup = roots
    original, token = _metadata(month)
    material = ViralMaterial(url=normalize_source_url("https://youtu.be/abc"), platform="youtube", status="NEW")
    db.add(material)
    db.commit()

    def failed_copy(_source, destination):
        destination.write_bytes(b"partial")
        raise OSError("copy failed")

    monkeypatch.setattr(download_reup.shutil, "copy2", failed_copy)
    result = adopt_download(db, token)

    assert not result["ok"]
    assert db.query(ViralMaterial).count() == 1
    assert db.query(ViralMaterial).one().status == "NEW"
    assert not list(reup.rglob("*.mp4"))
    assert (month / f".reup-{token}.json").is_file()
    assert original.read_bytes() == b"cached-video"


def test_source_copy_is_not_discoverable_until_complete(db, roots, monkeypatch):
    _, month, _ = roots
    _, token = _metadata(month)
    material = ViralMaterial(url=normalize_source_url("https://youtu.be/abc"), platform="youtube", status="NEW")
    db.add(material)
    db.commit()
    copy = download_reup.shutil.copy2

    def observed_copy(source, destination):
        destination.write_bytes(b"partial")
        assert ViralService.find_source_path(material.id, material.platform) is None
        return copy(source, destination)

    monkeypatch.setattr(download_reup.shutil, "copy2", observed_copy)
    assert adopt_download(db, token)["ok"]
    assert ViralService.find_source_path(material.id, material.platform) is not None


def test_expired_action_is_rejected_without_creating_material(db, roots):
    _, month, reup = roots
    token = "f" * 32
    source = month / "old.mp4"
    source.write_bytes(b"old-video")
    (month / f".reup-{token}.json").write_text(json.dumps({
        "path": source.name,
        "url": "https://youtu.be/old",
        "platform": "youtube",
        "title": "Old",
        "created_at": 1,
    }), encoding="utf-8")

    result = adopt_download(db, token)

    assert not result["ok"] and "hết hạn" in result["msg"]
    assert db.query(ViralMaterial).count() == 0
    assert not reup.exists()


def test_adoption_recovers_claim_left_by_interrupted_process(db, roots):
    _, month, reup = roots
    original, token = _metadata(month, token="1" * 32)
    sidecar = month / f".reup-{token}.json"
    claim = sidecar.with_suffix(".claimed")
    sidecar.replace(claim)

    result = adopt_download(db, token)

    assert result == {"ok": True, "id": 1, "replayed": False}
    assert original.is_file()
    assert not claim.exists()
    assert db.query(ViralMaterial).count() == 1
    assert (reup / "youtube" / f"viral_1_{token[:8]}.mp4").is_file()


def test_active_claim_is_not_processed_concurrently(db, roots):
    _, month, _ = roots
    _, token = _metadata(month, token="2" * 32)
    sidecar = month / f".reup-{token}.json"
    claim = sidecar.with_suffix(".claimed")
    sidecar.replace(claim)

    lock = download_reup._claim_lock(token)
    lock.acquire(timeout=0)
    try:
        result = adopt_download(db, token)
    finally:
        lock.release()

    assert result["ok"] is False and result["retryable"] is True
    assert claim.exists()
    assert db.query(ViralMaterial).count() == 0
    assert not list(month.glob(".*.lock"))


def test_post_commit_marker_failure_recovers_without_losing_material(db, roots, monkeypatch):
    _, month, reup = roots
    original, token = _metadata(month, token="3" * 32)
    write_used = download_reup._write_used
    monkeypatch.setattr(download_reup, "_write_used", lambda *_: (_ for _ in ()).throw(OSError("marker write failed")))

    first = adopt_download(db, token)

    assert first["ok"] is False
    assert db.query(ViralMaterial).count() == 1
    material = db.query(ViralMaterial).one()
    canonical = reup / "youtube" / f"viral_{material.id}_{token[:8]}.mp4"
    claim = month / f".reup-{token}.claimed"
    assert original.is_file() and canonical.is_file() and claim.is_file()

    monkeypatch.setattr(download_reup, "_write_used", write_used)
    replay = adopt_download(db, token)

    assert replay == {
        "ok": True, "id": material.id, "replayed": True, "status": "NEW",
    }
    assert db.query(ViralMaterial).count() == 1
    assert canonical.is_file()
    assert not claim.exists()


def test_telegram_callback_adopts_token_and_starts_existing_processor(monkeypatch):
    import time

    import toolsauto.core.database.core as dbcore
    from toolsauto.core import feature_hooks
    from toolsauto.features.telegram_bot.event_router import TelegramEventRouter

    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    class Client:
        def __init__(self):
            self.answered, self.edited, self.messages, self.events = [], [], [], []

        def answer_callback_query(self, *args, **kwargs):
            self.answered.append((args, kwargs))

        def edit_message_reply_markup(self, message_id):
            self.edited.append(message_id)
            self.events.append("edit")

        def send_message(self, text, **kwargs):
            self.messages.append(text)
            self.events.append("message")

    calls, processed = [], []
    monkeypatch.setattr(dbcore, "SessionLocal", lambda: Session())
    monkeypatch.setattr(feature_hooks, "call", lambda name, *a, **k: calls.append(name) or {"ok": True, "id": 17})
    client = Client()
    router = TelegramEventRouter(client, object())
    router._process_material_async = lambda material_id: processed.append(material_id) or client.events.append("process")

    router._handle_callback_query({
        "id": "cb-1", "data": f"treup:{'d' * 32}", "message": {"message_id": 88},
    })
    for _ in range(50):
        if processed:
            break
        time.sleep(0.02)

    assert client.answered and client.edited == [88]
    assert calls == ["viral.reup_download"]
    assert processed == [17]
    assert client.events == ["process", "edit", "message"]


@pytest.mark.parametrize(
    ("status", "expected_processed"),
    [("NEW", [23]), ("PROCESSING", [])],
)
def test_replayed_download_dispatches_only_when_material_is_still_new(
    monkeypatch, status, expected_processed
):
    import time

    import toolsauto.core.database.core as dbcore
    from toolsauto.core import feature_hooks
    from toolsauto.features.telegram_bot.event_router import TelegramEventRouter

    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    class Client:
        def __init__(self):
            self.messages = []
            self.edited = []

        def answer_callback_query(self, *args, **kwargs):
            pass

        def edit_message_reply_markup(self, message_id):
            self.edited.append(message_id)

        def send_message(self, text, **kwargs):
            self.messages.append(text)

    monkeypatch.setattr(dbcore, "SessionLocal", lambda: Session())
    monkeypatch.setattr(
        feature_hooks,
        "call",
        lambda *args, **kwargs: {"ok": True, "id": 23, "replayed": True, "status": status},
    )
    client = Client()
    router = TelegramEventRouter(client, object())
    processed = []
    router._process_material_async = lambda material_id: processed.append(material_id)

    router._handle_download_reup("cb-replay", "a" * 32, 91)
    for _ in range(50):
        if client.messages:
            break
        time.sleep(0.02)

    assert processed == expected_processed
    assert client.edited == [91]
    assert len(client.messages) == 1


def test_failed_download_reup_keeps_retry_action(monkeypatch):
    import time

    import toolsauto.core.database.core as dbcore
    from toolsauto.core import feature_hooks
    from toolsauto.features.telegram_bot.event_router import TelegramEventRouter

    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    class Client:
        def __init__(self):
            self.edited, self.messages = [], []

        def answer_callback_query(self, *args, **kwargs):
            pass

        def edit_message_reply_markup(self, message_id):
            self.edited.append(message_id)

        def send_message(self, text, **kwargs):
            self.messages.append(text)

    monkeypatch.setattr(dbcore, "SessionLocal", lambda: Session())
    monkeypatch.setattr(feature_hooks, "call", lambda *args, **kwargs: {"ok": False, "msg": "temporary failure"})
    client = Client()
    router = TelegramEventRouter(client, object())

    router._handle_download_reup("cb-fail", "f" * 32, 99)
    for _ in range(50):
        if client.messages:
            break
        time.sleep(0.02)

    assert client.edited == []
    assert client.messages == ["⚠️ temporary failure"]


def test_web_fetch_completion_offers_explicit_action(monkeypatch):
    from toolsauto.core.notifier.service import NotifierService
    from toolsauto.features.viral_intake import fetch, router

    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    notifications = []
    monkeypatch.setattr(router, "SessionLocal", lambda: Session())
    monkeypatch.setattr(fetch, "fetch_original", lambda db, url: {
        "ok": True, "msg": "Downloaded", "reup_token": "e" * 32,
    })
    monkeypatch.setattr(
        NotifierService, "_broadcast_with_buttons",
        classmethod(lambda cls, message, buttons: notifications.append((message, buttons))),
    )

    router._fetch_in_background("https://youtu.be/abc")

    assert notifications == [("Downloaded", [[{
        "text": "♻️ Đưa vào reup", "callback_data": f"treup:{'e' * 32}",
    }]])]

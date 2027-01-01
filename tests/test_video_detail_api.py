"""PLAN-265 đợt 10: tờ chi tiết video ở /console — lý do lỗi, caption, cắt lại, chia phần, tìm video."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from toolsauto.core.database.core import get_db
from toolsauto.core.database.models import Base, ViralMaterial
from toolsauto.platform.admin_api import videos
from toolsauto.platform.admin_api.router import router


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'v.sqlite'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)

    def _db():
        with factory() as db:
            yield db

    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = _db
    monkeypatch.setattr(videos, "SessionLocal", factory)
    monkeypatch.setattr(videos, "_tasks", {})
    service = videos.ViralService
    monkeypatch.setattr(service, "find_reup_path", staticmethod(lambda *_a: "/x/reup.mp4"))
    monkeypatch.setattr(service, "find_source_path", staticmethod(lambda *_a: "/x/src.mp4"))
    monkeypatch.setattr(service, "ffmpeg_available", staticmethod(lambda: True))
    with factory() as db:
        db.add_all([
            ViralMaterial(id=1, url="https://t/1", title="Váy hoa nhí", status="READY", views=10),
            ViralMaterial(id=2, url="https://t/2", title="Áo len", status="FAILED", last_error="Video riêng tư", views=5),
        ])
        db.commit()
    yield TestClient(app), factory, monkeypatch
    engine.dispose()


def test_detail_shows_why_a_video_failed(ctx):
    client, _factory, _mp = ctx
    d = client.get("/api/admin/viral/2").json()
    assert (d["status"], d["error"], d["task"], d["plan"]) == ("FAILED", "Video riêng tư", None, None)
    assert client.get("/api/admin/viral/99").status_code == 404
    row = next(i for i in client.get("/api/admin/viral").json()["items"] if i["id"] == 2)
    assert row["error"] == "Video riêng tư" and row["has_caption"] is False


def test_search_finds_title_and_number_not_only_link(ctx):
    client, _factory, _mp = ctx

    def ids(q):
        return [i["id"] for i in client.get("/api/admin/viral", params={"q": q}).json()["items"]]

    assert ids("hoa") == [1]
    assert ids("#2") == [2]
    assert ids("99999999999999") == []


def test_owner_can_write_the_caption_by_hand(ctx):
    client, factory, _mp = ctx
    ok = client.put("/api/admin/viral/1/caption", json={"caption": " Váy xinh ", "hashtags": "vay, #hoa  #hoa #"})
    assert ok.status_code == 200
    with factory() as db:
        mat = db.get(ViralMaterial, 1)
        assert mat.ai_caption == "Váy xinh" and mat.ai_hashtags_list == ["#vay", "#hoa"]
    assert client.put("/api/admin/viral/1/caption", json={"caption": "  "}).status_code == 400


def test_ai_caption_runs_in_background_and_reports_its_result(ctx):
    client, _factory, mp = ctx
    mp.setattr(videos.ViralService, "generate_caption_for_material", staticmethod(lambda _db, _id: (False, "Hết lượt AI")))
    assert client.post("/api/admin/viral/1/caption").status_code == 200
    assert client.get("/api/admin/viral/1").json()["task"] == {
        "label": "AI đang viết caption", "running": False, "ok": False, "message": "Hết lượt AI"}


def test_crash_in_background_frees_the_video(ctx):
    client, _factory, mp = ctx

    def boom(_db, _id):
        raise RuntimeError("x")

    mp.setattr(videos.ViralService, "generate_caption_for_material", staticmethod(boom))
    client.post("/api/admin/viral/1/caption")
    task = client.get("/api/admin/viral/1").json()["task"]
    assert task["running"] is False and task["ok"] is False


def test_recut_saves_the_range_then_processes(ctx):
    client, factory, mp = ctx
    ran = []
    mp.setattr(videos.ViralService, "process_material", staticmethod(lambda _db, i: ran.append(i) or (True, "xong")))
    assert client.post("/api/admin/viral/1/clip", json={"start": 65, "length": 30}).status_code == 200
    with factory() as db:
        mat = db.get(ViralMaterial, 1)
        assert (mat.clip_start_sec, mat.clip_length_sec, mat.status) == (65, 30, "REUP")
    client.post("/api/admin/viral/1/clip", json={"start": 0, "length": 0})
    with factory() as db:
        mat = db.get(ViralMaterial, 1)
        assert (mat.clip_start_sec, mat.clip_length_sec) == (None, None)
    assert ran == [1, 1]


def test_bad_recut_changes_nothing_and_does_not_lock(ctx):
    client, factory, _mp = ctx
    assert client.post("/api/admin/viral/1/clip", json={"start": 0, "length": 3}).status_code == 400
    with factory() as db:
        assert db.get(ViralMaterial, 1).status == "READY"
    assert client.get("/api/admin/viral/1").json()["task"] is None


def test_second_job_on_a_busy_video_is_refused(ctx):
    client, factory, _mp = ctx
    videos._claim(1, "đang cắt lại video")
    res = client.post("/api/admin/viral/1/clip", json={"start": 5, "length": 0})
    assert res.status_code == 409 and "đang cắt lại video" in res.json()["detail"]
    with factory() as db:
        assert db.get(ViralMaterial, 1).clip_start_sec is None


def test_posted_or_processing_video_is_not_recut(ctx):
    client, factory, _mp = ctx
    for status, code in (("POSTED", 400), ("PROCESSING", 409)):
        with factory() as db:
            db.get(ViralMaterial, 1).status = status
            db.commit()
        assert client.post("/api/admin/viral/1/clip", json={"start": 5}).status_code == code


def test_split_proposes_first_and_cuts_parts_one_by_one(ctx):
    client, _factory, mp = ctx
    mp.setattr(videos, "propose_split", lambda _db, _i, n: {"ok": True, "msg": f"Đã tính {n} phần"})
    client.post("/api/admin/viral/1/split/propose", json={"n": 3})
    assert client.get("/api/admin/viral/1").json()["task"]["message"] == "Đã tính 3 phần"
    assert client.post("/api/admin/viral/1/split/propose", json={"n": 9}).status_code == 422
    order = []
    mp.setattr(videos, "apply_split", lambda _db, _i: {"ok": True, "child_ids": [7, 8]})
    mp.setattr(videos.ViralService, "process_material",
               staticmethod(lambda _db, i: order.append(i) or (i != 8, "hỏng tiếng" if i == 8 else "ok")))
    client.post("/api/admin/viral/1/split/apply")
    assert order == [7, 8]
    assert client.get("/api/admin/viral/1").json()["task"]["message"] == "1/2 phần lỗi: hỏng tiếng"


def test_fetch_only_takes_one_video_link(ctx):
    client, _factory, mp = ctx
    got = []
    mp.setattr(videos, "_fetch_in_background", got.append)
    assert client.post("/api/admin/viral-fetch", json={"url": "abc"}).status_code == 400
    assert client.post("/api/admin/viral-fetch", json={"url": " https://www.tiktok.com/@a/video/1 "}).status_code == 200
    assert got == ["https://www.tiktok.com/@a/video/1"]


def test_paste_product_link_and_go_back(ctx):
    client, factory, mp = ctx
    exported = []
    mp.setattr(videos.video_page, "export", lambda db: exported.append(1))

    def paste(db, material_id, text):
        db.get(ViralMaterial, material_id).product_info = '{"state": "ok", "manual": true}'
        db.commit()
        return True, "Đã gắn link Shopee"

    mp.setattr(videos.product_links, "paste", paste)
    assert client.post("/api/admin/viral/1/product", json={"text": "https://example.com"}).status_code == 400
    assert client.post("/api/admin/viral/1/product/auto").status_code == 400
    assert client.post("/api/admin/viral/1/product", json={"text": "https://shopee.vn/product/1/2"}).status_code == 200
    d = client.get("/api/admin/viral/1").json()
    assert d["product"]["manual"] and d["task"]["ok"] and d["task"]["message"] == "Đã gắn link Shopee"
    assert client.post("/api/admin/viral/1/product/auto").status_code == 200
    assert client.get("/api/admin/viral/1").json()["product"]["state"] == "none" and len(exported) == 2

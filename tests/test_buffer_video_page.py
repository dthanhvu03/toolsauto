"""Trang món trong video, dòng dẫn trong lời bài, danh sách bình luận cho Muse. Không gọi mạng."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import toolsauto.config as config
from toolsauto.constants import JobStatus, ViralStatus
from toolsauto.core.database.models import Base, Job, ViralMaterial
from toolsauto.features.buffer import client, sync_posted, video_page

HOA_LE, UYEN_NHI, TIKTOK = "6ad24d45778b240e2f2b6865", "6adb578c778b240e2f9cde9b", "6ad72561778b240e2f66d584"
NOW = 1_798_200_000
CHANNELS = [{"id": HOA_LE, "name": "Hoa Lệ Đây", "service": "facebook"}, {"id": UYEN_NHI, "name": "Uyển Nhi", "service": "facebook"},
            {"id": TIKTOK, "name": "TikTok: trnvp89", "service": "tiktok"}, {"id": "kenh-khac", "name": "Kênh khác", "service": "facebook"}]
MODES = {HOA_LE: {"link": "link"}, UYEN_NHI: {"link": "link"}, TIKTOK: {"link": "code"}}
INFO = {"state": "ok", "at": NOW, "tiktok": {"product_id": "17", "title": "[MỞ BÁN TẾT]Quần Jean Nam", "image": "https://i/1", "price_low": None,
                                            "rate_bps": 800, "link": "https://www.tiktok.com/t/x/"},
        "shopee": {"title": "Quần Jean", "shop": "Coo", "image": "https://i/2", "price": 200_000, "rate_bps": 1000,
                   "page": "https://shopee.vn/product/1/2", "link": "https://s.shopee.vn/an_redir?x"}}


def _settings(monkeypatch, modes, channels=CHANNELS):
    monkeypatch.setattr(video_page.runtime_settings, "get_json",
                        lambda key, *a, **k: channels if key == "BUFFER_CHANNELS" else modes)


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(video_page, "PAGES_FILE", tmp_path / "site_videos.json")
    monkeypatch.setattr(video_page, "COMMENTS_FILE", tmp_path / "muse_comments.json")
    monkeypatch.setattr(video_page.runtime_settings, "get_bool", lambda *a, **k: True)
    _settings(monkeypatch, MODES)
    monkeypatch.setattr(config, "SECRET_KEY", "test-secret")
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _video(db, mid, page, info=INFO):
    db.add(ViralMaterial(id=mid, platform="tiktok", url=f"https://t/{mid}", status=ViralStatus.READY, target_page=page,
                         ai_caption="lời", product_info=json.dumps(info)))
    db.commit()


def _posted(db, jid, mid, page, at, url="https://www.facebook.com/reel/1", caption="lời"):
    db.add(Job(id=jid, platform="buffer", viral_material_id=mid, target_page=page, status=JobStatus.DONE, schedule_ts=at,
               external_post_id=f"p{jid}", post_url=url, caption=caption))
    db.commit()


def test_export_bo_nhan_va_bo_video_khong_co_link(db):
    _video(db, 10, HOA_LE)
    _video(db, 11, UYEN_NHI, {**INFO, "shopee": None})
    _video(db, 12, HOA_LE, {"state": "none"})
    _video(db, 13, HOA_LE, {**INFO, "shopee": None, "tiktok": {**INFO["tiktok"], "link": ""}})
    assert video_page.export(db) == 2
    pages = video_page._pages()
    assert pages["10"]["way"] == pages["11"]["way"] == "caption"
    assert pages["10"]["tiktok"]["name"] == "Quần Jean Nam" and pages["11"]["shopee"] is None


def test_bao_cao_tach_bai_da_len_khong_co_link(db):
    for mid in (10, 11, 13):
        _video(db, mid, UYEN_NHI)
    _posted(db, 1, 11, UYEN_NHI, NOW - 60)
    _posted(db, 2, 13, UYEN_NHI, NOW - 60, caption=f"lời\n\n{video_page.page_url(13)}")
    video_page.export(db)
    assert {k: v["way"] for k, v in video_page._pages().items()} == {"10": "caption", "11": "binh-luan", "13": "caption"}


def test_video_bi_don_khoi_kho_thi_trang_van_con(db):
    _video(db, 10, HOA_LE)
    video_page.export(db)
    db.query(ViralMaterial).delete()
    assert video_page.export(db) == 1


def test_dong_dan_theo_kenh(db, monkeypatch):
    for mid, page in ((10, HOA_LE), (11, HOA_LE), (12, TIKTOK), (14, "kenh-khac")):
        _video(db, mid, page)
    assert video_page.with_line("lời", 10, HOA_LE) == "lời", "trang chưa ghi ra thì không gắn link"
    video_page.export(db)
    assert video_page.with_line("lời", 10, HOA_LE).endswith("https://chondogiadung.id.vn/danh-muc/video/10")
    assert video_page.with_line("lời", 11, HOA_LE).endswith("/danh-muc/video/11"), "số lẻ cũng có link"
    tiktok = video_page.with_line("lời", 12, TIKTOK)
    assert "Mã món: 12" in tiktok and "http" not in tiktok
    assert video_page.with_line("lời", 14, "kenh-khac") == "lời"
    assert video_page.with_line("", 10, HOA_LE) == ""
    monkeypatch.setattr(video_page.runtime_settings, "get_bool", lambda *a, **k: False)
    assert video_page.with_line("lời", 10, HOA_LE) == "lời"


def test_tat_link_rieng_mot_kenh(db, monkeypatch):
    for mid, page in ((10, HOA_LE), (11, UYEN_NHI)):
        _video(db, mid, page)
        _posted(db, mid, mid, page, NOW - 60)
    video_page.export(db)
    _settings(monkeypatch, {HOA_LE: {"link": "link"}})
    assert video_page.with_line("lời", 11, UYEN_NHI) == "lời"
    assert video_page.with_line("lời", 10, HOA_LE).endswith("/video/10")
    assert [t["job_id"] for t in video_page.comment_tasks(db, NOW)] == [10], "kênh tắt thì cũng không nhờ bình luận"


def test_nguon_trong_so_lieu_theo_cai_dat_kenh(db, monkeypatch):
    for mid, page in ((10, HOA_LE), (11, UYEN_NHI), (12, TIKTOK), (13, "kenh-khac"), (14, "")):
        _video(db, mid, page)

    def origins():
        video_page.export(db)
        return {k: (v["source"], v["page"], v["page_name"], v["way"]) for k, v in video_page._pages().items()}

    before = origins()
    assert before == {"10": ("facebook", "hoa-le-day", "Hoa Lệ Đây", "caption"), "11": ("facebook", "uyen-nhi", "Uyển Nhi", "caption"),
                      "12": ("tiktok", "trnvp89", "TikTok: trnvp89", "ma"), "13": ("",) * 4, "14": ("",) * 4}
    _settings(monkeypatch, {}, CHANNELS[1:])  # tắt hết, và Hoa Lệ Đây đã gỡ khỏi Buffer
    assert origins() == before, "bài cũ còn mang link nên báo cáo phải giữ nguồn"


def test_bo_link_dan_tay_thi_go_trang_neu_chua_len_bai(db):
    for mid in (10, 11):
        _video(db, mid, UYEN_NHI)
    _posted(db, 1, 11, UYEN_NHI, NOW - 60)
    video_page.export(db)
    db.query(ViralMaterial).update({ViralMaterial.product_info: json.dumps({"state": "none"})})
    db.commit()
    video_page.export(db)
    assert set(video_page._pages()) == {"11"}, "bài đã đăng còn mang link thì trang phải sống"


def test_viec_binh_luan_chi_bai_khong_link_moi_len_va_chua_lam(db):
    for mid in (10, 11, 13, 15, 17):
        _video(db, mid, HOA_LE)
    video_page.export(db)
    _posted(db, 1, 10, HOA_LE, NOW - 60, caption=video_page.with_line("lời", 10, HOA_LE))
    _posted(db, 2, 11, HOA_LE, NOW - 60)
    _posted(db, 3, 13, HOA_LE, NOW - 9 * 86400)
    _posted(db, 4, 15, HOA_LE, NOW + 600)
    _posted(db, 5, 17, HOA_LE, NOW - 60, url=None)
    tasks = video_page.comment_tasks(db, NOW)
    assert [t["job_id"] for t in tasks] == [2] and tasks[0]["page"] == "Hoa Lệ Đây" and tasks[0]["text"].endswith("/danh-muc/video/11")
    video_page.mark_commented(2)
    assert video_page.comment_tasks(db, NOW) == []


def test_so_da_binh_luan_hong_thi_bao_loi(db):
    video_page.COMMENTS_FILE.write_text("hong")
    with pytest.raises(ValueError):
        video_page.comment_tasks(db, NOW)


def test_trang_viec_can_chu_ky(db, monkeypatch):
    from toolsauto.main import app

    task = {"job_id": 7, "post": "https://www.facebook.com/reel/1", "at": NOW, "page": "Hoa Lệ Đây", "text": "Xem <ở> đây"}
    monkeypatch.setattr(video_page, "comment_tasks", lambda db: [task])
    web, sig = TestClient(app), video_page.comments_sig()
    assert web.get("/buffer-media/comments/sai").status_code == 404
    assert web.post("/buffer-media/comments/sai/7").status_code == 404
    page = web.get(f"/buffer-media/comments/{sig}")
    assert page.status_code == 200 and "Hoa Lệ Đây" in page.text and "Xem &lt;ở&gt; đây" in page.text
    assert web.get("/buffer-media/comments/sai.json").status_code == 404
    data = web.get(f"/buffer-media/comments/{sig}.json").json()
    assert data["count"] == 1 and data["tasks"][0]["comment"] == task["text"] and data["tasks"][0]["done_url"].endswith(f"/{sig}/7")
    assert not video_page.COMMENTS_FILE.exists(), "mở trang không ghi gì"
    assert web.post(f"/buffer-media/comments/{sig}/7", follow_redirects=False).status_code == 303
    assert "7" in video_page._done()


def test_luu_dia_chi_bai_khi_buffer_bao_da_gui(db):
    _video(db, 11, HOA_LE)
    _posted(db, 1, 11, HOA_LE, NOW, url=None)
    client._remember_sent("p1", "https://www.facebook.com/reel/9", "")
    client._remember_sent("p2", "", "")
    sync_posted.save_post_urls(db, ["p1", "p2"])
    assert db.get(Job, 1).post_url == "https://www.facebook.com/reel/9"

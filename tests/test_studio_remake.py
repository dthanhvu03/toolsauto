"""PLAN-285 «Tạo lại bằng Muse»: chia đoạn, lời mô tả, chạy trọn quy trình với ffmpeg thật. Muse và AI đọc ảnh là giả; không gọi mạng."""

from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path

import pytest

from toolsauto.core.database.models import StudioProject, StudioTask
from toolsauto.core.media.ffmpeg_path import ffmpeg_available
from toolsauto.features.studio import fetch, notify, paths, pipeline, progress, remake, taskqueue
from toolsauto.features.studio.contracts import Lane, ProjectStatus, StageError
from toolsauto.features.studio.remake import muse, plan
from tests.test_studio_api import api  # noqa: F401
from tests.test_studio_pipeline import _FakeCaptioner, _drain, _ff, _probe_duration, db, media  # noqa: F401

pytestmark = pytest.mark.skipif(not ffmpeg_available(), reason="cần ffmpeg")
FORM = {"character": "nu-toc-ngan", "outfit": "len-jean", "setting": "căn bếp sáng", "keep_audio": "true"}
SEEN = '```json\n{"has_person": true, "camera": "static", "place": "kitchen", "action": "0-2s waves"}\n```'


@pytest.fixture
def muse_fake(tmp_path, monkeypatch):
    calls = []
    clip = tmp_path / "muse.mp4"
    _ff("-f", "lavfi", "-i", "testsrc2=size=360x640:rate=24:duration=5", "-c:v", "libx264", "-preset", "ultrafast", str(clip))

    def make(prompt, size, out, first_frame=None):
        calls.append((prompt, size, first_frame.name if first_frame else None))
        if calls[-1:] and make.fail:
            raise StageError("Muse bận")
        out.write_bytes(clip.read_bytes())

    make.fail = False
    monkeypatch.setattr(muse, "make_clip", make)
    monkeypatch.setattr(muse, "read_image", lambda *a: pytest.fail("cổng AI chính đọc được thì không hỏi Muse"))
    monkeypatch.setattr(remake.AIUseCases, "describe_image", staticmethod(lambda prompt, path: (SEEN, {})))
    make.calls = calls
    return make


def _send(api, media, name="clip", **extra):  # noqa: F811
    with open(media[name], "rb") as f:
        return api.post("/studio/api/remake", data={**FORM, **extra}, files={"file": ("mẫu nhảy.mp4", f, "video/mp4")})


@pytest.mark.parametrize("duration, scenes, lens, cont", [
    (14.9, [], [4.967, 4.967, 4.967], [False, True, True]),
    (5.0, [], [5.0], [False]),
    (9.0, [3.0, 3.4, 8.5], [3.0, 3.0, 3.0], [False, False, True]),  # cảnh 0,4 giây và 0,5 giây cuối gộp vào cảnh bên
    (95.0, [], [5.0] * 6, [False] + [True] * 5),
])
def test_chia_doan_theo_canh_va_toi_da_5_giay(duration, scenes, lens, cont):
    segs = plan.split(duration, scenes)
    assert [s["len"] for s in segs] == lens and [s["cont"] for s in segs] == cont


def test_loi_mo_ta_luon_la_nguoi_moi_truong_thanh():
    seg = {**plan.parse(SEEN), "cont": False}
    text = plan.prompt(seg, character="nam-tre", outfit="so-mi", setting="", has_person=True)
    assert "clearly an adult" in text and "does not resemble any real person" in text and "Setting: kitchen." in text
    things = plan.prompt({**seg, "cont": True}, character="nam-tre", outfit="so-mi", setting="bàn gỗ", has_person=False)
    assert "Main person" not in things and "Setting: bàn gỗ." in things and things.startswith("Animate this exact first frame")
    assert plan.parse("không phải json") is None and plan.parse('{"camera": "x"}') is None
    assert "Never describe face" in plan.ASK


def test_chay_tron_quy_trinh_toi_cho_duyet(db, media, api, muse_fake):  # noqa: F811
    r = _send(api, media)
    assert r.status_code == 200, r.text
    assert _drain(db) == 10  # xem mẫu + 2 đoạn (lượt cuối ghép luôn) + 7 bước dựng tới «chờ duyệt»
    project = db.query(StudioProject).one()
    assert project.status == ProjectStatus.REVIEW and _probe_duration(project.output_path) == pytest.approx(6.0, abs=0.2)
    assert _FakeCaptioner.calls[-1][1]["listen"] is False, "video chỉ có nhạc: không nghe lời thoại"
    assert not project.spec["subtitles"]["enabled"] and not project.spec.get("credit")
    assert [(c[1], c[2]) for c in muse_fake.calls] == [("16:9", None), ("16:9", "last0.jpg")], "đoạn nối từ khung cuối đoạn AI trước"
    assert all("căn bếp sáng" in c[0] and "0-2s waves" in c[0] for c in muse_fake.calls)
    assert list(paths.work_dir().iterdir()) == [] and list(paths.inbox_dir().iterdir()) == [], "dọn sạch file tạm"
    job = progress.jobs(db, ids=[r.json()["task_id"]])["jobs"][0]
    assert job["source"] == "Tạo lại bằng Muse" and job["state"] == "review" and job["title"] == "mẫu nhảy"


def test_lay_hoac_bo_nhac_video_mau(db, media, api, muse_fake):  # noqa: F811
    for keep, want in (("true", "audio"), ("false", "")):
        _send(api, media, keep_audio=keep)
        for _ in range(3):
            pipeline.run_task(db, taskqueue.claim(db, lanes=[Lane.LIGHT], worker_id="t"))
        nxt = db.query(StudioTask).order_by(StudioTask.id.desc()).first()
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                              nxt.payload["path"]], capture_output=True, text=True).stdout.strip()
        assert nxt.stage == "intake" and out == want
        db.query(StudioTask).delete()
        db.commit()


def test_hong_giua_chung_thi_lam_tiep_doan_dang_do(db, media, api, muse_fake):  # noqa: F811
    task_id = _send(api, media).json()["task_id"]
    for _ in range(2):
        pipeline.run_task(db, taskqueue.claim(db, lanes=[Lane.LIGHT], worker_id="t"))
    assert "đoạn 2/2" not in progress.jobs(db, ids=[task_id])["jobs"][0]["summary"]
    muse_fake.fail = True
    task = taskqueue.claim(db, lanes=[Lane.LIGHT], worker_id="t")
    assert "Muse đang tạo đoạn 2/2" in progress.jobs(db, ids=[task_id])["jobs"][0]["summary"]
    pipeline.run_task(db, task)
    db.refresh(task)
    assert task.status == "QUEUED" and "Muse bận" in task.error
    muse_fake.fail = False
    task.run_after = 0
    db.commit()
    _drain(db)
    assert db.query(StudioProject).one().status == ProjectStatus.REVIEW
    assert len(muse_fake.calls) == 3, "đoạn 1 đã có thì không tạo lại"


def test_hai_canh_khac_nhau_tao_cung_luc_mot_canh_hong_van_giu_canh_kia(db, media, api, muse_fake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(remake.segments, "scene_changes", lambda path: [3.0])
    both, fake, bad = threading.Barrier(2, timeout=20), muse.make_clip, [True]

    def together(prompt, size, out, first_frame=None):
        if bad:
            both.wait()  # không chạy cùng lúc thì hết giờ và hỏng
            if out.name == "c1.mp4":
                raise StageError("Muse bận")
        fake(prompt, size, out, first_frame)

    monkeypatch.setattr(muse, "make_clip", together)
    _send(api, media)
    for _ in range(2):
        pipeline.run_task(db, taskqueue.claim(db, lanes=[Lane.LIGHT], worker_id="t"))
    task = db.query(StudioTask).order_by(StudioTask.id.desc()).first()
    assert task.status == "QUEUED" and "Muse bận" in task.error and len(muse_fake.calls) == 1
    bad.clear()
    task.run_after = 0
    db.commit()
    _drain(db)
    assert db.query(StudioProject).one().status == ProjectStatus.REVIEW
    assert [c[2] for c in muse_fake.calls] == [None, None], "cảnh đã xong không tạo lại, không nối khung giữa hai cảnh"


def _fail_for_good(db, media, api, muse_fake, monkeypatch):  # noqa: F811
    """Đoạn 1 xong, đoạn 2 hỏng đủ ba lần. Trả (việc gốc, tin Telegram)."""
    told = []
    monkeypatch.setattr(notify.NotifierService, "_broadcast", lambda text: told.append(text))
    root = _send(api, media).json()["task_id"]
    for turn in range(5):
        muse_fake.fail = turn >= 2
        pipeline.run_task(db, taskqueue.claim(db, lanes=[Lane.LIGHT], worker_id="t"))
        db.query(StudioTask).update({StudioTask.run_after: 0})
        db.commit()
    assert taskqueue.claim(db, lanes=[Lane.LIGHT], worker_id="t") is None
    muse_fake.fail = False
    return root, told


def test_hong_han_thi_giu_doan_da_xong_va_lam_tiep_duoc(db, media, api, muse_fake, monkeypatch):  # noqa: F811
    root, told = _fail_for_good(db, media, api, muse_fake, monkeypatch)
    assert len(told) == 1 and "Muse bận" in told[0] and "mẫu nhảy" in told[0] and "1/2 đoạn" in told[0] and "Làm tiếp" in told[0]
    db.query(StudioTask).update({StudioTask.created_at: 1})  # việc cũ quá 2 giờ vẫn hiện vì còn làm tiếp được
    db.commit()
    job = api.get("/studio/api/jobs").json()["jobs"][0]
    assert job["id"] == root and job["state"] == "failed" and job["can_resume"] is True
    assert api.post(f"/studio/api/remake/{root}/resume").status_code == 200
    assert api.post(f"/studio/api/remake/{root}/resume").status_code == 400, "bấm lần hai không xếp thêm"
    before = len(muse_fake.calls)
    _drain(db)
    assert db.query(StudioProject).one().status == ProjectStatus.REVIEW and len(muse_fake.calls) == before + 1, "chỉ làm đoạn hỏng"
    assert list(paths.work_dir().iterdir()) == [] and list(paths.inbox_dir().iterdir()) == []
    assert api.post("/studio/api/remake/999999/resume").status_code == 400


def test_viec_hong_qua_7_ngay_thi_don_file(db, media, api, muse_fake, monkeypatch):  # noqa: F811
    root, _told = _fail_for_good(db, media, api, muse_fake, monkeypatch)
    remake.sweep(db)
    assert list(paths.work_dir().iterdir()) and list(paths.inbox_dir().iterdir()), "chưa đủ 7 ngày thì giữ"
    remake.sweep(db, now=time.time() + remake.KEEP_SEC + 60)
    assert list(paths.work_dir().iterdir()) == [] and list(paths.inbox_dir().iterdir()) == []
    assert api.post(f"/studio/api/remake/{root}/resume").status_code == 400
    assert api.get(f"/studio/api/jobs?ids={root}").json()["jobs"][0]["can_resume"] is False


def test_video_mau_hong_thi_don_ngay(db, media, api, muse_fake, monkeypatch):  # noqa: F811
    told = []
    monkeypatch.setattr(notify.NotifierService, "_broadcast", lambda text: told.append(text))
    monkeypatch.setattr(remake.plan, "MIN_SCENE_SEC", 999)
    _send(api, media)
    pipeline.run_task(db, taskqueue.claim(db, lanes=[Lane.LIGHT], worker_id="t"))
    assert len(told) == 1 and "Làm tiếp" not in told[0]
    assert list(paths.work_dir().iterdir()) == [] and list(paths.inbox_dir().iterdir()) == []


def test_cho_muse_du_lau_cho_hai_tai_khoan_ma_khong_bi_coi_la_treo():
    assert 2 * 7 * 60 < muse.CLIP_TIMEOUT_SEC < taskqueue.STALE_AFTER_SEC - 5 * 60


def test_ai_chinh_khong_doc_duoc_thi_hoi_muse(db, media, api, muse_fake, monkeypatch):  # noqa: F811
    monkeypatch.setattr(remake.AIUseCases, "describe_image", staticmethod(lambda prompt, path: (None, {})))
    monkeypatch.setattr(muse, "read_image", lambda prompt, path: SEEN)
    _send(api, media, name="mute")
    _drain(db)
    assert db.query(StudioProject).one().status == ProjectStatus.REVIEW and muse_fake.calls[0][1] == "9:16"


def test_tu_choi_dau_vao_sai(db, media, api):  # noqa: F811
    assert "danh sách" in _send(api, media, character="ca sĩ nổi tiếng").json()["detail"]
    assert api.post("/studio/api/remake", data={**FORM, "url": "https://example.com/v"}).status_code == 400
    assert api.post("/studio/api/remake", data=FORM).status_code == 400
    bad = api.post("/studio/api/remake", data=FORM, files={"file": ("a.jpg", b"x", "image/jpeg")})
    assert bad.status_code == 400 and db.query(StudioTask).count() == 0
    assert api.post("/studio/api/remake", data={**FORM, "url": "https://vt.tiktok.com/abc/"}).status_code == 200
    assert db.query(StudioTask).one().stage == "fetch"
    opts = api.get("/studio/api/remake/options").json()
    assert {c["value"] for c in opts["characters"]} == set(plan.CHARACTERS)


@pytest.mark.parametrize("url, platform", [
    ("https://vt.tiktok.com/abc/", "TikTok"),
    ("https://www.youtube.com/shorts/ZiOu5AAbp6g?si=x", "YouTube"),
    ("https://m.facebook.com/reel/1052204683893110/?mibextid=x", "Facebook"),
    ("https://www.facebook.com/share/r/1AbC9xYz/", "Facebook"),
    ("https://www.youtube.com/@kenh/shorts", None),  # cả kênh
    ("https://www.facebook.com/trang/reels", None),
    ("https://facebook.com.evil.example/reel/123", None),
    ("https://www.youtube.com/watch?v=ZiOu5AAbp6g", None),
])
def test_nhan_link_mot_video(db, media, api, url, platform):  # noqa: F811
    r = api.post("/studio/api/remake", data={**FORM, "url": url})
    assert r.status_code == (200 if platform else 400), r.text
    if platform:
        task = db.query(StudioTask).one()
        assert task.stage == "fetch" and task.payload["title"] == f"Tạo lại từ {platform}"
    else:
        assert "YouTube Shorts" in r.json()["detail"]


def test_reel_bi_chan_bao_loi_de_hieu():
    said = fetch._reason("ERROR: [facebook] 28735426072786510: Cannot parse data; please report this issue")
    assert said.startswith("Facebook không cho xem video này")


class _Reply:
    def __init__(self, data=None, content=b"", code=200):
        self.data, self.content, self.status_code = data, content, code

    def json(self):
        return self.data


def _muse_http(monkeypatch, tmp_path, answers):
    key = tmp_path / "key"
    key.write_text("k")
    monkeypatch.setattr(muse.config, "MUSE2API_KEY_FILE", key)
    monkeypatch.setattr(muse.time, "sleep", lambda s: None)
    calls = []

    def request(method, url, **kw):
        calls.append((method, url.split("18610")[-1], kw.get("json")))
        return answers.pop(0)

    monkeypatch.setattr(muse.requests, "request", request)
    return calls


def test_goi_muse_tao_mot_doan(monkeypatch, tmp_path):
    frame = tmp_path / "f.jpg"
    frame.write_bytes(b"jpg")
    done = {"status": "succeeded", "result": {"url": "http://x/v1/media/vid_1.mp4"}}
    calls = _muse_http(monkeypatch, tmp_path, [_Reply({"id": "t1"}), _Reply({"status": "running"}), _Reply(done), _Reply(content=b"mp4")])
    out = tmp_path / "c0.mp4"
    muse.make_clip("p", "9:16", out, frame)
    assert out.read_bytes() == b"mp4" and [c[1] for c in calls] == ["/v1/videos", "/v1/videos/t1", "/v1/videos/t1", "/v1/media/vid_1.mp4"]
    assert calls[0][2]["duration"] == 5 and calls[0][2]["image"].startswith("data:image/jpeg;base64,")


def test_muse_bao_loi_hoac_dut_thi_huy_viec_treo(monkeypatch, tmp_path):
    _muse_http(monkeypatch, tmp_path, [_Reply({"id": "t1"}), _Reply({"status": "failed", "error": {"message": "text only"}})])
    with pytest.raises(StageError, match="text only"):
        muse.make_clip("p", "9:16", tmp_path / "a.mp4")
    calls = _muse_http(monkeypatch, tmp_path, [_Reply({"id": "t2"}), _Reply({"error": {"message": "sập"}}, code=500), _Reply({})])
    with pytest.raises(StageError, match="500: sập"):
        muse.make_clip("p", "9:16", tmp_path / "a.mp4")
    assert calls[-1][1] == "/admin/tasks/t2/cancel" and not Path(tmp_path / "a.mp4").exists()

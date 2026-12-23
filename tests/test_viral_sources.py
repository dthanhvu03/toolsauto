"""
ADR-019 — bảng "Nguồn" tách khỏi account: detect kênh, CRUD, quét bằng yt-dlp flat-playlist
(mock subprocess), dedup, lỗi không raise, scan_all only_due, và sweep gom NEW không account
→ READY (ADR-018). SQLite tạm như tests/test_viral_router_background.py; không mạng, không ffmpeg.
"""
from __future__ import annotations

import json
import os
import subprocess

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import toolsauto.config as config
from toolsauto.constants import JobStatus, ViralStatus
from toolsauto.core.database.models import Account, Job, RuntimeSetting, ViralMaterial, ViralSource
from toolsauto.features.viral_intake import processor, reup_processor, reup_variants, sources
from toolsauto.features.viral_intake.reup_processor import ReupResult
from toolsauto.features.viral_intake.service import ViralService
from toolsauto.features.viral_intake.sources import MSG_FB_IG, MSG_VIDEO_LINK, SourceService


@pytest.fixture
def session_factory(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'viral_sources.sqlite'}")
    for model in (Account, ViralMaterial, ViralSource, Job, RuntimeSetting):
        model.__table__.create(engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    try:
        yield factory
    finally:
        engine.dispose()


@pytest.fixture(autouse=True)
def _no_sleep_no_ratelimit(monkeypatch, tmp_path):
    monkeypatch.setattr(sources.time, "sleep", lambda *_: None)
    monkeypatch.setattr(sources, "_load_rate_limits", lambda: {})
    monkeypatch.setattr(sources, "_save_rate_limits", lambda tracker: None)


# ---------------------------------------------------------------------------
# detect_channel
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://www.tiktok.com/@mrwork93?lang=vi", ("tiktok", "https://www.tiktok.com/@mrwork93", "mrwork93")),
        ("tiktok.com/@abc.def", ("tiktok", "https://www.tiktok.com/@abc.def", "abc.def")),
        ("https://www.youtube.com/@albert_cancook", ("youtube", "https://www.youtube.com/@albert_cancook/shorts", "albert_cancook")),
        ("https://youtube.com/@albert_cancook/shorts?si=x", ("youtube", "https://www.youtube.com/@albert_cancook/shorts", "albert_cancook")),
        ("https://www.youtube.com/channel/UCabc123/videos", ("youtube", "https://www.youtube.com/channel/UCabc123/shorts", "UCabc123")),
        ("https://www.youtube.com/c/SomeName", ("youtube", "https://www.youtube.com/c/SomeName/shorts", "SomeName")),
        ("https://www.youtube.com/user/OldName", ("youtube", "https://www.youtube.com/user/OldName/shorts", "OldName")),
        ("https://www.tiktok.com/@abc/video/123", None),
        ("https://www.youtube.com/shorts/xyz", None),
        ("https://www.youtube.com/watch?v=xyz", None),
        ("https://youtu.be/xyz", None),
        ("https://vt.tiktok.com/ZSabc/", None),
        ("https://www.facebook.com/somepage/reels/", ("facebook", "https://www.facebook.com/somepage/reels", "somepage")),
        ("https://www.facebook.com/profile.php?id=61595147031656", ("facebook", "https://www.facebook.com/profile.php?id=61595147031656&sk=reels_tab", "fb_user_61595147031656")),
        ("https://www.facebook.com/reel/123456", None),
        ("https://www.instagram.com/handle/", None),
        ("https://example.com/x", None),
        ("", None),
    ],
)
def test_detect_channel_table(url, expected):
    assert SourceService.detect_channel(url) == expected


def test_reject_reason_distinguishes_video_vs_fb_ig():
    assert SourceService.reject_reason("https://www.tiktok.com/@abc/video/123") == MSG_VIDEO_LINK
    assert SourceService.reject_reason("https://www.youtube.com/shorts/xyz") == MSG_VIDEO_LINK
    assert SourceService.reject_reason("https://www.facebook.com/reel/12345") == MSG_VIDEO_LINK
    assert SourceService.reject_reason("https://www.instagram.com/x/") == MSG_FB_IG
    assert SourceService.reject_reason("https://www.tiktok.com/@ok") == ""
    assert SourceService.reject_reason("https://www.facebook.com/somepage/reels") == ""


# ---------------------------------------------------------------------------
# add_source / CRUD
# ---------------------------------------------------------------------------
def test_add_source_rejects_fb_ig_video_and_duplicate(session_factory):
    with session_factory() as db:
        ok, msg, sid = SourceService.add_source(db, "https://www.instagram.com/handle/")
        assert (ok, sid) == (False, None) and "từng link video" in msg
        ok, msg, sid = SourceService.add_source(db, "https://www.facebook.com/reel/123456789/")
        assert (ok, sid) == (False, None) and "link video" in msg
        # Link video TikTok KHÔNG còn bị từ chối ở đây: từ ADR-028 nó rơi vào nhánh dò
        # channel_id (có mạng) — mọi ca của nhánh đó nằm ở mục ADR-028 cuối file, có mock.
        # Đừng gọi add_source với link video TikTok trong test không mock: sẽ đi ra mạng thật.
        ok, msg, sid = SourceService.add_source(db, "https://www.youtube.com/watch?v=abc")
        assert (ok, sid) == (False, None) and "link video" in msg

        ok, msg, sid = SourceService.add_source(db, "https://youtube.com/@albert_cancook", min_views=1_000_000, max_videos=5, target_page="https://facebook.com/p1")
        assert ok and sid
        src = db.get(ViralSource, sid)
        assert (src.platform, src.url, src.handle) == ("youtube", "https://www.youtube.com/@albert_cancook/shorts", "albert_cancook")
        assert (src.min_views, src.max_videos, src.target_page, src.enabled) == (1_000_000, 5, "https://facebook.com/p1", True)
        assert src.last_scanned_at is None and src.last_found == 0 and src.last_error is None

        # Trùng (biến thể URL khác nhau → cùng canonical) → từ chối, trả id cũ
        ok2, msg2, sid2 = SourceService.add_source(db, "https://www.youtube.com/@albert_cancook/shorts")
        assert not ok2 and sid2 == sid and "đã có" in msg2
        assert len(SourceService.list_sources(db)) == 1

        assert SourceService.set_enabled(db, sid, False) is True
        assert db.get(ViralSource, sid).enabled is False
        assert SourceService.set_enabled(db, 9999, True) is False
        assert SourceService.delete_source(db, sid) is True
        assert SourceService.delete_source(db, sid) is False
        assert SourceService.list_sources(db) == []


# ---------------------------------------------------------------------------
# scan_source
# ---------------------------------------------------------------------------
def _yt_lines(platform: str) -> str:
    if platform == "tiktok":
        rows = [
            # uploader = @handle chữ, uploader_id = id số (thật của yt-dlp) — URL phải dùng handle chữ
            {"id": "7001", "uploader": "mrwork93", "uploader_id": "7628871700940555277", "title": "Big one", "view_count": 5_000_000, "url": "https://www.tiktok.com/@mrwork93/video/7001"},
            {"id": "7002", "uploader_id": "7628871700940555277", "title": "Mid", "view_count": 1_500_000},  # thiếu uploader → source.handle
            {"id": "7003", "uploader": "mrwork93", "title": "Small", "view_count": 999},
        ]
    else:
        rows = [
            {"id": "aaa111", "title": "Steak", "view_count": 8_000_000, "url": "https://www.youtube.com/shorts/aaa111"},
            {"id": "bbb222", "title": "Eggs", "view_count": None},  # view_count None → coi 0 → thiếu views
            {"id": "ccc333", "title": "Bread", "view_count": 2_500_000},
        ]
    return "\n".join(json.dumps(r) for r in rows) + "\n"


@pytest.fixture
def fake_yt_dlp(monkeypatch):
    state = {"calls": [], "stdout_for": {}, "fail": None}

    def fake_run(cmd, *args, **kwargs):
        argv = [str(c) for c in cmd]
        state["calls"].append(argv)
        if state["fail"]:
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr=state["fail"])
        url = argv[-1]
        platform = "tiktok" if "tiktok.com" in url else "youtube"
        return subprocess.CompletedProcess(argv, 0, stdout=state["stdout_for"].get(url, _yt_lines(platform)), stderr="")

    monkeypatch.setattr(sources.subprocess, "run", fake_run)
    return state


def test_scan_source_tiktok_creates_new_materials_and_dedups(session_factory, fake_yt_dlp):
    with session_factory() as db:
        _, _, sid = SourceService.add_source(db, "https://www.tiktok.com/@mrwork93", min_views=1_000_000, max_videos=5, target_page="pageX")
        src = db.get(ViralSource, sid)
        found, skipped, error = SourceService.scan_source(db, src)
        assert (found, skipped, error) == (2, 1, None)

        argv = fake_yt_dlp["calls"][-1]
        assert "--flat-playlist" in argv and "--dump-json" in argv and "--no-warnings" in argv
        # Cờ giả Chrome CHỈ khi có curl_cffi (impersonate_args) — không được bật cứng, thiếu gói
        # là yt-dlp dừng ngay. Khoá cả hai nhánh ở test_impersonate_* bên dưới.
        from toolsauto.core.yt_dlp_path import impersonate_args
        assert ("--impersonate" in argv) == bool(impersonate_args())
        shared = int(getattr(config, "VIRAL_MAX_VIDEOS_PER_CHANNEL", 50) or 50)
        assert argv[argv.index("--playlist-end") + 1] == str(min(max(5, shared), sources.MAX_VIDEOS_CAP))
        assert argv[-1] == "https://www.tiktok.com/@mrwork93"

        mats = db.query(ViralMaterial).order_by(ViralMaterial.views.desc()).all()
        assert [m.url for m in mats] == [
            "https://www.tiktok.com/@mrwork93/video/7001",
            "https://www.tiktok.com/@mrwork93/video/7002",
        ]
        for m in mats:
            assert m.status == ViralStatus.NEW
            assert m.platform == "tiktok"
            assert m.scraped_by_account_id is None
            assert m.target_page == "pageX"
        assert [m.views for m in mats] == [5_000_000, 1_500_000]
        assert mats[0].title == "Big one"

        db.refresh(src)
        assert src.last_found == 2 and src.last_error is None and src.last_scanned_at

        # Quét lại → 0 mới (dedup), skipped = 2 trùng + 1 thiếu views
        found2, skipped2, error2 = SourceService.scan_source(db, src)
        assert (found2, skipped2, error2) == (0, 3, None)
        assert db.query(ViralMaterial).count() == 2
        assert db.get(ViralSource, sid).last_found == 0


def test_scan_source_youtube_url_normalized_and_www_variant_dedup(session_factory, fake_yt_dlp):
    with session_factory() as db:
        # Material cũ lưu biến thể www. → phải được coi là trùng
        db.add(ViralMaterial(platform="youtube", url="https://www.youtube.com/shorts/ccc333", title="", views=0, status=ViralStatus.READY))
        db.commit()
        _, _, sid = SourceService.add_source(db, "https://www.youtube.com/@albert_cancook", min_views=1_000_000)
        src = db.get(ViralSource, sid)
        found, skipped, error = SourceService.scan_source(db, src)
        assert (found, skipped, error) == (1, 2, None)
        new = db.query(ViralMaterial).filter(ViralMaterial.status == ViralStatus.NEW).one()
        assert new.url == "https://youtube.com/shorts/aaa111"
        assert (new.platform, new.views, new.title, new.scraped_by_account_id) == ("youtube", 8_000_000, "Steak", None)


def test_scan_source_uses_setting_min_views_when_source_null(session_factory, fake_yt_dlp, monkeypatch):
    monkeypatch.setattr(sources, "_setting_int", lambda db, key, fallback: {"viral.min_views": 2_000_000, "viral.max_videos_per_channel": 7}.get(key, fallback))
    with session_factory() as db:
        _, _, sid = SourceService.add_source(db, "https://www.tiktok.com/@mrwork93")
        found, skipped, error = SourceService.scan_source(db, db.get(ViralSource, sid))
        assert (found, skipped, error) == (1, 2, None)
        argv = fake_yt_dlp["calls"][-1]
        assert argv[argv.index("--playlist-end") + 1] == "7"


def test_scan_source_yt_dlp_error_sets_last_error_without_raise(session_factory, fake_yt_dlp):
    fake_yt_dlp["fail"] = "WARNING: x\nERROR: [TikTok] Unable to extract: " + "y" * 400
    with session_factory() as db:
        _, _, sid = SourceService.add_source(db, "https://www.tiktok.com/@mrwork93", min_views=1)
        src = db.get(ViralSource, sid)
        found, skipped, error = SourceService.scan_source(db, src)
        assert (found, skipped) == (0, 0)
        # 2026-09-11: lỗi quét được DỊCH như bên tải video — "Unable to extract" thành câu
        # chỉ Owner cập nhật yt-dlp, không còn là stderr thô.
        assert error and "yt-dlp" in error and not error.startswith("ERROR:")
        db.refresh(src)
        assert src.last_error == error and len(src.last_error) <= 200
        assert src.last_scanned_at and src.last_found == 0
        assert db.query(ViralMaterial).count() == 0


def test_scan_source_timeout_is_swallowed(session_factory, monkeypatch):
    def boom(cmd, *a, **k):
        raise subprocess.TimeoutExpired(cmd, 90)

    monkeypatch.setattr(sources.subprocess, "run", boom)
    with session_factory() as db:
        _, _, sid = SourceService.add_source(db, "https://www.tiktok.com/@mrwork93", min_views=1)
        found, skipped, error = SourceService.scan_source(db, db.get(ViralSource, sid))
        assert (found, skipped) == (0, 0) and "timeout" in error
        assert "timeout" in db.get(ViralSource, sid).last_error


# ---------------------------------------------------------------------------
# scan_all
# ---------------------------------------------------------------------------
def test_scan_all_only_due_skips_recently_scanned_and_disabled(session_factory, fake_yt_dlp, monkeypatch):
    monkeypatch.setattr(sources, "_setting_int", lambda db, key, fallback: 60 if key == "viral.source_scan_interval_min" else fallback)
    with session_factory() as db:
        _, _, s_tt = SourceService.add_source(db, "https://www.tiktok.com/@mrwork93", min_views=1_000_000)
        _, _, s_yt = SourceService.add_source(db, "https://www.youtube.com/@albert_cancook", min_views=1_000_000)
        _, _, s_off = SourceService.add_source(db, "https://www.tiktok.com/@disabled", min_views=1)
        SourceService.set_enabled(db, s_off, False)

        first = SourceService.scan_all(db, only_due=True)
        assert first["scanned"] == 2 and first["found"] == 4 and first["errors"] == 0
        assert len(fake_yt_dlp["calls"]) == 2

        # Vừa quét xong → only_due bỏ qua cả 2
        second = SourceService.scan_all(db, only_due=True)
        assert second == {"found": 0, "scanned": 0, "errors": 0, "skipped": 0, "paused": 0, "resting": 0, "revived": 0}
        assert len(fake_yt_dlp["calls"]) == 2

        # only_due=False → quét lại, dedup → 0 mới
        third = SourceService.scan_all(db, only_due=False)
        assert third["scanned"] == 2 and third["found"] == 0
        assert len(fake_yt_dlp["calls"]) == 4

        # Quá hạn → đến lượt
        src = db.get(ViralSource, s_tt)
        src.last_scanned_at = src.last_scanned_at - 61 * 60
        db.commit()
        fourth = SourceService.scan_all(db, only_due=True)
        assert fourth["scanned"] == 1
        assert fake_yt_dlp["calls"][-1][-1] == "https://www.tiktok.com/@mrwork93"


def _ready(db, page: str, n: int, start: int = 1):
    for i in range(start, start + n):
        db.add(ViralMaterial(platform="tiktok", url=f"https://www.tiktok.com/@x/video/{page[-3:]}{i}",
                             status=ViralStatus.READY, target_page=page))
    db.commit()


def _source_to(db, url: str, pages: list[str]) -> int:
    _, _, sid = SourceService.add_source(db, url, min_views=1)
    src = db.get(ViralSource, sid)
    src.target_pages_list = pages
    db.commit()
    return sid


def test_scan_all_pauses_source_when_every_target_page_has_enough_ready(session_factory, fake_yt_dlp, monkeypatch):
    """PLAN-071: page đủ video chờ đăng thì nguồn bỏ quét, không ghi last_scanned_at."""
    monkeypatch.setattr(sources, "_setting_int",
                        lambda db, key, fallback: 3 if key == "viral.source_skip_ready_per_page" else fallback)
    with session_factory() as db:
        full = _source_to(db, "https://www.tiktok.com/@full", ["page_full"])
        low = _source_to(db, "https://www.tiktok.com/@low", ["page_low"])
        mixed = _source_to(db, "https://www.tiktok.com/@mixed", ["page_full", "page_low"])
        nopage = _source_to(db, "https://www.tiktok.com/@nopage", [])
        _ready(db, "page_full", 3)
        _ready(db, "page_low", 2)

        out = SourceService.scan_all(db, only_due=True)

        assert out["paused"] == 1 and out["scanned"] == 3
        scanned = {c[-1] for c in fake_yt_dlp["calls"]}
        assert "https://www.tiktok.com/@full" not in scanned
        assert {"https://www.tiktok.com/@low", "https://www.tiktok.com/@mixed", "https://www.tiktok.com/@nopage"} <= scanned
        assert db.get(ViralSource, full).last_scanned_at is None
        assert all(db.get(ViralSource, s).last_scanned_at for s in (low, mixed, nopage))


def test_ready_count_ignores_videos_already_scheduled_on_buffer(session_factory, fake_yt_dlp, monkeypatch):
    """PLAN-160: video đã hẹn Buffer vẫn READY khi sync tắt — không được tính là «sẵn sàng» để chặn quét."""
    monkeypatch.setattr(sources, "_setting_int",
                        lambda db, key, fallback: 3 if key == "viral.source_skip_ready_per_page" else fallback)
    with session_factory() as db:
        sid = _source_to(db, "https://www.tiktok.com/@sched", ["page_sched"])
        _ready(db, "page_sched", 5)
        mats = db.query(ViralMaterial).filter(ViralMaterial.target_page == "page_sched").order_by(ViralMaterial.id).all()
        for m in mats[:4]:
            db.add(Job(platform="buffer", caption="x", target_page="page_sched", viral_material_id=m.id,
                       status=JobStatus.DONE, schedule_ts=1))
        # job FAILED / job sang kênh khác không làm video thành «đã hẹn»
        db.add(Job(platform="buffer", caption="x", target_page="page_sched", viral_material_id=mats[4].id,
                   status=JobStatus.FAILED, schedule_ts=2))
        db.add(Job(platform="buffer", caption="x", target_page="page_other", viral_material_id=mats[4].id,
                   status=JobStatus.DONE, schedule_ts=3))
        db.commit()

        assert SourceService._ready_by_page(db) == {"page_sched": 1}
        out = SourceService.scan_all(db, only_due=True)
        assert out["paused"] == 0 and out["scanned"] == 1
        assert db.get(ViralSource, sid).last_scanned_at


@pytest.fixture
def sent(monkeypatch):
    msgs: list[str] = []
    monkeypatch.setattr(sources, "_notify", msgs.append)
    return msgs


def _due_again(db, sid):
    db.get(ViralSource, sid).last_scanned_at = None
    db.commit()


def test_empty_source_rests_after_three_scans_then_retries(session_factory, fake_yt_dlp, sent, monkeypatch):
    """PLAN-161: 3 lần quét liền không ra video mới → nghỉ 24 giờ, báo 1 lần; hết hạn tự quét lại."""
    monkeypatch.setattr(sources, "_page_names", lambda: {"page_dry": "Kênh Khô"})
    clock = {"t": 1_800_000_000}
    monkeypatch.setattr(sources, "now_ts", lambda: clock["t"])
    with session_factory() as db:
        url = "https://www.tiktok.com/@dry"
        sid = _source_to(db, url, ["page_dry"])
        fake_yt_dlp["stdout_for"][url] = ""  # nguồn cạn: không có video nào

        for _ in range(3):
            _due_again(db, sid)
            assert SourceService.scan_all(db, only_due=True)["scanned"] == 1
        assert len(sent) == 1 and "@dry" in sent[0] and "Kênh Khô: còn 0 video chưa hẹn" in sent[0]

        _due_again(db, sid)
        out = SourceService.scan_all(db, only_due=True)
        assert out["scanned"] == 0 and out["resting"] == 1

        manual = SourceService.scan_all(db, only_due=False)  # quét tay vẫn chạy
        assert manual["scanned"] == 1

        clock["t"] += sources.REST_HOURS * 3600 + 1
        _due_again(db, sid)
        assert SourceService.scan_all(db, only_due=True)["scanned"] == 1
        assert len(sent) == 1  # vẫn cạn: nghỉ tiếp, không báo lại

        clock["t"] += sources.REST_HOURS * 3600 + 1
        fake_yt_dlp["stdout_for"].pop(url)  # có lại video
        _due_again(db, sid)
        out = SourceService.scan_all(db, only_due=True)
        assert out["found"] > 0
        assert len(sent) == 2 and "có lại" in sent[1]
        assert sources._load_rest_state() == {}


def test_scan_errors_do_not_count_as_empty(session_factory, fake_yt_dlp, sent):
    with session_factory() as db:
        sid = _source_to(db, "https://www.tiktok.com/@err", ["p"])
        fake_yt_dlp["fail"] = "ERROR: boom"
        for _ in range(4):
            _due_again(db, sid)
            SourceService.scan_all(db, only_due=True)
        assert sent == [] and sources._load_rest_state() == {}


def test_found_resets_empty_streak(session_factory, fake_yt_dlp, sent):
    with session_factory() as db:
        url = "https://www.tiktok.com/@flip"
        sid = _source_to(db, url, ["p"])
        fake_yt_dlp["stdout_for"][url] = ""
        for _ in range(2):
            _due_again(db, sid)
            SourceService.scan_all(db, only_due=True)
        assert sources._load_rest_state()[str(sid)]["empty_streak"] == 2
        fake_yt_dlp["stdout_for"].pop(url)
        _due_again(db, sid)
        SourceService.scan_all(db, only_due=True)
        assert sources._load_rest_state() == {} and sent == []


def test_rest_state_ignored_when_source_url_changed(session_factory, fake_yt_dlp, sent):
    """Mục nghỉ cũ (id bị dùng lại / đổi URL) không được làm nguồn mới nghỉ oan."""
    with session_factory() as db:
        sid = _source_to(db, "https://www.tiktok.com/@new", ["p"])
        sources._save_rest_state({str(sid): {"url": "https://www.tiktok.com/@old", "empty_streak": 3,
                                             "rest_until": 9_999_999_999, "notified": True}})
        out = SourceService.scan_all(db, only_due=True)
        assert out["scanned"] == 1 and out["resting"] == 0


def test_rest_bookkeeping_error_does_not_stop_other_sources(session_factory, fake_yt_dlp, sent, monkeypatch):
    def _boom(*a, **k):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(sources, "_apply_scan_result", _boom)
    with session_factory() as db:
        _source_to(db, "https://www.tiktok.com/@a1", ["p"])
        _source_to(db, "https://www.tiktok.com/@a2", ["p"])
        assert SourceService.scan_all(db, only_due=True)["scanned"] == 2


def _active(db, *pages):
    for page in pages:
        db.add(Job(platform="buffer", caption="x", target_page=page, status=JobStatus.DONE, schedule_ts=1,
                   created_at=int(sources.now_ts())))
    db.commit()


def _off_since(db, sid, ts):
    src = db.get(ViralSource, sid)
    src.enabled = False
    db.commit()
    db.query(ViralSource).filter(ViralSource.id == sid).update({"updated_at": ts}, synchronize_session=False)
    db.commit()


def test_starving_page_revives_one_disabled_source(session_factory, fake_yt_dlp, sent, monkeypatch):
    """PLAN-164: kênh thiếu bài + không còn nguồn đang quét → tự bật lại 1 nguồn tắt (tắt đủ 24 giờ), báo Telegram."""
    monkeypatch.setattr(sources, "_page_names", lambda: {"page_s": "Sống Nhẹ"})
    clock = {"t": 1_800_000_000}
    monkeypatch.setattr(sources, "now_ts", lambda: clock["t"])
    with session_factory() as db:
        dry = _source_to(db, "https://www.tiktok.com/@dry", ["page_s"])
        old_off = _source_to(db, "https://www.tiktok.com/@oldoff", ["page_s"])
        fresh_off = _source_to(db, "https://www.tiktok.com/@freshoff", ["page_s"])
        _off_since(db, old_off, clock["t"] - 10 * 86400)
        _off_since(db, fresh_off, clock["t"] - 3600)  # chủ bot vừa tắt → để yên
        sources._save_rest_state({str(dry): {"url": "https://www.tiktok.com/@dry", "rest_until": clock["t"] + 3600}})
        _active(db, "page_s")

        out = SourceService.scan_all(db, only_due=True)

        assert out["revived"] == 1
        assert db.get(ViralSource, old_off).enabled is True
        assert db.get(ViralSource, fresh_off).enabled is False
        assert len(sent) == 1 and "Sống Nhẹ" in sent[0] and "@oldoff" in sent[0]

        # Chủ bot tắt lại → trong 7 ngày bot không bật lại
        _off_since(db, old_off, clock["t"] - 2 * 86400)
        clock["t"] += 86400
        sources._save_rest_state({**sources._load_rest_state(),
                                  str(dry): {"url": "https://www.tiktok.com/@dry", "rest_until": clock["t"] + 3600}})
        # oldoff đang trong 7 ngày chờ → giữ tắt; freshoff nay đã tắt đủ 24 giờ → tới lượt nó
        assert SourceService.scan_all(db, only_due=True)["revived"] == 1
        assert db.get(ViralSource, old_off).enabled is False
        assert db.get(ViralSource, fresh_off).enabled is True


def test_no_revive_when_page_has_enough_or_active_source(session_factory, fake_yt_dlp, sent):
    with session_factory() as db:
        _source_to(db, "https://www.tiktok.com/@on", ["page_a"])  # còn nguồn đang quét
        off_a = _source_to(db, "https://www.tiktok.com/@offa", ["page_a"])
        _off_since(db, off_a, 1)
        off_b = _source_to(db, "https://www.tiktok.com/@offb", ["page_b"])
        _off_since(db, off_b, 1)
        _ready(db, "page_b", sources.LOW_READY)  # đủ bài
        off_c = _source_to(db, "https://www.tiktok.com/@offc", ["page_dead"])  # kênh đã bỏ: không có bài Buffer gần đây
        _off_since(db, off_c, 1)
        _active(db, "page_a", "page_b")
        assert SourceService.scan_all(db, only_due=True)["revived"] == 0
        assert not db.get(ViralSource, off_c).enabled
        assert not db.get(ViralSource, off_a).enabled and not db.get(ViralSource, off_b).enabled


def test_scan_all_manual_or_threshold_zero_always_scans(session_factory, fake_yt_dlp, monkeypatch):
    with session_factory() as db:
        _source_to(db, "https://www.tiktok.com/@full", ["page_full"])
        _ready(db, "page_full", 5)

        monkeypatch.setattr(sources, "_setting_int",
                            lambda db, key, fallback: 3 if key == "viral.source_skip_ready_per_page" else fallback)
        manual = SourceService.scan_all(db, only_due=False)
        assert manual["scanned"] == 1 and manual["paused"] == 0

        src = db.query(ViralSource).one()
        src.last_scanned_at = None
        db.commit()
        monkeypatch.setattr(sources, "_setting_int",
                            lambda db, key, fallback: 0 if key == "viral.source_skip_ready_per_page" else fallback)
        off = SourceService.scan_all(db, only_due=True)
        assert off["scanned"] == 1 and off["paused"] == 0


def test_skip_ready_setting_registered():
    from toolsauto.core import settings as runtime_settings

    spec = runtime_settings.SETTINGS["viral.source_skip_ready_per_page"]
    assert spec.type == "int" and spec.default_getter() == 15 and spec.min == 0


def test_scan_all_counts_errors(session_factory, fake_yt_dlp):
    fake_yt_dlp["fail"] = "ERROR: boom"
    with session_factory() as db:
        SourceService.add_source(db, "https://www.tiktok.com/@a", min_views=1)
        SourceService.add_source(db, "https://www.tiktok.com/@b", min_views=1)
        out = SourceService.scan_all(db, only_due=False)
        assert out["scanned"] == 2 and out["errors"] == 2 and out["found"] == 0


# ---------------------------------------------------------------------------
# sweep: NEW không account → READY (ADR-018 + ADR-019 mục 4)
# ---------------------------------------------------------------------------
@pytest.fixture
def fake_pipeline(tmp_path, monkeypatch):
    """yt-dlp + ReupProcessor giả như tests/test_viral_ready_without_account.py."""
    monkeypatch.setattr(config, "REUP_DIR", tmp_path / "reup")
    monkeypatch.setattr(processor, "_get_runtime_int", lambda db, key, fallback: fallback)
    monkeypatch.setattr(ViralService, "ffmpeg_available", staticmethod(lambda: True))
    monkeypatch.setattr(ViralService, "ensure_reup_thumbnail", staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(reup_variants, "record_reup_variant", lambda **k: None)
    calls = {"preflight": 0, "download": 0, "reup": 0}

    def fake_run(cmd, *args, **kwargs):
        argv = [str(c) for c in cmd]
        if "--dump-single-json" in argv:
            calls["preflight"] += 1
            info = {"title": "demo", "view_count": 1234, "formats": [{"vcodec": "vp9", "ext": "webm"}]}
            return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(info), stderr="")
        if "-o" not in argv:
            # ADR-024: pipeline con goi ffprobe/ffmpeg lay pHash - khong phai lenh tai.
            return subprocess.CompletedProcess(argv, 1, stdout="", stderr="")
        calls["download"] += 1
        out = argv[argv.index("-o") + 1].replace("%(id)s", "src").replace("%(ext)s", "webm")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "wb") as fh:
            # ADR-024 so trung theo sha256: moi material phai ra noi dung KHAC nhau,
            # neu khong material thu hai bi coi la trung (dung y ADR, hong y test nay).
            fh.write(out.encode("utf-8").ljust(2048, b"\x00"))
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr(processor.subprocess, "run", fake_run)

    def fake_reup(input_path, platform="unknown", **kwargs):
        calls["reup"] += 1
        out = os.path.splitext(input_path)[0] + "_reup.mp4"
        with open(out, "wb") as fh:
            fh.write(b"\x01" * 4096)
        return ReupResult(success=True, output_path=out, metrics={})

    monkeypatch.setattr(reup_processor.ReupProcessor, "process", staticmethod(fake_reup))
    return calls


def test_sweep_picks_orphan_new_without_any_active_account(session_factory, fake_pipeline):
    # (Không dùng fake_yt_dlp ở đây: sources.subprocess và processor.subprocess là cùng module,
    # hai mock sẽ đè nhau — seed material đúng dạng scan_source tạo ra.)
    with session_factory() as db:
        # Không có account nào (active_accounts rỗng) — vẫn phải gom material của nguồn
        for vid, views in (("aaa111", 8_000_000), ("ccc333", 2_500_000)):
            db.add(ViralMaterial(platform="youtube", url=f"https://youtube.com/shorts/{vid}", title="", views=views, status=ViralStatus.NEW, scraped_by_account_id=None))
        db.commit()
        ids = [m.id for m in db.query(ViralMaterial).filter(ViralMaterial.status == ViralStatus.NEW).all()]
        assert len(ids) == 2

    with session_factory() as db:
        processor.ViralProcessorService().process_all(db)

    with session_factory() as db:
        for mid in ids:
            mat = db.get(ViralMaterial, mid)
            assert mat.status == ViralStatus.READY, (mat.status, mat.last_error)
            assert mat.scraped_by_account_id is None
        assert db.query(Job).count() == 0
    assert fake_pipeline == {"preflight": 2, "download": 2, "reup": 2}


def test_sweep_orphan_new_also_gathered_alongside_account_materials(session_factory, fake_pipeline):
    """Có account active (không phải facebook ACTIVE) → NEW của account + NEW mồ côi đều được gom."""
    with session_factory() as db:
        acc = Account(name="tt", platform="tiktok", is_active=True, login_status="ACTIVE")
        db.add(acc)
        db.commit()
        db.add(ViralMaterial(platform="tiktok", url="https://www.tiktok.com/@x/video/1", title="", views=10, status=ViralStatus.NEW, scraped_by_account_id=acc.id))
        db.add(ViralMaterial(platform="tiktok", url="https://www.tiktok.com/@y/video/2", title="", views=20, status=ViralStatus.NEW, scraped_by_account_id=None))
        db.commit()
    with session_factory() as db:
        processor.ViralProcessorService().process_all(db)
    with session_factory() as db:
        statuses = {m.url: m.status for m in db.query(ViralMaterial).all()}
        # Mồ côi → READY (không account); của account đi đường cũ (không còn NEW)
        assert statuses["https://www.tiktok.com/@y/video/2"] == ViralStatus.READY
        assert statuses["https://www.tiktok.com/@x/video/1"] != ViralStatus.NEW
    assert fake_pipeline["download"] == 2


# ---------------------------------------------------------------------------
# ADR-026 — update_source: sửa tại chỗ Min views / Max video / Page đích
# ---------------------------------------------------------------------------


def _seeded_source(db, **over):
    """Nguồn đã quét vài lần — để kiểm update KHÔNG làm mất lịch sử quét."""
    base = dict(
        platform="tiktok", url="https://www.tiktok.com/@shop", handle="shop",
        min_views=1000, max_videos=3, enabled=True,
        last_scanned_at=1_700_000_000, last_found=7, last_error=None,
    )
    base.update(over)
    src = ViralSource(**base)
    src.target_pages_list = ["https://facebook.com/p1"]
    db.add(src)
    db.commit()
    db.refresh(src)
    return src


def test_update_source_changes_numbers_and_keeps_scan_history(session_factory):
    """Đúng ca của Owner: max 3 → 50 mà không mất 'Quét cuối' / 'Tìm thấy'."""
    with session_factory() as db:
        sid = _seeded_source(db).id
        ok, msg = SourceService.update_source(db, sid, min_views=5000, max_videos=50, target_pages=["https://facebook.com/p1"])
        assert ok, msg
        src = db.get(ViralSource, sid)
        assert (src.min_views, src.max_videos) == (5000, 50)
        assert (src.last_scanned_at, src.last_found) == (1_700_000_000, 7)
        assert (src.url, src.handle, src.platform) == ("https://www.tiktok.com/@shop", "shop", "tiktok")


def test_update_source_empty_means_back_to_default_not_keep_old(session_factory):
    """Ô để trống ⇒ NULL ⇒ dùng setting chung. Đây là chỗ dễ hiểu ngược nhất (ADR-026 mục 2)."""
    with session_factory() as db:
        sid = _seeded_source(db).id
        ok, _ = SourceService.update_source(db, sid, min_views="", max_videos="", target_pages=[])
        assert ok
        src = db.get(ViralSource, sid)
        assert src.min_views is None and src.max_videos is None


def test_update_source_clearing_pages_also_clears_legacy_column(session_factory):
    """Xoá hết Page phải sạch cả `target_page` cũ, không để lại nguồn sự thật thứ hai."""
    with session_factory() as db:
        sid = _seeded_source(db).id
        assert db.get(ViralSource, sid).target_page == "https://facebook.com/p1"
        ok, _ = SourceService.update_source(db, sid, target_pages=[])
        assert ok
        src = db.get(ViralSource, sid)
        assert src.target_pages is None and src.target_page is None
        assert src.target_pages_list == []


def test_update_source_rewrites_page_list_in_order(session_factory):
    with session_factory() as db:
        sid = _seeded_source(db).id
        ok, msg = SourceService.update_source(db, sid, target_pages=["https://facebook.com/b", "https://facebook.com/a"])
        assert ok and "2 Page đích" in msg
        assert db.get(ViralSource, sid).target_pages_list == ["https://facebook.com/b", "https://facebook.com/a"]


@pytest.mark.parametrize("field,value,needle", [
    ("max_videos", 0, "1–500"),
    ("max_videos", 501, "1–500"),
    ("max_videos", "abc", "số nguyên"),
    ("min_views", -1, "không được âm"),
    ("min_views", "x", "số nguyên"),
])
def test_update_source_rejects_bad_values_without_touching_db(session_factory, field, value, needle):
    with session_factory() as db:
        sid = _seeded_source(db).id
        ok, msg = SourceService.update_source(db, sid, **{field: value})
        assert not ok and needle in msg
        src = db.get(ViralSource, sid)
        # Không ghi gì: cả hai số lẫn Page đều y nguyên
        assert (src.min_views, src.max_videos) == (1000, 3)
        assert src.target_pages_list == ["https://facebook.com/p1"]


def test_update_source_unknown_id_is_false_not_raise(session_factory):
    with session_factory() as db:
        ok, msg = SourceService.update_source(db, 9999, max_videos=10)
        assert not ok and "9999" in msg


# ---------------------------------------------------------------------------
# ADR-028 — kênh TikTok không liệt kê được bằng @handle: dò channel_id từ link video
# ---------------------------------------------------------------------------

VIDEO_LINK = "https://www.tiktok.com/@thacaukechuyen/video/7679052117176372487"
REAL_CID = "MS4wLjABAAAAMgUbPA6oIGGcX7yl0__2kSP_0aeeresNEOf8RsraKcdygGfYqJn5GMSrYFQZDC8Z"


@pytest.fixture
def fake_resolve(monkeypatch):
    """`yt-dlp --dump-json <video>` giả — trả đúng các trường thật đã đo trên máy."""
    state = {"rc": 0, "stdout": json.dumps({
        "id": "7679052117176372487", "channel_id": REAL_CID,
        "uploader": "thacaukechuyen", "channel": "Thả Câu Kể Chuyện", "view_count": 264800,
    }), "stderr": "", "cmds": []}

    def fake_run(cmd, *a, **k):
        argv = [str(c) for c in cmd]
        state["cmds"].append(argv)
        if state["rc"] == "timeout":
            raise subprocess.TimeoutExpired(argv, 60)
        return subprocess.CompletedProcess(argv, state["rc"], stdout=state["stdout"], stderr=state["stderr"])

    monkeypatch.setattr(sources.subprocess, "run", fake_run)
    return state


def test_add_source_tu_link_video_tiktok_thanh_nguon_tiktokuser(session_factory, fake_resolve):
    with session_factory() as db:
        ok, msg, sid = SourceService.add_source(db, VIDEO_LINK, min_views=1000, max_videos=50)
        assert ok, msg
        src = db.get(ViralSource, sid)
        assert src.platform == "tiktok"
        assert src.url == f"tiktokuser:{REAL_CID}"
        assert src.handle == "thacaukechuyen"
        assert (src.min_views, src.max_videos) == (1000, 50)
    # đúng lệnh đọc metadata một video, không phải lệnh liệt kê kênh
    argv = fake_resolve["cmds"][0]
    assert "--dump-json" in argv and "--flat-playlist" not in argv and VIDEO_LINK in argv


def test_link_kenh_handle_van_di_duong_cu_khong_goi_yt_dlp(session_factory, fake_resolve):
    """Kênh liệt kê được thì không tốn một lượt mạng nào — đường cũ y nguyên."""
    with session_factory() as db:
        ok, _, sid = SourceService.add_source(db, "https://tiktok.com/@kenhchay")
        assert ok
        assert db.get(ViralSource, sid).url == "https://www.tiktok.com/@kenhchay"
    assert fake_resolve["cmds"] == []


@pytest.mark.parametrize("url", [
    "https://www.facebook.com/reel/123456789/",
    "https://www.instagram.com/handle/",
    "https://www.youtube.com/watch?v=abc",
])
def test_link_video_ngoai_tiktok_van_bi_tu_choi_nhu_cu(session_factory, fake_resolve, url):
    with session_factory() as db:
        ok, msg, sid = SourceService.add_source(db, url)
        assert (ok, sid) == (False, None) and msg
    assert fake_resolve["cmds"] == []


def test_video_khong_co_channel_id_thi_tu_choi_co_ly_do(session_factory, fake_resolve):
    fake_resolve["stdout"] = json.dumps({"id": "1", "uploader": "ai_do"})
    with session_factory() as db:
        ok, msg, sid = SourceService.add_source(db, VIDEO_LINK)
        assert (ok, sid) == (False, None)
        assert "channel_id" in msg
        assert db.query(ViralSource).count() == 0


def test_yt_dlp_loi_khi_do_thi_tu_choi_khong_raise(session_factory, fake_resolve):
    fake_resolve["rc"] = 1
    fake_resolve["stdout"] = ""
    fake_resolve["stderr"] = "ERROR: [tiktok] 7679052117176372487: Video not available"
    with session_factory() as db:
        ok, msg, sid = SourceService.add_source(db, VIDEO_LINK)
        assert (ok, sid) == (False, None)
        assert "Không đọc được video này" in msg and "Video not available" in msg


def test_do_channel_id_qua_lau_thi_tu_choi_khong_treo(session_factory, fake_resolve):
    fake_resolve["rc"] = "timeout"
    with session_factory() as db:
        ok, msg, sid = SourceService.add_source(db, VIDEO_LINK)
        assert (ok, sid) == (False, None)
        assert f"{sources.RESOLVE_TIMEOUT_SEC}s" in msg


def test_quet_gap_loi_secondary_user_id_thi_ghi_huong_dan_tieng_viet(session_factory, monkeypatch):
    """
    Nguyên văn tiếng Anh bị bảng cắt còn 40 ký tự, Owner không biết phải làm gì.
    Lưu ý: chính thông báo này cũng nổ khi channel_id sai/cụt — xem ADR-028 phần Bối cảnh.
    """
    stderr = (
        "ERROR: [tiktok:user] thacaukechuyen: Unable to extract secondary user ID. "
        'If you are able to get the channel_id from a video posted by this user, try using '
        '"tiktokuser:channel_id" as the input URL'
    )
    monkeypatch.setattr(
        sources.subprocess, "run",
        lambda cmd, *a, **k: subprocess.CompletedProcess([str(c) for c in cmd], 1, stdout="", stderr=stderr),
    )
    with session_factory() as db:
        src = ViralSource(platform="tiktok", url="https://www.tiktok.com/@thacaukechuyen", handle="thacaukechuyen")
        db.add(src)
        db.commit()
        found, skipped, error = SourceService.scan_source(db, src)

        assert (found, skipped) == (0, 0)
        assert error == sources.MSG_TIKTOK_NEED_VIDEO_LINK
        assert "link MỘT video" in db.get(ViralSource, src.id).last_error


def test_impersonate_chi_bat_khi_co_curl_cffi(session_factory, fake_yt_dlp, monkeypatch):
    """Có gói ⇒ giả Chrome (TikTok chặn IP lạ); không gói ⇒ chạy như cũ, KHÔNG được chết."""
    from toolsauto.features.viral_intake import sources as srcmod

    monkeypatch.setattr(srcmod, "impersonate_args", lambda: ("--impersonate", "chrome"))
    with session_factory() as db:
        _, _, sid = SourceService.add_source(db, "https://www.tiktok.com/@mrwork93", min_views=1)
        SourceService.scan_source(db, db.get(ViralSource, sid))
    argv = fake_yt_dlp["calls"][-1]
    assert argv[argv.index("--impersonate") + 1] == "chrome"

    monkeypatch.setattr(srcmod, "impersonate_args", lambda: ())
    with session_factory() as db:
        SourceService.scan_source(db, db.get(ViralSource, sid))
    assert "--impersonate" not in fake_yt_dlp["calls"][-1]


def test_youtube_khong_gia_chrome(session_factory, fake_yt_dlp, monkeypatch):
    from toolsauto.features.viral_intake import sources as srcmod

    monkeypatch.setattr(srcmod, "impersonate_args", lambda: ("--impersonate", "chrome"))
    with session_factory() as db:
        _, _, sid = SourceService.add_source(db, "https://www.youtube.com/@albert_cancook/shorts", min_views=1)
        SourceService.scan_source(db, db.get(ViralSource, sid))
    assert "--impersonate" not in fake_yt_dlp["calls"][-1]


def test_dem_video_cho_theo_dung_nguon(session_factory):
    with session_factory() as db:
        a = ViralSource(platform="tiktok", url="https://www.tiktok.com/@a", handle="a", enabled=True)
        b = ViralSource(platform="tiktok", url="https://www.tiktok.com/@b", handle="b", enabled=True)
        db.add_all([a, b])
        db.commit()
        for i in range(20):
            db.add(ViralMaterial(
                url=f"https://www.tiktok.com/@a/video/{i}", platform="tiktok",
                status=ViralStatus.NEW, source_id=a.id, views=1,
            ))
        db.add(ViralMaterial(
            url="https://www.tiktok.com/@x/video/1", platform="tiktok",
            status=ViralStatus.NEW, source_id=None, views=1,
        ))
        db.commit()
        assert SourceService.waiting_count(db, a.id) == 20
        assert SourceService.waiting_count(db, b.id) == 0


def test_nguon_tat_khong_quet_va_khong_xoa(session_factory, fake_yt_dlp):
    from toolsauto.bootstrap_hooks import register_feature_hooks
    from toolsauto.core import feature_hooks

    with session_factory() as db:
        _, _, sid = SourceService.add_source(db, "https://www.tiktok.com/@a", min_views=1, max_videos=5)
        for status, i in (
            (ViralStatus.NEW, 1),
            (ViralStatus.PROCESSING, 2),
            (ViralStatus.READY, 3),
        ):
            db.add(ViralMaterial(
                url=f"https://www.tiktok.com/@a/video/{i}", platform="tiktok",
                status=status, source_id=sid, views=10,
            ))
        db.commit()
        assert SourceService.set_enabled(db, sid, False) is True
        src = db.get(ViralSource, sid)
        before = db.query(ViralMaterial).count()
        found, skipped, error = SourceService.scan_source(db, src)
        assert (found, error) == (0, None)
        assert fake_yt_dlp["calls"] == []
        assert db.query(ViralMaterial).count() == before
        assert SourceService.waiting_count(db, sid) == 1

        register_feature_hooks()
        res = feature_hooks.call("viral.scan_source", db, sid)
        assert res["ok"] is False and "tắt" in res["msg"]
        assert fake_yt_dlp["calls"] == []

        assert SourceService.set_enabled(db, sid, True) is True
        found, skipped, error = SourceService.scan_source(db, db.get(ViralSource, sid))
        assert fake_yt_dlp["calls"]
        assert error is None


def test_quet_dung_khi_du_so_toi_da(session_factory, fake_yt_dlp):
    with session_factory() as db:
        _, _, sid = SourceService.add_source(db, "https://www.tiktok.com/@a", min_views=1000, max_videos=3)
        src = db.get(ViralSource, sid)
        lines = [
            json.dumps({
                "id": str(8000 + i), "uploader": "a", "title": f"v{i}", "view_count": 5_000,
            })
            for i in range(10)
        ]
        fake_yt_dlp["stdout_for"][src.url] = "\n".join(lines) + "\n"
        found, skipped, error = SourceService.scan_source(db, src)
        assert error is None and found == 3
        mats = db.query(ViralMaterial).order_by(ViralMaterial.id).all()
        assert [m.source_id for m in mats] == [sid, sid, sid]
        assert [m.url for m in mats] == [
            "https://www.tiktok.com/@a/video/8000",
            "https://www.tiktok.com/@a/video/8001",
            "https://www.tiktok.com/@a/video/8002",
        ]


def test_dat_nguong_rieng_khong_dung_nguon_khac(session_factory, fake_yt_dlp, monkeypatch):
    from toolsauto.core import settings as runtime_settings

    with session_factory() as db:
        muc_xem = runtime_settings.get_int("viral.min_views", db=db)
        muc_video = runtime_settings.get_int("viral.max_videos_per_channel", db=db)
        _, _, aid = SourceService.add_source(
            db, "https://www.tiktok.com/@a", target_page="https://facebook.com/p1",
        )
        _, _, bid = SourceService.add_source(
            db, "https://www.tiktok.com/@b", min_views=9, max_videos=9,
        )
        src_a = db.get(ViralSource, aid)
        pages_before = list(src_a.target_pages_list)
        ok, msg = SourceService.set_source_limits(db, aid, min_views=1000, max_videos=3)
        assert ok, msg
        db.refresh(src_a)
        assert (src_a.min_views, src_a.max_videos) == (1000, 3)
        assert src_a.target_pages_list == pages_before
        src_b = db.get(ViralSource, bid)
        assert (src_b.min_views, src_b.max_videos) == (9, 9)
        assert runtime_settings.get_int("viral.min_views", db=db) == muc_xem
        assert runtime_settings.get_int("viral.max_videos_per_channel", db=db) == muc_video

        ok, msg = SourceService.set_source_limits(db, aid, min_views="", max_videos="")
        assert ok, msg
        db.refresh(src_a)
        assert src_a.min_views is None and src_a.max_videos is None

        ok, msg = SourceService.set_source_limits(db, bid, min_views=-1, max_videos=3)
        assert not ok and "âm" in msg
        ok, msg = SourceService.set_source_limits(db, bid, min_views=1, max_videos=0)
        assert not ok
        ok, msg = SourceService.set_source_limits(db, bid, min_views="x", max_videos=2)
        assert not ok and "số nguyên" in msg
        db.refresh(src_b)
        assert (src_b.min_views, src_b.max_videos) == (9, 9)

        lines = [
            json.dumps({"id": str(9000 + i), "uploader": "a", "title": f"v{i}", "view_count": 500})
            for i in range(5)
        ]
        fake_yt_dlp["stdout_for"][src_a.url] = "\n".join(lines) + "\n"

        def _muc_chung(db, key, fallback):
            if key == "viral.min_views":
                return 100
            if key == "viral.max_videos_per_channel":
                return 2
            return fallback

        monkeypatch.setattr(sources, "_setting_int", _muc_chung)
        found, skipped, error = SourceService.scan_source(db, db.get(ViralSource, aid))
        assert error is None and found == 2


def test_chon_page_sau_thi_video_cu_chua_dang_nhan_page(session_factory):
    with session_factory() as db:
        src = ViralSource(platform="tiktok", url="https://www.tiktok.com/@x", handle="x", enabled=True)
        db.add(src)
        db.commit()
        def mat(n, status, page=None):
            m = ViralMaterial(url=f"https://www.tiktok.com/@x/video/{n}", platform="tiktok", status=status, source_id=src.id)
            if page:
                m.target_pages_list = [page]
            db.add(m)
            return m
        ready, new, posted, manual, other = (
            mat(1, ViralStatus.READY), mat(2, ViralStatus.NEW), mat(3, ViralStatus.POSTED),
            mat(4, ViralStatus.READY, "page_tay"), mat(5, ViralStatus.DUPLICATE),
        )
        db.commit()

        ok, msg = SourceService.update_source(db, src.id, target_pages=["yt_page"])

        assert ok and "2 video đã quét trước đó nhận Page này." in msg
        for m in (ready, new, posted, manual, other):
            db.refresh(m)
        assert ready.target_page == "yt_page" and new.target_page == "yt_page"
        assert posted.target_page is None and other.target_page is None
        assert manual.target_page == "page_tay"


def test_facebook_scan_goes_past_reels_already_taken(session_factory, monkeypatch):
    """PLAN-255: lấy xong 3 reels đầu thì lượt sau phải tới được 3 reels cũ hơn."""
    page = [f"https://www.facebook.com/reel/{n}" for n in range(8)]
    depths = []

    def scan(_url, max_videos):
        depths.append(max_videos)
        return page[:max_videos]

    monkeypatch.setattr("toolsauto.features.viral_intake.facebook_scraper.scan_facebook_reels", scan)
    with session_factory() as db:
        src = ViralSource(platform="facebook", url="https://www.facebook.com/shop/reels", handle="shop", enabled=True, max_videos=3)
        db.add(src)
        db.commit()
        found = [SourceService.scan_source(db, src)[0] for _ in range(4)]
        assert found == [3, 3, 2, 0] and depths == [3, 6, 9, 11]
        assert db.query(ViralMaterial).count() == 8

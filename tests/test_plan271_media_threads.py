"""PLAN-271 — rà soát viral_intake / threads / core.media: mỗi lỗi đã vá có một test đỏ trên bản cũ.

ffmpeg chạy thật trên clip rất nhỏ; không mạng, không trình duyệt, SQLite tạm.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

import toolsauto.config as config
from tests.test_customer_agent_runtime import DRAFT, NEED, setup  # noqa: F401 — fixture
from tests.test_source_stop import _status, _video, buffer, db  # noqa: F401 — fixture
from tests.test_source_stop import _source as _stop_source
from tests.test_threads_dm import ACC, FakeDm, _decider, _run, explicit_dm_permissions  # noqa: F401 — fixture
from tests.test_threads_dm import NOW as DM_NOW
from tests.test_viral_ready_without_account import fake_pipeline, session_factory  # noqa: F401 — fixture
from toolsauto.constants import VIRAL_PROCESS_MAX_TRIES, ViralStatus
from toolsauto.core import shutdown
from toolsauto.core.database.models import Account, ViralMaterial
from toolsauto.core.media import ffmpeg_path, video, video_protector
from toolsauto.features.threads.growth.config import AccountRole, TargetBot, _role_from
from toolsauto.features.threads.growth.dm import INBOX, DmMessage, DmRow
from toolsauto.features.threads.growth.dm_agent import Decision, handle_inbox
from toolsauto.features.threads.growth.scanner import ScannedPost
from toolsauto.features.threads.growth.storage import GrowthStorage
from toolsauto.features.viral_intake import processor, reup_processor, scan, source_stop
from toolsauto.features.viral_intake.dedup import find_duplicate
from toolsauto.features.viral_intake.reup_processor import ReupProcessor, ReupResult
from toolsauto.features.viral_intake.service import ViralService
from toolsauto.features.viral_intake.sources import MSG_VIDEO_LINK, _classify
from tests.parts import Parts

worker = Parts("toolsauto.features.threads.growth.worker", "toolsauto.features.threads.growth.cycle")

NOW = datetime.now(timezone.utc)  # giờ đăng do kho tự ghi theo giờ thật nên test cũng phải chạy giờ thật
ANLINH = AccountRole(enabled=True, bots=("cashbot", "ai_store"), max_per_day=16, max_per_hour=3, comment_replies=True)
COMMENT = "Clip này xem cuốn thật. Cho mình xin phép quảng cáo một câu được không, không tiện thì thôi nha"
STYLE = "comment_style:ask_permission · no_link · test · topic_ok:v1"


# ── 1. Comment Threads: gửi được, bỏ hàng cũ, vẫn trong hạn mức ────────────────────────────────────────


@pytest.fixture
def growth(setup):  # noqa: F811
    w, store, browser, _, _ = setup
    browser.handle = worker.ACCOUNTS["anlinh"].handle
    w.now = lambda: datetime.now(timezone.utc)
    return w, store, browser


def _offer(store, code, hours=1):
    return store.save_post(
        code, f"https://www.threads.com/@demo/post/{code}", code, NEED, TargetBot.AI_STORE, worker.ABVariant.VARIANT_A,
        DRAFT, relevance_score=80, status="approved", post_created_at=(NOW - timedelta(hours=hours)).isoformat())


def _comment(store, code, hours=1, author=None):
    return store.save_post(
        code, f"https://www.threads.com/@demo/post/{code}", author or code, "Bài đông người xem", TargetBot.AI_STORE,
        worker.ABVariant.VARIANT_A, COMMENT, relevance_score=80, ai_analysis=STYLE, status="approved", auto_approved=True,
        post_created_at=(NOW - timedelta(hours=hours)).isoformat(),
    )


def _post(w, role=ANLINH):
    report = worker.CycleReport()
    w.post_queue("/profile", report, account="anlinh", role=role)
    return report


def test_live_account_sends_new_comment_and_never_the_backlog(growth):
    w, store, browser = growth
    old, new = _comment(store, "OLD", hours=49), _comment(store, "NEW")

    report = _post(w)

    assert [url.rsplit("/", 1)[-1] for url, _ in browser.sent] == ["NEW"] and report.posted == 1
    assert store.get_post_by_id(new)["status"] == "posted" and store.get_post_by_id(new)["account"] == "anlinh"
    assert store.get_post_by_id(old)["status"] == "rejected"


def test_customer_reply_goes_before_comment_and_both_share_the_cap(growth):
    w, store, browser = growth
    comments = [_comment(store, f"C{i}") for i in range(5)]
    offer = _offer(store, "OFFER")

    _post(w)
    _post(w)

    assert browser.sent[0][0].endswith("OFFER") and len(browser.sent) == 3  # 3 / giờ tính chung hai loại
    assert store.get_post_by_id(offer)["status"] == "posted"
    assert [store.get_post_by_id(i)["status"] for i in comments].count("approved") == 3


def test_daily_cap_and_switches_stop_comments(growth):
    w, store, browser = growth
    _comment(store, "C")
    _post(w, replace(ANLINH, max_per_day=0))
    _post(w, replace(ANLINH, enabled=False))
    _post(w, replace(ANLINH, bots=("cashbot",)))
    _post(w, replace(ANLINH, comment_replies=False))
    assert browser.sent == []
    assert _role_from({}, AccountRole()).comment_replies is False  # file vai cũ chưa có khoá này: không gửi
    assert _role_from({"comment_replies": True}, AccountRole()).comment_replies is True


def test_comment_waits_while_a_send_is_unconfirmed_and_respects_author_cooldown(growth):
    w, store, browser = growth
    sent = _comment(store, "SENT", author="khach")
    assert store.begin_submission(sent, COMMENT, "anlinh", now=NOW - timedelta(minutes=5))
    assert store.finish_submission(sent, "anlinh", "unconfirmed")
    again = _comment(store, "AGAIN", author="khach")

    _post(w)
    assert browser.sent == [] and store.get_post_by_id(again)["status"] == "approved"  # còn trong 30 phút giữ

    w.now = lambda: NOW + timedelta(minutes=40)
    _post(w)
    assert browser.sent == [] and store.get_post_by_id(again)["status"] == "rejected"  # hết giữ, vẫn trong 14 ngày


def test_stale_comments_leave_in_bounded_batches_and_free_the_author(tmp_path):
    store = GrowthStorage(tmp_path / "g.sqlite")
    stale = [_comment(store, f"S{i}", hours=60, author="khach") for i in range(5)]
    fresh, offer = _comment(store, "F", hours=2), _offer(store, "OFFER_OLD", hours=60)
    since, cutoff = NOW - timedelta(days=14), NOW - timedelta(hours=48)

    assert not store.replied_author_since("khach", since, pending_since=cutoff)  # nhả ngay, không đợi dọn hết
    assert store.replied_author_since("F", since, pending_since=cutoff)
    assert [store.reject_stale_comments(cutoff, limit=2) for _ in range(4)] == [2, 2, 1, 0]
    assert {store.get_post_by_id(i)["status"] for i in stale} == {"rejected"}
    assert store.get_post_by_id(fresh)["status"] == store.get_post_by_id(offer)["status"] == "approved"


def test_scan_accepts_author_whose_only_rows_are_stale_comments(growth):
    w, store, _ = growth
    _comment(store, "S", hours=60, author="khach")
    post = ScannedPost("NEW", "https://www.threads.com/@khach/post/NEW", "khach", "Mình đang cần mua CapCut Pro để dựng video", "")
    assert w._fresh(post, worker.load_worker_config())


# ── 4. Lượt gửi chưa xác minh vẫn chiếm suất ───────────────────────────────────────────────────────────


def test_unconfirmed_sends_count_in_quota_and_cooldown(growth):
    w, store, _ = growth
    for i in range(16):
        pid = _comment(store, f"U{i}", author=f"u{i}")
        stamp = NOW - timedelta(hours=16 - i)
        assert store.begin_submission(pid, COMMENT, "anlinh", now=stamp)
        assert store.finish_submission(pid, "anlinh", "unconfirmed")

    quota = w.runner.posting_quota(NOW, account="anlinh", max_per_day=16, max_per_hour=3)

    assert not quota.allowed and quota.posted_last_day == 16
    assert store.posted_to_author_since("u0", NOW - timedelta(days=14))
    assert store.replied_author_since("u0", NOW - timedelta(days=14))
    assert store.count_posted_since(NOW - timedelta(days=14)) == 0  # KPI «đã đăng» không đổi
    assert store.unsettled_replies("anlinh", now=NOW) == []  # PLAN-261: vẫn chỉ giữ 30 phút


# ── 5. Khách hỏi lại đúng câu cũ ───────────────────────────────────────────────────────────────────────


def _dm_cycle(store, thread, preview, reply="50k bạn nhé"):
    fake = FakeDm([DmRow("1", "khach", preview, 0, INBOX)], {"1": thread})
    handle_inbox(fake, store, ACC, DM_NOW, _run, _decider(Decision("reply", reply, "hỏi giá", "ai_store", 50)))
    return fake.sent


def test_same_question_after_our_answer_is_answered_again(tmp_path):
    store, thread = GrowthStorage(tmp_path / "g.sqlite"), [DmMessage(False, "giá?")]
    assert len(_dm_cycle(store, thread, "giá?")) == 1
    assert _dm_cycle(store, thread, "Bạn: 50k bạn nhé") == []
    thread.append(DmMessage(False, "giá?"))
    assert len(_dm_cycle(store, thread, "giá?")) == 1


def test_handled_mark_saved_by_old_version_is_not_answered_twice(tmp_path):
    import hashlib

    store, thread = GrowthStorage(tmp_path / "g.sqlite"), [DmMessage(True, "chào bạn"), DmMessage(False, "giá?")]
    store.save_dm_thread("1", ACC, "khach", INBOX, preview="cũ", status="open",
                         handled_sig=hashlib.sha1("giá?".encode()).hexdigest()[:16])
    assert _dm_cycle(store, thread, "giá? mới") == []
    assert store.dm_thread("1", ACC)["handled_sig"].startswith("v2:")


# ── 2 + 3. Cắt theo giây của video gốc ─────────────────────────────────────────────────────────────────

FPS, SOURCE_SEC, CUT = 5, 50, 25
TRIM = 0.15  # audio_head_trim_sec mặc định


def _ffmpeg(*args):
    subprocess.run([ffmpeg_path.ffmpeg_bin(), "-v", "error", "-y", *map(str, args)], check=True)


def _luma(path) -> list[int]:
    raw = subprocess.run([ffmpeg_path.ffmpeg_bin(), "-v", "error", "-i", str(path), "-vf", "scale=1:1:flags=area",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    return list(raw)


@pytest.fixture(scope="module")
def clock(tmp_path_factory):
    """Clip 50 giây, độ sáng tăng 4 nấc mỗi giây → nhìn khung là biết nó thuộc giây nào của bản gốc."""
    path = tmp_path_factory.mktemp("clock") / "viral_1_src.mp4"
    _ffmpeg("-f", "lavfi", "-i", f"color=gray:s=240x426:r={FPS}:d={SOURCE_SEC},geq=lum='20+T*4':cb=128:cr=128",
            "-f", "lavfi", "-i", f"sine=d={SOURCE_SEC}", "-c:v", "libx264", "-preset", "ultrafast", "-crf", 10,
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", path)
    luma = _luma(path)
    assert luma[-1] > luma[0] + 150
    return path, luma


def _second_of(value, luma) -> float:
    return min(range(len(luma)), key=lambda i: abs(luma[i] - value)) / FPS


def _streams(path) -> dict[str, float]:
    out = subprocess.run([ffmpeg_path.ffprobe_bin(), "-v", "error", "-show_entries", "stream=codec_type,duration",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return {s["codec_type"]: float(s["duration"]) for s in json.loads(out)["streams"]}


@pytest.fixture
def cut(clock, tmp_path, monkeypatch):
    """Chạy ``ReupProcessor.process`` thật với tốc độ cho trước; các núm khác lấy điểm giữa để màu không đổi."""
    monkeypatch.setattr(ReupProcessor, "MIN_OUTPUT_BYTES", 1)
    real = subprocess.run  # bỏ hạn giờ: máy bận thì chạy lâu hơn, không được ra kết quả khác
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: real(cmd, **{**kw, "timeout": None}))

    def run(speed, *, preset="aggressive", **kw):
        knobs = ReupProcessor.PRESET_KNOBS[preset]
        monkeypatch.setattr(reup_processor.random, "uniform", lambda a, b: (
            speed if (a, b) == (float(knobs["speed_lo"]), float(knobs["speed_hi"])) else (a + b) / 2))
        out = tmp_path / f"out{time.time_ns()}.mp4"
        return ReupProcessor.process(str(clock[0]), platform="web", preset=preset, force=True, output_path=str(out),
                                     output_dir=str(tmp_path), **kw), out
    return run


@pytest.mark.parametrize("speed", [0.95, 1.0, 1.05])
def test_split_parts_cover_the_source_without_gap_or_overlap(cut, clock, speed):
    spans = []
    for start in (0, CUT):
        result, out = cut(speed, clip_start=start, clip_length=CUT)
        assert result.success and result.metrics["mode"] == "anti_dupe", result.error
        luma = _luma(out)
        spans.append((_second_of(luma[0], clock[1]), _second_of(luma[-1], clock[1])))
        taken = min(CUT, SOURCE_SEC - start - TRIM)
        streams = _streams(out)
        assert streams["video"] == pytest.approx(taken / speed, abs=0.45)
        assert streams["audio"] == pytest.approx(taken / speed, abs=0.45)  # tiếng đi cùng hình

    (first, end), (begin, last) = spans
    assert first <= 0.7 and last >= SOURCE_SEC - 0.7
    assert end == pytest.approx(CUT, abs=0.7) and begin == pytest.approx(CUT, abs=0.7)


@pytest.mark.parametrize("speed", [0.95, 1.05])
def test_shared_cap_still_limits_the_output_length(cut, monkeypatch, speed):
    monkeypatch.setattr(ReupProcessor, "_configured_max_duration", classmethod(lambda cls: 10.0))
    result, out = cut(speed)
    assert result.success, result.error
    assert _streams(out)["video"] == pytest.approx(10.0, abs=0.45)


def test_cap_just_under_source_length_is_not_rejected(cut, monkeypatch):
    """Video 50 giây, giới hạn 49,9: bỏ 0,15 giây đầu là «đủ ngắn», nhưng chậm lại thì vượt giới hạn hơn 1 giây."""
    monkeypatch.setattr(ReupProcessor, "_configured_max_duration", classmethod(lambda cls: 49.9))
    result, out = cut(0.95)
    assert result.success and result.metrics["mode"] == "anti_dupe", result.error
    assert _streams(out)["video"] == pytest.approx(49.9, abs=0.45)


@pytest.mark.parametrize("speed", [0.95, 1.05])
def test_intro_and_outro_are_added_after_the_cut(cut, tmp_path, speed):
    clips, length = [], 4
    for name in ("intro", "outro"):
        clips.append(tmp_path / name / "clip.mp4")  # thư mục riêng: bước ghép bốc ngẫu nhiên một clip cùng thư mục
        clips[-1].parent.mkdir()
        _ffmpeg("-f", "lavfi", "-i", "color=red:s=240x426:r=25:d=2", "-c:v", "libx264", "-preset", "ultrafast",
                "-pix_fmt", "yuv420p", clips[-1])
    result, out = cut(speed, clip_start=CUT, clip_length=length, intro_path=str(clips[0]), outro_path=str(clips[1]))
    assert result.success and result.metrics["intro_applied"] and result.metrics["outro_applied"], result.metrics
    body = length / speed
    assert _streams(out)["video"] == pytest.approx(body + 4 - 2 * 0.28, abs=0.45)


def _part(factory, folder, tries=0):
    folder.mkdir(parents=True, exist_ok=True)
    with factory() as session:
        mat = ViralMaterial(platform="facebook", url="https://www.facebook.com/reel/1#phan2", status=ViralStatus.NEW,
                            views=0, parent_material_id=999, part_index=2, part_total=2, process_tries=tries)
        session.add(mat)
        session.commit()
        source = folder / f"viral_{mat.id}_src.mp4"
        source.write_bytes(b"goc")
        return mat.id, source


@pytest.mark.parametrize("error, tries, kept", [
    ("Quality gate failed: Output duration exceeds cap", 0, True),
    ("Quality gate failed: Output duration exceeds cap", VIRAL_PROCESS_MAX_TRIES - 1, False),  # hết lượt
    ("Cannot read video dimensions", 0, False),  # file hỏng thật
])
def test_part_keeps_its_source_while_it_can_be_retried(session_factory, fake_pipeline, monkeypatch, error, tries, kept):  # noqa: F811
    monkeypatch.setattr(ReupProcessor, "process", staticmethod(lambda **k: ReupResult(success=False, error=error)))
    mid, source = _part(session_factory, config.REUP_DIR / "facebook", tries)
    with session_factory() as session:
        ViralService.process_material(session, mid)
        assert session.get(ViralMaterial, mid).status == ViralStatus.FAILED
    assert source.exists() is kept


# ── 6. Tắt nguồn ───────────────────────────────────────────────────────────────────────────────────────


def test_source_off_stops_failed_videos_that_would_be_retried(db, buffer):  # noqa: F811
    sid = _stop_source(db)
    retry = _video(db, sid, 1, ViralStatus.FAILED, process_tries=1, last_error="yt-dlp timed out")
    done = _video(db, sid, 2, ViralStatus.FAILED, process_tries=VIRAL_PROCESS_MAX_TRIES, last_error="hỏng hẳn")
    dropped = _video(db, sid, 3, ViralStatus.FAILED, process_tries=1, last_error="Dừng: chủ bot bỏ hẳn. Trạng thái trước: READY")

    assert source_stop.stop_videos(db, sid).videos == 1
    db.expire_all()
    mat = db.get(ViralMaterial, retry)
    assert mat.process_tries == VIRAL_PROCESS_MAX_TRIES and mat.last_error.startswith(source_stop.STOP_NOTE)
    assert db.get(ViralMaterial, done).last_error == "hỏng hẳn"
    assert db.get(ViralMaterial, dropped).last_error.startswith("Dừng: chủ bot bỏ hẳn")

    assert source_stop.resume_videos(db, sid) == 1
    db.expire_all()
    mat = db.get(ViralMaterial, retry)
    assert (mat.status, mat.process_tries, mat.last_error) == (ViralStatus.FAILED, 1, "yt-dlp timed out")
    assert (_status(db, dropped), db.get(ViralMaterial, dropped).process_tries) == (ViralStatus.FAILED, 1)


@pytest.mark.parametrize("fail", ["failed", "stale", "shutdown"])
def test_source_off_while_processing_then_failure_is_not_retried(db, buffer, monkeypatch, fail):  # noqa: F811
    shutdown.reset()
    sid = _stop_source(db)
    mid = _video(db, sid, 1, ViralStatus.PROCESSING, process_tries=1)
    source_stop.stop_videos(db, sid)
    if fail != "stale":
        mat = db.get(ViralMaterial, mid)
        mat._prior_status = ViralStatus.NEW
        monkeypatch.setattr(shutdown, "requested", lambda: fail == "shutdown")
        processor._mark_material_failed(db, mat, "yt-dlp timed out")
    else:
        db.query(ViralMaterial).filter_by(id=mid).update({"updated_at": 1})
        db.commit()
        assert processor._recover_stale_processing(db) == 1
    assert _status(db, mid) == ViralStatus.FAILED
    mat = db.get(ViralMaterial, mid)
    assert mat.process_tries == VIRAL_PROCESS_MAX_TRIES and mat.last_error.startswith(source_stop.STOP_NOTE)


# ── 7. Video cha không trùng với phần con của nó ───────────────────────────────────────────────────────


def test_parent_is_not_a_duplicate_of_its_own_part(db):  # noqa: F811
    parent = _video(db, None, 1, ViralStatus.PROCESSING, content_hash="abc")
    _video(db, None, 2, ViralStatus.POSTED, content_hash="abc", parent_material_id=parent, phash='{"1.0s": "ffff"}')
    args = dict(content_hash="abc", phash_map={"1.0s": "ffff"}, exclude_id=parent, max_distance=5)
    assert find_duplicate(db, **args) is None
    other = _video(db, None, 3, ViralStatus.POSTED, content_hash="abc")
    assert find_duplicate(db, **args)[0] == other  # bản trùng thật vẫn bị chặn


# ── 8. Tải lại không lấy nhầm bản đã cắt ───────────────────────────────────────────────────────────────


def test_redownload_never_uses_the_cut_file_as_source(session_factory, fake_pipeline, monkeypatch):  # noqa: F811
    folder = config.REUP_DIR / "facebook"
    folder.mkdir(parents=True)
    with session_factory() as session:
        mat = ViralMaterial(platform="facebook", url="https://www.facebook.com/reel/1", status=ViralStatus.REUP, views=0,
                            clip_start_sec=100)
        session.add(mat)
        session.commit()
        mid = mat.id
    for name in (f"viral_{mid}_src_reup.mp4", f"viral_{mid}_src.mp4.part"):
        (folder / name).write_bytes(b"cu")
    real, seen = os.listdir, []
    # Thứ tự listdir tuỳ hệ thống file: ép bản đã cắt đứng đầu.
    monkeypatch.setattr(processor.os, "listdir", lambda p: sorted(real(p), key=lambda f: "_reup" not in f))
    monkeypatch.setattr(ReupProcessor, "process", staticmethod(
        lambda input_path, **k: seen.append(os.path.basename(input_path)) or ReupResult(success=False, error="dừng")))
    with session_factory() as session:
        ViralService.process_material(session, mid)
    assert seen == [f"viral_{mid}_src.mp4"]


def test_non_video_download_is_still_seen(tmp_path):
    (tmp_path / "viral_7_a.mp3").write_bytes(b"x")
    assert processor._downloaded_file(str(tmp_path), 7).endswith(".mp3")  # bước sau nhận ra ảnh trượt / nhạc
    (tmp_path / "viral_7_a.mp4").write_bytes(b"x")
    assert processor._downloaded_file(str(tmp_path), 7).endswith(".mp4")
    assert processor._downloaded_file(str(tmp_path), 8) is None


# ── 9. ffprobe quá giờ là máy bận, không phải file hỏng ────────────────────────────────────────────────


def test_slow_ffprobe_is_retried_but_unreadable_file_is_not(tmp_path, monkeypatch):
    source = tmp_path / "viral_1_a.mp4"
    source.write_bytes(b"khong phai video")
    monkeypatch.setattr(video.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "Invalid data"))
    broken = ReupProcessor.process(str(source), force=True)
    assert not processor._is_retryable_error(f"Reup anti-dupe failed: {broken.error}")

    def slow(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))

    monkeypatch.setattr(video.subprocess, "run", slow)
    busy = ReupProcessor.process(str(source), force=True)
    assert not busy.success and processor._is_retryable_error(f"Reup anti-dupe failed: {busy.error}")
    with pytest.raises(video.VideoMediaError):
        video.probe_video(source)


# ── 10. Ngày tính theo giờ Việt Nam ────────────────────────────────────────────────────────────────────


@pytest.fixture
def utc_server(monkeypatch):
    monkeypatch.setenv("TZ", "UTC")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_scan_quota_day_starts_at_vietnam_midnight(session_factory, utc_server, monkeypatch):  # noqa: F811
    zone = ZoneInfo("Asia/Ho_Chi_Minh")
    starts = []
    monkeypatch.setattr(scan, "TikTokScraper", lambda *a, **k: type("S", (), {"scrape_channel": lambda self, *a, **k: [
        {"url": "https://www.tiktok.com/@a/video/1", "view_count": 5}]})())
    monkeypatch.setattr(scan, "_diversify_config", lambda _db: {
        "enabled": True, "max_per_handle": 3, "quota_scope": "global", "mega_threshold": 0, "mega_action": "flag"})
    monkeypatch.setattr(scan, "get_default_min_views", lambda _db: 0)
    monkeypatch.setattr(scan, "get_default_max_videos_per_channel", lambda _db: 5)
    monkeypatch.setattr(scan, "_count_handle_today", lambda _db, h, p, s, day_start: starts.append(day_start) or 0)
    with session_factory() as session:
        _tiktok_account(session)
        scan.run_tiktok_competitor_scan(session)
    now = datetime.now(zone)
    assert starts and datetime.fromtimestamp(starts[0], zone) == now.replace(hour=0, minute=0, second=0, microsecond=0)


def _tiktok_account(session):
    acc = Account(name="a", platform="facebook", is_active=True, competitor_urls="https://www.tiktok.com/@a")
    session.add(acc)
    session.commit()


def test_scan_skips_video_pasted_without_www(session_factory, monkeypatch):  # noqa: F811
    monkeypatch.setattr(scan, "TikTokScraper", lambda *a, **k: type("S", (), {"scrape_channel": lambda self, *a, **k: [
        {"url": "https://www.tiktok.com/@a/video/1", "view_count": 5},
        {"url": "https://www.tiktok.com/@a/video/2", "view_count": 5}]})())
    monkeypatch.setattr(scan, "_diversify_config", lambda _db: {
        "enabled": False, "max_per_handle": 0, "quota_scope": "page", "mega_threshold": 0, "mega_action": "flag"})
    monkeypatch.setattr(scan, "get_default_min_views", lambda _db: 0)
    monkeypatch.setattr(scan, "get_default_max_videos_per_channel", lambda _db: 5)
    with session_factory() as session:
        _tiktok_account(session)
        session.add(ViralMaterial(platform="tiktok", url="https://tiktok.com/@a/video/1", status=ViralStatus.POSTED))
        session.commit()
        assert scan.run_tiktok_competitor_scan(session)[0] == 1
        assert sorted(u for (u,) in session.query(ViralMaterial.url)) == [
            "https://tiktok.com/@a/video/1", "https://www.tiktok.com/@a/video/2"]


# ── 11. Link Facebook không phải tên trang ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("url, handle", [
    ("https://www.facebook.com/people/Ten-Shop/61550000000001", "fb_user_61550000000001"),
    ("https://www.facebook.com/people/Shop-Khac/61550000000002/?mibextid=x", "fb_user_61550000000002"),
    ("https://www.facebook.com/pages/Name/123456", "fb_user_123456"),
    ("https://www.facebook.com/pages/category/Shop/Ten-Shop-123456/", "fb_user_123456"),
    ("https://www.facebook.com/songnhe", "songnhe"),
])
def test_facebook_page_link_keeps_its_id(url, handle):
    found, error = _classify(url)
    assert not error and found[2] == handle
    assert found[1] == ("https://www.facebook.com/songnhe/reels" if handle == "songnhe" else
                        f"https://www.facebook.com/profile.php?id={handle.removeprefix('fb_user_')}&sk=reels_tab")


@pytest.mark.parametrize("url, video_link", [
    ("https://www.facebook.com/permalink.php?story_fbid=1&id=2", True),
    ("https://www.facebook.com/photo.php?fbid=9", True),
    ("https://www.facebook.com/people/", False),
    ("https://www.facebook.com/pages/create", False),
])
def test_facebook_non_page_link_is_refused(url, video_link):
    found, error = _classify(url)
    assert found is None and (error == MSG_VIDEO_LINK) is video_link


# ── 12. Video đang cắt không bị tiến trình khác giành ──────────────────────────────────────────────────


def test_long_encode_is_not_reclaimed_while_its_temp_file_grows(db, tmp_path, monkeypatch):  # noqa: F811
    shutdown.reset()
    monkeypatch.setattr(config, "REUP_DIR", tmp_path / "reup")
    folder = tmp_path / "reup" / "tiktok"
    folder.mkdir(parents=True)
    mid = _video(db, None, 1, ViralStatus.PROCESSING, process_tries=1)
    db.query(ViralMaterial).filter_by(id=mid).update({"updated_at": int(time.time()) - processor.STALE_PROCESSING_SEC - 60})
    db.commit()
    temp = folder / f"viral_{mid}_a_reup.tmp.mp4"
    temp.write_bytes(b"dang ghi")

    assert processor._recover_stale_processing(db) == 0
    assert _status(db, mid) == ViralStatus.PROCESSING

    dead = time.time() - processor.ENCODE_ALIVE_SEC - 5
    os.utime(temp, (dead, dead))  # tiến trình cắt đã chết: file tạm nằm im
    assert processor._recover_stale_processing(db) == 1
    assert _status(db, mid) == ViralStatus.FAILED


# ── video_protector ────────────────────────────────────────────────────────────────────────────────────


def test_phash_commands_have_timeouts_and_private_temp_names(tmp_path, monkeypatch):
    source = tmp_path / "a.mp4"
    source.write_bytes(b"x")
    monkeypatch.setattr(video_protector, "CONTENT_DIR", tmp_path)
    calls = []

    def run(cmd, **kw):
        calls.append((cmd, kw.get("timeout")))
        if "-show_entries" in cmd:
            return subprocess.CompletedProcess(cmd, 0, stdout="10.0", stderr="")
        raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))

    monkeypatch.setattr(video_protector.subprocess, "run", run)
    monkeypatch.setattr(video_protector.time, "time", lambda: 1000.0)
    assert video_protector.VideoProtector.extract_phash(str(source)) == {}
    assert video_protector.VideoProtector.extract_phash(str(source)) == {}
    assert len(calls) == 4 and all(timeout for _, timeout in calls)  # treo ở khung đầu thì không thử bốn khung sau
    assert calls[1][0][-1] != calls[3][0][-1]


# ── Tách giọng theo khúc ở bản viral_intake (chép từ Studio, PLAN-118) ─────────────────────────────────


def test_viral_demucs_splits_long_audio_in_chunks(tmp_path, monkeypatch):
    pytest.importorskip("torch", reason="torch/demucs là phụ thuộc tuỳ chọn (ADR-060), CI không cài")
    import numpy as np

    from tests.test_studio_dub_long import SR, _fake_apply, _Model, _read, _write
    from toolsauto.features.viral_intake import demucs_separate as sep

    monkeypatch.setattr(sep, "get_model", lambda name: _Model())
    monkeypatch.setattr(sep, "apply_model", _fake_apply)
    monkeypatch.setattr(sep, "CHUNK_SEC", 0.5, raising=False)
    monkeypatch.setattr(sep, "OVERLAP_SEC", 0.1, raising=False)
    _Model.calls.clear()
    t = np.arange(int(1.7 * SR)) / SR
    audio = np.stack([0.4 * np.sin(2 * np.pi * 220 * t), 0.3 * np.sin(2 * np.pi * 330 * t)]).astype(np.float32)
    _write(tmp_path / "in.wav", audio)
    sep.separate(str(tmp_path / "in.wav"), str(tmp_path / "v.wav"), str(tmp_path / "b.wav"))
    vocals = _read(tmp_path / "v.wav")
    assert vocals.shape == audio.shape and np.abs(vocals - audio).max() < 2e-3
    assert max(_Model.calls) <= int(0.6 * SR) + 1

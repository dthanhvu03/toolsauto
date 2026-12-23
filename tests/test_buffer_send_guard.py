"""Bot không được gửi lặp lệnh Buffer từ chối (PLAN-229). Không gọi mạng."""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import toolsauto.features.buffer.queue_job as qj
from toolsauto.adapters.contracts import PublishResult
from toolsauto.constants import JobStatus, ViralStatus
from toolsauto.core.database.models import Base, Job, ViralMaterial
from toolsauto.features.buffer import send_guard
from toolsauto.features.buffer.when import ICT

HOUR = 3600
START = send_guard.GUARD_SINCE + 5 * 24 * HOUR + 2 * HOUR  # 09:00 VN
WIDTH = "Invalid post: Video width must be at least 360px for TikTok."
URL = "Invalid post: Video could not be read from its URL."
YT = "You have already scheduled the maximum number of posts YouTube allows in a day (2). Please consider another day."


class World:
    def __init__(self, db, monkeypatch):
        self.db, self.now, self.sent, self.messages = db, START, [], []
        self.reply = lambda job: None  # None = Buffer nhận bài
        world = self

        class Adapter:
            def publish(self, job):
                world.sent.append(job)
                error = world.reply(job)
                return PublishResult(ok=not error, error=error, external_post_id=None if error else f"post-{job.id}")

        monkeypatch.setattr(qj, "BufferAdapter", Adapter)
        for mod in (qj, send_guard):
            monkeypatch.setattr(mod, "now_ts", lambda: world.now)
        monkeypatch.setattr("toolsauto.core.notifier.service.NotifierService._broadcast", self.messages.append)

    def videos(self, count, channel="ch"):
        rows = [ViralMaterial(platform="tiktok", url=f"https://t/{channel}/{n}", status=ViralStatus.READY, ai_caption="chữ",
                              target_page=channel) for n in range(count)]
        self.db.add_all(rows)
        self.db.commit()
        return rows

    def sweep(self, hours=0.0, limit=1):
        """Chạy vòng quét 5 phút một lần trong ``hours`` giờ."""
        for _ in range(max(1, int(hours * 12))):
            before = {row[0] for row in self.db.query(Job.id)}
            qj.sweep_unscheduled_ready(self.db, limit=limit)
            for job in self.db.query(Job).filter(Job.id.notin_(before)):
                job.created_at = self.now
            self.db.commit()
            self.now += 300


@pytest.fixture
def world(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    from sqlalchemy import event

    session = sessionmaker(bind=engine)()
    w = World(session, monkeypatch)
    event.listen(Job, "before_insert", stamp := lambda _m, _c, job: setattr(job, "created_at", w.now))
    monkeypatch.setattr(qj, "_channels", lambda: [{"id": c, "name": c} for c in ("ch", "ch2")])
    monkeypatch.setattr(qj, "_channel_blocked_quietly", lambda _cid: None)
    monkeypatch.setattr(qj, "_quota_block", lambda *_a: None)
    monkeypatch.setattr(qj, "_reject_when", lambda _ts: None)
    monkeypatch.setattr(send_guard, "_key_channels", lambda _cid: ["ch", "ch2"])
    slots = iter(range(10_000))

    def slot(_name, _taken, skip_days=(), channel_id=None):
        from datetime import datetime

        for day in range(1, 60):
            ts = w.now + day * 24 * HOUR + next(slots)
            if datetime.fromtimestamp(ts, ICT).date() not in skip_days:
                return ts, None
        return None, "Không có ô giờ."

    monkeypatch.setattr("toolsauto.features.buffer.slots.next_free_slot", slot)
    yield w
    event.remove(Job, "before_insert", stamp)


def test_loi_la_lap_lai_ca_ngay_chi_vai_lenh(world):
    """Tái hiện 17/11, 27/11, 11/12: trước đây một ngày gửi 600-750 lệnh."""
    world.videos(100)
    world.reply = lambda _job: "Lỗi lạ chưa từng gặp"
    world.sweep(hours=24)
    assert 3 < len(world.sent) <= 10
    assert len({job.viral_material_id for job in world.sent}) == len(world.sent)
    assert len([m for m in world.messages if m.startswith("⏸")]) == 1


def test_trang_khac_van_chay_va_duoc_nhan_thi_het_nghi(world):
    world.videos(5)
    world.videos(1, "ch2")
    world.reply = lambda job: URL if job.target_page == "ch" else None
    world.sweep()
    world.sweep()
    assert [j.target_page for j in world.sent].count("ch") == 3
    assert [j.target_page for j in world.sent].count("ch2") == 1
    world.reply = lambda _job: None
    world.sweep(hours=1.5)
    assert send_guard.channel_block(world.db, "ch") is None
    assert world.db.query(Job).filter(Job.target_page == "ch", Job.status == JobStatus.DONE).count() >= 2


def test_video_hong_nghi_mot_ngay_ba_lan_thi_bo_va_bao(world):
    bad, good = world.videos(2)
    world.reply = lambda job: WIDTH if job.viral_material_id == bad.id else None
    world.sweep(hours=24 * 6)
    tries = [j for j in world.sent if j.viral_material_id == bad.id]
    assert len(tries) == 3
    assert min(b.created_at - a.created_at for a, b in zip(tries, tries[1:])) >= 24 * HOUR
    assert len([m for m in world.messages if f"Video #{bad.id}" in m]) == 1
    assert "chữ" in [m for m in world.messages if f"Video #{bad.id}" in m][0]  # có tiêu đề / lời đăng để nhận ra video
    assert qj._done_job(world.db, good.id, "ch")


def test_loi_tai_video_tu_may_minh_khong_bo_han_video(world):
    mat, = world.videos(1)
    world.reply = lambda _job: URL
    world.sweep(hours=24 * 4)
    world.reply = lambda _job: None
    world.sweep(hours=25)
    assert qj._done_job(world.db, mat.id, "ch")


def test_ngay_du_bai_khong_gui_lai_ngay_do_va_van_tim_duoc_ngay_trong(world):
    from datetime import datetime

    world.videos(30)
    free_from = START + 6 * 24 * HOUR
    world.reply = lambda job: YT if job.schedule_ts < free_from else None
    world.sweep(hours=23)
    refused = [datetime.fromtimestamp(j.schedule_ts, ICT).date() for j in world.sent if j.status == JobStatus.FAILED]
    assert refused and len(refused) == len(set(refused)) <= 7
    assert world.db.query(Job).filter(Job.status == JobStatus.DONE).count() >= 1


def test_tran_moi_key_moi_ngay_hen_tay_van_duoc(world):
    mat = world.videos(1)[0]
    for n in range(send_guard.DAILY_CAP):
        world.db.add(Job(platform="buffer", target_page="ch2", status=JobStatus.DONE, external_post_id=f"x{n}", schedule_ts=1))
    world.db.commit()
    ok, msg = qj.auto_schedule_ready(world.db, mat.id)
    assert not ok and "trần 30" in msg and world.sent == []
    ok, _msg = qj.schedule_reup(world.db, mat.id, "ch", world.now + 24 * HOUR)
    assert ok
    world.now += 16 * HOUR
    assert send_guard.cap_block(world.db, "ch") is None


@pytest.fixture
def tiktok(world, monkeypatch, tmp_path):
    """Kênh «ch» là TikTok; kích thước từng video lấy từ ``sizes`` (mặc định đạt chuẩn)."""
    sizes, probes = {}, []

    def path(material_id):
        file = tmp_path / f"{material_id}.mp4"
        if not file.exists():  # chạm lại là đổi mtime, bộ nhớ đệm phải đo lại
            file.touch()
        return str(file)

    def info(video):
        probes.append(video)
        width, fps = sizes.get(int(video.rsplit("/", 1)[1][:-4]), (720, 30.0))
        return {"width": width, "fps": fps}

    monkeypatch.setattr(send_guard.BufferClient, "infer_channel_service", lambda cid: "tiktok" if cid == "ch" else "facebook")
    monkeypatch.setattr(send_guard.ViralService, "find_reup_path", path)
    monkeypatch.setattr(send_guard.ReupProcessor, "_get_video_info", info)
    send_guard._probe.cache_clear()
    world.sizes, world.probes = sizes, probes
    return world


def test_video_duoi_chuan_tiktok_khong_gui_va_khong_chan_video_khac(tiktok):
    small, slow, good, edge = tiktok.videos(4)
    tiktok.sizes.update({small.id: (320, 30.0), slow.id: (720, 15.0), edge.id: (360, 23.976)})
    tiktok.sweep(hours=24)
    assert [job.viral_material_id for job in tiktok.sent] == [good.id, edge.id]
    assert len(tiktok.messages) == 2 and "320px" in tiktok.messages[0] and "15 hình/giây" in tiktok.messages[1]
    assert len(tiktok.probes) == 4, "mỗi file chỉ đo một lần"
    assert tiktok.db.query(Job).count() == 2


def test_hen_tay_cung_chan_facebook_thi_khong(tiktok):
    [mine], [other] = tiktok.videos(1), tiktok.videos(1, channel="ch2")
    tiktok.sizes.update({mine.id: (320, 30.0), other.id: (320, 30.0)})
    assert "320px" in qj.queue_reup(tiktok.db, mine.id, "ch")[1]
    assert qj.queue_reup(tiktok.db, other.id, "ch2")[0] and len(tiktok.sent) == 1


def test_khong_do_duoc_thi_de_buffer_quyet(tiktok):
    [video] = tiktok.videos(1)
    tiktok.sizes[video.id] = (0, 30.0)
    tiktok.sweep()
    assert len(tiktok.sent) == 1

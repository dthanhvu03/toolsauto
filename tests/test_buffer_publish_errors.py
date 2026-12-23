"""Lưu lý do Buffer báo lỗi lúc đăng và tạm ngừng trang hỏng liên tiếp. Không gọi mạng."""
from __future__ import annotations

import time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import toolsauto.features.buffer.queue_job as qj
from toolsauto.constants import JobStatus, ViralStatus
from toolsauto.core.database.models import Base, Job, ViralMaterial
from toolsauto.features.buffer.client import BufferClient
from toolsauto.features.buffer.sync_posted import apply_errors

NOW = int(time.time())
HOUR = 3600


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    monkeypatch.setattr(qj, "_channels", lambda: [{"id": "ch", "name": "Hoa <Lệ>"}, {"id": "ch2", "name": "Khác"}])
    monkeypatch.setattr(qj, "_channel_blocked_quietly", lambda _cid: None)
    return sessionmaker(bind=engine)()


def _post(db, n, hours, *, status=JobStatus.DONE, material=ViralStatus.READY, error=None, channel="ch"):
    mat = ViralMaterial(platform="tiktok", url=f"https://t/{channel}/{n}", status=material, ai_caption="chữ",
                        target_page=channel)
    db.add(mat)
    db.commit()
    db.add(Job(platform="buffer", viral_material_id=mat.id, external_post_id=f"{channel}-{n}", status=status,
               target_page=channel, schedule_ts=NOW + hours * HOUR, last_error=error))
    db.commit()
    return mat


def _fail(db, n, hours, **kw):
    return _post(db, n, hours, status=JobStatus.FAILED, error=f"{qj.PUBLISH_ERROR_PREFIX}: x", **kw)


def test_client_doc_ly_do_loi(monkeypatch):
    seen = {}

    def fake(self, query, **kw):
        seen["q"] = query
        return {"p0": {"status": "error", "error": {"message": "Reconnect page", "rawError": "OAuth 190"}},
                "p1": {"status": "error", "error": None}, "p2": {"status": "sent", "error": None}}

    monkeypatch.setattr(BufferClient, "execute", fake)
    out = BufferClient("k").post_statuses(["a", "b", "c"])
    assert out == {"a": "error: Reconnect page | OAuth 190", "b": "error", "c": "sent"}
    assert "error { message rawError }" in seen["q"]


def test_luu_ly_do_vao_job_va_tin_bao(db):
    mat = _post(db, 1, -1)
    errors = apply_errors(db, {mat.id: ["ch-1"]}, lambda _p: "error: Token: <hết hạn>\n | OAuth 190")
    job = db.query(Job).one()
    assert job.status == JobStatus.FAILED
    assert job.last_error == f"{qj.PUBLISH_ERROR_PREFIX}: Token: <hết hạn> | OAuth 190"
    assert "Hoa &lt;Lệ&gt;" in errors[0][1] and "Token: &lt;hết hạn&gt;" in errors[0][1]
    assert "tạm ngừng" not in errors[0][1]


def test_hong_lan_thu_ba_thi_bao_tam_ngung(db):
    _fail(db, 1, -3)
    _fail(db, 2, -2)
    assert not qj.channel_failing(db, "ch")
    mat = _post(db, 3, -1)
    assert "tạm ngừng" in apply_errors(db, {mat.id: ["ch-3"]}, lambda _p: "error")[0][1]
    assert qj.channel_failing(db, "ch") and not qj.channel_failing(db, "ch2")


def test_bai_chua_ro_ket_qua_khong_xoa_chuoi_loi_bai_da_len_thi_xoa(db):
    for n in range(3):
        _fail(db, n, -5 + n)
    mat = _post(db, 9, -1)  # quá giờ, Buffer chưa xác nhận
    assert qj.channel_failing(db, "ch")
    mat.status = ViralStatus.POSTED
    db.commit()
    assert not qj.channel_failing(db, "ch")


def test_trang_hong_khong_xep_them_het_bai_cho_thi_thu_mot_video_khac(db, monkeypatch):
    calls = []

    def fake_schedule(_db, material_id, channel_id, _ts):
        calls.append(material_id)
        return True, "đã hẹn"

    monkeypatch.setattr(qj, "schedule_reup", fake_schedule)
    for n in range(3):
        _fail(db, n, -5 + n)
    waiting = _post(db, 8, 4)
    fresh = ViralMaterial(platform="tiktok", url="https://t/new", status=ViralStatus.READY, ai_caption="chữ", target_page="ch")
    other = ViralMaterial(platform="tiktok", url="https://t/other", status=ViralStatus.READY, ai_caption="chữ", target_page="ch2")
    db.add_all([fresh, other])
    db.commit()
    assert qj.sweep_unscheduled_ready(db, limit=4) == 1
    assert calls == [other.id]  # trang kia vẫn xếp bình thường
    db.query(Job).filter(Job.viral_material_id == waiting.id).update(
        {"status": JobStatus.FAILED, "last_error": f"{qj.PUBLISH_ERROR_PREFIX}: x"})
    other.status = ViralStatus.POSTED
    db.commit()
    calls.clear()
    assert qj.sweep_unscheduled_ready(db, limit=1) == 1
    assert calls == [fresh.id]  # thử video chưa hỏng trước, không lặp lại video vừa hỏng


def test_loi_luc_gui_khong_tinh_la_trang_hong(db):
    for n in range(4):
        _post(db, n, -n, status=JobStatus.FAILED, error="Invalid post: Video could not be read from its URL.")
    assert not qj.channel_failing(db, "ch")


def test_hoi_ket_qua_duoc_dung_qua_muc_giu_dang_bai():
    from toolsauto.features.buffer import client as mod

    c = BufferClient("k-status-reserve")
    row = mod._guard_row("k-status-reserve")
    row.update(limit=2000, remaining=704)
    assert "704/2000" in c.reserve_block_reason()
    assert c.reserve_block_reason("status") is None
    assert not c.allows("background")
    row["remaining"] = 200
    assert "Giữ 10%" in c.reserve_block_reason("status")


def test_chi_hoi_bai_da_toi_gio_bai_moi_truoc_bai_cu_moi_ngay_mot_lan(db, monkeypatch):
    import toolsauto.features.buffer.sync_posted as mod

    monkeypatch.setattr(mod, "_STATUS_BATCH", 2)
    monkeypatch.setattr(mod, "_status_offset", 0)
    monkeypatch.setattr(mod, "_answered_at", {})
    for n, hours in ((1, -100), (2, -90), (3, 5), (4, -1)):
        _post(db, n, hours)
    ids = ["ch-1", "ch-2", "ch-3", "ch-4"]
    first = mod._posts_to_ask(db, ids, NOW)
    assert first[0] == "ch-4" and len(first) == 2 and "ch-3" not in first
    mod._answered_at.update({"ch-1": NOW, "ch-2": NOW})
    assert mod._posts_to_ask(db, ids, NOW + HOUR) == ["ch-4"]
    assert set(mod._posts_to_ask(db, ["ch-1", "ch-2"], NOW + 25 * HOUR)) == {"ch-1", "ch-2"}


def test_hoi_bu_nhieu_bai_gui_mot_tin_moi_loai(db, monkeypatch):
    import toolsauto.features.buffer.sync_posted as mod

    for n in range(1, 11):
        _post(db, n, -n)
    sent = {f"ch-{n}" for n in range(6, 11)}

    class Manager:
        def has_keys(self):
            return True

        def get_keys(self):
            return ["k-bulk"]

        def post_statuses(self, ids, db=None):
            return {pid: "sent" if pid in sent else "error: OAuth 190" for pid in ids}

        def delete_post(self, pid, db=None):
            pass

    messages = []
    monkeypatch.setattr(mod, "_answered_at", {})
    monkeypatch.setattr("toolsauto.features.buffer.manager.get_buffer_manager", lambda: Manager())
    monkeypatch.setattr("toolsauto.core.notifier.service.NotifierService._broadcast", messages.append)
    monkeypatch.setattr("toolsauto.features.viral_intake.service.ViralService.mark_posted", lambda _db, mid: (True, f"#{mid}"))
    assert len(mod.sync_sent_marks(db, now=NOW, force=True)) == 5
    assert len(messages) == 2
    assert "5 video đã đăng" in messages[0]
    assert "5 video đăng hỏng" in messages[1] and "Hoa &lt;Lệ&gt;" in messages[1] and "OAuth 190" in messages[1]


def test_client_nho_link_bai_da_gui(monkeypatch):
    import toolsauto.features.buffer.client as client_mod

    monkeypatch.setattr(client_mod, "_sent", {})
    seen = {}

    def fake(self, query, **kw):
        seen["q"] = query
        return {"p0": {"status": "sent", "externalLink": "https://fb.com/p/1", "sentAt": "2026-12-22T02:00:00Z"}}

    monkeypatch.setattr(BufferClient, "execute", fake)
    assert BufferClient("k").post_statuses(["a"]) == {"a": "sent"}
    assert "externalLink" in seen["q"] and "sentAt" in seen["q"]
    assert client_mod.sent_detail("a") == {"link": "https://fb.com/p/1", "sent_at": "2026-12-22T02:00:00Z"}

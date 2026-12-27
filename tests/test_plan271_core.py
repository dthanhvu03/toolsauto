"""PLAN-271 đợt rà soát lõi: xếp lịch Buffer, chạy thử, dọn đĩa, cài đặt, AI. Cơ sở dữ liệu tạm, không gọi mạng."""
from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import toolsauto.config as config
from toolsauto.adapters.contracts import PublishResult
from toolsauto.constants import JobStatus, ViralStatus
from toolsauto.core import settings as runtime_settings
from toolsauto.core.ai import native_fallback, pipeline as ai_pipeline
from toolsauto.core.database import core as db_core
from toolsauto.core.database.models import Base, Job, RuntimeSetting, RuntimeSettingAudit, ViralMaterial
from toolsauto.core.queue.job import JobService
from toolsauto.core.queue.worker import WorkerService
from toolsauto.features.buffer import adapter as buffer_adapter
from toolsauto.features.buffer import client as buffer_client
from toolsauto.features.buffer import manager as buffer_manager
from toolsauto.features.buffer import queue_job
from toolsauto.features.maintenance import storage_cleanup_service as cleanup
from toolsauto.features.telegram_bot.event_router import TelegramEventRouter

ROOT = Path(__file__).resolve().parents[1]
PAGE = "6ab38f18ea19ca0bdec2d72d"
OTHER = "6ab38f18ea19ca0bdec2d72e"


class _Publisher:
    def __init__(self, due="2099-01-01T03:00:00.000Z"):
        self.due, self.sent = due, []

    def publish(self, job):
        self.sent.append(job.viral_material_id)
        return PublishResult(ok=True, external_post_id=f"buf_{job.id}", details={"dueAt": self.due})


class _Telegram:
    def __init__(self):
        self.msgs = []

    def send_message(self, text, **_kw):
        self.msgs.append(text)

    def answer_callback_query(self, _callback_id, text="", **_kw):
        self.msgs.append(text)


@pytest.fixture
def db(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    # Nút Telegram và vòng dọn đĩa tự mở phiên riêng: cho dùng chung cơ sở dữ liệu của ca kiểm.
    monkeypatch.setattr(db_core, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(queue_job, "_channels", lambda: [{"id": PAGE, "name": "Trang A"}, {"id": OTHER, "name": "Trang B"}])
    monkeypatch.setattr(queue_job, "_quota_block", lambda _channel, _ts: None)
    monkeypatch.setattr(queue_job, "_channel_blocked_quietly", lambda _channel: None)
    monkeypatch.setattr(queue_job, "_post_status", lambda _pid: "scheduled")
    monkeypatch.setattr(queue_job, "_delete_post", lambda _pid: None)
    _clean_settings_state()
    yield session
    session.close()
    engine.dispose()
    for key in list(runtime_settings._pushed_keys):
        runtime_settings._restore_config_after_reset(key)
    _clean_settings_state()


def _clean_settings_state():
    runtime_settings._cache_ts, runtime_settings._cache_values = 0.0, {}
    runtime_settings._last_safe_mode = None


@pytest.fixture
def publisher(monkeypatch):
    pub = _Publisher()
    monkeypatch.setattr(queue_job, "BufferAdapter", lambda: pub)
    return pub


def _mat(db, status=ViralStatus.READY, url="https://t/1", page=PAGE, **kw):
    mat = ViralMaterial(platform="tiktok", url=url, ai_caption="Câu hay", target_page=page, status=status, **kw)
    db.add(mat)
    db.commit()
    return mat


def _jobs(db):
    db.expire_all()
    return db.query(Job).order_by(Job.id).all()


# ---------- 1. Bài đã hủy lịch không tự hẹn lại ----------

def test_huy_lich_thi_vong_tu_xep_khong_hen_lai_nhung_hen_tay_van_duoc(db, publisher):
    mat = _mat(db)
    assert queue_job.sweep_unscheduled_ready(db, limit=1) == 1
    ok, msg = queue_job.cancel_material_schedule(db, mat.id)
    assert ok and "không tự đăng" in msg

    assert queue_job.sweep_unscheduled_ready(db, limit=1) == 0
    assert queue_job.auto_schedule_ready(db, mat.id)[0] is False
    assert [j.status for j in _jobs(db)] == [JobStatus.CANCELLED]

    ok, _msg = queue_job.schedule_reup(db, mat.id, PAGE, int(time.time()) + 7200)
    assert ok and [j.status for j in _jobs(db)] == [JobStatus.CANCELLED, JobStatus.DONE]


def test_hen_tay_sau_khi_huy_ma_hong_thi_vong_tu_xep_chay_lai_binh_thuong(db, publisher):
    mat = _mat(db)
    queue_job.sweep_unscheduled_ready(db, limit=1)
    queue_job.cancel_material_schedule(db, mat.id)
    db.add(Job(platform="buffer", viral_material_id=mat.id, target_page=PAGE, status=JobStatus.FAILED, last_error="x", created_at=1))
    db.commit()
    assert queue_job.sweep_unscheduled_ready(db, limit=1) == 1


def test_huy_do_tat_nguon_thi_bat_lai_nguon_van_tu_xep(db, publisher):
    mat = _mat(db)
    queue_job.sweep_unscheduled_ready(db, limit=1)
    mat.status = ViralStatus.FAILED  # source_stop dừng video trước rồi mới gỡ lịch
    db.commit()
    queue_job.cancel_material_schedule(db, mat.id)
    mat.status = ViralStatus.READY
    db.commit()
    assert queue_job.sweep_unscheduled_ready(db, limit=1) == 1


# ---------- 2. Chạy thử ----------

def test_nut_chay_thu_va_cai_dat_cung_mot_cong_tac_doc_luc_gui(db):
    job = SimpleNamespace(id=1, job_type="POST", target_page=PAGE, caption="x")
    sent = buffer_adapter.BufferAdapter(client=SimpleNamespace(create_post=lambda **_kw: {"id": "that"}))
    assert runtime_settings.safe_mode_on() is False
    assert sent.publish(job).external_post_id == "that"
    assert sent.publish_story(job).external_post_id == "that"

    assert WorkerService.toggle_safe_mode(db) is True
    assert sent.publish(job).details == {"safe_mode": True}
    assert sent.publish_story(job).details["safe_mode"] is True

    assert WorkerService.toggle_safe_mode(db) is False
    assert sent.publish(job).external_post_id == "that"
    runtime_settings.upsert_setting(db, "SAFE_MODE", "true")
    assert sent.publish(job).details == {"safe_mode": True}


def test_chay_thu_tat_o_tien_trinh_khac_thi_doc_thay_ngay(db):
    """Web ghi, bảo trì đọc: không có bộ nhớ tạm nào chen giữa."""
    runtime_settings.upsert_setting(db, "SAFE_MODE", "false")
    assert runtime_settings.safe_mode_on() is False
    db.query(RuntimeSetting).filter(RuntimeSetting.key == "SAFE_MODE").update({"value": "True"})
    db.commit()
    assert runtime_settings.safe_mode_on() is True


def test_db_loi_thi_giu_trang_thai_chay_thu_gan_nhat(db, monkeypatch):
    def broken():
        raise RuntimeError("mất DB")

    good = db_core.SessionLocal
    monkeypatch.setattr(db_core, "SessionLocal", broken)
    assert runtime_settings.safe_mode_on() is False  # chưa từng đọc được: theo .env
    monkeypatch.setattr(db_core, "SessionLocal", good)
    WorkerService.toggle_safe_mode(db)
    assert runtime_settings.safe_mode_on() is True
    config.SAFE_MODE = False  # không dùng monkeypatch: nó trả lại True sau khi fixture đã dọn
    monkeypatch.setattr(db_core, "SessionLocal", broken)
    assert runtime_settings.safe_mode_on() is True


@pytest.mark.parametrize("manual", [queue_job.queue_reup, lambda s, m, c: queue_job.schedule_reup(s, m, c, int(time.time()) + 7200)])
def test_chay_thu_khong_de_lai_bai_gia_va_tat_di_thi_dang_that(db, monkeypatch, manual):
    mat = _mat(db)
    WorkerService.toggle_safe_mode(db)
    ok, msg = manual(db, mat.id, PAGE)
    assert not ok and "chạy thử" in msg
    assert queue_job.sweep_unscheduled_ready(db, limit=1) == 0
    assert _jobs(db) == [] and mat.status == ViralStatus.READY

    WorkerService.toggle_safe_mode(db)
    monkeypatch.setattr(queue_job, "BufferAdapter", _Publisher)
    assert queue_job.sweep_unscheduled_ready(db, limit=1) == 1


def test_api_bao_dang_bat_hay_tat(db):
    from toolsauto.platform.admin_api.mutations import admin_syspanel_worker
    from toolsauto.platform.admin_api.router import admin_syspanel

    assert admin_syspanel(db)["safe_mode"] is False
    assert admin_syspanel_worker("safe-mode", db)["safe_mode"] is True
    assert admin_syspanel(db)["safe_mode"] is True


# ---------- 3. Chỉ tự xếp video READY ----------

@pytest.mark.parametrize("status", [ViralStatus.POSTED, ViralStatus.FAILED])
def test_chay_lai_bai_loi_khong_gui_lai_video_da_dang_hay_da_dung(db, publisher, status):
    from toolsauto.platform.admin_api.mutations import admin_syspanel_retry_failed

    closed, ready = _mat(db, status=status), _mat(db, url="https://t/2")
    for mat in (closed, ready):
        db.add(Job(platform="buffer", viral_material_id=mat.id, target_page=PAGE, status=JobStatus.FAILED,
                   last_error="Buffer HTTP 429.", created_at=1))
    db.commit()
    assert admin_syspanel_retry_failed(db)["count"] == 1
    assert publisher.sent == [ready.id]


# ---------- 4. Hết thời gian khoá thì key hết «mù» ----------

def test_het_khoa_429_thi_hoi_ket_qua_duoc_ngay(monkeypatch):
    client = buffer_client.BufferClient("khoa-gia")
    row = buffer_client._guard_row("khoa-gia")
    row.update(limit=250, remaining=200)
    client.mark_rate_limited(7200)
    assert not client.allows("status")

    later = time.time() + 7201
    monkeypatch.setattr(buffer_client.time, "time", lambda: later)
    assert client.cooldown_remaining() == 0
    assert client.allows("status") and client.allows("background")


def test_cua_so_moi_thi_bo_so_con_lai_cu(monkeypatch):
    client = buffer_client.BufferClient("khoa-gia-2")
    client._note_budget(SimpleNamespace(headers={"RateLimit": '"250-in-1day";r=10;t=600'}, status_code=200), consumed=True)
    assert client.budget() == (250, 10) and not client.allows("status")
    later = time.time() + 601
    monkeypatch.setattr(buffer_client.time, "time", lambda: later)
    assert client.budget() == (250, None) and client.allows("status")


# ---------- 5. Cổng AI trả rỗng là lỗi ----------

def _pipe(monkeypatch):
    pipe = ai_pipeline.AICaptionPipeline()
    pipe.enabled, pipe.base_url, pipe.api_key = True, "http://a/v1", "k"
    pipe.fallback_enabled, pipe.fallback_base_url, pipe.fallback_model = True, "http://b/v1", "m2"
    monkeypatch.setattr(pipe, "_update_runtime_state", lambda *_a, **_k: None)
    return pipe


def _reply(text):
    body = {"model": "m", "choices": [{"message": {"content": text}}]}
    return SimpleNamespace(status_code=200, headers={}, text="", json=lambda: body)


def test_cong_chinh_rong_thi_thu_cong_du_phong(monkeypatch):
    pipe, urls = _pipe(monkeypatch), []

    def post(url, **_kw):
        urls.append(url)
        return _reply("" if url.startswith("http://a") else "xong")

    monkeypatch.setattr(ai_pipeline.requests, "post", post)
    text, meta = pipe.generate_text("x")
    assert text == "xong" and meta["ok"] and len(urls) == 2


def test_moi_cong_rong_thi_sang_gemini(monkeypatch):
    pipe = _pipe(monkeypatch)
    monkeypatch.setattr(ai_pipeline.requests, "post", lambda _url, **_kw: _reply(" \n"))
    monkeypatch.setattr(native_fallback, "call_native_gemini", lambda _p: ("gemini", {"ok": True}))
    text, meta = pipe.generate_text("x")
    assert text == "gemini" and meta["primary_fail_reason"] == "invalid_output"
    assert pipe.circuit_breaker.consecutive_failures == 1


def test_ban_async_cung_coi_rong_la_loi(monkeypatch):
    pipe = _pipe(monkeypatch)

    class Client:
        def __init__(self, **_kw): ...
        async def __aenter__(self): return self
        async def __aexit__(self, *_a): return False
        async def post(self, url, **_kw): return _reply("" if url.startswith("http://a") else "xong")

    monkeypatch.setattr(ai_pipeline.httpx, "AsyncClient", Client)
    assert asyncio.run(pipe.generate_text_async("x"))[0] == "xong"


# ---------- 6. Nút Telegram đổi bài trên Buffer thì DB khớp theo ----------

def _press(monkeypatch, action, post_id, **client):
    manager = SimpleNamespace(has_keys=lambda: True, get_client_for_post=lambda _pid: SimpleNamespace(**client))
    monkeypatch.setattr(buffer_manager, "get_buffer_manager", lambda: manager)
    router = TelegramEventRouter.__new__(TelegramEventRouter)
    router.client = _Telegram()
    router._handle_buffer_post("cb", action, post_id)
    return router.client.msgs


@pytest.mark.parametrize("action", ["bdyes", "bdrf"])
def test_xoa_hoac_nhap_thi_job_het_giu_cho_va_khong_tu_hen_lai(db, publisher, monkeypatch, action):
    _mat(db)
    queue_job.sweep_unscheduled_ready(db, limit=1)
    pid = _jobs(db)[0].external_post_id
    _press(monkeypatch, action, pid, delete_post=lambda _p: None, edit_post=lambda _p, **_k: {"id": pid})
    [job] = _jobs(db)
    assert job.status == JobStatus.CANCELLED and queue_job.taken_slots(db, PAGE) == []
    assert queue_job.sweep_unscheduled_ready(db, limit=1) == 0


def test_buffer_tu_choi_xoa_thi_job_giu_nguyen(db, publisher, monkeypatch):
    _mat(db)
    queue_job.sweep_unscheduled_ready(db, limit=1)

    def refuse(_pid):
        raise buffer_client.BufferError("không xoá được")

    msgs = _press(monkeypatch, "bdyes", _jobs(db)[0].external_post_id, delete_post=refuse)
    assert "không xoá được" in msgs[-1] and _jobs(db)[0].status == JobStatus.DONE


def test_doi_cho_dang_ngay_va_nhan_ban_ghi_dung_gio(db, publisher, monkeypatch):
    _mat(db)
    queue_job.sweep_unscheduled_ready(db, limit=1)
    pid = _jobs(db)[0].external_post_id
    due = "2099-03-04T05:06:07.000Z"
    want = int(datetime(2099, 3, 4, 5, 6, 7, tzinfo=timezone.utc).timestamp())

    _press(monkeypatch, "btop", pid, move_post=lambda _p, _where: {"id": pid, "dueAt": due})
    assert _jobs(db)[0].schedule_ts == want

    _press(monkeypatch, "bdup", pid, duplicate_post=lambda _p: {"id": "ban-hai", "dueAt": due})
    origin, copy = _jobs(db)
    assert (copy.external_post_id, copy.schedule_ts, copy.parent_job_id, copy.target_page) == ("ban-hai", want, origin.id, PAGE)
    assert len(queue_job.taken_slots(db, PAGE)) == 2

    origin.status, origin.last_error = JobStatus.FAILED, f"{queue_job.PUBLISH_ERROR_PREFIX}: x"
    db.commit()
    _press(monkeypatch, "bnow", pid, publish_now=lambda _p: {"id": pid})
    origin = _jobs(db)[0]
    assert origin.status == JobStatus.DONE and abs(origin.schedule_ts - time.time()) < 60
    assert queue_job.sweep_unscheduled_ready(db, limit=1) == 0


# ---------- 7. Bài «xếp vào hàng» giữ giờ đăng, video không bị dọn sớm ----------

def test_xep_vao_hang_luu_gio_buffer_bao(db, publisher):
    mat = _mat(db)
    ok, msg = queue_job.queue_reup(db, mat.id, PAGE)
    assert ok and "đăng lúc" in msg
    assert _jobs(db)[0].schedule_ts == int(datetime(2099, 1, 1, 3, tzinfo=timezone.utc).timestamp())


def test_don_dia_giu_video_con_bai_cho_dang(db, tmp_path):
    now = int(time.time())
    folder = tmp_path / "reup" / "tiktok" / "da-dang"
    folder.mkdir(parents=True)

    def case(name, **job):
        mat = _mat(db, status=ViralStatus.POSTED, url=name)
        fields = {"viral_material_id": mat.id, "schedule_ts": 0, "created_at": now, "external_post_id": name, **job}
        db.add(Job(platform="buffer", target_page=OTHER, status=JobStatus.DONE, **fields))
        db.commit()
        file = folder / f"viral_{mat.id}_reup.mp4"
        file.write_bytes(b"x")
        return file

    no_time = case("khong-gio")
    done = case("da-len", post_url="https://fb/1")
    old = case("qua-lau", created_at=now - 60 * 86400)
    copied = case("goc", schedule_ts=now - 10 * 86400, created_at=now - 10 * 86400)
    origin = db.query(Job).filter(Job.external_post_id == "goc").one()
    db.add(Job(platform="buffer", target_page=OTHER, status=JobStatus.DONE, parent_job_id=origin.id,
               external_post_id="ban-sao", schedule_ts=now + 3600))
    db.commit()

    service = cleanup.StorageCleanupService()
    service.media_root = tmp_path
    service.prune_media(retention_days=7)
    assert (no_time.exists(), done.exists(), old.exists(), copied.exists()) == (True, False, False, True)


# ---------- 8. Giữ đủ 14 bản sao lưu ----------

def test_sao_luu_giu_dung_so_ngay_da_cau_hinh(tmp_path):
    keep = int(re.search(r'args: "db backup --keep (\d+)"', (ROOT / "ecosystem.config.js").read_text(encoding="utf-8"))[1])
    default = int(re.search(r'typer\.Option\(\s*(\d+), "--keep"', (ROOT / "manage.py").read_text(encoding="utf-8"))[1])
    assert keep == default == cleanup.BACKUP_KEEP_DAYS

    storage = tmp_path / "storage"
    backups = storage / "db" / "backups"
    backups.mkdir(parents=True)
    for day in range(1, 21):
        (backups / f"toolsauto_db_202612{day:02d}_030000.sql.gz").write_bytes(b"x")
    cleanup.StorageCleanupService(storage_root=storage, logs_root=tmp_path / "logs").prune_logs_and_backups()
    left = sorted(p.name for p in backups.iterdir())
    assert len(left) == 14 and left[0] == "toolsauto_db_20261207_030000.sql.gz"


# ---------- 9. Đặt lại về mặc định ----------

def test_dat_lai_ve_mac_dinh_tra_dung_gia_tri_dau(db):
    wrong = []
    for key, spec in runtime_settings.SETTINGS.items():
        if spec.env_only or spec.type not in ("int", "float", "bool") or key == "publish.delay_min_sec":
            continue
        before = runtime_settings.get_effective(db, key)
        if spec.type == "bool":
            value = "false" if before else "true"
        else:
            value = str(next(v for v in (spec.max, spec.min, 7) if v is not None and v != before))
        runtime_settings.upsert_setting(db, key, value)
        runtime_settings.reset_setting(db, key)
        if runtime_settings.get_effective(db, key) != before:
            wrong.append(key)
    assert wrong == []


def test_ghi_de_bi_xoa_o_tien_trinh_khac_thi_vong_sau_ve_mac_dinh(db):
    before = config.FFMPEG_CRF
    runtime_settings.upsert_setting(db, "FFMPEG_CRF", str(before + 1))
    runtime_settings.apply_runtime_overrides_to_config(db)
    assert config.FFMPEG_CRF == before + 1
    db.query(RuntimeSetting).delete()  # tiến trình web vừa bấm «Đặt lại»
    db.query(RuntimeSettingAudit).delete()
    db.commit()
    runtime_settings._cache_ts, runtime_settings._cache_values = 0.0, {}
    runtime_settings.apply_runtime_overrides_to_config(db)
    assert config.FFMPEG_CRF == before


# ---------- 10. Lệnh khởi động lại chỉ có hiệu lực một lần ----------

def test_lenh_khoi_dong_lai_chi_thoat_mot_lan(db):
    from toolsauto.features.system_panel.workers import maintenance

    WorkerService.set_command(db, "RESTART_REQUESTED")
    assert maintenance._take_exit_command(db, WorkerService.get_or_create_state(db)) is True
    # tiến trình mới sau khi pm2 bật lại
    assert maintenance._take_exit_command(db, WorkerService.get_or_create_state(db)) is False


def test_vong_bao_tri_thoat_mot_lan_roi_xoa_lenh(db, monkeypatch):
    from toolsauto.features.system_panel.workers import maintenance

    monkeypatch.setattr(maintenance, "SessionLocal", db_core.SessionLocal)
    monkeypatch.setattr(maintenance, "register_signals", lambda: None)
    monkeypatch.setattr(maintenance, "register_feature_hooks", lambda: None)
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "")
    WorkerService.set_command(db, "RESTART_REQUESTED")
    maintenance.run_loop()
    db.expire_all()
    assert WorkerService.get_or_create_state(db).pending_command is None


# ---------- 11. Bài Buffer không về bản nháp ----------

def test_bai_buffer_khong_ve_ban_nhap(db):
    db.add(Job(id=5, platform="buffer", status=JobStatus.FAILED, last_error="x"))
    db.add(Job(id=6, platform="facebook", status=JobStatus.FAILED, last_error="x"))
    db.commit()
    with pytest.raises(ValueError, match="Buffer"):
        JobService.reset_to_draft(db, 5)
    JobService.reset_to_draft(db, 6)
    assert [j.status for j in _jobs(db)] == [JobStatus.FAILED, JobStatus.DRAFT]


# ---------- 12. Ngắt mạch AI: lượt thử bị huỷ giữa chừng ----------

def test_luot_thu_bi_huy_thi_ngat_mach_van_thu_lai(monkeypatch):
    clock = [1000.0]
    monkeypatch.setattr(ai_pipeline.time, "time", lambda: clock[0])
    breaker = ai_pipeline.CircuitBreaker()
    for _ in range(breaker.max_failures):
        breaker.record_failure()
    clock[0] += breaker.failure_ttl
    assert breaker.allow_request() is True  # lượt thử, bị huỷ nên không báo kết quả
    assert breaker.allow_request() is False
    clock[0] += 200
    assert breaker.allow_request() is True
    assert breaker.allow_request() is False

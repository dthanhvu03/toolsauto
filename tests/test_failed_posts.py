"""PLAN-265 đợt 11: tab «Đăng lỗi» chỉ báo đỏ bài còn cần chủ bot xem."""
import json
import time

from tests.test_admin_api_lists import _client
from toolsauto.core.database.models import Job, ViralMaterial
from toolsauto.features.buffer import queue_job


def test_only_unresolved_failures_need_the_owner(tmp_path, monkeypatch):
    now = int(time.time())
    requeue = tmp_path / "requeue.json"
    requeue.write_text(json.dumps({"set_at": now - 100, "ids": [2]}))
    monkeypatch.setattr(queue_job, "REQUEUE_FILE", requeue)
    monkeypatch.setattr(queue_job, "_channels", lambda: [{"id": "q", "name": "Kênh Q"}])
    engine, factory, c = _client(tmp_path)

    def job(i, video, status="FAILED", page="a", **kw):
        return Job(id=i, platform="buffer", status=status, viral_material_id=video, target_page=page, caption=str(i),
                   finished_at=now - 1000 + i, created_at=now - 5000, **kw)

    try:
        with factory() as db:
            for i, status in ((1, "READY"), (2, "READY"), (3, "FAILED"), (4, "POSTED"), (5, "READY"), (6, "READY"), (7, "READY")):
                db.add(ViralMaterial(id=i, url=f"https://t/{i}", status=status))
            db.commit()
            db.add_all([
                job(1, 1), job(2, 1, "DONE", schedule_ts=now + 3600),  # đã xếp lại
                job(3, 2),  # nằm trong hàng gửi lại
                job(4, 3), job(5, 4),  # video đã dừng / đã đăng tay
                job(6, 5), job(7, 5),  # lỗi hai lần: chỉ lần cuối cần xem
                job(8, 6), job(9, 6, "DONE", page="b", schedule_ts=now),  # kênh khác đăng được không tính
                job(10, 7), job(11, 7, "CANCELLED"),  # lượt sau bị huỷ thì vẫn cần xem
                job(12, None),
                job(13, 8, page="q"),  # video còn gắn kênh đang dùng: tool tự xếp lại
                job(14, 9, page="q"),  # đã gỡ khỏi kênh: tool không gửi nữa
                *(job(i, 10, page="q", last_error="Invalid post: bad video") for i in (15, 16, 17)),  # từ chối đủ 3 lần
            ])
            for i, page in ((8, "q"), (9, None), (10, "q")):
                db.add(ViralMaterial(id=i, url=f"https://t/{i}", status="READY", target_page=page, ai_caption="Lời đăng"))
            db.commit()

        def rows(status):
            return {j["id"]: j["after"] for j in c.get(f"/api/admin/jobs?platform=buffer&per_page=50&status={status}").json()["jobs"]}

        assert rows("attention") == {7: None, 8: None, 10: None, 12: None, 14: None, 17: None}
        every = rows("FAILED")
        assert list(every)[0] == 17  # lỗi mới nhất ở trên
        assert every[1] == {"state": "again", "job_id": 2, "status": "DONE", "at": now + 3600}
        assert {i: every[i]["state"] for i in (3, 4, 5, 6, 13)} == {3: "waiting", 4: "stopped", 5: "posted", 6: "failed_again", 13: "queued"}
        # Hai cách tính (lọc trong SQL và nhãn từng dòng) phải khớp nhau.
        assert {i for i, after in every.items() if after is None} == set(rows("attention"))
        d = c.get("/api/admin/overview").json()
        assert d["failed_open_24h"] == 6 and d["failed_jobs"]["count"] == 6
    finally:
        engine.dispose()

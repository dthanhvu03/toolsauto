"""PLAN-211 đợt 2 nhóm 6: hỗ trợ, tin giới thiệu, deal hời, nhắc mùa sale trên web. Không đụng tiền nên làm thẳng,
qua đúng hàm admin Telegram. SQLite tạm, không gọi mạng."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from toolsauto.features.bots_finance import data, router
from cashback import deals, engagement, sale_calendar, support
from tests import test_cashback_wallet as wallet_tests
from tests.test_cashback_wallet import ADMIN, USER


@pytest.fixture
def http(tmp_path, monkeypatch):
    bot = wallet_tests._bot(tmp_path)
    bot.admin_panel._connect().close()  # admin_change_audit, như lần đầu admin mở /admin
    monkeypatch.setenv("CASHBACK_DB_PATH", bot.repo.path)
    monkeypatch.setattr(data, "cashbot_admin_id", lambda: ADMIN)
    ticks = iter(range(10_000))  # mỗi lần gọi trôi 1 phút: tin nhắn khách có khoá theo giây
    start = datetime.now(timezone.utc)
    monkeypatch.setattr(router, "_now", lambda: start + timedelta(minutes=next(ticks)))
    app = FastAPI()
    app.include_router(router.router)
    return TestClient(app), bot


def _audit(bot) -> list[tuple[str, dict]]:
    with bot.repo.connect() as conn:
        return [(r[0], json.loads(r[1])) for r in conn.execute(
            "SELECT action, after_json FROM admin_change_audit ORDER BY id")]


def _to_customer(bot) -> list[str]:
    with bot.repo.connect() as conn:
        return [r[0] for r in conn.execute(
            "SELECT message_html FROM admin_notifications WHERE event_type = 'SUPPORT_CUSTOMER' AND chat_id = ? ORDER BY id",
            (USER,))]


def test_ticket_status_and_reply_reach_customer(http):
    client, bot = http
    with bot.repo.connect() as conn:
        ticket, _new = support.open_ticket(conn, USER, "missing", "Đơn hôm qua chưa thấy", datetime.now(timezone.utc), None)
    listed = client.get("/bots/api/support", params={"group": "new"}).json()
    assert listed["groups"][0]["count"] == 1 and listed["tickets"][0]["id"] == ticket.id
    found = client.get(f"/bots/api/support/{ticket.id}").json()
    assert found["status"] == "OPEN" and found["can_reply"] and "Khách chưa tạo link nào." in found["facts"][0]
    assert {t["status"] for t in found["targets"]} >= {"IN_REVIEW", "RESOLVED"}

    need = client.post(f"/bots/api/support/{ticket.id}/status", json={"status": "RESOLVED"})
    assert need.status_code == 422 and "lý do" in need.json()["detail"]
    client.post(f"/bots/api/support/{ticket.id}/status", json={"status": "IN_REVIEW"})
    replied = client.post(f"/bots/api/support/{ticket.id}/reply", json={"text": "Shop đang kiểm tra <ngay>"}).json()
    assert replied["status"] == "IN_REVIEW" and replied["history"][-1]["action"] == "trả lời khách"
    done = client.post(f"/bots/api/support/{ticket.id}/status", json={"status": "RESOLVED", "note": "Đã thấy đơn"}).json()
    assert done["status"] == "RESOLVED" and [t["status"] for t in done["targets"]] == ["CLOSED"]
    sent = _to_customer(bot)
    assert len(sent) == 2 and "&lt;ngay&gt;" in sent[0] and "Đã thấy đơn" in sent[1]
    bad = client.post(f"/bots/api/support/{ticket.id}/status", json={"status": "IN_REVIEW"})
    assert bad.status_code == 422


def test_switches_deal_items_and_audit(http):
    client, bot = http
    assert client.post("/bots/api/engage/switch/deals", json={"on": True}).json() == {"key": "deals", "on": True}
    assert client.get("/bots/api/engage").json()["switches"]["deals"] is True
    assert client.post("/bots/api/engage/switch/deals", json={"on": False}).json() == {"key": "deals", "on": False}
    assert deals.enabled(bot.repo) is False
    client.post("/bots/api/engage/switch/nudge", json={"on": False})
    assert engagement.nudge_enabled(bot.repo) is False
    assert client.post("/bots/api/engage/switch/nope", json={"on": True}).status_code == 404
    client.post("/bots/api/engage/deals/123", json={"on": False})
    assert 123 in deals.removed_items(bot.repo)
    client.post("/bots/api/engage/deals/123", json={"on": True})
    assert 123 not in deals.removed_items(bot.repo)
    log = _audit(bot)
    assert [a for a, _ in log] == ["deals", "deals", "sale_reminder", "deals", "deals"]
    assert all(after["via"] == "web" for _, after in log)


def test_sale_slot_approve_skip_undo_and_past_slot(http):
    client, bot = http
    now = datetime.now(timezone.utc)
    slot = sale_calendar.upcoming(now)[0]
    view = client.get("/bots/api/engage").json()["sale"]
    assert view["slots"][0]["id"] == slot.id and view["slots"][0]["text"]
    assert client.post(f"/bots/api/engage/sale/{slot.id}", json={"action": "approve"}).json()["status"] == "approved"
    assert engagement.status(bot.repo, slot) == "approved"
    assert client.post(f"/bots/api/engage/sale/{slot.id}", json={"action": "undo"}).json()["status"] == "pending"
    assert client.post(f"/bots/api/engage/sale/{slot.id}", json={"action": "skip"}).json()["status"] == "skipped"
    assert client.post(f"/bots/api/engage/sale/{slot.id}", json={"action": "delete"}).status_code == 422
    assert client.post("/bots/api/engage/sale/2020-01-01:eve", json={"action": "approve"}).status_code in (404, 409)
    engagement.save(bot.repo, slot.id, {"status": "sent"})
    late = client.post(f"/bots/api/engage/sale/{slot.id}", json={"action": "approve"})
    assert late.status_code == 409 and engagement.status(bot.repo, slot) == "sent"


def test_announcement_sends_once_per_customer(http):
    client, bot = http
    wallet_tests._link(bot)  # khách đã tạo link: thuộc nhóm nhận tin
    rows = {a["key"]: a for a in client.get("/bots/api/engage").json()["announcements"]}
    assert rows["deals-v1"]["waiting"] == 1 and rows["deals-v1"]["text"]
    assert client.post("/bots/api/engage/announce/deals-v1").json() == {"queued": 1, "total": 1}
    assert client.post("/bots/api/engage/announce/deals-v1").json() == {"queued": 0, "total": 1}
    assert client.post("/bots/api/engage/announce/nope").status_code == 404
    assert [a for a, _ in _audit(bot)] == ["announce", "announce"]

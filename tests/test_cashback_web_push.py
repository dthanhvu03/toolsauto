"""PLAN-237: thông báo đẩy cho khách Google trên ví web. Hàm gửi giả: không gọi máy chủ đẩy thật."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

from fastapi.testclient import TestClient
from pywebpush import WebPushException

from cashback_bot.db import enqueue_event
from cashback_bot.web_channel import WebConfig, WebStore, create_app
from cashback_bot.web_push import PushSender, PushStore, endpoint_ok, to_text
from tests.test_cashback_bot import NOW, FakeClient, payload, service
from tests.test_cashback_web_channel import BOT_TOKEN, H, SECRET, _google, _signed

FCM = "https://fcm.googleapis.com/fcm/send/abc123"
KEYS = {"p256dh": "B" + "x" * 86, "auth": "a" * 22}


def _app(tmp_path, push_on: bool = True):
    bot = service(tmp_path, FakeClient(payload()), customer_access_enabled=True)
    store = WebStore(bot.repo)
    store.migrate()
    push = PushStore(bot.repo)
    push.migrate()
    config = WebConfig(True, SECRET, "client.apps.googleusercontent.com", BOT_TOKEN, push_enabled=push_on,
                       push_public="PUBKEY", push_private="PRIVKEY")
    app = create_app(config, store, bot, bot.wallet, google_verify=_google, clock=lambda: NOW, push=push)
    return bot, push, TestClient(app)


def _google_session(client, sub: str = "3003") -> dict:
    res = client.post("/auth/google", json={"credential": sub}, headers=H)
    return {**H, "x-session": res.json()["session"]}


class FakeSend:
    def __init__(self, fail: dict | None = None):
        self.calls = []
        self.fail = fail or {}

    def __call__(self, subscription_info, data, **kw):
        self.calls.append((subscription_info["endpoint"], json.loads(data), kw))
        status = self.fail.get(subscription_info["endpoint"])
        if status:
            raise WebPushException("lỗi", response=SimpleNamespace(status_code=status))


def test_chi_may_chu_day_quen_biet():
    assert endpoint_ok(FCM)
    assert endpoint_ok("https://web.push.apple.com/QGx")
    assert endpoint_ok("https://updates.push.services.mozilla.com/wpush/v2/x")
    assert not endpoint_ok("http://fcm.googleapis.com/x"), "phải https"
    assert not endpoint_ok("https://127.0.0.1/x") and not endpoint_ok("https://evil.com/fcm.googleapis.com")
    assert not endpoint_ok("https://fcm.googleapis.com.evil.com/x")


def test_chu_thuong_tu_html():
    title, body = to_text("🎉 <b>Đơn đã ghi nhận</b>\n\nÁo &amp; quần\nHoàn <b>12.000đ</b>")
    assert title == "🎉 Đơn đã ghi nhận" and body == "Áo & quần · Hoàn 12.000đ"


def test_dang_ky_chi_khach_google_va_key_tren_me(tmp_path):
    _bot, push, client = _app(tmp_path)
    session = _google_session(client)
    assert client.get("/me", headers=session).json()["push_key"] == "PUBKEY"
    assert client.post("/push/subscribe", json={"endpoint": FCM, "keys": KEYS}, headers=session).json() == {"ok": True}
    assert client.post("/push/subscribe", json={"endpoint": "https://evil.com/x", "keys": KEYS}, headers=session).status_code == 400
    assert client.post("/push/subscribe", json={"endpoint": FCM, "keys": {"p256dh": "<b>", "auth": "x"}},
                       headers=session).status_code == 400
    assert [s.endpoint for s in push.active(-1)] == [FCM]
    fields = {"id": "77", "first_name": "T", "auth_date": str(int(datetime.now(timezone.utc).timestamp()))}
    tele = {**H, "x-session": client.post("/auth/telegram", json=_signed(fields), headers=H).json()["session"]}
    assert client.get("/me", headers=tele).json()["push_key"] == "", "khách Telegram đã có tin trong app"
    assert client.post("/push/subscribe", json={"endpoint": FCM + "2", "keys": KEYS}, headers=tele).status_code == 409
    client.post("/push/unsubscribe", json={"endpoint": FCM}, headers=session)
    assert push.active(-1) == []


def test_tat_co_thi_khong_dang_ky(tmp_path):
    _bot, _push, client = _app(tmp_path, push_on=False)
    session = _google_session(client)
    assert client.get("/me", headers=session).json()["push_key"] == ""
    assert client.post("/push/subscribe", json={"endpoint": FCM, "keys": KEYS}, headers=session).status_code == 503


def test_day_moi_tin_mot_lan_tin_van_cho_tren_trang_vi(tmp_path):
    bot, push, client = _app(tmp_path)
    session = _google_session(client)
    client.post("/push/subscribe", json={"endpoint": FCM, "keys": KEYS}, headers=session)
    client.post("/push/subscribe", json={"endpoint": FCM + "-cu", "keys": KEYS}, headers=session)
    with bot.repo.connect() as conn:
        enqueue_event(conn, event_key="w:1", event_type="ORDER", chat_id=-1, message_html="<b>Đơn đã ghi nhận</b>\nÁo polo",
                      audience="customer")
        enqueue_event(conn, event_key="z:1", event_type="ORDER", chat_id=-9, message_html="khách khác", audience="customer")
        enqueue_event(conn, event_key="a:1", event_type="X", chat_id=999, message_html="tin admin")
    send = FakeSend(fail={FCM + "-cu": 410})
    sender = PushSender(push, "PRIVKEY", "https://chondogiadung.id.vn", send=send)
    assert sender.run_once() == 1
    assert sorted(c[0] for c in send.calls) == [FCM, FCM + "-cu"], "chỉ khách Google có đăng ký"
    data = next(c[1] for c in send.calls if c[0] == FCM)
    assert data["title"] == "Đơn đã ghi nhận" and data["body"] == "Áo polo" and data["url"] == "/vi"
    assert send.calls[0][2]["vapid_claims"] == {"sub": "https://chondogiadung.id.vn"}
    assert [s.endpoint for s in push.active(-1)] == [FCM], "máy trả 410 thì tắt"
    assert sender.run_once() == 0 and len(send.calls) == 2, "mỗi tin đẩy một lần"
    notices = client.get("/me", headers=session).json()["notices"]
    assert len(notices) == 1, "trang Ví vẫn hiện tin"
    with bot.repo.connect() as conn:
        enqueue_event(conn, event_key="w:2", event_type="ORDER", chat_id=-1, message_html="tin mới", audience="customer")
    client.get("/me", headers=session)  # khách đã mở Ví, đọc rồi
    assert sender.run_once() == 0, "tin đã đọc trên web thì không đẩy nữa"


def test_than_hong_tra_400(tmp_path):
    _bot, _push, client = _app(tmp_path)
    session = _google_session(client)
    assert client.post("/push/subscribe", content=b"{hong", headers={**session, "content-type": "application/json"}).status_code == 400
    assert client.post("/push/subscribe", json=[1, 2], headers=session).status_code == 400
    assert client.post("/push/unsubscribe", json="x", headers=session).status_code == 400

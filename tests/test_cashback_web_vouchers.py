"""PLAN-240: khu «Mã mới» (bài kênh ZT báo mã) và báo mã qua thông báo đẩy. Hàm gửi giả, không gọi mạng."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from cashback_bot.db import enqueue_event
from cashback_bot.web_channel import WebConfig, WebStore, create_app
from cashback_bot.web_vouchers import DAY_KEY, LAST_KEY, TopicStore, VoucherPusher, feed, headline, to_lines
from tests.test_cashback_bot import NOW, FakeClient, payload, service
from tests.test_cashback_web_channel import BOT_TOKEN, H, SECRET, _google
from tests.test_cashback_web_push import FCM, KEYS, FakeSend

# 13h giờ VN: ngoài giờ yên lặng.
DAY = datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)
POST = ('🔥 SĂN MÃ SHOPEE LÚC 12H\n———\n\n🔴 Mã FB <a href="https://s.shopee.vn/6fj">🔗 Lưu mã</a>\n'
        '► Mã 25% tối đa 100k &amp; từ 0đ\n► Kênh <a href="https://evil.com/x">lạ</a>\n\n\n')


def _relay(conn, post_id: int, at: datetime, text: str = POST, users=(1, 2), url: str = "https://s.shopee.vn/btn"):
    markup = json.dumps({"inline_keyboard": [[{"text": "🎟 Lưu mã trên Shopee ↗", "url": url},
                                              {"text": "Lạ", "url": "https://evil.com"}]]})
    for user in users:
        enqueue_event(conn, event_key=f"relay:{post_id}:{user}", event_type="VOUCHER", chat_id=user, message_html=text,
                      audience="customer", category="voucher", reply_markup_json=markup, source_ref=f"relay:{post_id}",
                      now=at.strftime("%Y-%m-%dT%H:%M:%SZ"))


def test_doc_html_chi_giu_link_shopee():
    lines = to_lines(POST)
    assert lines[0] == [{"t": "🔥 SĂN MÃ SHOPEE LÚC 12H"}]
    assert [{"t": "🔴 Mã FB "}, {"t": "🔗 Lưu mã", "href": "https://s.shopee.vn/6fj"}] in lines
    assert [{"t": "► Mã 25% tối đa 100k & từ 0đ"}] in lines
    assert [{"t": "► Kênh "}, {"t": "lạ"}] in lines, "link không phải Shopee chỉ còn chữ"
    assert lines[-1] and [] in lines and lines.count([]) == 1, "dòng trống liền nhau gộp, bỏ dòng trống cuối"
    assert to_lines('<a href="javascript:alert(1)">x</a><script>y</script>') == [[{"t": "x"}, {"t": "y"}]]


def test_feed_moi_bai_mot_dong_24_gio(tmp_path):
    bot = service(tmp_path, FakeClient(payload()))
    with bot.repo.connect() as conn:
        _relay(conn, 1, DAY - timedelta(hours=30))
        _relay(conn, 2, DAY - timedelta(hours=2))
        _relay(conn, 3, DAY - timedelta(minutes=5), text="Mã 30% <b>thời trang</b>")
        items = feed(conn, DAY)
    assert [i["id"] for i in items] == ["3", "2"], "mới nhất trước, bỏ bài quá 24 giờ, không lặp theo khách"
    assert items[0]["lines"] == [[{"t": "Mã 30% thời trang"}]]
    assert items[0]["buttons"] == [{"text": "🎟 Lưu mã trên Shopee", "url": "https://s.shopee.vn/btn"}]
    assert headline(items[1]) == "🔥 SĂN MÃ SHOPEE LÚC 12H"


def _app(tmp_path, feed_on=True, push_on=True):
    bot = service(tmp_path, FakeClient(payload()), customer_access_enabled=True)
    store = WebStore(bot.repo)
    store.migrate()
    topics = TopicStore(bot.repo)
    topics.migrate()
    config = WebConfig(False, SECRET, "client.apps.googleusercontent.com", BOT_TOKEN, push_enabled=True,
                       push_public="PUBKEY", push_private="PRIVKEY", voucher_feed=feed_on, voucher_push=push_on)
    app = create_app(config, store, bot, bot.wallet, google_verify=_google, clock=lambda: DAY, topics=topics)
    return bot, topics, TestClient(app)


def test_api_vouchers_va_bat_bao_ma_khong_can_dang_nhap(tmp_path):
    bot, topics, client = _app(tmp_path)
    with bot.repo.connect() as conn:
        _relay(conn, 5, DAY - timedelta(minutes=30))
    assert client.get("/vouchers").status_code == 403
    body = client.get("/vouchers", headers=H).json()
    assert [i["id"] for i in body["items"]] == ["5"] and body["push_key"] == "PUBKEY", "ví web tắt vẫn xem được mã"
    assert client.post("/push/topic", json={"action": "status", "endpoint": FCM}, headers=H).json() == {"on": False}
    assert client.post("/push/topic", json={"action": "on", "endpoint": FCM, "keys": KEYS}, headers=H).json()["on"]
    assert client.post("/push/topic", json={"action": "status", "endpoint": FCM}, headers=H).json() == {"on": True}
    assert client.post("/push/topic", json={"action": "on", "endpoint": "https://evil.com/x", "keys": KEYS},
                       headers=H).status_code == 400
    assert client.post("/push/topic", json={"action": "on", "endpoint": FCM, "keys": {"p256dh": "<", "auth": "x"}},
                       headers=H).status_code == 400
    client.post("/push/topic", json={"action": "off", "endpoint": FCM}, headers=H)
    assert topics.active() == []


def test_co_tat(tmp_path):
    _bot, _topics, client = _app(tmp_path, feed_on=False)
    assert client.get("/vouchers", headers=H).status_code == 503
    assert client.post("/push/topic", json={"action": "status", "endpoint": FCM}, headers=H).status_code == 503
    _bot, _topics, client = _app(tmp_path / "b", push_on=False)
    assert client.get("/vouchers", headers=H).json()["push_key"] == ""


def _pusher(tmp_path):
    bot = service(tmp_path, FakeClient(payload()))
    topics = TopicStore(bot.repo)
    topics.migrate()
    topics.subscribe(FCM, KEYS["p256dh"], KEYS["auth"], DAY)
    topics.subscribe(FCM + "gone", KEYS["p256dh"], KEYS["auth"], DAY)
    send = FakeSend(fail={FCM + "gone": 410})
    return bot, topics, send, VoucherPusher(topics, "PRIV", "https://x", send=send)


def test_bao_ma_ngay_moi_bai_moi_gio(tmp_path):
    bot, topics, send, pusher = _pusher(tmp_path)
    assert pusher.run_once(DAY) == 0 and bot.repo.get_state(LAST_KEY), "lần đầu chỉ ghi mốc, không báo dồn bài cũ"
    with bot.repo.connect() as conn:
        _relay(conn, 7, DAY + timedelta(seconds=10))
        _relay(conn, 8, DAY + timedelta(seconds=20), text="Mã 28% bách hóa")
    assert pusher.run_once(DAY + timedelta(seconds=30)) == 2, "đẩy ngay, mỗi bài một tin (máy 410 bị bỏ sau bài đầu)"
    assert [(e, d["body"], d["tag"]) for e, d, _ in send.calls] == [
        (FCM, "🔥 SĂN MÃ SHOPEE LÚC 12H", "bao-ma-7"), (FCM + "gone", "🔥 SĂN MÃ SHOPEE LÚC 12H", "bao-ma-7"),
        (FCM, "Mã 28% bách hóa", "bao-ma-8")]
    assert send.calls[0][1]["url"] == "/ma-giam-gia#ma-moi" and send.calls[0][2]["vapid_private_key"] == "PRIV"
    assert pusher.run_once(DAY + timedelta(minutes=1)) == 0, "không báo lại bài đã báo"
    night = DAY + timedelta(hours=17)  # 0h giờ VN: mã 0h vẫn báo
    with bot.repo.connect() as conn:
        _relay(conn, 9, night)
    assert pusher.run_once(night + timedelta(seconds=15)) == 1
    with bot.repo.connect() as conn:
        _relay(conn, 10, night + timedelta(minutes=1))
    assert pusher.run_once(night + timedelta(hours=1)) == 0, "máy tắt lâu: bài quá 30 phút không đẩy"


def test_tran_an_toan_moi_ngay(tmp_path, monkeypatch):
    import cashback_bot.web_vouchers as wv
    monkeypatch.setattr(wv, "DAILY_MAX", 2)
    bot, _topics, send, pusher = _pusher(tmp_path)
    pusher.run_once(DAY)
    with bot.repo.connect() as conn:
        for n in range(4):
            _relay(conn, 40 + n, DAY + timedelta(seconds=n + 1))
    pusher.run_once(DAY + timedelta(seconds=10))
    assert {d["tag"] for _e, d, _ in send.calls} == {"bao-ma-42", "bao-ma-43"} and bot.repo.get_state(DAY_KEY).endswith(":2")

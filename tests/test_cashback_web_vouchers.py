"""PLAN-240: khu «Mã mới» (bài kênh ZT báo mã) và báo mã qua thông báo đẩy. Hàm gửi giả, không gọi mạng."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from cashback.db import enqueue_event
from cashback.sale_relay import record_post
from cashback.web_channel import WebConfig, WebStore, create_app
from cashback.web_vouchers import LAST_KEY, TopicStore, VoucherPusher, feed, push_text, to_lines
from tests.test_cashback_bot import FakeClient, payload, service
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
    assert push_text(items[1])[0] == "⏰ Săn mã Shopee lúc 12h"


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
    assert [(e, d["title"], d["tag"]) for e, d, _ in send.calls] == [
        (FCM, "⏰ Săn mã Shopee lúc 12h", "bao-ma-7"), (FCM + "gone", "⏰ Săn mã Shopee lúc 12h", "bao-ma-7"),
        (FCM, "🎟 Mã 28% bách hóa", "bao-ma-8")]
    assert send.calls[0][1]["url"] == "/ma-giam-gia#ma-moi" and send.calls[0][2]["vapid_private_key"] == "PRIV"
    assert pusher.run_once(DAY + timedelta(minutes=1)) == 0, "không báo lại bài đã báo"
    night = DAY + timedelta(hours=17)  # 0h giờ VN: mã 0h vẫn báo
    with bot.repo.connect() as conn:
        _relay(conn, 9, night)
    assert pusher.run_once(night + timedelta(seconds=15)) == 1
    with bot.repo.connect() as conn:
        _relay(conn, 10, night + timedelta(minutes=1))
    assert pusher.run_once(night + timedelta(hours=1)) == 0, "máy tắt lâu: bài quá 30 phút không đẩy"


def test_bao_ma_khong_gioi_han_so_lan(tmp_path):
    """Chủ bot 25/12/2026: có mã là báo, khách không thích thì tự tắt. Trước đó trần 40 tin hết ngay lúc 0h50, cả ngày im."""
    bot, _topics, send, pusher = _pusher(tmp_path)
    pusher.run_once(DAY)
    with bot.repo.connect() as conn:
        for n in range(45):
            _relay(conn, 40 + n, DAY + timedelta(seconds=n + 1))
    pusher.run_once(DAY + timedelta(minutes=1))
    assert [d["tag"] for e, d, _ in send.calls if e == FCM] == [f"bao-ma-{40 + n}" for n in range(45)], "đủ mọi bài, cũ trước"


def test_luu_anh_bai_ma_va_tra_cho_web(tmp_path, monkeypatch):
    import io
    from PIL import Image
    import cashback.voucher_photos as vp
    monkeypatch.setattr(vp, "PHOTO_DIR", tmp_path / "img")
    raw = io.BytesIO()
    Image.new("RGB", (1600, 900), (10, 120, 80)).save(raw, "JPEG")
    assert vp.save(77, raw.getvalue(), tmp_path / "img")
    with Image.open(vp.path_of(77, tmp_path / "img")) as img:
        assert img.format == "WEBP" and img.size == (720, 405)
    assert not vp.save(78, b"khong phai anh", tmp_path / "img")
    old = vp.path_of(1, tmp_path / "img")
    old.write_bytes(b"x")
    import os, time
    os.utime(old, (time.time() - 3 * 86400,) * 2)
    assert vp.cleanup(tmp_path / "img") == 1 and not old.exists()

    bot, _topics, client = _app(tmp_path / "apps" / "toolsauto")
    with bot.repo.connect() as conn:
        _relay(conn, 77, DAY - timedelta(minutes=3))
        _relay(conn, 79, DAY - timedelta(minutes=2))
        assert [i["photo"] for i in feed(conn, DAY, photos=tmp_path / "img")] == [False, True]
    import cashback.web_channel as wc
    monkeypatch.setattr(wc.voucher_photos, "PHOTO_DIR", tmp_path / "img")
    res = client.get("/voucher-photo/77", headers=H)
    assert res.status_code == 200 and res.headers["content-type"] == "image/webp"
    assert client.get("/voucher-photo/79", headers=H).status_code == 404
    assert client.get("/voucher-photo/77").status_code == 403
    assert client.get("/voucher-photo/..%2F..%2Fetc", headers=H).status_code in (404, 422)


def test_relay_giu_anh_bai_ma(monkeypatch):
    import cashback.sale_relay as sr
    kept = []
    monkeypatch.setattr(sr, "_download_safe_photo", lambda url: b"IMG")
    class Tele:
        _base, _timeout = "https://api.telegram.invalid/bot", 5
        def send_message(self, *a, **k):
            return {"ok": True}
    def post(*a, **k):
        raise OSError("không gửi ảnh")
    monkeypatch.setattr(sr.requests, "post", post)
    assert sr.send_to_channel(Tele(), -100, "Mã 30%", "https://cdn4.telesco.pe/x.jpg", [], kept.append)
    assert kept == [b"IMG"], "ảnh đã tải được giữ cho web kể cả khi gửi ảnh lỗi, rơi về tin chữ"
    kept.clear()
    assert sr.send_to_channel(Tele(), -100, "x" * 1200, "https://cdn4.telesco.pe/x.jpg", [], kept.append)
    assert kept == [b"IMG"], "bài dài vẫn giữ ảnh"


def test_cau_chu_thong_bao_neu_ma_va_dieu_kien():
    def say(text: str) -> tuple[str, str]:
        return push_text({"lines": to_lines(text)})

    tap = "Chạm để lưu mã, lượt dùng có hạn."
    assert say("nhanh tay mã 35% hàng thời trang có sẵn ví") == ("🎟 Mã 35% hàng thời trang có sẵn ví", tap)
    assert say("nhanh tay đang back mã 35% thời trang Shopee")[0] == "🎟 Mã 35% thời trang Shopee"
    assert say("Vifon có mã 42%")[0] == "🎟 Vifon có mã 42%", "mã riêng một shop: giữ tên shop, không thành mã chung"
    assert say("0H lên thêm mã 50% tối đa 500k Shopee vip")[0] == "⏰ 0h lên thêm mã 50% tối đa 500K Shopee VIP"
    link = '<a href="https://s.shopee.vn/a">🔗 Lưu mã</a>'
    assert say(f"🔥 Shopee tặng sẵn các mã 25% trong ví nè mn tranh thủ dùng nha\n\n► Mã 25% tối đa 2tr đơn từ 1tr {link}\n"
               f"► Mã 25% tối đa 250k từ 350k {link}") == (
        "🎟 Shopee tặng sẵn các mã 25% trong ví", "Mã 25% tối đa 2TR đơn từ 1TR · Mã 25% tối đa 250K từ 350K")
    assert say("Rẻ — Tinh Chất Dưỡng Da Đầu") == ("💸 Giá rẻ: Tinh Chất Dưỡng Da Đầu", "Chạm để xem món trên Shopee.")
    assert say("———\n🔥") == ("🎟 Có mã Shopee mới", "Chạm để xem và lưu mã.")
    title, body = say("mã " + "rất dài " * 40 + "\n" + "\n".join(["► Mã 20% tối đa 300k " + "x" * 60] * 5))
    assert len(title) <= 75 and len(body) <= 150


def test_web_co_du_bai_du_khach_khong_duoc_nhan(tmp_path):
    """25/12/2026: khách chỉ nhận 2 tin mỗi ngày, web vẫn phải có mọi bài. Bài có ở cả hai nguồn thì hiện một lần."""
    bot = service(tmp_path, FakeClient(payload()))
    now = datetime.now(timezone.utc)
    button = [[{"text": "🎟 Lưu mã trên Shopee ↗", "url": "https://s.shopee.vn/moi"}]]
    record_post(bot.repo, 5, "Mã 20% tối đa 50K https://s.shopee.vn/moi", button)
    record_post(bot.repo, 6, "Mã 30% tối đa 60K https://s.shopee.vn/moi", button)
    with bot.repo.connect() as conn:
        _relay(conn, 5, now - timedelta(minutes=1))
        _relay(conn, 4, now - timedelta(hours=1))
        items = feed(conn, now + timedelta(seconds=1))
    assert [i["id"] for i in items] == ["6", "5", "4"]
    assert items[0]["buttons"] == [{"text": "🎟 Lưu mã trên Shopee", "url": "https://s.shopee.vn/moi"}]

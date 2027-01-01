"""PLAN-235: kênh web cho ví hoàn tiền dùng chung lõi bot (đăng nhập, phiên, thao tác bot, thông báo)."""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from datetime import timedelta

from fastapi.testclient import TestClient

from cashback import admin_tiktok
from cashback.admin_notify import AdminNotifier
from cashback.db import enqueue_event
from cashback.product_data import ProductDataError
from cashback.web_channel import (
    GOOGLE, UPDATE_BASE, WebConfig, WebStore, clean_html, create_app, google_login, telegram_login,
)
from cashback.zalo_bot import ZaloChannel, ZaloStore
from tests.test_cashback_bot import NOW, FakeClient, payload, service
from tests.test_cashback_tiktok import FakeRioHub
from tests.test_cashback_zalo import FakeZalo, _update

BOT_TOKEN = "123:test-token"
SECRET = "s3cret"
H = {"x-web-secret": SECRET}


def _signed(fields: dict, token: str = BOT_TOKEN) -> dict:
    check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    digest = hmac.new(hashlib.sha256(token.encode()).digest(), check.encode(), hashlib.sha256).hexdigest()
    return {**fields, "hash": digest}


def _google(token: str, client_id: str) -> dict:
    if token == "bad":
        raise ValueError("chữ ký sai")
    return {"iss": "https://accounts.google.com", "sub": token, "aud": client_id, "name": f"Nguyễn  Văn\t{token}",
            "email": f"k{token}@gmail.com", "picture": "https://x/y.png"}


def _app(tmp_path, enabled: bool = True):
    bot = service(tmp_path, FakeClient(payload()), customer_access_enabled=True)
    store = WebStore(bot.repo)
    store.migrate()
    config = WebConfig(enabled, SECRET, "client.apps.googleusercontent.com", BOT_TOKEN)
    app = create_app(config, store, bot, bot.wallet, google_verify=_google, clock=lambda: NOW)
    return bot, store, TestClient(app)


def _login(client, sub: str = "1001") -> dict:
    res = client.post("/auth/google", json={"credential": sub}, headers=H)
    assert res.status_code == 200
    return {**H, "x-session": res.json()["session"]}


def test_nut_telegram_dung_chu_ky_moi_nhan():
    fields = {"id": 42, "first_name": "An", "auth_date": int(NOW.timestamp())}
    assert telegram_login(_signed(fields), BOT_TOKEN, now=NOW.timestamp() + 60) == 42
    assert telegram_login(_signed(fields, "khac:token"), BOT_TOKEN, now=NOW.timestamp()) is None
    assert telegram_login({**_signed(fields), "id": 43}, BOT_TOKEN, now=NOW.timestamp()) is None, "sửa ID thì sai chữ ký"
    assert telegram_login(_signed(fields), BOT_TOKEN, now=NOW.timestamp() + 2 * 86400) is None, "dữ liệu quá một ngày"


def test_google_chi_nhan_token_hop_le():
    assert google_login("1001", "cid", _google) == ("1001", "Nguyễn Văn 1001")
    assert google_login("bad", "cid", _google) is None
    assert google_login("1001", "", _google) is None, "chưa có Client ID thì không mở đăng nhập Google"
    assert google_login("x", "cid", lambda t, c: {"iss": "evil.com", "sub": "1"}) is None


def test_can_khoa_chung_va_co_bat(tmp_path):
    _bot, _store, client = _app(tmp_path)
    assert client.post("/auth/google", json={"credential": "1"}).status_code == 403
    assert client.post("/auth/google", json={"credential": "1"}, headers={"x-web-secret": "sai"}).status_code == 403
    _bot, _store, closed = _app(tmp_path / "b", enabled=False)
    assert closed.post("/auth/google", json={"credential": "1"}, headers=H).status_code == 503


def test_google_tao_id_am_rieng_va_vi(tmp_path):
    bot, store, client = _app(tmp_path)
    session = _login(client)
    again = _login(client)
    with bot.repo.connect() as conn:
        rows = conn.execute("SELECT internal_user_id, channel, external_id, display_name FROM channel_identities").fetchall()
        stored = [r[0] for r in conn.execute("SELECT token_sha FROM web_sessions")]
    assert [(r[0], r[1], r[2], r[3]) for r in rows] == [(-1, GOOGLE, "1001", "Nguyễn Văn 1001")], \
        "một khách một ID; chỉ lưu tên hiển thị (gọn khoảng trắng), không email / ảnh"
    assert session["x-session"] not in stored, "chỉ lưu bản băm token"
    me = client.get("/me", headers=session).json()
    assert me["channel"] == GOOGLE and me["wallet"]["withdrawable"] == 0 and me["entries"] == []
    assert client.get("/me", headers=again).status_code == 200
    client.post("/auth/logout", headers=session)
    assert client.get("/me", headers=session).status_code == 401
    assert client.get("/me", headers={**H, "x-session": "khong-co"}).status_code == 401


def test_dan_link_qua_web_di_qua_loi_bot(tmp_path):
    bot, _store, client = _app(tmp_path)
    session = _login(client)
    res = client.post("/bot", json={"text": "https://s.shopee.vn/abc123"}, headers=session).json()
    with bot.repo.connect() as conn:
        link = conn.execute("SELECT telegram_user_id, telegram_update_id FROM link_requests").fetchone()
    assert link["telegram_user_id"] == -1 and link["telegram_update_id"] <= -(UPDATE_BASE + 1)
    assert res["html"] and res["buttons"], "web vẽ lại thẻ bot: chữ + nút"
    assert all(b.get("url") or b["data"].startswith("u:") for row in res["buttons"] for b in row)
    wallet = client.post("/bot", json={"data": "u:p:wallet"}, headers=session)
    assert wallet.status_code == 200 and wallet.json()["html"]
    assert client.post("/bot", json={"data": "a:menu"}, headers=session).status_code == 400, "nút admin không chạy từ web"
    assert client.post("/bot", json={}, headers=session).status_code == 400


def test_link_tao_qua_web_ghi_da_giao_va_bao_admin(tmp_path):
    bot, _store, client = _app(tmp_path)
    bot.admin_notifier = AdminNotifier(repo=bot.repo, telegram=None, enabled=True, chat_id=999)
    session = _login(client)
    card = client.post("/bot", json={"text": "https://s.shopee.vn/abc123"}, headers=session).json()
    choice = card["buttons"][0][0]["data"]  # món có mã giảm: khách chọn mã rồi bot mới tạo link
    client.post("/bot", json={"data": choice}, headers=session)
    client.post("/bot", json={"data": "u:p:wallet"}, headers=session)
    with bot.repo.connect() as conn:
        link = conn.execute("SELECT delivery_status FROM link_requests WHERE sub_id IS NOT NULL").fetchone()
        events = conn.execute("SELECT event_type, chat_id, message_html FROM admin_notifications").fetchall()
    assert link["delivery_status"] == "sent", "trang web đã trả câu trả lời: link không treo «pending»"
    sent = [e for e in events if e["event_type"] == "LINK_SENT"]
    assert len(sent) == 1 and sent[0]["chat_id"] == 999, "một link một tin, mở ví không báo"
    assert "🌐 Web" in sent[0]["message_html"] and "Google #1" in sent[0]["message_html"]
    assert "Zalo #1" not in sent[0]["message_html"]


def test_khach_moi_dang_nhap_web_bao_admin_mot_lan(tmp_path):
    bot, _store, client = _app(tmp_path)
    bot.admin_notifier = AdminNotifier(repo=bot.repo, telegram=None, enabled=True, chat_id=999)
    session = _login(client, "2002")
    _login(client, "2002")
    client.post("/bot", json={"text": "https://s.shopee.vn/abc123"}, headers=session)
    fields = {"id": "4242", "first_name": "A", "username": "khach_tg", "auth_date": str(int(time.time()))}
    assert client.post("/auth/telegram", json=_signed(fields), headers=H).status_code == 200
    assert client.post("/auth/telegram", json=_signed(fields), headers=H).status_code == 200
    with bot.repo.connect() as conn:
        news = [r["message_html"] for r in conn.execute(
            "SELECT message_html FROM admin_notifications WHERE event_type = 'NEW_USER' ORDER BY id")]
    assert len(news) == 2, "mỗi khách một tin, đăng nhập lại / dán link sau không báo nữa"
    assert "🌐 Web" in news[0] and "Nguyễn Văn 2002 · Google #1" in news[0] and "Zalo" not in news[0]
    assert "gmail" not in news[0]
    assert "🌐 Web" in news[1] and "@khach_tg" in news[1]


def test_tin_admin_khach_zalo_hien_ten(tmp_path):
    bot, _store, _client = _app(tmp_path)
    notifier = AdminNotifier(repo=bot.repo, telegram=None, enabled=True, chat_id=999)
    zalo = ZaloStore(bot.repo)
    named, _ = zalo.identity("zalo-a", "Trần  Thị <B>", NOW)
    nameless, _ = zalo.identity("zalo-b", None, NOW)
    notifier.notify_new_user(named, None)
    notifier.notify_new_user(nameless, None)
    with bot.repo.connect() as conn:
        news = [r[0] for r in conn.execute("SELECT message_html FROM admin_notifications ORDER BY id")]
    assert f"Trần Thị &lt;B&gt; · Zalo #{-named}" in news[0], "tên Zalo hiện như Google / Telegram, đã thoát HTML"
    assert f"· Zalo #{-nameless}" in news[1] and "None" not in news[1]


def test_link_dang_nhap_mot_lan(tmp_path):
    _bot, store, client = _app(tmp_path)
    token = store.issue_login_token(-7, "zalo", NOW)
    first = client.post("/auth/link", json={"token": token}, headers=H)
    assert first.status_code == 200 and first.json()["channel"] == "zalo"
    assert client.post("/auth/link", json={"token": token}, headers=H).status_code == 401, "dùng một lần"
    old = store.issue_login_token(-7, "zalo", NOW - timedelta(minutes=11))
    assert client.post("/auth/link", json={"token": old}, headers=H).status_code == 401, "hết hạn 10 phút"


def test_tin_khach_google_hien_tren_web_khong_vao_zalo(tmp_path):
    bot, _store, client = _app(tmp_path)
    session = _login(client)
    with bot.repo.connect() as conn:
        enqueue_event(conn, event_key="web:1", event_type="ORDER", chat_id=-1, message_html="<b>Đơn</b> đã ghi nhận",
                      audience="customer")
        enqueue_event(conn, event_key="zalo:1", event_type="ORDER", chat_id=-2, message_html="tin Zalo", audience="customer")
    zalo = [r["chat_id"] for r in bot.repo.list_pending_admin_events(channel="zalo", now="2100-01-01T00:00:00Z")]
    assert zalo == [-2], "kênh Zalo bỏ qua khách web Google"
    notices = client.get("/me", headers=session).json()["notices"]
    assert [n["html"] for n in notices] == ["<b>Đơn</b> đã ghi nhận"]
    assert client.get("/me", headers=session).json()["notices"] == [], "đọc xong thì thôi"


def test_html_an_toan():
    assert clean_html('<b>x</b><script>alert(1)</script>') == "<b>x</b>&lt;script&gt;alert(1)&lt;/script&gt;"
    assert clean_html('<a href="https://shopee.vn/a">mua</a>') == (
        '<a href="https://shopee.vn/a" target="_blank" rel="noopener nofollow">mua</a>')
    assert "<a " not in clean_html('<a href="javascript:alert(1)">x</a>')


def test_zalo_go_web_nhan_link_dang_nhap_dung_vi_zalo(tmp_path):
    bot = service(tmp_path, FakeClient(payload()), customer_access_enabled=True)
    WebStore(bot.repo).migrate()
    zalo = FakeZalo()
    channel = ZaloChannel(bot, ZaloStore(bot.repo), zalo, web_login_url="https://chondogiadung.id.vn/dang-nhap/zalo")
    channel.handle(_update("Web"), now=NOW)
    sent = "\n".join(text for _c, text, _s in zalo.sent)
    found = re.search(r"/dang-nhap/zalo\?t=([A-Za-z0-9_-]+)", sent)
    assert found, sent
    session = WebStore(bot.repo).use_login_token(found.group(1), NOW + timedelta(minutes=1))
    assert session is not None and session.user_id == -1 and session.channel == "zalo"

    off = ZaloChannel(bot, ZaloStore(bot.repo), FakeZalo(), web_login_url=None)
    off.handle(_update("web", "m2"), now=NOW)
    with bot.repo.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM web_login_tokens").fetchone()[0] == 1, "ví web tắt: không phát link"


def _quote_app(tmp_path, client=None, per_ip=10, per_day=300, enabled=True):
    bot = service(tmp_path, client or FakeClient(payload()), customer_access_enabled=True)
    store = WebStore(bot.repo)
    store.migrate()
    config = WebConfig(True, SECRET, "cid", BOT_TOKEN, quote_enabled=enabled, quote_per_ip_hour=per_ip,
                       quote_per_day=per_day, affiliate_id="17315920094")
    return bot, TestClient(create_app(config, store, bot, bot.wallet, google_verify=_google, clock=lambda: NOW))


def test_bao_gia_web_cung_nguon_bot_khong_tao_link(tmp_path):
    data = payload()
    data["productInfo"]["imageUrl"] = "https://down-vn.img.susercontent.com/file/anh"
    fake = FakeClient(data)
    bot, client = _quote_app(tmp_path, fake)
    res = client.post("/quote", json={"url": "https://shopee.vn/product/9/8"}, headers={**H, "x-client-ip": "1.1.1.1"})
    body = res.json()
    assert res.status_code == 200 and body["name"] == "Áo Polo Nam" and body["price"] == 250000
    assert 0 < body["cashback"] < 20000, "hoàn theo chính sách bot, nhỏ hơn hoa hồng"
    assert body["image"] == "https://down-vn.img.susercontent.com/file/anh", "ảnh từ dữ liệu đã đọc, không gọi thêm"
    assert "sub_id=WEBCHECK" in body["buy_url"] and "affiliate_id=17315920094" in body["buy_url"]
    again = client.post("/quote", json={"url": "https://shopee.vn/x-i.9.8"}, headers={**H, "x-client-ip": "2.2.2.2"})
    assert again.json() == body and fake.calls == 1, "cùng món trong 30 phút: không gọi nguồn lại"
    with bot.repo.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM link_requests").fetchone()[0] == 0, "chỉ xem, không ghi sổ link"


def test_bao_gia_web_gia_trong_ngay_kem_ngay(tmp_path):
    headers = {**H, "x-client-ip": "1.1.1.1"}
    recent = payload(last_update=(NOW - timedelta(hours=7)).strftime("%Y-%m-%d %H:%M:%S"))
    _bot, client = _quote_app(tmp_path, FakeClient(recent))
    body = client.post("/quote", json={"url": "https://shopee.vn/product/9/8"}, headers=headers).json()
    assert body["cashback"] > 0 and body["price_day"] == (NOW - timedelta(hours=7)).strftime("%d/%m/%Y")
    _bot, fresh = _quote_app(tmp_path / "moi")
    assert fresh.post("/quote", json={"url": "https://shopee.vn/product/9/8"}, headers=headers).json()["price_day"] == ""


def test_bao_gia_web_gioi_han_va_tat(tmp_path):
    _bot, client = _quote_app(tmp_path, per_ip=2, per_day=3)
    ip = {**H, "x-client-ip": "9.9.9.9"}
    codes = [client.post("/quote", json={"url": f"https://shopee.vn/product/9/{n}"}, headers=ip).status_code
             for n in (1, 2, 3)]
    assert codes[2] == 429, "mỗi IP tối đa 2 lượt / giờ trong test"
    other = client.post("/quote", json={"url": "https://shopee.vn/product/9/4"}, headers={**H, "x-client-ip": "8.8.8.8"})
    assert other.status_code != 429, "IP khác vẫn còn lượt"
    last = client.post("/quote", json={"url": "https://shopee.vn/product/9/5"}, headers={**H, "x-client-ip": "7.7.7.7"})
    assert last.status_code == 429 and last.json()["scope"] == "day", "cả web hết 3 lượt / ngày"
    assert client.post("/quote", json={"url": "https://lazada.vn/a"}, headers=ip).status_code == 400
    assert client.post("/quote", json={"url": "https://shopee.vn/product/9/8"}).status_code == 403
    _bot, off = _quote_app(tmp_path / "off", enabled=False)
    assert off.post("/quote", json={"url": "https://shopee.vn/product/9/8"}, headers=H).status_code == 503


def test_khong_bao_duoc_gia_van_co_link_mua_khong_hoan(tmp_path):
    ask = {"url": "https://shopee.vn/product/9/8"}
    _bot, client = _quote_app(tmp_path, FakeClient(error=ProductDataError("timeout")), per_ip=1)
    for _ in range(2):  # lượt sau đọc từ bộ nhớ
        res = client.post("/quote", json=ask, headers={**H, "x-client-ip": "1.1.1.1"})
        assert res.status_code == 502 and "sub_id=WEBCHECK" in res.json()["buy_url"] and "product%2F9%2F8" in res.json()["buy_url"]
    full = client.post("/quote", json={"url": "https://shopee.vn/product/9/7"}, headers={**H, "x-client-ip": "1.1.1.1"})
    assert full.status_code == 429 and "product%2F9%2F7" in full.json()["buy_url"]
    short = client.post("/quote", json={"url": "https://s.shopee.vn/abc"}, headers={**H, "x-client-ip": "2.2.2.2"})
    assert short.status_code == 502 and "buy_url" not in short.json(), "chưa biết mã món: web dùng link khách dán"


def test_bao_gia_web_loi_nguon_nho_5_phut(tmp_path):
    fake = FakeClient(error=ProductDataError("not_found"))
    _bot, client = _quote_app(tmp_path, fake)
    for _ in range(2):
        res = client.post("/quote", json={"url": "https://shopee.vn/product/9/8"}, headers={**H, "x-client-ip": "1.1.1.1"})
        assert res.status_code == 404
    assert fake.calls == 1


def test_link_tiktok_ve_thang_trang_khong_gui_lai_qua_bot(tmp_path):
    """PLAN-242: thẻ link TikTok (lõi làm nền, gửi qua hàng đợi) phải hiện ngay chỗ khách bấm trên web."""
    bot, store, client = _app(tmp_path)
    bot.riohub = FakeRioHub()
    bot.repo.set_state(admin_tiktok.MODE_KEY, "all")
    session = _login(client)
    res = client.post("/bot", json={"text": "https://shop.tiktok.com/view/product/1732000000000000001"}, headers=session).json()
    links = [b for row in res["buttons"] for b in row if b.get("url")]
    assert links and links[0]["url"] == "https://www.tiktok.com/t/ZSgCQR9y3/"
    assert "Máy mài" in res["html"]
    with bot.repo.connect() as conn:
        event = conn.execute("SELECT status FROM admin_notifications WHERE event_type = 'LINK_READY'").fetchone()
        link = conn.execute("SELECT telegram_user_id, delivery_status FROM link_requests WHERE sub_id IS NOT NULL").fetchone()
    assert event["status"] == "sent", "bot không gửi lại thẻ khách đã thấy trên web"
    assert link["telegram_user_id"] == -1 and link["delivery_status"] == "sent"
    assert client.get("/me", headers=session).json()["notices"] == []
    assert store.take_deferred(-2, 0) is None, "không lấy thẻ của khách khác"
    wallet = client.post("/bot", json={"data": "u:p:wallet"}, headers=session).json()
    assert "Máy mài" not in wallet["html"], "thao tác sau không lặp lại thẻ cũ"


def test_outfit_phoi_do(tmp_path):
    """PLAN-252: món mới phải kèm tên; món đã biết đổi bộ bằng mã; sai khoá / tắt / mã lạ bị từ chối."""
    from cashback import deals
    from cashback.phoi_do import Stylist
    from dataclasses import replace

    bot = service(tmp_path, FakeClient(payload()), customer_access_enabled=True)
    shelf = {str(i): {"item_id": i, "shop_id": 9, "name": n, "price": 200000, "cat": "nu", "image": "https://cf.shopee.vn/file/a",
                      "sold_30d": 50, "rating": 4.8, "usual": 0} for i, n in ((1, "Quần jean nữ"), (2, "Giày búp bê nữ"), (3, "Túi xách nữ"))}
    deals._save(bot.repo, deals.GU_KEY, {"basic": shelf})
    store = WebStore(bot.repo)
    store.migrate()
    stylist = Stylist(bot.repo, lambda name, url: '{"wear": true, "kind": "ao", "gender": "nu", "colors": ["đen"], "styles": ["basic"]}')
    stylist.migrate()
    config = WebConfig(True, SECRET, "cid", "")
    web = TestClient(create_app(config, store, bot, bot.wallet, clock=lambda: NOW, stylist=stylist))
    head = {"x-web-secret": SECRET}
    item = {"key": "s99999", "name": "Áo thun nữ", "price": 100000, "image": "https://cf.shopee.vn/file/b"}
    assert web.post("/outfit", json=item).status_code == 403
    assert web.post("/outfit", json={"key": "s99999"}, headers=head).status_code == 404
    assert web.post("/outfit", json={**item, "key": "x"}, headers=head).status_code == 400
    first = web.post("/outfit", json=item, headers=head).json()
    assert first["kind"] == "ao" and {m["item_id"] for m in first["sets"][0]} == {1, 2, 3}
    assert web.post("/outfit", json={"key": "s99999", "lan": 2}, headers=head).json()["sets"]
    assert web.post("/outfit", json={**item, "key": "s88888", "name": "Tai nghe"}, headers=head).json() == {"sets": []}
    off = TestClient(create_app(replace(config, outfit_enabled=False), store, bot, bot.wallet, clock=lambda: NOW, stylist=stylist))
    assert off.post("/outfit", json=item, headers=head).status_code == 503

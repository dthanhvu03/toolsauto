"""PLAN-290: đăng nhập web bằng app Telegram — link / QR, bấm đúng số trong bot, phiên chỉ về trình duyệt đã xin."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest

from cashback import start_links, tg_login
from cashback.service import start_source
from tests.test_cashback_web_channel import H, _app, _login

KHACH, KE_KHAC = 4242, 5151


@pytest.fixture
def web(tmp_path):
    bot, store, client = _app(tmp_path)
    moment = [datetime.now(timezone.utc)]

    def ask(**body):
        return client.post("/auth/telegram-app", json=body, headers={**H, "x-client-ip": body.pop("ip", "1.1.1.1")})
    client_clock(client, moment)
    return bot, store, client, ask, moment


def client_clock(client, moment) -> None:
    """Web và bot dùng cùng giờ thật: bot lấy datetime.now trong lõi."""
    route = next(r for r in client.app.routes if getattr(r, "path", "") == "/auth/telegram-app")
    inner = next(c.cell_contents for c in route.endpoint.__closure__
                 if getattr(c.cell_contents, "__name__", "") == "telegram_app")
    names = inner.__code__.co_freevars
    inner.__closure__[names.index("clock")].cell_contents = lambda: moment[0]


def _start(ask, agent="Mozilla/5.0 (iPhone; CPU iPhone OS 18_0)", ip="1.1.1.1"):
    res = ask(step="start", agent=agent, ip=ip)
    assert res.status_code == 200
    return res.json()


_ids = iter(range(1, 10_000))


def _open(bot, url, user=KHACH):
    n = next(_ids)
    return bot.handle_update({"update_id": n, "message": {"message_id": n, "chat": {"id": user, "type": "private"},
                              "from": {"id": user, "username": "khach"}, "text": f"/start {url.partition('?start=')[2]}"}})[1]


def _press(bot, data, user=KHACH):
    n = next(_ids)
    return bot.handle_update({"update_id": n, "callback_query": {"id": f"q{n}", "data": data, "from": {"id": user},
                              "message": {"message_id": n, "chat": {"id": user, "type": "private"}}}})[1]


def _button(reply, label):
    return next(data for row in reply.inline_keyboard for text, data in row if text == str(label))


def test_bam_dung_so_thi_vao_dung_vi_mot_lan(web):
    bot, store, _client, ask, moment = web
    got = _start(ask)
    assert re.fullmatch(r"https://t\.me/\w+\?start=dn_[0-9a-f]{32}", got["url"]) and got["qr"].startswith("<?xml")
    assert got["wait"] not in got["url"] and got["wait"] not in got["qr"], "link không chứa khoá chờ"
    assert ask(step="wait", wait=got["wait"]).json() == {"state": "waiting"}
    reply = _open(bot, got["url"])
    numbers = [text for text, _ in reply.inline_keyboard[0]]
    assert len(set(numbers)) == 3 and str(got["number"]) in numbers and "iPhone" in reply.text
    assert str(got["number"]) not in reply.text, "bot không mách số"
    assert ask(step="wait", wait=got["wait"]).json() == {"state": "opened"}
    assert "Đã cho iPhone vào ví" in _press(bot, _button(reply, got["number"])).text
    done = ask(step="wait", wait=got["wait"]).json()
    assert done["channel"] == "telegram"
    assert store.session(done["session"], moment[0]).user_id == KHACH
    assert ask(step="wait", wait=got["wait"]).json() == {"state": "expired"}, "một yêu cầu chỉ mở một phiên"
    assert "hết hạn hoặc đã dùng" in _open(bot, got["url"]).text


def test_sai_so_hoac_khong_phai_toi_thi_huy_luon(web):
    bot, _store, _client, ask, _moment = web
    for wrong in (True, False):
        got = _start(ask)
        reply = _open(bot, got["url"])
        label = next(t for t, _ in reply.inline_keyboard[0] if t != str(got["number"])) if wrong else "🚫 Không phải tôi"
        assert "an toàn" in _press(bot, _button(reply, label)).text
        assert ask(step="wait", wait=got["wait"]).json() == {"state": "denied"}
        _press(bot, _button(reply, got["number"]))
        assert ask(step="wait", wait=got["wait"]).json() == {"state": "denied"}, "đã huỷ thì bấm đúng số cũng không vào"


def test_nguoi_khac_khong_chen_vao_duoc(web):
    bot, store, _client, ask, moment = web
    got = _start(ask)
    reply = _open(bot, got["url"])
    assert "hết hạn" in _open(bot, got["url"], KE_KHAC).text
    assert "hết hạn" in _press(bot, _button(reply, got["number"]), KE_KHAC).text
    code = got["url"].partition("dn_")[2]
    for fake in (code, "", "x" * 200):
        assert ask(step="wait", wait=fake).json() == {"state": "expired"}, "thấy link / QR không lấy được phiên"
    _press(bot, _button(reply, got["number"]))
    assert store.session(ask(step="wait", wait=got["wait"]).json()["session"], moment[0]).user_id == KHACH


def test_phien_web_khong_tu_duyet_duoc(web):
    bot, _store, client, ask, _moment = web
    google = _login(client)
    got = _start(ask)
    client.post("/bot", json={"text": f"/start {got['url'].partition('?start=')[2]}"}, headers=google)
    assert ask(step="wait", wait=got["wait"]).json() == {"state": "waiting"}
    assert client.post("/bot", json={"data": f"u:lg:1:{got['number']}"}, headers=google).status_code == 400
    assert bot.handle_text(KHACH, None, f"/start {got['url'].partition('?start=')[2]}", admin_ok=False) != tg_login.EXPIRED
    assert ask(step="wait", wait=got["wait"]).json() == {"state": "waiting"}


def test_het_han_va_quay_lai_muon(web):
    bot, _store, _client, ask, moment = web
    now = moment[0]
    moment[0] = now - timedelta(minutes=6)
    got = _start(ask)
    moment[0] = now
    assert ask(step="wait", wait=got["wait"]).json() == {"state": "expired"}
    assert "hết hạn" in _open(bot, got["url"]).text
    got = _start(ask)
    _press(bot, _button(_open(bot, got["url"]), got["number"]))
    moment[0] = now + timedelta(minutes=8)
    assert "session" in ask(step="wait", wait=got["wait"]).json(), "đồng ý rồi mà quay lại web chậm vẫn vào được"
    moment[0] = now
    got = _start(ask)
    _press(bot, _button(_open(bot, got["url"]), got["number"]))
    moment[0] = now + timedelta(minutes=11)
    assert ask(step="wait", wait=got["wait"]).json() == {"state": "expired"}


def test_dang_xuat_moi_may_tu_bot(web):
    bot, store, _client, ask, moment = web
    got = _start(ask)
    done = _press(bot, _button(_open(bot, got["url"]), got["number"]))
    token = ask(step="wait", wait=got["wait"]).json()["session"]
    other, _ = store.open_session(KE_KHAC, "telegram", moment[0])
    later = _start(ask)
    _press(bot, _button(_open(bot, later["url"]), later["number"]))
    assert "đăng xuất web trên mọi máy" in _press(bot, _button(done, "🚪 Không phải tôi, đăng xuất web")).text
    assert store.session(token, moment[0]) is None and store.session(other, moment[0]) is not None
    assert ask(step="wait", wait=later["wait"]).json() == {"state": "denied"}, "lượt vừa đồng ý chưa kịp vào cũng bị chặn"


def test_gioi_han_va_khong_luu_ma_tho(web):
    bot, _store, client, ask, _moment = web
    got = _start(ask, ip="9.9.9.9")
    assert [ask(step="start", agent="", ip="9.9.9.9").status_code for _ in range(20)][-1] == 429
    assert ask(step="start", agent="", ip="8.8.8.8").status_code == 200, "chỉ chặn đúng người bấm dồn"
    with bot.repo.connect() as conn:
        saved = " ".join(str(tuple(r)) for r in conn.execute("SELECT * FROM web_tg_logins"))
    assert got["wait"] not in saved and got["url"].partition("dn_")[2] not in saved
    assert client.post("/auth/telegram-app", json={"step": "start"}).status_code == 403


def test_ma_start_khong_dung_ma_khac():
    code = "a" * 32
    assert start_source(f"/start dn_{code}") == "web"
    assert start_links.LOGIN_RE.fullmatch(f"dn_{code}") and not start_links.LOGIN_RE.fullmatch("dn_abc")
    assert tg_login.device_of("Mozilla/5.0 (Windows NT 10.0)") == "máy tính Windows" and tg_login.device_of("") == "một trình duyệt"

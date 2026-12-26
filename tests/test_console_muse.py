"""Thẻ Muse ở màn Kết nối AI: không lộ khoá / cookie, dịch vụ tắt vẫn mở được màn."""
from __future__ import annotations

import json
import os
import time

import pytest
import requests
from fastapi import FastAPI
from fastapi.testclient import TestClient

import toolsauto.config as config
from toolsauto.platform.admin_api import muse

COOKIE = "Cookie: _ga=theo-doi; hatch_sess=phien-mat; hatch_native_auth_device=may-mat"
ACCOUNT = {"id": "acc_ab12", "label": "", "enabled": True, "status": "active", "cookies": {"hatch_sess": "phie...-mat"}, "last_error": None,
           "meta": {"quota": {"checked_at": 5.5, "plan": "Free", "weekly_used_pct": 12}}}


class Reply:
    def __init__(self, data, status=200):
        self.data, self.status_code = data, status

    def json(self):
        return self.data


@pytest.fixture
def api(tmp_path, monkeypatch):
    """Dịch vụ muse2api giả: ``answers[(method, path)]`` là câu trả lời, ``calls`` ghi lại lượt gọi."""
    key = tmp_path / "api_key"
    key.write_text("khoa-that-bi-mat\n")
    monkeypatch.setattr(config, "MUSE2API_KEY_FILE", key)
    answers, calls = {}, []

    def request(method, url, *, timeout, headers, **kw):
        path = url.removeprefix(config.MUSE2API_URL)
        calls.append((method, path, kw.get("json")))
        assert headers == {"Authorization": "Bearer khoa-that-bi-mat"}
        got = answers[(method, path)]
        if isinstance(got, Exception):
            raise got
        return got

    monkeypatch.setattr(muse.requests, "request", request)
    app = FastAPI()
    app.include_router(muse.router)
    client = TestClient(app)
    client.answers, client.calls = answers, calls
    return client


def test_overview_hides_secrets_and_survives_service_down(api):
    api.answers[("GET", "/admin/accounts")] = Reply({"data": [ACCOUNT]})
    api.answers[("GET", "/admin/stats")] = Reply({"total": 3, "errors": 1})
    got = api.get("/muse")
    acc = got.json()["accounts"][0]
    assert (acc["state"], acc["label"], acc["quota"]["used_pct"], got.json()["calls"]) == ("ok", "Tài khoản Muse", 12, 3)
    assert "cookies" not in acc and "khoa-that" not in got.text and "phie" not in got.text
    api.answers[("GET", "/admin/accounts")] = Reply({"data": [ACCOUNT | {"status": "invalid", "last_error": "session rejected"}]})
    assert api.get("/muse").json()["accounts"][0]["error"] == muse.EXPIRED
    api.answers[("GET", "/admin/accounts")] = requests.ConnectionError("x")
    down = api.get("/muse")
    assert down.status_code == 200 and down.json()["running"] is False and "systemctl" in down.json()["error"]


@pytest.mark.parametrize("raw", [COOKIE, json.dumps([{"name": "_ga", "value": "x"}, {"name": "hatch_sess", "value": "phien-mat"}, {"name": "hatch_native_auth_device", "value": "may-mat"}])])
def test_add_keeps_only_session_cookies(api, raw):
    api.answers[("POST", "/admin/accounts")] = Reply({"account": ACCOUNT})
    api.answers[("POST", "/admin/accounts/acc_ab12/renew")] = Reply({"ok": True})
    got = api.post("/muse/accounts", json={"label": " chính ", "cookies": raw})
    assert got.json()["ok"] and "phien-mat" not in got.text
    assert api.calls[0][2] == {"label": "chính", "cookies": {"hatch_sess": "phien-mat", "hatch_native_auth_device": "may-mat"}, "cookie_expires": {}}


FAR = 4_000_000_000


@pytest.mark.parametrize(("raw", "has_expiry"), [
    (f"# Netscape HTTP Cookie File\r\n#HttpOnly_.muse.ai\tTRUE\t/\tTRUE\t{FAR}\thatch_sess\tphien\r\n.muse.ai\tTRUE\t/\tTRUE\t{FAR}\thatch_native_auth_device\tmay\r\n", True),
    (json.dumps({"cookies": [{"name": "hatch_sess", "value": "phien", "expires": FAR}, {"name": "hatch_native_auth_device", "value": "may", "expirationDate": FAR + 9.5}], "origins": []}), True),
    (json.dumps({"log": {"entries": [{"request": {"headers": [{"name": "Cookie", "value": "a=1; hatch_sess=phien; hatch_native_auth_device=may"}]}}]}}), False),
    ("curl 'https://muse.ai/' \\\n  -H 'accept: */*' \\\n  -b 'a=1; hatch_sess=phien; hatch_native_auth_device=may' \\\n  -H 'x: y'", False),
    ('\ufeff{"hatch_sess": "phien", "hatch_native_auth_device": "may", "khac": "x"}', False),
])
def test_reads_every_kind_of_file(raw, has_expiry):
    cookies, expires = muse.parse_cookies(raw)
    assert cookies == {"hatch_sess": "phien", "hatch_native_auth_device": "may"}
    assert bool(expires) is has_expiry and all(e >= FAR for e in expires.values())


def test_expired_file_is_refused_before_calling_muse(api):
    old = json.dumps([{"name": n, "value": "x", "expirationDate": 1_700_000_000} for n in muse.NEEDED])
    got = api.post("/muse/accounts", json={"cookies": old})
    assert got.status_code == 422 and "hết hạn" in got.json()["detail"] and api.calls == []
    assert api.post("/muse/accounts", json={"cookies": "[" * 200_000}).status_code == 422


def test_add_rejects_bad_paste_and_drops_refused_session(api):
    for raw in ("hatch_sess=chi-mot-cai", "[hỏng json....", '["chuoi", "chuoi"]'):
        assert api.post("/muse/accounts", json={"cookies": raw}).status_code == 422
    assert api.calls == []
    api.answers[("POST", "/admin/accounts")] = Reply({"account": ACCOUNT})
    api.answers[("POST", "/admin/accounts/acc_ab12/renew")] = Reply({"ok": False, "error": "session rejected"})
    api.answers[("DELETE", "/admin/accounts/acc_ab12")] = Reply({"deleted": "acc_ab12"})
    assert api.post("/muse/accounts", json={"cookies": COOKIE}).json()["ok"] is False
    assert api.calls[-1][:2] == ("DELETE", "/admin/accounts/acc_ab12")


def test_login_state_forgets_a_window_that_is_gone(tmp_path, monkeypatch):
    state = tmp_path / "muse_login.json"
    monkeypatch.setattr(config, "MUSE_LOGIN_STATE_FILE", state)
    assert muse._login_state() == {"step": "none", "message": "", "label": "", "at": None, "running": False}
    state.write_text(json.dumps({"step": "waiting", "message": "Cửa sổ đã mở.", "label": "Muse", "pid": os.getpid(), "at": time.time()}))
    assert muse._login_state()["running"] is True and muse._login_state()["label"] == "Muse"
    state.write_text(json.dumps({"step": "waiting", "message": "Cửa sổ đã mở.", "pid": 2 ** 30, "at": time.time()}))
    assert muse._login_state() == {"step": "error", "message": "Cửa sổ đã mở.", "label": "", "at": int(time.time()), "running": False}
    state.write_text(json.dumps({"step": "done", "message": "Xong.", "pid": 2 ** 30, "at": 1}))
    assert muse._login_state()["step"] == "done"


def test_login_opens_one_window_at_a_time(api, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MUSE_LOGIN_STATE_FILE", tmp_path / "muse_login.json")
    started = []
    monkeypatch.setattr(config, "MUSE_LOGIN_CODE_FILE", tmp_path / "ma.txt")
    monkeypatch.setattr(muse, "_run_login", lambda *, contact, label: started.append((contact, label)))
    assert api.post("/muse/login", json={"label": "Muse 2"}).json()["ok"] and started == [("", "Muse 2")]
    monkeypatch.setattr(muse, "_login_state", lambda: {"step": "waiting", "message": "", "at": 1, "running": True})
    assert api.post("/muse/login").json() == {"ok": False, "message": "Đang có một lần đăng nhập Muse chạy rồi, anh chờ xong nhé."}
    assert started == [("", "Muse 2")]


def test_code_login_checks_contact_and_hands_over_code(api, tmp_path, monkeypatch):
    state, code = tmp_path / "muse_login.json", tmp_path / "ma.txt"
    monkeypatch.setattr(config, "MUSE_LOGIN_STATE_FILE", state)
    monkeypatch.setattr(config, "MUSE_LOGIN_CODE_FILE", code)
    started = []
    monkeypatch.setattr(muse, "_run_login", lambda *, contact, label: started.append(contact) or type("P", (), {"pid": os.getpid()})())
    for bad in ("--quiet", "abc", "a@b", "12345"):
        assert api.post("/muse/login", json={"contact": bad}).status_code == 422
    assert api.post("/muse/login/code", json={"code": "123456"}).json()["ok"] is False and not code.exists()
    assert api.post("/muse/login", json={"contact": " chu@vidu.vn "}).json()["ok"] and started == ["chu@vidu.vn"]
    assert api.post("/muse/login", json={"contact": "+84 912 345 678"}).json()["ok"] is False  # đã ghi «đang mở», không chạy hai lần
    assert "chu@vidu" not in state.read_text()
    state.write_text(json.dumps({"step": "need_code", "message": "Nhập mã.", "pid": os.getpid(), "at": time.time()}))
    assert api.post("/muse/login/code", json={"code": "123 456"}).json()["ok"] and code.read_text() == "123456"
    assert code.stat().st_mode & 0o777 == 0o600


def test_dead_session_tries_the_saved_profile_first(api, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MUSE_LOGIN_STATE_FILE", tmp_path / "muse_login.json")
    monkeypatch.setattr(config, "MUSE_LOGIN_PROFILE_DIR", tmp_path / "chua-co")
    api.answers[("GET", "/admin/accounts")] = Reply({"data": [ACCOUNT | {"label": "Muse 2"}]})
    api.answers[("POST", "/admin/accounts/acc_ab12/renew")] = Reply({"ok": False})
    assert "đăng nhập lại" in api.post("/muse/accounts/acc_ab12/renew").json()["message"]

    (tmp_path / "ho-so").mkdir()
    monkeypatch.setattr(config, "MUSE_LOGIN_PROFILE_DIR", tmp_path / "ho-so")
    seen = []
    monkeypatch.setattr(muse, "_run_login", lambda *, seen_arg=seen, quiet, label: seen_arg.append((quiet, label))
                        or (tmp_path / "muse_login.json").write_text(json.dumps({"step": "done", "message": "Xong.", "at": 1})))
    got = api.post("/muse/accounts/acc_ab12/renew").json()
    assert got["ok"] and seen == [(True, "Muse 2")] and "tự lấy lại cookie" in got["message"]


def test_actions_and_ask(api):
    api.answers[("PATCH", "/admin/accounts/acc_ab12")] = Reply({"account": ACCOUNT})
    assert api.post("/muse/accounts/acc_ab12/off").json()["ok"] and api.calls[-1][2] == {"enabled": False}
    assert api.post("/muse/accounts/acc_ab12/xoa-het").status_code == 422
    assert api.post("/muse/accounts/..%2Fkeys/remove").status_code == 404
    chat = ("POST", "/v1/chat/completions")
    api.answers[chat] = Reply({"choices": [{"message": {"content": " chào anh "}}]})
    assert api.post("/muse/ask", json={"text": "chào"}).json()["answer"] == "chào anh"
    api.answers[chat] = Reply({"error": {"code": "no_account_available", "message": "no usable account"}}, 503)
    assert api.post("/muse/ask", json={"text": "chào"}).json()["detail"] == "Chưa có tài khoản Muse nào dùng được."
    api.answers[chat] = requests.Timeout()
    assert api.post("/muse/ask", json={"text": "chào"}).status_code == 504

"""PLAN-283: link TikTok mở thẳng app. RioHub giả, không gọi mạng."""

from __future__ import annotations

import json

import pytest

from cashback import admin_tiktok, tiktok_app, tiktok_sync
from cashback.admin.handlers.history import setting_line
from cashback.riohub_client import RioHubClient, RioHubError, parse_order
from tests.test_cashback_bot import NOW
from tests.test_cashback_tiktok import ADMIN, BUYER, LINK, FakeRioHub, _ask, _bot, _links
from tests.test_cashback_web_channel import H, _app

DEEP = "snssdk1180://ec/pdp?x=%7B%22event_id%22%3A%22o_event_id%22%7D&event_id=o_event_id"
WEB = "https://www.tiktok.com/t/ZSgCQR9y3/"


class Rio(FakeRioHub):
    def __init__(self, deep: str | None = DEEP, deep_error: RioHubError | None = None):
        super().__init__()
        self.deep, self.deep_error, self.asked = deep, deep_error, []

    def deep_link(self, product_id: str) -> str | None:
        self.asked.append(product_id)
        if self.deep_error:
            raise self.deep_error
        return self.deep


def _open(bot, mode: str) -> None:
    bot.repo.set_state(admin_tiktok.MODE_KEY, "all")
    bot.repo.set_state(tiktok_app.MODE_KEY, mode)


def test_mac_dinh_tat_thi_khong_goi_them_va_link_nhu_cu(tmp_path):
    bot = _bot(tmp_path, Rio())
    assert _ask(bot, ADMIN, LINK, 1).button_url == WEB and bot.riohub.asked == []


def test_admin_thu_truoc_roi_moi_mo_cho_khach(tmp_path):
    bot = _bot(tmp_path, Rio())
    _open(bot, "admin")
    assert _ask(bot, BUYER, LINK, 1).button_url == WEB and bot.riohub.asked == []
    reply = _ask(bot, ADMIN, LINK, 2)
    row = _links(bot)[-1]
    code = row["sub_id"]
    assert reply.button_url == f"https://chondogiadung.id.vn/tiktok/mua/{code}" and row["affiliate_url"] == WEB
    found = tiktok_app.targets(bot.repo, code)
    assert found == {"app": DEEP.replace("o_event_id", code), "web": WEB} and found["app"].count(code) == 2
    assert bot.handle_text(ADMIN, "a", LINK, update_id=2, now=NOW).button_url == reply.button_url, "gửi lại cùng update"
    _open(bot, "all")
    assert "/tiktok/mua/" in _ask(bot, BUYER, LINK, 3).button_url
    _open(bot, "off")
    assert tiktok_app.targets(bot.repo, code) == {"app": "", "web": WEB}, "tắt: trang đã gửi vẫn có link thường"
    assert tiktok_app.buy_url(bot.repo, code, WEB) == WEB


@pytest.mark.parametrize("rio", [
    Rio(deep=None), Rio(deep="snssdk1180://ec/pdp?khong-co-cho-gan-ma"), Rio(deep="javascript:alert('o_event_id')"),
    Rio(deep_error=RioHubError("creator", 403)), Rio(deep_error=RioHubError("network")),
])
def test_khong_co_link_mo_app_thi_khach_van_co_link_thuong(tmp_path, rio):
    bot = _bot(tmp_path, rio)
    _open(bot, "all")
    assert _ask(bot, BUYER, LINK, 1).button_url == WEB and rio.asked
    assert _links(bot)[-1]["link_status"] == "created"


def _order(code: str, **extra) -> dict:
    return {"order_id": "58001", "sku_id": "1", "product_id": "1732000000000000001", "sub_id": "open_api_san",
            "trace_id": code, "trace_type": "GENERAL", "status": 1, "est_commission": "15000",
            "create_time": int(NOW.timestamp()), **extra}


def test_don_tu_link_mo_app_ve_dung_khach(tmp_path):
    bot = _bot(tmp_path, Rio())
    _open(bot, "all")
    _ask(bot, BUYER, LINK, 1)
    code = _links(bot)[-1]["sub_id"]
    assert tiktok_sync.record(bot.repo, _order(code), NOW) is True
    with bot.repo.connect() as conn:
        assert conn.execute("SELECT telegram_user_id FROM shopee_conversions").fetchone()[0] == BUYER
    assert parse_order(_order("khac", trace_type="SPECIFIC", sub_id=code)).sub_id == code, "link thường vẫn theo sub_id"
    assert parse_order(_order(None, trace_type=None, sub_id=code)).sub_id == code, "đơn cũ không có trace_type"


def test_client_doc_deep_link(monkeypatch):
    client, sent = RioHubClient("k", "creator"), []

    def send(method, path, params, body, timeout):
        sent.append((method, path, body, timeout))
        return {"links": [{"material_id": "1", "deep_link": ""}, {"material_id": "1", "deep_link": DEEP}], "failed": []}

    monkeypatch.setattr(client, "_send", send)
    assert client.deep_link("173") == DEEP
    assert sent == [("POST", "/general-links", {"creator_username": "creator", "product_ids": ["173"]}, 8)]


def test_man_admin_doi_che_do_va_ghi_lich_su(tmp_path):
    bot = _bot(tmp_path, Rio())
    logs = []
    screen = admin_tiktok.TikTokAdmin(bot.repo, True, audit=lambda *a: logs.append(a))
    assert "Link mở thẳng app: <b>⚪ Tắt</b>" in screen.route(ADMIN, "c:tk:mode", NOW).text
    assert "🧪 Chỉ admin thử" in screen.route(ADMIN, "c:tk:a:admin", NOW).text and tiktok_app.mode(bot.repo) == "admin"
    _, action, before, after, _ = logs[0]

    class Row(dict):
        pass

    line = setting_line(Row(action=action, before_json=json.dumps(before), after_json=json.dumps(after)))
    assert line == "TikTok, link mở thẳng app: ⚪ Tắt → 🧪 Chỉ admin thử"


def test_trang_web_hoi_link(tmp_path):
    bot, _store, client = _app(tmp_path)
    bot.riohub, bot.tiktok_runner = Rio(), lambda job: job()
    _open(bot, "all")
    bot.handle_text(BUYER, "u", LINK, update_id=1, now=NOW)
    code = _links(bot)[-1]["sub_id"]
    assert client.get(f"/tiktok-app/{code}").status_code == 403
    assert client.get(f"/tiktok-app/{code}", headers=H).json()["web"] == WEB
    assert client.get("/tiktok-app/khongco1", headers=H).status_code == 404

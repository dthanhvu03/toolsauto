"""Trang ví trên web (Rút tiền, Đơn hàng, Hỗ trợ, Điều khoản): dữ liệu của đúng khách, tiền đi đúng đường của lõi."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from cashback.web_channel import WebConfig, WebStore, create_app
from tests import test_cashback_wallet as wallet_tests
from tests.test_cashback_bot import NOW
from tests.test_cashback_terms_support import _publish_v1
from tests.test_cashback_wallet import USER, _bot, _order
from tests.test_cashback_web_channel import BOT_TOKEN, H, SECRET, _google

OTHER = 222
BANK = {"bank": "MB", "number": "0123 456 789", "owner": "Nguyễn Văn A"}


def _web(bot, user: int = USER):
    store = WebStore(bot.repo)
    store.migrate()
    config = WebConfig(True, SECRET, "client.apps.googleusercontent.com", BOT_TOKEN)
    client = TestClient(create_app(config, store, bot, bot.wallet, google_verify=_google, clock=lambda: NOW))
    return client, lambda who=user: {**H, "x-session": store.open_session(who, "telegram", NOW)[0]}


def test_can_khoa_va_phien(tmp_path):
    client, _me = _web(_bot(tmp_path))
    for name in ("withdraw", "orders", "support", "terms"):
        assert client.get(f"/wallet/{name}").status_code == 403
        assert client.get(f"/wallet/{name}", headers=H).status_code == 401
        assert client.post(f"/wallet/{name}", json={}, headers=H).status_code == 401
    assert client.get("/wallet/la", headers=_me()).status_code == 404


def test_rut_tien_tu_web_di_dung_duong_cua_bot(tmp_path):
    bot = wallet_tests.TestPayout()._ready(tmp_path)
    client, login = _web(bot)
    me = login()
    page = client.get("/wallet/withdraw", headers=me).json()
    assert (page["withdrawable"], page["blocked"], page["bank"]) == (14_000, "no_bank", None)
    assert {"code": "MB", "name": "MB Bank"} in page["banks"]
    assert client.post("/wallet/withdraw", json={"key": "lan-bam-01", "amount": 14_000}, headers=me).json() == {"ok": False, "error": "no_bank"}

    for bad, error in (({"bank": "XX"}, "bank"), ({"number": "12ab"}, "account"), ({"number": "123"}, "account"),
                       ({"owner": "A1"}, "name"), ({"owner": "99 Nguyen"}, "name"), ({"owner": ""}, "name")):
        assert client.post("/wallet/bank", json={**BANK, **bad}, headers=me).json() == {"ok": False, "error": error}
    assert bot.wallet.bank(USER) is None
    assert client.post("/wallet/bank", json=BANK, headers=me).json() == {"ok": True}
    page = client.get("/wallet/withdraw", headers=me).json()
    assert page["bank"] == {"code": "MB", "name": "MB Bank", "tail": "6789", "owner": "NGUYEN VAN A"}, "không trả đủ số tài khoản"
    assert (page["blocked"], page["amount"]) == (None, 14_000)

    for bad in ({"key": "lan-bam-01"}, {"key": "x", "amount": 14_000}, {"key": "lan-bam-01", "amount": "14000"},
                {"key": "lan-bam-01", "amount": True}, {"key": "lan-bam-01", "amount": -5}):
        assert client.post("/wallet/withdraw", json=bad, headers=me).status_code == 400
    assert client.post("/wallet/withdraw", json={"key": "lan-bam-01", "amount": 14_001}, headers=me).json() == {"ok": False, "error": "insufficient"}
    bot.admin_notifier.notify_payout_request.assert_not_called()

    want = {"ok": True, "amount": 14_000, "note": "Hoan tien 000001"}
    assert client.post("/wallet/withdraw", json={"key": "lan-bam-01", "amount": 14_000}, headers=me).json() == want
    assert client.post("/wallet/withdraw", json={"key": "lan-bam-01", "amount": 14_000}, headers=me).json() == want, "bấm đúp: yêu cầu cũ"
    bot.admin_notifier.notify_payout_request.assert_called_once()
    assert client.post("/wallet/withdraw", json={"key": "lan-bam-02", "amount": 14_000}, headers=me).json()["error"] == "pending_exists"
    page = client.get("/wallet/withdraw", headers=me).json()
    assert page["blocked"] == "pending_exists" and page["withdrawable"] == 0
    assert [(h["amount"], h["status"], h["open"], h["bank"]) for h in page["history"]] == [(14_000, "requested", True, "MB Bank ••••6789")]
    assert client.get("/wallet/withdraw", headers=login(OTHER)).json()["history"] == [], "khách khác không thấy"


def test_vi_chua_mo_thi_khong_rut_duoc(tmp_path):
    client, login = _web(_bot(tmp_path))
    me = login()
    page = client.get("/wallet/withdraw", headers=me).json()
    assert (page["enabled"], page["blocked"], page["amount"]) == (False, "disabled", 0)
    assert client.post("/wallet/bank", json=BANK, headers=me).json() == {"ok": False, "error": "disabled"}
    assert client.post("/wallet/withdraw", json={"key": "lan-bam-01", "amount": 10}, headers=me).json()["ok"] is False


def test_don_hang_co_tien_trinh_va_chi_cua_minh(tmp_path):
    bot = wallet_tests.TestPayout()._ready(tmp_path)
    with bot.repo.connect() as conn:
        sub = conn.execute("SELECT sub_id FROM link_requests WHERE link_status = 'created'").fetchone()[0]
    _order(bot, sub, status="CANCELLED", cid="o2")
    client, login = _web(bot)
    page = client.get("/wallet/orders", headers=login()).json()
    assert page["stats"]["total"] == 2 and page["page"] == 1
    cards = {o["id"]: o for o in page["orders"]}
    assert cards["o1"]["status"] == "in_wallet" and cards["o1"]["cashback"] == 14_000 and len(cards["o1"]["link_code"]) == 8
    assert [s["state"] for s in cards["o1"]["steps"]] == ["done"] * 5
    assert cards["o2"]["status"] == "bad" and cards["o2"]["steps"][-1] == {"state": "stop", "text": "Đơn đã huỷ"}
    assert client.get("/wallet/orders", headers=login(OTHER)).json()["orders"] == []


def test_ho_tro_gui_va_bo_sung(tmp_path):
    bot = wallet_tests.TestPayout()._ready(tmp_path)
    client, login = _web(bot)
    me = login()
    page = client.get("/wallet/support", headers=me).json()
    assert {"code": "missing", "label": "Không thấy đơn"} in page["categories"] and page["tickets"] == []
    assert client.post("/wallet/support", json={"category": "la", "text": "a"}, headers=me).json() == {"ok": False, "error": "category"}
    assert client.post("/wallet/support", json={"category": "missing", "text": "  "}, headers=me).json() == {"ok": False, "error": "empty"}
    sent = client.post("/wallet/support", json={"category": "missing", "text": "Mua hôm qua chưa thấy"}, headers=me).json()
    assert sent["ok"]
    bot.admin_notifier.notify_support_ticket.assert_called_once()
    assert client.post("/wallet/support", json={"ticket": sent["id"], "text": "Thêm mã đơn"}, headers=login(OTHER)).json() == {
        "ok": False, "error": "not_found"}, "không chen vào yêu cầu của người khác"
    assert client.post("/wallet/support", json={"ticket": sent["id"], "text": "Thêm mã đơn"}, headers=me).json()["ok"]
    bot.admin_notifier.notify_support_reply.assert_called_once()
    ticket = client.get("/wallet/support", headers=me).json()["tickets"][0]
    assert (ticket["status_label"], ticket["closed"]) == ("Mới", False)
    assert [(t["mine"], t["text"]) for t in ticket["talk"]] == [(True, "Thêm mã đơn")]
    assert client.get("/wallet/support", headers=login(OTHER)).json()["tickets"] == []


def test_dieu_khoan_doc_va_dong_y(tmp_path):
    bot = _bot(tmp_path)
    client, login = _web(bot)
    me = login()
    assert client.get("/wallet/terms", headers=me).json() == {"version": None}
    version = _publish_v1(bot, NOW - timedelta(days=1))
    page = client.get("/wallet/terms", headers=me).json()
    assert page["id"] == version and page["accepted_at"] is None, "xem không phải là đồng ý"
    assert page["sections"] and all(s["label"][0].isalnum() and "<script" not in s["html"] for s in page["sections"])
    assert client.post("/wallet/terms", json={"id": version + 5}, headers=me).json() == {"ok": False, "error": "not_current"}
    assert client.post("/wallet/terms", json={"id": version}, headers=me).json() == {"ok": True}
    assert client.get("/wallet/terms", headers=me).json()["accepted_at"]
    with bot.repo.connect() as conn:
        assert conn.execute("SELECT acceptance_source FROM customer_terms_acceptances WHERE telegram_user_id = ?", (USER,)).fetchone()[0] == "web_button"

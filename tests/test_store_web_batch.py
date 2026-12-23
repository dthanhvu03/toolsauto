# ruff: noqa: F811 — fixture của test khác được nhập rồi dùng làm tham số test
"""PLAN-211 đợt 2 nhóm 5: AI Store trên web. Mức tăng giá, bật/tắt món làm thẳng; nạp tay, huỷ nạp, cộng/trừ ví qua một
nút Telegram (store_bot/web_batch.py). SQLite tạm, Telegram và FatCat giả, không gọi mạng."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from toolsauto.features.bots_finance import data, router
from store import web_batch
from tests.test_store_bot import ADMIN, BUYER, _click, _private, fatcat, repo  # noqa: F401 (fixture)
from tests import test_store_bot as store_tests


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _buttons(telegram) -> list[str]:
    markup = next(m for cid, _h, m in reversed(telegram.sent) if cid == ADMIN and m and "a:wr:" in json.dumps(m))
    return [b["callback_data"] for row in markup["inline_keyboard"] for b in row]


def _pending_topup(store, repo, amount: str = "150k"):
    store.handle_update(_click(BUYER, "tx"))
    store.handle_update(_private(BUYER, amount))
    return repo.pending_topups()[0]


@pytest.fixture
def bot(repo):
    telegram = store_tests.FakeTelegram()
    store = store_tests.StoreBot(store_tests._settings(), repo, telegram, "test_store_bot",
                                 executor=store_tests.InlineExecutor())
    return store, telegram


def test_one_tap_confirms_topup_refunds_and_cancels(bot, repo):
    store, telegram = bot
    topup = _pending_topup(store, repo)
    with pytest.raises(web_batch.BatchError, match="lý do"):
        web_batch.create_request(repo, [{"type": "adjust", "user_id": BUYER, "delta": 20_000, "note": ""}], _now())
    with pytest.raises(web_batch.BatchError, match="không trừ được"):
        web_batch.create_request(repo, [{"type": "adjust", "user_id": BUYER, "delta": -1, "note": "trừ nhầm"}], _now())
    made = web_batch.create_request(repo, [
        {"type": "topup", "id": topup.id},
        {"type": "adjust", "user_id": BUYER, "delta": 20_000, "note": "hoàn đơn 12"}], _now())
    assert made["items"] == 2 and made["total"] == 170_000
    assert repo.get_user(BUYER).balance == 0, "web chỉ tạo lô"

    assert web_batch.deliver(store) == 1 and web_batch.deliver(store) == 0
    text = telegram.texts_to(ADMIN)[-1]
    assert "Lô #1" in text and "+150.000đ" in text and "hoàn đơn 12" in text and "+170.000đ" in text
    ok, no = _buttons(telegram)

    store.handle_update(_click(BUYER, ok))
    assert telegram.answers[-1][0] == "Không có quyền." and repo.get_user(BUYER).balance == 0
    store.handle_update(_click(ADMIN, ok[:-8] + "00000000", "boss"))
    assert telegram.answers[-1][0] == "Lô này không còn tác dụng."

    store.handle_update(_click(ADMIN, ok, "boss"))
    assert telegram.answers[-1][0] == "Xong 2/2."
    assert repo.get_user(BUYER).balance == 170_000
    assert repo.get_topup(topup.id).resolved_by == f"admin:{ADMIN}:web"
    buyer = telegram.texts_to(BUYER)
    assert any("Admin đã cộng 20.000đ" in t and "hoàn đơn 12" in t for t in buyer)
    assert "xong 2/2" in telegram.edits[-1][2] and telegram.edits[-1][3] is None
    status = web_batch.load(repo, made["id"], _now())
    assert status["status"] == "done" and all(r["ok"] for r in status["results"])

    store.handle_update(_click(ADMIN, ok, "boss"))
    store.handle_update(_click(ADMIN, no, "boss"))
    assert repo.get_user(BUYER).balance == 170_000

    second = _pending_topup(store, repo, "50k")
    web_batch.create_request(repo, [{"type": "topup_cancel", "id": second.id}], _now())
    web_batch.deliver(store)
    ok, _no = _buttons(telegram)
    store.handle_update(_click(ADMIN, ok, "boss"))
    assert repo.get_topup(second.id).status == "cancelled" and repo.get_user(BUYER).balance == 170_000


def test_cancel_and_expired_batches_change_nothing(bot, repo):
    store, telegram = bot
    topup = _pending_topup(store, repo)
    web_batch.create_request(repo, [{"type": "topup", "id": topup.id}], _now())
    web_batch.deliver(store)
    _ok, no = _buttons(telegram)
    store.handle_update(_click(ADMIN, no, "boss"))
    assert telegram.answers[-1][0] == "Đã huỷ lô." and repo.get_topup(topup.id).status == "pending"

    web_batch.create_request(repo, [{"type": "topup", "id": topup.id}], _now() - timedelta(minutes=29))
    web_batch.deliver(store)
    ok, _no = _buttons(telegram)
    web_batch.route(store, ADMIN, ok.split(":"), now=_now() + timedelta(minutes=2))
    assert repo.get_topup(topup.id).status == "pending" and "hết hạn" in telegram.edits[-1][2]
    old = web_batch.create_request(repo, [{"type": "topup", "id": topup.id}], _now() - timedelta(hours=1))
    assert web_batch.deliver(store) == 0 and web_batch.load(repo, old["id"], _now())["status"] == "expired"

    web_batch.create_request(repo, [{"type": "topup", "id": topup.id}], _now())
    web_batch.deliver(store)
    ok, _no = _buttons(telegram)
    store.handle_update(_click(ADMIN, f"a:tc:{topup.id}", "boss"))  # admin xác nhận trên Telegram trước
    store.handle_update(_click(ADMIN, ok, "boss"))
    assert telegram.answers[-1][0] == "Xong 0/1." and repo.get_user(BUYER).balance == 150_000


def test_web_markup_toggle_and_batch_endpoints(fatcat, repo, monkeypatch):
    store, telegram, _fake, products = fatcat
    monkeypatch.setenv("STORE_DB_PATH", repo.path)
    monkeypatch.setattr(data, "store_admin_id", lambda: ADMIN)
    monkeypatch.setattr(data, "store_discount_bps", lambda: 200)
    app = FastAPI()
    app.include_router(router.router)
    http = TestClient(app)

    listed = http.get("/bots/api/store/products").json()
    assert listed["global"]["code"] == "v0" and len(listed["products"]) == len(products)
    product = next(p for p in listed["products"] if p["fatcat"] and p["available"])
    before = product["price"]
    preview = http.post("/bots/api/store/markup/preview", json={"code": "p1000"}).json()
    assert preview["changed"] >= 1 and repo.get_product(product["id"]).price == before, "xem trước không ghi"
    assert http.post("/bots/api/store/markup/preview", json={"code": "p99999"}).status_code == 422
    applied = http.post("/bots/api/store/markup", json={"code": "p1000"}).json()
    new_price = repo.get_product(product["id"]).price
    assert applied["changed"] >= 1 and new_price > before
    assert repo.get_state("markup") == "p1000"
    own = http.post("/bots/api/store/markup", json={"product_id": product["id"], "code": "v5000"}).json()
    assert own["changed"] == 1 and http.get("/bots/api/store/products").json()["products"][0]["own"] is not None
    http.post("/bots/api/store/markup", json={"product_id": product["id"], "code": "x"})
    assert repo.get_product(product["id"]).price == new_price

    assert http.post(f"/bots/api/store/products/{product['id']}/active", json={"active": False}).json()["active"] is False
    assert repo.get_product(product["id"]).active is False
    assert http.post("/bots/api/store/products/9999/active", json={"active": True}).status_code == 404

    assert http.get("/bots/api/store/customer", params={"q": "@khach"}).json()["user_id"] == BUYER
    assert http.get("/bots/api/store/customer", params={"q": "@nobody"}).status_code == 404
    topup = _pending_topup(store, repo)
    money = http.get("/bots/api/store/money").json()
    assert [t["id"] for t in money["topups"]] == [topup.id]
    bad = http.post("/bots/api/store/batch", json={"changes": [{"type": "topup", "id": 999}]})
    assert bad.status_code == 422
    made = http.post("/bots/api/store/batch", json={"changes": [{"type": "topup", "id": topup.id}]}).json()
    status = http.get(f"/bots/api/store/batch/{made['id']}").json()
    assert status["status"] == "queued" and status["total"] == 150_000
    assert repo.get_user(BUYER).balance == 0
    assert http.get("/bots/api/store/money").json()["batches"][0]["id"] == made["id"]

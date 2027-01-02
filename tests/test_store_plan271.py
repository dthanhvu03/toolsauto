"""PLAN-271: vá lỗi AI Store từ đợt rà soát 26/12."""

from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient

from store.api_server import create_app
from store.suppliers import FATCAT, TP, funds_key
from store.upstream import REJECTED, BuyResult, FatCatClient, UpstreamError
from tests.test_store_bot import ADMIN, BUYER, InlineExecutor, _settings, repo  # noqa: F401
from tests.test_store_fill import linked, shop  # noqa: F401


def _row(repo, order_id):  # noqa: F811
    with repo._read() as conn:
        return dict(conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone())


def _fatcat_first(repo, main):  # noqa: F811
    """FatCat rẻ hơn nên đơn lấy ở đó trước."""
    with repo._tx() as conn:
        conn.execute("UPDATE products SET upstream_cost = 20000 WHERE id = ?", (main.id,))


# ---------- A1: hai tiến trình cùng bị FatCat từ chối một đơn ----------

def test_late_rejection_never_refunds_an_order_already_moved(linked, monkeypatch):  # noqa: F811
    bot, _, _, tp, main, _ = linked
    _fatcat_first(bot.repo, main)
    order = bot.repo.buy(BUYER, main.id, 1, client_ref="api:x", source="api")
    assert bot.repo.order_supplier(order.id) == FATCAT
    both_asked, tp_started, late_done = threading.Barrier(2), threading.Event(), threading.Event()

    def fatcat_buy(*_):
        both_asked.wait(10)
        if threading.current_thread().name == "late":
            assert tp_started.wait(10)
        return BuyResult(REJECTED, status_code=409, message="hết hàng")

    real = tp.buy

    def tp_buy(ref, quantity, request_id=None):
        tp_started.set()
        assert late_done.wait(10)  # lời từ chối muộn được xử lý đúng lúc TP đang bán
        return real(ref, quantity, request_id)

    monkeypatch.setattr(bot.fulfiller.client, "buy", fatcat_buy)
    monkeypatch.setattr(tp, "buy", tp_buy)
    results = {}

    def run():
        name = threading.current_thread().name
        try:
            results[name] = bot.fulfiller.attempt(order.id)
        finally:
            if name == "late":
                late_done.set()

    threads = [threading.Thread(target=run, name=name) for name in ("first", "late")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    done = bot.repo.get_order(order.id)
    assert done.status == "done" and done.items == ["tp-0"] and done.refunded == 0
    assert len(tp.calls) == 1 and results["late"][2] is False
    assert bot.repo.get_user(BUYER).balance == 200_000 - order.total


@pytest.mark.parametrize("step", ["fail_upstream", "wait_for_funds", "switch_source"])
def test_steps_ignore_a_rejection_of_an_old_request(linked, step):  # noqa: F811
    bot, _, _, _, main, _ = linked
    _fatcat_first(bot.repo, main)
    order = bot.repo.buy(BUYER, main.id, 1)
    before = _row(bot.repo, order.id)
    args = () if step == "wait_for_funds" else ("từ chối",)
    result = getattr(bot.repo, step)(order.id, *args, request_id="aps-ma-cu")
    assert (result if step == "switch_source" else result[1]) is False
    assert _row(bot.repo, order.id) == before


def test_short_wallet_keeps_the_purchase_claim_until_the_source_changes(linked, monkeypatch):  # noqa: F811
    bot, _, _, tp, main, _ = linked
    order = bot.repo.buy(BUYER, main.id, 1)
    assert bot.repo.order_supplier(order.id) == TP
    tp.funds = 0
    states, real = [], bot.repo.switch_source

    def spy(order_id, *args, **kwargs):
        states.append(_row(bot.repo, order_id)["upstream_state"])
        return real(order_id, *args, **kwargs)

    monkeypatch.setattr(bot.repo, "switch_source", spy)
    done, _, _ = bot.fulfiller.attempt(order.id)
    assert states[0] == "calling" and tp.calls == []
    assert done.status == "done" and bot.repo.order_supplier(order.id) == FATCAT


# ---------- A10: tiền giữ chỗ sau 402 ----------

def test_waiting_order_holds_nothing_so_moving_it_does_not_inflate_the_wallet(linked):  # noqa: F811
    bot, _, _, _, main, _ = linked
    _fatcat_first(bot.repo, main)
    order = bot.repo.buy(BUYER, main.id, 1)
    assert _row(bot.repo, order.id)["funds_held"] == 20_000
    bot.repo.wait_for_funds(order.id)
    bot.repo.set_state(funds_key(FATCAT), "5000")  # số thật vừa đọc
    assert bot.repo.switch_source(order.id, "ví thiếu", funded_only=True)
    assert bot.repo.upstream_funds() == 5_000


# ---------- A7: món vừa có dự trữ vừa có API ----------

def _mixed(bot, main, reserve_cost):
    bot.repo.set_ctv(BUYER, 1500)
    bot.repo.add_stock(main.id, [f"acc{i}@x|pw" for i in range(6)])
    with bot.repo._tx() as conn:
        conn.execute("UPDATE stock_items SET cost = ? WHERE product_id = ?", (reserve_cost, main.id))


def test_one_price_whichever_side_the_coin_lands(linked, monkeypatch):  # noqa: F811
    bot, _, _, _, main, _ = linked
    bot.repo.adjust_balance(BUYER, 1_000_000, "test", "admin")
    _mixed(bot, main, 20_000)
    prices, sides = set(), set()
    for asked in (False, True):
        for bought in (False, True):
            monkeypatch.setattr("store.repo.sourcing._toss", lambda side=asked: side)
            shown = bot.repo.quote(BUYER, main.id, 1)[0]
            monkeypatch.setattr("store.repo.sourcing._toss", lambda side=bought: side)
            order = bot.repo.buy(BUYER, main.id, 1, shown_unit_price=shown)
            prices |= {shown, order.unit_price}
            sides.add(bot.repo.from_stock(order.id))
    assert prices == {30_000} and sides == {True, False}  # giá vốn TP 30.000đ là bên cao hơn


def test_costly_reserve_does_not_push_the_api_price_above_list(linked, monkeypatch):  # noqa: F811
    bot, _, _, _, main, _ = linked
    _mixed(bot, main, 90_000)
    monkeypatch.setattr("store.repo.sourcing._toss", lambda: True)
    assert bot.repo.buy(BUYER, main.id, 1).unit_price == main.price


# ---------- A6: mã nạp là tên người ----------

@pytest.mark.parametrize("status", ["pending", "expired"])
def test_name_code_with_another_amount_goes_to_admin(linked, status):  # noqa: F811
    bot, telegram, *_ = linked
    repo = bot.repo  # noqa: F811
    client = TestClient(create_app(_settings(), repo, telegram, bot.fulfiller, InlineExecutor()))
    topup = repo.create_topup(BUYER, 50_000)
    with repo._tx() as conn:
        conn.execute("UPDATE topups SET code = 'Nguyen Van An chuyen tien' WHERE id = ?", (topup.id,))
        if status == "expired":
            conn.execute("UPDATE topups SET status = 'cancelled', resolved_by = 'expired' WHERE id = ?", (topup.id,))
    auth, before = {"Authorization": "Apikey sepay-secret"}, repo.get_user(BUYER).balance
    hook = {"id": 1, "transferType": "in", "transferAmount": 900_000, "content": "MBVCB.12 NGUYEN VAN AN chuyen tien"}
    assert client.post("/webhooks/sepay", json=hook, headers=auth).json() == {"success": True}
    assert repo.get_user(BUYER).balance == before
    assert any("900.000" in html and f"#{topup.id}" in html for html in telegram.texts_to(ADMIN))
    client.post("/webhooks/sepay", json={**hook, "id": 2, "transferAmount": 50_000}, headers=auth)  # đúng tiền: vẫn tự cộng
    assert repo.get_user(BUYER).balance == before + 50_000


def test_old_nap_code_still_credits_the_real_amount(linked):  # noqa: F811
    bot, telegram, *_ = linked
    client = TestClient(create_app(_settings(), bot.repo, telegram, bot.fulfiller, InlineExecutor()))
    topup = bot.repo.create_topup(BUYER, 50_000)
    with bot.repo._tx() as conn:
        conn.execute("UPDATE topups SET code = 'NAPK7Q2MX' WHERE id = ?", (topup.id,))
    before = bot.repo.get_user(BUYER).balance
    client.post("/webhooks/sepay", headers={"Authorization": "Apikey sepay-secret"},
                json={"id": 3, "transferType": "in", "transferAmount": 60_000, "content": "NAPK7Q2MX"})
    assert bot.repo.get_user(BUYER).balance == before + 60_000


# ---------- D: FatCat trả danh sách rỗng ----------

def test_empty_fatcat_list_is_an_error_not_a_closed_shop(monkeypatch):
    client = FatCatClient("http://x", "k")
    monkeypatch.setattr(client, "_get", lambda path: {"products": []})
    with pytest.raises(UpstreamError):
        client.products()

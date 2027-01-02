"""PLAN-275: acc Muse trắng phải được hỏi còn sống không trước khi giao."""

from __future__ import annotations

import dataclasses
import time

import pytest
import requests

from store import live_check
from store.config import load_settings
from store.db import StoreError
from store.live_check import MuseChecker, cookie_of, proxy_url
from tests.test_store_bot import BUYER, repo  # noqa: F401
from tests.test_store_reserve import _admin_text, _drop, _goods, shop  # noqa: F401


class FakeChecker:
    def __init__(self, dead=(), unknown=()):
        self.dead, self.unknown, self.asked, self.during = set(dead), set(unknown), [], None

    def check(self, items, deadline):
        if self.during:
            self.during, hook = None, self.during
            hook()
        self.asked += [item["content"] for item in items]
        return {i["id"]: None if i["content"] in self.unknown else i["content"] not in self.dead for i in items}


@pytest.fixture
def stocked(shop):  # noqa: F811
    bot, telegram, tuno, folder, muse = shop
    _drop(folder, "MUSE-4B_x5_1.txt", _goods(5))
    bot.check_reserve()
    telegram.sent.clear()

    def arm(**kw):
        bot.settings = dataclasses.replace(bot.settings, muse_check_products=frozenset({muse}))
        bot.checker = FakeChecker(**kw)
        return bot.checker
    return bot, telegram, tuno, muse, arm


def test_dead_accounts_are_skipped_and_stopped(stocked):
    bot, telegram, tuno, muse, arm = stocked
    goods = _goods(5)
    checker = arm(dead={goods[0], goods[2]})
    order = bot.buy_checked(BUYER, muse, 2, client_ref="tg:1")
    assert order.items == [goods[1], goods[3]] and order.total == 5_800 and tuno.calls == []
    assert checker.asked == goods[:4]  # mỗi acc hỏi một lần
    assert bot.repo.get_product(muse).reserve == 1
    assert "2 cái, dự trữ còn 1" in _admin_text(telegram)
    again = bot.buy_checked(BUYER, muse, 2, client_ref="tg:1")
    assert again.replayed and again.id == order.id and len(checker.asked) == 4


def test_all_dead_means_out_of_stock_and_no_charge(stocked):
    bot, _, _, muse, arm = stocked
    arm(dead=_goods(5))
    before = bot.repo.get_user(BUYER).balance
    with pytest.raises(StoreError) as error:
        bot.buy_checked(BUYER, muse, 1)
    assert error.value.code == "out_of_stock" and bot.repo.get_user(BUYER).balance == before
    assert bot.repo.get_product(muse).reserve == 0


def test_dead_reserve_falls_back_to_the_source(stocked):
    bot, _, tuno, muse, arm = stocked
    tuno.rows[0]["stock"] = 5
    bot.sync_extras()
    arm(dead=_goods(5))
    assert bot.buy_checked(BUYER, muse, 1).status == "pending"


def test_unknown_is_still_delivered_and_admin_told_once(stocked):
    bot, telegram, _, muse, arm = stocked
    arm(unknown=_goods(5))
    assert bot.buy_checked(BUYER, muse, 1).items == _goods(5)[:1]
    assert bot.buy_checked(BUYER, muse, 1).items == _goods(5)[1:2]
    assert _admin_text(telegram).count("Không kiểm tra được") == 1


def test_account_sold_to_someone_else_during_the_check(stocked):
    """Trong lúc kiểm, khách khác lấy mất acc đó: acc kế tiếp cũng phải được kiểm rồi mới giao."""
    bot, _, _, muse, arm = stocked
    goods = _goods(5)
    checker = arm(dead={goods[1]})
    checker.during = lambda: bot.repo.buy(BUYER, muse, 1)
    assert bot.buy_checked(BUYER, muse, 1).items == [goods[2]]
    assert checker.asked == goods[:3]


def test_no_check_when_the_buyer_cannot_pay_or_product_is_not_listed(stocked):
    bot, _, _, muse, arm = stocked
    checker = arm()
    money = bot.repo.get_user(BUYER).balance
    bot.repo.adjust_balance(BUYER, -money, "test", "admin")
    with pytest.raises(StoreError) as error:
        bot.buy_checked(BUYER, muse, 1)
    assert error.value.code == "insufficient_balance" and checker.asked == []
    bot.repo.adjust_balance(BUYER, money, "test", "admin")
    bot.settings = dataclasses.replace(bot.settings, muse_check_products=frozenset({muse + 999}))
    assert bot.buy_checked(BUYER, muse, 1).status == "done" and checker.asked == []


def test_the_coin_is_tossed_once_per_order(stocked, monkeypatch):
    bot, _, tuno, muse, arm = stocked
    tuno.rows[0]["stock"] = 5
    bot.sync_extras()
    bot.fulfiller.refresh_funds("tuno")
    arm()
    tosses = []
    monkeypatch.setattr("store.repo.sourcing._toss", lambda: bool(tosses.append(1)) or len(tosses) > 1)
    assert bot.buy_checked(BUYER, muse, 1).status == "done" and len(tosses) == 1


def test_waiting_orders_are_checked_too(stocked):
    bot, _, _, muse, arm = stocked
    order = bot.repo.buy(BUYER, muse, 1)
    with bot.repo._tx() as conn:
        conn.execute("DELETE FROM order_items WHERE order_id = ?", (order.id,))
        conn.execute("UPDATE stock_items SET status = 'removed', order_id = NULL WHERE order_id = ?", (order.id,))
        conn.execute("UPDATE orders SET status = 'pending', waiting_funds = 1, from_stock = 0 WHERE id = ?", (order.id,))
    goods = _goods(5)
    arm(dead={goods[1]})
    bot.serve_waiting()
    assert bot.repo.get_order(order.id).items == [goods[2]]


LINE = "a@x.com|1|p|hatch_sess=s1; hatch_native_auth_device=d"


@pytest.mark.parametrize("answers, expected, calls", [
    ([200], True, 1), ([401, 401], False, 2), ([401, 200], True, 2), ([403], None, 1), ([302], None, 1), ([500], None, 1),
    ([requests.ConnectionError(), 200], True, 2), ([requests.ConnectionError()] * 3, None, 3),
    ([requests.ConnectionError(), 401, requests.ConnectionError()], None, 3)])
def test_what_counts_as_dead(monkeypatch, answers, expected, calls):
    left = list(answers)

    def status(self, cookie):
        assert cookie == LINE.split("|", 3)[3]
        answer = left.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(MuseChecker, "_status", status)
    checker = MuseChecker("h:1:u:p")
    assert checker.check([{"id": 7, "content": LINE}], time.monotonic() + 5) == {7: expected}
    assert len(answers) - len(left) == calls


def test_late_or_strange_lines_are_unknown(monkeypatch):
    monkeypatch.setattr(MuseChecker, "_status", lambda *a: pytest.fail("không được gọi mạng"))
    checker = MuseChecker("h:1:u:p")
    assert checker.check([{"id": 1, "content": LINE}], time.monotonic() - 1) == {1: None}
    assert checker.check([{"id": 1, "content": "a@x.com|1|p"}, {"id": 2, "content": "x|1|p|c=1"}], time.monotonic() + 5) == {1: None, 2: None}
    assert cookie_of("a|1|p|hatch_sess=x\r\nHost: y") is None


def test_request_goes_through_the_proxy(monkeypatch):
    seen = {}

    def get(self, url, **kw):
        seen.update(kw, url=url, env=self.trust_env)
        response = requests.Response()
        response.status_code = 200
        return response
    monkeypatch.setattr(requests.Session, "get", get)
    assert MuseChecker("1.2.3.4:80:us:p@:s")._status("hatch_sess=1") == 200
    assert seen["proxies"]["https"] == "http://us:p%40%3As@1.2.3.4:80" and seen["env"] is False
    assert seen["url"] == live_check.SESSION_API and seen["headers"]["Cookie"] == "hatch_sess=1"


def test_settings_and_proxy_formats():
    env = {"STORE_BOT_TOKEN": "t", "STORE_ADMIN_IDS": "1"}
    off = load_settings(env)
    assert off.muse_check_proxy == "" and off.muse_check_products == {55}
    on = load_settings({**env, "MUSE_CHECK_PROXY": " 'h:1:u:p' ", "STORE_MUSE_CHECK_PRODUCTS": "55,60"})
    assert on.muse_check_proxy == "h:1:u:p" and on.muse_check_products == {55, 60}
    assert proxy_url("u:p@h:1") == "http://u:p@h:1" and proxy_url("h:1") == "http://h:1"
    assert proxy_url("socks5://h:1") == "socks5://h:1" and proxy_url("") == ""

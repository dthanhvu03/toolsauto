"""PLAN-291: món hết hàng thì bot tự mở món cùng loại ở nguồn khác, bán đúng giá của nó; món cũ có lại thì cất."""

from __future__ import annotations

import pytest

from store import fill, pricing, standin
from store.bot import StoreBot
from store.fulfill import Fulfiller
from store.suppliers import FATCAT, TP, Supplier
from tests.test_store_bot import ADMIN, BUYER, FakeFatCat, FakeTelegram, InlineExecutor, _click, _settings, repo  # noqa: F401
from tests.test_store_fill import FakeTP

MAIN = {"id": 7, "name": "MUSE AI 1B TOKENS ( BH 6H )", "price_vnd": 6_000, "regular_price_vnd": 6_000,
        "sale_qty": 0, "stock": 5, "max_quantity": 100, "description": ""}


class Clock:
    now = 1_000.0

    def __call__(self):
        return self.now


@pytest.fixture
def shop(repo):  # noqa: F811
    telegram, fat, tp = FakeTelegram(), FakeFatCat([dict(MAIN)]), FakeTP()
    tp.rows = [{"ref": "m1", "name": "MUSE AI 1B TOKEN (NW)", "description": "", "price_vnd": 9_000, "stock": 50},
               {"ref": "m2", "name": "MUSE AI 1B - GMAIL (W1D)", "description": "", "price_vnd": 12_000, "stock": 20},
               {"ref": "m3", "name": "MUSE AI 30B TOKENS (NW)", "description": "", "price_vnd": 9_500, "stock": 20}]
    bot = StoreBot(_settings(), repo, telegram, "test_store_bot",
                   fulfiller=Fulfiller(repo, fat, 200, [Supplier(TP, tp)]), executor=InlineExecutor())
    bot.standin.clock = Clock()
    bot.sync_upstream()
    bot.handle_update(_click(ADMIN, "spl:tp:on", "boss"))
    bot.fulfiller.set_markup(pricing.decode("v1000"), supplier=TP)
    for p in repo.list_products(include_inactive=True):
        if p.supplier == TP:
            repo.update_product(p.id, active=False, why="Claude lọc 25/12, chưa chọn")
        else:
            repo.update_product(p.id, active=True)
    _tick(bot)
    return bot, telegram, fat, tp


def _tick(bot, seconds=standin.STEADY_SEC):
    bot.swap_sold_out()
    bot.standin.clock.now += seconds
    bot.swap_sold_out()


def _id(bot, name):
    return next(p.id for p in bot.repo.list_products(include_inactive=True) if p.name == name)


def _shown(bot):
    return {p.name for p in bot.repo.list_products()}


def _stock(bot, fat, stock):
    fat.rows[0]["stock"] = stock
    bot.sync_upstream()


NW, GMAIL = "MUSE AI 1B TOKEN (NW)", "MUSE AI 1B - GMAIL (W1D)"


def test_nothing_opens_while_main_has_stock(shop):
    bot, *_ = shop
    assert _shown(bot) == {MAIN["name"]}


def test_opens_cheapest_same_goods_at_its_own_price_and_puts_it_away(shop):
    bot, telegram, fat, tp = shop
    _stock(bot, fat, 0)
    bot.swap_sold_out()
    assert _shown(bot) == {MAIN["name"]}  # vừa hết: chờ đủ 5 phút
    _tick(bot)
    assert _shown(bot) == {MAIN["name"], NW}
    other = bot.repo.get_product(_id(bot, NW))
    assert other.price > other.cost == 9_000
    bot.repo.adjust_balance(BUYER, 200_000, "test", "admin")
    bot.handle_update(_click(BUYER, f"bc:{other.id}:1:n1"))
    order = bot.repo.list_orders(BUYER, 1)[0]
    assert order.status == "done" and order.unit_price == other.price and tp.calls[0][0] == "m1"
    _stock(bot, fat, 5)
    _tick(bot)
    assert _shown(bot) == {MAIN["name"]}
    assert bot.repo.hidden_notes()[other.id] == "Claude lọc 25/12, chưa chọn"  # trả lại lý do cũ
    _stock(bot, fat, 0)
    _tick(bot)
    assert NW in _shown(bot)  # lần sau hết vẫn tự mở lại


def test_flicker_does_not_swap(shop):
    bot, _, fat, _ = shop
    for stock in (0, 5, 0, 5, 0):
        _stock(bot, fat, stock)
        bot.swap_sold_out()
        bot.standin.clock.now += 180
    assert _shown(bot) == {MAIN["name"]}


def test_next_source_when_standin_runs_out(shop):
    bot, _, fat, tp = shop
    _stock(bot, fat, 0)
    _tick(bot)
    tp.rows[0]["stock"] = 0
    bot.sync_extras()
    _tick(bot)
    assert _shown(bot) == {MAIN["name"], GMAIL}


def test_never_opens_what_admin_hid(shop):
    bot, _, fat, _ = shop
    bot.repo.update_product(_id(bot, NW), active=False)
    bot.repo.update_product(_id(bot, GMAIL), active=False, why="admin chọn để ẩn")
    _stock(bot, fat, 0)
    _tick(bot)
    assert _shown(bot) == {MAIN["name"]}


def test_needs_working_supplier_and_enough_funds(shop):
    bot, _, fat, tp = shop
    tp.funds = 5_000
    bot.sync_extras()
    _stock(bot, fat, 0)
    _tick(bot)
    assert _shown(bot) == {MAIN["name"]}
    tp.funds = 300_000
    bot.sync_extras()
    _tick(bot)
    assert NW in _shown(bot)


def test_too_expensive_is_not_opened(shop):
    bot, _, fat, tp = shop
    for row in tp.rows:
        row["price_vnd"] = 60_000
    bot.sync_extras()
    _stock(bot, fat, 0)
    _tick(bot)
    assert _shown(bot) == {MAIN["name"]}


def test_keep_and_refuse_buttons(shop):
    bot, telegram, fat, _ = shop
    nw = _id(bot, NW)
    _stock(bot, fat, 0)
    _tick(bot)
    bot.handle_update(_click(BUYER, f"sti:{nw}:n"))
    assert NW in _shown(bot)  # khách không bấm được nút của admin
    bot.handle_update(_click(ADMIN, f"sti:{nw}:k", "boss"))
    _stock(bot, fat, 5)
    _tick(bot)
    assert NW in _shown(bot)  # giữ bán luôn
    bot.repo.update_product(nw, active=False, why="Claude lọc 25/12, chưa chọn")
    _stock(bot, fat, 0)
    _tick(bot)
    bot.handle_update(_click(ADMIN, f"sti:{nw}:n", "boss"))
    _tick(bot)
    assert NW not in _shown(bot) and GMAIL in _shown(bot)


def test_not_put_away_while_customer_is_paying(shop):
    bot, _, fat, _ = shop
    _stock(bot, fat, 0)
    _tick(bot)
    products, why = bot.repo.list_products(include_inactive=True), bot.repo.hidden_notes()
    nw = _id(bot, NW)
    main = next(p for p in products if p.supplier == FATCAT)
    _stock(bot, fat, 5)
    products = bot.repo.list_products(include_inactive=True)
    usable = bot.repo.working_suppliers()
    assert standin.plan(products, {nw}, {main.id}, why, usable, busy={nw}).closes == []
    assert [p.id for p in standin.plan(products, {nw}, {main.id}, why, usable).closes] == [nw]


def test_sold_out_page_points_to_the_other_item(shop):
    bot, telegram, fat, _ = shop
    _stock(bot, fat, 0)
    _tick(bot)
    bot.handle_update(_click(BUYER, f"p:{_id(bot, MAIN['name'])}"))
    assert f"p:{_id(bot, NW)}" in str(telegram.edits[-1])


@pytest.mark.parametrize("a, b, gap", [
    ("MUSE AI 30B TOKENS ( BH 6H )", "Muse AI 31B Tokens (NW)", 31 / 30),
    ("MUSE AI 4B TOKENS (BH 6H)", "MUSE AI 1B TOKEN (NW)", 4),
    ("MUSE AI 1B TOKEN (NW)", "MUSE AI 30B TOKENS ( BH 6H )", None),  # lệch quá xa
    ("MUSE AI 30B TOKENS ( BH 6H )", "🔥Muse AI 100 video 1 tháng BHF", None),  # token và video
    ("MUSE AI TK TRẮNG ( CHƯA REDEEM MÃ ) (BH 6H)", "MUSE AI 1B TOKEN (NW)", None),
    ("CHATGPT PLUS 1M (FW)", "CHATGPT PLUS 1M BHF", None),  # không có dung lượng
    ("API Claude 100$ 30D", "API Claude 50$ 30D", 2),
    ("API Claude 100$ 30D", "API Claude 50$ 7D", None),  # khác thời hạn
])
def test_size_gap(a, b, gap):
    assert fill.size_gap(a, b) == (pytest.approx(gap) if gap else None)


def test_ty_is_billion():
    assert fill.same_goods("MUSE AI - 1 Tỷ TOKEN đuôi GMAIL - BH 6H", "MUSE AI 1B - GMAIL (W1D)")


def test_instead_prefers_same_goods_then_nearest_size(shop):
    bot, telegram, fat, tp = shop
    big = _id(bot, "MUSE AI 30B TOKENS (NW)")
    bot.repo.update_product(big, name="MUSE AI 2B TOKENS (NW)", active=True)
    _stock(bot, fat, 0)
    main = _id(bot, MAIN["name"])
    bot.handle_update(_click(BUYER, f"p:{main}"))
    assert f"p:{big}" in str(telegram.edits[-1])  # chưa có món cùng cỡ: mời gói gần nhất
    _tick(bot)
    bot.handle_update(_click(BUYER, f"p:{main}"))
    assert f"p:{_id(bot, NW)}" in str(telegram.edits[-1]) and f"p:{big}" not in str(telegram.edits[-1])


def test_stopped_item_still_points_to_another(shop):
    bot, telegram, fat, _ = shop
    _stock(bot, fat, 0)
    _tick(bot)
    main = _id(bot, MAIN["name"])
    bot.repo.update_product(main, active=False)
    bot.handle_update(_click(BUYER, f"p:{main}"))
    assert "hiện không bán" in str(telegram.edits[-1]) and f"p:{_id(bot, NW)}" in str(telegram.edits[-1])

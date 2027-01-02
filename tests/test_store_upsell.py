"""PLAN-292: giao xong món rẻ thì gắn một nút mời một món giá trị, không gửi thêm tin."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from store import upsell
from store.bot import StoreBot
from store.fulfill import Fulfiller
from tests.test_store_bot import ADMIN, BUYER, FakeFatCat, FakeTelegram, InlineExecutor, _click, _settings, repo  # noqa: F401


def _row(pid, name, price, stock=5):
    return {"id": pid, "name": name, "price_vnd": price, "regular_price_vnd": price, "sale_qty": 0, "stock": stock,
            "max_quantity": 100, "description": ""}


ROWS = [_row(1, "MUSE AI 1B TOKENS (BH 6H)", 3_000, 99), _row(2, "Capcut Pro 1M (FW)", 50_000),
        _row(3, "Chat GPT Plus 30D (BHF)", 150_000), _row(4, "Netflix 4K Private 1M", 60_000),
        _row(5, "500$ API CLAUDE 30D (FW)", 400_000)]


@pytest.fixture
def shop(repo):  # noqa: F811
    telegram, fat = FakeTelegram(), FakeFatCat(ROWS)
    bot = StoreBot(_settings(), repo, telegram, "test_store_bot", fulfiller=Fulfiller(repo, fat, 1_000), executor=InlineExecutor())
    bot.sync_upstream()
    for p in repo.list_products(include_inactive=True):
        repo.update_product(p.id, active=True, price=p.cost + 10_000 if p.cost > 40_000 else None)
    repo.adjust_balance(BUYER, 900_000, "test", "admin")
    bot.now = datetime.now(timezone.utc)
    bot.upsell.clock = lambda: bot.now
    return bot, telegram


def _id(bot, word):
    return next(p.id for p in bot.repo.list_products(include_inactive=True) if word in p.name)


def _buy(bot, word, nonce, user=BUYER):
    bot.handle_update(_click(user, f"bc:{_id(bot, word)}:1:{nonce}"))
    return bot.repo.get_order(bot.repo.list_orders(user, 1)[0].id)


def _offered(bot, order):
    row = bot.upsell._log().get(order.id)
    return row and bot.repo.get_product(row["product"]).name


def _sell_to_other(bot, word):
    bot.handle_update(_click(777, "home"))  # tạo khách
    bot.repo.adjust_balance(777, 900_000, "test", "admin")
    return _buy(bot, word, f"o-{word}", 777)


def test_button_sits_on_the_goods_message_and_opens_a_new_one(shop):
    bot, telegram = shop
    before = len(telegram.sent)
    order = _buy(bot, "MUSE", "n1")
    assert order.status == "done"
    goods = [m for m in telegram.sent[before:] if f"up:{order.id}" in str(m[2])]
    assert len(goods) == 1 and order.items[0] in goods[0][1]  # nằm trên chính tin chứa hàng
    edits, sent = len(telegram.edits), len(telegram.sent)
    bot.handle_update(_click(BUYER, f"up:{order.id}"))
    assert len(telegram.edits) == edits and len(telegram.sent) == sent + 1  # tin chứa hàng không bị sửa đè
    assert "open" in bot.upsell._log()[order.id]


def test_best_seller_first_then_another_one_next_day(shop):
    bot, _ = shop
    _sell_to_other(bot, "GPT")
    _sell_to_other(bot, "Netflix")
    first = _offered(bot, _buy(bot, "MUSE", "n1"))
    assert first == "Chat GPT Plus 30D (BHF)"  # bán bằng nhau thì món lãi hơn / xếp trước
    assert _offered(bot, _buy(bot, "MUSE", "n2")) is None  # trong 24 giờ: thôi
    bot.now += timedelta(hours=25)
    assert _offered(bot, _buy(bot, "MUSE", "n3")) == "Netflix 4K Private 1M"
    bot.now += timedelta(hours=25)
    assert _offered(bot, _buy(bot, "MUSE", "n4")) == first  # hết vòng thì quay lại, không mời món chưa ai mua


def test_not_offered_after_big_order_or_what_customer_already_has(shop):
    bot, _ = shop
    assert _offered(bot, _buy(bot, "Capcut", "n1")) is None
    _sell_to_other(bot, "GPT")
    assert _offered(bot, _buy(bot, "MUSE", "n2")) == "Chat GPT Plus 30D (BHF)"  # CapCut đang dùng thì không mời


def test_choose_prefers_source_with_money_and_skips_expensive(shop):
    bot, _ = shop
    products = bot.repo.list_products()
    sold = {p.name: 1 for p in products}
    pick = lambda funds: upsell.choose(products, sold, [], {}, {"fatcat": funds}).name  # noqa: E731
    assert pick(None) == pick(900_000) == pick(0)  # không món nào đủ ví thì vẫn mời món đứng đầu
    assert pick(70_000) in {"Capcut Pro 1M (FW)", "Netflix 4K Private 1M"}
    assert upsell.choose(products, sold, [], {}, {}) is None  # nguồn đang hỏng
    assert "500$" not in pick(None)


def test_admin_switch(shop):
    bot, telegram = shop
    bot.handle_update(_click(BUYER, "aups"))
    assert bot.upsell.on
    bot.handle_update(_click(ADMIN, "aups", "boss"))
    assert not bot.upsell.on and "đang tắt" in telegram.edits[-1][2]
    assert _offered(bot, _buy(bot, "MUSE", "n1")) is None
    bot.handle_update(_click(ADMIN, "aups", "boss"))
    assert bot.upsell.on


def test_goods_still_delivered_when_offer_breaks(shop, monkeypatch):
    bot, telegram = shop
    monkeypatch.setattr(bot.upsell, "offer", lambda *a: 1 / 0)
    order = _buy(bot, "MUSE", "n1")
    assert any(order.items[0] in m[1] for m in telegram.sent)


def test_other_user_cannot_open(shop):
    bot, _ = shop
    order = _buy(bot, "MUSE", "n1")
    bot.handle_update(_click(777, f"up:{order.id}"))
    bot.handle_update(_click(BUYER, "up:999"))
    assert "open" not in bot.upsell._log()[order.id]


def test_report_once_after_14_days(shop):
    bot, telegram = shop
    order = _buy(bot, "MUSE", "n1")
    target = bot.repo.get_product(bot.upsell._log()[order.id]["product"])
    bot.handle_update(_click(BUYER, f"up:{order.id}"))
    _buy(bot, target.name, "n2")
    bot.report_upsell()
    assert not any("KẾT QUẢ MỜI" in m[1] for m in telegram.sent)
    bot.now += timedelta(days=14, minutes=1)
    bot.report_upsell()
    bot.report_upsell()
    texts = [m[1] for m in telegram.sent if "KẾT QUẢ MỜI" in m[1]]
    assert len(texts) == 1
    assert "<b>1</b> lần, 1 khách" in texts[0] and "trong 7 ngày: <b>1</b> đơn, lãi <b>10.000đ</b>" in texts[0]

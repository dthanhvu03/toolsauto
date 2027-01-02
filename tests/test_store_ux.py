"""PLAN-293: khách gõ tên món là ra món, hẹn báo khi có hàng, mã hết hạn có nút lấy lại, tên món dễ đọc."""

from __future__ import annotations

from dataclasses import replace

import pytest

from store import messages as msg
from store import waitlist
from store.bot import StoreBot
from store.fulfill import Fulfiller
from tests.test_store_bot import ADMIN, BUYER, FakeFatCat, FakeTelegram, InlineExecutor, _click, _settings, repo  # noqa: F401


def _row(pid, name, price, stock=5):
    return {"id": pid, "name": name, "price_vnd": price, "regular_price_vnd": price, "sale_qty": 0, "stock": stock,
            "max_quantity": 100, "description": "Bước 1: đăng nhập"}


def _rows():
    return [_row(1, "MUSE AI 1B TOKENS (BH 6H)", 3_000, 0), _row(2, "Capcut Pro 1M (FW)", 50_000),
            _row(3, "❤️ChatGPT Plus Có Email 1 tháng BHF", 200_000), _row(4, "❤️ChatGPT Plus Có Email 1 tháng BH 20D", 220_000),
            _row(5, "Gmail Việt Cổ", 40_000), _row(6, "Proxy V4 US (NW)", 5_000)]


@pytest.fixture
def shop(repo):  # noqa: F811
    telegram, fat = FakeTelegram(), FakeFatCat(_rows())
    bot = StoreBot(_settings(), repo, telegram, "test_store_bot", fulfiller=Fulfiller(repo, fat, 1_000), executor=InlineExecutor())
    bot.sync_upstream()
    for p in repo.list_products(include_inactive=True):
        repo.update_product(p.id, active=True)
    bot.handle_update(_click(BUYER, "home"))
    return bot, telegram, fat


def _id(bot, word):
    return next(p.id for p in bot.repo.list_products(include_inactive=True) if word in p.name)


def _say(bot, text, user=BUYER):
    bot.handle_update({"message": {"chat": {"id": user, "type": "private"}, "from": {"id": user, "username": "khach"}, "message_id": 1,
                                   "text": text}})


@pytest.mark.parametrize("text, names, exact", [
    ("capcut", ["Capcut"], True), ("cap cut pro giá bao nhiêu shop", ["Capcut"], True), ("chat gpt", ["BHF", "20D"], True),
    ("capcut đăng nhập sao vậy", ["Capcut"], False), ("proxy việt", ["Proxy"], False),
    ("ok", [], False), ("shop ơi cho hỏi", [], False), ("bảo hành bao lâu", [], False), ("1", [], False),
])
def test_search(shop, text, names, exact):
    found, hit = msg.search(shop[0].repo.list_products(), text)
    assert hit is exact and len(found) == len(names)
    assert all(word in p.name for word, p in zip(names, found))


def test_typing_a_name_shows_items_even_on_a_product_page(shop):
    bot, telegram, _ = shop
    _say(bot, "capcut")
    assert f"p:{_id(bot, 'Capcut')}" in str(telegram.sent[-1]) and "1 món" in telegram.sent[-1][1]
    bot.handle_update(_click(BUYER, f"p:{_id(bot, 'Proxy')}"))  # bot đang chờ ngầm số lượng
    _say(bot, "chatgpt")
    assert "2 món" in telegram.sent[-1][1]
    bot.handle_update(_click(BUYER, "top"))  # bot đang chờ ngầm số tiền
    _say(bot, "capcut")
    assert "1 món" in telegram.sent[-1][1]


def test_question_goes_to_ai_with_item_buttons(shop):
    bot, telegram, _ = shop
    bot.chat_ai_enabled = True
    bot.chat_generate = lambda prompt: ("Bạn đăng nhập theo hướng dẫn nhé.", None)
    _say(bot, "capcut đăng nhập sao vậy")
    assert any(f"p:{_id(bot, 'Capcut')}" in str(m[2]) for m in telegram.sent[-2:])


def test_same_name_items_show_warranty(shop):
    bot, telegram, _ = shop
    bot.handle_update(_click(BUYER, "shop"))
    text = str(telegram.edits[-1])
    assert "BH full" in text and "BH 20 ngày" in text and "❤" not in text
    assert "không BH" not in text  # món không trùng tên thì nút giữ nguyên


def test_wait_for_stock_tells_once(shop):
    bot, telegram, fat = shop
    muse = _id(bot, "MUSE")
    bot.handle_update(_click(BUYER, f"p:{muse}"))
    assert f"wt:{muse}" in str(telegram.edits[-1]) and "Bước 1" not in telegram.edits[-1][2]
    bot.handle_update(_click(BUYER, f"wt:{muse}"))
    assert telegram.answers[-1] == (msg.WAIT_SAVED, True) and msg.WAITING_BUTTON in str(telegram.edits[-1])
    bot.sync_upstream()
    assert telegram.broadcasts == []  # chưa có hàng
    fat.rows[0]["stock"] = 9
    bot.sync_upstream()
    mine = [m for m in telegram.broadcasts if m[0] == BUYER]
    assert len(mine) == 1 and "hẹn đã có hàng" in mine[0][1]  # không kèm tin «hàng mới» chung
    bot.sync_upstream()
    assert len([m for m in telegram.broadcasts if m[0] == BUYER]) == 1 and waitlist.by_product(bot.repo) == {}


def test_wait_toggle_off_and_hidden_item(shop):
    bot, telegram, _ = shop
    muse = _id(bot, "MUSE")
    bot.handle_update(_click(BUYER, f"wt:{muse}"))
    bot.handle_update(_click(BUYER, f"wt:{muse}"))
    assert waitlist.by_product(bot.repo) == {}
    bot.repo.update_product(muse, active=False)
    bot.handle_update(_click(BUYER, f"wt:{muse}"))
    assert waitlist.by_product(bot.repo) == {} and "không bán" in telegram.answers[-1][0]


def test_waiter_kept_when_telegram_fails(shop, monkeypatch):
    bot, telegram, fat = shop
    muse = _id(bot, "MUSE")
    bot.handle_update(_click(BUYER, f"wt:{muse}"))
    fat.rows[0]["stock"] = 9
    monkeypatch.setattr(telegram, "send_broadcast", lambda *a, **k: ("retry", 0))
    bot.fulfiller.sync()
    bot.tell_waiters()
    assert waitlist.by_product(bot.repo) == {muse: [BUYER]}


def test_expired_code_has_a_button_to_get_a_new_one(shop):
    bot, telegram, _ = shop
    capcut = _id(bot, "Capcut")
    bot.handle_update(_click(BUYER, f"bq:{capcut}:2"))
    bot.on_topup_expired(bot.repo.pending_topups()[0])
    text, markup = telegram.sent[-1][1], telegram.sent[-1][2]
    assert "Lấy mã mới" in text and f"q:{capcut}:2" in str(markup)


def test_order_uses_readable_name_and_warranty(shop):
    bot, telegram, _ = shop
    bot.repo.adjust_balance(BUYER, 100_000, "test", "admin")
    bot.handle_update(_click(BUYER, f"bc:{_id(bot, 'Proxy')}:1:n1"))
    order = bot.repo.list_orders(BUYER, 1)[0]
    order = bot.repo.get_order(order.id)
    assert "(NW)" not in msg.order_items(order) and "Bảo hành: không có" in msg.order_items(order)
    assert "(NW)" not in msg.order_button(order, mine=True) and "(NW)" in msg.order_button(order)
    assert order.items[0] in msg.order_items(replace(order))

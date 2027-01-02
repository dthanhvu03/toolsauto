"""PLAN-295: admin mua hộ khách. Đơn tính là của khách, có tin gửi khách, tìm lại theo tên / Zalo."""

from __future__ import annotations

import pytest

from store import messages as msg
from store.bot import StoreBot
from tests.test_store_bot import ADMIN, BUYER, FakeTelegram, InlineExecutor, _click, _private, _settings, repo  # noqa: F401


@pytest.fixture
def shop(repo):  # noqa: F811
    telegram = FakeTelegram()
    bot = StoreBot(_settings(), repo, telegram, "test_store_bot", executor=InlineExecutor())
    pid = repo.add_product("MUSE AI 1B TOKENS (BH 6H)", 4_600, "Hướng dẫn: đăng nhập muse.ai bằng <mail>")
    repo.add_stock(pid, [f"acc{i}@x.vn|pa<ss{i}" for i in range(20)])
    for user in (ADMIN, BUYER):
        repo.adjust_balance(user, 500_000, "test", "admin")
    return bot, telegram, pid


def _buy(bot, pid, user=ADMIN, qty=1, nonce="n1"):
    bot.handle_update(_click(user, f"bc:{pid}:{qty}:{nonce}"))
    return bot.repo.get_order(bot.repo.list_orders(user, 1)[0].id)


def _mark(bot, order, name="Lan  0909 123 456"):
    bot.handle_update(_click(ADMIN, f"frc:{order.id}"))
    bot.handle_update(_private(ADMIN, name))


def test_only_admin_sees_the_button_under_the_goods(shop):
    bot, telegram, pid = shop
    order = _buy(bot, pid)
    goods = [m for m in telegram.sent if order.items[0].split("|")[0] in m[1]]
    assert f"frc:{order.id}" in str(goods[-1][2])
    before = len(telegram.sent)
    theirs = _buy(bot, pid, BUYER)
    assert "frc:" not in str(telegram.sent[before:])
    bot.handle_update(_click(BUYER, f"frc:{theirs.id}:s"))  # khách tự bịa nút
    bot.handle_update(_click(ADMIN, f"frc:{theirs.id}:s"))  # đơn khách tự mua: không đánh dấu
    assert bot.repo.get_order(theirs.id).for_customer is None


def test_named_order_gives_one_message_to_copy(shop):
    bot, telegram, pid = shop
    order = _buy(bot, pid, qty=2)
    edits = len(telegram.edits)
    _mark(bot, order)
    assert len(telegram.edits) == edits  # tin chứa hàng không bị sửa đè
    assert bot.repo.get_order(order.id).for_customer == "Lan 0909 123 456"
    text = telegram.sent[-1][1]
    assert text.startswith("<pre>") and text.endswith("</pre>") and order.ref in text
    assert all(msg.esc(item) in text for item in order.items)
    assert "× 2" in text and "6 giờ" in text and "&lt;mail&gt;" in text
    assert "4.600" not in text and "bot" not in text.lower()
    bot.handle_update(_private(ADMIN, "xin chào"))  # gõ tiếp không đè tên khách
    assert bot.repo.get_order(order.id).for_customer == "Lan 0909 123 456"


def test_long_order_goes_as_a_file(shop):
    bot, telegram, pid = shop
    bot.repo.add_stock(pid, ["x" * 1_500 + str(i) for i in range(3)])
    with bot.repo._tx() as conn:
        conn.execute("UPDATE stock_items SET status = 'removed' WHERE content LIKE 'acc%'")
    order = _buy(bot, pid, qty=3)
    files = len(telegram.documents)
    bot.handle_update(_click(ADMIN, f"frc:{order.id}:s"))
    assert len(telegram.documents) == files + 1
    assert bot.repo.get_order(order.id).for_customer == msg.FOR_CUSTOMER_NONAME


def test_reports_count_it_as_a_customer_order(shop):
    bot, _, pid = shop
    repo, admins = bot.repo, (ADMIN,)  # noqa: F811
    _buy(bot, pid, BUYER)
    order = _buy(bot, pid, qty=3, nonce="n2")
    with repo._tx() as conn:
        conn.execute("UPDATE orders SET unit_cost = 3000")

    def seen():
        cash, stats = repo.cashflow(7, admins=admins), repo.stats(admins)
        assert cash["total"]["revenue"] == stats["revenue_7d"] == cash["retail"]["revenue"]
        assert cash["total"]["profit"] == stats["profit_7d"]
        return (stats["orders_7d"], stats["revenue_7d"], cash["admin"]["orders"], cash["admin"]["revenue"],
                repo.sales_by_product(30, exclude=admins)[pid][0], cash["total"]["handed"])

    own = seen()
    assert own == (1, 4_600, 1, order.total, 1, 0)
    _mark(bot, order)
    assert seen() == (2, 4_600 + order.total, 0, 0, 4, order.total)
    report = msg.admin_cashflow(repo.cashflow(7, admins=admins))
    assert "Khách trả qua anh" in report and "Anh tự mua (1 đơn)" not in report
    bot.handle_update(_click(ADMIN, f"frc:{order.id}:x"))
    assert seen() == own
    assert "Khách trả qua anh" not in msg.admin_cashflow(repo.cashflow(7, admins=admins))


@pytest.mark.parametrize("text", ["lan", "LÂN", "0909123456", "0909.123.456", "909 123"])
def test_found_again_by_name_or_phone(shop, text):
    bot, telegram, pid = shop
    order = _buy(bot, pid)
    _mark(bot, order, "Lân 0909 123 456")
    _buy(bot, pid, nonce="n2")
    assert [r.order.id for r in bot.repo.find_orders(text)] == [order.id]
    bot.handle_update(_click(ADMIN, "aof"))
    bot.handle_update(_private(ADMIN, text))
    assert "mua hộ <b>Lân 0909 123 456</b>" in telegram.sent[-1][1] and "admin tự mua" not in telegram.sent[-1][1]


def test_short_number_is_still_an_order_number(shop):
    bot, _, pid = shop
    _mark(bot, _buy(bot, pid), "0909 888 777")
    assert bot.repo.find_orders("77") == []


def test_old_order_can_be_marked_from_the_order_list(shop):
    bot, telegram, pid = shop
    order = _buy(bot, pid)
    bot.handle_update(_click(ADMIN, f"odv:{order.id}:a:0"))
    assert f"frc:{order.id}" in str(telegram.edits[-1])
    _mark(bot, order)
    bot.handle_update(_click(ADMIN, "odl:a:0"))
    assert "🤝 Lan 0909 123 456" in str(telegram.edits[-1]) and "(admin)" not in str(telegram.edits[-1])

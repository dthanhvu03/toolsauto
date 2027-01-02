"""PLAN-270: «Đơn của shop» — admin xem đơn của mọi khách, kèm vốn và lời từng đơn; chỉ đọc."""

from __future__ import annotations

from store.screens.common import ORDER_PAGE
from store.suppliers import funds_key
from store.suppliers import FATCAT
from tests.test_store_bot import ADMIN, BUYER, _click, repo  # noqa: F401
from tests.test_store_promo import _buttons, _last, sale  # noqa: F401
from tests.test_store_reserve import _drop, _goods, shop  # noqa: F401


def _open(bot, telegram, data, who=ADMIN):
    bot.handle_update(_click(who, data, "boss" if who == ADMIN else "khach"))
    return _last(telegram, who)


def test_admin_home_opens_every_customers_orders(shop):  # noqa: F811
    bot, telegram, _, folder, muse = shop
    _drop(folder, "MUSE AI 4B TOKENS_x3_8e462381.txt", _goods(3))
    bot.check_reserve()
    order = bot.repo.buy(BUYER, muse, 2)
    bot.repo.set_state(funds_key(FATCAT), "0")  # trang đầu Quản lý cần biết số dư ví nguồn
    assert "odl:a:0" in _buttons(_open(bot, telegram, "adm")[1])

    text, markup = _open(bot, telegram, "odl:a:0")
    assert f"{order.ref}</b>" in text and "5.800đ" in text and "lời 4.000đ" in text  # 2 × 2.900 − 2 × 900
    assert f"odv:{order.id}:a:0" in _buttons(markup)

    text, markup = _open(bot, telegram, f"odv:{order.id}:a:0")
    assert f"{order.ref}</b> · #{order.id} ·" in text and "Vốn 1.800đ" in text and "lời 4.000đ" in text and "kho dự trữ" in text and str(BUYER) in text
    assert not any(item in text for item in _goods(3))  # không lộ nội dung tài khoản
    assert {f"odl:a:0:{BUYER}", "odl:a:0"} <= set(_buttons(markup))


def test_customer_cannot_open(sale):  # noqa: F811
    bot, telegram, _, pid = sale
    order = bot.repo.buy(BUYER, pid, 1)
    for data in ("odl:a:0", f"odv:{order.id}:a:0"):
        before = len(telegram.edits) + len(telegram.sent)
        bot.handle_update(_click(BUYER, data))
        assert telegram.answers[-1][0] == "Không có quyền." and len(telegram.edits) + len(telegram.sent) == before


def test_groups_pages_and_one_customer(sale):  # noqa: F811
    bot, telegram, _, pid = sale
    bot.repo.adjust_balance(ADMIN, 50_000, "test", "admin")
    ids = [bot.repo.buy(BUYER, pid, 1).id for _ in range(ORDER_PAGE + 1)]
    mine = bot.repo.buy(ADMIN, pid, 1).id

    def ref(order_id):
        return bot.repo.get_order(order_id).ref

    with bot.repo._tx() as conn:
        conn.execute("UPDATE orders SET status = 'done'")
        conn.execute("UPDATE orders SET status = 'failed', refunded = total WHERE id = ?", (ids[0],))
        conn.execute("UPDATE orders SET status = 'pending' WHERE id = ?", (ids[1],))
    assert bot.repo.order_counts() == {"a": ORDER_PAGE + 2, "d": ORDER_PAGE, "w": 1, "f": 1}
    assert bot.repo.order_counts(ADMIN) == {"a": 1, "d": 1, "w": 0, "f": 0}

    text, markup = _open(bot, telegram, "odl:a:0")
    assert "trang 1/2" in text and "odl:a:1" in _buttons(markup) and "(admin)" in text
    text, markup = _open(bot, telegram, "odl:a:99")  # trang quá cuối (nút trên tin cũ) → trang cuối
    assert "trang 2/2" in text and f"{ref(ids[0])}<" in text and "odl:a:0" in _buttons(markup)
    text, _ = _open(bot, telegram, "odl:f:0")
    assert f"{ref(ids[0])}<" in text and "đã hoàn tiền" in text and "lời" not in text
    text, _ = _open(bot, telegram, "odl:w:0")
    assert f"{ref(ids[1])}<" in text and "đang lấy hàng" in text and "lời" not in text

    text, markup = _open(bot, telegram, f"odl:a:0:{ADMIN}")
    assert f"{ref(mine)}<" in text and f"{ref(ids[-1])}<" not in text and f"odv:{mine}:a:0:{ADMIN}" in _buttons(markup)
    assert f"odl:a:0:{ADMIN}" in _buttons(_open(bot, telegram, f"odv:{mine}:a:0:{ADMIN}")[1])  # quay lại đúng khách


def test_profit_matches_cashflow_and_unknown_cost_is_not_profit(sale):  # noqa: F811
    bot, telegram, _, pid = sale
    order = bot.repo.buy(BUYER, pid, 1)
    with bot.repo._tx() as conn:
        conn.execute("UPDATE orders SET status = 'done', unit_cost = 900 WHERE id = ?", (order.id,))
        conn.execute("DELETE FROM order_items WHERE order_id = ?", (order.id,))
        conn.execute("INSERT INTO order_items(order_id, content) VALUES (?, 'x')", (order.id,))
    bot.repo.add_expense(500, "bù khách", "admin", order.id)
    row = bot.repo.sold_order(order.id)
    assert (row.spent, row.profit) == (1_400, 1_500) and row.profit == bot.repo.stats([ADMIN])["profit_today"]

    with bot.repo._tx() as conn:
        conn.execute("DELETE FROM expenses")
        conn.execute("UPDATE orders SET unit_cost = NULL WHERE id = ?", (order.id,))
    assert bot.repo.sold_order(order.id).profit is None
    assert "chưa ghi vốn" in _open(bot, telegram, f"odv:{order.id}:a:0")[0]


def test_open_shop_order_links_to_its_work_screen(sale):  # noqa: F811
    bot, telegram, _, pid = sale
    order = bot.repo.buy(BUYER, pid, 1)
    with bot.repo._tx() as conn:
        conn.execute("UPDATE orders SET status = 'made' WHERE id = ?", (order.id,))
    text, markup = _open(bot, telegram, f"odv:{order.id}:w:0")
    assert "chờ khách trả" in text and {f"a:oi:{order.id}", "odl:w:0"} <= set(_buttons(markup))
    bot.handle_update(_click(ADMIN, "odv:99999:a:0", "boss"))
    assert telegram.answers[-1][0] == "Không tìm thấy đơn."

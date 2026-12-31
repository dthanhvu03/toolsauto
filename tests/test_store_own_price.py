"""PLAN-282: giá riêng cho một khách, mã giảm giá chỉ cho một món, và không chuyển đơn sang nguồn bán lỗ."""

from __future__ import annotations

import pytest

from store.db import StoreError, funds_key
from store.suppliers import FATCAT, TP
from store.upstream import REJECTED, BuyResult
from tests.test_store_bot import ADMIN, BUYER, _click, repo  # noqa: F401
from tests.test_store_fill import linked, shop  # noqa: F401
from tests.test_store_promo import _buttons, _last, _type

OTHER = 777


@pytest.fixture
def goods(linked):  # noqa: F811
    """Như gói 500$: món chính vốn 200k bán 220k, nguồn dự phòng vốn 165k; cả hai ví đều đủ tiền."""
    bot, telegram, fat, tp, main, backup = linked
    with bot.repo._tx() as conn:
        conn.execute("UPDATE products SET price = 220000, upstream_cost = 200000, upstream_stock = 50 WHERE id = ?", (main.id,))
        conn.execute("UPDATE products SET upstream_cost = 165000, upstream_stock = 50 WHERE id = ?", (backup.id,))
    _funds(bot, 1_000_000, 1_000_000)
    bot.repo.touch_user(OTHER, "khac", "Khac")
    for uid in (BUYER, OTHER):
        bot.repo.adjust_balance(uid, 1_000_000, "test", "admin")
    telegram.sent.clear()
    return bot, telegram, main.id, backup.id


def _do(goods, user_id, data=None, text=None):
    """Bấm nút / gõ chữ rồi trả (chữ, nút) của màn mới hiện ra."""
    bot, telegram = goods[:2]
    telegram.sent.clear()
    telegram.edits.clear()
    name = "boss" if user_id == ADMIN else "khach"
    bot.handle_update(_click(user_id, data, name) if data else _type(user_id, text, name))
    return _last(telegram, user_id)


def _funds(bot, fatcat, tp):
    bot.repo.set_state(funds_key(FATCAT), str(fatcat))
    bot.repo.set_state(funds_key(TP), str(tp))


def _stock(bot, pid, stock):
    with bot.repo._tx() as conn:
        conn.execute("UPDATE products SET upstream_stock = ? WHERE id = ?", (stock, pid))


def _row(bot, order_id):
    with bot.repo._read() as conn:
        return dict(conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone())


def test_only_that_customer_sees_and_pays_the_price(goods):
    bot, telegram, pid, backup = goods
    bot.repo.set_own_price(BUYER, pid, 175_000, once=False)
    buyer, other = bot.repo.get_user(BUYER), bot.repo.get_user(OTHER)
    assert bot.product_for(buyer, pid).price == 175_000 and bot.product_for(other, pid).price == 220_000
    assert {p.id: p.price for p in bot.shop_products(buyer)}[pid] == 175_000
    bot.handle_update(_click(BUYER, f"p:{pid}"))
    assert "Giá riêng của bạn: <b>175.000đ</b>" in _last(telegram, BUYER)[0]
    bot.handle_update(_click(BUYER, f"q:{pid}:1"))
    assert "175.000đ" in _last(telegram, BUYER)[0] and any(b.startswith(f"bc:{pid}:1:") and b.endswith(":175000")
                                                             for b in _buttons(_last(telegram, BUYER)[1]))
    order = bot.repo.buy(BUYER, pid, 1)
    assert (order.total, _row(bot, order.id)["product_id"]) == (175_000, backup)
    assert bot.repo.buy(OTHER, pid, 1).total == 220_000
    assert bot.repo.buy(BUYER, pid, 1, source="api").total == 220_000  # khoá API đại lý không dùng giá riêng


def test_one_order_price_ends_after_a_good_order_only(goods):
    bot, _, pid, _ = goods
    bot.repo.set_own_price(BUYER, pid, 175_000, once=True)
    failed = bot.repo.buy(BUYER, pid, 1)
    assert bot.repo.own_price(BUYER, pid) is None
    bot.repo.fail_upstream(failed.id, "hỏng")
    assert bot.repo.own_price(BUYER, pid).price == 175_000  # đơn hỏng, đã hoàn tiền: khách dùng lại được
    assert [bot.repo.buy(BUYER, pid, 1).total for _ in range(2)] == [175_000, 220_000]


def test_price_is_kept_while_the_cheap_wallet_is_short(goods):
    bot, _, pid, backup = goods
    _funds(bot, 1_000_000, 0)  # ví nguồn rẻ thiếu, ví nguồn đắt đủ
    bot.repo.set_own_price(BUYER, pid, 175_000, once=False)
    order = bot.repo.buy(BUYER, pid, 1)
    assert (order.total, order.waiting_funds, _row(bot, order.id)["product_id"]) == (175_000, True, backup)
    assert bot.repo.rescue_waiting() == []  # không tự chuyển sang nguồn vốn 200k
    assert _row(bot, order.id)["unit_cost"] == 165_000
    plain = bot.repo.buy(OTHER, pid, 1)  # khách trả giá thường: vẫn lấy ngay ở nguồn đủ ví như trước
    assert (_row(bot, plain.id)["product_id"], plain.waiting_funds) == (pid, False)


def test_never_sold_below_cost_when_only_the_dear_source_is_left(goods):
    bot, _, pid, backup = goods
    bot.repo.set_own_price(BUYER, pid, 175_000, once=False)
    _stock(bot, backup, 0)
    assert bot.product_for(bot.repo.get_user(BUYER), pid).price == 200_000
    assert bot.repo.buy(BUYER, pid, 1).total == 200_000


def test_rejected_cheap_order_is_refunded_instead_of_bought_at_a_loss(goods):
    bot, _, pid, _ = goods
    tp = bot.fulfiller._client(TP)
    tp.funds, tp.result = 1_000_000, BuyResult(REJECTED, status_code=409, message="hết hàng")
    bot.repo.set_own_price(BUYER, pid, 175_000, once=False)
    before = bot.repo.get_user(BUYER).balance
    order = bot.repo.buy(BUYER, pid, 1)
    done, _, _ = bot.fulfiller.attempt(order.id)
    assert done.status == "failed" and bot.repo.get_user(BUYER).balance == before
    plain = bot.repo.buy(OTHER, pid, 1)  # khách trả đủ giá thường: vẫn chuyển sang nguồn kia như trước
    assert bot.repo.switch_source(plain.id, "TP từ chối") is True and _row(bot, plain.id)["unit_cost"] == 200_000


def test_qr_locks_the_own_price(goods):
    bot, _, pid, backup = goods
    bot.repo.set_own_price(BUYER, pid, 175_000, once=True)
    order = bot.repo.buy(BUYER, pid, 1, locked_unit_price=175_000)
    assert (order.total, _row(bot, order.id)["product_id"]) == (175_000, backup)


def test_admin_sets_tells_and_removes_the_price(goods):
    bot, telegram, pid, _ = goods
    assert f"a:gr:{pid}" in _buttons(_do(goods, ADMIN, f"a:p:{pid}")[1])
    assert f"a:grw:{pid}:{OTHER}" in _buttons(_do(goods, ADMIN, f"a:grn:{pid}")[1])
    text = _do(goods, ADMIN, text="@khac")[0]
    assert "vốn <b>200.000đ</b>" in text and "vốn <b>165.000đ</b>" in text
    assert "dưới vốn của mọi nguồn" in _do(goods, ADMIN, text="150k")[0]
    assert "thấp hơn giá đang bán" in _do(goods, ADMIN, text="220k")[0]
    text, markup = _do(goods, ADMIN, text="175k")
    assert "lãi 10.000đ" in text and "vốn cao hơn giá này" in text and bot.repo.own_prices() == []
    assert _buttons(markup)[:2] == [f"a:grs:{pid}:{OTHER}:175000:1", f"a:grs:{pid}:{OTHER}:175000:0"]
    _do(goods, ADMIN, f"a:grs:{pid}:{OTHER}:175000:0")
    assert bot.repo.own_price(OTHER, pid).price == 175_000 and not [c for c, _, _ in telegram.sent if c == OTHER]
    bot.handle_update(_click(ADMIN, f"a:grm:{pid}:{OTHER}", "boss"))
    assert "175.000đ" in _last(telegram, OTHER)[0]
    assert f"a:gru:{pid}:{OTHER}" in _buttons(_do(goods, ADMIN, "a:gr:0")[1])
    _do(goods, ADMIN, f"a:grx:{pid}:{OTHER}")
    assert bot.repo.own_prices() == []


def test_admin_finds_the_item_from_the_customer_menu(goods):
    _, _, pid, _ = goods
    assert "a:gr:0" in _buttons(_do(goods, ADMIN, "agc")[1])
    assert "a:grf:0" in _buttons(_do(goods, ADMIN, "a:gr:0")[1])
    _do(goods, ADMIN, "a:grf:0")
    assert f"a:gr:{pid}" in _buttons(_do(goods, ADMIN, text="capcut")[1])


def test_customers_cannot_set_their_own_price(goods):
    bot, _, pid, _ = goods
    bot.handle_update(_click(BUYER, f"a:grs:{pid}:{BUYER}:170000:0"))
    assert bot.repo.own_prices() == []


def test_a_code_for_one_item_does_not_touch_other_items(goods):
    bot, _, pid, backup = goods
    bot.repo.unlink_fill(backup)
    with bot.repo._tx() as conn:
        conn.execute("UPDATE products SET active = 1, price = 180000 WHERE id = ?", (backup,))
    _do(goods, ADMIN, "cpn:n")
    assert "cpn:o:BILLY500:v5000:10:30" in _buttons(_do(goods, ADMIN, text="BILLY500 5k 10 30")[1])
    _do(goods, ADMIN, "cpn:o:BILLY500:v5000:10:30")
    assert f"cpn:p:BILLY500:v5000:10:30:{pid}" in _buttons(_do(goods, ADMIN, text="capcut")[1])
    text = _do(goods, ADMIN, f"cpn:p:BILLY500:v5000:10:30:{pid}")[0]
    assert "Chỉ dùng cho" in text and "215.000đ" in text and bot.repo.coupons() == []
    assert "Chỉ dùng cho" in _do(goods, ADMIN, f"cpn:ok:BILLY500:v5000:10:30:{pid}")[0]
    assert bot.repo.coupon("BILLY500").only == pid
    assert bot.repo.quote(BUYER, pid, 1, "BILLY500") == (215_000, 220_000)
    for call in (lambda: bot.repo.quote(BUYER, backup, 1, "BILLY500"), lambda: bot.repo.buy(BUYER, backup, 1, coupon="BILLY500"),
                 lambda: bot.repo.create_topup(BUYER, 1000, backup, 1, 1000, "BILLY500")):
        with pytest.raises(StoreError, match="coupon_other"):
            call()
    assert f"cpu:{pid}:1" in _buttons(_do(goods, BUYER, f"q:{pid}:1")[1])
    assert f"cpu:{backup}:1" not in _buttons(_do(goods, BUYER, f"q:{backup}:1")[1])  # món khác không hiện nút nhập mã
    assert bot.repo.buy(BUYER, pid, 1, coupon="BILLY500").total == 215_000


def test_item_code_takes_the_cheap_source_even_when_its_wallet_is_short(goods):
    bot, _, pid, backup = goods
    _funds(bot, 1_000_000, 0)
    bot.repo.create_coupon("BILLY500", "v45000", 10, 30, pid)
    assert bot.repo.quote(BUYER, pid, 1, "BILLY500")[0] == 175_000
    order = bot.repo.buy(BUYER, pid, 1, coupon="BILLY500")
    assert (order.total, _row(bot, order.id)["product_id"]) == (175_000, backup)


def test_admin_gets_quick_buttons_on_the_shop_card(goods):
    bot, telegram, pid, _ = goods
    text, markup = _do(goods, ADMIN, f"p:{pid}")
    quick = [f"a:mkh:{pid}", f"a:gr:{pid}", f"a:km:{pid}", f"a:fl:{pid}", f"a:tg:{pid}", f"a:p:{pid}"]
    assert [b for b in _buttons(markup) if b.startswith("a:")] == quick
    assert "Chỉ admin thấy" in text and "vốn <b>165.000đ</b> · lãi 55.000đ" in text
    for data in quick[:4] + quick[5:]:  # nút nào cũng mở được màn
        assert _do(goods, ADMIN, data)[0]
    assert f"p:{pid}" in _buttons(_do(goods, ADMIN, f"a:p:{pid}")[1])
    _do(goods, ADMIN, f"a:tg:{pid}")
    assert not bot.repo.get_product(pid).active


def test_customers_and_groups_never_see_the_admin_part(goods):
    bot, telegram, pid, _ = goods
    text, markup = _do(goods, BUYER, f"p:{pid}")
    assert "admin" not in text and "vốn" not in text and not [b for b in _buttons(markup) if b.startswith("a:")]
    assert bot._admin_quick(-100123, bot.repo.touch_user(ADMIN, "boss", "Boss"), bot.repo.get_product(pid)) == ([], "")


def test_quick_buttons_for_goods_the_shop_stocks_itself(goods):
    bot, _, _, _ = goods
    own = bot.repo.add_product("Món tự nhập", 10_000)
    bot.repo.update_product(own, active=True)
    bot.repo.add_stock(own, ["a|b"])
    found = _buttons(_do(goods, ADMIN, f"p:{own}")[1])
    assert {f"a:pr:{own}", f"a:st:{own}"} <= set(found)

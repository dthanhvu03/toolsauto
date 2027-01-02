"""PLAN-269: mã giảm giá, giảm nhiều món một lúc, hạ giá bán lâu dài."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from store import messages as msg
from store import pricing
from store.db import COUPON_KEY, StoreError
from tests.test_store_bot import ADMIN, BUYER, _click, repo  # noqa: F401
from tests.test_store_promo import _buttons, _expire, _last, _type, sale  # noqa: F401
from tests.test_store_reserve import _drop, _goods, shop  # noqa: F401

OTHER = 777


@pytest.fixture
def store(sale):  # noqa: F811
    """Muse 4B: vốn 900, bán 2.900, còn 10; Muse 1B: vốn 700, bán 1.000, còn 10."""
    bot, telegram, _, pid = sale
    bot.fulfiller.set_markup(pricing.decode("v2000"), pid)
    second = next(p.id for p in bot.repo.list_products(include_inactive=True) if p.upstream_ref == "6")
    bot.fulfiller.set_markup(pricing.decode("v300"), second)
    with bot.repo._tx() as conn:
        conn.execute("UPDATE products SET upstream_stock = 10, active = 1 WHERE id = ?", (second,))
    bot.repo.touch_user(OTHER, "khac", "Khac")
    bot.repo.adjust_balance(OTHER, 100_000, "test", "admin")
    return bot, telegram, pid, second


def _empty_wallet(repo, user=BUYER):  # noqa: F811
    repo.adjust_balance(user, -repo.get_user(user).balance, "test", "admin")


def _age(repo, code):  # noqa: F811
    old = json.loads(repo.get_state(COUPON_KEY + code))
    past = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat(timespec="seconds")
    repo.set_state(COUPON_KEY + code, json.dumps({**old, "until": past}))


def _confirm_with(bot, telegram, code, pid, qty=1, user=BUYER):
    bot.handle_update(_click(user, f"cpu:{pid}:{qty}"))
    bot.handle_update(_type(user, code, "khach"))
    return [(t, m) for c, t, m in telegram.sent if c == user][-1]


# ---------- mã giảm giá ----------

def test_coupon_shown_price_is_the_charged_price(store):
    bot, telegram, pid, _ = store
    bot.repo.create_coupon("TET10", "p1000", 50, 7)
    bot.handle_update(_click(BUYER, f"q:{pid}:2"))
    assert f"cpu:{pid}:2" in _buttons(_last(telegram, BUYER)[1])
    text, markup = _confirm_with(bot, telegram, " tet 10 ", pid, 2)
    assert "5.220đ" in text and "đã giảm 580đ" in text
    bot.handle_update(_click(BUYER, next(d for d in _buttons(markup) if d.startswith("bc:"))))
    order = bot.repo.list_orders(BUYER, 1)[0]
    assert (order.total, order.coupon, order.coupon_off) == (5_220, "TET10", 580)
    assert bot.repo.get_user(BUYER).balance == 100_000 - 5_220
    coupon = bot.repo.coupon("TET10")
    assert (coupon.used, coupon.given) == (1, 580)


def test_amount_coupon_is_per_order_and_stops_at_cost(store):
    bot, _, pid, _ = store
    bot.repo.create_coupon("BOT1K", "v1000", 50, 7)
    assert bot.repo.quote(BUYER, pid, 1, "BOT1K") == (1_900, 2_900)
    assert bot.repo.quote(BUYER, pid, 3, "BOT1K") == (2_566, 2_900)  # 1.000 ÷ 3 làm tròn lên cho khách
    bot.repo.create_coupon("BOT9K", "v9000", 50, 7)
    assert bot.repo.quote(BUYER, pid, 1, "BOT9K") == (900, 2_900)
    assert bot.repo.buy(BUYER, pid, 1, coupon="BOT9K").total == 900


def test_coupon_limits(store):
    bot, _, pid, _ = store
    bot.repo.create_coupon("MOT", "p1000", 1, 7)
    bot.repo.buy(BUYER, pid, 1, coupon="MOT")
    for user, code in ((BUYER, "coupon_used"), (OTHER, "coupon_out")):
        with pytest.raises(StoreError) as err:
            bot.repo.buy(user, pid, 1, coupon="MOT")
        assert err.value.code == code
    bot.repo.create_coupon("HET", "p1000", 5, 7)
    _age(bot.repo, "HET")
    bot.repo.create_coupon("DUNG", "p1000", 5, 7)
    bot.repo.stop_coupon("DUNG")
    for name, code in (("HET", "coupon_expired"), ("DUNG", "coupon_expired"), ("LA", "coupon_bad")):
        with pytest.raises(StoreError) as err:
            bot.repo.buy(OTHER, pid, 1, coupon=name)
        assert err.value.code == code
    assert bot.repo.get_user(OTHER).balance == 100_000


def test_failed_order_gives_the_use_back(store):
    bot, _, pid, _ = store
    bot.repo.create_coupon("MOT", "p1000", 1, 7)
    order = bot.repo.buy(BUYER, pid, 1, coupon="MOT")
    with bot.repo._tx() as conn:
        conn.execute("UPDATE orders SET status = 'failed' WHERE id = ?", (order.id,))
    assert bot.repo.coupon("MOT").used == 0
    assert bot.repo.buy(BUYER, pid, 1, coupon="MOT").coupon == "MOT"


def test_coupon_does_not_stack_and_is_not_burned_without_gain(store):
    bot, _, pid, _ = store
    bot.repo.create_coupon("TET10", "p1000", 50, 7)
    bot.repo.set_promo(pid, "p2000", 6)
    with pytest.raises(StoreError) as err:
        bot.repo.quote(BUYER, pid, 1, "TET10")
    assert err.value.code == "coupon_no_gain"
    order = bot.repo.buy(BUYER, pid, 1, coupon="TET10")
    assert (order.total, order.coupon) == (2_320, None) and bot.repo.coupon("TET10").used == 0
    bot.repo.create_coupon("TET30", "p3000", 50, 7)
    assert bot.repo.quote(BUYER, pid, 1, "TET30") == (2_030, 2_320)


def test_coupon_ending_before_confirm_shows_the_new_price_and_charges_nothing(store):
    bot, telegram, pid, _ = store
    bot.repo.create_coupon("TET10", "p1000", 50, 7)
    _, markup = _confirm_with(bot, telegram, "TET10", pid)
    bot.repo.stop_coupon("TET10")
    bot.handle_update(_click(BUYER, next(d for d in _buttons(markup) if d.startswith("bc:"))))
    assert bot.repo.list_orders(BUYER, 5) == [] and bot.repo.get_user(BUYER).balance == 100_000
    text, markup = telegram.edits[-1][2:4]
    assert "hết hạn" in text and "2.900đ" in text
    assert not any(d.startswith("bc:") and d.endswith("TET10") for d in _buttons(markup))


def test_qr_holds_a_use_and_buys_at_the_coupon_price(store):
    bot, telegram, pid, _ = store
    _empty_wallet(bot.repo)
    bot.repo.create_coupon("MOT", "p1000", 1, 7)
    _, markup = _confirm_with(bot, telegram, "mot", pid)
    assert f"bq:{pid}:1:MOT" in _buttons(markup)
    bot.handle_update(_click(BUYER, f"bq:{pid}:1:MOT"))
    topup = bot.repo.latest_pending_topup(BUYER)
    assert (topup.amount, topup.coupon) == (2_610, "MOT")
    with pytest.raises(StoreError) as err:
        bot.repo.buy(OTHER, pid, 1, coupon="MOT")
    assert err.value.code == "coupon_out"
    _age(bot.repo, "MOT")  # mã hết hạn lúc khách đang chuyển khoản: vẫn giữ giá đã báo
    topup, balance, _ = bot.repo.confirm_topup(topup.id, "sepay", credited=2_610)
    bot.on_topup_credited(topup, balance)
    order = bot.repo.list_orders(BUYER, 1)[0]
    assert (order.total, order.coupon) == (2_610, "MOT") and bot.repo.coupon("MOT").used == 1


def test_wallet_purchase_cannot_reuse_a_coupon_held_by_own_qr(store):
    bot, _, pid, _ = store
    bot.repo.create_coupon("TET10", "p1000", 5, 7)
    bot.repo.create_topup(BUYER, 2_610, pid, 1, 2_610, "TET10")
    with pytest.raises(StoreError) as err:
        bot.repo.buy(BUYER, pid, 1, coupon="TET10")
    assert err.value.code == "coupon_held"


def test_cancelled_qr_paid_later_does_not_reuse_the_coupon(store):
    bot, _, pid, _ = store
    bot.repo.create_coupon("TET10", "p1000", 5, 7)
    first = bot.repo.create_topup(BUYER, 2_610, pid, 1, 2_610, "TET10")
    bot.repo.cancel_topup(first.id, "user")
    assert bot.repo.buy(BUYER, pid, 1, coupon="TET10").total == 2_610
    late = bot.repo.buy(BUYER, pid, 1, client_ref=f"topup:{first.id}", locked_unit_price=2_610, coupon="TET10")
    assert (late.total, late.coupon) == (2_900, None)


def test_admin_creates_and_stops_a_coupon(store):
    bot, telegram, pid, _ = store
    bot.handle_update(_click(ADMIN, "akm", "boss"))
    assert {"kma", "cpn"} <= set(_buttons(_last(telegram, ADMIN)[1]))
    bot.handle_update(_click(ADMIN, "cpn:n", "boss"))
    bot.handle_update(_type(ADMIN, "tet10 10%", "boss"))
    bot.handle_update(_type(ADMIN, "tet10 10% 50 7", "boss"))
    markup = [m for c, _, m in telegram.sent if c == ADMIN][-1]
    assert bot.repo.coupons() == [] and "cpn:ok:TET10:p1000:50:7" in _buttons(markup)
    bot.handle_update(_click(BUYER, "cpn:ok:TET10:p1000:50:7"))
    assert bot.repo.coupons() == []  # khách không tạo được mã
    bot.handle_update(_click(ADMIN, "cpn:ok:TET10:p1000:50:7", "boss"))
    assert bot.repo.coupon("TET10").live
    assert bot.repo.create_coupon("TET10", "p5000", 9, 9) is None
    bot.handle_update(_click(ADMIN, "cpn:x:TET10", "boss"))
    assert not bot.repo.coupon("TET10").live
    bot.handle_update(_click(BUYER, f"q:{pid}:1"))
    assert not any(d.startswith("cpu:") for d in _buttons(_last(telegram, BUYER)[1]))  # không còn mã thì không có nút


@pytest.mark.parametrize("text", ["TET10 95% 5 7", "TET10 0% 5 7", "TẾT 10% 5 7", "AB 10% 5 7", "TET10 10% 0 7", "TET10 10% 5 999", "TET10"])
def test_bad_coupon_lines_are_refused(text):
    assert msg.parse_coupon(text) is None


def test_coupon_line_formats():
    assert msg.parse_coupon("chao5k 5k 100 30") == ("CHAO5K", "v5000", 100, 30)
    assert msg.parse_coupon("TET 12,5% 1 1") == ("TET", "p1250", 1, 1)


# ---------- giảm nhiều món ----------

def test_bulk_promo_skips_items_without_profit(store):
    bot, telegram, pid, second = store
    bot.handle_update(_click(ADMIN, "kma:v:all:p3000:6", "boss"))
    text, markup = _last(telegram, ADMIN)
    assert "1 món được giảm" in text and "1 món giữ giá thường" in text  # 1B: 1.000 → 700 = vốn
    assert bot.repo.get_product(pid).regular_price is None
    telegram.broadcasts.clear()
    bot.handle_update(_click(ADMIN, "kma:y:all:p3000:6:1", "boss"))
    assert (bot.repo.get_product(pid).price, bot.repo.get_product(second).price) == (2_030, 1_000)
    assert len({b[0] for b in telegram.broadcasts}) == len(telegram.broadcasts) > 0  # mỗi khách một tin
    bot.handle_update(_click(ADMIN, "kma:x", "boss"))
    assert bot.repo.get_product(pid).price == 2_900


def test_bulk_promo_scope_and_one_message_when_it_ends(store):
    bot, telegram, pid, second = store
    bot.handle_update(_click(ADMIN, "kma:y:shop:p1000:6:0", "boss"))
    assert bot.repo.get_product(pid).regular_price is None
    bot.handle_update(_click(ADMIN, "kma:g:tuno", "boss"))
    bot.handle_update(_type(ADMIN, "12%", "boss"))
    assert "kma:v:tuno:p1200:6" in _buttons([m for c, _, m in telegram.sent if c == ADMIN][-1])
    bot.handle_update(_click(BUYER, "kma:y:tuno:p1000:6:0"))
    assert bot.repo.get_product(pid).regular_price is None
    bot.handle_update(_click(ADMIN, "kma:y:tuno:p1000:6:0", "boss"))
    assert (bot.repo.get_product(pid).price, bot.repo.get_product(second).price) == (2_610, 900)
    for item in (pid, second):
        _expire(bot.repo, item)
    telegram.sent.clear()
    bot.check_promos()
    assert sum("Hết giờ khuyến mãi 2 món" in t for _, t, _ in telegram.sent) == len(telegram.sent) == 1


# ---------- hạ giá lâu dài ----------

def test_lower_price_buttons_and_typed_price(store):
    bot, telegram, pid, _ = store
    bot.handle_update(_click(ADMIN, f"a:mkh:{pid}", "boss"))
    data = _buttons(_last(telegram, ADMIN)[1])
    assert {f"a:mkp:{pid}:v1500", f"a:mkp:{pid}:v1000", f"a:mkp:{pid}:v1700", f"a:mkg:{pid}"} <= set(data)
    bot.handle_update(_click(ADMIN, f"a:mkg:{pid}", "boss"))
    bot.handle_update(_type(ADMIN, "900", "boss"))
    assert "Chưa nhận giá này" in [t for c, t, _ in telegram.sent if c == ADMIN][-1]
    bot.handle_update(_type(ADMIN, "1300", "boss"))
    assert f"a:mka:{pid}:v400" in _buttons([m for c, _, m in telegram.sent if c == ADMIN][-1])
    bot.handle_update(_click(ADMIN, f"a:mka:{pid}:v400", "boss"))
    assert bot.repo.get_product(pid).price == 1_300
    bot.sync_extras()
    assert bot.repo.get_product(pid).price == 1_300  # đồng bộ nguồn không kéo giá về cũ


# ---------- giá hiện = giá thu khi lấy ở nguồn dự phòng ----------

def test_ctv_confirm_uses_the_backup_source_cost(store):
    bot, telegram, pid, second = store
    with bot.repo._tx() as conn:
        conn.execute("UPDATE products SET upstream_stock = 0 WHERE id = ?", (pid,))
        conn.execute("UPDATE products SET fill_for = ?, upstream_cost = 2000 WHERE id = ?", (pid, second))
    bot.repo.set_fill_margin(pid, 100)
    bot.repo.set_ctv(BUYER, 5_000)
    bot.handle_update(_click(BUYER, f"q:{pid}:1"))
    text, markup = _last(telegram, BUYER)
    assert "2.000đ" in text
    bot.handle_update(_click(BUYER, next(d for d in _buttons(markup) if d.startswith("bc:"))))
    assert [o.total for o in bot.repo.list_orders(BUYER, 5)] == [2_000]


def test_coupon_on_reserve_goods(store, sale, shop, monkeypatch):  # noqa: F811
    monkeypatch.setattr("store.repo.sourcing._toss", lambda: False)  # bot trộn 50/50 dự trữ / nguồn: cố định bên dự trữ
    bot, _, pid, _ = store
    _drop(shop[3], "MUSE AI 4B TOKENS_x3_8e462381.txt", _goods(3))
    bot.check_reserve()
    bot.repo.create_coupon("TET10", "p1000", 5, 7)
    order = bot.repo.buy(BUYER, pid, 2, coupon="TET10")
    assert order.status == "done" and order.items == _goods(3)[:2] and order.total == 5_220

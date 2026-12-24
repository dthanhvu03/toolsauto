"""PLAN-268: khuyến mãi có hạn — giá khách thấy = giá khách trả ở mọi đường mua, hết giờ tự về giá thường."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from store import messages as msg
from store import pricing
from store.db import PROMO_KEY, StoreError, ctv_price, for_ctv, reseller_price, without_promo
from tests.test_store_bot import ADMIN, BUYER, _click, repo  # noqa: F401
from tests.test_store_reserve import shop  # noqa: F401


@pytest.fixture
def sale(shop):  # noqa: F811
    """Muse 4B: vốn 900, bán 2.900, còn 10 ở nguồn."""
    bot, telegram, tuno, _, muse = shop
    with bot.repo._tx() as conn:
        conn.execute("UPDATE products SET upstream_stock = 10 WHERE id = ?", (muse,))
    return bot, telegram, tuno, muse


def _expire(repo, pid):  # noqa: F811
    code = repo.get_state(f"{PROMO_KEY}{pid}").partition("|")[0]
    past = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat(timespec="seconds")
    repo.set_state(f"{PROMO_KEY}{pid}", f"{code}|{past}")


def _buttons(markup):
    return [b["callback_data"] for row in (markup or {}).get("inline_keyboard", []) for b in row if "callback_data" in b]


def _last(telegram, chat):
    """(chữ, nút) của màn mới nhất, gửi mới hay sửa tin cũ."""
    rows = [(t, m) for c, t, m in telegram.sent if c == chat] + [(e[2], e[3]) for e in telegram.edits if e[0] == chat]
    return rows[-1]


def _type(user_id, text, name):
    return {"message": {"message_id": 9, "from": {"id": user_id, "username": name},
                        "chat": {"id": user_id, "type": "private"}, "text": text}}


def test_promo_price_is_shown_charged_and_expires(sale):
    bot, _, _, pid = sale
    bot.repo.set_promo(pid, "p2000", 6)
    product = bot.repo.get_product(pid)
    assert (product.price, product.regular_price) == (2_320, 2_900)
    assert next(p for p in bot.repo.list_products() if p.id == pid).price == 2_320
    assert "<s>2.900đ</s>" in msg.product_detail(product, 0) and "−20%" in msg.product_button(product)
    assert bot.repo.buy(BUYER, pid, 2).total == 4_640

    _expire(bot.repo, pid)
    product = bot.repo.get_product(pid)
    assert (product.price, product.regular_price) == (2_900, None)  # về giá thường ngay, không chờ vòng nền
    assert bot.repo.buy(BUYER, pid, 1).total == 2_900
    assert bot.repo.pop_expired_promos() == [pid] and bot.repo.pop_expired_promos() == []


def test_never_below_cost_and_never_above_regular(sale):
    bot, _, _, pid = sale
    bot.repo.set_promo(pid, "g1000", 6)
    with bot.repo._tx() as conn:
        conn.execute("UPDATE products SET upstream_cost = 1500 WHERE id = ?", (pid,))
    assert bot.repo.get_product(pid).price == 1_500
    with bot.repo._tx() as conn:  # giá thường tụt xuống dưới mức khuyến mãi
        conn.execute("UPDATE products SET upstream_cost = 500, price = 800 WHERE id = ?", (pid,))
    product = bot.repo.get_product(pid)
    assert (product.price, product.regular_price) == (800, None)


def test_sync_keeps_regular_price_and_promo(sale):
    bot, _, _, pid = sale
    bot.fulfiller.set_markup(pricing.decode("v2000"), pid)
    bot.repo.set_promo(pid, "p2000", 6)
    bot.sync_extras()
    product = bot.repo.get_product(pid)
    assert (product.price, product.regular_price) == (2_320, 2_900)
    row = bot.fulfiller.preview(None, pid)[0]
    assert row.price == 2_900  # màn chỉnh mức tăng nói về giá thường


def test_ctv_and_reseller_get_the_lower_price_without_stacking(sale):
    bot, _, _, pid = sale
    bot.repo.set_promo(pid, "p2000", 6)
    product = bot.repo.get_product(pid)
    assert ctv_price(product, 1_000) == 2_320 and for_ctv(product, 1_000) is product
    cheap = for_ctv(product, 3_000)
    assert (cheap.price, cheap.list_price, cheap.regular_price) == (2_030, 2_900, None)
    assert reseller_price(product, 500) == 2_320 and reseller_price(product, 3_000) == 2_030
    assert reseller_price(without_promo(product), 500) == 2_755
    bot.repo.set_ctv(BUYER, 3_000)
    assert bot.repo.buy(BUYER, pid, 1).total == 2_030
    assert bot.repo.buy(BUYER, pid, 1, source="api", discount_bps=500).total == 2_320


def test_confirm_button_from_a_finished_promo_never_charges_more(sale):
    bot, telegram, _, pid = sale
    bot.repo.set_promo(pid, "p2000", 6)
    bot.handle_update(_click(BUYER, f"q:{pid}:1"))
    buy = next(d for d in _buttons(_last(telegram, BUYER)[1]) if d.startswith("bc:"))
    _expire(bot.repo, pid)
    bot.handle_update(_click(BUYER, buy))
    assert bot.repo.list_orders(BUYER, 5) == [] and bot.repo.get_user(BUYER).balance == 100_000
    text, markup = _last(telegram, BUYER)
    assert "2.900đ" in text
    bot.handle_update(_click(BUYER, next(d for d in _buttons(markup) if d.startswith("bc:"))))
    assert [o.total for o in bot.repo.list_orders(BUYER, 5)] == [2_900]


def test_locked_qr_price_survives_the_end_of_the_promo(sale):
    bot, _, _, pid = sale
    bot.repo.set_promo(pid, "p2000", 6)
    locked = bot.repo.get_product(pid).price
    _expire(bot.repo, pid)
    assert bot.repo.buy(BUYER, pid, 1, client_ref="topup:1", locked_unit_price=locked).total == 2_320


def test_admin_flow_run_announce_and_stop(sale):
    bot, telegram, _, pid = sale
    bot.handle_update(_click(ADMIN, f"a:p:{pid}", "boss"))
    assert f"a:km:{pid}" in _buttons(_last(telegram, ADMIN)[1])
    bot.handle_update(_click(ADMIN, f"a:km:{pid}", "boss"))
    assert f"a:kd:{pid}:p2000" in _buttons(_last(telegram, ADMIN)[1])
    bot.handle_update(_click(ADMIN, f"a:kd:{pid}:p2000", "boss"))
    bot.handle_update(_click(ADMIN, f"a:kt:{pid}:p2000:6", "boss"))
    assert bot.repo.get_product(pid).regular_price is None  # mới xem lại, chưa đổi gì
    telegram.broadcasts.clear()
    bot.handle_update(_click(ADMIN, f"a:ky:{pid}:p2000:6:1", "boss"))
    assert bot.repo.get_product(pid).price == 2_320
    assert any("KHUYẾN MÃI" in str(b) for b in telegram.broadcasts)
    bot.handle_update(_click(ADMIN, f"a:kx:{pid}", "boss"))
    assert bot.repo.get_product(pid).price == 2_900


def test_silent_run_and_customers_cannot_set_promos(sale):
    bot, telegram, _, pid = sale
    telegram.broadcasts.clear()
    bot.handle_update(_click(BUYER, f"a:ky:{pid}:p2000:6:1"))
    assert bot.repo.get_product(pid).price == 2_900
    bot.handle_update(_click(ADMIN, f"a:ky:{pid}:p2000:6:0", "boss"))
    assert bot.repo.get_product(pid).price == 2_320 and not telegram.broadcasts


def test_typed_price_and_levels_without_profit_are_refused(sale):
    bot, telegram, _, pid = sale
    bot.handle_update(_click(ADMIN, f"a:km:{pid}", "boss"))
    assert f"a:kd:{pid}:p5000" in _buttons(_last(telegram, ADMIN)[1])  # 1.450 > vốn 900
    for bad in ("900", "80%", "3000", "abc"):
        bot.handle_update(_click(ADMIN, f"a:kmx:{pid}", "boss"))
        bot.handle_update(_type(ADMIN, bad, "boss"))
        assert not any(d.startswith("a:kt:") for d in _buttons([m for c, _, m in telegram.sent if c == ADMIN][-1]))
    bot.handle_update(_type(ADMIN, "1500", "boss"))
    assert f"a:kt:{pid}:g1500:6" in _buttons([m for c, _, m in telegram.sent if c == ADMIN][-1])
    bot.handle_update(_click(ADMIN, f"a:ky:{pid}:g900:6:0", "boss"))
    assert bot.repo.get_product(pid).regular_price is None


def test_admin_is_told_once_when_a_promo_ends(sale):
    bot, telegram, _, pid = sale
    bot.repo.set_promo(pid, "p2000", 6)
    bot.check_promos()
    assert not telegram.sent
    _expire(bot.repo, pid)
    bot.check_promos()
    bot.check_promos()
    assert sum("Hết giờ khuyến mãi" in t for _, t, _ in telegram.sent) == 1


def test_low_promo_that_drops_the_backup_source_is_flagged(sale):
    bot, telegram, _, pid = sale
    backup = next(p for p in bot.repo.list_products(include_inactive=True) if p.upstream_ref == "6")
    with bot.repo._tx() as conn:
        conn.execute("UPDATE products SET upstream_stock = 0 WHERE id = ?", (pid,))
        conn.execute("UPDATE products SET fill_for = ?, upstream_stock = 5, upstream_cost = 1000 WHERE id = ?", (pid, backup.id))
    bot.repo.set_fill_margin(pid, 1_000)
    assert bot.repo.get_product(pid).stock == 5
    bot.handle_update(_click(ADMIN, f"a:kt:{pid}:g1500:6", "boss"))
    text, markup = _last(telegram, ADMIN)
    assert "hết hàng" in text and f"a:ky:{pid}:g1500:6:1" not in _buttons(markup)
    bot.repo.set_promo(pid, "g1500", 6)
    with pytest.raises(StoreError):
        bot.repo.buy(BUYER, pid, 1)

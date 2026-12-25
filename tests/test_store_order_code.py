"""Mã đơn riêng của shop (AIS-7K3F): khách chỉ thấy mã này; admin tra được bằng mã shop, số đơn cũ, mã nguồn."""

from __future__ import annotations

import re

from store import messages as msg
from store.db import StoreRepository
from tests.test_store_bot import ADMIN, BUYER, _click, _private, repo  # noqa: F401
from tests.test_store_promo import sale  # noqa: F401
from tests.test_store_reserve import shop  # noqa: F401

CODE = re.compile(r"AIS-[2-9A-HJKMNP-TV-Z]{4}")


def test_moi_don_mot_ma_ngau_nhien(sale):  # noqa: F811
    bot, _, _, pid = sale
    orders = [bot.repo.buy(BUYER, pid, 1) for _ in range(3)]
    assert all(CODE.fullmatch(o.code) for o in orders) and len({o.code for o in orders}) == 3
    assert bot.repo.get_order(orders[0].id).ref == orders[0].code


def test_don_cu_duoc_bu_ma_mot_lan(sale):  # noqa: F811
    bot, _, _, pid = sale
    order = bot.repo.buy(BUYER, pid, 1)
    with bot.repo._tx() as conn:
        conn.execute("UPDATE orders SET code = NULL")
    assert bot.repo.get_order(order.id).ref == f"#{order.id}"
    StoreRepository(bot.repo.path).migrate()
    code = bot.repo.get_order(order.id).code
    assert CODE.fullmatch(code)
    StoreRepository(bot.repo.path).migrate()
    assert bot.repo.get_order(order.id).code == code


def test_khach_khong_thay_so_don_va_ma_nguon(sale):  # noqa: F811
    bot, _, _, pid = sale
    order = bot.repo.buy(BUYER, pid, 1)
    with bot.repo._tx() as conn:
        conn.execute("UPDATE orders SET upstream_order_id = 'DHSECRET'")
    order = bot.repo.get_order(order.id)
    for text in (msg.order_items(order), msg.order_done(order), msg.order_button(order), msg.order_waiting(order),
                 msg.order_slow(order), msg.order_failed(order), msg.order_waiting_funds(order), msg.contact_text(order)):
        assert order.code in text and "DHSECRET" not in text and f"#{order.id}" not in text


def test_admin_tim_don(sale):  # noqa: F811
    bot, telegram, _, pid = sale
    order = bot.repo.buy(BUYER, pid, 1)
    with bot.repo._tx() as conn:
        conn.execute("UPDATE orders SET upstream_order_id = 'DHSECRET'")
    for text in (order.code, order.code[4:].lower(), order.code.replace("-", " "), f"#{order.id}", "dhsecret"):
        assert [r.order.id for r in bot.repo.find_orders(text)] == [order.id], text
    assert bot.repo.find_orders("") == [] and bot.repo.find_orders("#") == []
    assert bot.repo.order_id_in(f"bù khách đơn {order.code.lower()} key lỗi") == order.id

    bot.handle_update(_click(BUYER, "aof"))
    assert telegram.answers[-1][0] == "Không có quyền."
    bot.handle_update(_click(ADMIN, "aof"))
    bot.handle_update(_private(ADMIN, order.code.lower()))
    text = telegram.texts_to(ADMIN)[-1]
    assert order.code in text and "DHSECRET" in text
    bot.handle_update(_private(ADMIN, "AIS-2222x"))
    assert "Không có đơn nào khớp" in telegram.texts_to(ADMIN)[-1]

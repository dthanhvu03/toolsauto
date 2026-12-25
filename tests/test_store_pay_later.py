"""PLAN-264: món shop làm trực tiếp có hai cách thu tiền do admin chọn — trả trước (mặc định) hoặc làm trước trả sau."""

from __future__ import annotations

import time

import pytest

from store.db import MADE, UNPAID, StoreError
from tests.test_store_bot import ADMIN, BUYER, _click, bot, repo  # noqa: F401

PRICE, COST = 450_000, 400_000


@pytest.fixture
def later(repo):  # noqa: F811
    pid = repo.add_product("Claude Pro chính chủ (BH7D)", PRICE)
    repo.update_product(pid, contact_only=True, shop_cost=COST, pay_later=True)
    return pid


def _buttons(telegram):
    return [b.get("callback_data") for row in telegram.edits[-1][3]["inline_keyboard"] for b in row]


def _place(store, pid):
    store.repo.set_state(f"ask:{pid}:{BUYER}", f"{time.time()}:ok")
    store.handle_update(_click(ADMIN, f"a:ho:{pid}:{BUYER}", "boss"))
    return store.repo.list_orders(BUYER)[0]


def _revenue(repo):  # noqa: F811
    return repo.stats()["revenue_all"]


def test_admin_doi_cach_thu_tien_tung_mon(bot, repo, later):  # noqa: F811
    store, telegram = bot
    store.handle_update(_click(ADMIN, f"a:p:{later}", "boss"))
    assert "làm trước, khách trả sau" in telegram.edits[-1][2] and f"a:pl:{later}" in _buttons(telegram)
    store.handle_update(_click(ADMIN, f"a:pl:{later}", "boss"))
    assert repo.get_product(later).pay_later is False and "khách trả trước" in telegram.edits[-1][2]
    store.handle_update(_click(BUYER, f"a:pl:{later}"))  # khách không đổi được
    assert repo.get_product(later).pay_later is False
    auto = repo.add_product("Key tự động", 10_000)
    store.handle_update(_click(ADMIN, f"a:pl:{auto}", "boss"))  # món bán tự động không có chế độ này
    assert repo.get_product(auto).pay_later is False


def test_khach_chi_co_nut_nhan_admin_don_do_admin_mo(bot, repo, later):  # noqa: F811
    store, telegram = bot
    store.handle_update(_click(ADMIN, f"a:ho:{later}:{BUYER}", "boss"))  # khách chưa hỏi, shop chưa báo còn
    assert repo.list_orders(BUYER) == []
    store.handle_update(_click(BUYER, f"ask:{later}"))
    store.handle_update(_click(ADMIN, f"a:hy:{later}:{BUYER}", "boss"))
    assert f"a:ho:{later}:{BUYER}" in _buttons(telegram)  # nút mở đơn nằm ở tin của admin
    assert "Shop làm xong bạn mới thanh toán" in telegram.texts_to(BUYER)[-1]
    store.handle_update(_click(BUYER, f"p:{later}"))
    rows = telegram.edits[-1][3]["inline_keyboard"]
    assert [b["text"] for b in rows[0]] == ["💬 Nhắn admin"] and "url" in rows[0][0]
    assert not any(c and c.startswith(("pl:", "q:", "bc:", "bq:")) for c in _buttons(telegram))
    assert "Liên hệ admin để đặt" in telegram.edits[-1][2] and "Chưa cần thanh toán" not in telegram.edits[-1][2]
    # khách không tự mở đơn được bằng bất cứ nút nào, kể cả nút admin
    for path in (f"pl:{later}", f"q:{later}:1", f"bq:{later}:1", f"bc:{later}:1:abc", f"a:ho:{later}:{BUYER}"):
        store.handle_update(_click(BUYER, path))
    assert repo.list_orders(BUYER) == [] and repo.latest_pending_topup(BUYER) is None
    store.handle_update(_click(ADMIN, f"a:ho:{later}:{BUYER}", "boss"))
    order = repo.list_orders(BUYER)[0]
    assert order.status == UNPAID and f"Shop đã nhận đơn {order.ref}" in telegram.texts_to(BUYER)[-1]


def test_dat_lam_khong_tru_vi_va_khong_ra_hai_don(bot, repo, later):  # noqa: F811
    store, telegram = bot
    order = _place(store, later)
    assert order.status == UNPAID and order.total == PRICE and repo.get_user(BUYER).balance == 0
    assert "TRẢ SAU" in telegram.edits[-1][2] and f"{order.ref}" in telegram.edits[-1][2]
    assert store.asked(later, BUYER) is None
    notices = len(telegram.texts_to(BUYER))
    store.repo.set_state(f"ask:{later}:{BUYER}", f"{time.time()}:ok")
    store.handle_update(_click(ADMIN, f"a:ho:{later}:{BUYER}", "boss"))  # đang có đơn chưa trả của món này
    assert len(repo.list_orders(BUYER)) == 1 and len(telegram.texts_to(BUYER)) == notices
    assert _revenue(repo) == 0 and [o.id for o in repo.shop_orders()] == [order.id]


def test_lam_xong_ghi_gia_goc_roi_khach_tra_bang_vi(bot, repo, later):  # noqa: F811
    store, telegram = bot
    order = _place(store, later)
    for _ in range(2):
        store.handle_update(_click(ADMIN, f"a:od:{order.id}", "boss"))
    assert repo.get_order(order.id).status == MADE and repo.order_expense(order.id) == COST
    assert _revenue(repo) == 0  # chưa thu tiền thì chưa có doanh thu
    assert sum("đã làm xong" in t and "Còn phải trả" in t for t in telegram.texts_to(BUYER)) == 1
    store.handle_update(_click(BUYER, f"pdc:{order.id}"))  # ví trống: không trả được
    assert repo.get_order(order.id).status == MADE
    repo.adjust_balance(BUYER, 500_000, "test", "admin")
    store.handle_update(_click(BUYER, f"pd:{order.id}"))
    assert f"pdc:{order.id}" in _buttons(telegram)
    for _ in range(2):
        store.handle_update(_click(BUYER, f"pdc:{order.id}"))
    paid = repo.get_order(order.id)
    assert paid.status == "done" and repo.get_user(BUYER).balance == 50_000 and len(paid.items) == 1
    assert _revenue(repo) == PRICE and repo.order_expense(order.id) == COST and repo.shop_orders() == []
    assert sum("đã trả đơn" in t for t in telegram.texts_to(ADMIN)) == 1


def test_chuyen_khoan_qr_tien_ve_la_tu_tra_don(bot, repo, later):  # noqa: F811
    store, telegram = bot
    order = _place(store, later)
    store.handle_update(_click(ADMIN, f"a:od:{order.id}", "boss"))
    repo.adjust_balance(BUYER, 50_000, "test", "admin")
    store.handle_update(_click(BUYER, f"pd:{order.id}"))
    assert f"pdq:{order.id}" in _buttons(telegram)
    store.handle_update(_click(BUYER, f"pdq:{order.id}"))
    topup = repo.latest_pending_topup(BUYER)
    assert topup.amount == PRICE - 50_000 and topup.intent_product_id is None
    assert f"Đơn {order.ref}" in telegram.texts_to(BUYER)[-1]
    store.handle_update(_click(ADMIN, f"a:tc:{topup.id}", "boss"))
    assert repo.get_order(order.id).status == "done" and repo.get_user(BUYER).balance == 0
    assert len(repo.list_orders(BUYER)) == 1 and _revenue(repo) == PRICE


def test_khach_tra_truoc_khi_shop_lam_xong(bot, repo, later):  # noqa: F811
    store, _ = bot
    order = _place(store, later)
    repo.adjust_balance(BUYER, PRICE, "test", "admin")
    store.handle_update(_click(BUYER, f"pdc:{order.id}"))
    assert repo.get_order(order.id).status == "shop" and repo.get_user(BUYER).balance == 0
    store.handle_update(_click(ADMIN, f"a:od:{order.id}", "boss"))  # từ đây như đơn trả trước
    assert repo.get_order(order.id).status == "done" and repo.order_expense(order.id) == COST
    assert _revenue(repo) == PRICE


def test_admin_ghi_da_nhan_tien_ngoai_bot(bot, repo, later):  # noqa: F811
    store, telegram = bot
    order = _place(store, later)
    store.handle_update(_click(ADMIN, f"a:op:{order.id}", "boss"))  # chưa làm xong thì chưa ghi thu được
    assert repo.get_order(order.id).status == UNPAID
    store.handle_update(_click(ADMIN, f"a:od:{order.id}", "boss"))
    store.handle_update(_click(BUYER, f"a:op:{order.id}"))  # khách không tự ghi được
    assert repo.get_order(order.id).status == MADE
    for _ in range(2):
        store.handle_update(_click(ADMIN, f"a:op:{order.id}", "boss"))
    done = repo.get_order(order.id)
    assert done.status == "done" and "ngoài bot" in done.note and repo.get_user(BUYER).balance == 0
    assert _revenue(repo) == PRICE and repo.order_expense(order.id) == COST
    assert sum("đã xong" in t for t in telegram.texts_to(BUYER)) == 1
    store.handle_update(_click(BUYER, f"pdc:{order.id}"))  # đã chốt: không trừ ví lần nữa
    assert repo.get_user(BUYER).balance == 0


def test_khach_khong_tra_dong_don_giu_gia_goc_la_lo(bot, repo, later):  # noqa: F811
    store, telegram = bot
    order = _place(store, later)
    store.handle_update(_click(ADMIN, f"a:od:{order.id}", "boss"))
    store.handle_update(_click(ADMIN, f"a:on:{order.id}", "boss"))
    assert sum("Còn phải trả" in t for t in telegram.texts_to(BUYER)) == 2
    store.handle_update(_click(ADMIN, f"a:ox:{order.id}", "boss"))  # phải xác nhận
    assert repo.get_order(order.id).status == MADE and f"a:oxy:{order.id}" in _buttons(telegram)
    store.handle_update(_click(ADMIN, f"a:oxy:{order.id}", "boss"))
    closed = repo.get_order(order.id)
    assert closed.status == "failed" and closed.refunded == 0 and repo.get_user(BUYER).balance == 0
    stats = repo.stats()
    assert stats["revenue_all"] == 0 and stats["expense_all"] == COST and stats["profit_all"] == -COST
    repo.adjust_balance(BUYER, PRICE, "test", "admin")
    store.handle_update(_click(BUYER, f"pdc:{order.id}"))
    assert repo.get_user(BUYER).balance == PRICE


def test_shop_huy_don_chua_lam_khong_hoan_gi(bot, repo, later):  # noqa: F811
    store, telegram = bot
    order = _place(store, later)
    store.handle_update(_click(ADMIN, f"a:oq:{order.id}", "boss"))
    assert "không có gì để hoàn" in telegram.edits[-1][2] and repo.get_order(order.id).status == UNPAID
    store.handle_update(_click(ADMIN, f"a:or:{order.id}", "boss"))
    closed = repo.get_order(order.id)
    assert closed.status == "failed" and closed.refunded == 0 and repo.order_expense(order.id) == 0
    assert repo.get_user(BUYER).balance == 0 and "chưa bị trừ tiền" in telegram.texts_to(BUYER)[-1]


def test_mon_tra_truoc_va_mon_tu_dong_khong_mo_don_no_duoc(repo, later):  # noqa: F811
    repo.update_product(later, pay_later=False)
    with pytest.raises(StoreError):
        repo.open_unpaid_order(BUYER, later)
    assert repo.list_orders(BUYER) == []

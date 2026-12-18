"""PLAN-226: món shop làm trực tiếp. Khách trả trước, nhận mã đơn, nhắn shop kèm mã đơn; không giao tự động."""

from __future__ import annotations

import time
from urllib.parse import parse_qs, urlparse

import pytest

from store_bot.db import StoreError
from tests.test_store_bot import ADMIN, BUYER, RESELLER, _click, _private, api, bot, product, repo  # noqa: F401


@pytest.fixture
def claude(repo):  # noqa: F811
    product_id = repo.add_product("Claude chính chủ 1 tháng (KBH)", 360_000)
    repo.add_stock(product_id, ["5"])  # số lượng gõ nhầm vào kho
    repo.update_product(product_id, contact_only=True)
    repo.adjust_balance(BUYER, 1_000_000, "test", "admin")
    return product_id


def _last(telegram):
    return telegram.edits[-1][2], telegram.edits[-1][3]["inline_keyboard"]


def _buttons(rows):
    return [b.get("callback_data") for row in rows for b in row]


def _approve(store, claude):
    store.repo.set_state(f"ask:{claude}:{BUYER}", f"{time.time()}:ok")


def _buy(store, claude, telegram):
    _approve(store, claude)
    store.handle_update(_click(BUYER, f"q:{claude}:1"))
    confirm = next(b for b in _buttons(_last(telegram)[1]) if b.startswith("bc:"))
    store.handle_update(_click(BUYER, confirm))
    return confirm


def test_tra_truoc_nhan_ma_don_roi_nhan_shop(bot, repo, claude):  # noqa: F811
    store, telegram = bot
    _approve(store, claude)
    store.handle_update(_click(BUYER, f"p:{claude}"))
    text, rows = _last(telegram)
    assert "Thanh toán trước" in text and "Còn:" not in text and f"q:{claude}:1" in _buttons(rows)
    confirm = _buy(store, claude, telegram)
    order = repo.list_orders(BUYER)[0]
    assert order.status == "shop" and repo.get_user(BUYER).balance == 640_000
    text, rows = _last(telegram)
    url = urlparse(rows[0][0]["url"])
    assert f"#{order.id}" in text and (url.netloc, url.path) == ("t.me", "/boss")
    assert f"đơn #{order.id}" in parse_qs(url.query)["text"][0]
    assert f"#{order.id}" in telegram.texts_to(ADMIN)[-1] and "Khách đã trả" in telegram.texts_to(ADMIN)[-1]
    # chữ «5» trong kho không bị giao; đơn không lẫn vào luồng FatCat
    assert repo.get_product(claude).stock == 1 and repo.get_order(order.id).items == []
    assert repo.pending_upstream_orders(0) == [] and repo.stats()["pending_orders"] == 0
    before = len(telegram.texts_to(ADMIN))
    store.handle_update(_click(BUYER, confirm))  # bấm lại nút cũ: không trừ tiền, không báo lần hai
    assert len(repo.list_orders(BUYER)) == 1 and len(telegram.texts_to(ADMIN)) == before
    store.handle_update(_click(BUYER, f"o:{order.id}"))  # xem lại mã đơn
    assert f"#{order.id}" in telegram.texts_to(BUYER)[-1]


def test_chuyen_khoan_qr_xong_tu_ra_ma_don(bot, repo, claude):  # noqa: F811
    store, telegram = bot
    repo.adjust_balance(BUYER, -1_000_000, "test", "admin")
    _approve(store, claude)
    store.handle_update(_click(BUYER, f"bq:{claude}:1"))
    topup = repo.latest_pending_topup(BUYER)
    assert topup.amount == 360_000 and "mã đơn" in telegram.photos[-1][1] and "gửi hàng" not in telegram.photos[-1][1]
    assert repo.list_orders(BUYER) == []
    store.handle_update(_click(ADMIN, f"a:tc:{topup.id}", "boss"))
    order = repo.list_orders(BUYER)[0]
    assert order.status == "shop" and repo.get_user(BUYER).balance == 0
    assert f"#{order.id}" in telegram.texts_to(BUYER)[-1]


def test_admin_lam_xong_tinh_doanh_thu_mot_lan(bot, repo, claude):  # noqa: F811
    store, telegram = bot
    _buy(store, claude, telegram)
    order = repo.list_orders(BUYER)[0]
    assert repo.stats()["revenue_all"] == 0
    store.handle_update(_click(ADMIN, "adm", "boss"))
    assert "chờ anh làm" in _last(telegram)[0] and "aso" in _buttons(_last(telegram)[1])
    store.handle_update(_click(ADMIN, "aso", "boss"))
    assert f"a:oi:{order.id}" in _buttons(_last(telegram)[1])
    store.handle_update(_click(BUYER, f"a:od:{order.id}"))  # khách không chốt được
    assert repo.get_order(order.id).status == "shop"
    store.handle_update(_click(ADMIN, f"a:od:{order.id}", "boss"))
    assert "đã xong" in telegram.texts_to(BUYER)[-1] and repo.stats()["revenue_all"] == 360_000
    store.handle_update(_click(ADMIN, f"a:or:{order.id}", "boss"))  # đã xong thì không hoàn được nữa
    assert repo.get_order(order.id).status == "done" and repo.get_user(BUYER).balance == 640_000


def test_lam_xong_tu_ghi_gia_goc_mot_lan(bot, repo, claude):  # noqa: F811
    store, telegram = bot
    store.handle_update(_click(ADMIN, f"a:cg:{claude}", "boss"))
    store.handle_update(_private(ADMIN, "310k", "boss"))
    assert repo.get_product(claude).shop_cost == 310_000 and "lãi 50.000" in telegram.texts_to(ADMIN)[-1]
    _buy(store, claude, telegram)
    order = repo.list_orders(BUYER)[0]
    assert repo.recent_expenses() == []
    for _ in range(2):
        store.handle_update(_click(ADMIN, f"a:od:{order.id}", "boss"))
    stats = repo.stats()
    assert (stats["expense_all"], stats["profit_all"], stats["cost_all"]) == (310_000, 50_000, 0)
    assert len(repo.recent_expenses()) == 1 and "310.000" in _last(telegram)[0]
    assert repo.order_cost(order.id) is None  # không lẫn vào đối chiếu ví FatCat
    assert "310.000" not in "".join(telegram.texts_to(BUYER))
    _buy(store, claude, telegram)  # đơn huỷ thì không ghi chi
    second = repo.list_orders(BUYER)[0]
    store.handle_update(_click(ADMIN, f"a:or:{second.id}", "boss"))
    assert len(repo.recent_expenses()) == 1


def test_admin_huy_phai_xac_nhan_va_hoan_mot_lan(bot, repo, claude):  # noqa: F811
    store, telegram = bot
    _buy(store, claude, telegram)
    order = repo.list_orders(BUYER)[0]
    store.handle_update(_click(ADMIN, f"a:oq:{order.id}", "boss"))
    assert repo.get_user(BUYER).balance == 640_000 and f"a:or:{order.id}" in _buttons(_last(telegram)[1])
    for _ in range(2):
        store.handle_update(_click(ADMIN, f"a:or:{order.id}", "boss"))
    assert repo.get_user(BUYER).balance == 1_000_000 and repo.get_order(order.id).status == "failed"
    assert "360.000" in telegram.texts_to(BUYER)[-1] and repo.stats()["revenue_all"] == 0


def test_dai_ly_khong_mua_duoc(repo, claude):  # noqa: F811
    with pytest.raises(StoreError, match="contact_only"):
        repo.buy(BUYER, claude, 1, source="api")
    assert repo.get_user(BUYER).balance == 1_000_000


def test_admin_bat_tat_va_hang_fatcat_khong_doi_duoc(bot, repo, product):  # noqa: F811
    store, telegram = bot
    store.handle_update(_click(ADMIN, f"a:ct:{product}", "boss"))
    text, rows = _last(telegram)
    assert repo.get_product(product).contact_only and "Shop làm trực tiếp" in text
    assert not any(b["text"] == "➕ Nhập kho" for row in rows for b in row)
    store.handle_update(_click(ADMIN, f"a:ct:{product}", "boss"))
    assert not repo.get_product(product).contact_only
    with repo._tx() as conn:
        conn.execute("UPDATE products SET upstream_id = 9 WHERE id = ?", (product,))
    store.handle_update(_click(ADMIN, f"a:ct:{product}", "boss"))
    assert not repo.get_product(product).contact_only


def test_api_dai_ly_khong_thay_mon_lien_he(api, repo, claude):  # noqa: F811
    client = api[0]
    raw, _key = repo.issue_key(RESELLER, 200)
    for path in ("/api/products", "/api/v1/products"):
        found = client.get(path, headers={"Authorization": f"Bearer {raw}", "X-API-Key": raw})
        assert found.status_code == 200 and claude not in [p["id"] for p in found.json()["products"]]

"""Nguồn MITA (canboso.com). Có mã chống mua trùng; 409 không phải lúc nào cũng là từ chối. Không gọi mạng."""

from __future__ import annotations

import json
from collections import defaultdict

import pytest
import requests

from store import messages as msg
from store import mita
from store.bot import StoreBot
from store.config import load_settings
from store.fulfill import Fulfiller
from store.mita import MitaClient
from store.pricing import Markup
from store.suppliers import ICONS, LABELS, MARKUP_TARGETS, MITA, Supplier, extra_suppliers
from store.tp import request_id
from store.tuno import NotSent
from store.upstream import DELIVERED, PENDING, REJECTED, UpstreamError
from tests.test_store_bot import (ADMIN, BUYER, FakeFatCat, FakeTelegram, InlineExecutor, _click, _settings,
                                  repo)  # noqa: F401

REF = "64f0c0f2b90c2b4c5a123456"
KEY = "tgb_bimat"


def _item(ref=REF, kind="account", amount=40_000, currency="VND", stock=9, needs=None, **extra):
    return {"productId": ref, "name": "ChatGPT Plus", "description": "Mail|Pass\nLiên hệ @nguoiban", "productType": kind,
            "price": {"amount": amount, "currency": currency}, "availability": {"available": stock, "sold": 1},
            "promotions": [], "purchaseRequirements": needs or {}, **extra}


def _bought(accounts, status="completed", amount=40_000):
    return {"success": True, "order": {"orderCode": "ORDER1", "status": status, "quantity": 1},
            "payment": {"amount": amount, "currency": "VND", "balance": 1}, "delivery": {"accounts": accounts}}


ACC = {"user": "a@x.com", "password": "p w", "verifyEmail": None, "expiryText": "", "otherInfo": "2FA:\nABC"}


class _Response:
    def __init__(self, status, payload, headers=None):
        self.status_code, self._payload, self.headers = status, payload, headers or {}
        self.text = payload if isinstance(payload, str) else json.dumps(payload)

    def json(self):
        if isinstance(self._payload, str):
            raise ValueError
        return self._payload


class Site:
    """canboso giả: ví thật, cùng Idempotency-Key thì trả đơn cũ."""

    def __init__(self, monkeypatch):
        self.funds, self.items, self.answer, self.posts, self.gets, self.done = 200_000, [_item()], None, [], 0, {}
        monkeypatch.setattr(mita.requests, "get", self.get)
        monkeypatch.setattr(mita.requests, "post", self.post)

    def get(self, url, params, timeout):
        assert params == {"key": KEY}
        self.gets += 1
        if url.endswith("/balance"):
            return _Response(200, {"success": True, "currency": "VND", "balance": self.funds})
        return _Response(200, {"success": True, "products": self.items})

    def post(self, url, json, headers, timeout):
        code = headers["Idempotency-Key"]
        self.posts.append((json["product_id"], json["quantity"], code))
        if code in self.done:
            return self.done[code]
        if self.answer is not None:
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer
        self.funds -= 40_000 * json["quantity"]
        self.done[code] = _Response(200, _bought([ACC] * json["quantity"], amount=40_000 * json["quantity"]))
        return self.done[code]


@pytest.fixture
def site(monkeypatch):
    return Site(monkeypatch)


@pytest.fixture
def selling(repo, site):  # noqa: F811
    telegram = FakeTelegram()
    fulfiller = Fulfiller(repo, FakeFatCat(), 200, [Supplier(MITA, MitaClient("https://m/api", KEY))])
    bot = StoreBot(_settings(), repo, telegram, "test_store_bot", fulfiller=fulfiller, executor=InlineExecutor())
    bot.sync_upstream()
    assert site.gets == 0, "chưa bật thì không gọi mạng"
    bot.handle_update(_click(ADMIN, "spl:mita:on", "boss"))
    product = next(p for p in repo.list_products(include_inactive=True) if p.supplier == MITA)
    assert not product.active, "món mới để ẩn cho admin chọn mở"
    fulfiller.set_markup(Markup("vnd", 5_000), product.id)
    bot.handle_update(_click(ADMIN, f"a:tg:{product.id}", "boss"))
    repo.adjust_balance(BUYER, 200_000, "test", "admin")
    return bot, repo.get_product(product.id)


def _buy(bot, product, quantity=1):
    bot.handle_update(_click(BUYER, f"bc:{product.id}:{quantity}:n1"))
    return bot.repo.get_order(bot.repo.list_orders(BUYER, 1)[0].id)


def test_can_khoa_va_khai_du_cho():
    env = {"STORE_BOT_TOKEN": "x", "STORE_ADMIN_IDS": "1"}
    assert extra_suppliers(load_settings(env)) == ()
    found = extra_suppliers(load_settings({**env, "MITA_API_KEY": " k "}))
    assert [s.code for s in found] == [MITA] and isinstance(found[0].client, MitaClient)
    assert MITA in ICONS and LABELS[MITA] == "MITA" and len(set(MARKUP_TARGETS.values())) == len(MARKUP_TARGETS)


def test_mua_giao_ngay_va_ghi_dung_von(selling, site):
    bot, product = selling
    assert product.price == 45_000 and "@nguoiban" not in product.description
    order = _buy(bot, product, 2)
    assert order.status == "done" and order.items == ["a@x.com|p w|2FA: ABC"] * 2
    assert site.posts == [(REF, 2, f"{request_id(order.id, REF)}-{REF[-12:]}")]
    assert bot.repo.order_cost(order.id) == 80_000 and bot.repo.upstream_funds(MITA) == 120_000


def test_mat_mang_thi_cho_admin_va_mua_lai_khong_tru_hai_lan(selling, site):
    bot, product = selling
    site.answer = requests.ReadTimeout(f"https://m/api?key={KEY}")
    order = _buy(bot, product)
    assert bot.repo.unclear_call(order.id) is not None and len(site.posts) == 1, "không tự mua lại"
    site.answer = None
    bot.handle_update(_click(ADMIN, f"a:ur:{order.id}", "boss"))
    bot.handle_update(_click(ADMIN, f"a:ury:{order.id}", "boss"))
    assert site.posts[0][2] == site.posts[1][2] and bot.repo.get_order(order.id).status == "done"


@pytest.mark.parametrize("message, refunded", [("Sản phẩm đã hết hàng", True), ("Inventory not enough", True),
                                               ("Đơn mua đang được xử lý", False), ("Idempotency conflict", False)])
def test_409_chi_hoan_khi_noi_ro_het_hang(selling, site, message, refunded):
    bot, product = selling
    site.answer = _Response(409, {"success": False, "message": message})
    order = _buy(bot, product)
    assert (order.status == "failed") is refunded
    assert bot.repo.get_user(BUYER).balance == (200_000 if refunded else 155_000)


@pytest.mark.parametrize("status, payload, kind, code", [
    (200, _bought([ACC]), DELIVERED, 200),
    (200, _bought([ACC, ACC]), DELIVERED, 200),  # tặng thêm: giao đúng số khách mua
    (200, _bought([]), PENDING, 200),
    (200, _bought([], status="paid"), PENDING, 200),
    (200, {"success": False, "message": "?"}, PENDING, 200),
    (200, "<html>", PENDING, 200),
    (503, {"success": False}, PENDING, 503),
    (400, {"success": False, "message": "Số dư không đủ", "payment": {"balance": 1}}, REJECTED, 402),
    (404, {"success": False}, REJECTED, 404),
])
def test_ket_qua_mua(site, status, payload, kind, code):
    site.answer = _Response(status, payload)
    result = MitaClient("https://m", KEY).buy(REF, 1, "aistore-7-64f0c0f2b90c")
    assert (result.kind, result.status_code) == (kind, code)
    assert len(result.items) <= 1 and (kind == DELIVERED or "a@x.com" not in repr(result))


def test_429_nghi_du_gio_khong_goi_them(site):
    now = [0.0]
    client = MitaClient("https://m", KEY, clock=lambda: now[0])
    site.answer = _Response(429, {"success": False}, {"Retry-After": "300"})
    assert client.buy(REF, 1, "aistore-7").kind == REJECTED
    with pytest.raises(NotSent):
        client.buy(REF, 1, "aistore-8")
    with pytest.raises(UpstreamError):
        client.products()
    assert len(site.posts) == 1 and site.gets == 0
    now[0] = 301.0
    assert client.balance() == 200_000


def test_chi_lay_mon_giao_tai_khoan_ngay_bang_vnd(site):
    site.items = [_item("a1", stock=None), _item("a2", amount=1000.2, needs={"quantityFixed": 1}), _item("s1", kind="slot"),
                  _item("u1", kind="upgrade_account"), _item("e1", needs={"customerEmail": True}),
                  _item("d1", currency="USD"), _item("g1", amount=0), "hỏng"]
    rows = MitaClient("https://m", KEY).products()
    assert [(r["ref"], r["price_vnd"], r["stock"], r.get("max_quantity")) for r in rows] == [("a1", 40_000, 0, None), ("a2", 1001, 9, 1)]
    for items in ([], [_item("s1", kind="slot")]):
        site.items = items
        with pytest.raises(UpstreamError):
            MitaClient("https://m", KEY).products()  # rỗng không được ẩn hết món đang bán


def test_loi_khong_lo_khoa(monkeypatch):
    def fail(*args, **kwargs):
        raise requests.ConnectionError(f"https://m/products?key={KEY}")

    monkeypatch.setattr(mita.requests, "get", fail)
    with pytest.raises(UpstreamError) as caught:
        MitaClient("https://m", KEY).products()
    assert KEY not in str(caught.value) and caught.value.__suppress_context__


def test_can_ma_chong_trung():
    with pytest.raises(ValueError):
        MitaClient("https://m", KEY).buy(REF, 1)


@pytest.mark.parametrize("balance, shown", [(None, "ví <b>chưa đọc được</b>"), (0, "ví <b>0đ</b>")])
def test_trang_admin_mo_duoc_khi_chua_doc_duoc_vi(balance, shown):
    stat = msg.SupplierStat(MITA, True, balance, 2, 0, 0, 0, (0, 0), 0, 0, None, 0, 0, 0, 0, 0, 0)
    stats = {"revenue_today": 0, "profit_today": 0, "orders_today": 0}
    text = msg.admin_home(defaultdict(int, stats), [stat])
    assert f"MITA: {shown} · 2 món còn hàng" in text

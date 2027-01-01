"""PLAN-284: món MITA nâng chính chủ (cần email / số điện thoại khách), nguồn làm tay, bot tự hỏi lại. Không gọi mạng."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from store import bot as bot_module
from store import customer_input, mita
from store.bot import StoreBot
from store.db import StoreError
from store.fulfill import Fulfiller
from store.mita import MitaClient, _product_row
from store.pricing import Markup
from store.suppliers import MITA, Supplier
from store.upstream import DELIVERED
from tests.test_store_bot import (ADMIN, BUYER, FakeFatCat, FakeTelegram, InlineExecutor, _click, _settings,
                                  repo)  # noqa: F401
from tests.test_store_mita import ACC, KEY, _bought, _item, _Response

SLOT = "6b2e70eeca9f7ae66c21f1ce"
MAIL = "khach@gmail.com"


def _slot(**extra):
    return {**_item(SLOT, "slot", 110_000, needs={"customerEmail": True, "quantityFixed": 1}), "name": "SLOT GEMINI PRO 12 THÁNG", **extra}


def _upgrade(name):
    return {**_item(kind="upgrade_account", needs={"customerAccounts": True}), "name": name}


class Site:
    def __init__(self, monkeypatch):
        self.funds, self.items, self.posts, self.looked, self.order = 500_000, [_slot(), _item()], [], [], {"status": "paid"}
        self.buy_status = "paid"
        monkeypatch.setattr(mita.requests, "get", self.get)
        monkeypatch.setattr(mita.requests, "post", self.post)

    def get(self, url, params, timeout):
        if url.endswith("/balance"):
            return _Response(200, {"success": True, "currency": "VND", "balance": self.funds})
        if url.endswith("/orders"):
            self.looked.append(params["orderCode"])
            return _Response(200, {"success": True, "orders": [{"orderCode": params["orderCode"], **self.order}]})
        return _Response(200, {"success": True, "products": self.items})

    def post(self, url, json, headers, timeout):
        self.posts.append({k: v for k, v in json.items() if k != "key"})
        self.funds -= 110_000
        answer = _bought([], self.buy_status, 110_000)
        del answer["delivery"]
        return _Response(200, answer)


@pytest.fixture
def shop(repo, monkeypatch):  # noqa: F811
    site, telegram = Site(monkeypatch), FakeTelegram()
    fulfiller = Fulfiller(repo, FakeFatCat(), 200, [Supplier(MITA, MitaClient("https://m/api", KEY))])
    bot = StoreBot(_settings(), repo, telegram, "test_store_bot", fulfiller=fulfiller, executor=InlineExecutor())
    bot.handle_update(_click(ADMIN, "spl:mita:on", "boss"))
    product = next(p for p in repo.list_products(include_inactive=True) if p.needs)
    fulfiller.set_markup(Markup("vnd", 11_000), product.id)
    bot.handle_update(_click(ADMIN, f"a:tg:{product.id}", "boss"))
    repo.adjust_balance(BUYER, 300_000, "test", "admin")
    return bot, repo.get_product(product.id), site


def _type(bot, text, user=BUYER):
    bot.handle_update({"message": {"chat": {"id": user, "type": "private"}, "from": {"id": user, "username": "k"}, "text": text}})


def _buy(bot, product, nonce="n1"):
    bot.handle_update(_click(BUYER, f"ci:{product.id}"))
    _type(bot, MAIL)
    bot.handle_update(_click(BUYER, f"bc:{product.id}:1:{nonce}:{product.price}"))
    return bot.repo.get_order(bot.repo.list_orders(BUYER, 1)[0].id)


def _poll(bot):
    bot._working_checked = -1e9
    bot.retry_pending()


def _said(bot):
    return str(bot.tg.__dict__)


@pytest.mark.parametrize("kind, text, value", [
    ("email", " Ten.Khach+1@Gmail.com ", "ten.khach+1@gmail.com"), ("email", "a@b.com matkhau123", None),
    ("email", "a@b.com|pass", None), ("email", "a@b.com:pass", None), ("email", "0912345678", None), ("email", "a@b", None),
    ("phone", "+84 912 345 678", "0912345678"), ("phone", "0912.345.678", "0912345678"), ("phone", "123456", None),
    ("phone", "0912345678 matkhau", None),
])
def test_chi_nhan_dung_email_hoac_so_dien_thoai(kind, text, value):
    assert customer_input.clean(kind, text) == value


def test_chi_mo_mon_khong_doi_mat_khau():
    kinds = {name: (_product_row(_upgrade(name)) or {}).get("needs") for name in (
        "Slot Youtube Premium 30D BHF", "FPT Play Premium chính chủ 3 tháng BHF", "FPT Play Premium TV 1 tháng BHF",
        "Nâng cấp VieON VIP chính chủ 30 ngày BHF", "Copilot kèm Microsoft Office 1 tháng BHF")}
    assert list(kinds.values()) == ["email", "phone", None, None, None]
    row = _product_row(_slot())
    assert (row["needs"], row["max_quantity"]) == ("email", 1)
    assert _product_row(_item(kind="slot", needs={"customerEmail": True, "slotMonths": True})) is None
    assert _product_row(_item(needs={"customerEmail": True})) is None, "món thường mà đòi email: chưa rõ, bỏ"


def test_hoi_email_roi_moi_cho_mua(shop):
    bot, product, site = shop
    assert product.needs == "email" and "không cần mật khẩu" in bot_module.msg.product_detail(product, 0)
    bot.handle_update(_click(BUYER, f"q:{product.id}:1"))
    assert "Gõ <b>email</b>" in _said(bot) and "Nâng cấp cho" not in _said(bot)
    bot.handle_update(_click(BUYER, f"bc:{product.id}:1:x:{product.price}"))  # nút cũ, chưa có email
    assert bot.repo.list_orders(BUYER) == [] and bot.repo.get_user(BUYER).balance == 300_000
    _type(bot, "khach@gmail.com matkhau")
    assert "Chưa đúng" in _said(bot) and site.posts == []
    _type(bot, MAIL)
    assert f"Nâng cấp cho: <b>{MAIL}</b>" in _said(bot)


def test_nguon_lam_tay_bot_tu_hoi_toi_khi_xong(shop):
    bot, product, site = shop
    order = _buy(bot, product)
    assert site.posts == [{"product_id": SLOT, "quantity": 1, "customer_email": MAIL}]
    assert order.status == "pending" and order.customer_input == MAIL and bot.repo.is_working(order.id)
    assert bot.repo.unclear_orders() == [] and "chưa rõ" not in _said(bot), "không báo admin như đơn lỗi"
    _poll(bot)
    _poll(bot)
    assert site.looked == ["ORDER1"] * 2 and len(site.posts) == 1, "chỉ hỏi, không mua lại"
    site.order = {"status": "completed"}
    _poll(bot)
    done = bot.repo.get_order(order.id)
    assert done.status == "done" and done.items[0].startswith(f"Đã nâng cấp xong cho {MAIL}") and done.refunded == 0
    assert bot.repo.order_cost(order.id) == 110_000 and done.upstream_order_id == "ORDER1"
    _poll(bot)
    assert len(site.looked) == 3, "xong thì thôi hỏi"


def test_moi_email_chi_dung_cho_mot_don(shop):
    bot, product, site = shop
    _buy(bot, product)
    with pytest.raises(StoreError, match="need_input"):
        bot.repo.buy(BUYER, product.id, 1)


def test_nguon_huy_thi_admin_xu_ly_va_xong_muon_van_giao(shop):
    bot, product, site = shop
    order = _buy(bot, product)
    site.order = {"status": "cancelled"}
    _poll(bot)
    assert bot.repo.unclear_orders() == [order.id] and "«cancelled»" in _said(bot)
    assert bot.repo.get_order(order.id).status == "pending", "không tự hoàn khi ví nguồn đã trừ"
    _poll(bot)
    site.order = {"status": "completed"}
    _poll(bot)
    assert bot.repo.get_order(order.id).status == "done"


def test_qua_mot_ngay_bao_admin_mot_lan(shop):
    bot, product, site = shop
    order = _buy(bot, product)
    _poll(bot)
    assert "hơn 24 giờ" not in _said(bot)
    bot.repo.note_purchase(order.id, accepted_at=(datetime.now(timezone.utc) - timedelta(hours=25)).isoformat())
    _poll(bot)
    _poll(bot)
    texts = [m for m in bot.tg.sent if "hơn 24 giờ" in str(m)]
    assert len(texts) == len(bot.settings.admin_ids) and bot.repo.is_working(order.id)


def test_hoan_don_dang_lam_thi_thoi_hoi(shop):
    bot, product, site = shop
    order = _buy(bot, product)
    bot.handle_update(_click(ADMIN, f"a:uf:{order.id}", "boss"))
    bot.handle_update(_click(ADMIN, f"a:ufy:{order.id}", "boss"))
    assert bot.repo.get_order(order.id).status == "failed" and bot.repo.get_user(BUYER).balance == 300_000
    _poll(bot)
    assert site.looked == []


def test_mua_bang_qr_giu_email_toi_luc_tien_ve(shop):
    bot, product, site = shop
    bot.repo.adjust_balance(BUYER, -300_000, "test", "admin")
    bot.handle_update(_click(BUYER, f"bq:{product.id}:1"))
    assert bot.repo.latest_pending_topup(BUYER) is None, "chưa có email thì chưa ra QR"
    _type(bot, MAIL)
    bot.handle_update(_click(BUYER, f"bq:{product.id}:1"))
    topup = bot.repo.latest_pending_topup(BUYER)
    bot.handle_update(_click(ADMIN, f"a:tc:{topup.id}", "boss"))
    order = bot.repo.list_orders(BUYER, 1)[0]
    assert order.customer_input == MAIL and site.posts[0]["customer_email"] == MAIL


def test_khong_ban_qua_api_dai_ly_va_khong_ghep_nguon(shop):
    bot, product, _site = shop
    bot.repo.set_state(customer_input.key(BUYER, product.id), MAIL)
    with pytest.raises(StoreError, match="contact_only"):
        bot.repo.buy(BUYER, product.id, 1, source="api")
    other = bot.repo.list_products(include_inactive=True)
    main = next(p for p in other if p.id != product.id and p.upstream_id)
    assert "không ghép nguồn được" in bot.repo.link_fill(main.id, product.id)


def test_hang_tang_them_giao_chung_mon_cuoi():
    result = mita._result(_bought([ACC, ACC, {"user": "tang"}]), 2, 200, "")
    assert result.kind == DELIVERED and len(result.items) == 2
    assert result.items[1].endswith("\n🎁 Tặng thêm: tang")

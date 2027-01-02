"""PLAN-258: một món, nhiều nguồn. Khách trả giá món chính; bot lấy ở nguồn rẻ nhất còn bán, nguồn hết thì nguồn khác lên."""

from __future__ import annotations

import pytest

from store import fill, pricing
from store.bot import StoreBot
from store.repo.sourcing import _state_prefix
from store.fulfill import Fulfiller
from store.suppliers import FATCAT, TP, Supplier
from store.upstream import DELIVERED, REJECTED, BuyResult
from tests.test_store_bot import ADMIN, BUYER, FakeFatCat, FakeTelegram, InlineExecutor, _click, _settings, repo  # noqa: F401
from tests.parts import Parts

store_bot = Parts("store.bot", "store.screens")

FC_ROWS = [{"id": 7, "name": "Capcut Pro 30D BHF acc cấp", "price_vnd": 32_340, "regular_price_vnd": 32_340,
            "sale_qty": 0, "stock": 5, "max_quantity": 100, "description": ""}]


class FakeTP:
    def __init__(self):
        self.rows = [{"ref": "cc1", "name": "Capcut Pro 1M (FW)", "description": "", "price_vnd": 30_000, "stock": 9}]
        self.funds = 300_000
        self.calls: list[tuple] = []
        self.result: BuyResult | None = None

    def products(self):
        return [dict(r) for r in self.rows]

    def balance(self):
        return self.funds

    def snapshot(self):
        return self.funds, {}

    def buy(self, ref, quantity, request_id=None):
        self.calls.append((ref, quantity, request_id))
        if self.result is not None:
            return self.result
        self.funds -= self.rows[0]["price_vnd"] * quantity
        return BuyResult(DELIVERED, [f"tp-{i}" for i in range(quantity)], "ORDR1", self.rows[0]["price_vnd"] * quantity, 200)


@pytest.fixture
def shop(repo):  # noqa: F811
    telegram, fat, tp = FakeTelegram(), FakeFatCat(FC_ROWS), FakeTP()
    bot = StoreBot(_settings(), repo, telegram, "test_store_bot",
                   fulfiller=Fulfiller(repo, fat, 200, [Supplier(TP, tp)]), executor=InlineExecutor())
    bot.sync_upstream()
    bot.handle_update(_click(ADMIN, "spl:tp:on", "boss"))
    repo.adjust_balance(BUYER, 200_000, "test", "admin")
    return bot, telegram, fat, tp


def _items(bot):
    products = bot.repo.list_products(include_inactive=True)
    return (next(p for p in products if p.supplier == FATCAT), next(p for p in products if p.supplier == TP))


@pytest.fixture
def linked(shop):
    bot, telegram, fat, tp = shop
    main, backup = _items(bot)
    assert [(m.id, b.id) for m, b in bot.repo.fill_suggestions()] == [(main.id, backup.id)]
    bot.handle_update(_click(ADMIN, "afg", "boss"))
    bot.handle_update(_click(ADMIN, f"a:fa:{main.id}:{backup.id}", "boss"))
    assert bot.repo.get_product(backup.id).fill_for == main.id
    return bot, telegram, fat, tp, main, backup


def _buy(bot, product_id, quantity=1, nonce="n1"):
    bot.handle_update(_click(BUYER, f"bc:{product_id}:{quantity}:{nonce}"))
    return bot.repo.get_order(bot.repo.list_orders(BUYER, 1)[0].id)


# ---------- phép tính ----------

def test_floor_is_2000_or_5_percent():
    assert fill.floor(10_000) == 2_000 and fill.floor(33_000) == 2_000 and fill.floor(100_000) == 5_000
    assert fill.floor(100_000, 0) == 0 and fill.floor(100_000, 3_000) == 3_000


def test_pick_cheapest_usable_source():
    main = fill.Source(1, FATCAT, 32_000, 5, True, None, False)
    cheap = fill.Source(2, TP, 30_000, 9, True, None, True)
    thin = fill.Source(3, "tuno", 31_500, 9, True, None, True)  # lãi 1.500đ < 2.000đ
    on = {TP, "tuno"}
    assert fill.pick([main, cheap, thin], 33_000, 2_000, 1, on, {}).product_id == 2
    assert fill.pick([main, cheap], 33_000, 2_000, 1, set(), {}).product_id == 1  # TP tắt
    assert fill.pick([main, cheap], 33_000, 2_000, 1, on, {TP: 10_000}).product_id == 1  # ví TP thiếu
    assert fill.pick([main, cheap], 33_000, 2_000, 6, on, {}).product_id == 2  # FatCat chỉ còn 5
    assert fill.pick([main, cheap], 33_000, 2_000, 1, on, {}, skip={2}).product_id == 1


@pytest.mark.parametrize("a, b, same", [
    ("Capcut Pro 1M (FW)", "Capcut Pro 30D BHF acc cấp", True),
    ("Veo3 45K Credits (W25D)", "Veo3 45K Credits (BH 20D)", True),
    ("Chat GPT Plus 28-30D BHF", "CHATGPT PLUS 1M (FW)", True),
    ("Link Gemini Plus 12M", "Link Gemini AI Plus 12 tháng (KBH)", True),
    ("HMA VPN 30D (FW)", "HMA VPN (7 Days)", False),
    ("MUSE AI 1B TOKEN (NW)", "MUSE AI 30B TOKENS ( BH 6H )", False),
    ("Zoom Pro 14D (FW)", "Zoom Pro 28D (FW)", False),
    ("10M Credit API Claude 1 Tháng - BHF", "50M Credit API Claude 1 Tháng - BHF", False),  # triệu, không phải tháng
    ("10M Credit API Claude 1 Tháng - BHF", "10M Credits API Claude 30D (FW)", True),
    ("CHATGPT PLUS 1M (FW)", "CHAT GPT GO 1 THÁNG BHF", False),
])
def test_same_goods(a, b, same):
    assert fill.same_goods(a, b) is same


# ---------- trong bot ----------

def test_backup_is_hidden_and_main_keeps_its_price(linked):
    bot, _, _, _, main, backup = linked
    shown = [p.id for p in bot.repo.list_products()]
    assert main.id in shown and backup.id not in shown
    assert bot.repo.get_product(main.id).price == main.price == 33_000


def test_buys_at_cheaper_source_with_old_price(linked):
    bot, _, fat, tp, main, backup = linked
    order = _buy(bot, main.id)
    assert order.status == "done" and order.items == ["tp-0"]
    assert order.product_id == main.id and order.unit_price == 33_000  # khách thấy món chính, giá cũ
    assert fat.calls == [] and tp.calls[0][0] == "cc1"
    assert bot.repo.order_cost(order.id) == 30_000
    assert bot.repo.order_supplier(order.id) == TP


def test_thin_margin_source_is_not_used(linked):
    bot, _, fat, tp, main, _ = linked
    tp.rows[0]["price_vnd"] = 31_500  # lãi 1.500đ < 2.000đ
    bot.sync_extras()
    order = _buy(bot, main.id)
    assert order.status == "done" and tp.calls == [] and len(fat.calls) == 1


def test_margin_set_per_item(linked):
    bot, _, fat, tp, main, _ = linked
    bot.handle_update(_click(ADMIN, f"a:fm:{main.id}", "boss"))
    from tests.test_store_bot import _private
    bot.handle_update(_private(ADMIN, "5k", "boss"))
    assert bot.repo.fill_margin(main.id) == (5_000, True)
    _buy(bot, main.id)
    assert tp.calls == [] and len(fat.calls) == 1  # 30.000 + 5.000 > 33.000


def test_main_out_of_stock_fills_from_backup(linked):
    bot, _, fat, tp, main, _ = linked
    fat.rows[0]["stock"] = 0
    tp.rows[0]["price_vnd"] = 31_000  # rẻ hơn ít vẫn đủ lãi
    bot.sync_upstream()
    bot.sync_extras()
    shown = bot.repo.get_product(main.id)
    assert shown.on_sale and shown.stock == 9
    assert _buy(bot, main.id).items == ["tp-0"]


def test_main_dropped_by_fatcat_still_sold_from_backup(linked):
    bot, _, fat, _, main, _ = linked
    fat.rows = []
    bot.sync_upstream()
    assert main.id in [p.id for p in bot.repo.list_products()]
    assert _buy(bot, main.id).status == "done"


def test_backup_rejects_then_main_delivers_without_refund(linked):
    bot, _, fat, tp, main, _ = linked
    tp.result = BuyResult(REJECTED, status_code=409, message="out_of_stock")  # ví TP không đổi
    order = _buy(bot, main.id)
    assert order.status == "done" and order.items == ["fc-7-0"]
    assert order.unit_price == 33_000 and bot.repo.get_user(BUYER).balance == 200_000 - 33_000
    assert bot.repo.order_supplier(order.id) == FATCAT and len(tp.calls) == 1


def test_every_source_rejects_then_refund(linked):
    bot, _, fat, tp, main, _ = linked
    tp.result = BuyResult(REJECTED, status_code=409, message="out_of_stock")
    fat.results = [BuyResult(REJECTED, status_code=409, message="het")]
    order = _buy(bot, main.id)
    assert order.status == "failed" and bot.repo.get_user(BUYER).balance == 200_000


def test_supplier_off_uses_main_only(linked):
    bot, _, fat, tp, main, _ = linked
    bot.handle_update(_click(ADMIN, "spl:tp:off", "boss"))
    assert bot.repo.get_product(main.id).stock == 5
    _buy(bot, main.id)
    assert tp.calls == [] and len(fat.calls) == 1


def test_skip_and_unlink(shop):
    bot, _, _, _ = shop
    main, backup = _items(bot)
    bot.handle_update(_click(ADMIN, f"a:fn:{main.id}:{backup.id}", "boss"))
    assert bot.repo.fill_suggestions() == []
    assert bot.repo.link_fill(main.id, backup.id) is None
    bot.handle_update(_click(ADMIN, f"a:fu:{backup.id}", "boss"))
    assert bot.repo.get_product(backup.id).fill_for is None and not bot.repo.get_product(backup.id).active


def test_admin_screens_render(linked):
    bot, telegram, _, _, main, backup = linked
    for data in (f"a:p:{main.id}", f"a:fl:{main.id}", f"a:p:{backup.id}", "afg", "agp"):
        bot.handle_update(_click(ADMIN, data, "boss"))
        assert telegram.edits[-1][2]
    bot.handle_update(_click(ADMIN, f"a:fl:{main.id}", "boss"))
    assert "Capcut Pro 1M (FW)" in telegram.edits[-1][2] and "dự phòng" in telegram.edits[-1][2]


def test_customer_cannot_buy_backup_directly(linked):
    bot, _, _, tp, _, backup = linked
    bot.handle_update(_click(BUYER, f"bc:{backup.id}:1:n9"))
    assert tp.calls == [] and bot.repo.list_orders(BUYER, 1) == []


def test_pairs_below_margin_are_not_suggested(shop):
    bot, _, _, tp = shop
    tp.rows[0]["price_vnd"] = 31_500  # bán 33.000: lãi 1.500đ < 2.000đ
    bot.sync_extras()
    assert bot.repo.fill_suggestions() == []
    tp.rows[0]["price_vnd"] = 30_000  # giá về lại đủ lãi: tự hiện
    bot.sync_extras()
    assert len(bot.repo.fill_suggestions()) == 1


def _wallets(bot, fat, tp, fatcat, tpv):
    fat.funds, tp.funds = fatcat, tpv
    bot.fulfiller.refresh_funds(FATCAT)
    bot.fulfiller.refresh_funds(TP)


def test_waiting_order_moves_to_source_that_gets_funds(linked, monkeypatch):
    bot, _, fat, tp, main, _ = linked
    monkeypatch.setattr(store_bot, "WAITING_FUNDS_CHECK_SEC", 0)
    _wallets(bot, fat, tp, 0, 0)
    assert bot.restocking(bot.repo.get_product(main.id))  # khách được báo «giao sau ít phút»
    order = _buy(bot, main.id)
    assert order.status == "pending" and order.waiting_funds and bot.repo.order_supplier(order.id) == TP
    fat.funds = 500_000  # anh nạp FatCat, TP vẫn 0
    bot.retry_pending()
    done = bot.repo.get_order(order.id)
    assert done.status == "done" and done.items == ["fc-7-0"] and done.unit_price == 33_000
    assert tp.calls == [] and bot.repo.order_supplier(order.id) == FATCAT


def test_shown_wait_note_follows_the_source_used(linked):
    bot, _, fat, tp, main, _ = linked
    _wallets(bot, fat, tp, 500_000, 0)  # TP rẻ hơn nhưng ví 0: đơn sẽ lấy FatCat, giao ngay
    product = bot.repo.get_product(main.id)
    assert product.fill_supplier == FATCAT and not bot.restocking(product)


def test_backup_cannot_be_opened_separately(linked):
    bot, _, _, _, _, backup = linked
    bot.handle_update(_click(ADMIN, f"a:tg:{backup.id}", "boss"))
    assert not bot.repo.get_product(backup.id).active


# ---------- bảo hành của nguồn dự phòng, món đang ẩn (24/12) ----------

@pytest.mark.parametrize("main, backup, ok", [
    ("Chat GPT Plus 28-30D BHF", "CHATGPT GGPAY 1M (W12H)", False),
    ("CHATGPT PLUS 1M (FW)", "Chat GPT Plus UPI 30D (BH6H)", False),
    ("Surfshark VPN One 7D (FW)", "Surfshark VPN (7 Days)", False),  # không ghi bảo hành = không hứa
    ("Veo3 45K Credits (BH 20D)", "Veo3 45K Credits (W25D)", True),
    ("Capcut Pro 1M (FW)", "Capcut Pro 30D BHF acc cấp", True),
    ("Link Gemini AI Plus 12 tháng (KBH)", "Link Gemini Plus 12M", True),
])
def test_backup_warranty_never_shorter(main, backup, ok):
    assert fill.covers(main, backup) is ok


def test_shorter_warranty_is_not_suggested_linked_or_used(shop):
    bot, _tg, fat, tp = shop
    main, backup = _items(bot)
    assert bot.repo.link_fill(main.id, backup.id) is None
    bot.repo.update_product(backup.id, name="Capcut Pro 1M (W12H)")  # cặp ghép từ trước, bảo hành ngắn
    fat.rows = [{**FC_ROWS[0], "stock": 0}]
    bot.sync_upstream()
    assert bot.repo.get_product(main.id).stock == 0 and not bot.repo.fill_sources(main.id)[1][1]
    bot.repo.unlink_fill(backup.id)
    assert bot.repo.fill_suggestions() == []
    assert "Không ghép" in bot.repo.link_fill(main.id, backup.id)


def _offers(telegram):
    return [s for s in telegram.sent if "MÓN ĐANG ẨN" in s[1]]


def _price_up(bot):
    """Món nguồn thêm có lãi thì mới được mời mở bán."""
    bot.fulfiller.set_markup(pricing.decode("v5000"), None, TP)
    bot.sync_extras()


def test_hidden_goods_offered_once_and_opened_in_one_tap(shop):
    bot, telegram, _fat, tp = shop
    tp.rows.append({"ref": "w1", "name": "Wink VIP+ 1M (FW)", "description": "", "price_vnd": 90_000, "stock": 7})
    _price_up(bot)
    offers = _offers(telegram)
    assert len(offers) == 1 and "Wink VIP+" in offers[0][1] and "ghép dự phòng" in offers[0][1]
    bot.sync_extras()
    assert len(_offers(telegram)) == 1  # mỗi món báo một lần
    key = next(k for k in _batches(bot))
    bot.handle_update(_click(BUYER, f"uno:{key}:y"))  # khách không bấm được
    assert _batches(bot) == [key]

    bot.handle_update(_click(ADMIN, f"uno:{key}:y", "boss"))

    goods = {p.name: p for p in bot.repo.list_products(include_inactive=True)}
    assert goods["Wink VIP+ 1M (FW)"].active
    assert goods["Capcut Pro 1M (FW)"].fill_for == goods["Capcut Pro 30D BHF acc cấp"].id
    assert _batches(bot) == []


def _batches(bot):
    with bot.repo._read() as conn:
        return [k.removeprefix("unopened:") for k in _state_prefix(conn, "unopened:")]


def test_keep_hidden_is_remembered_with_reason(shop):
    bot, telegram, _fat, _tp = shop
    _price_up(bot)
    bot.handle_update(_click(ADMIN, f"uno:{_batches(bot)[0]}:n", "boss"))
    _main, item = _items(bot)
    assert not item.active and bot.repo.hidden_why()[item.id] == "admin chọn để ẩn"
    assert bot.repo.unopened(told=True) == []
    bot.handle_update(_click(ADMIN, f"a:tg:{item.id}", "boss"))
    bot.handle_update(_click(ADMIN, f"a:tg:{item.id}", "boss"))
    assert bot.repo.hidden_why()[item.id].startswith("admin ẩn ngày")


def test_offer_is_retried_when_telegram_fails(shop, monkeypatch):
    bot, _tg, _fat, _tp = shop
    monkeypatch.setattr(bot, "notify_admins", lambda *a, **k: [])
    _price_up(bot)
    assert _batches(bot) == [] and len(bot.repo.unopened()) == 1


def test_goods_of_a_failing_source_are_not_offered(shop):
    bot, telegram, _fat, tp = shop
    _main, item = _items(bot)
    bot.fulfiller.set_markup(pricing.decode("v5000"), None, TP)
    bot.repo.update_product(item.id, active=True)
    tp.result = BuyResult(REJECTED, [], None, None, 503)
    for n in ("a", "b"):
        assert _buy(bot, item.id, nonce=n).status == "failed"
    with bot.repo._tx() as conn:  # món khác cùng nguồn, chưa ai mở
        conn.execute("UPDATE products SET active = 0 WHERE id = ?", (item.id,))
    bot.sync_extras()
    assert _offers(telegram) == []
    with bot.repo._tx() as conn:  # nguồn giao lại được
        conn.execute("UPDATE orders SET status = 'done' WHERE id = (SELECT MAX(id) FROM orders)")
    bot.sync_extras()
    assert len(_offers(telegram)) == 1

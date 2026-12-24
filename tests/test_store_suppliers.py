"""PLAN-230: AI Store chạy nhiều nguồn. Nguồn thêm không có mã chống mua trùng nên mỗi đơn chỉ gửi lệnh một lần."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from store import tuno
from store.bot import StoreBot
from store.config import load_settings
from store.db import StoreRepository
from store.fulfill import Fulfiller
from store.pricing import Markup
from store.suppliers import EXTRA_ID_BASE, TUNO, Supplier, extra_suppliers
from store.tuno import TunoClient, find_items
from store.upstream import DELIVERED, PENDING, REJECTED, BuyResult, UpstreamError
from tests.test_store_bot import (ADMIN, BUYER, FakeFatCat, FakeTelegram, InlineExecutor, _click, _private, _settings,
                                  repo)  # noqa: F401

ROWS = [{"ref": "6", "name": "MUSE AI 1B TOKENS ( BH 6H )", "description": "mô tả nguồn", "price_vnd": 700, "stock": 8},
        {"ref": "7", "name": "MUSE AI 30B TOKENS ( BH 6H )", "description": "", "price_vnd": 20_000, "stock": 47}]


class FakeTuno:
    def __init__(self):
        self.rows = [dict(r) for r in ROWS]
        self.funds = 100_000
        self.balances: list = []  # kịch bản từng lần đọc ví; hết thì trả self.funds
        self.result: BuyResult | None = None
        self.charge = True
        self.calls: list[tuple] = []
        self.reads = 0
        self.ledger: dict[str, int] = {}

    def snapshot(self):
        return self.balance(), dict(self.ledger)

    def products(self):
        self.reads += 1
        return [dict(r) for r in self.rows]

    def balance(self):
        self.reads += 1
        value = self.balances.pop(0) if self.balances else self.funds
        if isinstance(value, Exception):
            raise value
        return value

    def buy(self, sku, quantity):
        self.calls.append((sku, quantity))
        if self.charge:
            self.funds -= quantity * next(r["price_vnd"] for r in self.rows if r["ref"] == sku)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result or BuyResult(DELIVERED, [f"tk-{sku}-{i}" for i in range(quantity)], "T1", status_code=200)


@pytest.fixture
def shop(repo):  # noqa: F811
    telegram, fat, tn = FakeTelegram(), FakeFatCat(), FakeTuno()
    fulfiller = Fulfiller(repo, fat, 200, [Supplier(TUNO, tn)])
    bot = StoreBot(_settings(), repo, telegram, "test_store_bot", fulfiller=fulfiller, executor=InlineExecutor())
    bot.sync_upstream()
    return bot, telegram, fat, tn


@pytest.fixture
def selling(shop):
    """Nguồn đã bật, Muse 1B đặt +2.000đ và đang bán; khách có 100.000đ."""
    bot, telegram, fat, tn = shop
    bot.handle_update(_click(ADMIN, "spl:tuno:on", "boss"))
    muse = _muse(bot)
    bot.fulfiller.set_markup(Markup("vnd", 2_000), muse.id)
    bot.handle_update(_click(ADMIN, f"a:tg:{muse.id}", "boss"))
    bot.repo.adjust_balance(BUYER, 100_000, "test", "admin")
    tn.reads = 0
    return bot, telegram, tn, _muse(bot)


def _muse(bot):
    return next(p for p in bot.repo.list_products(include_inactive=True) if p.upstream_ref == "6")


def _buy(bot, product, quantity=1, nonce="n1"):
    bot.handle_update(_click(BUYER, f"bc:{product.id}:{quantity}:{nonce}"))
    return bot.repo.get_order(bot.repo.list_orders(BUYER, 1)[0].id)


def _unclear(selling_, result=BuyResult(PENDING, message="ReadTimeout")):
    bot, telegram, tn, muse = selling_
    tn.result = result
    order = _buy(bot, muse)
    bot.retry_pending()
    return order


# ---------- tắt / bật, giá ----------

def test_off_by_default_never_calls_supplier(shop):
    bot, _, fat, tn = shop
    for _ in range(3):
        bot.sync_extras()
        bot.retry_pending()
    assert tn.reads == 0 and tn.calls == []
    assert all(p.supplier == "fatcat" for p in bot.repo.list_products(include_inactive=True))


def test_turn_on_brings_hidden_products_and_keeps_fatcat(shop):
    bot, telegram, fat, tn = shop
    before = {p.id: p for p in bot.repo.list_products()}
    bot.handle_update(_click(ADMIN, "spl:tuno:on", "boss"))
    muse = _muse(bot)
    assert (muse.active, muse.available, muse.cost, muse.price, muse.stock) == (False, True, 700, 700, 8)
    assert muse.upstream_id >= EXTRA_ID_BASE
    bot.sync_upstream()  # đồng bộ FatCat không được ẩn món của nguồn khác và ngược lại
    bot.sync_extras()
    assert _muse(bot).available
    assert {p.id: p for p in bot.repo.list_products()} == before


def test_cannot_open_at_cost_price(shop):
    bot, telegram, _, tn = shop
    bot.handle_update(_click(ADMIN, "spl:tuno:on", "boss"))
    muse = _muse(bot)
    bot.handle_update(_click(ADMIN, f"a:tg:{muse.id}", "boss"))
    assert not _muse(bot).active and "giá vốn" in telegram.answers[-1][0]


def test_global_markup_is_per_supplier(selling):
    bot, _, _, muse = selling
    assert muse.price == 2_700
    bot.fulfiller.set_markup(Markup("pct", 5_000))
    bot.sync_extras()
    assert _muse(bot).price == 2_700
    assert muse.id not in [r.product_id for r in bot.fulfiller.preview(None)]
    fat = {p.id: p.price for p in bot.repo.list_products() if p.supplier == "fatcat"}
    bot.handle_update(_click(ADMIN, "a:mka:-1:v3500", "boss"))
    prices = {p.upstream_ref: p.price for p in bot.repo.list_products(include_inactive=True) if p.supplier == TUNO}
    assert prices == {"6": 2_700, "7": 23_500}  # món có giá riêng giữ nguyên
    assert {p.id: p.price for p in bot.repo.list_products() if p.supplier == "fatcat"} == fat
    bot.sync_extras()
    assert {p.upstream_ref: p.price for p in bot.repo.list_products(include_inactive=True) if p.supplier == TUNO} == prices


def test_cannot_price_open_product_at_cost(selling):
    bot, telegram, _, muse = selling
    for data in (f"a:mka:{muse.id}:x", f"a:mka:{muse.id}:v0"):
        bot.handle_update(_click(ADMIN, data, "boss"))
        assert _muse(bot).price == 2_700 and "không còn lãi" in telegram.answers[-1][0]


def test_product_list_tabs_and_pages(selling):
    bot, telegram, tn, muse = selling
    tn.rows += [{"ref": f"m{i}", "name": f"Mail {i:02}", "description": "", "price_vnd": 280, "stock": 5} for i in range(15)]
    bot.sync_extras()

    def texts(data):
        bot.handle_update(_click(ADMIN, data, "boss"))
        return [b["text"] for row in telegram.edits[-1][3]["inline_keyboard"] for b in row]
    assert any("MUSE AI 1B" in t for t in texts("spl:tuno:l:s:0"))
    first, second = texts("spl:tuno:l:h:0"), texts("spl:tuno:l:h:1")
    assert "Sau ▶️" in first and "◀️ Trước" in second and "Sau ▶️" not in second
    assert sum("Mail" in t for t in first + second) == 15
    assert texts("spl:tuno:l:h:99") == second  # trang không còn thì về trang cuối


def test_write_capital_to_chosen_supplier(selling, repo):  # noqa: F811
    bot, _, _, _ = selling
    bot.handle_update(_click(ADMIN, "spl:tuno:capn", "boss"))
    bot.handle_update(_private(ADMIN, "20k nạp tay", "boss"))
    assert repo.capital_total(TUNO) == 120_000 and repo.capital_total() == 0
    row = repo.recent_capital(supplier=TUNO)[0]
    bot.handle_update(_click(ADMIN, f"a:vdy:{row['id']}", "boss"))
    assert repo.capital_total(TUNO) == 100_000


def test_fatcat_cannot_be_switched_off(selling):
    bot, _, _, _ = selling
    bot.handle_update(_click(ADMIN, "spl:fatcat:off", "boss"))
    assert any(p.supplier == "fatcat" for p in bot.repo.list_products())


def test_sync_keeps_edited_name_and_updates_cost(selling):
    bot, _, tn, muse = selling
    bot.repo.update_product(muse.id, name="Muse AI 1B", description="của shop")
    tn.rows[0].update(price_vnd=900, stock=3)
    bot.sync_extras()
    after = _muse(bot)
    assert (after.name, after.description, after.cost, after.price, after.stock) == ("Muse AI 1B", "của shop", 900, 2_900, 3)


def test_turn_off_stops_selling_and_back_on_keeps_choice(selling):
    bot, _, tn, muse = selling
    bot.handle_update(_click(ADMIN, "spl:tuno:off", "boss"))
    assert muse.id not in [p.id for p in bot.repo.list_products()]
    bot.handle_update(_click(ADMIN, "spl:tuno:on", "boss"))
    assert _muse(bot).on_sale and _muse(bot).price == 2_700


def test_missing_key_hides_products(selling):
    bot, _, _, muse = selling
    bot.fulfiller.extras.clear()
    bot.sync_extras()
    assert not _muse(bot).available


def test_one_supplier_down_does_not_block_the_other(selling):
    bot, _, tn, muse = selling
    tn.products = lambda: (_ for _ in ()).throw(UpstreamError("http 500"))
    bot.sync_extras()
    assert bot.sync_upstream()[0] == 2 and _muse(bot).available


# ---------- mua ----------

def test_buy_delivers_and_uses_own_wallet(selling):
    bot, telegram, tn, muse = selling
    fat_before = bot.repo.upstream_funds()
    order = _buy(bot, muse, 2)
    assert order.status == "done" and order.items == ["tk-6-0", "tk-6-1"]
    assert tn.calls == [("6", 2)]
    assert bot.repo.upstream_funds(TUNO) == 100_000 - 1_400 and bot.repo.upstream_funds() == fat_before
    assert bot.repo.order_cost(order.id) == 1_400
    assert any("Vốn TunoShop đã trừ: 1.400đ" in t for t in telegram.texts_to(ADMIN))


def test_cost_follows_real_charge(selling):
    bot, _, tn, muse = selling
    tn.balances = [100_000, 99_400]  # nguồn đang giảm giá: trừ 600đ thay vì 700đ
    assert bot.repo.order_cost(_buy(bot, muse).id) == 600


def test_timeout_never_buys_twice_and_never_refunds(selling):
    bot, telegram, tn, muse = selling
    order = _unclear(selling)
    for _ in range(5):
        bot.retry_pending()
        bot.fulfiller.attempt(order.id)
    assert len(tn.calls) == 1
    assert bot.repo.get_order(order.id).status == "pending"
    assert bot.repo.get_user(BUYER).balance == 100_000 - 2_700
    alerts = [t for t in telegram.texts_to(ADMIN) if "chưa rõ TunoShop" in t]
    assert len(alerts) == 1 and "đã trừ 700đ" in alerts[0]


def test_lost_admin_alert_is_sent_again(selling, monkeypatch):
    bot, telegram, tn, muse = selling
    real = telegram.send_message
    monkeypatch.setattr(telegram, "send_message", lambda *a, **k: None)  # Telegram ReadTimeout
    order = _unclear(selling)
    assert not bot.repo.unclear_call(order.id).get("notified")
    monkeypatch.setattr(telegram, "send_message", real)
    bot.retry_pending()
    bot.retry_pending()
    assert len([t for t in telegram.texts_to(ADMIN) if "chưa rõ TunoShop" in t]) == 1


def test_customer_is_told_once_when_order_gets_stuck(selling, monkeypatch):
    bot, telegram, tn, muse = selling
    real = telegram.send_broadcast
    monkeypatch.setattr(telegram, "send_broadcast", lambda *a, **k: ("error", 0))
    order = _unclear(selling)
    monkeypatch.setattr(telegram, "send_broadcast", real)
    bot.retry_pending()
    bot.retry_pending()
    bot.handle_update(_click(ADMIN, f"a:ury:{order.id}", "boss"))  # mua lại vẫn kẹt: không nhắn khách lần nữa
    bot.retry_pending()
    told = [html for chat, html, _ in telegram.broadcasts if chat == BUYER and "đang chậm" in html]
    assert len(tn.calls) == 2 and len(told) == 1
    assert "không cần mua lại" in told[0] and "Tuno" not in told[0]
    bot.handle_update(_click(BUYER, f"o:{order.id}"))
    assert "đang chậm" in telegram.answers[-1][0]


def test_exception_while_buying_is_unclear(selling):
    bot, _, tn, muse = selling
    tn.result = RuntimeError("boom")
    order = _buy(bot, muse)
    assert bot.repo.unclear_call(order.id) is not None and len(tn.calls) == 1


@pytest.mark.parametrize("charge, status", [(False, "failed"), (True, "pending")])
def test_rejection_refunds_only_when_wallet_unchanged(selling, charge, status):
    bot, _, tn, muse = selling
    tn.charge, tn.result = charge, BuyResult(REJECTED, status_code=409, message="het hang")
    order = _buy(bot, muse)
    assert order.status == status
    assert bot.repo.get_user(BUYER).balance == (100_000 if status == "failed" else 97_300)


def test_rejection_with_unreadable_wallet_is_unclear(selling):
    bot, _, tn, muse = selling
    tn.balances = [100_000, UpstreamError("timeout")]
    tn.result = BuyResult(REJECTED, status_code=400, message="x")
    order = _buy(bot, muse)
    assert order.status == "pending" and bot.repo.unclear_call(order.id)["after"] is None


def test_wallet_unreadable_before_means_no_purchase_then_retry(selling):
    bot, _, tn, muse = selling
    tn.balances = [UpstreamError("timeout")]
    order = _buy(bot, muse)
    assert tn.calls == [] and order.status == "pending" and bot.repo.unclear_call(order.id) is None
    assert bot.fulfiller.attempt(order.id)[2] and len(tn.calls) == 1


def test_low_wallet_waits_then_delivers_after_topup(selling):
    bot, telegram, tn, muse = selling
    tn.funds = 100  # cache vẫn ghi 100.000đ: phát hiện thiếu ngay trước khi gửi lệnh
    order = _buy(bot, muse)
    assert order.waiting_funds and tn.calls == []
    assert any("chờ anh nạp ví TunoShop" in t for t in telegram.texts_to(ADMIN))
    assert bot.repo.waiting_summary() == (0, 0) and bot.repo.waiting_summary(TUNO) == (1, 700)
    tn.funds = 50_000
    bot._funds_checked = -1e9
    bot.retry_pending()
    assert bot.repo.get_order(order.id).status == "done" and len(tn.calls) == 1


def test_two_processes_claim_once(selling, repo):  # noqa: F811
    bot, _, tn, muse = selling
    order = repo.buy(BUYER, muse.id, 1)
    other = StoreRepository(repo.path)
    assert repo.claim_purchase(order.id) is not None and other.claim_purchase(order.id) is None
    second = repo.buy(BUYER, muse.id, 1)
    assert other.claim_purchase(second.id) is None  # mỗi nguồn một lệnh tại một thời điểm
    repo.release_purchase(order.id)
    assert other.claim_purchase(second.id) is not None


def test_crash_mid_purchase_becomes_unclear(selling, repo):  # noqa: F811
    bot, telegram, tn, muse = selling
    order = repo.buy(BUYER, muse.id, 1)
    repo.claim_purchase(order.id)
    bot.retry_pending()
    assert repo.unclear_call(order.id) is None  # có thể tiến trình kia vẫn đang gọi
    old = (datetime.now(timezone.utc) - timedelta(minutes=6)).isoformat(timespec="seconds")
    repo.note_purchase(order.id, at=old)
    bot.retry_pending()
    assert repo.unclear_call(order.id) is not None and tn.calls == []


# ---------- admin xử lý đơn chưa rõ ----------

def test_admin_supplies_goods(selling):
    bot, telegram, tn, muse = selling
    order = _unclear(selling)
    bot.handle_update(_click(ADMIN, f"a:ug:{order.id}", "boss"))
    bot.handle_update(_private(ADMIN, "a\nb", "boss"))
    assert bot.repo.get_order(order.id).status == "pending"  # sai số lượng: chưa giao
    bot.handle_update(_private(ADMIN, "mail|pass", "boss"))
    done = bot.repo.get_order(order.id)
    assert (done.status, done.items) == ("done", ["mail|pass"]) and bot.repo.order_cost(order.id) == 700
    assert any("mail|pass" in t for t in telegram.texts_to(BUYER))


def test_admin_rebuy_needs_confirm_and_runs_once(selling):
    bot, _, tn, muse = selling
    order = _unclear(selling)
    tn.result = None
    bot.handle_update(_click(ADMIN, f"a:ur:{order.id}", "boss"))
    assert len(tn.calls) == 1
    bot.handle_update(_click(ADMIN, f"a:ury:{order.id}", "boss"))
    bot.handle_update(_click(ADMIN, f"a:ury:{order.id}", "boss"))
    assert len(tn.calls) == 2 and bot.repo.get_order(order.id).status == "done"


def test_admin_refund_once(selling):
    bot, telegram, tn, muse = selling
    order = _unclear(selling)
    bot.handle_update(_click(ADMIN, f"a:uf:{order.id}", "boss"))
    assert bot.repo.get_user(BUYER).balance == 97_300
    for _ in range(2):
        bot.handle_update(_click(ADMIN, f"a:ufy:{order.id}", "boss"))
    assert bot.repo.get_user(BUYER).balance == 100_000
    assert bot.repo.get_order(order.id).status == "failed"
    assert any("chưa lấy được hàng" in t for t in telegram.texts_to(BUYER))


def test_refund_blocked_while_purchase_in_flight_and_for_fatcat(selling, repo):  # noqa: F811
    bot, _, tn, muse = selling
    order = repo.buy(BUYER, muse.id, 1)
    repo.claim_purchase(order.id)
    bot.handle_update(_click(ADMIN, f"a:ufy:{order.id}", "boss"))
    assert repo.get_order(order.id).status == "pending"
    gemini = next(p for p in repo.list_products() if p.upstream_id == 49)
    fat = repo.buy(BUYER, gemini.id, 1)
    bot.handle_update(_click(ADMIN, f"a:ufy:{fat.id}", "boss"))
    assert repo.get_order(fat.id).status == "pending"


def test_customer_cannot_use_admin_buttons(selling):
    bot, _, tn, muse = selling
    order = _unclear(selling)
    bot.handle_update(_click(BUYER, f"a:ufy:{order.id}"))
    bot.handle_update(_click(BUYER, "spl:tuno:off"))
    assert bot.repo.get_order(order.id).status == "pending" and bot.fulfiller.enabled(TUNO)


# ---------- sổ vốn ----------

def test_wallet_books_are_separate(selling, repo):  # noqa: F811
    bot, telegram, tn, muse = selling
    assert repo.capital_total(TUNO) == 100_000 and repo.capital_total() == 0
    tn.funds += 50_000
    bot.sync_extras()
    assert repo.capital_total(TUNO) == 150_000 and repo.capital_total() == 0
    assert any("Ví TunoShop tăng +50.000đ" in t for t in telegram.texts_to(ADMIN))
    _buy(bot, muse)
    assert repo.cashflow(None)["capital_used"] == 0 and repo.supplier_cost(TUNO) == 700


def test_unclear_order_does_not_freeze_fatcat_books(selling, repo):  # noqa: F811
    bot, _, tn, muse = selling
    _unclear(selling)
    bot.fulfiller.client.funds += 70_000
    bot.sync_upstream()
    assert repo.capital_total() == 70_000


def test_admin_screens_render(selling):
    bot, telegram, tn, muse = selling
    order = _unclear(selling)
    for data in ("adm", "agf", "agp", "ap", "as", "acf", "avl", "amk", "amp", "async", "acf0", "spl:tuno", "spl:fatcat", "spl:tuno:price", "spl:tuno:own",
                 "spl:tuno:cap", "spl:fatcat:cap", "spl:shop:l:s:0", "a:mkh:-1", "a:mkp:-1:v3000", f"a:p:{muse.id}",
                 f"a:mkh:{muse.id}", f"a:mkp:{muse.id}:v3000", f"a:uv:{order.id}", f"a:uw:{order.id}"):
        telegram.edits.clear()
        bot.handle_update(_click(ADMIN, data, "boss"))
        assert telegram.edits or data.startswith("a:uw"), data
    bot.handle_update(_click(ADMIN, "adm", "boss"))
    assert "TunoShop: ví" in telegram.edits[-1][2] and "FatCat giao" not in telegram.edits[-1][2]


# ---------- migration ----------

def test_migrate_old_database(tmp_path):
    path = str(tmp_path / "old.sqlite")
    StoreRepository(path).migrate()
    with sqlite3.connect(path) as conn:
        conn.execute("DROP INDEX idx_products_supplier_ref")
        for table, column in (("products", "supplier"), ("products", "upstream_ref"), ("capital", "supplier"),
                              ("orders", "upstream_state"), ("orders", "upstream_call")):
            conn.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        conn.execute("INSERT INTO products(name, description, price, upstream_id, upstream_cost, created_at) "
                     "VALUES ('a', '', 10, 5, 8, 'x')")
    old = StoreRepository(path)
    assert old.list_products()[0].supplier == "fatcat"  # web đọc trước khi migrate
    old.migrate()
    old.migrate()
    assert old.list_products()[0].supplier == "fatcat" and old.capital_total() == 0


# ---------- client ----------

class _Response:
    def __init__(self, status, payload):
        self.status_code, self._payload = status, payload
        self.text = payload if isinstance(payload, str) else json.dumps(payload)

    def json(self):
        if isinstance(self._payload, str):
            raise ValueError
        return self._payload


def test_client_normalises_products_and_hides_personal_data(monkeypatch):
    answers = {"/products": {"products": [
        {"sku": "MUSE-4B", "name": "MUSE AI 4B TOKENS", "unitPrice": "1500", "stock": 221, "warrantyHours": 6, "active": True},
        {"sku": "7", "name": "MUSE AI 30B ( BH 6H )", "unitPrice": "20000", "stock": "47", "warrantyHours": 6},
        {"sku": "x", "name": "hỏng", "unitPrice": None}]}, "/me": {"user": {"balance": "1234", "lastIp": "1.2.3.4"}, "ledger": [
        {"kind": "purchase", "amount": "-1500", "reference": "order:8e462381-aa", "user_name": "x"},
        {"kind": "deposit", "amount": "10000", "reference": "bank:1"}]}}
    seen = []

    def get(url, headers, timeout):
        seen.append((url, headers))
        return _Response(200, answers[url.removeprefix("https://t/api/v1")])
    monkeypatch.setattr(tuno.requests, "get", get)
    client = TunoClient("https://t/api/v1", "k")
    rows = client.products()
    assert [(r["ref"], r["name"], r["price_vnd"], r["stock"]) for r in rows] == [
        ("MUSE-4B", "MUSE AI 4B TOKENS (BH 6H)", 1_500, 221), ("7", "MUSE AI 30B ( BH 6H )", 20_000, 47)]
    assert client.balance() == 1_234 and seen[0][1] == {"Authorization": "Bearer k"}
    assert client.snapshot() == (1_234, {"order:8e462381-aa": 1_500})
    answers["/products"] = {"products": []}
    with pytest.raises(UpstreamError):
        client.products()  # danh sách rỗng không được ẩn hết món


@pytest.mark.parametrize("status, payload, kind", [
    (200, {"order": {"id": 9, "items": ["a|b"]}}, DELIVERED),
    (201, {"content": "a|b\n"}, DELIVERED),
    (200, {"ok": True}, PENDING),
    (200, {"items": ["a", "b"]}, PENDING),  # thừa món: không đoán
    (200, "<html>", PENDING),
    (502, "bad gateway", PENDING),
    (409, {"error": "out of stock"}, REJECTED),
])
def test_client_buy_only_trusts_exact_goods(monkeypatch, status, payload, kind):
    sent = []
    monkeypatch.setattr(tuno.requests, "post",
                        lambda url, json, headers, timeout: sent.append(json) or _Response(status, payload))
    monkeypatch.setattr(tuno.requests, "get", lambda *a, **k: _Response(200, {"products": [
        {"sku": "6", "unitPrice": "700", "cookieFormats": ["muse_raw", "muse_json"]}]}))
    result = TunoClient("https://t", "k").buy("6", 1)
    assert result.kind == kind and sent == [{"sku": "6", "quantity": 1, "format": "muse_raw"}]
    assert "a|b" not in repr(result) or kind == DELIVERED


def test_find_items_rejects_odd_shapes():
    assert find_items([], 1) is None and find_items({"items": [{"x": 1}]}, 1) is None
    assert find_items({"items": ["", "a"]}, 2) is None


def test_settings_key_optional():
    env = {"STORE_BOT_TOKEN": "x", "STORE_ADMIN_IDS": "1"}
    assert extra_suppliers(load_settings(env)) == ()
    assert [s.code for s in extra_suppliers(load_settings({**env, "TUNO_API_KEY": "k"}))] == [TUNO]


def test_unknown_format_means_not_sent(monkeypatch):
    posts = []
    monkeypatch.setattr(tuno.requests, "post", lambda *a, **k: posts.append(1))
    monkeypatch.setattr(tuno.requests, "get", lambda *a, **k: _Response(503, "x"))
    with pytest.raises(tuno.NotSent):
        TunoClient("https://t", "k").buy("6", 1)
    assert posts == []
    assert [tuno._format(p) for p in ({"formatEnabled": True}, {"formatEnabled": False})] == ["full", None]


def test_not_sent_order_is_retried(selling):
    bot, _, tn, muse = selling
    tn.charge, tn.result = False, tuno.NotSent("x")
    order = _buy(bot, muse)
    assert order.status == "pending" and bot.repo.unclear_call(order.id) is None
    tn.charge, tn.result = True, None
    assert bot.fulfiller.attempt(order.id)[2]


def test_supplier_history_names_the_order_and_exact_charge(selling):
    """Anh vừa nạp thêm đúng lúc mua: số dư không giảm, lịch sử ví vẫn chỉ ra đơn và số tiền."""
    bot, telegram, tn, muse = selling
    tn.balances = [100_000, 150_000]
    tn.result = BuyResult(REJECTED, status_code=409, message="x")
    real = tn.buy

    def buy(sku, quantity):
        tn.ledger["order:8e462381-1111"] = 650
        return real(sku, quantity)
    tn.buy = buy
    order = _buy(bot, muse)
    bot.retry_pending()
    assert order.status == "pending"
    assert any("#8E462381" in t for t in telegram.texts_to(ADMIN))
    done, newly = bot.fulfiller.supply_unclear(order.id, ["mail|pass"])
    assert newly and done.upstream_order_id == "8E462381" and bot.repo.order_cost(order.id) == 650

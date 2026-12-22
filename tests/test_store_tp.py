"""PLAN-257: nguồn TP (bot.zero4h.com). Có mã chống mua trùng: mọi lần gửi của một đơn dùng cùng request_id."""

from __future__ import annotations

import json

import pytest

from store_bot import tp
from store_bot.bot import StoreBot
from store_bot.config import load_settings
from store_bot.fulfill import Fulfiller
from store_bot.suppliers import TP, TUNO, Supplier, extra_suppliers
from store_bot.tp import TPClient, request_id
from store_bot.upstream import DELIVERED, PENDING, REJECTED, BuyResult, UpstreamError
from tests.test_store_bot import (ADMIN, BUYER, FakeFatCat, FakeTelegram, InlineExecutor, _click, _settings,
                                  repo)  # noqa: F401
from tests.test_store_suppliers import FakeTuno

ROWS = [{"ref": "5b0c-gpt", "name": "ChatGPT Plus 1 tháng", "description": "", "price_vnd": 40_000, "stock": 9}]


class FakeTP:
    """Giống TP thật: cùng request_id thì trả lại đơn cũ, không trừ ví lần hai."""

    def __init__(self):
        self.funds = 200_000
        self.result: BuyResult | None = None
        self.calls: list[tuple] = []
        self.orders: dict[str, BuyResult] = {}

    def products(self):
        return [dict(r) for r in ROWS]

    def balance(self):
        return self.funds

    def snapshot(self):
        return self.funds, {}

    def buy(self, ref, quantity, request_id=None):
        self.calls.append((ref, quantity, request_id))
        if request_id in self.orders:
            return self.orders[request_id]
        result = self.result or BuyResult(DELIVERED, [f"acc-{i}" for i in range(quantity)], "ORDR1", 40_000 * quantity, 200)
        if result.kind != REJECTED:
            self.funds -= 40_000 * quantity
            self.orders[request_id] = result
        return result


@pytest.fixture
def selling(repo):  # noqa: F811
    telegram, fake = FakeTelegram(), FakeTP()
    fulfiller = Fulfiller(repo, FakeFatCat(), 200, [Supplier(TUNO, FakeTuno()), Supplier(TP, fake)])
    bot = StoreBot(_settings(), repo, telegram, "test_store_bot", fulfiller=fulfiller, executor=InlineExecutor())
    bot.sync_upstream()
    bot.handle_update(_click(ADMIN, "spl:tp:on", "boss"))
    gpt = _gpt(bot)
    assert not gpt.active and gpt.supplier == TP  # món mới để ẩn cho admin chọn mở
    from store_bot.pricing import Markup
    bot.fulfiller.set_markup(Markup("vnd", 5_000), gpt.id)
    bot.handle_update(_click(ADMIN, f"a:tg:{gpt.id}", "boss"))
    bot.repo.adjust_balance(BUYER, 200_000, "test", "admin")
    return bot, telegram, fake, _gpt(bot)


def _gpt(bot):
    return next(p for p in bot.repo.list_products(include_inactive=True) if p.upstream_ref == "5b0c-gpt")


def _buy(bot, product, quantity=1, nonce="n1"):
    bot.handle_update(_click(BUYER, f"bc:{product.id}:{quantity}:{nonce}"))
    return bot.repo.get_order(bot.repo.list_orders(BUYER, 1)[0].id)


def test_off_by_default_and_needs_key():
    assert [s.code for s in extra_suppliers(load_settings({"STORE_BOT_TOKEN": "x", "STORE_ADMIN_IDS": "1"}))] == []
    found = extra_suppliers(load_settings({"STORE_BOT_TOKEN": "x", "STORE_ADMIN_IDS": "1", "TP_API_KEY": " k "}))
    assert [s.code for s in found] == [TP] and isinstance(found[0].client, TPClient)


def test_buy_sends_order_id_and_delivers(selling):
    bot, telegram, fake, gpt = selling
    order = _buy(bot, gpt, 2)
    assert order.status == "done" and order.items == ["acc-0", "acc-1"]
    assert fake.calls == [("5b0c-gpt", 2, request_id(order.id, "5b0c-gpt"))]
    assert bot.repo.order_cost(order.id) == 80_000
    assert bot.repo.upstream_funds(TP) == 120_000


def test_admin_rebuy_reuses_same_id_and_never_pays_twice(selling):
    bot, _, fake, gpt = selling
    fake.result = BuyResult(PENDING, message="ReadTimeout")
    order = _buy(bot, gpt)
    assert bot.repo.unclear_call(order.id) is not None
    fake.orders[request_id(order.id, "5b0c-gpt")] = BuyResult(DELIVERED, ["acc-x"], "ORDR1", 40_000, 200)  # TP đã giao thật
    bot.handle_update(_click(ADMIN, f"a:ur:{order.id}", "boss"))
    bot.handle_update(_click(ADMIN, f"a:ury:{order.id}", "boss"))
    assert [c[2] for c in fake.calls] == [request_id(order.id, "5b0c-gpt")] * 2
    assert bot.repo.get_order(order.id).items == ["acc-x"] and fake.funds == 160_000


def test_out_of_stock_refunds_customer(selling):
    bot, _, fake, gpt = selling
    fake.result = BuyResult(REJECTED, status_code=409, message="het hang")
    order = _buy(bot, gpt)
    assert order.status == "failed" and bot.repo.get_user(BUYER).balance == 200_000


class _Response:
    def __init__(self, status, payload):
        self.status_code, self._payload = status, payload
        self.text = payload if isinstance(payload, str) else json.dumps(payload)

    def json(self):
        if isinstance(self._payload, str):
            raise ValueError
        return self._payload


def test_client_reads_products_and_wallet(monkeypatch):
    answers = {"/products": {"products": [
        {"id": "u1", "name": "GPT", "price": 40000, "price_tiers": [{"min_qty": 10, "price": 38000}], "stock": 3,
         "fulfillment": "stock"},
        {"id": "u2", "name": "Gemini", "price": "25000", "stock": None, "fulfillment": "supplier"},
        {"id": "u3", "name": "Add mail", "price": 9000, "stock": None, "fulfillment": "email"},
        {"id": "u4", "name": "Tay", "price": 9000, "stock": None, "fulfillment": "manual"},
        {"id": "u5", "name": "hỏng", "price": None}]}, "/me": {"balance": 123_000, "telegram_id": 1},
        "/products/u2/quote?qty=1": {"product_id": "u2", "qty": 1, "stock": 481, "unit_price": 25000}}
    seen = []
    monkeypatch.setattr(tp.requests, "get", lambda url, headers, timeout: seen.append(headers) or _Response(
        200, answers[url.removeprefix("https://z/api/v1")]))
    client = TPClient("https://z/api/v1/", "k")
    assert [(r["ref"], r["price_vnd"], r["stock"]) for r in client.products()] == [
        ("u1", 40_000, 3), ("u2", 25_000, 481)]  # hàng lấy từ nguồn khác: tồn thật đọc qua báo giá
    assert all("stock_guess" not in r for r in client.products())
    assert client.snapshot() == (123_000, {}) and seen[0] == {"Authorization": "Bearer k"}
    answers["/products"] = {"products": []}
    with pytest.raises(UpstreamError):
        client.products()  # danh sách rỗng không được ẩn hết món


def test_client_keeps_guess_when_quote_fails(monkeypatch):
    listing = {"products": [{"id": f"s{i}", "name": f"Món {i}", "price": 9000, "stock": None, "fulfillment": "supplier"}
                            for i in range(4)]}
    answers = {"/products/s0/quote?qty=1": (503, {}), "/products/s1/quote?qty=1": (200, {"stock": 0}),
               "/products/s2/quote?qty=1": (429, {}), "/products/s3/quote?qty=1": (200, {"stock": 7})}
    asked = []

    def get(url, headers, timeout):
        path = url.removeprefix("https://z/api/v1")
        asked.append(path)
        return _Response(200, listing) if path == "/products" else _Response(*answers[path])

    monkeypatch.setattr(tp.requests, "get", get)
    rows = TPClient("https://z/api/v1", "k", sleep=lambda _s: None).products()
    assert [r["stock"] for r in rows] == [tp.UNKNOWN_STOCK, 0, tp.UNKNOWN_STOCK, tp.UNKNOWN_STOCK]
    assert [bool(r.get("stock_guess")) for r in rows] == [True, False, True, True]  # sync giữ số cũ cho món cờ True
    assert "/products/s3/quote?qty=1" not in asked  # TP báo hết lượt đọc: dừng hỏi, lượt sau hỏi tiếp


def test_source_unavailable_counts_as_out_of_stock_after_three_rounds(monkeypatch):
    """TP báo nguồn của họ không lấy được hàng 3 lượt liền: hiện hết hàng. Báo lẻ (TP chập chờn) thì giữ số cũ,
    để món không nhảy 0 ↔ có hàng rồi đăng kênh «hàng mới về»; đọc được số thật thì đếm lại từ đầu."""
    listing = {"products": [{"id": "p1", "name": "Proton", "price": 9000, "stock": None, "fulfillment": "supplier"}]}
    quotes = []

    def get(url, headers, timeout):
        if url.endswith("/products"):
            return _Response(200, listing)
        return quotes.pop(0)

    monkeypatch.setattr(tp.requests, "get", get)
    client = TPClient("https://z/api/v1", "k", sleep=lambda _s: None)
    down, up = _Response(503, {"error": "source_unavailable"}), _Response(200, {"stock": 4})
    seen = []
    for quote in (down, down, up, down, down, down):
        quotes.append(quote)
        row = client.products()[0]
        seen.append(0 if "stock_guess" not in row and row["stock"] == 0 else row["stock"] if "stock_guess" not in row else "cũ")
    assert seen == ["cũ", "cũ", 4, "cũ", "cũ", 0]


@pytest.mark.parametrize("status, payload, kind", [
    (200, {"order_code": "O1", "status": "completed", "charged": 40000, "accounts": ["a|b"]}, DELIVERED),
    (200, {"order_code": "O1", "status": "completed", "accounts": []}, PENDING),  # thiếu hàng: không đoán
    (200, {"order_code": "O1", "status": "waiting_manual", "accounts": []}, PENDING),
    (200, {"order_code": "O1", "status": "refunded"}, REJECTED),
    (200, "<html>", PENDING),
    (503, {"error": "busy"}, PENDING),
    (402, {"error": "insufficient_balance"}, REJECTED),
    (409, {"error": "out_of_stock"}, REJECTED),
])
def test_client_buy(monkeypatch, status, payload, kind):
    sent = []
    monkeypatch.setattr(tp.requests, "post", lambda url, json, headers, timeout: sent.append(
        (json, headers["Idempotency-Key"])) or _Response(status, payload))
    result = TPClient("https://z", "k").buy("u1", 1, "aistore-7")
    assert result.kind == kind
    assert sent == [({"request_id": "aistore-7", "product_id": "u1", "qty": 1}, "aistore-7")]
    assert "a|b" not in repr(result) or kind == DELIVERED  # phản hồi gốc (raw) không lọt vào repr


def test_client_polls_processing_order(monkeypatch):
    monkeypatch.setattr(tp.requests, "post", lambda *a, **k: _Response(
        200, {"order_code": "O9", "status": "processing", "charged": 40000, "accounts": []}))
    later = iter([_Response(200, {"order_code": "O9", "status": "processing", "accounts": []}),
                  _Response(200, {"order_code": "O9", "status": "completed", "charged": 40000, "accounts": ["x"]})])
    asked = []
    monkeypatch.setattr(tp.requests, "get", lambda url, headers, timeout: asked.append(url) or next(later))
    result = TPClient("https://z", "k", sleep=lambda s: None).buy("u1", 1, "aistore-9")
    assert (result.kind, result.items, result.price, result.upstream_order_id) == (DELIVERED, ["x"], 40_000, "O9")
    assert asked == ["https://z/orders/O9"] * 2


def test_client_refuses_without_request_id():
    with pytest.raises(ValueError):
        TPClient("https://z", "k").buy("u1", 1)


def test_tp_description_follows_source_unless_admin_wrote_one(selling):
    """TP sửa mô tả thì bot cập nhật theo; admin đã tự sửa (✏️) thì giữ bản của admin."""
    bot, _, _, gpt = selling
    ROWS[0]["description"] = "Định dạng: Email|Pass"
    try:
        bot.sync_extras()
        assert _gpt(bot).description == "Định dạng: Email|Pass"
        bot.repo.update_product(gpt.id, description="Bản của shop")
        ROWS[0]["description"] = "TP đổi lời"
        bot.sync_extras()
        assert _gpt(bot).description == "Bản của shop"
        ROWS[0]["description"] = ""
    finally:
        ROWS[0]["description"] = ""


def test_tp_empty_description_keeps_current(selling):
    bot, _, _, gpt = selling
    with bot.repo._tx() as conn:
        conn.execute("UPDATE products SET description = 'viết sẵn' WHERE id = ?", (gpt.id,))
    bot.sync_extras()  # TP trả mô tả rỗng
    assert _gpt(bot).description == "viết sẵn"


def test_shop_description_drops_contact_lines_and_adds_warranty():
    raw = "Proxy tĩnh 30 ngày\n\nAnh em mua sll ib riêng cho em\nMail đọc ở generator.email/mail123@gmail.com"
    out = tp.shop_description(raw, "Proxy (FW)")
    assert "ib riêng" not in out and "mail123@gmail.com" in out  # email trong hướng dẫn không bị coi là liên hệ
    assert out.endswith("🛡 Bảo hành: full trong thời hạn gói.")
    assert tp.shop_description("⚠️ BẢO HÀNH 25 NGÀY KỂ TỪ LÚC MUA", "GPT (FW)") == "⚠️ BẢO HÀNH 25 NGÀY KỂ TỪ LÚC MUA"
    assert tp.shop_description("", "GPT (FW)") == "" and tp.shop_description(None, "x") == ""
    assert tp.warranty_line("Grok 1M(W1D)") == "🛡 Bảo hành: 1 ngày kể từ lúc nhận hàng."
    assert tp.warranty_line("Proxy US") == ""


def test_client_skips_items_needing_buyer_email(monkeypatch):
    listing = {"products": [{"id": "e1", "name": "Cần mail", "price": 9000, "stock": 3, "fulfillment": "stock",
                             "require_email": True},
                            {"id": "e2", "name": "Thường", "price": 9000, "stock": 3, "fulfillment": "stock",
                             "require_email": False, "description": "Định dạng: Mail|Pass"}]}
    monkeypatch.setattr(tp.requests, "get", lambda url, headers, timeout: _Response(200, listing))
    rows = TPClient("https://z/api/v1", "k").products()
    assert [r["ref"] for r in rows] == ["e2"] and rows[0]["description"] == "Định dạng: Mail|Pass"


def test_failed_stock_read_keeps_last_known_stock(selling):
    """TP lỗi lúc hỏi tồn: món đã biết tồn giữ số lần trước, không nhảy về số tạm 5."""
    bot, _, _, gpt = selling
    assert _gpt(bot).stock == 9
    ROWS[0].update(stock=tp.UNKNOWN_STOCK, stock_guess=True)
    try:
        bot.sync_extras()
        assert _gpt(bot).stock == 9
        ROWS[0].update(stock=2)
        ROWS[0].pop("stock_guess")
        bot.sync_extras()
        assert _gpt(bot).stock == 2  # đọc lại được thì theo số thật
    finally:
        ROWS[0].update(stock=9)
        ROWS[0].pop("stock_guess", None)

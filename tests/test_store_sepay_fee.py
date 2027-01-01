"""PLAN-289: phí SePay 700đ cộng vào mỗi món; đang cộng thì bot không dừng tự cộng ở hạn mức 50."""

from fastapi.testclient import TestClient

from store import pricing, sepay
from store import messages as msg
from store.api_server import create_app
from store.bot import StoreBot
from tests.test_store_bot import ADMIN, BUYER, FakeTelegram, InlineExecutor, _click, _settings
from tests.test_store_bot import fatcat as fatcat  # noqa: F401 — fixture
from tests.test_store_bot import repo as repo  # noqa: F401 — fixture


def test_fee_goes_on_top_of_every_rule():
    assert pricing.sell_price(50_000, 0, pricing.Markup("pct", 1_000), 700) == 55_700, "cộng sau khi làm tròn %"
    assert pricing.sell_price(1_200, 0, pricing.Markup("vnd", 1_800), 700) == 3_000, "món rẻ mua sỉ giữ giá cũ"
    assert pricing.sell_price(4_999, 0, pricing.Markup("vnd", 900), 700) == 5_899, "xét theo giá nhập, không theo giá bán"
    assert pricing.sell_price(5_000, 0, pricing.NO_MARKUP, 700) == 5_700
    assert pricing.fee_of("v700") == 700
    assert [pricing.fee_of(x) for x in (None, "", "v0", "p700", "hỏng")] == [0] * 5


def test_admin_turns_the_fee_on_and_off(fatcat, repo):  # noqa: F811
    store, telegram, _fake, products = fatcat
    gpt, other = products[34], products[49]
    store.handle_update(_click(ADMIN, f"a:mka:{other.id}:v5000", "boss"))  # món giá riêng cũng phải cộng
    before = {p.id: repo.get_product(p.id).price for p in (gpt, other)}
    store.handle_update(_click(ADMIN, "amk", "boss"))
    assert any(b["callback_data"] == "a:mkf:0:v700" for row in telegram.edits[-1][3]["inline_keyboard"] for b in row)

    store.handle_update(_click(ADMIN, "a:mkf:0:v700", "boss"))
    assert "Đã cộng 700đ phí SePay" in telegram.edits[-1][2]
    assert {i: repo.get_product(i).price for i in before} == {i: p + 700 for i, p in before.items()}
    store.sync_upstream()
    assert repo.get_product(gpt.id).price == before[gpt.id] + 700, "đồng bộ nguồn vẫn giữ phí, không cộng chồng"
    store.handle_update(_click(ADMIN, "a:mkf:0:v700", "boss"))
    assert repo.get_product(gpt.id).price == before[gpt.id] + 700, "bấm lại không cộng chồng"
    store.handle_update(_click(ADMIN, "amk", "boss"))
    assert "+ 700đ phí SePay" in telegram.edits[-1][2]

    store.handle_update(_click(ADMIN, "a:mkf:0:v0", "boss"))
    assert {i: repo.get_product(i).price for i in before} == before
    assert store.handle_update(_click(ADMIN, "a:mkf:0:v9000", "boss")) is None and repo.get_product(gpt.id).price == before[gpt.id]
    store.handle_update(_click(BUYER, "a:mkf:0:v700"))
    assert repo.get_product(gpt.id).price == before[gpt.id], "khách không bật được"


def test_typed_price_is_the_price_customers_see(fatcat, repo):  # noqa: F811
    store, _telegram, _fake, products = fatcat
    store.fulfiller.set_fee(700)
    row = store.fulfiller.preview(None, products[34].id)[0]
    store.fulfiller.set_markup(store._markup_for_price(row, 170_000), row.product_id)
    assert repo.get_product(row.product_id).price == 170_000, "gõ 170.000đ là bán 170.000đ, phí đã nằm trong đó"
    assert store._markup_for_price(row, row.base + 699) is None
    assert "phí SePay" in msg.sell_price_floor(row)


def test_no_quota_while_customers_pay_the_fee(repo):  # noqa: F811
    telegram, settings = FakeTelegram(), _settings(sepay_monthly_limit=1)
    client = TestClient(create_app(settings, repo, telegram, executor=InlineExecutor()))
    store = StoreBot(settings, repo, telegram, bot_username="", executor=InlineExecutor())
    store.fulfiller.set_fee(700)

    def pay(ref):
        topup = repo.create_topup(BUYER, 50_000)
        client.post("/webhooks/sepay", headers={"Authorization": "Apikey sepay-secret"},
                    json={"id": ref, "transferType": "in", "transferAmount": 50_000, "content": topup.code})

    for ref in (1, 2, 3):
        pay(ref)
    assert repo.get_user(BUYER).balance == 150_000 and store.sepay_auto()
    assert not any("đã đủ" in t for t in telegram.texts_to(ADMIN))
    store.fulfiller.set_fee(0)
    assert not sepay.auto(settings, repo), "bỏ phí thì hạn mức áp dụng lại"
    pay(4)
    assert repo.get_user(BUYER).balance == 150_000
    assert not sepay.auto(_settings(sepay_webhook_key=None), repo)

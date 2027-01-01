"""PLAN-289: phí SePay 700đ cộng vào mỗi món; đang cộng thì bot không dừng tự cộng ở hạn mức 50."""

from fastapi.testclient import TestClient

from store import pricing, sepay
from store import messages as msg
from store.api_server import create_app
from store.bot import StoreBot
from store.site.site_api import ai_store_json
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


# ---------- đơn lẻ dưới 5 cái của món lãi dưới 700đ ----------

def _mail(fatcat, repo, fee=700, cost=980):  # noqa: F811
    """Món rẻ lãi 20đ/cái, kèm một khách ví trống."""
    store, telegram, fake, products = fatcat
    mail = products[49]
    row = next(r for r in fake.rows if r["id"] == 49)
    row.update(price_vnd=cost, regular_price_vnd=cost, stock=50, max_quantity=50)
    store.sync_upstream()
    store.fulfiller.set_fee(fee)
    repo.touch_user(BUYER, "khach", "Khách")
    return store, telegram, fake, repo.get_product(mail.id)


def _pay(store, repo, topup):  # noqa: F811
    done = repo.confirm_topup(topup.id, "sepay")[0]
    store.on_topup_credited(done, repo.get_user(BUYER).balance)


def test_small_qr_order_total_and_no_fee_word(fatcat, repo):  # noqa: F811
    store, telegram, _fake, mail = _mail(fatcat, repo)
    assert (mail.price, mail.small_extra, mail.one_price) == (1_000, 700, 1_700)
    shown = []
    for quantity, total in ((1, 1_700), (3, 3_700), (4, 4_700), (5, 5_000), (20, 20_000)):
        store.handle_update(_click(BUYER, f"q:{mail.id}:{quantity}"))
        text, markup = telegram.edits[-1][2], telegram.edits[-1][3]
        assert f"Tổng: <b>{msg.vnd(total)}</b>" in text
        assert markup["inline_keyboard"][0][0]["text"] == f"📱 Thanh toán QR {msg.vnd(total)}"
        assert ("Từ 5 cái" in text) == (quantity < 5)
        store.handle_update(_click(BUYER, f"bq:{mail.id}:{quantity}"))
        topup = repo.latest_pending_topup(BUYER)
        assert (topup.amount, topup.intent_unit_price, topup.intent_extra) == (total, 1_000, 700 if quantity < 5 else 0)
        shown += [text, msg.topup_instructions(topup, "MB", "1", "A", True, mail.name)]
        repo.cancel_topup(topup.id, "user")
    store.handle_update(_click(BUYER, f"p:{mail.id}"))
    card, markup = telegram.edits[-1][2], telegram.edits[-1][3]
    assert "Mua 1 cái: <b>1.700đ</b>" in card and "<b>1.000đ</b>/cái" in card
    assert "1.700đ" in markup["inline_keyboard"][0][0]["text"]
    shown += [card, msg.product_button(mail), msg.bulk_restock_announcement([mail])]
    assert "từ 1.000đ" in msg.product_button(mail)
    assert not any("phí" in text.casefold() for text in shown), "khách chỉ thấy giá"


def test_paid_small_order_is_bought_once_and_wallet_ends_empty(fatcat, repo):  # noqa: F811
    store, _telegram, _fake, mail = _mail(fatcat, repo)
    store.handle_update(_click(BUYER, f"bq:{mail.id}:2"))
    topup = repo.latest_pending_topup(BUYER)
    _pay(store, repo, topup)
    order = repo.list_orders(BUYER)[0]
    assert (order.status, order.unit_price, order.total) == ("done", 1_000, 2_700)
    assert repo.get_user(BUYER).balance == 0
    store.on_topup_credited(repo.get_topup(topup.id), 0)
    assert repo.get_user(BUYER).balance == 0, "chạy lại không mua lần hai"


def test_wallet_pays_plain_price_and_partial_wallet_pays_the_rest(fatcat, repo):  # noqa: F811
    store, telegram, _fake, mail = _mail(fatcat, repo)
    repo.adjust_balance(BUYER, 1_200, "test", "test")
    store.handle_update(_click(BUYER, f"q:{mail.id}:1"))
    assert "Tổng: <b>1.000đ</b>" in telegram.edits[-1][2], "ví đủ thì không cộng"
    store.handle_update(_click(BUYER, f"bq:{mail.id}:2"))
    topup = repo.latest_pending_topup(BUYER)
    assert topup.amount == 2_000 + 700 - 1_200
    _pay(store, repo, topup)
    assert repo.get_user(BUYER).balance == 0


def test_refund_gives_back_everything_when_nothing_is_delivered(fatcat, repo):  # noqa: F811
    mail = _mail(fatcat, repo)[3]
    for delivered, refund in (([], 2_700), (["a"], 1_000), (["a", "b"], 0)):
        user = BUYER + len(delivered)
        repo.touch_user(user, "k", "K")
        repo.adjust_balance(user, 2_700, "test", "test")
        order = repo.buy(user, mail.id, 2, locked_unit_price=1_000, extra=700)
        assert order.total == 2_700
        done, _ = repo.complete_upstream(order.id, delivered, "x1")
        assert done.refunded == refund and repo.get_user(user).balance == refund


def test_extra_only_for_thin_margin_while_fee_is_on(fatcat, repo):  # noqa: F811
    store, _telegram, _fake, mail = _mail(fatcat, repo)
    gpt = fatcat[3][34]
    assert repo.get_product(gpt.id).small_extra == 0, "món đã có phí trong giá thì không cộng nữa"
    repo.set_own_price(BUYER, mail.id, 990, once=False)
    assert store.product_for(repo.get_user(BUYER), mail.id).small_extra == 0, "giá riêng đã hứa thì giữ đúng giá"
    store.fulfiller.set_markup(pricing.Markup("vnd", 700), mail.id)
    assert repo.get_product(mail.id).small_extra == 0, "lãi đủ 700đ thì thôi"
    store.fulfiller.set_markup(pricing.NO_MARKUP, mail.id)
    assert repo.get_product(mail.id).small_extra == 700
    store.fulfiller.set_fee(0)
    assert repo.get_product(mail.id).small_extra == 0


def test_site_shows_the_price_of_one(fatcat, repo):  # noqa: F811
    _store, _telegram, _fake, mail = _mail(fatcat, repo)
    data = ai_store_json(_settings(), repo.list_products())
    item = next(i for g in data["groups"] for i in g["items"] if i["id"] == mail.id)
    assert item["price"] == 1_700 and item["description"].startswith("Từ 5 cái: 1.000đ/cái.")
    assert "phí" not in item["description"].splitlines()[0]

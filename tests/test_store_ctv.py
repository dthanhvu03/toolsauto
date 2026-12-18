"""Cộng tác viên (PLAN-231): giá riêng trong bot, không dưới giá vốn, khách thường không đổi gì."""
from dataclasses import replace

import pytest

from store_bot import messages as msg
from store_bot.db import Product, ctv_price, for_ctv
from tests.test_store_bot import ADMIN, BUYER, RESELLER, _click, _private, bot, repo  # noqa: F401


def _last(telegram):
    chat, _, text, markup = telegram.edits[-1]
    return text, {b["callback_data"]: b["text"] for row in markup["inline_keyboard"] for b in row if "callback_data" in b}


@pytest.fixture
def shop(bot, repo):  # noqa: F811
    store, telegram = bot
    pid = repo.add_product("Capcut Pro 30D", 38_000)
    repo.add_stock(pid, ["a", "b", "c"])
    for uid in (BUYER, RESELLER):
        repo.adjust_balance(uid, 100_000, "test", "admin")
    return store, telegram, pid


def test_price_never_below_cost_nor_above_list():
    p = Product(1, "x", "", 10_000, True, 5, cost=9_800)
    assert ctv_price(p, 0) == 10_000 and for_ctv(p, 0) is p
    assert ctv_price(p, 100) == 9_900 and ctv_price(p, 500) == 9_800
    assert for_ctv(p, 100).list_price == 10_000
    assert ctv_price(Product(1, "x", "", 10_000, True, 5, cost=10_500), 500) == 10_000  # lỗi giá: không đắt hơn khách lẻ
    assert ctv_price(Product(1, "x", "", 360_000, True, 0, contact_only=True, shop_cost=350_000), 500) == 350_000


def test_ctv_sees_and_pays_ctv_price_others_do_not(shop, repo):  # noqa: F811
    store, telegram, pid = shop
    store.handle_update(_click(ADMIN, f"a:cvs:{RESELLER}:500", "boss"))
    assert repo.get_user(RESELLER).ctv_bps == 500 and "cộng tác viên" in telegram.texts_to(RESELLER)[-1]

    for uid, price in ((BUYER, "38.000đ"), (RESELLER, "36.100đ")):
        store.handle_update(_click(uid, "shop"))
        assert price in _last(telegram)[1][f"p:{pid}"]
    store.handle_update(_click(RESELLER, f"p:{pid}"))
    assert "Giá CTV: <b>36.100đ</b> (giá lẻ 38.000đ)" in _last(telegram)[0]
    store.handle_update(_click(RESELLER, f"q:{pid}:2"))
    text, buttons = _last(telegram)
    assert "72.200đ" in text and "giá CTV" in text
    store.handle_update(_click(RESELLER, next(k for k in buttons if k.startswith("bc:"))))
    assert repo.get_user(RESELLER).balance == 27_800
    assert repo.list_orders(RESELLER)[0].unit_price == 36_100

    store.handle_update(_click(BUYER, f"q:{pid}:1"))
    text, buttons = _last(telegram)
    assert "CTV" not in text
    store.handle_update(_click(BUYER, next(k for k in buttons if k.startswith("bc:"))))
    assert repo.get_user(BUYER).balance == 62_000


def test_qr_amount_uses_ctv_price_and_survives_revoke(shop, repo):  # noqa: F811
    store, telegram, pid = shop
    repo.set_ctv(RESELLER, 500)
    repo.adjust_balance(RESELLER, -100_000, "test", "admin")
    store.handle_update(_click(RESELLER, f"q:{pid}:1"))
    assert any("36.100đ" in t for k, t in _last(telegram)[1].items() if k.startswith("bq:"))
    user = repo.get_user(RESELLER)
    topup = repo.create_topup(RESELLER, 36_100, pid, 1, store.product_for(user, pid).price)
    repo.set_ctv(RESELLER, 0)  # dừng CTV sau khi đã đưa QR: khách vẫn được giá ghi trên QR
    repo.confirm_topup(topup.id, "admin")
    order = repo.buy(RESELLER, pid, 1, "t", locked_unit_price=topup.intent_unit_price)
    assert order.unit_price == 36_100 and repo.buy(RESELLER, pid, 1, "t").id == order.id


def test_api_purchase_ignores_bot_ctv_level(shop, repo):  # noqa: F811
    _, _, pid = shop
    repo.set_ctv(RESELLER, 500)
    assert repo.buy(RESELLER, pid, 1, source="api", discount_bps=200).unit_price == 37_240


def test_request_link_approve_and_reject(shop, repo):  # noqa: F811
    store, telegram, _ = shop
    store.handle_update(_private(BUYER, "/start ctv"))
    ask = [m for m in telegram.sent if m[0] == ADMIN][-1]
    assert "xin làm cộng tác viên" in ask[1] and f"a:cvs:{BUYER}:300" in str(ask[2])
    assert repo.get_user(BUYER).ctv_bps == 0  # xin thôi chưa được giảm
    count = len([m for m in telegram.sent if m[0] == ADMIN])
    store.handle_update(_private(BUYER, "/start ctv"))
    assert len([m for m in telegram.sent if m[0] == ADMIN]) == count  # không dội tin admin
    store.handle_update(_click(ADMIN, f"a:cvn:{BUYER}", "boss"))
    assert telegram.texts_to(BUYER)[-1] == msg.CTV_REJECTED
    store.handle_update(_click(ADMIN, f"a:cvs:{BUYER}:300", "boss"))
    store.handle_update(_click(ADMIN, f"a:cvs:{BUYER}:0", "boss"))
    assert repo.get_user(BUYER).ctv_bps == 0 and telegram.texts_to(BUYER)[-1] == msg.CTV_ENDED


def test_customer_cannot_set_level(shop, repo):  # noqa: F811
    store, telegram, _ = shop
    for data in (f"a:cvs:{BUYER}:5000", "ctv", "ctvn"):
        store.handle_update(_click(BUYER, data))
        assert telegram.answers[-1][0] == "Không có quyền."
    assert repo.get_user(BUYER).ctv_bps == 0


def test_admin_adds_by_username_and_types_level(shop, repo):  # noqa: F811
    store, telegram, _ = shop
    store.handle_update(_click(ADMIN, "ctvn", "boss"))
    store.handle_update(_private(ADMIN, "@zusem10", "boss"))
    assert repo.get_user(RESELLER).ctv_bps == 0
    store.handle_update(_click(ADMIN, f"a:cvx:{RESELLER}", "boss"))
    store.handle_update(_private(ADMIN, "90", "boss"))
    assert repo.get_user(RESELLER).ctv_bps == 0
    store.handle_update(_private(ADMIN, "3,5%", "boss"))
    assert repo.get_user(RESELLER).ctv_bps == 350
    store.handle_update(_click(ADMIN, "ctv", "boss"))
    assert "−3.5%" in _last(telegram)[1][f"a:cv:{RESELLER}"]


@pytest.mark.parametrize("text,bps", [("4", 400), ("3,5%", 350), ("50", 5_000), ("0", None), ("51", None), ("-3", None), ("abc", None), ("", None)])
def test_parse_percent(text, bps):
    assert msg.parse_percent(text) == bps


# ---------- giá CTV riêng từng món ----------

def test_product_rule_replaces_personal_level():
    p = Product(1, "x", "", 360_000, True, 0, contact_only=True, shop_cost=310_000)
    for code, price in (("v20000", 340_000), ("p1000", 324_000), ("p0", 360_000), ("p3000", 310_000), ("v900000", 310_000),
                        (None, 349_200), ("rác", 349_200)):
        assert ctv_price(replace(p, ctv_rule=code), 300) == price
        assert ctv_price(replace(p, ctv_rule=code), 0) == 360_000  # khách thường không bao giờ ăn theo giá CTV
    # giá lẻ đổi: giá CTV đổi theo, vẫn giảm đúng 20.000đ
    assert ctv_price(replace(p, price=380_000, ctv_rule="v20000"), 500) == 360_000


def test_parse_ctv_rule():
    p = Product(1, "x", "", 360_000, True, 0, shop_cost=310_000)
    for text, code in (("340k", "v20000"), ("340.000đ", "v20000"), ("8%", "p800"), ("0%", "p0"), ("360000", "p0"),
                       ("300k", None), ("400k", None), ("abc", None), ("", None), ("0", None), ("90%", None), ("8", None)):
        assert msg.parse_ctv_rule(text, p) == code, text


def test_admin_sets_product_price_and_ctv_pays_it(shop, repo):  # noqa: F811
    store, telegram, pid = shop
    repo.set_ctv(RESELLER, 300)
    store.handle_update(_click(ADMIN, "ctvp:0", "boss"))
    assert f"a:cp:{pid}" in _last(telegram)[1]
    store.handle_update(_click(ADMIN, f"a:cpx:{pid}", "boss"))
    store.handle_update(_private(ADMIN, "50k", "boss"))  # cao hơn giá lẻ: không nhận
    assert repo.get_product(pid).ctv_rule is None
    store.handle_update(_private(ADMIN, "35k", "boss"))
    assert repo.get_product(pid).ctv_rule == "v3000"

    store.handle_update(_click(RESELLER, f"p:{pid}"))
    assert "35.000đ" in _last(telegram)[0]
    assert repo.buy(RESELLER, pid, 1).unit_price == 35_000
    assert repo.buy(BUYER, pid, 1).unit_price == 38_000
    store.handle_update(_click(ADMIN, "ctvp:0", "boss"))
    assert _last(telegram)[1][f"a:cp:{pid}"].startswith("🔒")

    store.handle_update(_click(ADMIN, f"a:cps:{pid}:p0", "boss"))
    assert repo.buy(RESELLER, pid, 1).unit_price == 38_000
    store.handle_update(_click(ADMIN, f"a:cps:{pid}:x", "boss"))
    assert repo.get_product(pid).ctv_rule is None


def test_customer_cannot_touch_product_rule(shop, repo):  # noqa: F811
    store, telegram, pid = shop
    for data in ("ctvp:0", f"a:cps:{pid}:p5000", f"a:cpx:{pid}"):
        store.handle_update(_click(BUYER, data))
        assert telegram.answers[-1][0] == "Không có quyền."
    assert repo.get_product(pid).ctv_rule is None


# ---------- mốc tự nâng ----------

def _tiers(store):
    store.handle_update(_click(ADMIN, "ctvta", "boss"))
    store.handle_update(_private(ADMIN, "70k 5%", "boss"))


def test_auto_raise_only_after_reaching_tier(shop, repo):  # noqa: F811
    store, telegram, pid = shop
    repo.set_ctv(RESELLER, 300)
    repo.buy(RESELLER, pid, 1)
    assert store.check_ctv_levels() == 0  # chưa đặt mốc: không nâng ai
    _tiers(store)
    assert repo.ctv_tiers() == [(70_000, 500)]
    assert store.check_ctv_levels() == 0  # mới mua 36.860đ
    store.handle_update(_click(RESELLER, "acc"))
    assert "Mua thêm 33.140đ" in _last(telegram)[0]

    repo.buy(RESELLER, pid, 1)
    repo.buy(BUYER, pid, 1)
    assert store.check_ctv_levels() == 1
    assert repo.get_user(RESELLER).ctv_bps == 500 and repo.get_user(BUYER).ctv_bps == 0  # khách thường không tự thành CTV
    assert "5%" in telegram.texts_to(RESELLER)[-1] and "3% → <b>5%</b>" in telegram.texts_to(ADMIN)[-1]
    sent = len(telegram.sent)
    assert store.check_ctv_levels() == 0 and len(telegram.sent) == sent  # không báo lặp


def test_never_lowers_and_ignores_old_or_failed_orders(shop, repo):  # noqa: F811
    store, _, pid = shop
    _tiers(store)
    repo.set_ctv(RESELLER, 300)
    for _ in range(2):
        repo.buy(RESELLER, pid, 1)
    with repo._tx() as conn:
        conn.execute("UPDATE orders SET created_at = '2020-01-01T00:00:00+00:00'")
    assert store.check_ctv_levels() == 0
    with repo._tx() as conn:
        conn.execute("UPDATE orders SET created_at = '2099-01-01T00:00:00+00:00', status = 'failed'")
    assert store.check_ctv_levels() == 0
    repo.set_ctv(RESELLER, 1_000)
    with repo._tx() as conn:
        conn.execute("UPDATE orders SET status = 'done'")
    assert store.check_ctv_levels() == 0 and repo.get_user(RESELLER).ctv_bps == 1_000


def test_admin_lowering_turns_auto_off_until_enabled(shop, repo):  # noqa: F811
    store, telegram, pid = shop
    _tiers(store)
    store.handle_update(_click(ADMIN, f"a:cvs:{RESELLER}:300", "boss"))
    for _ in range(2):
        repo.buy(RESELLER, pid, 1)
    assert store.check_ctv_levels() == 1
    store.handle_update(_click(ADMIN, f"a:cvs:{RESELLER}:300", "boss"))
    assert "tắt tự nâng" in telegram.answers[-1][0]
    assert store.check_ctv_levels() == 0 and repo.get_user(RESELLER).ctv_bps == 300
    store.handle_update(_click(ADMIN, f"a:cva:{RESELLER}", "boss"))
    assert store.check_ctv_levels() == 1
    assert repo.raise_ctv(RESELLER, 300, 700) is False  # mức đã đổi giữa chừng: không ghi đè


def test_tier_input_rules_and_delete(shop, repo):  # noqa: F811
    store, _, _ = shop
    _tiers(store)
    for text, tiers in (("abc", [(70_000, 500)]), ("2tr 5%", [(70_000, 500)]), ("2tr 4%", [(70_000, 500)]),
                        ("2tr 6%", [(70_000, 500), (2_000_000, 600)]), ("70k 4%", [(70_000, 400), (2_000_000, 600)])):
        store.handle_update(_click(ADMIN, "ctvta", "boss"))
        store.handle_update(_private(ADMIN, text, "boss"))
        assert repo.ctv_tiers() == tiers, text
    store.handle_update(_click(ADMIN, "a:cvd:70000", "boss"))
    assert repo.ctv_tiers() == [(2_000_000, 600)]
    store.handle_update(_click(BUYER, "a:cvd:2000000"))
    assert len(repo.ctv_tiers()) == 1


# ---------- CTV trong tài chính ----------

def test_ctv_sales_split_from_retail_and_kept_after_stop(shop, repo):  # noqa: F811
    store, telegram, pid = shop
    repo.buy(RESELLER, pid, 1)  # mua trước khi là CTV: tính khách lẻ
    assert "CTV và khách lẻ" not in msg.admin_cashflow(repo.cashflow(7))
    repo.set_ctv(RESELLER, 500)
    order = repo.buy(RESELLER, pid, 1)
    repo.buy(BUYER, pid, 1)
    repo.set_ctv(RESELLER, 0)  # dừng CTV không viết lại lịch sử
    cf = repo.cashflow(7)
    assert (cf["ctv"]["orders"], cf["ctv"]["revenue"]) == (1, 36_100)
    assert (cf["retail"]["orders"], cf["retail"]["revenue"]) == (2, 76_000)
    assert cf["ctv"]["revenue"] + cf["retail"]["revenue"] == cf["total"]["revenue"]
    assert "CTV và khách lẻ" in msg.admin_cashflow(cf)
    assert order.ctv_bps == 500 and "🤝 CTV −5%" in msg.admin_sale(order, repo.get_user(RESELLER))
    store.handle_update(_click(ADMIN, f"a:cvo:{RESELLER}", "boss"))
    text = _last(telegram)[0]
    assert f"#{order.id}" in text and "CTV −5%" in text and "giá lẻ" in text


def test_shop_made_item_profit_counts_its_cost(shop, repo):  # noqa: F811
    _, _, pid = shop
    repo.set_ctv(RESELLER, 500)
    order = repo.buy(RESELLER, pid, 1)
    repo.add_expense(30_000, "giá gốc", "admin", order.id)
    assert repo.buyer_stats(RESELLER)["profit"] == 6_100 == repo.cashflow(7)["ctv"]["profit"]


def test_confirm_delete_warns_on_auto_rows_and_handles_double_tap(shop, repo):  # noqa: F811
    store, telegram, _ = shop
    auto = repo.add_capital(50_000, "tự ghi", "auto")
    store.handle_update(_click(ADMIN, f"a:vd:{auto}", "boss"))
    text, buttons = _last(telegram)
    assert "bị lệch" in text and f"a:vdy:{auto}" in buttons and repo.capital_total() == 50_000
    store.handle_update(_click(ADMIN, f"a:vdy:{auto}", "boss"))
    store.handle_update(_click(ADMIN, f"a:vdy:{auto}", "boss"))
    assert repo.capital_total() == 0 and "trước đó" in telegram.answers[-1][0]
    store.handle_update(_click(BUYER, f"a:vdy:{auto}"))
    assert telegram.answers[-1][0] == "Không có quyền."


def test_old_stats_button_opens_cashflow(shop):
    store, telegram, _ = shop
    store.handle_update(_click(ADMIN, "as", "boss"))
    assert "DÒNG TIỀN" in _last(telegram)[0]

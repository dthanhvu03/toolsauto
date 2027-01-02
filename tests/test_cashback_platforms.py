"""PLAN-280: Shopee và TikTok không lẫn đơn, kỳ, tiền, tên sàn. SQLite tạm, không gọi mạng."""

from __future__ import annotations

import re
from datetime import timedelta

import pytest

from cashback import insights, money_flow, platforms, tiktok_payout, tiktok_sync
from cashback.admin.handlers import stats
from cashback.platforms import SHOPEE, TIKTOK
from tests.test_cashback_tiktok import ADMIN, NOW, FakeOrders, _bot, _conversion, _order, _tiktok_link
from tests.test_cashback_tiktok_payout import LATER, PAID, _batches
from toolsauto.features.bots_finance import commissions, data, settlement

SHOPEE_ID, SHOPEE_NET = "246000000000001", 40_000


@pytest.fixture()
def both(tmp_path):
    """Một đơn TikTok đã trả (hoa hồng 15.000đ) và một đơn Shopee đang chờ (40.000đ), cùng một khách."""
    bot = _bot(tmp_path)
    sub = _tiktok_link(bot)
    tiktok_sync.run(bot.repo, FakeOrders([_order(sub, **PAID)]), NOW)
    bot.refresh_wallet(NOW)
    with bot.repo.connect() as conn:
        for table, changes in (("shopee_conversions", {"platform": "shopee", "order_sn": "261025SHOPEE01", "net_commission_vnd": SHOPEE_NET,
                                                       "item_name": "Áo Shopee", "raw_json": "{}", "order_status": "PAID",
                                                       "checkout_status": None, "settlement_status": "NOT_VERIFIED"}),
                               ("cashback_entries", {"order_sn": "261025SHOPEE01", "commission_vnd": SHOPEE_NET, "cashback_vnd": 20_000,
                                                     "item_name": "Áo Shopee", "status": "pending"})):
            row = dict(conn.execute(f"SELECT * FROM {table} WHERE conversion_id LIKE 'tt:%'").fetchone())
            row.update(changes, conversion_id=SHOPEE_ID)
            row.pop("id", None)
            conn.execute(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    return bot


def _screen(bot, data_: str):
    return bot.admin_panel.handle_callback(ADMIN, data_, "private", LATER)


def _all(reply) -> str:
    return reply.text + str(reply.inline_keyboard)


def test_nhan_san_tu_ma():
    assert platforms.of_conversion("tt:1:2:clawback:1") is TIKTOK and platforms.of_conversion(SHOPEE_ID) is SHOPEE
    assert platforms.of_ref("tiktok-20261220-2") is TIKTOK and platforms.of_ref("12345678901261228") is SHOPEE
    assert platforms.of_ref(None) is SHOPEE and platforms.get("la") is None and platforms.get("") is None
    assert TIKTOK.named("Shopee báo") == "TikTok báo" and SHOPEE.named("Shopee báo") == "Shopee báo"


def test_tien_tach_san_cong_lai_bang_tong(both):
    since = NOW - timedelta(days=400)
    with both.repo.connect() as conn:
        total, shopee, tiktok = (insights.money(conn, since, 400, platform=p) for p in (None, SHOPEE, TIKTOK))
        assert (shopee.net, tiktok.net) == (SHOPEE_NET, 15_000)
        for field in ("orders", "gmv", "gross", "net", "cashback", "reserve", "margin", "settled_net"):
            if hasattr(total, field):
                assert getattr(shopee, field) + getattr(tiktok, field) == getattr(total, field), field
        assert tiktok.ops_cost is None, "chi phí vận hành là của chung, không gán cho một sàn"
        assert sum(d.net for d in insights.daily(conn, since, LATER, TIKTOK)) == 15_000
        assert stats._shopee_stats(conn, "2000-01-01T00:00:00Z").bot_commission_vnd == SHOPEE_NET, "từng cộng cả TikTok"
        waiting = money_flow.snapshot(conn).customers
        assert (waiting.unbilled_orders, waiting.unbilled_tiktok_orders) == (2, 1)


def test_man_shopee_khong_co_don_tiktok_va_nguoc_lai(both):
    tiktok_id = _conversion(both)["conversion_id"] if _conversion(both)["platform"] == "tiktok" else None
    shopee, tiktok = _screen(both, "c:cv:home"), _screen(both, "c:tk:cv:home")
    assert "Đơn Shopee qua bot: <b>1</b>" in shopee.text and "Áo Shopee" in shopee.text and "TikTok" not in _all(shopee)
    assert "Đơn TikTok qua bot: <b>1</b>" in tiktok.text and "Shopee" not in _all(tiktok)
    for key in ("pending", "approved", "rejected", "alert", "changed", "seen"):
        assert "Shopee" not in _all(_screen(both, f"c:tk:cv:l:{key}")), key
        assert "tt:" not in _all(_screen(both, f"c:cv:l:{key}")), key
    assert "Shopee" not in _all(_screen(both, "c:tk:cv:h")) and "hiệu lực" not in _screen(both, "c:tk:cv:h").text
    if tiktok_id:
        assert "c:tk:cv:home" in _all(_screen(both, f"c:cv:o:{tiktok_id}"))
    orders = _screen(both, "c:menu:orders").text
    assert "Đơn Shopee mới nhất: Áo Shopee" in orders and "Đơn TikTok mới nhất" in orders
    assert re.search(r"TikTok báo <b>15\.000đ</b>", orders) and re.search(r"Shopee báo <b>40\.000đ</b>", orders)


def test_ky_tiktok_o_khu_rieng(both):
    tiktok_payout.poll(both.repo, ADMIN, LATER)
    [batch] = _batches(both)
    home = _screen(both, "c:sm:home")
    assert f"c:sm:b:{batch['id']}" not in _all(home) and "c:tk:pay" in _all(home) and "1 kỳ chờ anh xác nhận" in home.text
    assert "🎵 TikTok Shop → 💳 Kỳ TikTok" in home.text
    assert f"c:sm:b:{batch['id']}" in _all(_screen(both, "c:tk:pay"))
    shop = _screen(both, "c:tk:home")
    assert "Shopee" not in _all(shop) and "1 kỳ chờ anh xác nhận" in shop.text and "TikTok báo 15.000đ" in shop.text
    assert "đã trả: <b>0</b>" in shop.text and "⏰ 1 đơn" in shop.text


def test_web_loc_theo_san(both):
    tiktok_payout.poll(both.repo, ADMIN, LATER)
    with both.repo.connect() as conn:
        assert [commissions.counts(conn, p)["total"] for p in (None, SHOPEE, TIKTOK)] == [2, 1, 1]
        rows = [r for key in commissions.ORDER for r in commissions.listing(conn, key, platform=TIKTOK)]
        assert rows and all(r["platform"] == "tiktok" and "Shopee" not in r["validation_label"] + r["reason"] for r in rows)
        assert [p["platform"] for p in settlement.overview(conn)["periods"]] == ["tiktok"]
        page = data.cashbot_summary(conn, "all", LATER, TIKTOK)
        assert page["money"]["commission"] == 15_000 and page["platform"] == "tiktok"
        assert {p["code"]: p["commission"] for p in page["by_platform"]} == {"shopee": SHOPEE_NET, "tiktok": 15_000}

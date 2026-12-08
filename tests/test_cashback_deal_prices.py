"""PLAN-206 mục 1: lượt quét deal soát giá Shopee hiện tại (ChoCode, lỗi thì AddLiveTag) trước khi lưu kho."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from unittest import mock

import pytest

from cashback_bot import deals
from cashback_bot.chocode import ChoCodePrices, parse
from cashback_bot.price_watch import PricePoint, PriceWatchError
from tests.test_cashback_deals import GOOD, SCAN, FakeHistory, FakeMarket, _product, _ready

NOW = datetime(2026, 12, 8, 7, 0, tzinfo=timezone.utc)
SEEN = "2026-12-08T07:00:00Z"
OLD = "2026-12-07T12:00:00Z"  # quá FEED_FRESH: không còn hiện, không soát

# Dòng thật ChoCode 08/12 (rút gọn): rèm 7545794832, AddLiveTag ghi 22.000đ còn Shopee bán 149.999đ.
CURTAIN = {"item_id": 7545794832, "shop_id": 274361717, "stock": 98719, "price": 4999900000, "price_vnd": 149999,
           "price_after_voucher": 49999, "is_sold_out": False,
           "item_card_display_price": {"price": 4999900000, "strikethrough_price": 24500000000,
                                       "applied_product_promo_price": 14999900000}}


def _deal(item: int, price: int = 50_000, usual: int = 80_000, seen: str = SEEN) -> dict:
    return {"item_id": item, "shop_id": 9, "name": f"Món {item}", "price": price, "usual": usual, "lowest_30d": True,
            "cashback": 4_000, "rating": 4.8, "sold_30d": 500, "cat": "nha", "first": seen, "seen": seen}


class Prices:
    def __init__(self, points=None, error: str | None = None):
        self.points, self.error, self.asked = points or {}, error, []

    def latest(self, keys):
        self.asked.append(list(keys))
        if self.error:
            raise PriceWatchError(self.error)
        return self.points


def test_chocode_reads_selling_price_not_voucher_price():
    assert parse(CURTAIN) == (7545794832, PricePoint(149_999, False, True))
    assert parse({**CURTAIN, "price_vnd": None}) == (7545794832, PricePoint(149_999, False, True))
    assert parse({**CURTAIN, "is_sold_out": True})[1].in_stock is False
    assert parse({"item_id": "x"}) is None and parse("x") is None


def test_chocode_batches_and_raises_on_throttle():
    ok = mock.Mock(status_code=200, json=lambda: [CURTAIN])
    throttled = mock.Mock(status_code=429, json=lambda: {"detail": {"error": 90309999, "throttled": True}})
    with mock.patch("cashback_bot.chocode.requests.post", return_value=ok) as post:
        assert ChoCodePrices("k").latest([(274361717, 7545794832)]) == {7545794832: PricePoint(149_999, False, True)}
        assert post.call_args.kwargs["json"] == {"items": [[274361717, 7545794832]]}
    with mock.patch("cashback_bot.chocode.requests.post", return_value=throttled):
        with pytest.raises(PriceWatchError):
            ChoCodePrices("k").latest([(1, 2)])


def test_verify_drops_risen_and_sold_out_updates_fallen():
    pool = {str(i): _deal(i) for i in (1, 2, 3, 4)} | {"5": _deal(5, seen=OLD)}
    live = Prices({1: PricePoint(75_000, False, True),   # lên lại, không còn rẻ hơn 10%: bỏ
                   2: PricePoint(40_000, False, True),   # giảm thêm: giá mới, hoàn theo tỉ lệ
                   3: PricePoint(50_000, False, False)})  # hết hàng: bỏ; 4 chưa có giá: giữ
    result, info = deals.verify_prices(pool, live, Prices(), NOW)
    assert sorted(result) == ["2", "4", "5"] and live.asked == [[(9, 1), (9, 2), (9, 3), (9, 4)]]
    assert result["2"]["price"] == 40_000 and result["2"]["cashback"] == 3_200 and result["4"] is pool["4"]
    assert info == {"source": "chocode", "items": 4, "priced": 3, "dropped": 2, "changed": 1}


def test_verify_falls_back_to_addlivetag_then_keeps_pool():
    pool = {"7545794832": _deal(7545794832, price=22_000, usual=63_000)}
    history = Prices({7545794832: PricePoint(22_000, False, None)})
    result, info = deals.verify_prices(pool, Prices(error="chocode_http_429"), history, NOW)
    assert result["7545794832"]["price"] == 22_000 and result["7545794832"]["checked_by"] == "addlivetag"
    assert info["source"] == "addlivetag" and history.asked == [[7545794832]]
    result, info = deals.verify_prices(pool, None, Prices(error="http_500"), NOW)
    assert result == pool and info == {"source": "none", "items": 1}
    live = Prices({7545794832: PricePoint(149_999, False, True)})
    assert deals.verify_prices(pool, live, None, NOW)[0] == {}, "rèm 22k mà Shopee bán 150k: bỏ"


def test_scan_saves_verified_pool_for_bot_and_web(tmp_path):
    """Món giá AddLiveTag sai thang không vào kho, nên cả tin deal lẫn web đều không thấy."""
    bot, _admin = _ready(tmp_path)
    bot.client.payload["productInfo"]["lastUpdate"] = "2026-10-21 06:30:00"
    market = FakeMarket([_product(1), _product(2)])
    live = Prices({1: PricePoint(400_000, False, True)})
    record = deals.scan(bot.repo, bot, market, FakeHistory({1: GOOD, 2: GOOD}), SCAN, lambda _s: None, live)
    stored = json.loads(bot.repo.get_state(deals.POOL_KEY))
    assert sorted(stored) == ["2"] and record["checked"]["dropped"] == 1 and record["new"] == 1


def _stocked(tmp_path, items=(1, 2)):
    bot, _admin = _ready(tmp_path)
    bot.repo.set_state(deals.POOL_KEY, json.dumps({str(i): _deal(i) for i in items}))
    return bot.repo


def test_price_check_calls_chocode_only_when_addlivetag_sees_a_change(tmp_path, monkeypatch):
    """Kết hợp hai nguồn: AddLiveTag (không tốn lượt) báo món đổi giá thì gọi ChoCode sớm hơn nhịp nền.
    Nhịp nền / khoảng cách đặt to ở đây để thấy rõ luật; mặc định cả hai 15 phút (khoá 10.000 lượt)."""
    monkeypatch.setattr(deals, "LIVE_EVERY", timedelta(hours=2))
    monkeypatch.setattr(deals, "LIVE_GAP", timedelta(minutes=30))
    repo = _stocked(tmp_path)
    alt = Prices({1: PricePoint(50_000, False, None), 2: PricePoint(50_000, False, None)})
    live = Prices({1: PricePoint(45_000, False, True), 2: PricePoint(50_000, False, True)})
    first = deals.price_check(repo, live, alt, NOW)  # chưa soát ChoCode lần nào: soát luôn
    assert len(live.asked) == 1 and first["live_calls"] == 1
    stored = deals.pool(repo)
    assert stored["1"]["price"] == 45_000 and stored["1"]["checked"] == SEEN and stored["1"]["checked_by"] == "chocode"
    later = NOW + timedelta(minutes=15)
    assert deals.price_check(repo, live, alt, later)["changed"] == 0 and len(live.asked) == 1, "không đổi: không gọi"
    alt.points[2] = PricePoint(70_000, False, None)  # AddLiveTag thấy món 2 lên giá
    soon = NOW + timedelta(minutes=20)
    assert deals.price_check(repo, live, alt, soon)["changed"] == 1 and len(live.asked) == 1, "chưa đủ 30 phút"
    alt.points[2] = PricePoint(75_000, False, None)
    live.points[2] = PricePoint(78_000, False, True)
    record = deals.price_check(repo, live, alt, NOW + timedelta(minutes=45))
    assert len(live.asked) == 2 and record["result"]["dropped"] == 1 and sorted(deals.pool(repo)) == ["1"]
    assert deals.pool(repo)["1"]["price"] == 45_000, "giá AddLiveTag không ghi đè giá đã soát ChoCode"


def test_price_check_night_baseline_and_daily_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(deals, "LIVE_EVERY", timedelta(hours=2))
    repo = _stocked(tmp_path)
    alt, live = Prices(), Prices({1: PricePoint(50_000, False, True)})
    deals.price_check(repo, live, alt, NOW)
    deals.price_check(repo, live, alt, NOW + timedelta(hours=1))
    deals.price_check(repo, live, alt, NOW + timedelta(hours=2))
    assert len(live.asked) == 2, "không có thay đổi: ChoCode 2 giờ / lần"
    state = json.loads(repo.get_state(deals.PRICE_KEY))
    repo.set_state(deals.PRICE_KEY, json.dumps({**state, "live_calls": deals.LIVE_DAILY_CAP}))
    deals.price_check(repo, live, alt, NOW + timedelta(hours=5))
    assert len(live.asked) == 2, "hết hạn mức ngày: không gọi ChoCode"


def test_price_check_without_chocode_uses_addlivetag_changes(tmp_path):
    repo = _stocked(tmp_path)
    alt = Prices({1: PricePoint(50_000, False, None), 2: PricePoint(50_000, False, None)})
    deals.price_check(repo, None, alt, NOW)
    alt.points[1] = PricePoint(40_000, False, None)
    record = deals.price_check(repo, None, alt, NOW + timedelta(minutes=15))
    assert record["result"]["source"] == "addlivetag" and deals.pool(repo)["1"]["price"] == 40_000


def test_default_checks_shopee_every_15_minutes_day_and_night(tmp_path):
    """Mặc định: soát giá Shopee (ChoCode) mỗi lượt 15 phút, cả ban đêm, trong chặn trên ngày."""
    repo = _stocked(tmp_path)
    live = Prices({1: PricePoint(50_000, False, True)})
    night = datetime(2026, 12, 8, 16, 0, tzinfo=timezone.utc)  # 23:00 giờ VN, ngoài giờ quét
    for step in range(4):
        deals.price_check(repo, live, Prices(), night + step * deals.CHECK_EVERY)
    assert len(live.asked) == 4 and deals.LIVE_DAILY_CAP >= 96 + 15

"""PLAN-246: bot quét món riêng cho từng gu của trang «Chọn gu»."""
import json
from datetime import timedelta

import pytest

from cashback_bot import deals, gu_scan
from tests.test_cashback_deals import SCAN, DownMarket, FakeHistory, _ready
from cashback_bot.price_watch import PriceStats

CALM = PriceStats(250_000, 250_000, 200_000, False, None, "x")
QUIET = {"pause": lambda _s: None}


class GuMarket:
    def __init__(self, names):
        self.names, self.keywords = names, []

    def top(self, keyword, limit=30):
        self.keywords.append(keyword)
        return [{"itemId": i, "shopId": 9, "productName": name, "rating": rating, "sold30d": sold,
                 "imageUrl": "https://cf.shopee.vn/file/abc"} for i, (name, rating, sold) in self.names.items()]


@pytest.mark.parametrize("name,keyword,ok", [
    ("Váy Bánh Bèo cổ nơ", "váy bánh bèo", True), ("Chân váy xoè 2 tầng", "chân váy xòe", True),
    ("Áo 2 dây lụa", "áo hai dây nữ", True), ("Chân váy bút chì", "chân váy xòe", False),
    ("Áo thun nữ cổ tròn", "áo vintage nữ", False), ("Bánh bèo Huế", "váy hoa nhí", False)])
def test_ten_mon_phai_dung_gu(name, keyword, ok):
    assert gu_scan.fits(name, keyword) is ok


@pytest.mark.parametrize("name", ["Váy công chúa cho bé gái", "Áo hai dây TRẺ EM", "Váy ngủ hai dây", "Áo lót ren", "Đầm mẹ bầu hoa nhí",
                                  "Áo Cúp Ngực Không Dây Chống Tụt Chất Su", "Miếng Dán Nâng Ngực diện Váy Hở Lưng", "Sét suông đầm bầu váy hai dây"])
def test_loai_do_tre_em_do_lot_do_ngu(name):
    assert not gu_scan.wearable(name)


def test_mau_be_khong_bi_nham_la_do_be():
    assert gu_scan.wearable("Áo khoác nữ màu be")


def test_mot_ngay_quet_du_moi_gu_va_moi_tu_khoa():
    """Bot chỉ quét 7:00–21:00; kho giữ 26 giờ, nên trong 26 giờ bất kỳ phải quét lại đủ, nếu không món rơi khỏi web."""
    everything = {(slug, half) for slug in gu_scan.GUS for half in (0, 1)}
    first = SCAN.replace(hour=0)  # 7:00 giờ VN
    hours = [first + timedelta(hours=h) for h in range(24 * 12) if h % 24 <= 14]
    for start in range(24 * 10):
        window = [h for h in hours if timedelta(0) <= h - (first + timedelta(hours=start)) < deals.SHOWCASE_KEEP]
        missing = everything - {t for h in window for t in gu_scan.turn(h)}
        assert not missing, (start, missing)


def test_quet_luu_kho_dung_gu_khong_dung_kho_deal(tmp_path):
    bot, _admin = _ready(tmp_path)
    names = {1: ("Váy bánh bèo tiểu thư hai dây ôm body", 4.6, 40), 2: ("Váy bánh bèo bé gái", 4.9, 900),
             3: ("Váy tiểu thư, bánh bèo xịn", 4.3, 900), 4: ("Tai nghe", 5.0, 900)}
    market = GuMarket(names)
    now = next(SCAN + timedelta(hours=h) for h in range(40) if ("banh-beo", 0) in gu_scan.turn(SCAN + timedelta(hours=h)))
    counts = gu_scan.scan(bot.repo, market, FakeHistory({i: CALM for i in names}), now, **QUIET)
    assert counts["banh-beo"] == 1 and len(market.keywords) <= 16
    stock = json.loads(bot.repo.get_state(deals.GU_KEY))
    assert list(stock["banh-beo"]) == ["1"] and stock["banh-beo"]["1"]["cat"] == "nu" and stock["banh-beo"]["1"]["kw"]
    assert not bot.repo.get_state(deals.POOL_KEY) and not bot.repo.get_state(deals.TOP_KEY)

    # Tìm kiếm hỏng: quét lại món gu đã biết, giá mới, hạn mới.
    bot.repo.set_state(deals.MARKET_OK_KEY, deals._stamp(now))
    later = now + timedelta(hours=10)
    gu_scan.scan(bot.repo, DownMarket(), FakeHistory({}), later, **QUIET)  # không ném lỗi, không mất kho
    assert gu_scan.load(bot.repo) == stock
    again = next(now + timedelta(hours=h) for h in range(1, 60) if ("banh-beo", 0) in gu_scan.turn(now + timedelta(hours=h)))
    cheap = PriceStats(199_000, 250_000, 199_000, False, None, "x")
    gu_scan.scan(bot.repo, deals._stored_market(bot.repo, again), FakeHistory({1: cheap}), again, **QUIET)
    row = gu_scan.load(bot.repo)["banh-beo"]["1"]
    assert (row["price"], row["seen"]) == (199_000, deals._stamp(again))

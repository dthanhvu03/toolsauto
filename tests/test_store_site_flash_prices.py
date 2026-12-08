"""PLAN-206 mức A: giá Flash thật qua ChoCode, tra một lần mỗi khung đang diễn ra. Không gọi mạng."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from unittest import mock

from cashback_bot.chocode import strike
from cashback_bot.price_watch import PriceWatchError
from store_bot.config import Settings, load_settings
from store_bot.site import flash_html
from store_bot.site.flash import build_feed
from store_bot.site.flash_prices import RETRY, FlashPrice, FlashPrices, chocode_quote

NOW = datetime(2026, 12, 8, 8, 5, tzinfo=timezone.utc)  # 15:05 giờ VN
T = int(NOW.timestamp())
LIVE, SOON = T - 300, T + 2 * 3600


def _row(item: int, start: int) -> dict:
    return {"itemid": item, "shopid": 77, "title": f"Món {item}", "price": 9_000, "original_price": 90_000,
            "percent": 90, "amount": 50, "sale_time": start, "img": "https://down-vn.img.susercontent.com/file/a"}


FEED = build_feed([_row(1, LIVE), _row(2, LIVE), _row(3, LIVE), _row(9, SOON)], NOW)

# Dòng ChoCode thật rút gọn (08/12, khung 15–17h): giá thô nhân 100.000, giá gạch trên thẻ.
CHOCODE_ROW = {"item_id": 27425601991, "shop_id": 1211828597, "price": 0, "price_vnd": 20000, "stock": 12,
               "item_card_display_price": {"promotion_type": 302, "promotion_id": 531451959914760,
                                           "strikethrough_price": 2400000000,
                                           "applied_product_promo_price": 2000000000}}


def _settings() -> Settings:
    return Settings(bot_token="t", admin_ids=frozenset({1}), deals_db_path="/nonexistent.sqlite",
                    affiliate_id="17312345678")


class Quote:
    def __init__(self, fail_after: int | None = None):
        self.calls: list[list] = []
        self.fail_after = fail_after

    def __call__(self, pairs):
        self.calls.append(pairs)
        for n, pair in enumerate(pairs):
            if self.fail_after is not None and n >= self.fail_after:
                raise PriceWatchError("chocode_http_429")
            yield {pair[1]: (19_000 + pair[1], 30_000, pair[1] != 3)}


def test_parse_flash_row_price_and_strike():
    with mock.patch("store_bot.site.flash_prices.ChoCodePrices") as client:
        client.return_value.batches.return_value = iter([[CHOCODE_ROW, {"junk": 1}]])
        found = list(chocode_quote("k")([(1211828597, 27425601991)]))
    assert found == [{27425601991: (20_000, 24_000, True)}]
    assert strike({}) == 0


def test_only_live_slot_checked_once(tmp_path):
    moment = [float(T)]
    quote = Quote()
    prices = FlashPrices(quote, cache_path=tmp_path / "p.json", clock=lambda: moment[0], background=False, pause=0)
    prices.want(FEED)
    prices.want(FEED)
    assert quote.calls == [[(77, 1), (77, 2), (77, 3)]], "chỉ khung đang diễn ra, một lần"
    assert prices.get(2, LIVE) == FlashPrice(19_002, 30_000, True, moment[0])
    assert prices.get(9, SOON) is None and prices.get(2, SOON) is None
    # Restart: đọc tệp đệm, không tra lại khung đang chạy.
    again = FlashPrices(quote, cache_path=tmp_path / "p.json", clock=lambda: moment[0], background=False, pause=0)
    again.want(FEED)
    assert len(quote.calls) == 1 and again.get(3, LIVE).in_stock is False


def test_error_keeps_partial_and_retries_later():
    moment = [float(T)]
    quote = Quote(fail_after=1)
    prices = FlashPrices(quote, cache_path=None, clock=lambda: moment[0], background=False, pause=0)
    prices.want(FEED)
    assert prices.get(1, LIVE) is not None and prices.get(2, LIVE) is None
    prices.want(FEED)
    assert len(quote.calls) == 1, "chưa tới RETRY"
    moment[0] += RETRY
    quote.fail_after = None
    prices.want(FEED)
    assert quote.calls[-1] == [(77, 2), (77, 3)], "chỉ tra món còn thiếu"
    assert prices.get(3, LIVE) is not None


def test_new_slot_resets():
    moment = [float(T)]
    quote = Quote()
    prices = FlashPrices(quote, cache_path=None, clock=lambda: moment[0], background=False, pause=0)
    prices.want(FEED)
    moment[0] = SOON + 60
    prices.want(build_feed([_row(9, SOON)], datetime.fromtimestamp(moment[0], timezone.utc)))
    assert quote.calls[-1] == [(77, 9)] and prices.get(1, LIVE) is None


def test_card_shows_checked_price_and_sold_out_last():
    at = T - 60  # 15:04
    quotes = {1: FlashPrice(20_000, 24_000, True, at), 3: FlashPrice(9_000, 10_000, False, at)}
    page = flash_html(_settings(), FEED, now=NOW, price_of=lambda i: quotes.get(i.item_id))
    assert "<strong>20.000đ</strong><s>24.000đ</s>" in page and "Giá lúc 15:04" in page
    assert "Hết suất lúc 15:04" in page and "Giá Flash xem trên Shopee" in page, "món 2 chưa soát"
    data = json.loads(page.split('id="flash-data">', 1)[1].split("</script>", 1)[0])
    order = [int(x) for x in re.findall(r'<article class="card" data-id="(\d+)" data-slot="\d+"', page)]
    assert order[-1] == 3, "hết suất xuống cuối"
    rows = {r[0]: r[7:] for r in data["items"]}
    assert rows[1] == [20_000, 24_000, 1, "15:04"] and rows[3][2] == 0 and rows[2] == [0, 0, 1, ""]


def test_settings_read_chocode_key():
    assert load_settings({"STORE_BOT_TOKEN": "t", "STORE_ADMIN_IDS": "1", "CHOCODE_API_KEY": " abc "}).chocode_api_key == "abc"


def test_batches_are_spaced_for_chocode_rate_limit():
    stamps = []

    def quote(pairs):
        for pair in pairs:
            stamps.append(pair)
            yield {pair[1]: (1_000, 0, True)}

    with mock.patch("store_bot.site.flash_prices.time.sleep") as sleep:
        FlashPrices(quote, cache_path=None, clock=lambda: float(T), background=False).want(FEED)
    assert len(stamps) == 3 and sleep.call_count == 3 and sleep.call_args.args == (6.5,)

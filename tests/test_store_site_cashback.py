"""PLAN-205 §11: số tiền hoàn trên thẻ web, cùng chính sách và công thức Cashbot. Không gọi mạng."""

from __future__ import annotations

import json
from datetime import timedelta

from cashback_bot import web_policy
from cashback_bot.pricing import cashback_for
from store_bot.config import Settings
from store_bot.site import _kk, flash_html, tiktok_html
from store_bot.site.cashback import FlashCommission, cash_percent, cash_vnd, read_policy
from store_bot.site.flash import build_feed
from store_bot.site.tiktok import TikTokFeed, pick
from tests.test_cashback_bot import NOW, FakeClient, payload, service
from tests.test_store_site_flash import LIVE, SOON, _row
from tests.test_store_site_flash import NOW as FLASH_NOW
from tests.test_store_site_tiktok import FOUND


def _settings() -> Settings:
    return Settings(bot_token="t", admin_ids=frozenset({1}), deals_db_path="/nonexistent.sqlite",
                    affiliate_id="17312345678")


def test_cashbot_publishes_policy_and_web_computes_same_cashback(tmp_path):
    bot = service(tmp_path, FakeClient(payload()))
    assert web_policy.publish(bot.repo, bot, NOW) is True
    assert web_policy.publish(bot.repo, bot, NOW + timedelta(minutes=5)) is False, "không đổi thì không ghi lại"
    assert web_policy.publish(bot.repo, bot, NOW + timedelta(hours=2)) is True, "cũ quá 1 giờ thì ghi lại"
    policy = read_policy(str(bot.repo.path))
    assert policy is not None
    expected = cashback_for(20_000, bot._resolve_for(None, NOW)).cashback_vnd
    assert cash_vnd(20_000, policy) == expected > 0
    assert cash_percent(20_000, 100_000, policy) == expected * 100 // 100_000


def test_broken_policy_means_no_numbers():
    assert web_policy.from_json(None) is None and web_policy.from_json("{bad") is None
    assert web_policy.from_json(json.dumps({"policy": {"pricing_version": "v9"}})) is None
    assert cash_vnd(20_000, None) == 0 and cash_percent(20_000, 100_000, None) == 0


def test_flash_commission_looks_up_first_items_and_caches(tmp_path):
    calls = []
    clock = [1_000.0]

    def quote(shop, item):
        calls.append(item)
        return None if item == 3 else (5_000, 100_000)

    cache = tmp_path / "cash.json"
    store = FlashCommission(quote, cache_path=cache, clock=lambda: clock[0], pause=0, background=False)
    feed = build_feed([_row(2, LIVE), _row(3, LIVE), _row(4, SOON)], FLASH_NOW)
    store.want(feed)
    assert sorted(calls) == [2, 3, 4] and store.lookup(2) == (5_000, 100_000) and store.lookup(3) is None
    store.want(feed)
    assert len(calls) == 3, "đã tra thì không tra lại trong hạn"
    again = FlashCommission(None, cache_path=cache, clock=lambda: clock[0])
    assert again.lookup(4) == (5_000, 100_000), "tệp đệm đọc lại được sau khi khởi động lại"
    clock[0] += 7 * 3600
    store.want(feed)
    assert calls.count(3) == 2 and calls.count(2) == 1, "món không tra được thử lại sau 6 giờ, món có rồi giữ 24 giờ"


def test_flash_cards_show_percent_and_put_highest_first(tmp_path):
    feed = build_feed([_row(2, LIVE), _row(3, LIVE), _row(5, LIVE)], FLASH_NOW)
    page = flash_html(_settings(), feed, now=FLASH_NOW, cash_pct=lambda item: {3: 6}.get(item.item_id, 0))
    assert page.index('data-id="3"') < page.index('data-id="2"'), "món có hoàn cao lên trước"
    # PLAN-218: số hoàn trên nút chính «Mua qua bot», dòng phụ «Mua ngay, không hoàn»; không còn nhãn trên ảnh.
    assert "<span>Mua qua bot</span><span>được hoàn ~6%</span>" in page and "<span>Mua ngay, không hoàn</span>" in page and ">Hoàn ~6%<" not in page
    data = json.loads(page.split('id="flash-data">', 1)[1].split("</script>", 1)[0])
    assert [r[6] for r in data["items"]] == [6, 0, 0]


def test_tiktok_cards_show_cashback_amount(tmp_path):
    bot = service(tmp_path, FakeClient(payload()))
    web_policy.publish(bot.repo, bot, NOW)
    policy = read_policy(str(bot.repo.path))
    items = pick(FOUND)
    page = tiktok_html(_settings(), TikTokFeed(items, 1.0), None, policy)
    cash = cash_vnd(items[0].commission, policy)
    # Số gọn như thẻ Shopee («~10,6K»): số đầy đủ «~10.602đ» bị cắt trên thẻ hẹp 360px (rà web 10/12/2026)
    assert cash > 0 and f"<span>Mua qua bot</span><span>được hoàn ~{_kk(cash)}</span>" in page and "<span>Mua ngay, không hoàn</span>" in page
    assert 'data-cash="' in page and '<option value="cash">Hoàn nhiều nhất</option>' in page

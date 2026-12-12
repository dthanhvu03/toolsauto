"""PLAN-219: tái cấu trúc web giai đoạn 2 (hero «dán link trước khi chốt», ví dụ tin bot, phễu GA4)."""

from __future__ import annotations

from datetime import datetime, timezone

from store_bot.site import _example, deals_html, tiktok_html
from store_bot.site.deals import DealFeed, SiteDeal
from store_bot.site.tiktok import TikTokFeed
from tests.test_store_site_ui import _settings

NOW = datetime(2026, 12, 12, 2, 0, tzinfo=timezone.utc)


def _deal(item: int, price: int, cashback: int, name: str) -> SiteDeal:
    return SiteDeal(item_id=item, shop_id=1, name=name, cat="", price=price, usual=price, lowest_30d=False,
                    cashback=cashback, rating=4.8, sold_30d=100, buy_url=f"https://shopee.vn/product/1/{item}", seen=NOW)


FEED = DealFeed((_deal(1, 100_000, 2_000, "Món hoàn thấp"), _deal(2, 100_000, 5_000, "Món hoàn giữa"),
                 _deal(3, 100_000, 9_000, "Món hoàn cao")), NOW)


def test_bot_example_picks_middle_deal_and_says_it_is_an_example():
    html = _example(FEED, 20_000, "@zt_shopee_bot")
    assert "Món hoàn giữa" in html and "Món hoàn cao" not in html and "Món hoàn thấp" not in html
    assert "Ví dụ tin bot trả lời" in html and "Hoàn dự kiến: khoảng 5.000đ" in html
    assert "xoá khỏi giỏ trước" in html  # lưu ý mua giữ trên web
    assert "Bot chính chủ: <b>@zt_shopee_bot</b>" in html and "Món này hoàn ~5% giá" in html
    assert "Bot chính chủ" not in _example(FEED, 20_000)  # không có tên bot thì không ghi dòng chính chủ


def test_home_hero_leads_with_paste_then_money_lines_and_hides_vouchers_in_toggle():
    page = deals_html(_settings(cashbot_username="zt_shopee_bot"), FEED, now=NOW)
    head = page.split("<script")[0]
    assert "Dán link vào đây trước" in page and ">Kiểm tra món của tôi<" in page
    assert 'class="money"' in page and "Tiền từ đâu" in page and "Khi nào mất hoàn" in page
    assert '<details class="mg-more">' in page and page.index('<details class="mg-more">') < page.index('id="mg"')
    assert page.index('id="link"') < page.index('class="money"') < page.index('class="botmsg"')
    assert "__" not in head


def test_tiktok_page_has_its_own_paste_box():
    page = tiktok_html(_settings(), TikTokFeed((), NOW.timestamp()), "")
    assert "Mua TikTok Shop? Dán link vào đây trước" in page
    assert 'class="check tt-check"' in page and 'id="link"' in page and 'id="go"' in page and 'id="hint"' in page


def test_ga_funnel_events_are_named_and_carry_no_url():
    page = deals_html(_settings(site_ga4_id="G-ABC123"), FEED, now=NOW)
    for event in ("link_paste", "check_click", "buy_via_bot", "voucher_get", "marketplace_outbound_click"):
        assert f"'{event}'" in page
    funnel = page.split("let pasted=false")[1].split("})();")[0]
    assert "href" not in funnel and "value" not in funnel  # chỉ tên sự kiện và kênh
    for event in ("link_paste", "check_click", "buy_via_bot"):  # chiều GA4 «Kênh thao tác» (channel)
        assert f"'{event}',{{channel:ch()}}" in page
    assert "channel:q.dataset.kenh==='ig'?'instagram':'facebook'" in page

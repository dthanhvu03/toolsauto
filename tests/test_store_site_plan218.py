"""PLAN-218: tái cấu trúc web giai đoạn 1 (thứ tự trang Tết, đồng hồ in sẵn, một tên bot)."""

from __future__ import annotations

from datetime import date, datetime, timezone

from store_bot.site import _countdown, _mixed, _tet_calendar
from store_bot.site.deals import ShelfItem
from store_bot.site.tet import plan as tet_plan

SEEN = datetime(2026, 12, 12, 2, 0, tzinfo=timezone.utc)


def _item(item_id: int, cat: str, kw: str) -> ShelfItem:
    return ShelfItem(item_id=item_id, shop_id=1, name=kw, cat=cat, price=100_000, usual=100_000, lowest_30d=False,
                     rating=4.8, sold_30d=1000 - item_id, kw=kw, image="", shop="", seen=SEEN)


def test_tet_featured_order_puts_real_tet_corners_first_and_cleaning_last():
    # Bán chạy trước (đúng thứ tự trên web 12/12): túi rác, áo thun nữ, cây lau nhà, rồi mới tới bao lì xì.
    items = (_item(1, "tetdc", "túi đựng rác"), _item(2, "tetnu", "áo thun nữ"), _item(3, "tetdc", "cây lau nhà"),
             _item(4, "tet", "bao lì xì"), _item(5, "tet", "hộp quà tết"), _item(6, "tetnam", "áo polo nam"))
    order = [i.kw for i in _mixed(items)]
    assert order[:2] == ["bao lì xì", "hộp quà tết"]
    assert order[-2:] == ["túi đựng rác", "cây lau nhà"]
    assert sorted(order) == sorted(i.kw for i in items)


def test_countdown_is_printed_by_server_not_dashes():
    html = _countdown(1_000_000 + 3661, now=1_000_000)
    assert ">01:01:01<" in html and 'data-until="1003661"' in html and "--:--:--" not in html
    assert ">00:00:00<" in _countdown(5, now=10)


def test_tet_calendar_names_the_bot_by_its_handle():
    html = _tet_calendar(tet_plan(date(2026, 12, 12)), "https://t.me/zt_shopee_bot")
    assert "@zt_shopee_bot" in html and "Cashbot" not in html

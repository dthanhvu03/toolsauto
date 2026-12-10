"""Mùa Tết trên trang chủ: dải đếm ngược và lịch săn sale (store_bot/site/tet.py)."""

from __future__ import annotations

from datetime import date, datetime, timezone

from store_bot.config import Settings
from store_bot.site import deals_html
from store_bot.site.deals import EMPTY
from store_bot.site.tet import plan, year_name


def _settings(cashbot: str = "san_hoan_bot") -> Settings:
    return Settings(bot_token="t", admin_ids=frozenset({1}), api_public_url="https://api.example.com",
                    cashbot_username=cashbot)


def test_year_name():
    assert year_name(2027) == "Đinh Mùi" and year_name(2028) == "Mậu Thân"


def test_plan_lists_sales_until_tet_and_marks_late_ones():
    tet = plan(date(2026, 12, 10))
    assert tet.tet == date(2027, 2, 6) and tet.days_left == 58 and tet.order_by == date(2027, 1, 25)
    assert [(s.label, s.late) for s in tet.sales] == [
        ("12.12", False), ("25/12", False), ("1.1", False), ("15/1", False), ("25/1", False), ("2.2", True)]
    assert tet.sales[0].note == "Sinh nhật Shopee" and tet.sales[1].note == "Giáng sinh"


def test_plan_hidden_out_of_season():
    assert plan(date(2026, 11, 1)) is None  # xa hơn SHOW_DAYS ngày
    assert plan(date(2027, 2, 6)) is None  # mùng 1: ẩn
    assert plan(date(2029, 3, 1)) is None  # hết bảng TET
    assert plan(date(2027, 2, 5)).days_left == 1


def test_home_shows_strip_and_calendar():
    page = deals_html(_settings(), EMPTY, now=datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc))
    assert 'class="tet-strip" href="#lich-sale"' in page and "Còn <b>58 ngày</b> tới Tết Đinh Mùi" in page
    assert "Đặt trước <b>25/1</b> để kịp nhận hàng" in page
    assert 'id="lich-sale"' in page and "<b>12.12</b><small>Sinh nhật Shopee</small><span>Còn 2 ngày</span>" in page
    assert '<li class="double late"><b>2.2</b>' in page and "Hàng có thể về sau Tết" in page
    assert "Mùng 1 Tết Đinh Mùi" in page and "https://t.me/san_hoan_bot?start=web" in page
    assert "__TET" not in page and "★" not in page


def test_home_after_ship_deadline_warns():
    page = deals_html(_settings(), EMPTY, now=datetime(2027, 1, 28, 3, 0, tzinfo=timezone.utc))
    assert "Hàng đặt bây giờ có thể về sau Tết" in page and "Còn <b>9 ngày</b>" in page


def test_home_out_of_season_and_without_bot():
    off = deals_html(_settings(), EMPTY, now=datetime(2026, 10, 1, 3, 0, tzinfo=timezone.utc))
    assert 'class="tet-strip"' not in off and 'id="lich-sale"' not in off
    no_bot = deals_html(_settings(""), EMPTY, now=datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc))
    assert 'id="lich-sale"' in no_bot and "Nhận nhắc qua Cashbot" not in no_bot


def test_budget_filter_and_season_theme():
    page = deals_html(_settings(), EMPTY, now=datetime(2026, 12, 10, 3, 0, tzinfo=timezone.utc))
    assert '<body class="tet-season">' in page and "Sắm Tết có hoàn tiền" in page
    assert 'class="budget"' in page and "</svg>Quà Tết</span>" in page
    assert 'data-max="100000" aria-pressed="false">Dưới 100k' in page and 'data-max="500000"' in page
    assert '<a href="/?gia=200#deals-title">Dưới 200k</a>' in page
    off = deals_html(_settings(), EMPTY, now=datetime(2026, 10, 1, 3, 0, tzinfo=timezone.utc))
    assert '<body class="">' in off and "</svg>Ngân sách</span>" in off and "Sắm Tết" not in off
    assert "__" not in off.split("<style>")[0] and "__SEASON__" not in off and "__EYEBROW__" not in off

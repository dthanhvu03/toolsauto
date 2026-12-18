"""PLAN-208: lý do để người lạ dám dùng bot: số liệu thật, ví dụ hoàn, mức rút, ngày sale đôi."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from store_bot.site import _example, _sale_banner, deals_html
from store_bot.site.deals import DealFeed, SiteDeal
from store_bot.site.deals import EMPTY as DEALS_EMPTY
from store_bot.site.proof import Proof, ProofSource, read
from tests.test_store_site_ui import _settings

NOW = datetime(2026, 12, 9, 1, 0, tzinfo=timezone.utc)


def _deal(item: int, price: int, cashback: int, name: str = "Áo polo nam") -> SiteDeal:
    return SiteDeal(item, 1, name, "nam", price, price * 2, False, cashback, 4.8, 100, "https://s.shopee.vn/x", NOW)


def _db(tmp_path, min_withdraw: str | None = None, name: str = "cashback.sqlite") -> str:
    path = str(tmp_path / name)
    conn = sqlite3.connect(path)
    conn.executescript(
        "CREATE TABLE bot_state (key TEXT PRIMARY KEY, value TEXT);"
        "CREATE TABLE telegram_users (telegram_user_id INTEGER);"
        "CREATE TABLE link_requests (id INTEGER, link_status TEXT);"
        "CREATE TABLE cashback_entries (conversion_id TEXT, status TEXT);"
        "CREATE TABLE cashback_payouts (telegram_user_id INTEGER, amount_vnd INTEGER, status TEXT);"
        "INSERT INTO telegram_users VALUES (1), (2), (-3);"
        "INSERT INTO link_requests VALUES (1, 'created'), (2, 'created'), (3, 'created'), (4, 'created'), (5, 'rejected'), (6, 'choice');"
        "INSERT INTO cashback_entries VALUES ('a', 'available'), ('b', 'cancelled'), ('a:ref', 'available');"
        "INSERT INTO cashback_payouts VALUES (1, 100000, 'paid_confirmed'), (1, 30000, 'paid_confirmed'), "
        "(2, 20000, 'paid_confirmed'), (3, 50000, 'requested');")
    if min_withdraw is not None:
        conn.execute("INSERT INTO bot_state VALUES ('wallet_min_withdraw_vnd', ?)", (min_withdraw,))
    conn.commit()
    conn.close()
    return path


def test_read_counts_only_confirmed_payouts(tmp_path):
    assert read(_db(tmp_path, "20000")) == Proof(users=3, links=4, orders=1, paid_users=2, min_withdraw=20_000)
    assert read(_db(tmp_path, None, "default.sqlite")).min_withdraw == 10_000


def test_source_caches_and_keeps_last_on_error(tmp_path):
    calls, clock = [], [0.0]

    def reader(path):
        calls.append(path)
        if len(calls) == 2:
            raise sqlite3.OperationalError("locked")
        return Proof(5, 6, 7, 0, 10_000)

    source = ProofSource("x", ttl=600, clock=lambda: clock[0], reader=reader)
    first = source.get()
    assert source.get() is first and len(calls) == 1
    clock[0] = 601
    assert source.get() == first and len(calls) == 2  # lỗi: giữ số cũ
    assert ProofSource(str(tmp_path / "missing" / "db.sqlite")).get() is None


def test_home_shows_real_numbers_example_and_minimum():
    feed = DealFeed((_deal(1, 380_000, 28_500, "Áo polo nam cotton"), _deal(2, 50_000, 1_000)), NOW)
    page = deals_html(_settings(), feed, now=NOW, proof=Proof(69, 299, 29, 3, 20_000))
    # Ví dụ tin bot: món có % hoàn ở giữa, ghi rõ là ví dụ (PLAN-219)
    assert 'class="botmsg" aria-label="Ví dụ tin bot trả lời"' in page and "Hoàn dự kiến: khoảng" in page
    assert "deal trong trang hoàn ~2–8%" in page and "rút từ <b>20.000đ</b> về ngân hàng" in page
    assert "Ví có từ 20.000đ" in page and "__" not in page.split("<script")[0]
    assert 'data-count="69" data-unit="">69</b><span>người đã dùng bot' in page
    assert 'class="stat paid"' in page and 'data-count="3" data-unit="">3</b><span>khách đã nhận tiền hoàn' in page
    assert "188.836" not in page and "đã chuyển về tài khoản khách" not in page  # không lộ số tiền đã chuyển
    assert page.index('id="link"') < page.index('class="botmsg"') < page.index('class="stats"')  # ô dán lên đầu, số liệu sau (chủ bot 10/12)
    hidden = deals_html(_settings(), DEALS_EMPTY, now=NOW)
    assert 'class="stats"' not in hidden and "Rút từ 10.000đ" in hidden and "Ví dụ hôm nay" not in hidden


def test_example_escapes_name_and_falls_back_without_image():
    feed = DealFeed((_deal(1, 100_000, 5_000, "Kem <b>chống nắng</b>"),), NOW)
    html = _example(feed, 10_000)
    assert "Kem &lt;b&gt;chống nắng&lt;/b&gt;" in html and "<b>chống" not in html and "<img" not in html


def test_double_day_sale_banner():
    def at(day: int, month: int = 12) -> str:
        return _sale_banner(datetime(2026, month, day, 3, 0, tzinfo=timezone.utc))
    assert at(8) == ""  # 4 ngày trước: chưa báo
    nine = at(9)
    # Ghi thứ mở sale, đồng hồ đếm giờ: không còn số ngày đặt cạnh lịch «Còn 3 ngày» (chủ bot 10/12/2026)
    assert "Sale 12.12 mở lúc 0:00 thứ Bảy (12/12)" in nine and 'data-until="' in nine and "còn hơn" not in nine
    assert "Sale 12.12 mở lúc 0:00 đêm nay" in at(11)
    assert str(int(datetime(2026, 12, 11, 17, 0, tzinfo=timezone.utc).timestamp())) in nine  # 0:00 12/12 giờ VN
    assert "Sale 12.12 đang diễn ra" in at(12) and "data-until" not in at(12)
    assert at(13) == "" and "Sale 11.11 mở lúc 0:00 đêm nay" in at(10, 11) and "Sale 11.11 mở lúc 0:00 thứ Tư (11/11)" in at(9, 11)


def test_deals_default_to_most_cashback_and_voucher_section():
    feed = DealFeed((_deal(1, 1_000, 93, "Cáp sạc"), _deal(2, 380_000, 28_500, "Áo polo")), NOW)
    page = deals_html(_settings(), feed, now=NOW)
    assert page.index('id="d2"') < page.index('id="d1"')  # món 1.000đ không đứng đầu
    assert '<option value="cash">Hoàn nhiều nhất</option><option value="drop">' in page
    assert "Lưu ý khi dùng mã giảm" in page and 'data-offer="fb">24%<' in page and 'data-offer="ig">22%<' in page


def test_duplicate_names_shown_once_and_show_more_button():
    feed = DealFeed((_deal(1, 99_998, 6_140, "Khăn giấy TopGia"), _deal(2, 84_001, 5_608, "Khăn  giấy topgia"),
                     _deal(3, 50_000, 1_000, "Kem")), NOW)
    page = deals_html(_settings(), feed, now=NOW)
    assert 'id="d1"' in page and 'id="d2"' not in page and "<b>2</b> món" in page
    assert 'id="more"' in page and "Có mất phí" in page.split("<details open>", 1)[1][:200]

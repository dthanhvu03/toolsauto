"""PLAN-177 Phase 1: degraded unquoted + deadline + flags (không live Shopee/ALT)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

from cashback import service as service_module
from cashback.affiliate import is_valid_sub_id
from cashback.config import load_settings
from cashback.db import TrackingRepository
from cashback.messages import STALE
from cashback.product_data import ProductDataError
from cashback.service import CashbackService
from tests.test_cashback_bot import FakeClient, choose, payload, settings


NOW = datetime(2026, 10, 21, 8, 8, tzinfo=timezone.utc)


def repo(tmp_path) -> TrackingRepository:
    store = TrackingRepository(str(tmp_path / "cashback.sqlite"))
    store.migrate()
    return store


def test_degraded_when_product_data_timeout(tmp_path):
    bot = CashbackService(
        settings(tmp_path, product_quote_allow_degraded=True),
        repo(tmp_path),
        FakeClient(error=ProductDataError("timeout")),
    )
    reply = bot.handle_text(111, "buyer", "https://shopee.vn/product/9/8", update_id=17701, now=NOW)
    assert reply.button_url is None
    assert reply.inline_keyboard[0][0][0] == "🎟 Mã giảm Facebook 24%"
    bought = choose(bot, reply, update_id=17751)
    query = parse_qs(urlparse(bought.button_url).query)
    assert is_valid_sub_id(query["sub_id"][0])
    assert query["origin_link"] == ["https://shopee.vn/product/9/8"]
    # Không bịa số hoàn / giá
    assert "Hoàn thêm dự kiến" not in reply.text
    assert "14.000" not in reply.text
    assert "250.000" not in reply.text

    conn = sqlite3.connect(tmp_path / "cashback.sqlite")
    row = conn.execute(
        "SELECT link_status, estimated_commission, estimated_cashback, item_id, shop_id "
        "FROM link_requests WHERE link_status = 'choice'"
    ).fetchone()
    assert row[0] == "choice"
    assert row[1] is None and row[2] is None
    assert row[3] == 8 and row[4] == 9
    snap = conn.execute("SELECT quote_source, quote_cashback_vnd FROM link_policy_snapshots").fetchone()
    assert snap is not None
    assert snap[0] == "degraded_unquoted"
    assert snap[1] is None


def test_rollback_flag_keeps_stale(tmp_path):
    bot = CashbackService(
        settings(tmp_path, product_quote_allow_degraded=False),
        repo(tmp_path),
        FakeClient(error=ProductDataError("timeout")),
    )
    reply = bot.handle_text(111, "buyer", "https://shopee.vn/product/9/8", update_id=17702, now=NOW)
    assert reply.text == STALE
    assert reply.button_url is None


def test_stale_payload_shows_old_price_with_its_date(tmp_path):
    stale = payload(
        last_update="2026-10-05 02:50:09",
        warning="Using cached data - API fetch failed",
        price=145820,
        commission=8021,
        productName="Gối chữ U",
    )
    bot = CashbackService(
        settings(tmp_path, product_quote_allow_degraded=True),
        repo(tmp_path),
        FakeClient(stale),
    )
    reply = bot.handle_text(111, "buyer", "https://shopee.vn/product/9/8", update_id=17703, now=NOW)
    # Chủ bot 01/01/2027: số hoàn bắt buộc phải hiện. Giá cũ được dùng, nhưng phải ghi ngày; không tự bịa số.
    assert reply.button_url is None and "Hoàn thêm dự kiến" in reply.text
    assert "145.820đ <i>(giá ngày 05/10/2026)</i>" in reply.text


def _asks(tmp_path, monkeypatch, answers, **extra):
    waits = []
    monkeypatch.setattr(service_module.time, "sleep", waits.append)

    class Client:
        calls = 0

        def fetch(self, target):
            self.calls += 1
            return answers.pop(0) if len(answers) > 1 else answers[0]

    client = Client()
    bot = CashbackService(settings(tmp_path, product_quote_allow_degraded=True, **extra), repo(tmp_path), client)
    return bot.handle_text(111, "buyer", "https://shopee.vn/product/9/8", update_id=17704, now=NOW), client.calls, waits


OLD = {"last_update": "2026-10-05 02:50:09", "warning": "Using cached data - API fetch failed"}


def test_stale_price_is_asked_again_and_cashback_is_shown(tmp_path, monkeypatch):
    reply, calls, waits = _asks(tmp_path, monkeypatch, [payload(**OLD), payload()])
    assert "Hoàn thêm dự kiến" in reply.text and calls == 2 and waits == [1.5]


def test_stale_price_gives_up_after_three_asks(tmp_path, monkeypatch):
    reply, calls, waits = _asks(tmp_path, monkeypatch, [payload(**OLD)])
    assert "giá ngày 05/10/2026" in reply.text and reply.inline_keyboard and calls == 3 and waits == [1.5, 3.0]


def test_stale_price_is_not_asked_again_when_time_is_short(tmp_path, monkeypatch):
    _reply, calls, waits = _asks(tmp_path, monkeypatch, [payload(**OLD)], product_quote_deadline_sec=9.0)
    assert calls == 1 and waits == []


def test_other_errors_are_not_asked_again(tmp_path, monkeypatch):
    _reply, calls, waits = _asks(tmp_path, monkeypatch, [{"status": "error"}])
    assert calls == 1 and waits == []


def test_deadline_skips_short_when_expired(tmp_path, monkeypatch):
    calls = []

    def fake_shorten(*_a, **_k):
        calls.append("shorten")
        return "https://s.shopee.vn/SHORT"

    monkeypatch.setattr("cashback.service.shorten_shopee_url", fake_shorten)
    # Deadline đã hết trước khi build URL phụ.
    clock = {"t": 1000.0}
    monkeypatch.setattr("cashback.service.time.monotonic", lambda: clock["t"])

    bot = CashbackService(
        settings(tmp_path, product_quote_allow_degraded=True, product_quote_deadline_sec=20.0),
        repo(tmp_path),
        FakeClient(error=ProductDataError("transport")),
    )
    # handle_text set deadline = monotonic()+20 = 1020; bump clock past it before build.
    original = bot._degraded_unquoted_link

    def wrap(*args, **kwargs):
        clock["t"] = 1021.0
        return original(*args, **kwargs)

    monkeypatch.setattr(bot, "_degraded_unquoted_link", wrap)
    # Actually wrap inside: after resolve, expire before _build_affiliate_url
    def degraded(*args, **kwargs):
        # Call real but force deadline already passed by patching build
        kwargs = dict(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(bot, "_degraded_unquoted_link", original)

    # Simpler: call _build_affiliate_url with expired deadline
    url, source = bot._build_affiliate_url(
        "https://shopee.vn/product/9/8", "deadsub1", deadline=999.0, item_id=8,
    )
    assert "an_redir" in url
    assert source == "an_redir"
    assert calls == []


def test_deadline_budget_is_forwarded_and_expiry_skips_remaining_calls(tmp_path, monkeypatch):
    """Contract only; real delayed HTTP deadline checks live in Step 2.3 tests."""
    budget = 0.25
    bot = CashbackService(
        settings(tmp_path, product_quote_allow_degraded=True, product_quote_deadline_sec=budget,
                 alt_shopee_link_fallback=True),
        repo(tmp_path),
        FakeClient(error=ProductDataError("timeout")),
    )
    clock = {"t": 1000.0}
    monkeypatch.setattr("cashback.service.time.monotonic", lambda: clock["t"])
    calls = []

    def slow_shorten(url, sub_id="AUTOSALE", timeout=6.0, *, deadline=None):
        calls.append((url, sub_id, timeout, deadline))
        assert deadline == 1020.0  # bấm mã có ngân sách riêng 20 giây
        assert 0 < timeout <= deadline - clock["t"]
        clock["t"] = deadline  # The provider uses its entire allowed budget.
        return None

    class Unexpected:
        def create_short(self, *args, **kwargs):
            raise AssertionError("ALT must not run after the shared deadline")

        def sign_tracking_only(self, *args, **kwargs):
            raise AssertionError("AffiPad must not run after the shared deadline")

    bot.alt_shopee_link = bot.affipad = Unexpected()
    monkeypatch.setattr("cashback.service.shorten_shopee_url", slow_shorten)
    reply = bot.handle_text(111, "buyer", "https://shopee.vn/product/9/8", update_id=17704, now=NOW)
    bought = choose(bot, reply, update_id=17754)
    assert bought.button_url and "an_redir" in bought.button_url
    assert len(calls) == 1
    assert calls[0][0] == "https://shopee.vn/product/9/8"
    assert clock["t"] == 1020.0


def test_alt_flag_default_off_and_mock_contract(tmp_path):
    cfg = load_settings(
        {
            "CASHBACK_BOT_TOKEN": "123:abc",
            "SHOPEE_AFFILIATE_ID": "17300001",
            "ADDLIVETAG_API_KEY": "k",
            "CASHBACK_RATE_PERCENT": "70",
            "PRODUCT_MAX_AGE_HOURS": "3",
            "CUSTOMER_ACCESS_ENABLED": "false",
            "CASHBACK_ALLOWED_TELEGRAM_IDS": "111",
        }
    )
    assert cfg.product_quote_allow_degraded is True
    assert cfg.alt_shopee_link_fallback is False

    class MockAlt:
        def __init__(self):
            self.calls = []

        def create_short(self, product_url, sub_id, *, timeout):
            self.calls.append((product_url, sub_id, timeout))
            return "https://s.shopee.vn/ALTMOCK"

    bot = CashbackService(
        settings(tmp_path, product_quote_allow_degraded=True, alt_shopee_link_fallback=True),
        repo(tmp_path),
        FakeClient(error=ProductDataError("http_error")),
    )
    mock = MockAlt()
    bot.alt_shopee_link = mock
    # Không có bridge trong pytest → fallback alt khi flag bật
    reply = bot.handle_text(111, "buyer", "https://shopee.vn/product/9/8", update_id=17705, now=NOW)
    bought = choose(bot, reply, update_id=17755)
    assert bought.button_url == "https://s.shopee.vn/ALTMOCK"
    assert mock.calls and mock.calls[0][0] == "https://shopee.vn/product/9/8"

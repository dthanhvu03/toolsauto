"""Hạn mức SePay 50 giao dịch / tháng: đủ số thì ngừng tự cộng, admin xác nhận tay (chủ bot, 31/12/2026)."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from store import messages as msg
from store import sepay
from store.api_server import create_app
from store.bot import StoreBot
from tests.test_store_bot import ADMIN, BUYER, FakeTelegram, InlineExecutor, _click, _settings
from tests.test_store_bot import repo as repo  # noqa: F401 — fixture

AUTH = {"Authorization": "Apikey sepay-secret"}


@pytest.fixture
def shop(repo):  # noqa: F811
    telegram, settings = FakeTelegram(), _settings(sepay_monthly_limit=2)
    client = TestClient(create_app(settings, repo, telegram, executor=InlineExecutor()))

    def pay(ref, topup=None, amount=50_000, content=None):
        hook = {"id": ref, "transferType": "in", "transferAmount": amount, "content": content or topup.code}
        assert client.post("/webhooks/sepay", json=hook, headers=AUTH).json() == {"success": True}

    return pay, repo, telegram, settings


def _topup(repo):  # noqa: F811
    return repo.create_topup(BUYER, 50_000)


def test_auto_until_the_limit_then_admin_confirms_by_hand(shop):
    pay, repo, telegram, settings = shop  # noqa: F811
    pay(1, content="khong co ma")  # SePay vẫn tính giao dịch không khớp mã
    assert sepay.auto(settings, repo)
    pay(2, _topup(repo))
    assert repo.get_user(BUYER).balance == 50_000, "giao dịch thứ 2 vẫn trong hạn mức"
    assert not sepay.auto(settings, repo)
    assert sum("đã đủ 2 giao dịch" in t for t in telegram.texts_to(ADMIN)) == 1

    third = _topup(repo)
    pay(3, third)
    assert repo.get_user(BUYER).balance == 50_000 and repo.get_topup(third.id).status == "pending"
    assert any("hết hạn mức SePay" in t and f"#{third.id}" in t for t in telegram.texts_to(ADMIN))
    StoreBot(settings, repo, telegram, bot_username="", executor=InlineExecutor()).handle_update(
        _click(ADMIN, f"a:tc:{third.id}", "boss"))
    assert repo.get_user(BUYER).balance == 100_000
    pay(3, third)  # SePay gửi lại sau khi đã bấm tay
    assert repo.get_user(BUYER).balance == 100_000 and "đã bấm ✅" in telegram.texts_to(ADMIN)[-1]


def test_resent_transfer_counts_once(shop):
    pay, repo, _telegram, settings = shop  # noqa: F811
    topup = _topup(repo)
    for _ in range(3):
        pay(1, topup)
    assert sepay.used(settings, repo) == 1 and repo.get_user(BUYER).balance == 50_000


def test_wrong_amount_after_the_limit_has_no_confirm_hint(shop):
    pay, repo, telegram, _settings_ = shop  # noqa: F811
    pay(1, content="a")
    pay(2, content="b")
    pay(3, _topup(repo), amount=20_000)
    assert "lệch tiền" in telegram.texts_to(ADMIN)[-1] and repo.get_user(BUYER).balance == 0


def test_cycle_follows_the_vietnam_calendar():
    last_minute = datetime(2026, 12, 31, 16, 59, tzinfo=timezone.utc)  # 23:59 giờ VN 31/12
    assert sepay.cycle_start(last_minute, 1).strftime("%Y-%m-%d") == "2026-12-01"
    assert sepay.cycle_start(last_minute + timedelta(minutes=1), 1).strftime("%Y-%m-%d") == "2027-01-01"
    assert sepay.next_cycle(last_minute, 1).strftime("%Y-%m-%d") == "2027-01-01"
    assert sepay.cycle_start(datetime(2027, 1, 10, tzinfo=timezone.utc), 15).strftime("%Y-%m-%d") == "2026-12-15"


def test_new_cycle_turns_auto_back_on(shop):
    pay, repo, _telegram, settings = shop  # noqa: F811
    pay(1, content="a")
    pay(2, content="b")
    assert not sepay.auto(settings, repo)
    assert sepay.auto(settings, repo, datetime.now(timezone.utc) + timedelta(days=32))


def test_customer_text_gives_time_for_manual_confirmation(repo):  # noqa: F811
    args = (_topup(repo), "MB", "123", "SHOP")
    assert "5 phút" in msg.topup_instructions(*args, True)
    manual = msg.topup_instructions(*args, False)
    assert "12 giờ" in manual and "5 phút" not in manual and "Shop kiểm tra" in manual

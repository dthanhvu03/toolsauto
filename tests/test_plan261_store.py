"""PLAN-261: tiền nạp đã cộng mà tiến trình dừng trước khi báo khách / tự mua → luồng nền làm nốt, đúng một lần."""
# ruff: noqa: F811 — fixture của test_store_bot được nhập rồi dùng làm tham số test
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from store_bot import bot as bot_module
from store_bot.db import StoreRepository
from tests.test_store_bot import ADMIN, BUYER, bot, product, repo  # noqa: F401 — fixture dùng lại


def _paid(repo, product_id=None, amount=20_000, minutes_ago=5):
    """Mã đã cộng tiền từ ``minutes_ago`` phút trước, bước sau đó chưa chạy (như store-api chết ngay sau commit)."""
    topup = repo.create_topup(BUYER, amount, product_id, 1 if product_id else None, amount if product_id else None)
    repo.confirm_topup(topup.id, "sepay", credited=amount, bank_ref=f"sepay:{topup.id}")
    when = (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds")
    with sqlite3.connect(repo.path) as conn:
        conn.execute("UPDATE topups SET resolved_at = ? WHERE id = ?", (when, topup.id))
    return repo.get_topup(topup.id)


def _orders(repo) -> list[tuple]:
    with sqlite3.connect(repo.path) as conn:
        return conn.execute("SELECT client_ref, status FROM orders ORDER BY id").fetchall()


def test_lost_topup_is_finished_and_buys_once(bot, repo, product):
    store, telegram = bot
    topup = _paid(repo, product)

    assert store.finish_lost_topups() == 1
    assert _orders(repo) == [(f"topup:{topup.id}", "done")]
    assert any("https://g.co/" in text for text in telegram.texts_to(BUYER)), "khách nhận hàng"
    assert repo.get_user(BUYER).balance == 0

    assert store.finish_lost_topups() == 0, "lần quét sau không làm lại"
    assert len(_orders(repo)) == 1


def test_topup_without_purchase_only_tells_the_customer(bot, repo):
    store, telegram = bot
    _paid(repo)
    assert store.finish_lost_topups() == 1
    assert _orders(repo) == [] and repo.get_user(BUYER).balance == 20_000
    assert len(telegram.texts_to(BUYER)) == 1


def test_fresh_topup_is_left_to_the_normal_path(bot, repo, product):
    store, _ = bot
    _paid(repo, product, minutes_ago=1)
    assert store.finish_lost_topups() == 0 and _orders(repo) == []


def test_old_lost_topup_alerts_admin_and_never_buys(bot, repo, product):
    store, telegram = bot
    topup = _paid(repo, product, minutes_ago=90)
    assert store.finish_lost_topups() == 1
    assert _orders(repo) == [] and repo.get_user(BUYER).balance == 20_000
    assert telegram.texts_to(BUYER) == []
    assert any(f"nạp #{topup.id}" in text for text in telegram.texts_to(ADMIN))
    assert store.finish_lost_topups() == 0


def test_normal_credit_marks_itself_done(bot, repo, product):
    store, _ = bot
    topup = repo.create_topup(BUYER, 20_000, product, 1, 20_000)
    paid, balance, _ = repo.confirm_topup(topup.id, "sepay", credited=20_000, bank_ref="sepay:9")
    store.on_topup_credited(paid, balance)
    assert repo.unfollowed_topups(0, 10**9) == []
    assert len(_orders(repo)) == 1


def test_failed_customer_message_is_not_retried_by_the_background_step(bot, repo, product, monkeypatch):
    store, telegram = bot
    topup = _paid(repo, product)

    def blocked(*args, **kwargs):
        raise RuntimeError("bot was blocked by the user")

    monkeypatch.setattr(telegram, "send_message", blocked)
    try:
        store.on_topup_credited(topup, 20_000)
    except RuntimeError:
        pass
    assert repo.unfollowed_topups(0, 10**9) == []


def test_two_processes_cannot_both_take_the_same_topup(repo):
    topup = _paid(repo)
    assert repo.mark_topup_followed(topup.id) is True
    assert repo.mark_topup_followed(topup.id) is False


def test_new_column_backfills_old_topups_only_once(tmp_path):
    path = str(tmp_path / "old.sqlite")
    first = StoreRepository(path)
    first.migrate()
    first.touch_user(BUYER, "khach", "khach")
    old = first.create_topup(BUYER, 10_000)
    first.confirm_topup(old.id, "admin:1")
    with sqlite3.connect(path) as conn:
        conn.execute("ALTER TABLE topups DROP COLUMN followed_up_at")  # DB từ trước PLAN-261

    again = StoreRepository(path)
    again.migrate()
    assert again.unfollowed_topups(0, 10**9) == [], "mã cũ coi như đã xử lý"

    lost = _paid(again, minutes_ago=5)
    again.migrate()  # restart sau này không được xoá dấu «chưa xử lý» của mã mới
    assert [t.id for t in again.unfollowed_topups(0, 10**9)] == [lost.id]


def test_windows_are_ordered():
    assert bot_module.LOST_TOPUP_WAIT_SEC < bot_module.LOST_TOPUP_AUTO_SEC < bot_module.LOST_TOPUP_STALE_SEC


# ── Đợt 4B ────────────────────────────────────────────────────────────────────────────────────────────
from fastapi.testclient import TestClient  # noqa: E402

from store_bot.api_server import _whole_vnd, create_app  # noqa: E402
from store_bot.upstream import REJECTED, BuyResult  # noqa: E402
from tests.test_store_bot import FakeTelegram, InlineExecutor, _settings, fatcat  # noqa: E402,F401


def test_topup_code_found_when_memo_has_nap_before_it(repo):
    topup = repo.create_topup(BUYER, 50_000)
    for memo in (f"nap tien {topup.code}", f"NAP {topup.code} ck", f"nap{topup.code.lower()}", f"napnap {topup.code}"):
        found = repo.find_topup_in_text(memo)
        assert found is not None and found.id == topup.id, memo
    assert repo.find_topup_in_text("nap tien khong co ma") is None


def test_whole_vnd_reads_what_sepay_may_send():
    assert _whole_vnd(100000) == 100000 and _whole_vnd("100000") == 100000 and _whole_vnd("100000.00") == 100000
    assert _whole_vnd(100000.0) == 100000 and _whole_vnd(None) == 0 and _whole_vnd("") == 0
    for junk in ("abc", "100.000đ", "1e999", "nan", 100.5, "12,5", [], True and "x"):
        assert _whole_vnd(junk) is None, junk


def test_sepay_unreadable_amount_answers_ok_and_never_credits(repo):
    telegram = FakeTelegram()
    client = TestClient(create_app(_settings(), repo, telegram, executor=InlineExecutor()))
    topup = repo.create_topup(BUYER, 50_000)
    hook = {"id": 7, "transferType": "in", "transferAmount": "năm mươi nghìn", "content": topup.code}
    reply = client.post("/webhooks/sepay", json=hook, headers={"Authorization": "Apikey sepay-secret"})
    assert reply.status_code == 200 and reply.json() == {"success": True}, "500 thì SePay gửi lại mãi"
    assert repo.get_user(BUYER).balance == 0
    assert any("không đọc được" in text for text in telegram.texts_to(ADMIN))


def test_sepay_decimal_string_amount_still_credits(repo):
    telegram = FakeTelegram()
    client = TestClient(create_app(_settings(), repo, telegram, executor=InlineExecutor()))
    topup = repo.create_topup(BUYER, 50_000)
    hook = {"id": 8, "transferType": "in", "transferAmount": "50000.00", "content": topup.code}
    client.post("/webhooks/sepay", json=hook, headers={"Authorization": "Apikey sepay-secret"})
    assert repo.get_user(BUYER).balance == 50_000


def test_order_that_goes_back_to_waiting_is_not_announced_again(fatcat, repo):
    store, telegram, fake, products = fatcat
    fake.funds = 1_000
    store.sync_upstream()
    repo.adjust_balance(BUYER, 200_000, "test", "admin")
    order = repo.buy(BUYER, products[34].id, 1)
    assert order.waiting_funds
    quiet = (len(telegram.sent), len(telegram.edits))

    for _ in range(3):
        # Sổ của bot tưởng ví nguồn đã đủ, nhưng nguồn vẫn từ chối vì thiếu tiền (giá nguồn tăng sau lúc bán).
        repo.set_state("upstream_balance", "500000")
        fake.results = [BuyResult(REJECTED, [], None, None, 402, "Insufficient balance")]
        store.retry_pending()

    assert repo.get_order(order.id).waiting_funds and len(fake.calls) >= 1
    assert (len(telegram.sent), len(telegram.edits)) == quiet, "đơn quay lại chờ thì không nhắn khách / admin lần nữa"


# ── Đợt 4: Stars không giữ vốn FatCat vô thời hạn ────────────────────────────────────────────────────
from store_bot.stars_ledger import UNPAID_AUTO_RELEASE, vendor_hold  # noqa: E402
from tests.test_store_stars import approve, checkout, env, paid  # noqa: E402,F401


def _age_approval(env, by):
    with env.repo._tx() as conn:
        conn.execute("UPDATE stars_checkouts SET approved_at=?", ((datetime.now(timezone.utc) - by).isoformat(),))


def test_unpaid_stars_checkout_releases_the_vendor_hold_after_24_hours(env):  # noqa: F811
    row = checkout(env)
    approve(env, row)
    _age_approval(env, UNPAID_AUTO_RELEASE - timedelta(minutes=5))
    env.bot.stars.recover()
    with env.repo._read() as conn:
        assert vendor_hold(conn), "chưa tới 24 giờ thì vẫn giữ"
    assert not env.tg.messages

    _age_approval(env, UNPAID_AUTO_RELEASE + timedelta(minutes=1))
    env.bot.stars.recover()
    with env.repo._read() as conn:
        assert not vendor_hold(conn)
    assert env.ledger.get(row["payload"])["status"] == "expired_unpaid"
    assert any("nhả vốn FatCat" in text for _chat, text, _markup in env.tg.messages)

    sent = len(env.tg.messages)
    env.bot.stars.recover()
    assert len(env.tg.messages) == sent, "báo admin một lần"


def test_late_payment_after_auto_release_is_kept_for_review_not_bought(env):  # noqa: F811
    row = checkout(env)
    approve(env, row)
    _age_approval(env, UNPAID_AUTO_RELEASE + timedelta(minutes=1))
    env.bot.stars.recover()
    env.bot.handle_update(paid(row))
    with env.repo._read() as conn:
        assert conn.execute("SELECT disposition FROM stars_charges").fetchone()[0] == "quarantined"
    env.queue.run()
    assert not env.client.calls


def test_paid_checkout_is_never_auto_released(env):  # noqa: F811
    row = checkout(env)
    approve(env, row)
    env.ledger.payment(2, paid(row)["message"]["successful_payment"], datetime.now(timezone.utc).isoformat())
    _age_approval(env, UNPAID_AUTO_RELEASE * 3)
    assert env.ledger.expire_stale_unpaid() == []
    assert env.ledger.get(row["payload"])["status"] == "paid"

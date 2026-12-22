"""PLAN-261: một đơn lỗi không làm đứng sổ hoàn tiền của mọi khách, và admin được báo."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from unittest.mock import MagicMock

import pytest

from cashback_bot.admin_notify import AdminNotifier
from tests.test_cashback_wallet import ADMIN, _bot, _link, _order

MOMENT = datetime(2026, 10, 21, 10, tzinfo=timezone.utc)


def _entries(bot) -> dict[str, str]:
    with bot.repo.connect() as conn:
        return {row[0]: row[1] for row in conn.execute("SELECT conversion_id, status FROM cashback_entries")}


def _break_order(bot, bad: str, error: Exception) -> None:
    real = bot._real_cashback

    def cashback_for(commission, row):
        if row["conversion_id"] == bad:
            raise error
        return real(commission, row)

    bot._real_cashback = cashback_for


def _two_orders(tmp_path):
    bot = _bot(tmp_path)
    sub = _link(bot)
    _order(bot, sub, cid="o1")
    _order(bot, sub, cid="o2")
    return bot


def test_one_bad_order_does_not_stop_the_others(tmp_path):
    bot = _two_orders(tmp_path)
    bot.admin_notifier = MagicMock()
    _break_order(bot, "o1", ValueError("dữ liệu lạ"))

    bot.refresh_wallet(MOMENT)

    assert _entries(bot) == {"o2": "pending"}, "đơn lành vẫn vào sổ, đơn lỗi giữ nguyên (chưa có dòng)"
    assert [cid for cid, _ in bot.wallet.refresh_failures] == ["o1"]
    day, skipped, fatal = bot.admin_notifier.notify_wallet_refresh_failed.call_args.args
    assert day == "2026-10-21" and fatal is None and skipped[0][0] == "o1" and "dữ liệu lạ" in skipped[0][1]


def test_bad_order_is_picked_up_once_it_is_fixed(tmp_path):
    bot = _two_orders(tmp_path)
    bot.admin_notifier = MagicMock()
    real = bot._real_cashback
    _break_order(bot, "o1", ValueError("x"))
    bot.refresh_wallet(MOMENT)
    bot._real_cashback = real

    bot.refresh_wallet(MOMENT)

    assert _entries(bot) == {"o1": "pending", "o2": "pending"}
    assert bot.wallet.refresh_failures == []
    assert bot.admin_notifier.notify_wallet_refresh_failed.call_count == 1


def test_trigger_abort_rolls_back_only_that_order(tmp_path):
    bot = _two_orders(tmp_path)
    bot.admin_notifier = MagicMock()
    with bot.repo.connect() as conn:
        conn.execute(
            "CREATE TRIGGER test_block_o1 BEFORE INSERT ON cashback_entries WHEN NEW.conversion_id = 'o1' "
            "BEGIN SELECT RAISE(ABORT, 'chặn o1'); END"
        )

    bot.refresh_wallet(MOMENT)

    assert _entries(bot) == {"o2": "pending"}
    assert "chặn o1" in bot.wallet.refresh_failures[0][1]


def test_locked_database_stops_the_whole_run_and_writes_nothing(tmp_path):
    bot = _two_orders(tmp_path)
    bot.admin_notifier = MagicMock()
    _break_order(bot, "o2", sqlite3.OperationalError("database is locked"))

    with pytest.raises(sqlite3.OperationalError):
        bot.refresh_wallet(MOMENT)

    assert _entries(bot) == {}, "lỗi cả DB thì không ghi dở một nửa"
    day, skipped, fatal = bot.admin_notifier.notify_wallet_refresh_failed.call_args.args
    assert skipped == [] and "database is locked" in fatal


def test_admin_gets_one_message_per_day_for_the_same_orders(tmp_path):
    bot = _two_orders(tmp_path)
    notifier = AdminNotifier(bot.repo, MagicMock(), chat_id=ADMIN, enabled=True)

    for _ in range(3):
        notifier.notify_wallet_refresh_failed("2026-10-21", [("o1", "ValueError: x")], None)
    notifier.notify_wallet_refresh_failed("2026-10-21", [], "OperationalError: database is locked")

    with bot.repo.connect() as conn:
        rows = conn.execute(
            "SELECT message_html FROM admin_notifications WHERE event_type = 'WALLET_REFRESH_FAILED' ORDER BY id"
        ).fetchall()
    assert len(rows) == 2
    assert "Bỏ qua <b>1</b> đơn" in rows[0][0] and "o1" in rows[0][0]
    assert "Cả lượt cập nhật dừng" in rows[1][0]


# ── Đợt 4B: kênh web ──────────────────────────────────────────────────────────────────────────────────
import time  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from cashback_bot.web_channel import WebConfig, WebStore, create_app  # noqa: E402
from tests.test_cashback_bot import NOW, FakeClient, payload, service  # noqa: E402
from tests.test_cashback_web_channel import BOT_TOKEN, SECRET, H, _google, _signed  # noqa: E402

BOSS = 7


def _web(tmp_path):
    bot = service(tmp_path, FakeClient(payload()), customer_access_enabled=True, admin_user_ids=frozenset({BOSS}))
    store = WebStore(bot.repo)
    store.migrate()
    config = WebConfig(True, SECRET, "client.apps.googleusercontent.com", BOT_TOKEN)
    return bot, TestClient(create_app(config, store, bot, bot.wallet, google_verify=_google, clock=lambda: NOW))


def _telegram_session(client, user_id: int, username: str | None = None) -> dict:
    fields = {"id": user_id, "first_name": "An", "auth_date": int(NOW.timestamp())}
    if username:
        fields["username"] = username
    res = client.post("/auth/telegram", json=_signed(fields), headers=H)
    assert res.status_code == 200, res.text
    return {**H, "x-session": res.json()["session"]}


def test_admin_text_is_not_an_admin_command_on_the_web(tmp_path, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: NOW.timestamp())
    bot, client = _web(tmp_path)
    assert bot.admin_panel.is_admin(BOSS)
    on_telegram = bot.handle_text(BOSS, "boss", "/admin", now=NOW)
    session = _telegram_session(client, BOSS, "boss")

    on_web = client.post("/bot", json={"text": "/admin"}, headers=session)

    assert on_web.status_code == 200
    assert on_web.json()["html"] != on_telegram.text, "trang admin không được mở qua phiên web"
    assert not any(b.get("data", "").startswith("a:") for row in on_web.json()["buttons"] for b in row)


def test_web_login_keeps_the_known_telegram_username(tmp_path, monkeypatch):
    monkeypatch.setattr(time, "time", lambda: NOW.timestamp())
    bot, client = _web(tmp_path)
    bot.handle_text(555, "an_nguyen", "/start", now=NOW)
    session = _telegram_session(client, 555)  # nút đăng nhập không gửi username

    client.post("/bot", json={"text": "/vi"}, headers=session)

    with bot.repo.connect() as conn:
        assert conn.execute("SELECT username FROM telegram_users WHERE telegram_user_id = 555").fetchone()[0] == "an_nguyen"


def test_bad_json_bodies_are_400_not_500(tmp_path):
    _bot, client = _web(tmp_path)
    session = {**H, "x-session": client.post("/auth/google", json={"credential": "1001"}, headers=H).json()["session"]}
    for path, headers in (("/auth/google", H), ("/auth/telegram", H), ("/auth/link", H), ("/bot", session)):
        for body in ("[]", "null", "không phải json", '"chuỗi"'):
            res = client.post(path, content=body, headers={**headers, "content-type": "application/json"})
            assert res.status_code == 400, (path, body, res.status_code)


# ── Đợt 4B: dòng thu hồi, thay sao kê ─────────────────────────────────────────────────────────────────
from tests.test_cashback_settlement import _bank, _conv, _matched, _payment, world  # noqa: E402,F401
from tests.test_cashback_wallet import _financially_ready  # noqa: E402


def _commission_now(bot, cid: str = "o1") -> tuple[int, list[int]]:
    with bot.repo.connect() as conn:
        parent = conn.execute("SELECT commission_vnd FROM cashback_entries WHERE conversion_id = ?", (cid,)).fetchone()[0]
        claws = [row[0] for row in conn.execute(
            "SELECT commission_vnd FROM cashback_entries WHERE conversion_id LIKE ? ORDER BY conversion_id",
            (cid + ":clawback:%",))]
    return parent, claws


def test_second_commission_cut_records_only_the_extra_drop(tmp_path):
    bot = _bot(tmp_path)
    bot.admin_notifier = MagicMock()
    _financially_ready(bot)
    bot.wallet.set_hold_days(0)
    sub = _link(bot)
    done = dict(status="COMPLETED", complete="2026-10-22T00:00:00Z", approved=True)
    _order(bot, sub, commission=100_000, **done)
    bot.refresh_wallet(datetime(2026, 10, 22, 1, tzinfo=timezone.utc))
    assert _entries(bot) == {"o1": "available"}
    paid_in = bot.wallet.balance(111).withdrawable_vnd

    _order(bot, sub, commission=80_000, **done)
    bot.refresh_wallet(datetime(2026, 10, 23, tzinfo=timezone.utc))
    _order(bot, sub, commission=60_000, **done)
    bot.refresh_wallet(datetime(2026, 10, 24, tzinfo=timezone.utc))

    parent, claws = _commission_now(bot)
    assert parent == 100_000 and claws == [-20_000, -20_000]
    assert parent + sum(claws) == 60_000, "dòng gốc + các dòng thu hồi phải bằng hoa hồng hiện hành"
    assert bot.wallet.balance(111).withdrawable_vnd == paid_in * 60 // 100  # tiền khách vẫn trừ đúng như trước


def test_order_dropped_by_a_replaced_statement_is_no_longer_settled(world):  # noqa: F811
    bot, engine = world
    batch = engine.create_batch("2026-10", "test")
    first = engine.import_document(batch, _payment(), "test")
    engine.import_document(batch, _bank(), "test")
    assert _conv(bot, "o1")["settlement_status"] == "SETTLED"

    only_nb = [{"order_ref": "SN-nb", "settled_vnd": 5_000}]
    engine.import_document(batch, _payment(items=only_nb, ref="PAY-2026-10-v2"), "test", replaces=first)

    assert _conv(bot, "o1")["settlement_status"] == "NOT_VERIFIED", "đơn không còn trong sao kê thì không được coi là đã đối soát"


# ── Đợt 4: tin báo ví cùng giao dịch với sổ ──────────────────────────────────────────────────────────
def _wallet_events(bot) -> list[str]:
    with bot.repo.connect() as conn:
        return [row[0] for row in conn.execute(
            "SELECT event_key FROM admin_notifications WHERE event_type = 'WALLET_ENTRY' ORDER BY id")]


def test_wallet_notice_is_queued_in_the_same_transaction_as_the_ledger(tmp_path, monkeypatch):
    bot = _bot(tmp_path)
    _financially_ready(bot)
    bot.wallet.set_enabled(True)
    bot.wallet.set_hold_days(0)
    sub = _link(bot)
    _order(bot, sub, status="COMPLETED", complete="2026-10-22T00:00:00Z", approved=True)
    moment = datetime(2026, 10, 22, 1, tzinfo=timezone.utc)

    # Tiến trình chết ngay sau khi sổ ghi xong, trước bước sau của lượt.
    def dies(*_args, **_kwargs):
        raise SystemExit("dừng giữa lượt")

    monkeypatch.setattr(bot, "_referral_sync", dies)
    with pytest.raises(SystemExit):
        bot.refresh_wallet(moment)
    assert _entries(bot) == {"o1": "available"}
    assert _wallet_events(bot) == ["wallet:o1:available"], "sổ đã đổi thì tin báo khách phải có trong hàng đợi"


def test_a_notice_that_cannot_be_queued_rolls_back_only_that_order(tmp_path, monkeypatch):
    bot = _two_orders(tmp_path)
    _financially_ready(bot)
    bot.wallet.set_enabled(True)
    original = bot.repo.enqueue_admin_event

    def picky(*, event_key, **kwargs):
        if event_key.startswith("wallet:o1:"):
            raise ValueError("hàng đợi từ chối")
        return original(event_key=event_key, **kwargs)

    monkeypatch.setattr(bot.repo, "enqueue_admin_event", picky)
    bot.refresh_wallet(NOW)
    assert "o1" not in _entries(bot), "đơn chưa báo được thì sổ chưa đổi — lượt sau làm lại cả hai"
    assert "o2" in _entries(bot)
    assert [cid for cid, _err in bot.wallet.refresh_failures] == ["o1"]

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

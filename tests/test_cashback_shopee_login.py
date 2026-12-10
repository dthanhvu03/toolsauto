"""Nhắc đăng nhập lại Shopee cho cầu nối shopee-mcp (phiên 7 ngày, chủ bot 10/12/2026)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from cashback_bot import ops_watch
from cashback_bot.admin_notify import AdminNotifier
from tests.test_cashback_order_notifications import _ready

ICT = timezone(timedelta(hours=7))
LOGGED = datetime(2026, 12, 10, 18, 17, tzinfo=ICT)


def _setup(tmp_path, logged=LOGGED):
    bot = _ready(tmp_path)
    path = tmp_path / "shopee_login.json"
    if logged is not None:
        path.write_text(json.dumps({"logged_in_at": logged.isoformat()}), encoding="utf-8")
    return bot.repo, AdminNotifier(bot.repo, MagicMock(), enabled=True, chat_id=1), path


def _sent(repo):
    with repo.connect() as conn:
        return [row[0] for row in conn.execute(
            "SELECT message_html FROM admin_notifications WHERE event_key LIKE 'shopee_login:%' ORDER BY id")]


def _at(day, hour):
    return datetime(2026, 12, day, hour, tzinfo=ICT)


def test_quiet_until_day_before_expiry_then_daily(tmp_path):
    repo, admin, path = _setup(tmp_path)
    for moment in (_at(11, 10), _at(15, 23)):
        ops_watch.check_shopee_login(repo, admin, moment, path)
    assert _sent(repo) == []
    ops_watch.check_shopee_login(repo, admin, _at(16, 8), path)  # trước 9 giờ: chưa nhắc
    assert _sent(repo) == []
    ops_watch.check_shopee_login(repo, admin, _at(16, 9), path)
    ops_watch.check_shopee_login(repo, admin, _at(16, 20), path)  # một tin mỗi ngày
    ops_watch.check_shopee_login(repo, admin, _at(17, 9), path)
    ops_watch.check_shopee_login(repo, admin, _at(19, 9), path)
    sent = _sent(repo)
    assert len(sent) == 3
    assert "hết hạn ngày mai" in sent[0] and "18:17 17/12" in sent[0] and "18:17 10/12" in sent[0]
    assert "hết hạn hôm nay" in sent[1] and "đã hết hạn 2 ngày" in sent[2]
    assert "mở login shopee" in sent[0]


def test_new_login_date_stops_reminders(tmp_path):
    repo, admin, path = _setup(tmp_path)
    path.write_text(json.dumps({"logged_in_at": _at(16, 21).isoformat()}), encoding="utf-8")
    ops_watch.check_shopee_login(repo, admin, _at(17, 9), path)
    assert _sent(repo) == []


def test_missing_or_broken_file_is_silent(tmp_path):
    repo, admin, path = _setup(tmp_path, logged=None)
    ops_watch.check_shopee_login(repo, admin, _at(30, 9), path)
    path.write_text("{", encoding="utf-8")
    ops_watch.check_shopee_login(repo, admin, _at(30, 9), path)
    assert _sent(repo) == []

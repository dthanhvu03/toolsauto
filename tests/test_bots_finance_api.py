"""API «Tiền hai bot» (PLAN-211 đợt 1): chỉ đọc, chạy trên DB tạm đã migrate. Không gọi mạng."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.features.bots_finance import data, router
from cashback_bot.db import TrackingRepository
from store_bot.db import StoreRepository


@pytest.fixture()
def client(tmp_path, monkeypatch):
    cash, store = tmp_path / "cashback.sqlite", tmp_path / "store.sqlite"
    TrackingRepository(str(cash)).migrate()
    StoreRepository(str(store)).migrate()
    conn = sqlite3.connect(cash)
    now = datetime(2026, 12, 10, 3, tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute("INSERT INTO telegram_users (telegram_user_id, username, created_at, last_seen_at) VALUES (7, 'khach', ?, ?)",
                 (now, now))
    conn.commit()
    conn.close()
    monkeypatch.setenv("CASHBACK_DB_PATH", str(cash))
    monkeypatch.setenv("STORE_DB_PATH", str(store))
    monkeypatch.setattr(data, "store_admins", lambda: ())
    app = FastAPI()
    app.include_router(router.router)
    return TestClient(app), cash, store


def test_every_endpoint_answers_on_empty_dbs(client):
    http, _cash, _store = client
    summary = http.get("/bots/api/summary?period=7d").json()
    assert summary["errors"] == [] and summary["cashbot"]["money"]["commission"] == 0
    assert summary["store"]["total"]["revenue"] == 0 and summary["period"] == "7d"
    assert http.get("/bots/api/summary?period=lạ").json()["period"] == "30d"
    txns = http.get("/bots/api/transactions?days=30").json()
    assert txns["rows"] == [] and txns["totals"] == {"in": 0, "out": 0}
    assert http.get("/bots/api/wallets").json()["total"] == 0
    assert http.get("/bots/api/wallets?only_money=false").json()["total"] == 1
    assert http.get("/bots/api/wallets/999").status_code == 404
    assert http.get("/bots/api/payouts").json() == {"rows": [], "groups": []}
    assert http.get("/bots/api/store").json()["products"] == []


def test_store_money_shows_in_transactions_and_db_stays_read_only(client):
    http, _cash, store = client
    conn = sqlite3.connect(store)
    conn.execute("INSERT INTO users (user_id, username, first_name, balance, created_at, last_seen_at) VALUES (5, 'u', 'Lan', 0, '2026-12-09T00:00:00+00:00', '2026-12-09T00:00:00+00:00')")
    conn.execute("INSERT INTO topups (user_id, code, amount, credited, status, created_at, resolved_at) "
                 "VALUES (5, 'NAP1', 50000, 50000, 'paid', '2026-12-09T01:00:00+00:00', '2026-12-09T01:01:00+00:00')")
    conn.execute("INSERT INTO capital (amount, note, created_by, created_at) VALUES (40000, 'nạp FatCat', 'admin', '2026-12-09T02:00:00+00:00')")
    conn.commit()
    conn.close()
    txns = http.get("/bots/api/transactions?days=3650&bot=store").json()
    assert [(r["dir"], r["kind"], r["amount"]) for r in txns["rows"]] == [("out", "capital", 40000), ("in", "topup", 50000)]
    assert txns["totals"] == {"in": 50000, "out": 40000}
    assert http.get("/bots/api/transactions?days=3650&direction=in").json()["total"] == 1
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        data.store(str(store)).add_expense(1000, "thử", "web")


def test_payout_account_is_masked(client):
    http, cash, _store = client
    conn = sqlite3.connect(cash)
    conn.execute("PRAGMA foreign_keys = OFF")
    for trigger in [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND tbl_name = 'cashback_payouts'")]:
        conn.execute(f"DROP TRIGGER {trigger}")  # DB tạm: bỏ khoá tài chính để chèn một yêu cầu mẫu
    conn.execute("INSERT INTO cashback_payouts (telegram_user_id, amount_vnd, status, bank_code, account_no, account_name, created_at) "
                 "VALUES (7, 20000, 'requested', 'VCB', '0123456789', 'NGUYEN VAN A', '2026-12-09T00:00:00Z')")
    conn.commit()
    conn.close()
    body = http.get("/bots/api/payouts").json()
    assert body["rows"][0]["bank"] == "VCB ••••6789" and "0123456789" not in str(body)
    assert body["groups"] == [{"status": "requested", "label": "Mới gửi", "count": 1, "amount": 20000, "open": True}]

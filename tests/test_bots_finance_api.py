"""API «Tiền hai bot» (PLAN-211): đọc và thao tác, chạy trên DB tạm đã migrate. Không gọi mạng."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from toolsauto.features.bots_finance import data, router
from cashback.admin.panel import SCHEMA_PATH as ADMIN_SCHEMA
from cashback.db import TrackingRepository
from store.db import StoreRepository


@pytest.fixture()
def client(tmp_path, monkeypatch):
    cash, store = tmp_path / "cashback.sqlite", tmp_path / "store.sqlite"
    TrackingRepository(str(cash)).migrate()
    StoreRepository(str(store)).migrate()
    conn = sqlite3.connect(cash)
    conn.executescript(ADMIN_SCHEMA.read_text(encoding="utf-8"))  # bảng nhật ký admin_change_audit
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


def test_store_wallets_show_who_holds_money(client, monkeypatch):
    http, _cash, store = client
    at = "2026-12-09T00:00:00+00:00"
    conn = sqlite3.connect(store)
    conn.executemany("INSERT INTO users (user_id, username, first_name, balance, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                     [(5, None, "Lan", 30000, at, at), (6, "nam", "Nam", 0, at, at), (9, "chu", "Chủ", 90000, at, at)])
    conn.executemany("INSERT INTO ledger (user_id, delta, balance_after, kind, ref, note, created_at) VALUES (5, ?, ?, ?, 'x', ?, ?)",
                     [(50000, 50000, "topup", "admin:9", at), (-25000, 25000, "order", "Muse", at),
                      (4000, 29000, "refund", "thiếu hàng", at), (1000, 30000, "adjust", "bù", at)])
    conn.commit()
    conn.close()
    monkeypatch.setattr(data, "store_admins", lambda: (9,))
    rows = {r["user_id"]: r for r in http.get("/bots/api/store/wallets").json()["rows"]}
    assert list(rows) == [9, 5, 6] and [r["admin"] for r in rows.values()] == [True, False, False]
    lan = rows[5]
    assert (lan["label"], lan["topup"], lan["spent"], lan["adjusted"]) == ("Lan", 50000, 21000, 1000)
    assert lan["last_move"] == lan["last_seen"] == at and rows[6]["last_move"] is None
    assert lan["topup"] - lan["spent"] + lan["adjusted"] == lan["balance"]
    moves = http.get("/bots/api/store/wallets/5").json()["moves"]
    assert [m["kind"] for m in moves] == ["adjust", "refund", "order", "topup"]
    assert moves[0]["at"] == at and moves[0]["after"] == 30000 and moves[-1]["note"] == ""
    assert http.get("/bots/api/store/wallets/404").status_code == 404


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


def _conversion(conn, cid, validation, review, link=1):
    conn.execute(
        "INSERT INTO shopee_conversions (conversion_id, sub_id, order_sn, matched_link_id, telegram_user_id, item_name, "
        "net_commission_vnd, first_commission_vnd, validation_status, review_status, raw_json, created_at, updated_at, "
        "purchase_time) VALUES (?, 's', ?, ?, 7, 'Quạt', 5000, 6000, ?, ?, '{}', '2026-12-09T00:00:00Z', "
        "'2026-12-09T00:00:00Z', '2026-12-09T00:00:00Z')",
        (cid, f"ORD{cid}", link, validation, review),
    )


def test_batch_review_marks_only_flagged_orders_and_writes_audit(client, monkeypatch):
    http, cash, _store = client
    monkeypatch.setattr(data, "cashbot_admin_id", lambda: 42)
    conn = sqlite3.connect(cash)
    conn.execute("PRAGMA foreign_keys = OFF")
    _conversion(conn, "a1", "NEEDS_REVIEW", "needs_review")
    _conversion(conn, "a2", "REJECTED", "needs_review")
    _conversion(conn, "f1", "FRAUD", "none")
    _conversion(conn, "p1", "PENDING", "none")
    _conversion(conn, "x1", "NEEDS_REVIEW", "needs_review", link=None)  # không qua bot: không hiện
    conn.commit()
    conn.close()
    body = http.get("/bots/api/commissions?list=alert").json()
    assert body["counts"]["alert"] == 3 and body["counts"]["pending"] == 1 and body["counts"]["total"] == 4
    assert {r["id"]: r["can_ack"] for r in body["rows"]} == {"a1": True, "a2": True, "f1": False}
    assert http.get("/bots/api/commissions?list=alert&q=ORDa2").json()["rows"][0]["user"] == "@khach"
    assert http.get("/bots/api/commissions/a1").json()["commission"] == 5000
    assert http.get("/bots/api/commissions/x1").status_code == 404

    done = http.post("/bots/api/commissions/review", json={"ids": ["a1", "a2", "f1", "a1"]}).json()
    assert done == {"done": ["a1", "a2"], "skipped": ["f1"]}
    assert http.post("/bots/api/commissions/review", json={"ids": []}).status_code == 422
    after = http.get("/bots/api/commissions?list=seen").json()
    assert [r["id"] for r in after["rows"]] == ["a1"] and after["counts"]["alert"] == 1  # còn f1: gian lận chờ Shopee
    conn = sqlite3.connect(cash)
    audit = conn.execute("SELECT admin_user_id, action, after_json FROM admin_change_audit ORDER BY id").fetchall()
    money = conn.execute("SELECT net_commission_vnd, validation_status FROM shopee_conversions WHERE conversion_id = 'a1'").fetchone()
    conn.close()
    assert [(a, b) for a, b, _ in audit] == [(42, "commission_review_ack")] * 2 and '"via": "web"' in audit[0][2]
    assert money == (5000, "NEEDS_REVIEW")  # chỉ đánh dấu đã xem, không đổi hoa hồng hay trạng thái duyệt

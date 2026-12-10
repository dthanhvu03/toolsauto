"""PLAN-211 đợt 2: lô rút tiền và lô tỷ lệ hoàn / hạng tạo trên web, chủ bot duyệt bằng một nút Telegram.

DB tạm, không gọi mạng."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.features.bots_finance import data, router
from cashback_bot import membership
from cashback_bot.admin.common import stored_rates
from cashback_bot.admin.handlers import web_batch
from cashback_bot.admin.handlers.reserve import active_reserve, active_share
from cashback_bot.settlement import PARTIALLY_MATCHED, SettlementEngine
from cashback_bot.wallet import BankAccount
from tests.test_cashback_bot import NOW
from tests import test_cashback_wallet as wallet_tests
from tests.test_cashback_wallet import ADMIN, USER, _callback, _customer_events


def _requested(tmp_path):
    bot = wallet_tests.TestPayout()._ready(tmp_path)  # không import lớp: pytest sẽ chạy lại test của nó
    bot.wallet.save_bank(USER, BankAccount("MB", "0123456789", "NGUYEN VAN A"), NOW)
    _callback(bot, USER, "u:w:out:ok")
    assert bot.wallet.payout(1)["status"] == "requested"
    return bot


def _buttons_of_last_event(bot) -> list[str]:
    with bot.repo.connect() as conn:
        row = conn.execute("SELECT reply_markup_json FROM admin_notifications WHERE event_type = ? ORDER BY id DESC",
                           (web_batch.EVENT_TYPE,)).fetchone()
    return [b["callback_data"] for r in json.loads(row[0])["inline_keyboard"] for b in r]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def test_pay_batch_needs_ref_and_verified_account(tmp_path):
    bot = _requested(tmp_path)
    with pytest.raises(web_batch.BatchError, match="mã giao dịch"):
        web_batch.create_request(bot.repo, "pay", [{"id": 1, "version": 1, "ref": "FT"}], ADMIN, _now())
    with pytest.raises(web_batch.BatchError, match="chưa xác nhận"):
        web_batch.create_request(bot.repo, "pay", [{"id": 1, "version": 1, "ref": "FT2612100001"}], ADMIN, _now())
    with pytest.raises(web_batch.BatchError, match="vừa đổi"):
        web_batch.create_request(bot.repo, "pay", [{"id": 1, "version": 9, "ref": "FT2612100001", "verify": True}],
                                 ADMIN, _now())
    assert bot.wallet.payout(1)["status"] == "requested"


def test_one_tap_records_paid_and_notifies_customer(tmp_path):
    bot = _requested(tmp_path)
    made = web_batch.create_request(
        bot.repo, "pay", [{"id": 1, "version": 1, "ref": "FT2612100001", "verify": True}], ADMIN, _now())
    assert made["items"] == 1 and made["total"] == 14_000
    with bot.repo.connect() as conn:
        text, chat = conn.execute("SELECT message_html, chat_id FROM admin_notifications WHERE event_type = ?",
                                  (web_batch.EVENT_TYPE,)).fetchone()
    assert chat == ADMIN and "14.000đ" in text and "FT2612100001" in text and "0123456789" not in text
    ok, no = _buttons_of_last_event(bot)
    assert bot.wallet.payout(1)["status"] == "requested", "chưa bấm thì chưa đổi gì"

    assert "chỉ dành cho quản trị" in _callback(bot, USER, ok).text  # khách không bấm được
    wrong = ok[:-8] + "00000000"
    assert "không còn tác dụng" in _callback(bot, ADMIN, wrong).text or "hiệu lực" in _callback(bot, ADMIN, wrong).text

    done = _callback(bot, ADMIN, ok)
    assert "xong 1/1" in done.text
    assert bot.wallet.payout(1)["status"] == "paid_confirmed"
    assert bot.wallet.balance(USER).paid_vnd == 14_000
    assert "Đã chuyển tiền hoàn" in _customer_events(bot)[-1]
    with bot.repo.connect() as conn:
        status, results = conn.execute("SELECT status, result_json FROM web_admin_requests WHERE id = 1").fetchone()
        actions = [r[0] for r in conn.execute("SELECT action FROM admin_change_audit ORDER BY id")]
    assert status == "done" and json.loads(results)[0]["ok"] is True
    assert "bank_verified" in actions and "web_batch_done" in actions

    assert "không còn tác dụng" in _callback(bot, ADMIN, ok).text
    assert "không còn tác dụng" in _callback(bot, ADMIN, no).text
    assert bot.wallet.balance(USER).paid_vnd == 14_000


def test_cancel_changes_nothing_and_reject_returns_money(tmp_path):
    bot = _requested(tmp_path)
    web_batch.create_request(bot.repo, "reject", [{"id": 1, "version": 1, "reason": "Sai tên chủ tài khoản"}],
                             ADMIN, _now())
    _ok, no = _buttons_of_last_event(bot)
    assert "đã huỷ" in _callback(bot, ADMIN, no).text
    assert bot.wallet.payout(1)["status"] == "requested"

    with pytest.raises(web_batch.BatchError, match="lý do"):
        web_batch.create_request(bot.repo, "reject", [{"id": 1, "version": 1, "reason": ""}], ADMIN, _now())
    web_batch.create_request(bot.repo, "reject", [{"id": 1, "version": 1, "reason": "Sai tên chủ tài khoản"}],
                             ADMIN, _now())
    ok, _no = _buttons_of_last_event(bot)
    _callback(bot, ADMIN, ok)
    assert bot.wallet.payout(1)["status"] == "rejected"
    assert bot.wallet.balance(USER).withdrawable_vnd == 14_000
    assert "Sai tên chủ tài khoản" in _customer_events(bot)[-1]


def test_stale_item_is_skipped_and_old_batch_expires(tmp_path):
    bot = _requested(tmp_path)
    web_batch.create_request(bot.repo, "pay", [{"id": 1, "version": 1, "ref": "FT2612100001", "verify": True}],
                             ADMIN, _now())
    ok, _no = _buttons_of_last_event(bot)
    bot.wallet.advance(1, "under_review", ADMIN, 1, NOW)  # đổi trên Telegram sau khi tạo lô
    reply = _callback(bot, ADMIN, ok)
    assert "xong 0/1" in reply.text and "bỏ qua" in reply.text
    assert bot.wallet.payout(1)["status"] == "under_review"

    web_batch.create_request(bot.repo, "pay", [{"id": 1, "version": 2, "ref": "FT2612100002", "verify": True}],
                             ADMIN, _now() - timedelta(hours=1))
    ok, _no = _buttons_of_last_event(bot)
    assert "Hết hạn" in _callback(bot, ADMIN, ok).text
    assert bot.wallet.payout(1)["status"] == "under_review"


def test_web_endpoints_show_transfer_and_create_batch(tmp_path, monkeypatch):
    bot = _requested(tmp_path)
    monkeypatch.setenv("CASHBACK_DB_PATH", bot.repo.path)
    monkeypatch.setattr(data, "cashbot_admin_id", lambda: ADMIN)
    app = FastAPI()
    app.include_router(router.router)
    http = TestClient(app)

    opened = http.get("/bots/api/payouts/open").json()
    row = opened["rows"][0]
    assert opened["locked"] == [] and row["amount"] == 14_000 and row["can_pay"] and not row["verified"]
    assert "0123456789" not in json.dumps(opened)
    assert http.get("/bots/api/payouts/1/transfer").json()["account_no"] == "0123456789"
    image = http.get("/bots/api/payouts/1/qr.png")
    assert image.status_code == 200 and image.content[:8] == b"\x89PNG\r\n\x1a\n"

    bad = http.post("/bots/api/batches", json={"kind": "pay", "items": [{"id": 1, "version": 1}]})
    assert bad.status_code == 422 and "mã giao dịch" in bad.json()["detail"]
    made = http.post("/bots/api/batches", json={
        "kind": "pay", "items": [{"id": 1, "version": 1, "ref": "FT2612100001", "verify": True}]}).json()
    status = http.get(f"/bots/api/batches/{made['id']}").json()
    assert status["status"] == "pending" and status["items"][0]["ref"] == "FT2612100001"
    assert [r["id"] for r in http.get("/bots/api/batches").json()["rows"]] == [made["id"]]
    assert bot.wallet.payout(1)["status"] == "requested", "web chỉ tạo lô, chưa ghi tiền"
    conn = sqlite3.connect(bot.repo.path)
    assert conn.execute("SELECT COUNT(*) FROM cashback_payouts WHERE status = 'paid_confirmed'").fetchone()[0] == 0
    conn.close()


# --- Nhóm 3: tỷ lệ hoàn / hạng -------------------------------------------------------------------------------------


def _policy_bot(tmp_path):
    bot = wallet_tests._bot(tmp_path, membership_enabled=True)
    bot.admin_panel._connect().close()  # bảng chính sách admin (DB thật đã có), như lần đầu admin mở /admin
    return bot, bot.settings.cashback_rate_percent * 100


def _rates(bot) -> dict:
    with bot.repo.connect() as conn:
        return stored_rates(conn)


def test_policy_batch_applies_share_tier_and_threshold_in_one_tap(tmp_path):
    bot, default = _policy_bot(tmp_path)
    before = _rates(bot)
    made = web_batch.create_request(bot.repo, "policy", [
        {"type": "share", "bps": 6500, "when": "now"},
        {"type": "tier", "tier": "GOLD", "bps": 6800},
        {"type": "tier", "tier": "SILVER", "bps": before["SILVER"]},  # không đổi: bỏ
        {"type": "threshold", "key": "gold_orders", "value": 8},
    ], ADMIN, _now(), default_share_bps=default)
    assert made["items"] == 3
    with bot.repo.connect() as conn:
        text = conn.execute("SELECT message_html FROM admin_notifications WHERE event_type = ?",
                            (web_batch.EVENT_TYPE,)).fetchone()[0]
    assert "→ 65%" in text and "Hạng Vàng 70% → 68%" in text and "→ 8 đơn" in text
    assert _rates(bot)["GOLD"] == before["GOLD"], "chưa bấm thì chưa đổi"

    ok, _no = _buttons_of_last_event(bot)
    reply = _callback(bot, ADMIN, ok)
    assert "xong 3/3" in reply.text
    with bot.repo.connect() as conn:
        share = conn.execute("SELECT share_bps FROM share_policies ORDER BY id DESC").fetchone()[0]
        actions = [r[0] for r in conn.execute("SELECT action FROM admin_change_audit ORDER BY id")]
        limits = membership.thresholds(conn)
    assert share == 6500 and _rates(bot)["GOLD"] == 6800 and limits["gold_orders"] == 8
    assert {"share_apply", "confirm", "membership_thresholds", "web_batch_done"} <= set(actions)
    assert "không còn tác dụng" in _callback(bot, ADMIN, ok).text


def test_policy_batch_rejects_bad_values(tmp_path):
    bot, default = _policy_bot(tmp_path)
    for changes, message in (
        ([{"type": "tier", "tier": "BRONZE", "bps": 6900}], "Đồng ≤ Bạc ≤ Vàng"),
        ([{"type": "share", "bps": 6550}], "số nguyên"),
        ([{"type": "share", "bps": 7100}], "từ 0 đến 70"),
        ([{"type": "threshold", "key": "silver_orders", "value": 50}], "Vàng phải không thấp hơn Bạc"),
        ([{"type": "tier", "tier": "GOLD", "bps": _rates(bot)["GOLD"]}], "Chưa có gì thay đổi"),
    ):
        with pytest.raises(web_batch.BatchError, match=message):
            web_batch.create_request(bot.repo, "policy", changes, ADMIN, _now(), default_share_bps=default)


def test_share_from_tomorrow_does_not_change_today(tmp_path):
    bot, default = _policy_bot(tmp_path)
    web_batch.create_request(bot.repo, "policy", [{"type": "share", "bps": 6000, "when": "tomorrow"}], ADMIN, _now(),
                             default_share_bps=default)
    ok, _no = _buttons_of_last_event(bot)
    assert "xong 1/1" in _callback(bot, ADMIN, ok).text
    with bot.repo.connect() as conn:
        effective = conn.execute("SELECT effective_at FROM share_policies").fetchone()[0]
        current = active_share(conn, _now(), default).share_bps
    assert effective > _now().strftime("%Y-%m-%dT%H:%M:%SZ") and current == default


def test_policy_endpoints_preview_and_create(tmp_path, monkeypatch):
    bot, _default = _policy_bot(tmp_path)
    monkeypatch.setenv("CASHBACK_DB_PATH", bot.repo.path)
    monkeypatch.setattr(data, "cashbot_admin_id", lambda: ADMIN)
    monkeypatch.setattr(data, "load_cashbot_settings", lambda **_kw: bot.settings)
    app = FastAPI()
    app.include_router(router.router)
    http = TestClient(app)
    current = http.get("/bots/api/policy").json()
    assert {t["key"] for t in current["thresholds"]} == set(membership.FIELDS)
    preview = http.post("/bots/api/policy/preview", json={"share_bps": 6000, "tiers": {"GOLD": 7000}}).json()
    gold = next(r for r in preview["rows"] if r["code"] == "GOLD")
    assert gold["after_bps"] == 6000 and gold["capped"] and gold["sample_after"] < gold["sample_before"]
    bad = http.post("/bots/api/policy/batch", json={"changes": [{"type": "tier", "tier": "BRONZE", "bps": 6900}]})
    assert bad.status_code == 422 and "Đồng ≤ Bạc ≤ Vàng" in bad.json()["detail"]
    made = http.post("/bots/api/policy/batch", json={"changes": [{"type": "tier", "tier": "GOLD", "bps": 6900}]}).json()
    assert http.get(f"/bots/api/batches/{made['id']}").json()["items"][0]["label"] == "Hạng Vàng 70% → 69%"
    assert _rates(bot)["GOLD"] == 7000


def test_reserve_batch_applies_and_scheduled_one_can_be_cancelled(tmp_path):
    bot, default = _policy_bot(tmp_path)
    fee0, tax0 = bot.settings.estimate_fee_bps, bot.settings.estimate_tax_reserve_bps
    defaults = {"default_share_bps": default, "fee_default_bps": fee0, "tax_default_bps": tax0}
    with pytest.raises(web_batch.BatchError, match="từ 0 đến 50"):
        web_batch.create_request(bot.repo, "policy", [{"type": "reserve", "account_kind": "PERSONAL", "fee_bps": 6000,
                                                        "tax_bps": 1000}], ADMIN, _now(), **defaults)
    with pytest.raises(web_batch.BatchError, match="loại tài khoản"):
        web_batch.create_request(bot.repo, "policy", [{"type": "reserve", "fee_bps": 100, "tax_bps": 1000}], ADMIN,
                                 _now(), **defaults)

    web_batch.create_request(bot.repo, "policy", [{"type": "reserve", "account_kind": "PERSONAL", "fee_bps": 150,
                                                    "tax_bps": 800, "when": "now"}], ADMIN, _now(), **defaults)
    ok, _no = _buttons_of_last_event(bot)
    assert "xong 1/1" in _callback(bot, ADMIN, ok).text
    with bot.repo.connect() as conn:
        active = active_reserve(conn, _now(), fee0, tax0)
    assert (active.fee_bps, active.tax_reserve_bps, active.account_kind) == (150, 800, "PERSONAL")

    web_batch.create_request(bot.repo, "policy", [{"type": "reserve", "account_kind": "PERSONAL", "fee_bps": 200,
                                                    "tax_bps": 800, "when": "tomorrow"}], ADMIN, _now(), **defaults)
    ok, _no = _buttons_of_last_event(bot)
    _callback(bot, ADMIN, ok)
    with bot.repo.connect() as conn:
        scheduled = conn.execute("SELECT id FROM reserve_policies ORDER BY id DESC").fetchone()[0]
    with pytest.raises(web_batch.BatchError, match="đã tới giờ hiệu lực"):
        web_batch.create_request(bot.repo, "policy", [{"type": "cancel", "policy_kind": "reserve",
                                                        "policy_id": scheduled - 1}], ADMIN, _now(), **defaults)
    made = web_batch.create_request(bot.repo, "policy", [{"type": "cancel", "policy_kind": "reserve",
                                                           "policy_id": scheduled}], ADMIN, _now(), **defaults)
    assert made["items"] == 1
    ok, _no = _buttons_of_last_event(bot)
    assert "đã huỷ lịch" in _callback(bot, ADMIN, ok).text
    with bot.repo.connect() as conn:
        actions = [r[0] for r in conn.execute("SELECT action FROM admin_change_audit ORDER BY id")]
    assert "reserve_apply" in actions and "reserve_cancel" in actions


# --- Nhóm 4: kỳ thanh toán Shopee ----------------------------------------------------------------------------------

PAYMENT_REF = "17315920094261029"


def _settlement_bot(tmp_path):
    bot = wallet_tests._bot(tmp_path)
    engine = SettlementEngine(bot.repo)
    batch = engine.create_batch("2026-10", "cli:test", PAYMENT_REF)
    report = {"format": "cashback_settlement_v1", "kind": "shopee_payment_report", "period": "2026-10",
              "document_ref": PAYMENT_REF, "shopee_payment_ref": PAYMENT_REF,
              "totals": {"reported_commission_vnd": 20_000, "adjustments_vnd": 0, "fee_vnd": 200, "fee_vat_vnd": 0,
                         "fee_includes_vat": True, "tax_withheld_vnd": 1_900, "payout_vnd": 17_900}, "items": []}
    engine.import_document(batch, json.dumps(report).encode(), "cli:test")
    with bot.repo.connect() as conn:
        conn.execute("INSERT INTO settlement_adjustments (conversion_id, original_batch_id, old_vnd, new_vnd, delta_vnd, "
                     "source, source_ref, detected_at) VALUES ('c-adj', ?, 5000, 3000, -2000, 'conversion_change', 'x1', "
                     "'2026-10-30T00:00:00Z')", (batch,))
    return bot, batch


def test_settlement_batch_confirms_bank_and_closes_adjustment(tmp_path):
    bot, batch = _settlement_bot(tmp_path)
    with pytest.raises(web_batch.BatchError, match="số dự kiến đã đổi"):
        web_batch.create_request(bot.repo, "settlement", [{"type": "bank", "batch_id": batch, "amount": 17_000}],
                                 ADMIN, _now())
    made = web_batch.create_request(bot.repo, "settlement", [
        {"type": "bank", "batch_id": batch, "amount": 17_900}, {"type": "adjust", "adjustment_id": 1}], ADMIN, _now())
    assert made["items"] == 2
    with bot.repo.connect() as conn:
        text = conn.execute("SELECT message_html FROM admin_notifications WHERE event_type = ?",
                            (web_batch.EVENT_TYPE,)).fetchone()[0]
        assert conn.execute("SELECT bank_evidence_id FROM settlement_batches").fetchone()[0] is None
    assert "17.900đ" in text and "sao kê" in text
    ok, _no = _buttons_of_last_event(bot)
    assert "chỉ dành cho quản trị" in _callback(bot, USER, ok).text
    reply = _callback(bot, ADMIN, ok).text
    assert "xong 2/2" in reply and "Khớp một phần" in reply  # kỳ thử không có đơn: phần tiền chưa gắn đơn
    with bot.repo.connect() as conn:
        row = conn.execute("SELECT status, bank_received_vnd FROM settlement_batches").fetchone()
        adjustment = conn.execute("SELECT status, resolved_by FROM settlement_adjustments").fetchone()
    assert tuple(row) == (PARTIALLY_MATCHED, 17_900)
    assert adjustment[0] == "RESOLVED" and adjustment[1] == f"admin:{ADMIN}"
    with pytest.raises(web_batch.BatchError, match="đã xác nhận tiền về"):
        web_batch.create_request(bot.repo, "settlement", [{"type": "bank", "batch_id": batch, "amount": 17_900}],
                                 ADMIN, _now())
    with pytest.raises(web_batch.BatchError, match="đã được xử lý"):
        web_batch.create_request(bot.repo, "settlement", [{"type": "adjust", "adjustment_id": 1}], ADMIN, _now())


def test_settlement_endpoints_read_reconcile_and_create_batch(tmp_path, monkeypatch):
    bot, batch = _settlement_bot(tmp_path)
    monkeypatch.setenv("CASHBACK_DB_PATH", bot.repo.path)
    monkeypatch.setattr(data, "cashbot_admin_id", lambda: ADMIN)
    app = FastAPI()
    app.include_router(router.router)
    http = TestClient(app)

    over = http.get("/bots/api/settlement").json()
    [period] = over["periods"]
    assert period["batch_id"] == batch and period["confirm_amount"] == 17_900
    assert [a["delta"] for a in over["adjustments"]] == [-2000]
    found = http.get(f"/bots/api/settlement/{batch}").json()
    assert found["rows"][5] == ["Shopee báo chuyển", 17_900] and found["evidence"][0]["viewed"] is False
    assert http.get("/bots/api/settlement/999").status_code == 404

    assert http.post(f"/bots/api/settlement/{batch}/reconcile").json()["status"] == "EVIDENCE_PENDING"
    evidence = found["evidence"][0]["id"]
    assert http.post(f"/bots/api/settlement/evidence/{evidence}/seen").json() == {"ok": True}
    assert http.post(f"/bots/api/settlement/evidence/{evidence}/seen").status_code == 404
    history = http.get("/bots/api/settlement").json()["history"]
    assert history[0]["action"] == "admin đã xem chứng từ" and history[1]["actor"] == "admin (web)"

    made = http.post("/bots/api/settlement/batch", json={"changes": [
        {"type": "bank", "batch_id": batch, "amount": 17_900}]}).json()
    assert http.get(f"/bots/api/batches/{made['id']}").json()["kind"] == "settlement"
    with bot.repo.connect() as conn:
        assert conn.execute("SELECT bank_evidence_id FROM settlement_batches").fetchone()[0] is None, "web chỉ tạo lô"

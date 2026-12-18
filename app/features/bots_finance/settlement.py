"""Kỳ thanh toán Shopee trên web (PLAN-211 đợt 2, nhóm 4). Cùng số và cùng nhãn với màn Telegram
/admin → 💰 Tiền & ví → 💳 Kỳ thanh toán (`cashback_bot.admin.handlers.settlement`).

- Đọc: kỳ (`money_flow.snapshot`), đối chiếu (`SettlementEngine.evaluate`, không ghi), đơn thuộc kỳ, chứng từ,
  điều chỉnh đang mở, lịch sử `settlement_audit`.
- Làm thẳng trên web (Telegram cũng một chạm, không hỏi lại): «Đối soát lại» (tính lại từ chứng từ đã có) và
  «Đã xem chứng từ» (không phải xác minh).
- «Đã nhận đúng …» và «Đóng điều chỉnh» đổi tiền trong ví khách: đi qua lô Telegram (`web_batch`, kind settlement).
"""

from __future__ import annotations

import json
import sqlite3

from cashback_bot import money_flow, shopee_payout
from cashback_bot.admin.handlers.settlement import DISCREPANCY_LABELS, ITEM_LABELS, KIND_LABELS, STATUS_LABELS, VERIFY_LABELS
from cashback_bot.db import TrackingRepository
from cashback_bot.settlement import REVERSED, SettlementEngine, is_tiktok_ref

AUDIT_LABELS = {
    "batch_create": "tạo kỳ", "evidence_import": "nhập chứng từ", "evidence_viewed": "admin đã xem chứng từ",
    "reconcile": "đối soát", "batch_reverse": "đảo kỳ", "adjustment_open": "ghi điều chỉnh",
    "adjustment_resolve": "đóng điều chỉnh", "evidence_revive": "dùng lại chứng từ",
    "evidence_rename_rejected": "loại chứng từ đổi tên", "evidence_rename_superseded": "thay chứng từ đổi tên",
}


def _label(table: dict, code: str | None) -> str:
    text = table.get(code or "", code or "")
    head, _, rest = text.partition(" ")
    return rest if rest and not head.isalnum() else text


def _actor(actor: str) -> str:
    who = {"admin": "admin", "system": "tự động"}.get(actor.split(":", 1)[0], actor.split(":", 1)[0])
    return who + (" (web)" if actor.endswith(":web") else "")


def _period(p: money_flow.Period) -> dict:
    return {"batch_id": p.batch_id, "period": p.period, "status": p.status, "status_label": _label(STATUS_LABELS, p.status),
            "matched": p.matched, "payment_ref": p.payment_ref, "commission": p.commission_vnd, "fee": p.fee_vnd,
            "tax": p.tax_vnd, "payout": p.payout_vnd, "received": p.received_vnd, "bot_commission": p.bot_commission_vnd,
            "own_commission": p.own_commission_vnd, "customer": p.customer_vnd, "owner": p.owner_vnd}


def overview(conn: sqlite3.Connection) -> dict:
    snap = money_flow.snapshot(conn)
    batches = {r["id"]: r for r in conn.execute("SELECT * FROM settlement_batches")}
    periods = []
    for p in reversed(snap.periods):
        row = _period(p)
        batch = batches.get(p.batch_id)
        amount = shopee_payout.expected_payout(batch) if batch is not None else None
        row["confirm_amount"] = (amount if batch is not None and amount is not None and amount > 0
                                 and batch["bank_evidence_id"] is None and batch["status"] != REVERSED else None)
        periods.append(row)
    adjustments = [
        {"id": r["id"], "order": r["order_sn"] or r["conversion_id"], "old": r["old_vnd"], "new": r["new_vnd"],
         "delta": r["delta_vnd"], "detected_at": r["detected_at"]}
        for r in conn.execute(
            "SELECT a.*, c.order_sn FROM settlement_adjustments a LEFT JOIN shopee_conversions c "
            "ON c.conversion_id = a.conversion_id WHERE a.status = 'OPEN' ORDER BY a.id DESC")]
    history = []
    for r in conn.execute("SELECT * FROM settlement_audit ORDER BY id DESC LIMIT 30"):
        detail = json.loads(r["detail_json"] or "{}")
        extra = f" → {_label(STATUS_LABELS, detail.get('status'))}" if r["action"] == "reconcile" and detail.get("status") else ""
        history.append({"at": r["created_at"], "action": AUDIT_LABELS.get(r["action"], r["action"]) + extra,
                        "batch_id": r["batch_id"], "actor": _actor(r["actor"])})
    return {"periods": periods, "adjustments": adjustments, "history": history}


def detail(conn: sqlite3.Connection, repo: TrackingRepository, batch_id: int) -> dict | None:
    engine = SettlementEngine(repo)
    batch = conn.execute("SELECT * FROM settlement_batches WHERE id = ?", (batch_id,)).fetchone()
    if batch is None:
        return None
    source = "TikTok" if is_tiktok_ref(batch["shopee_payment_ref"]) else "Shopee"  # PLAN-225

    def named(text: str) -> str:
        return text.replace("Shopee", source)

    result = engine.evaluate(batch_id)
    period = next((p for p in money_flow.snapshot(conn).periods if p.batch_id == batch_id), None)
    items = [
        {"order": r["order_ref"], "kind": named(KIND_LABELS.get(r["kind"], r["kind"])), "is_bot": bool(r["is_bot"]),
         "user_id": r["telegram_user_id"], "approved": r["approved_vnd"], "settled": r["settled_vnd"],
         "adjustment": r["adjustment_vnd"], "match": r["match_status"], "match_label": named(ITEM_LABELS.get(r["match_status"], r["match_status"]))}
        for r in conn.execute(
            "SELECT i.*, e.kind FROM settlement_items i JOIN settlement_evidence e ON e.id = i.evidence_id "
            "WHERE i.batch_id = ? AND e.verification != 'SUPERSEDED' ORDER BY i.is_bot DESC, i.id", (batch_id,))]
    evidence = [
        {"id": r["id"], "kind": named(KIND_LABELS.get(r["kind"], r["kind"])), "ref": r["document_ref"], "source": r["source"],
         "verification": VERIFY_LABELS.get(r["verification"], r["verification"]), "recorded_at": r["recorded_at"],
         "viewed": r["viewed_by"] is not None, "viewed_at": r["viewed_at"]}
        for r in conn.execute("SELECT * FROM settlement_evidence WHERE batch_id = ? ORDER BY id", (batch_id,))]
    return {
        "batch_id": batch_id, "period": batch["period"], "status": batch["status"],
        "status_label": _label(STATUS_LABELS, batch["status"]), "payment_ref": batch["shopee_payment_ref"],
        "reversed": batch["status"] == REVERSED, "source": source,
        "fee_includes_vat": batch["fee_includes_vat"],
        "rows": [
            [f"Hoa hồng {source} báo", batch["reported_commission_vnd"]], ["Điều chỉnh", batch["adjustments_vnd"]],
            ["Phí dịch vụ", batch["fee_vnd"]], ["VAT trên phí", batch["fee_vat_vnd"]],
            [f"Thuế {source} giữ", batch["tax_withheld_vnd"]], [f"{source} báo chuyển", batch["shopee_payout_vnd"]],
            ["Tính lại HH − phí − thuế", result.expected_payout_vnd], ["Về tài khoản", batch["bank_received_vnd"]],
        ],
        "split": [["Đơn qua bot (khớp)", result.bot_vnd], ["Đơn ngoài bot", result.non_bot_vnd],
                  ["Không rõ đơn", result.unknown_vnd], ["Cần kiểm tra", result.review_vnd],
                  ["Chưa phân bổ", result.unallocated_vnd]],
        "customer": None if period is None else period.customer_vnd,
        "owner": None if period is None else period.owner_vnd,
        "discrepancies": [{"label": named(DISCREPANCY_LABELS.get(d.code, d.code)), "amount": d.amount_vnd, "detail": d.detail}
                          for d in result.discrepancies],
        "items": items, "evidence": evidence,
    }


def reconcile(repo: TrackingRepository, batch_id: int, admin_id: int) -> dict:
    engine = SettlementEngine(repo)
    if engine.batch(batch_id) is None:
        raise LookupError(batch_id)
    result = engine.reconcile(batch_id, f"admin:{admin_id}:web")
    return {"status": result.status, "status_label": _label(STATUS_LABELS, result.status)}


def mark_viewed(repo: TrackingRepository, evidence_id: int, admin_id: int) -> bool:
    return SettlementEngine(repo).mark_viewed(evidence_id, admin_id)

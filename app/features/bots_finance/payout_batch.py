"""Rút tiền theo lô trên web (PLAN-211 đợt 2, nhóm 2).

- Đọc: yêu cầu rút đang mở, kèm đúng các điều kiện màn 👛 Ví khách hiện (`payout_readiness`, khoá tài chính của ví).
- Chuyển khoản: số tài khoản đầy đủ và ảnh VietQR chỉ trả cho yêu cầu còn mở khi khoá tài chính đã mở (như Telegram
  `_payout_detail.show_account`). QR vẽ trên máy (`cashback_bot.vietqr`), không gửi thông tin khách ra ngoài.
- Ghi: chỉ tạo lô chờ duyệt (`cashback_bot.admin.handlers.web_batch.create_request`). Tiền chỉ được ghi khi chủ bot
  bấm «✅ Duyệt cả lô» trên Telegram; bot chạy từng món bằng hàm của màn Ví khách.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from cashback_bot import payout_readiness, payouts
from cashback_bot.admin.handlers import web_batch
from cashback_bot.db import TrackingRepository
from cashback_bot.vietqr import VietQRError, build_payload, qr_png
from cashback_bot.wallet import BANKS, Wallet

from app.features.bots_finance.data import PAYOUT_LABELS, mask


def locked_reasons(repo: TrackingRepository) -> list[str]:
    return list(Wallet(repo).settings().locked_reasons)


def _who(conn: sqlite3.Connection, user_id: int) -> str:
    row = conn.execute("SELECT username FROM telegram_users WHERE telegram_user_id = ?", (user_id,)).fetchone()
    return f"@{row['username']}" if row is not None and row["username"] else f"#{user_id}"


def open_payouts(conn: sqlite3.Connection, locked: list[str], now: datetime) -> list[dict]:
    marks = ",".join("?" for _ in payouts.OPEN)
    rows = conn.execute(f"SELECT * FROM cashback_payouts WHERE status IN ({marks}) ORDER BY id", payouts.OPEN).fetchall()
    found = []
    for row in rows:
        user_id = int(row["telegram_user_id"])
        conditions = (
            [payout_readiness.Condition("system", "Khoá tài chính đã mở", not locked, "system")]
            + payout_readiness.user_conditions(conn, user_id)
            + payout_readiness.payout_conditions(conn, row, now)
        )
        verified = payouts.bank_status(conn, user_id, row["account_sha"]) == "VERIFIED"
        money_left = row["status"] in payouts.MONEY_LEFT or payouts.ever_reached(conn, int(row["id"]), payouts.MONEY_LEFT)
        blocking = [c.label for c in conditions if not c.ok and c.code != "bank_verified"]
        found.append({
            "id": row["id"], "version": int(row["version"] or 1), "user_id": user_id, "name": _who(conn, user_id),
            "amount": int(row["amount_vnd"]), "status": row["status"],
            "status_label": PAYOUT_LABELS.get(row["status"], row["status"]), "created_at": row["created_at"],
            "bank": f"{BANKS.get(row['bank_code'], ('', row['bank_code']))[1] or row['bank_code']} {mask(row['account_no'])}",
            "account_name": row["account_name"], "transfer_note": row["transfer_note"],
            "conditions": [{"code": c.code, "label": c.label, "ok": c.ok} for c in conditions],
            "verified": verified, "blocking": blocking,
            # Đã từng sang «đang chuyển» thì vẫn ghi đã trả được (như Telegram), chỉ không từ chối được nữa.
            "can_pay": not blocking or money_left, "can_reject": not money_left,
        })
    return found


def transfer(conn: sqlite3.Connection, payout_id: int, locked: list[str]) -> dict | None:
    row = conn.execute("SELECT * FROM cashback_payouts WHERE id = ?", (payout_id,)).fetchone()
    if row is None or row["status"] not in payouts.OPEN or locked:
        return None
    bank = BANKS.get(row["bank_code"])
    return {"id": row["id"], "bank_code": row["bank_code"], "bank_name": bank[1] if bank else row["bank_code"],
            "account_no": row["account_no"], "account_name": row["account_name"], "amount": int(row["amount_vnd"]),
            "note": row["transfer_note"], "qr": bank is not None}


def qr_image(conn: sqlite3.Connection, payout_id: int, locked: list[str]) -> bytes | None:
    found = transfer(conn, payout_id, locked)
    bank = BANKS.get(found["bank_code"]) if found else None
    if found is None or bank is None:
        return None
    try:
        payload = build_payload(bank[0], found["account_no"], found["amount"], found["note"] or "")
    except VietQRError:
        return None
    return qr_png(payload)


__all__ = ["locked_reasons", "open_payouts", "qr_image", "transfer", "web_batch"]

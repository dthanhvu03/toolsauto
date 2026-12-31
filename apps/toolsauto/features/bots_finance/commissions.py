"""Duyệt hoa hồng Cashbot trên web (PLAN-211 đợt 2, nhóm 1).

Cùng dữ liệu và cùng thao tác với màn Telegram /admin → 🧾 Đơn & hoa hồng → 🧾 Duyệt hoa hồng
(`cashback.admin.handlers.validation`): cùng bộ lọc `LISTS`, cùng hàm `mark_conversion_reviewed`, cùng nhật ký
`admin_change_audit` (hiện ở 📊 Lịch sử cấu hình của bot). Khác Telegram một điểm: chọn nhiều đơn, bấm một lần.

«Đã kiểm tra» chỉ ghi là admin đã xem cảnh báo. Không đổi hoa hồng, trạng thái duyệt, ví hay quyền rút, nên không
cần tin xác nhận Telegram (chủ bot chốt 10/12: việc không đụng tiền làm thẳng trên web).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime

from cashback import platforms
from cashback.admin.handlers.reserve import stamp
from cashback.admin.handlers.validation import LISTS, NOT_SETTLED, REASON_LABELS, STATUS_LABELS
from cashback.commission_validation import FRAUD, NEEDS_REVIEW
from cashback.db import TrackingRepository
from cashback.messages import buyer_name

BOT = "c.matched_link_id IS NOT NULL"
ORDER = ("alert", "pending", "seen", "changed", "approved", "rejected")
LIST_LABELS = {
    "alert": "Gian lận / cần kiểm tra",
    "pending": "Chờ xác minh",
    "seen": "Đã xem, chờ Shopee",
    "changed": "Hoa hồng thay đổi",
    "approved": "Shopee đã trả",
    "rejected": "Bị từ chối",
}
FIELD_LABELS = {
    "net_commission_vnd": "Hoa hồng",
    "order_status": "Trạng thái đơn",
    "validation_status": "Duyệt",
    "fraud_flag": "Cờ gian lận",
    "attribution": "Sub ID trỏ link khác",
}
MAX_ACK = 200


def _status_text(code: str | None) -> str:
    label = STATUS_LABELS.get(code or "", code or "Chưa xác định")
    return label.split(" ", 1)[1] if " " in label else label


def _where(key: str) -> str:
    # Câu lọc của bot viết theo tên cột trần (conversion_id trùng với cashback_entries): lọc trên riêng bảng đơn.
    return f"c.conversion_id IN (SELECT conversion_id FROM shopee_conversions WHERE {LISTS[key][1]})"


def _only(platform: platforms.Platform | None) -> str:
    return "1 = 1" if platform is None else platform.entries("c.conversion_id")


def counts(conn: sqlite3.Connection, platform: platforms.Platform | None = None) -> dict[str, int]:
    bot = f"{BOT} AND {_only(platform)}"
    found = {"total": int(conn.execute(f"SELECT COUNT(*) FROM shopee_conversions c WHERE {bot}").fetchone()[0])}
    for key in ORDER:
        found[key] = int(conn.execute(
            f"SELECT COUNT(*) FROM shopee_conversions c WHERE {bot} AND {_where(key)}").fetchone()[0])
    return found


def _row(row: sqlite3.Row) -> dict:
    commission = row["commission_vnd"]
    cashback = row["cashback_vnd"]
    owner = None
    if commission is not None and cashback is not None:
        owner = int(commission) - int(cashback) - int(row["fee_vnd"] or 0) - int(row["tax_vnd"] or 0)
    settled = row["settlement_status"] == "SETTLED"
    platform = platforms.of_conversion(row["conversion_id"])
    needs_ack = row["review_status"] == "needs_review" or (
        row["validation_status"] in (FRAUD, NEEDS_REVIEW) and (row["review_status"] or "") != "reviewed")
    return {
        "id": row["conversion_id"],
        "order": row["order_sn"],
        "item": buyer_name(row["item_name"] or row["order_sn"] or "-"),
        "platform": platform.code,
        "user_id": row["telegram_user_id"],
        "user": f"@{row['username']}" if row["username"] else (f"#{row['telegram_user_id']}" if row["telegram_user_id"] else "-"),
        "purchased_at": row["purchase_time"] or row["created_at"],
        "gmv": row["gmv_vnd"],
        "first_commission": row["first_commission_vnd"],
        "commission": row["net_commission_vnd"],
        "cashback": cashback,
        "owner": owner,
        "entry_status": row["entry_status"],
        "validation": row["validation_status"],
        "validation_label": platform.named("Shopee đã trả" if settled else _status_text(row["validation_status"])),
        "reason": platform.named(REASON_LABELS.get(row["validation_reason"] or "", row["validation_reason"] or "")),
        "settled": settled,
        "fraud": row["validation_status"] == FRAUD,
        "review": row["review_status"] or "",
        "reviewed_at": row["reviewed_at"],
        "can_ack": row["review_status"] == "needs_review",
        "needs_ack": needs_ack,
    }


SELECT = f"""
    SELECT c.*, u.username, e.commission_vnd, e.cashback_vnd, e.fee_vnd, e.tax_vnd, e.status AS entry_status
    FROM shopee_conversions c
    LEFT JOIN telegram_users u ON u.telegram_user_id = c.telegram_user_id
    LEFT JOIN cashback_entries e ON e.conversion_id = c.conversion_id
    WHERE {BOT}
"""


def listing(conn: sqlite3.Connection, key: str, q: str = "", limit: int = 200,
            platform: platforms.Platform | None = None) -> list[dict]:
    args: list = []
    where = f" AND ({_where(key)}) AND {_only(platform)}"
    words = q.strip().lstrip("@#")
    if words:
        where += " AND (c.order_sn LIKE ? OR c.item_name LIKE ? OR u.username LIKE ? OR CAST(c.telegram_user_id AS TEXT) = ?)"
        args += [f"%{words}%", f"%{words}%", f"%{words}%", words]
    rows = conn.execute(
        f"{SELECT}{where} ORDER BY COALESCE(c.purchase_time, c.created_at) DESC LIMIT ?", (*args, limit)).fetchall()
    return [_row(r) for r in rows]


def detail(conn: sqlite3.Connection, conversion_id: str) -> dict | None:
    row = conn.execute(f"{SELECT} AND c.conversion_id = ?", (conversion_id,)).fetchone()
    if row is None:
        return None
    found = _row(row)
    found["sub_id"] = row["sub_id"]
    found["order_status"] = row["order_status"]
    found["synced_at"] = row["updated_at"]
    found["fee"] = row["fee_vnd"]
    found["tax"] = row["tax_vnd"]
    changes = conn.execute(
        "SELECT field, old_value, new_value, significant, detected_at FROM shopee_conversion_changes "
        "WHERE conversion_id = ? ORDER BY id DESC LIMIT 20", (conversion_id,)).fetchall()
    found["changes"] = [
        {"field": FIELD_LABELS.get(c["field"], c["field"]), "old": c["old_value"], "new": c["new_value"],
         "significant": bool(c["significant"]), "at": c["detected_at"]} for c in changes]
    return found


def acknowledge(db_path: str, admin_id: int, ids: list[str], now: datetime) -> dict:
    """Đánh dấu «đã kiểm tra cảnh báo» cho nhiều đơn: mỗi đơn qua đúng hàm bot dùng, mỗi đơn một dòng nhật ký."""
    repo = TrackingRepository(db_path)
    when = stamp(now)
    done, skipped = [], []
    for conversion_id in dict.fromkeys(ids[:MAX_ACK]):
        if repo.mark_conversion_reviewed(conversion_id, admin_id, when):
            done.append(conversion_id)
        else:
            skipped.append(conversion_id)
    if done:
        with repo.connect() as conn:
            conn.executemany(
                "INSERT INTO admin_change_audit (admin_user_id, action, draft_id, before_json, after_json, result, "
                "created_at) VALUES (?, 'commission_review_ack', NULL, ?, ?, 'applied', ?)",
                [(admin_id, json.dumps({"conversion": cid, "review": "needs_review"}, ensure_ascii=False),
                  json.dumps({"conversion": cid, "review": "reviewed", "via": "web"}, ensure_ascii=False), when)
                 for cid in done],
            )
    return {"done": done, "skipped": skipped}


__all__ = ["LIST_LABELS", "NOT_SETTLED", "ORDER", "acknowledge", "counts", "detail", "listing"]

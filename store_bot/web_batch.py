"""Lô thao tác tiền AI Store từ dashboard web (PLAN-211 đợt 2, nhóm 5).

Web ghi một lô vào `web_admin_requests` (store.sqlite). Luồng nền của bot gửi **một** tin cho admin với
«✅ Duyệt cả lô / ✖️ Huỷ» (`a:wr:ok|no:<id>:<nonce>`). Bấm Duyệt thì bot chạy từng món bằng đúng hàm admin Telegram:

- `topup`: xác nhận tay mã nạp đang chờ → `confirm_topup` + `on_topup_credited` (nhắn khách, tự mua món định mua,
  sửa tin «Yêu cầu nạp»), như nút ✅ ở 💳 Nạp tiền.
- `topup_cancel`: huỷ mã nạp đang chờ → `cancel_topup` + `close_topup_notice`, như nút ❌.
- `adjust`: cộng / trừ số dư có lý do → `adjust_balance` + nhắn khách, như 💵 Cộng/trừ số dư (dùng cho hoàn tiền).

Người làm ghi `admin:<id>:web`. Lô hạn 30 phút; bấm lần hai, sai nonce hoặc hết hạn thì không làm gì.
"""

from __future__ import annotations

import json
import logging
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from store_bot import messages as msg
from store_bot.db import StoreError, StoreRepository

logger = logging.getLogger("store_bot")

SCHEMA = """
CREATE TABLE IF NOT EXISTS web_admin_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    items_json TEXT NOT NULL,
    total INTEGER NOT NULL,
    nonce TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'pending', 'running', 'done', 'cancelled', 'expired')),
    sent_json TEXT,
    result_json TEXT,
    decided_by INTEGER,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    decided_at TEXT
);
"""
TTL = timedelta(minutes=30)
MAX_ITEMS = 30
MAX_ADJUST = 10_000_000
LIVE = ("queued", "pending", "running")
STATUS_LABELS = {"queued": "Đang gửi Telegram", "pending": "Chờ duyệt trên Telegram", "running": "Đang chạy",
                 "done": "Đã xong", "cancelled": "Đã huỷ", "expired": "Hết hạn"}


class BatchError(ValueError):
    pass


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_READY: set[str] = set()


def ensure(repo: StoreRepository) -> None:
    """Tạo bảng (một lần mỗi file DB). Ngoài giao dịch: executescript tự commit."""
    if repo.path in _READY:
        return
    with repo._read() as conn:
        conn.executescript(SCHEMA)
    _READY.add(repo.path)


def _user_label(conn: sqlite3.Connection, user_id: int) -> str:
    row = conn.execute("SELECT username, first_name FROM users WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        return str(user_id)
    return f"@{row['username']}" if row["username"] else (row["first_name"] or str(user_id))


def _check(conn: sqlite3.Connection, raw: list[dict]) -> list[dict]:
    if not raw:
        raise BatchError("Chưa chọn gì.")
    if len(raw) > MAX_ITEMS:
        raise BatchError(f"Tối đa {MAX_ITEMS} việc một lô.")
    items, seen = [], set()
    for index, entry in enumerate(raw, start=1):
        kind = entry.get("type")
        if kind in ("topup", "topup_cancel"):
            topup_id = int(entry.get("id") or 0)
            if topup_id in seen:
                raise BatchError(f"Mã nạp #{topup_id} có hai lần trong lô.")
            seen.add(topup_id)
            row = conn.execute("SELECT * FROM topups WHERE id = ?", (topup_id,)).fetchone()
            if row is None or row["status"] != "pending":
                raise BatchError(f"Mã nạp #{topup_id} không còn chờ.")
            who = _user_label(conn, row["user_id"])
            amount = int(row["amount"]) if kind == "topup" else 0
            label = (f"Xác nhận nạp #{topup_id} ({row['code']}): {who} +{msg.vnd(row['amount'])}" if kind == "topup"
                     else f"Huỷ mã nạp #{topup_id} ({row['code']}) của {who}, không cộng tiền")
            items.append({"id": index, "type": kind, "topup_id": topup_id, "amount": amount, "label": label})
        elif kind == "adjust":
            user_id, delta = int(entry.get("user_id") or 0), int(entry.get("delta") or 0)
            note = " ".join(str(entry.get("note") or "").split())[:200]
            user = conn.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)).fetchone()
            if user is None:
                raise BatchError(f"Không có khách {user_id}.")
            if not delta or abs(delta) > MAX_ADJUST:
                raise BatchError(f"Số tiền cộng / trừ từ 1đ đến {msg.vnd(MAX_ADJUST)}.")
            if len(note) < 3:
                raise BatchError("Cần ghi lý do (khách sẽ thấy).")
            if delta < 0 and user["balance"] + delta < 0:
                raise BatchError(f"{_user_label(conn, user_id)} chỉ còn {msg.vnd(user['balance'])}, không trừ được.")
            sign = "+" if delta > 0 else "−"
            items.append({"id": index, "type": "adjust", "user_id": user_id, "amount": delta, "note": note,
                          "label": f"{'Cộng' if delta > 0 else 'Trừ'} ví {_user_label(conn, user_id)} "
                                   f"{sign}{msg.vnd(abs(delta))} · {note}"})
        else:
            raise BatchError("Thao tác không hợp lệ.")
    return items


def create_request(repo: StoreRepository, raw: list[dict], now: datetime) -> dict:
    ensure(repo)
    with repo._tx() as conn:
        items = _check(conn, raw)
        total = sum(i["amount"] for i in items)
        cur = conn.execute(
            "INSERT INTO web_admin_requests (items_json, total, nonce, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
            (json.dumps(items, ensure_ascii=False), total, secrets.token_hex(4), _stamp(now), _stamp(now + TTL)))
        request_id = int(cur.lastrowid)
    return {"id": request_id, "items": len(items), "total": total, "expires_at": _stamp(now + TTL)}


def _row(row: sqlite3.Row, now: datetime) -> dict:
    status = row["status"]
    if status in ("queued", "pending") and row["expires_at"] <= _stamp(now):
        status = "expired"
    return {"id": row["id"], "kind": "store", "kind_label": "AI Store: nạp, cộng trừ ví", "status": status,
            "status_label": STATUS_LABELS[status], "items": json.loads(row["items_json"]), "total": row["total"],
            "created_at": row["created_at"], "expires_at": row["expires_at"], "decided_at": row["decided_at"],
            "results": json.loads(row["result_json"] or "[]")}


def load(repo: StoreRepository, request_id: int, now: datetime) -> dict | None:
    ensure(repo)
    with repo._read() as conn:
        row = conn.execute("SELECT * FROM web_admin_requests WHERE id = ?", (request_id,)).fetchone()
    return None if row is None else _row(row, now)


def recent(repo: StoreRepository, now: datetime, limit: int = 10) -> list[dict]:
    ensure(repo)
    with repo._read() as conn:
        rows = conn.execute("SELECT * FROM web_admin_requests ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [_row(r, now) for r in rows]


def message_html(request_id: int, items: list[dict], total: int, expires_at: str) -> str:
    hhmm = (datetime.strptime(expires_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            + timedelta(hours=7)).strftime("%H:%M")
    lines = [f"🌐 <b>Lô #{request_id} từ dashboard web</b>: nạp, cộng trừ ví", ""]
    lines += [f"• {msg.esc(i['label'])}" for i in items]
    lines += ["", f"Tổng thay đổi ví khách: <b>{'+' if total >= 0 else '−'}{msg.vnd(abs(total))}</b>",
              "Bấm Duyệt: bot làm từng việc như nút trong /admin và nhắn khách.", f"Hết hạn lúc {hhmm}."]
    return "\n".join(lines)


def deliver(bot, now: datetime | None = None) -> int:
    """Luồng nền: gửi tin duyệt cho các lô web mới. Trả số lô vừa gửi."""
    moment = now or datetime.now(timezone.utc)
    ensure(bot.repo)
    with bot.repo._read() as conn:
        rows = conn.execute("SELECT * FROM web_admin_requests WHERE status = 'queued' AND expires_at > ? ORDER BY id",
                            (_stamp(moment),)).fetchall()
    sent_count = 0
    for row in rows:
        markup = {"inline_keyboard": [[
            {"text": "✅ Duyệt cả lô", "callback_data": f"a:wr:ok:{row['id']}:{row['nonce']}"},
            {"text": "✖️ Huỷ", "callback_data": f"a:wr:no:{row['id']}:{row['nonce']}"}]]}
        sent = bot.notify_admins(message_html(row["id"], json.loads(row["items_json"]), row["total"], row["expires_at"]),
                                 markup)
        if not sent:
            continue  # Telegram lỗi: lượt sau gửi lại
        with bot.repo._tx() as conn:
            conn.execute("UPDATE web_admin_requests SET status = 'pending', sent_json = ? WHERE id = ? AND status = 'queued'",
                         (json.dumps(sent), row["id"]))
        sent_count += 1
    return sent_count


def _run_item(bot, item: dict, by: str) -> dict:
    result = {"id": item["id"], "amount": item["amount"], "label": item["label"], "ok": False, "note": ""}
    repo = bot.repo
    try:
        if item["type"] == "topup":
            topup, balance, newly = repo.confirm_topup(item["topup_id"], by)
            if not newly:
                result["note"] = "đã xử lý trước đó, bỏ qua"
                return result
            bot.on_topup_credited(topup, balance)
            result.update(ok=True, note=f"đã cộng, ví {msg.vnd(balance)}")
        elif item["type"] == "topup_cancel":
            if not repo.cancel_topup(item["topup_id"], by):
                result["note"] = "mã không còn chờ, bỏ qua"
                return result
            bot.close_topup_notice(repo.get_topup(item["topup_id"]))
            result.update(ok=True, note="đã huỷ")
        else:
            balance = repo.adjust_balance(item["user_id"], item["amount"], item["note"], by)
            bot.tg.send_message(item["user_id"], msg.balance_adjusted(item["amount"], balance, item["note"]))
            result.update(ok=True, note=f"ví còn {msg.vnd(balance)}")
    except StoreError as exc:
        result["note"] = msg.error_text(exc)
    except Exception:
        logger.exception("[Store] lô web: việc %s lỗi", item)
        result["note"] = "lỗi, xem log"
    return result


def _edit_all(bot, sent_json: str | None, html: str) -> None:
    for chat_id, message_id in json.loads(sent_json or "[]"):
        bot.tg.edit_message_text(chat_id, message_id, html, None)


def route(bot, admin_id: int, parts: list[str], now: datetime | None = None) -> str:
    """Callback `a:wr:ok|no:<id>:<nonce>`. Trả câu ngắn cho answerCallbackQuery."""
    moment = now or datetime.now(timezone.utc)
    if len(parts) != 5 or parts[2] not in ("ok", "no") or not parts[3].isdigit():
        return "Nút không hợp lệ."
    request_id, nonce, approve = int(parts[3]), parts[4], parts[2] == "ok"
    ensure(bot.repo)
    with bot.repo._tx() as conn:
        row = conn.execute("SELECT * FROM web_admin_requests WHERE id = ?", (request_id,)).fetchone()
        if row is None or row["nonce"] != nonce or row["status"] != "pending":
            return "Lô này không còn tác dụng."
        if row["expires_at"] <= _stamp(moment):
            conn.execute("UPDATE web_admin_requests SET status = 'expired' WHERE id = ?", (request_id,))
            expired = True
        else:
            expired = False
            conn.execute("UPDATE web_admin_requests SET status = ?, decided_by = ?, decided_at = ? WHERE id = ?",
                         ("running" if approve else "cancelled", admin_id, _stamp(moment), request_id))
    if expired:
        _edit_all(bot, row["sent_json"], f"⌛ Lô #{request_id} hết hạn, không làm gì. Tạo lại trên web.")
        return "Hết hạn."
    if not approve:
        _edit_all(bot, row["sent_json"], f"✖️ Lô #{request_id} đã huỷ, không đổi gì.")
        return "Đã huỷ lô."
    by = f"admin:{admin_id}:web"
    results = [_run_item(bot, item, by) for item in json.loads(row["items_json"])]
    with bot.repo._tx() as conn:
        conn.execute("UPDATE web_admin_requests SET status = 'done', result_json = ? WHERE id = ?",
                     (json.dumps(results, ensure_ascii=False), request_id))
    ok = sum(r["ok"] for r in results)
    lines = [f"🌐 <b>Lô #{request_id}</b>: xong {ok}/{len(results)}", ""]
    lines += [f"{'✅' if r['ok'] else '⚠️'} {msg.esc(r['label'])} · {msg.esc(r['note'])}" for r in results]
    _edit_all(bot, row["sent_json"], "\n".join(lines))
    logger.info("[Store] admin %s duyệt lô web #%s: %s/%s", admin_id, request_id, ok, len(results))
    return f"Xong {ok}/{len(results)}."

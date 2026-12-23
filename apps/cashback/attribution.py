"""Nguồn khách theo kênh và chiến dịch (PLAN-223): first-touch không đổi, last-touch cập nhật, link giữ cả hai.

Mã nguồn `<nguồn>_<chiến dịch>` (chữ thường, số, gạch dưới). Hai cách vào bot:
- `t.me/<bot>?start=tod_c12`: mở bot từ bài đăng.
- `t.me/<bot>?start=w_<shop>_<item>__tod_c12`: web nối thêm mã nguồn sau hai gạch dưới, bot vẫn mở đúng món.

Đơn và hoa hồng lấy nguồn qua `shopee_conversions.matched_link_id` → `link_attribution`, không chép sang sổ tiền.
Trigger ghi `link_attribution` khi có link mới, nên mọi đường tạo link đều được tính. Gỡ: DISABLE_SQL.
"""

from __future__ import annotations

import re
import sqlite3

SEP = "__"
MAX_START = 64  # giới hạn của Telegram
TOKEN_RE = re.compile(r"[a-z0-9]{1,12}(?:_[a-z0-9]{1,24}){0,2}")
UNKNOWN = "unattributed"
# Đầu mã → tên nguồn. Mã ngoài bảng vẫn lưu nguyên văn và hiện đúng mã đó.
SOURCES = {
    "tod": "Tin Ở Đây", "al": "An Linh", "lod": "Linh Ở Đây", "un": "Uyển Nhi", "hld": "Hoa Lệ Đây",
    "snt40": "Sống Nhẹ Tuổi 40", "threads": "Threads", "web": "Web", "store": "AI Store", "zalo": "Zalo",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS user_attribution (
    telegram_user_id INTEGER PRIMARY KEY,
    first_code TEXT NOT NULL,
    first_at TEXT NOT NULL,
    last_code TEXT NOT NULL,
    last_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS link_attribution (
    link_id INTEGER PRIMARY KEY,
    first_code TEXT NOT NULL,
    last_code TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS link_attribution_copy AFTER INSERT ON link_requests
BEGIN
    INSERT OR IGNORE INTO link_attribution (link_id, first_code, last_code, created_at)
    SELECT NEW.id, first_code, last_code, NEW.created_at FROM user_attribution
    WHERE telegram_user_id = NEW.telegram_user_id;
END;
"""
DISABLE_SQL = "DROP TRIGGER IF EXISTS link_attribution_copy"


def ensure_schema(conn: sqlite3.Connection) -> None:
    """Chỉ thêm bảng. Khách cũ lấy first-touch đang có ở `bot_state['src:<id>']`."""
    conn.executescript(SCHEMA)
    conn.execute(
        """
        INSERT OR IGNORE INTO user_attribution (telegram_user_id, first_code, first_at, last_code, last_at)
        SELECT u.telegram_user_id, s.value, u.created_at, s.value, u.created_at
        FROM telegram_users u JOIN bot_state s ON s.key = 'src:' || u.telegram_user_id
        """
    )


def split_start(text: str) -> tuple[str, str | None]:
    """`/start w_1_2__tod_c12` → (`/start w_1_2`, `tod_c12`). Không có phần nguồn hợp lệ thì giữ nguyên tin."""
    parts = (text or "").split()
    if len(parts) != 2 or parts[0].split("@", 1)[0].lower() != "/start" or SEP not in parts[1]:
        return text, None
    code, _, token = parts[1].rpartition(SEP)
    if not code or not TOKEN_RE.fullmatch(token.lower()):
        return text, None
    return f"{parts[0]} {code}", token.lower()


def record(conn: sqlite3.Connection, user_id: int, code: str, now: str) -> None:
    """Ghi một lần chạm: lần đầu giữ mãi, lần cuối ghi đè."""
    conn.execute(
        """
        INSERT INTO user_attribution (telegram_user_id, first_code, first_at, last_code, last_at) VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(telegram_user_id) DO UPDATE SET last_code = excluded.last_code, last_at = excluded.last_at
        """,
        (user_id, code, now, code, now),
    )


def describe(code: str | None) -> tuple[str, str]:
    """(nguồn, chiến dịch) để báo cáo; thiếu mã thì `unattributed`."""
    if not code:
        return UNKNOWN, ""
    head, _, campaign = code.partition("_")
    return (SOURCES[head], campaign) if head in SOURCES else (code, "")

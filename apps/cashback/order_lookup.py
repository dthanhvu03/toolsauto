"""Tra cứu đơn hoàn tiền trên web bằng mã riêng (PLAN-223).

Mỗi link có một mã ngẫu nhiên 12 ký tự, bot chỉ đưa cho đúng người tạo link. Không tra bằng mã đơn Shopee hay Mã link:
hai mã đó nằm trong link mua / màn hình đơn nên người khác có thể biết. Kết quả không có tên, ID hay tài khoản ngân hàng.
"""

from __future__ import annotations

import re
import secrets
import sqlite3
from dataclasses import dataclass

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # bỏ ký tự dễ nhầm I, L, O, 0, 1
LENGTH = 12
CODE_RE = re.compile(f"[{ALPHABET}]{{{LENGTH}}}")
SCHEMA = """
CREATE TABLE IF NOT EXISTS order_lookup_codes (
    link_id INTEGER PRIMARY KEY REFERENCES link_requests(id),
    code TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class Status:
    key: str
    label: str
    next_step: str
    eta: str = ""


STATUSES = {s.key: s for s in (
    Status("created", "Đã tạo link", "Mở link bot gửi rồi đặt hàng. Nên lấy link mới ngay trước khi mua."),
    Status("clicked", "Đã bấm link, chờ đơn", "Nếu đã đặt hàng, chờ sàn báo đơn về.", "Thường khoảng 1 ngày sau khi đặt"),
    Status("recorded", "Đơn đã ghi nhận", "Nhận hàng và chờ đơn hoàn thành.", "Tuỳ thời gian giao hàng"),
    Status("waiting", "Chờ sàn xác nhận hoa hồng", "Đơn đã hoàn thành. Chờ sàn duyệt và trả hoa hồng theo kỳ.",
           "Thường vài tuần, có thể lâu hơn"),
    Status("approved", "Sàn đã trả hoa hồng", "Chờ tiền hoàn được cộng vào ví."),
    Status("wallet", "Tiền đã vào ví", "Mở ví trong bot để xem số dư và rút khi đủ mức tối thiểu."),
    Status("withdrawn", "Đã rút về ngân hàng", "Không cần làm gì thêm."),
    Status("lost", "Không được hoàn", "Nếu thấy chưa đúng, gửi yêu cầu kiểm tra trong bot."),
    Status("cancelled", "Đơn huỷ hoặc trả hàng", "Đơn huỷ hoặc trả hàng không có hoa hồng nên không được hoàn."),
)}


@dataclass(frozen=True)
class Result:
    product: str
    status: Status
    updated_at: str
    cashback_vnd: int | None
    reason: str = ""


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(SCHEMA)


def clean(code: str) -> str | None:
    value = re.sub(r"[\s-]", "", code or "").upper()
    return value if CODE_RE.fullmatch(value) else None


def pretty(code: str) -> str:
    return "-".join(code[i:i + 4] for i in range(0, len(code), 4))


def code_for(conn: sqlite3.Connection, user_id: int, link_id: int, now: str) -> str | None:
    """Mã của link, tạo khi chưa có. Link không phải của khách này thì None."""
    if conn.execute("SELECT 1 FROM link_requests WHERE id = ? AND telegram_user_id = ?", (link_id, user_id)).fetchone() is None:
        return None
    conn.execute("INSERT OR IGNORE INTO order_lookup_codes (link_id, code, created_at) VALUES (?, ?, ?)",
                 (link_id, "".join(secrets.choice(ALPHABET) for _ in range(LENGTH)), now))
    return str(conn.execute("SELECT code FROM order_lookup_codes WHERE link_id = ?", (link_id,)).fetchone()[0])


def recent(conn: sqlite3.Connection, user_id: int, now: str, limit: int = 5) -> list[tuple[str, Result]]:
    """(mã, trạng thái) của các link mới nhất của khách."""
    ids = [int(r[0]) for r in conn.execute(
        "SELECT id FROM link_requests WHERE telegram_user_id = ? AND link_status = 'created' ORDER BY id DESC LIMIT ?",
        (user_id, limit))]
    found = []
    for link_id in ids:
        code = code_for(conn, user_id, link_id, now)
        found.extend((code, result) for result in _results(conn, link_id)[:1])
    return found


def lookup(conn: sqlite3.Connection, raw: str) -> list[Result]:
    """Các đơn của link ứng với mã; chưa có đơn thì một dòng trạng thái của link. Mã sai thì rỗng."""
    code = clean(raw)
    row = code and conn.execute("SELECT link_id FROM order_lookup_codes WHERE code = ?", (code,)).fetchone()
    return _results(conn, int(row[0])) if row else []


def _results(conn: sqlite3.Connection, link_id: int) -> list[Result]:
    link = conn.execute("SELECT product_name, sub_id, created_at FROM link_requests WHERE id = ?", (link_id,)).fetchone()
    if link is None:
        return []
    product = str(link[0] or "Món đã gửi cho bot")
    rows = conn.execute(
        """
        SELECT c.order_status, c.validation_status, c.settlement_status, c.updated_at, c.validation_reason,
               e.status, e.cashback_vnd, e.updated_at,
               (SELECT MAX(p.decided_at) FROM payout_allocations a JOIN cashback_payouts p ON p.id = a.payout_id
                WHERE a.conversion_id = c.conversion_id AND p.status = 'paid_confirmed')
        FROM shopee_conversions c LEFT JOIN cashback_entries e ON e.conversion_id = c.conversion_id
        WHERE c.matched_link_id = ? ORDER BY COALESCE(c.purchase_time, c.created_at) DESC
        """, (link_id,)).fetchall()
    if not rows:
        click = conn.execute("SELECT MAX(COALESCE(click_time, created_at)) FROM shopee_clicks WHERE sub_id = ?",
                             (link[1],)).fetchone()[0]
        return [Result(product, STATUSES["clicked" if click else "created"], str(click or link[2]), None)]
    return [_order(product, row) for row in rows]


def _order(product: str, row) -> Result:
    order, validation, settlement, updated, _reason, entry, cash, entry_at, paid_at = row
    order, stamp = (order or "").upper(), max(str(updated or ""), str(entry_at or ""))
    cash = None if cash is None else int(cash)
    if order in ("CANCEL", "CANCELLED", "CANCELED"):
        return Result(product, STATUSES["cancelled"], stamp, None, "Sàn báo đơn đã huỷ hoặc trả hàng.")
    if validation in ("REJECTED", "FRAUD") or entry == "cancelled":
        # Không chuyển nguyên văn lý do nội bộ ra web.
        return Result(product, STATUSES["lost"], stamp, None, "Sàn không chấp nhận hoa hồng của đơn này.")
    if paid_at:
        return Result(product, STATUSES["withdrawn"], str(paid_at), cash)
    if entry == "available":
        return Result(product, STATUSES["wallet"], stamp, cash)
    if settlement == "SETTLED" or validation == "APPROVED":
        return Result(product, STATUSES["approved"], stamp, cash)
    return Result(product, STATUSES["waiting" if order == "COMPLETED" else "recorded"], stamp, cash)

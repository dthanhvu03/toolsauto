"""Đăng nhập web bằng app Telegram, không gõ số điện thoại (PLAN-290).

Web xin một yêu cầu (`start`) → khách mở `t.me/<bot>?start=dn_<mã>` trong app, hoặc quét QR → bot hỏi khách bấm đúng
số web đang hiện (`open_request`, `decide`) → web hỏi lại thấy đã đồng ý thì mở phiên (`take`).

Hai mã tách nhau: `mã` nằm trong link / QR, ai cũng có thể thấy, chỉ dùng để bot hỏi; `khoá chờ` chỉ trình duyệt đã bấm
đăng nhập giữ (cookie httpOnly) và là thứ duy nhất đổi được ra phiên. DB chỉ lưu bản băm. Bấm sai số là huỷ luôn, để
người lạ gửi link dụ bấm cũng khó qua.
"""

from __future__ import annotations

import hashlib
import io
import json
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

import qrcode
from qrcode.image.svg import SvgPathImage

import brand
from cashback.messages import BotReply

MINUTES = 5
TAKE_MINUTES = 10  # đồng ý phút cuối, app Telegram che trình duyệt: quay lại web trong 10 phút vẫn vào được
CALLBACK = "u:lg:"
LOGOUT = CALLBACK + "out"

SCHEMA = """
CREATE TABLE IF NOT EXISTS web_tg_logins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code_sha TEXT NOT NULL UNIQUE,
    wait_sha TEXT NOT NULL UNIQUE,
    number INTEGER NOT NULL,
    choices TEXT NOT NULL,
    device TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'waiting',
    user_id INTEGER,
    created_at TEXT NOT NULL,
    decided_at TEXT
);
"""

EXPIRED = BotReply("⌛ Link đăng nhập này đã hết hạn hoặc đã dùng.\n\nBạn quay lại web, bấm đăng nhập lần nữa nhé.",
                   inline_keyboard=((("🏠 Trang chủ", "u:p:home"),),))


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def device_of(user_agent: str) -> str:
    """Tên máy ngắn để khách nhận ra máy của mình."""
    agent = user_agent or ""
    for mark, name in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "máy Android"), ("Windows", "máy tính Windows"),
                       ("Macintosh", "máy Mac"), ("Linux", "máy tính Linux")):
        if mark in agent:
            return name
    return "một trình duyệt"


def qr_svg(url: str) -> str:
    out = io.BytesIO()
    qrcode.make(url, image_factory=SvgPathImage, border=2, box_size=10).save(out)
    return out.getvalue().decode()


# ---------- phía web ----------

def start(conn: sqlite3.Connection, user_agent: str, now: datetime) -> tuple[str, str, int]:
    """(mã trong link, khoá chờ của trình duyệt, số khách phải bấm)."""
    code, wait = secrets.token_hex(16), secrets.token_urlsafe(32)
    choices = secrets.SystemRandom().sample(range(10, 100), 3)
    number = secrets.choice(choices)
    conn.execute("INSERT INTO web_tg_logins (code_sha, wait_sha, number, choices, device, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                 (_sha(code), _sha(wait), number, json.dumps(choices), device_of(user_agent), _stamp(now)))
    return code, wait, number


def take(conn: sqlite3.Connection, wait: str, now: datetime) -> tuple[str, int | None]:
    """(trạng thái, khách). `approved` chỉ trả đúng một lần; các lần sau là `expired`."""
    if not wait or len(wait) > 100:
        return "expired", None
    row = conn.execute("SELECT id, status, user_id, created_at FROM web_tg_logins WHERE wait_sha = ?", (_sha(wait),)).fetchone()
    if row is None or row["created_at"] <= _stamp(now - timedelta(minutes=TAKE_MINUTES)):
        return "expired", None
    if row["status"] == "approved":
        # UPDATE có điều kiện: hai lượt hỏi cùng lúc thì chỉ một lượt mở phiên
        won = conn.execute("UPDATE web_tg_logins SET status = 'used' WHERE id = ? AND status = 'approved'", (row["id"],)).rowcount
        return ("approved", int(row["user_id"])) if won else ("expired", None)
    if row["status"] in ("denied", "used"):
        return ("denied" if row["status"] == "denied" else "expired"), None
    if row["created_at"] <= _stamp(now - timedelta(minutes=MINUTES)):
        return "expired", None
    return row["status"], None


# ---------- phía bot ----------

def _live(conn: sqlite3.Connection, where: str, value, now: datetime) -> sqlite3.Row | None:
    return conn.execute(f"SELECT * FROM web_tg_logins WHERE {where} = ? AND status IN ('waiting', 'opened') AND created_at > ?",
                        (value, _stamp(now - timedelta(minutes=MINUTES)))).fetchone()


def open_request(conn: sqlite3.Connection, code: str, user_id: int, now: datetime) -> BotReply:
    """Khách mở link trong Telegram: gắn yêu cầu với người mở đầu tiên rồi hỏi số."""
    row = _live(conn, "code_sha", _sha(code), now)
    if row is None or row["user_id"] not in (None, user_id):
        return EXPIRED
    if row["user_id"] is None and not conn.execute(
            "UPDATE web_tg_logins SET user_id = ?, status = 'opened' WHERE id = ? AND user_id IS NULL",
            (user_id, row["id"])).rowcount:
        return EXPIRED
    numbers = tuple((str(n), f"{CALLBACK}{row['id']}:{n}") for n in json.loads(row["choices"]))
    return BotReply(f"🔐 <b>Đăng nhập web {brand.SITE_NAME_HTML}</b>\n\nTrên <b>{row['device']}</b>, web đang hiện một số. Bấm đúng số đó để vào ví.\n\n"
                    "⚠️ Bạn không tự mở trang đăng nhập? Bấm <b>Không phải tôi</b>, đừng bấm số ai đó gửi cho bạn.",
                    inline_keyboard=(numbers, (("🚫 Không phải tôi", f"{CALLBACK}{row['id']}:0"),)))


def decide(conn: sqlite3.Connection, data: str, user_id: int, now: datetime) -> BotReply:
    """Khách bấm một số, «Không phải tôi», hoặc đăng xuất mọi máy sau khi đã vào."""
    if data == LOGOUT:
        return _logout(conn, user_id, now)
    request_id, _, number = data.removeprefix(CALLBACK).partition(":")
    if not (request_id.isdigit() and number.isdigit()) or len(request_id) > 15:
        return EXPIRED
    row = _live(conn, "id", int(request_id), now)
    if row is None or row["user_id"] != user_id:
        return EXPIRED
    right = int(number) == row["number"]
    if not conn.execute("UPDATE web_tg_logins SET status = ?, decided_at = ? WHERE id = ? AND status = 'opened'",
                        ("approved" if right else "denied", _stamp(now), row["id"])).rowcount:
        return EXPIRED
    if right:
        return BotReply(f"✅ <b>Đã cho {row['device']} vào ví</b>\n\nBạn quay lại trang web đang mở là vào được ngay.",
                        inline_keyboard=((("🚪 Không phải tôi, đăng xuất web", LOGOUT),), (("🏠 Trang chủ", "u:p:home"),)))
    why = "Đã chặn lần đăng nhập này." if number == "0" else "Số chưa đúng nên bot đã huỷ lần đăng nhập này."
    return BotReply(f"🚫 <b>{why}</b>\n\nVí của bạn vẫn an toàn. Nếu chính bạn đang đăng nhập, quay lại web bấm lại nhé.",
                    inline_keyboard=((("🏠 Trang chủ", "u:p:home"),),))


def _logout(conn: sqlite3.Connection, user_id: int, now: datetime) -> BotReply:
    conn.execute("UPDATE web_sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (_stamp(now), user_id))
    conn.execute("UPDATE web_tg_logins SET status = 'denied', decided_at = ? WHERE user_id = ? AND status IN ('opened', 'approved')",
                 (_stamp(now), user_id))
    return BotReply("🚪 <b>Đã đăng xuất web trên mọi máy</b>\n\nMuốn vào lại thì bạn đăng nhập trên web như thường.",
                    inline_keyboard=((("🏠 Trang chủ", "u:p:home"),),))

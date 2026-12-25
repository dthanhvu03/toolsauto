"""PLAN-240: khu «Mã mới» trên web và báo mã qua thông báo đẩy (không cần đăng nhập).

Nguồn: bài mã sale_relay lưu ở `relay_posts` (trước 25/12/2026 đọc từ tin nhắn khách `admin_notifications`, vẫn đọc thêm
để bài cũ trong 24 giờ không mất; từ ngày đó khách chỉ nhận 2 tin mỗi ngày nên không dùng làm nguồn chính được).
HTML ở đó đã lọc chỉ còn link Shopee (`sale_relay.post_html`); ở đây đọc lại thành đoạn chữ + link, chỉ giữ link
Shopee, không trả HTML thô cho web. Chỉ đọc DB, không gọi Shopee hay nguồn ngoài.

Báo mã: trình duyệt đăng ký chủ đề «voucher» (bảng `web_push_topics`, chỉ endpoint + khoá, không gắn người dùng).
Chủ bot 18/12/2026: «mã giảm giá phải kịp thời» → bài mới là đẩy ngay, mỗi bài một thông báo, mọi giờ (mã 0h quan trọng);
chỉ giữ trần an toàn `DAILY_MAX` phòng kênh nguồn spam. Bài cũ hơn `PUSH_FRESH_FOR` (máy tắt lâu) không đẩy.
"""

from __future__ import annotations

import html
import json
import logging
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from pywebpush import WebPushException, webpush

from cashback import voucher_photos
from cashback.sale_relay import RELAY_POSTS_SQL
from cashback.web_push import Send

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS web_push_topics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_ok_at TEXT,
    disabled_at TEXT,
    disabled_reason TEXT,
    UNIQUE(topic, endpoint)
);
"""

TOPIC = "voucher"
FEED_FOR = timedelta(hours=24)
FEED_MAX = 60  # ba kênh nguồn: 20 bài chỉ đủ vài giờ
ICT = ZoneInfo("Asia/Ho_Chi_Minh")
PUSH_FRESH_FOR = timedelta(minutes=30)  # mã hết lượt nhanh: bài quá cũ thì không đẩy nữa
PER_RUN = 3  # một lượt dồn nhiều bài thì đẩy tối đa 3 bài mới nhất
DAILY_MAX = 40  # trần an toàn mỗi ngày
TTL_SEC = 3600
PUSH_EVERY_SEC = 15
LAST_KEY = "web_voucher_push_last"  # created_at của bài mới nhất đã báo
DAY_KEY = "web_voucher_push_day"  # "YYYY-MM-DD:số tin"
SHOPEE_HOSTS = ("shopee.vn", "shp.ee", "shope.ee")

_LINK = re.compile(r'<a\s+href="([^"]*)"[^>]*>(.*?)</a>', re.I | re.S)
_TAG = re.compile(r"<[^>]+>")


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _when(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def shopee_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and any(host == h or host.endswith("." + h) for h in SHOPEE_HOSTS)


def _text(fragment: str) -> str:
    return html.unescape(_TAG.sub("", fragment))


def to_lines(message_html: str) -> list[list[dict]]:
    """HTML bài relay → các dòng, mỗi dòng là đoạn {"t": chữ} hoặc {"t": chữ, "href": link Shopee}.
    Link không phải Shopee chỉ còn chữ. Bỏ dòng trống đầu/cuối và dòng trống liền nhau."""
    lines: list[list[dict]] = []
    for raw in (message_html or "").split("\n"):
        parts: list[dict] = []
        at = 0
        for found in _LINK.finditer(raw):
            before = _text(raw[at:found.start()])
            if before:
                parts.append({"t": before})
            label, href = _text(found.group(2)).strip(), html.unescape(found.group(1))
            if label:
                parts.append({"t": label, "href": href} if shopee_url(href) else {"t": label})
            at = found.end()
        rest = _text(raw[at:])
        if rest:
            parts.append({"t": rest})
        if parts and "".join(p["t"] for p in parts).strip():
            lines.append(parts)
        elif lines and lines[-1]:
            lines.append([])
    while lines and not lines[-1]:
        lines.pop()
    return lines


def _buttons(markup_json: str | None) -> list[dict]:
    try:
        rows = (json.loads(markup_json or "{}") or {}).get("inline_keyboard") or []
    except (ValueError, AttributeError):
        return []
    out = []
    for row in rows:
        for button in row if isinstance(row, list) else []:
            url = button.get("url") if isinstance(button, dict) else None
            if isinstance(url, str) and shopee_url(url):
                text = " ".join(str(button.get("text") or "Lưu mã").replace("↗", "").split())
                out.append({"text": text[:40], "url": url})
    return out[:3]


def _rows(conn: sqlite3.Connection, since: datetime, limit: int) -> list[tuple[str, str, str, str | None]]:
    """(mã bài, giờ, HTML, nút), mỗi bài một dòng, mới nhất trước."""
    conn.execute(RELAY_POSTS_SQL)
    stamp = _stamp(since)
    rows = conn.execute(
        "SELECT CAST(post_id AS TEXT), created_at, message_html, reply_markup_json FROM relay_posts WHERE created_at >= ? "
        "UNION ALL SELECT SUBSTR(n.source_ref, 7), n.created_at, n.message_html, n.reply_markup_json FROM admin_notifications n "
        "JOIN (SELECT MIN(id) AS id FROM admin_notifications WHERE created_at >= ? AND source_ref LIKE 'relay:%' "
        "GROUP BY source_ref) f ON f.id = n.id WHERE SUBSTR(n.source_ref, 7) NOT IN (SELECT CAST(post_id AS TEXT) FROM relay_posts) "
        "ORDER BY 2 DESC, 1 DESC LIMIT ?", (stamp, stamp, limit)).fetchall()
    return [tuple(row) for row in rows]


def feed(conn: sqlite3.Connection, now: datetime, limit: int = FEED_MAX, photos=None) -> list[dict]:
    items = []
    for post_id, at, message_html, markup in _rows(conn, now - FEED_FOR, limit):
        lines = to_lines(message_html)
        buttons = _buttons(markup)
        if not lines and not buttons:
            continue
        photo = post_id.isdigit() and voucher_photos.path_of(int(post_id), photos).is_file()
        items.append({"id": post_id, "at": at, "lines": lines, "buttons": buttons, "photo": photo})
    return items


# --- Câu chữ thông báo đẩy ---------------------------------------------------------------------------
# Tiêu đề là chính mã (không phải «Mã giảm giá Shopee mới»), nội dung là điều kiện. Chỉ dọn chữ, không thêm / đoán số liệu.
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2190-\u21FF\u2300-\u27BF\u2B00-\u2BFF\uFE0F\u200D]")
_BULLET = re.compile(r"^[\s►▶•▪◆◼●*+\-–—]+")
_FILLER = re.compile(r"^(?:(?:nhanh tay|đang|back|các|thêm)\s+)+(?=mã\b)", re.I)
_TAIL = re.compile(r"\s+(?:này\s+)?(?:nè|nha|nhé)(?:\s+(?:mn|mọi người|chị em|cả nhà)\b.*)?$", re.I)
_CHEAP = re.compile(r"^rẻ\s*[—–\-:]\s*", re.I)
_HOUR = re.compile(r"\b\d{1,2}h\b", re.I)
_TERMS = re.compile(r"\d\s?(?:%|k\b|tr\d*\b|đ\b)", re.I)
TITLE_MAX, BODY_MAX, BODY_LINES = 70, 150, 3


def _tidy(text: str) -> str:
    text = " ".join(_BULLET.sub("", _EMOJI.sub(" ", text)).split()).strip(" :")
    if text and text == text.upper() and any(c.isalpha() for c in text):
        text = text.lower()
    text = re.sub(r"\bshopee\b", "Shopee", text, flags=re.I)
    text = re.sub(r"\b(vip|fb)\b", lambda m: m.group(1).upper(), text, flags=re.I)
    text = re.sub(r"(?<=\d)(k|tr)(?=\d*\b)", lambda m: m.group(1).upper(), text, flags=re.I)
    text = re.sub(r"(?<=\d)H\b", "h", text)
    return text[:1].upper() + text[1:]


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 1].rsplit(" ", 1)[0].rstrip(" ,·—-") + "…"


def push_text(item: dict) -> tuple[str, str]:
    """Bài relay → (tiêu đề, nội dung) cho màn hình khoá."""
    # Nhãn link («🔗 Lưu mã») không phải nội dung: bỏ.
    rows = [_tidy("".join(p["t"] for p in line if "href" not in p)) for line in item["lines"]]
    rows = [r for r in rows if any(c.isalnum() for c in r)]
    if not rows:
        return "🎟 Có mã Shopee mới", "Chạm để xem và lưu mã."
    head = _TAIL.sub("", _FILLER.sub("", rows[0])) or rows[0]
    head = head[:1].upper() + head[1:]
    if _CHEAP.match(head):
        return "💸 " + _cut("Giá rẻ: " + _CHEAP.sub("", head), TITLE_MAX), "Chạm để xem món trên Shopee."
    icon = "⏰" if _HOUR.search(head) else "🎟"
    terms = [re.sub(r"\s+tại$", "", _TAIL.sub("", r)) for r in rows[1:] if _TERMS.search(r)][:BODY_LINES]
    body = _cut(" · ".join(terms), BODY_MAX) if terms else "Chạm để lưu mã, lượt dùng có hạn."
    return f"{icon} {_cut(head, TITLE_MAX)}", body


class TopicStore:
    def __init__(self, repo):
        self.repo = repo

    def migrate(self) -> None:
        with self.repo.connect() as conn:
            conn.executescript(SCHEMA)

    def subscribe(self, endpoint: str, p256dh: str, auth: str, now: datetime, topic: str = TOPIC) -> None:
        with self.repo.connect() as conn:
            conn.execute(
                "INSERT INTO web_push_topics (topic, endpoint, p256dh, auth, created_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(topic, endpoint) DO UPDATE SET p256dh = excluded.p256dh, auth = excluded.auth, "
                "disabled_at = NULL, disabled_reason = NULL", (topic, endpoint, p256dh, auth, _stamp(now)))

    def unsubscribe(self, endpoint: str, now: datetime, topic: str = TOPIC) -> None:
        with self.repo.connect() as conn:
            conn.execute("UPDATE web_push_topics SET disabled_at = ?, disabled_reason = 'user' WHERE topic = ? "
                         "AND endpoint = ? AND disabled_at IS NULL", (_stamp(now), topic, endpoint))

    def has(self, endpoint: str, topic: str = TOPIC) -> bool:
        with self.repo.connect() as conn:
            return conn.execute("SELECT 1 FROM web_push_topics WHERE topic = ? AND endpoint = ? AND disabled_at IS NULL",
                                (topic, endpoint)).fetchone() is not None

    def active(self, topic: str = TOPIC) -> list[sqlite3.Row]:
        with self.repo.connect() as conn:
            return conn.execute("SELECT id, endpoint, p256dh, auth FROM web_push_topics WHERE topic = ? "
                                "AND disabled_at IS NULL ORDER BY id", (topic,)).fetchall()

    def result(self, sub_id: int, now: datetime, gone: bool) -> None:
        with self.repo.connect() as conn:
            if gone:
                conn.execute("UPDATE web_push_topics SET disabled_at = ?, disabled_reason = 'gone' WHERE id = ?",
                             (_stamp(now), sub_id))
            else:
                conn.execute("UPDATE web_push_topics SET last_ok_at = ? WHERE id = ?", (_stamp(now), sub_id))


class VoucherPusher:
    """Một lượt: mỗi bài mới (sau `LAST_KEY`, còn mới) là một thông báo cho mọi máy đã bật, tới trần ngày.
    `send` mặc định pywebpush.webpush."""

    def __init__(self, store: TopicStore, private_key: str, subject: str, send: Send = webpush):
        self.store = store
        self.private_key = private_key
        self.subject = subject
        self.send = send

    def run_once(self, now: datetime | None = None) -> int:
        moment = now or datetime.now(timezone.utc)
        repo = self.store.repo
        last = repo.get_state(LAST_KEY)
        if last is None:  # lần chạy đầu: không báo dồn bài cũ, chỉ ghi mốc
            repo.set_state(LAST_KEY, _stamp(moment))
            return 0
        since = max(_when(last), moment - PUSH_FRESH_FOR)
        with repo.connect() as conn:
            items = [i for i in feed(conn, moment, FEED_MAX) if _when(i["at"]) > since]
        if not items:
            return 0
        repo.set_state(LAST_KEY, items[0]["at"])
        today = moment.astimezone(ICT).strftime("%Y-%m-%d")
        day, used = (repo.get_state(DAY_KEY) or ":0").rsplit(":", 1)
        used = int(used) if day == today and used.isdigit() else 0
        picks = list(reversed(items[:max(0, min(PER_RUN, DAILY_MAX - used))]))  # bài mới nhất; gửi cũ trước để mới nhất nằm trên
        if not picks:
            return 0
        repo.set_state(DAY_KEY, f"{today}:{used + len(picks)}")
        subs = self.store.active()
        delivered = 0
        for item in picks:
            title, body = push_text(item)
            message = {"title": title, "body": body, "url": "/ma-giam-gia#ma-moi", "tag": f"bao-ma-{item['id']}"}
            if item["photo"]:  # Android / máy tính hiện ảnh lớn; iPhone bỏ qua
                message["image"] = f"/api/anh-ma/{item['id']}"
            payload = json.dumps(message, ensure_ascii=False)
            for sub in subs:
                try:
                    self.send(subscription_info={"endpoint": sub["endpoint"], "keys": {"p256dh": sub["p256dh"], "auth": sub["auth"]}},
                              data=payload, vapid_private_key=self.private_key, vapid_claims={"sub": self.subject},
                              ttl=TTL_SEC, timeout=10)
                    self.store.result(sub["id"], moment, gone=False)
                    delivered += 1
                except WebPushException as exc:
                    status = getattr(exc.response, "status_code", None)
                    self.store.result(sub["id"], moment, gone=status in (404, 410))
                    logger.info("[WebPush] báo mã không gửi được sub=%s status=%s", sub["id"], status)
                except Exception as exc:  # mạng chập chờn: bỏ qua máy này
                    logger.warning("[WebPush] báo mã lỗi sub=%s: %s", sub["id"], type(exc).__name__)
            subs = self.store.active()  # máy hỏng (410) thì bỏ ngay ở bài sau
        logger.info("[WebPush] báo mã: %s bài, %s lượt đẩy", len(picks), delivered)
        return delivered

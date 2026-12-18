"""PLAN-240: khu «Mã mới» trên web và báo mã qua thông báo đẩy (không cần đăng nhập).

Nguồn: bài kênh ZT báo mã mà sale_relay đã xếp hàng cho khách (`admin_notifications`, `source_ref = 'relay:<id>'`).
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

from cashback_bot import voucher_photos
from cashback_bot.web_push import Send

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
FEED_MAX = 20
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


def _rows(conn: sqlite3.Connection, since: datetime, limit: int) -> list[sqlite3.Row]:
    """Một dòng mỗi bài relay (dòng đầu tiên xếp hàng), mới nhất trước."""
    return conn.execute(
        "SELECT n.source_ref, n.created_at, n.message_html, n.reply_markup_json FROM admin_notifications n "
        "JOIN (SELECT MIN(id) AS id FROM admin_notifications WHERE created_at >= ? AND source_ref LIKE 'relay:%' "
        "GROUP BY source_ref) f ON f.id = n.id ORDER BY n.created_at DESC, n.id DESC LIMIT ?",
        (_stamp(since), limit)).fetchall()


def feed(conn: sqlite3.Connection, now: datetime, limit: int = FEED_MAX, photos=None) -> list[dict]:
    items = []
    for row in _rows(conn, now - FEED_FOR, limit):
        lines = to_lines(row["message_html"])
        buttons = _buttons(row["reply_markup_json"])
        if not lines and not buttons:
            continue
        post_id = str(row["source_ref"]).removeprefix("relay:")
        photo = post_id.isdigit() and voucher_photos.path_of(int(post_id), photos).is_file()
        items.append({"id": post_id, "at": row["created_at"], "lines": lines, "buttons": buttons, "photo": photo})
    return items


def headline(item: dict) -> str:
    """Dòng đầu có chữ của bài, gọn cho thông báo."""
    for line in item["lines"]:
        text = " ".join("".join(p["t"] for p in line).split())
        if text.strip("—-–•► "):
            return text[:120]
    return "Lưu mã trên Shopee"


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
            payload = json.dumps({"title": "🎟 Mã giảm giá Shopee mới", "body": headline(item),
                                  "url": "/ma-giam-gia#ma-moi", "tag": f"bao-ma-{item['id']}"}, ensure_ascii=False)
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

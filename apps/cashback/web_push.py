"""PLAN-237: thông báo đẩy (Web Push, VAPID) cho khách đăng nhập ví web bằng Google.

Khách Google không có Telegram / Zalo nên tin khách bot xếp cho họ (`admin_notifications`, audience customer) chỉ hiện khi
mở /vi. Ở đây: khách bật thông báo → lưu đăng ký trình duyệt; luồng gửi đẩy từng tin một lần (`web_push_sent`), tin vẫn
nằm chờ để trang Ví hiện «Thông báo mới» như cũ. Đăng ký hỏng (404 / 410) thì tắt. Chỉ gửi tới máy chủ đẩy quen biết
(chặn gửi tới địa chỉ lạ khách tự khai).
"""

from __future__ import annotations

import html
import json
import logging
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable
from urllib.parse import urlparse

from pywebpush import WebPushException, webpush

import brand

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS web_push_subscriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    endpoint TEXT NOT NULL UNIQUE,
    p256dh TEXT NOT NULL,
    auth TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_ok_at TEXT,
    disabled_at TEXT,
    disabled_reason TEXT
);
CREATE INDEX IF NOT EXISTS idx_web_push_user ON web_push_subscriptions(user_id);
CREATE TABLE IF NOT EXISTS web_push_sent (
    notification_id INTEGER PRIMARY KEY,
    sent_at TEXT NOT NULL,
    delivered INTEGER NOT NULL DEFAULT 0
);
"""

# Máy chủ đẩy của Chrome / Android, Firefox, Safari / iOS, Edge.
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "push.services.mozilla.com",
              "web.push.apple.com", "notify.windows.com")
MAX_AGE = timedelta(days=3)
BATCH = 30
TTL_SEC = 24 * 3600
MAX_SUBS_PER_USER = 5


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def endpoint_ok(endpoint: str) -> bool:
    try:
        url = urlparse(endpoint)
    except ValueError:
        return False
    host = (url.hostname or "").lower()
    return url.scheme == "https" and len(endpoint) <= 1024 and any(host == h or host.endswith("." + h) for h in PUSH_HOSTS)


_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"[ \t]+")
_BOT_ONLY = re.compile(r"(?<!\w)gõ\s+/|/thongbao|bấm\b.*\bdưới\b", re.I)  # lệnh / nút của bot, trên thông báo web không có


def to_text(message_html: str) -> tuple[str, str]:
    """HTML kiểu Telegram → (tiêu đề, nội dung) chữ thường cho thông báo."""
    text = html.unescape(_TAG.sub("", (message_html or "").replace("<br>", "\n")))
    lines = [_SPACE.sub(" ", line).strip() for line in text.splitlines()]
    lines = [line for i, line in enumerate(line for line in lines if line) if not i or not _BOT_ONLY.search(line)]
    if not lines:
        return brand.SITE_NAME, ""
    title = lines[0][:80]
    body = " · ".join(lines[1:4])[:180]
    return title, body


@dataclass(frozen=True)
class Subscription:
    id: int
    user_id: int
    endpoint: str
    p256dh: str
    auth: str


class PushStore:
    def __init__(self, repo):
        self.repo = repo

    def migrate(self) -> None:
        with self.repo.connect() as conn:
            conn.executescript(SCHEMA)

    def subscribe(self, user_id: int, endpoint: str, p256dh: str, auth: str, now: datetime) -> None:
        """Một trình duyệt một dòng (endpoint duy nhất); trình duyệt đổi người dùng thì theo người mới."""
        with self.repo.connect() as conn:
            conn.execute(
                "INSERT INTO web_push_subscriptions (user_id, endpoint, p256dh, auth, created_at) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(endpoint) DO UPDATE SET user_id = excluded.user_id, p256dh = excluded.p256dh, "
                "auth = excluded.auth, disabled_at = NULL, disabled_reason = NULL",
                (user_id, endpoint, p256dh, auth, _stamp(now)))
            # Giữ tối đa vài máy mỗi khách, bỏ máy cũ nhất.
            conn.execute(
                "UPDATE web_push_subscriptions SET disabled_at = ?, disabled_reason = 'too_many' WHERE user_id = ? "
                "AND disabled_at IS NULL AND id NOT IN (SELECT id FROM web_push_subscriptions WHERE user_id = ? "
                "AND disabled_at IS NULL ORDER BY id DESC LIMIT ?)", (_stamp(now), user_id, user_id, MAX_SUBS_PER_USER))

    def unsubscribe(self, user_id: int, endpoint: str, now: datetime) -> None:
        with self.repo.connect() as conn:
            conn.execute("UPDATE web_push_subscriptions SET disabled_at = ?, disabled_reason = 'user' "
                         "WHERE user_id = ? AND endpoint = ?", (_stamp(now), user_id, endpoint))

    def active(self, user_id: int) -> list[Subscription]:
        with self.repo.connect() as conn:
            rows = conn.execute("SELECT id, user_id, endpoint, p256dh, auth FROM web_push_subscriptions "
                                "WHERE user_id = ? AND disabled_at IS NULL", (user_id,)).fetchall()
        return [Subscription(*tuple(r)) for r in rows]

    def has(self, user_id: int, endpoint: str) -> bool:
        with self.repo.connect() as conn:
            return conn.execute("SELECT 1 FROM web_push_subscriptions WHERE user_id = ? AND endpoint = ? "
                                "AND disabled_at IS NULL", (user_id, endpoint)).fetchone() is not None

    def due(self, now: datetime, limit: int = BATCH) -> list[sqlite3.Row]:
        """Tin khách chưa đẩy, trong 3 ngày, của khách Google đang có đăng ký."""
        with self.repo.connect() as conn:
            return conn.execute(
                "SELECT n.id, n.chat_id, n.message_html FROM admin_notifications n "
                "JOIN channel_identities ci ON ci.internal_user_id = n.chat_id AND ci.channel = 'web_google' "
                "WHERE n.audience = 'customer' AND n.status IN ('pending', 'retry') AND n.created_at >= ? "
                "AND NOT EXISTS (SELECT 1 FROM web_push_sent s WHERE s.notification_id = n.id) "
                "AND EXISTS (SELECT 1 FROM web_push_subscriptions w WHERE w.user_id = n.chat_id AND w.disabled_at IS NULL) "
                "ORDER BY n.id LIMIT ?", (_stamp(now - MAX_AGE), limit)).fetchall()

    def mark_sent(self, notification_id: int, delivered: int, now: datetime) -> None:
        with self.repo.connect() as conn:
            conn.execute("INSERT OR IGNORE INTO web_push_sent (notification_id, sent_at, delivered) VALUES (?, ?, ?)",
                         (notification_id, _stamp(now), delivered))

    def result(self, sub_id: int, now: datetime, gone: bool) -> None:
        with self.repo.connect() as conn:
            if gone:
                conn.execute("UPDATE web_push_subscriptions SET disabled_at = ?, disabled_reason = 'gone' WHERE id = ?",
                             (_stamp(now), sub_id))
            else:
                conn.execute("UPDATE web_push_subscriptions SET last_ok_at = ? WHERE id = ?", (_stamp(now), sub_id))


Send = Callable[..., object]


class PushSender:
    """Gửi đẩy các tin đến hạn. `send` mặc định là pywebpush.webpush (thử nghiệm thay bằng hàm giả)."""

    def __init__(self, store: PushStore, private_key: str, subject: str, send: Send = webpush):
        self.store = store
        self.private_key = private_key
        self.subject = subject
        self.send = send

    def run_once(self, now: datetime | None = None) -> int:
        moment = now or datetime.now(timezone.utc)
        sent = 0
        for row in self.store.due(moment):
            title, body = to_text(row["message_html"])
            payload = json.dumps({"title": title, "body": body, "url": "/vi", "tag": f"tin-{row['id']}"}, ensure_ascii=False)
            delivered = 0
            for sub in self.store.active(int(row["chat_id"])):
                try:
                    self.send(subscription_info={"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}},
                              data=payload, vapid_private_key=self.private_key,
                              vapid_claims={"sub": self.subject}, ttl=TTL_SEC, timeout=10,
                              headers={"Urgency": "high"})
                    self.store.result(sub.id, moment, gone=False)
                    delivered += 1
                except WebPushException as exc:
                    status = getattr(exc.response, "status_code", None)
                    self.store.result(sub.id, moment, gone=status in (404, 410))
                    logger.info("[WebPush] gửi không được sub=%s status=%s", sub.id, status)
                except Exception as exc:  # mạng chập chờn: bỏ qua máy này, tin không gửi lại
                    logger.warning("[WebPush] lỗi gửi sub=%s: %s", sub.id, type(exc).__name__)
            self.store.mark_sent(int(row["id"]), delivered, moment)
            sent += delivered
        if sent:
            logger.info("[WebPush] đã đẩy %s thông báo", sent)
        return sent

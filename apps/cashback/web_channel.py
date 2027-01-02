"""Kênh web cho ví hoàn tiền (PLAN-235): python -m cashback.web_channel

- Khách đăng nhập trên chondogiadung.id.vn bằng Google, Telegram (nút đăng nhập chính thức) hoặc link một lần
  bot Zalo gửi. Telegram dùng thẳng ID Telegram (chung ví bot); Zalo dùng ID nội bộ âm của khách Zalo; Google có
  ID nội bộ âm riêng (channel_identities, kênh `web_google`; chỉ lưu `sub`, không lưu email / tên).
- Mọi thao tác (dán link, 👛 ví, chọn ngân hàng, rút, điều khoản, đơn hàng) đi qua cùng CashbackService như kênh
  Zalo; web vẽ lại BotReply. Không viết lại luật tiền; không có đường chuyển tiền tự động.
- Chỉ nghe 127.0.0.1; chỉ web Next (máy chủ) gọi, kèm khoá chung WEB_CHANNEL_SECRET. Token phiên chỉ lưu bản băm.
- Tin bot gửi khách Google (đơn ghi nhận, rút tiền…) nằm trong admin_notifications; web hiện ở mục Thông báo.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import logging
import re
import secrets
import sqlite3
import threading
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, NamedTuple

import uvicorn
from dotenv import dotenv_values
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from cashback.accesstrade_client import AccessTradeClient
from cashback.admin_notify import AdminNotifier
from cashback.affiliate import build_an_redir
from cashback.config import load_settings
from cashback.db import TrackingRepository
from cashback.deals import MarketSearchClient, shopee_image
from cashback.messages import BotReply
from cashback.phoi_do import Stylist
from cashback.outfits import MIN_RATING as OUTFIT_MIN_RATING, MIN_SOLD as OUTFIT_MIN_SOLD
from cashback.price_watch import PriceWatchError
from cashback.poller import _default_dotenv, configure_logging
from cashback.pricing import cashback_for
from cashback.product_data import ProductDataClient, ProductDataError, product_ids
from cashback.service import CashbackService, dated_price
from cashback.riohub_client import commission_rate_bps, price_range_vnd, product_id_of, product_image, product_title
from cashback.shopee_url import canonical_product_url, parse_shopee_target
from cashback import referral, start_links, tg_login, tiktok_app, voucher_photos, web_wallet
from cashback.web_push import PushSender, PushStore, endpoint_ok
from cashback.web_vouchers import PUSH_EVERY_SEC as VOUCHER_PUSH_EVERY_SEC, TopicStore, VoucherPusher
from cashback.web_vouchers import feed as voucher_feed

logger = logging.getLogger(__name__)

GOOGLE = "web_google"
ZALO = "zalo"
SESSION_DAYS = 30
LOGIN_TOKEN_MINUTES = 10
# Câu trả lời bot làm ở luồng nền rồi gửi qua hàng đợi tin; trên web thì hiện ngay tại chỗ khách bấm (PLAN-242).
DEFERRED_EVENTS = ("LINK_READY", "SIMILAR_READY", "CHAT_AI_ANSWER")
TELEGRAM_MAX_AGE = 86400  # giây: dữ liệu nút Telegram cũ hơn một ngày thì không nhận
PUSH_EVERY_SEC = 30
B64URL = re.compile(r"[A-Za-z0-9_-]{16,200}={0,2}")
UPDATE_BASE = 10**12  # mã update của web: −(10^12 + id), không trùng Telegram (dương) hay Zalo (−id nhỏ)
PER_MINUTE = 20  # thao tác /bot mỗi phiên mỗi phút
MAX_TEXT = 2000
# /kiem-tra báo giá món bất kỳ (chủ bot duyệt 18/12): mỗi IP 10 lượt / giờ, cả web 300 lượt / ngày (chỉ lượt gọi nguồn;
# món đã có trong bộ nhớ 30 phút thì không tính). Lỗi nguồn nhớ 5 phút để không gọi dồn.
QUOTE_CACHE_SEC = 1800
QUOTE_FAIL_CACHE_SEC = 300
# PLAN-238 tìm kiếm: lịch sử giá AddLiveTag giới hạn 600 món / phút / IP, dùng chung với lượt quét deal (≤ 500 / phút):
# mỗi lượt tìm ≤ 20 món, ≤ 4 lượt / phút; cùng từ khoá nhớ 6 giờ.
SEARCH_PER_MIN = 4
SEARCH_CACHE_SEC = 6 * 3600
VOUCHER_CACHE_SEC = 10  # PLAN-240: khu «Mã mới» phải kịp thời; đọc DB tối đa 10 giây một lần
SEARCH_MAX = 20
OUTFIT_KEY = re.compile(r"[st]\d{5,25}")  # s<mã món Shopee> | t<mã món TikTok>
SEARCH_LIMIT = 30  # món lấy từ Market Search mỗi lượt (≤ 30 món lịch sử giá)
SEARCH_FEW = 5
SEARCH_FEW_CACHE_SEC = 600
CHECK_SUB_ID = "WEBCHECK"  # «Mua thẳng» trên /kiem-tra (đúng 8 ký tự, xem riêng trong báo cáo Shopee như WEBFLASH)

SCHEMA = """
CREATE TABLE IF NOT EXISTS web_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_sha TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL,
    channel TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_web_sessions_user ON web_sessions (user_id);
CREATE TABLE IF NOT EXISTS web_login_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_sha TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL,
    channel TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT
);
CREATE TABLE IF NOT EXISTS web_inbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('text', 'callback')),
    created_at TEXT NOT NULL
);
"""


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _on(value: object) -> bool:
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class WebConfig:
    enabled: bool
    secret: str
    google_client_id: str
    telegram_bot_token: str
    port: int = 8093
    quote_enabled: bool = False
    quote_per_ip_hour: int = 10
    quote_per_day: int = 300
    affiliate_id: str = ""
    push_enabled: bool = False  # PLAN-237: thông báo đẩy cho khách Google
    push_public: str = ""
    push_private: str = ""
    push_subject: str = "https://chondogiadung.id.vn"
    search_enabled: bool = False  # PLAN-238: ô tìm kiếm web (AddLiveTag Market Search)
    search_per_ip_hour: int = 20
    search_per_day: int = 300
    search_tiktok: bool = False  # PLAN-238: thêm món TikTok Shop (AccessTrade) vào ô tìm kiếm
    accesstrade_key: str = ""
    voucher_feed: bool = False  # PLAN-240: khu «Mã mới» trên /ma-giam-gia
    voucher_push: bool = False  # PLAN-240: báo mã qua thông báo đẩy (không cần đăng nhập)
    outfit_enabled: bool = True  # PLAN-252: «Phối với món này»; WEB_OUTFIT=0 trong .env để tắt

    @property
    def push_on(self) -> bool:
        return self.push_enabled and bool(self.push_public) and bool(self.push_private)

    @staticmethod
    def from_env(env: dict, bot_token: str, affiliate_id: str = "") -> "WebConfig":
        return WebConfig(_on(env.get("WEB_WALLET_ENABLED")), str(env.get("WEB_CHANNEL_SECRET") or ""),
                         str(env.get("WEB_GOOGLE_CLIENT_ID") or ""), bot_token, int(env.get("WEB_CHANNEL_PORT") or 8093),
                         _on(env.get("WEB_QUOTE_ENABLED")), int(env.get("WEB_QUOTE_PER_IP_HOUR") or 10),
                         int(env.get("WEB_QUOTE_PER_DAY") or 300), affiliate_id,
                         _on(env.get("WEB_PUSH_ENABLED")), str(env.get("WEB_PUSH_PUBLIC_KEY") or ""),
                         str(env.get("WEB_PUSH_PRIVATE_KEY") or ""),
                         str(env.get("WEB_PUSH_SUBJECT") or "https://chondogiadung.id.vn"),
                         _on(env.get("WEB_SEARCH_ENABLED")), int(env.get("WEB_SEARCH_PER_IP_HOUR") or 20),
                         int(env.get("WEB_SEARCH_PER_DAY") or 300), _on(env.get("WEB_SEARCH_TIKTOK_ENABLED")),
                         str(env.get("ACCESSTRADE_API_KEY") or ""), _on(env.get("WEB_VOUCHER_FEED_ENABLED")),
                         _on(env.get("WEB_VOUCHER_PUSH_ENABLED")), str(env.get("WEB_OUTFIT") or "1") != "0")

    @property
    def voucher_push_on(self) -> bool:
        return self.voucher_feed and self.voucher_push and bool(self.push_public) and bool(self.push_private)


@dataclass(frozen=True)
class Session:
    user_id: int
    channel: str  # telegram | zalo | web_google


class WebStore:
    """Phiên, link đăng nhập một lần, ID khách Google, hộp thư web (mã update)."""

    def __init__(self, repo: TrackingRepository):
        self.repo = repo

    def migrate(self) -> None:
        with self.repo.connect() as conn:
            conn.executescript(SCHEMA + tg_login.SCHEMA)

    # --- Danh tính ------------------------------------------------------------
    def google_identity(self, sub: str, now: datetime, name: str | None = None) -> int:
        """ID nội bộ âm của khách Google (tạo nếu chưa có). Cấp số cùng dải với Zalo (MIN − 1); hai tiến trình cùng
        cấp một số thì UNIQUE chặn, thử lại."""
        for _ in range(5):
            with self.repo.connect() as conn:
                row = conn.execute("SELECT internal_user_id FROM channel_identities WHERE channel = ? AND external_id = ?",
                                   (GOOGLE, sub)).fetchone()
                if row is not None:
                    if name:  # khách đổi tên Google thì cập nhật theo lần đăng nhập mới nhất
                        conn.execute("UPDATE channel_identities SET display_name = ? WHERE internal_user_id = ? "
                                     "AND display_name IS NOT ?", (name, row[0], name))
                    return int(row[0])
                internal = int(conn.execute(
                    "SELECT COALESCE(MIN(internal_user_id), 0) - 1 FROM channel_identities").fetchone()[0])
                try:
                    conn.execute("INSERT INTO channel_identities (internal_user_id, channel, external_id, display_name, "
                                 "created_at) VALUES (?, ?, ?, ?, ?)", (internal, GOOGLE, sub, name, _stamp(now)))
                    return internal
                except sqlite3.IntegrityError:
                    continue
        raise RuntimeError("không cấp được ID khách web")

    def channel_of(self, user_id: int) -> str | None:
        if user_id > 0:
            return "telegram"
        with self.repo.connect() as conn:
            row = conn.execute("SELECT channel FROM channel_identities WHERE internal_user_id = ?", (user_id,)).fetchone()
        return None if row is None else str(row[0])

    # --- Phiên ------------------------------------------------------------------
    def open_session(self, user_id: int, channel: str, now: datetime) -> tuple[str, datetime]:
        token = secrets.token_urlsafe(32)
        expires = now + timedelta(days=SESSION_DAYS)
        with self.repo.connect() as conn:
            conn.execute("INSERT INTO web_sessions (token_sha, user_id, channel, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                         (_sha(token), user_id, channel, _stamp(now), _stamp(expires)))
        return token, expires

    def session(self, token: str | None, now: datetime) -> Session | None:
        if not token or len(token) > 100:
            return None
        with self.repo.connect() as conn:
            row = conn.execute("SELECT user_id, channel FROM web_sessions WHERE token_sha = ? AND revoked_at IS NULL "
                               "AND expires_at > ?", (_sha(token), _stamp(now))).fetchone()
        return None if row is None else Session(int(row["user_id"]), str(row["channel"]))

    def close_session(self, token: str, now: datetime) -> None:
        with self.repo.connect() as conn:
            conn.execute("UPDATE web_sessions SET revoked_at = ? WHERE token_sha = ? AND revoked_at IS NULL",
                         (_stamp(now), _sha(token)))

    # --- Link đăng nhập một lần (bot Zalo gửi) -------------------------------------
    def issue_login_token(self, user_id: int, channel: str, now: datetime) -> str:
        token = secrets.token_urlsafe(24)
        with self.repo.connect() as conn:
            conn.execute("INSERT INTO web_login_tokens (token_sha, user_id, channel, created_at, expires_at) "
                         "VALUES (?, ?, ?, ?, ?)",
                         (_sha(token), user_id, channel, _stamp(now), _stamp(now + timedelta(minutes=LOGIN_TOKEN_MINUTES))))
        return token

    def use_login_token(self, token: str, now: datetime) -> Session | None:
        """Dùng đúng một lần, trong hạn. UPDATE có điều kiện: hai lần bấm cùng lúc thì chỉ một lần thành công."""
        if not token or len(token) > 100:
            return None
        with self.repo.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT id, user_id, channel FROM web_login_tokens WHERE token_sha = ? AND used_at IS NULL "
                               "AND expires_at > ?", (_sha(token), _stamp(now))).fetchone()
            if row is None:
                return None
            conn.execute("UPDATE web_login_tokens SET used_at = ? WHERE id = ?", (_stamp(now), row["id"]))
        return Session(int(row["user_id"]), str(row["channel"]))

    # --- Mã update cho lõi -------------------------------------------------------
    def next_update_id(self, user_id: int, kind: str, now: datetime) -> int:
        with self.repo.connect() as conn:
            cursor = conn.execute("INSERT INTO web_inbox (user_id, kind, created_at) VALUES (?, ?, ?)",
                                  (user_id, kind, _stamp(now)))
            return -(UPDATE_BASE + int(cursor.lastrowid))

    # --- Câu trả lời làm nền (PLAN-242) -------------------------------------------
    def last_event_id(self) -> int:
        with self.repo.connect() as conn:
            return int(conn.execute("SELECT COALESCE(MAX(id), 0) FROM admin_notifications").fetchone()[0])

    def take_deferred(self, user_id: int, after_id: int) -> dict | None:
        """Thẻ vừa xếp hàng cho khách này sau `after_id` (link TikTok, mẫu rẻ hơn): trả về trang và ghi 'sent' để
        Telegram / Zalo / mục Thông báo không gửi lại. Bot đã kịp lấy gửi thì trang vẫn hiện thẻ."""
        marks = ", ".join("?" for _ in DEFERRED_EVENTS)
        with self.repo.connect() as conn:
            row = conn.execute(
                "SELECT id, message_html, reply_markup_json FROM admin_notifications WHERE id > ? AND chat_id = ? "
                f"AND audience = 'customer' AND event_type IN ({marks}) ORDER BY id DESC LIMIT 1",
                (after_id, user_id, *DEFERRED_EVENTS)).fetchone()
            if row is None:
                return None
            conn.execute("UPDATE admin_notifications SET status = 'sent', sent_at = ? WHERE id = ? "
                         "AND status IN ('pending', 'retry')", (_stamp(datetime.now(timezone.utc)), row["id"]))
        markup = json.loads(row["reply_markup_json"]) if row["reply_markup_json"] else None
        return {"html": clean_html(row["message_html"]), "buttons": web_buttons(markup), "toast": None,
                "alert": False, "replace": False}

    # --- Thông báo cho khách Google ---------------------------------------------
    def take_notices(self, user_id: int, limit: int = 20) -> list[dict]:
        """Tin bot xếp cho khách web (chỉ khách Google: Telegram / Zalo nhận trong app). Đọc xong ghi 'sent'."""
        with self.repo.connect() as conn:
            rows = conn.execute(
                "SELECT id, message_html, created_at FROM admin_notifications WHERE audience = 'customer' AND chat_id = ? "
                "AND status IN ('pending', 'retry') ORDER BY id LIMIT ?", (user_id, limit)).fetchall()
            if rows:
                marks = ", ".join("?" for _ in rows)
                conn.execute(f"UPDATE admin_notifications SET status = 'sent', sent_at = ? WHERE id IN ({marks})",
                             (_stamp(datetime.now(timezone.utc)), *[r["id"] for r in rows]))
        return [{"html": clean_html(r["message_html"]), "at": r["created_at"]} for r in rows]


# --- Kiểm tra đăng nhập --------------------------------------------------------------
def telegram_login(data: dict, bot_token: str, now: float | None = None) -> int | None:
    """Nút đăng nhập Telegram: băm HMAC theo tài liệu Telegram (khoá = SHA256(token bot)). Đúng thì trả ID Telegram."""
    if not bot_token or not isinstance(data, dict):
        return None
    given = str(data.get("hash") or "")
    fields = {k: str(v) for k, v in data.items() if k != "hash" and v is not None and k in
              ("id", "first_name", "last_name", "username", "photo_url", "auth_date")}
    check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    expected = hmac.new(hashlib.sha256(bot_token.encode()).digest(), check.encode(), hashlib.sha256).hexdigest()
    if not given or not hmac.compare_digest(expected, given):
        return None
    try:
        user_id, auth_date = int(fields["id"]), int(fields["auth_date"])
    except (KeyError, ValueError):
        return None
    if user_id <= 0 or (now or time.time()) - auth_date > TELEGRAM_MAX_AGE:
        return None
    return user_id


GoogleVerify = Callable[[str, str], dict]


def _google_verify(credential: str, client_id: str) -> dict:
    return id_token.verify_oauth2_token(credential, google_requests.Request(), client_id)


class GoogleUser(NamedTuple):
    sub: str
    name: str | None  # tên hiển thị Google, chỉ để admin dễ nhận ra khách (như tên Zalo); không lấy email / ảnh


def _clean_name(value) -> str | None:
    name = " ".join(str(value or "").split())
    name = "".join(ch for ch in name if ch.isprintable())[:80]
    return name or None


def google_login(credential: str, client_id: str, verify: GoogleVerify = _google_verify) -> GoogleUser | None:
    """ID token của nút Google (Google Identity Services): kiểm chữ ký, hạn, aud = Client ID. Trả `sub` + tên."""
    if not client_id or not credential or len(credential) > 4096:
        return None
    try:
        info = verify(credential, client_id)
    except Exception as exc:  # chữ ký sai, hết hạn, sai aud, mạng
        logger.info("[Web] google login bị từ chối: %s", type(exc).__name__)
        return None
    if info.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        return None
    sub = str(info.get("sub") or "")
    return GoogleUser(sub, _clean_name(info.get("name"))) if re.fullmatch(r"\d{1,40}", sub) else None


# --- Vẽ BotReply cho web ---------------------------------------------------------------------
ALLOWED_TAGS = re.compile(r"&lt;(/?)(b|strong|i|em|u|s|code|pre|blockquote)&gt;")
LINK_TAG = re.compile(r'&lt;a href=&quot;(https://[^&\s]+?)&quot;&gt;(.*?)&lt;/a&gt;', re.S)


def clean_html(text: str) -> str:
    """HTML kiểu Telegram → HTML an toàn cho web: thoát hết rồi chỉ mở lại vài thẻ định dạng và link https."""
    safe = html.escape(html.unescape(text or ""), quote=True)
    safe = ALLOWED_TAGS.sub(lambda m: f"<{m.group(1)}{m.group(2)}>", safe)
    safe = LINK_TAG.sub(lambda m: f'<a href="{m.group(1)}" target="_blank" rel="noopener nofollow">{m.group(2)}</a>', safe)
    return safe.replace("\n", "<br>")


def web_buttons(markup: dict | None) -> list[list[dict]]:
    """Nút như bot Telegram vẽ (BotReply.markup: link an toàn thành nút link). Nút gọi lại chỉ giữ loại của khách
    («u:…»); nút admin / kênh khác không chạy từ web nên bỏ."""
    buttons = []
    for row in (markup or {}).get("inline_keyboard") or []:
        line = [{"text": b["text"], "url": b["url"]} if "url" in b else {"text": b["text"], "data": b["callback_data"]}
                for b in row if "url" in b or str(b.get("callback_data") or "").startswith("u:")]
        if line:
            buttons.append(line)
    return buttons


def reply_json(reply: BotReply) -> dict:
    return {
        "html": clean_html(reply.text) if reply.text else "",
        "buttons": web_buttons(reply.markup()),
        "toast": reply.toast,
        "alert": reply.show_alert,
        "replace": reply.edit_message_id is not None,
    }


# --- Ứng dụng HTTP -------------------------------------------------------------------------------
class RateLimit:
    def __init__(self, per_minute: int = PER_MINUTE):
        self.per_minute = per_minute
        self.hits: dict[str, list[float]] = {}
        self.lock = threading.Lock()

    def ok(self, key: str, now: float | None = None) -> bool:
        moment = now or time.monotonic()
        with self.lock:
            recent = [t for t in self.hits.get(key, []) if moment - t < 60]
            if len(recent) >= self.per_minute:
                self.hits[key] = recent
                return False
            recent.append(moment)
            self.hits[key] = recent
            if len(self.hits) > 5000:
                self.hits = {k: v for k, v in self.hits.items() if v and moment - v[-1] < 60}
            return True


class QuoteGate:
    """Bộ nhớ báo giá + giới hạn lượt gọi nguồn cho /kiem-tra. Giữ trong RAM: restart thì đếm lại từ đầu."""

    def __init__(self, per_ip_hour: int, per_day: int, per_min: int = 0, ttl: int = QUOTE_CACHE_SEC):
        self.per_ip_hour, self.per_day, self.per_min, self.ttl = per_ip_hour, per_day, per_min, ttl
        self.minute: list[float] = []
        self.ips: dict[str, list[float]] = {}
        self.day: tuple[str, int] = ("", 0)
        self.cache: dict[str, tuple[float, int, dict]] = {}
        self.lock = threading.Lock()

    def cached(self, key: str, now: float) -> tuple[int, dict] | None:
        with self.lock:
            hit = self.cache.get(key)
            return None if hit is None or hit[0] < now else (hit[1], hit[2])

    def remember(self, keys: list[str], status: int, body: dict, now: float, ttl: int | None = None) -> None:
        ttl = ttl or (self.ttl if status == 200 else QUOTE_FAIL_CACHE_SEC)
        with self.lock:
            if len(self.cache) > 5000:
                self.cache = {k: v for k, v in self.cache.items() if v[0] >= now}
            for key in keys:
                self.cache[key] = (now + ttl, status, body)

    def take(self, ip: str, now: float, today: str) -> str | None:
        """Giành một lượt gọi nguồn; hết lượt thì trả lý do ('ip' | 'day')."""
        with self.lock:
            day, used = self.day if self.day[0] == today else (today, 0)
            if used >= self.per_day:
                return "day"
            if self.per_min:
                self.minute = [t for t in self.minute if now - t < 60]
                if len(self.minute) >= self.per_min:
                    return "busy"
            recent = [t for t in self.ips.get(ip, []) if now - t < 3600]
            if len(recent) >= self.per_ip_hour:
                self.ips[ip] = recent
                return "ip"
            recent.append(now)
            self.ips[ip] = recent
            self.day = (day, used + 1)
            if self.per_min:
                self.minute.append(now)
            if len(self.ips) > 20000:
                self.ips = {k: v for k, v in self.ips.items() if v and now - v[-1] < 3600}
            return None


def create_app(config: WebConfig, store: WebStore, service, wallet, google_verify: GoogleVerify = _google_verify,
               clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc), push: PushStore | None = None,
               market=None, tiktok=None, topics: TopicStore | None = None, stylist: Stylist | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    limit = RateLimit()
    # Việc nền của lõi chạy ngay trong lượt gọi (ở luồng riêng của lượt đó) để thẻ link TikTok về thẳng trang.
    service.tiktok_runner = lambda job: job()
    gate = QuoteGate(config.quote_per_ip_hour, config.quote_per_day)
    market = market or MarketSearchClient(service.settings.api_key)
    if tiktok is None and config.search_tiktok and config.accesstrade_key:
        tiktok = AccessTradeClient(config.accesstrade_key)
    finder = QuoteGate(config.search_per_ip_hour, config.search_per_day, SEARCH_PER_MIN, SEARCH_CACHE_SEC)
    vouchers_cache: dict = {}
    styles_gate = QuoteGate(30, 1000)

    def guard(secret: str | None) -> None:
        if not config.secret or not secret or not hmac.compare_digest(config.secret, secret):
            raise HTTPException(status_code=403)
        if not config.enabled:
            raise HTTPException(status_code=503, detail="closed")

    def need(token: str | None) -> Session:
        found = store.session(token, clock())
        if found is None:
            raise HTTPException(status_code=401)
        return found

    def welcome(user_id: int, username: str | None) -> None:
        """Khách mới vào lần đầu qua web: tin «🆕 Người dùng mới · 🌐 Web» như bot báo khi khách bấm /start."""
        if service.admin_notifier:
            service.admin_notifier.notify_new_user(user_id, username, source="web")

    def invited(user_id: int, body: dict) -> str | None:
        """Khách bấm link mời của bạn bè rồi mới đăng nhập: gắn mã ngay lúc này, trước khi có link mua đầu tiên.
        Lỗi ở đây không được chặn đăng nhập (None: web giữ mã, lần đăng nhập sau gắn lại)."""
        code = referral.clean(body.get("invite"))
        if code is None or not service.settings.referral_enabled or not service.allowed(user_id):
            return None
        try:
            return service.accept_invite(user_id, code, clock())
        except sqlite3.Error:
            logger.exception("[Web] gắn mã mời thất bại")
            return None

    def opened(user_id: int, channel: str, body: dict) -> JSONResponse:
        token, expires = store.open_session(user_id, channel, clock())
        joined = invited(user_id, body)
        logger.info("[Web] đăng nhập kênh=%s mã mời=%s", channel, joined or "không")
        return JSONResponse({"session": token, "expires": _stamp(expires), "channel": channel, "invite": joined})

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "enabled": config.enabled}

    # PLAN-261: phần gọi Google (tải chứng chỉ, có thể chậm) và ghi SQLite (chờ khoá tới 15 giây) chạy ở luồng
    # riêng. Trước đây chạy thẳng trong vòng lặp sự kiện: một lần chậm là web ví đứng với mọi khách.
    def login_google(body: dict) -> JSONResponse:
        found = google_login(str(body.get("credential") or ""), config.google_client_id, google_verify)
        if found is None:
            raise HTTPException(status_code=401)
        user_id = store.google_identity(found.sub, clock(), found.name)
        if service.repo.get_user(user_id) is None:  # khách Google lần đầu: ghi sổ khách + báo admin như /start
            service.repo.upsert_user(user_id, None)
            welcome(user_id, None)
        return opened(user_id, GOOGLE, body)

    def login_telegram(body: dict) -> JSONResponse:
        user_id = telegram_login(body, config.telegram_bot_token)
        if user_id is None:
            raise HTTPException(status_code=401)
        username = body.get("username") if isinstance(body.get("username"), str) else None
        if service.repo.upsert_user(user_id, username):
            welcome(user_id, username)
        return opened(user_id, "telegram", body)

    def telegram_app(body: dict, ip: str) -> JSONResponse:
        """PLAN-290: {step: start} xin link / QR mở app Telegram; {step: wait, wait: khoá} hỏi khách đã đồng ý chưa."""
        if body.get("step") == "start":
            bot_name = service.settings.bot_username
            if not bot_name or not config.telegram_bot_token:
                raise HTTPException(status_code=503)
            if not limit.ok("tglogin:" + ip[:64]):
                raise HTTPException(status_code=429)
            with service.repo.connect() as conn:
                code, wait, number = tg_login.start(conn, str(body.get("agent") or "")[:400], clock())
            url = start_links.login(f"https://t.me/{bot_name}", code)
            return JSONResponse({"url": url, "qr": tg_login.qr_svg(url), "wait": wait, "number": number,
                                 "seconds": tg_login.MINUTES * 60})
        with service.repo.connect() as conn:
            state, user_id = tg_login.take(conn, str(body.get("wait") or ""), clock())
        return opened(user_id, "telegram", body) if user_id is not None else JSONResponse({"state": state})

    def login_link(body: dict) -> JSONResponse:
        found = store.use_login_token(str(body.get("token") or ""), clock())
        if found is None:
            raise HTTPException(status_code=401)
        return opened(found.user_id, found.channel, body)

    @app.post("/auth/google")
    async def auth_google(request: Request, x_web_secret: str | None = Header(None)):
        guard(x_web_secret)
        return await run_in_threadpool(login_google, await _json_body(request))

    @app.post("/auth/telegram")
    async def auth_telegram(request: Request, x_web_secret: str | None = Header(None)):
        guard(x_web_secret)
        return await run_in_threadpool(login_telegram, await _json_body(request))

    @app.post("/auth/telegram-app")
    async def auth_telegram_app(request: Request, x_web_secret: str | None = Header(None), x_client_ip: str | None = Header(None)):
        guard(x_web_secret)
        return await run_in_threadpool(telegram_app, await _json_body(request), x_client_ip or "?")

    @app.post("/auth/link")
    async def auth_link(request: Request, x_web_secret: str | None = Header(None)):
        guard(x_web_secret)
        return await run_in_threadpool(login_link, await _json_body(request))

    @app.post("/auth/logout")
    def auth_logout(x_web_secret: str | None = Header(None), x_session: str | None = Header(None)):
        guard(x_web_secret)
        if x_session:
            store.close_session(x_session, clock())
        return {"ok": True}

    @app.get("/me")
    def me(x_web_secret: str | None = Header(None), x_session: str | None = Header(None)):
        guard(x_web_secret)
        who = need(x_session)
        settings = wallet.settings()
        balance = wallet.balance(who.user_id)
        bank = wallet.bank(who.user_id) if settings.enabled else None
        open_request = wallet.open_request(who.user_id) if settings.enabled else None
        entries = [{"item": str(e["item_name"] or "")[:120], "status": e["status"], "cashback": int(e["cashback_vnd"] or 0),
                    "at": e["purchase_time"] or e["created_at"]} for e in wallet.entries(who.user_id, limit=20)]
        return {
            "channel": who.channel,
            "wallet": {"enabled": settings.enabled, "min_withdraw": settings.min_withdraw_vnd,
                       "pending": balance.pending_vnd, "held": balance.held_vnd, "withdrawable": balance.withdrawable_vnd,
                       "requested": balance.requested_vnd, "paid": balance.paid_vnd},
            "bank": None if bank is None else {"name": bank.bank_name, "masked": bank.masked},
            "open_request": None if open_request is None else {"amount": int(open_request["amount_vnd"]),
                                                                "status": open_request["status"]},
            "entries": entries,
            "notices": store.take_notices(who.user_id) if who.channel == GOOGLE else [],
            # Thông báo đẩy chỉ cho khách Google (Telegram / Zalo đã nhận tin trong app).
            "push_key": config.push_public if push is not None and config.push_on and who.channel == GOOGLE else "",
        }

    @app.post("/bot")
    async def bot(request: Request, x_web_secret: str | None = Header(None), x_session: str | None = Header(None)):
        """Một thao tác như khách bấm / gõ trong bot: {"text": "..."} hoặc {"data": "u:..."}."""
        guard(x_web_secret)
        body = await _json_body(request)
        # Cả thao tác chạy ở luồng riêng: gọi nguồn giá / RioHub mất nhiều giây, và mọi lần ghi SQLite có thể chờ
        # khoá tới 15 giây lúc bot Telegram đang cập nhật sổ (PLAN-261: trước đây vài lần ghi chạy thẳng trong
        # vòng lặp sự kiện).
        return await run_in_threadpool(act, x_session, body)

    def act(x_session: str | None, body: dict):
        who = need(x_session)
        if not limit.ok(str(who.user_id)):
            raise HTTPException(status_code=429)
        text, data = body.get("text"), body.get("data")
        now = clock()
        before = store.last_event_id()
        if isinstance(data, str) and data.startswith(tg_login.CALLBACK):
            raise HTTPException(status_code=400)  # duyệt đăng nhập chỉ bấm được trong app Telegram
        if isinstance(data, str) and data.startswith("u:") and len(data.encode()) <= 64:
            update_id = store.next_update_id(who.user_id, "callback", now)
            update = {"update_id": update_id, "callback_query": {
                "id": f"web{-update_id}", "data": data, "from": {"id": who.user_id},
                "message": {"chat": {"id": who.user_id, "type": "private"}}}}
            result = service.handle_update(update)
        elif isinstance(text, str) and text.strip():
            update_id = store.next_update_id(who.user_id, "text", now)
            reply = service.handle_text(who.user_id, None, text.strip()[:MAX_TEXT], update_id, now=now, admin_ok=False)
            result = (who.user_id, reply)
        else:
            raise HTTPException(status_code=400)
        # Như Telegram / Zalo: câu trả lời tới tay khách ngay trong trang → ghi đã giao, báo admin «Đã gửi link».
        service.repo.mark_delivered(update_id)
        if service.admin_notifier:
            service.admin_notifier.notify_link_sent(update_id)
        deferred = store.take_deferred(who.user_id, before)
        if deferred is not None:
            return deferred
        if result is None:
            return {"html": "", "buttons": [], "toast": None}
        return reply_json(result[1])

    # Trang Rút tiền / Đơn hàng / Hỗ trợ / Điều khoản: web tự vẽ, không qua tin nhắn bot.
    app.include_router(web_wallet.routes(web_wallet.WalletPages(service, clean_html), guard=guard, need=need, limit=limit,
                                         clock=clock, read_body=_json_body, next_update_id=store.next_update_id))

    @app.post("/push/subscribe")
    async def push_subscribe(request: Request, x_web_secret: str | None = Header(None), x_session: str | None = Header(None)):
        """PLAN-237: lưu đăng ký Web Push của trình duyệt (chỉ khách Google, chỉ máy chủ đẩy quen biết)."""
        guard(x_web_secret)
        who = need(x_session)
        if push is None or not config.push_on:
            return JSONResponse({"error": "closed"}, status_code=503)
        if who.channel != GOOGLE:
            return JSONResponse({"error": "channel"}, status_code=409)
        body = await _json_body(request)
        endpoint = str(body.get("endpoint") or "")
        keys = body.get("keys") if isinstance(body.get("keys"), dict) else {}
        p256dh, auth = str(keys.get("p256dh") or ""), str(keys.get("auth") or "")
        if not endpoint_ok(endpoint) or not B64URL.fullmatch(p256dh) or not B64URL.fullmatch(auth):
            raise HTTPException(status_code=400)
        push.subscribe(who.user_id, endpoint, p256dh, auth, clock())
        logger.info("[Web] bật thông báo đẩy")
        return {"ok": True}

    @app.post("/push/unsubscribe")
    async def push_unsubscribe(request: Request, x_web_secret: str | None = Header(None), x_session: str | None = Header(None)):
        guard(x_web_secret)
        who = need(x_session)
        body = await _json_body(request)
        if push is not None:
            push.unsubscribe(who.user_id, str(body.get("endpoint") or "")[:1024], clock())
        return {"ok": True}

    def shared(secret: str | None) -> None:
        """Trang công khai (không phiên): chỉ cần khoá chung của máy chủ Next."""
        if not config.secret or not secret or not hmac.compare_digest(config.secret, secret):
            raise HTTPException(status_code=403)

    @app.get("/vouchers")
    def vouchers(x_web_secret: str | None = Header(None)):
        """PLAN-240: bài kênh ZT báo mã 24 giờ qua (chữ + link Shopee đã gắn affiliate) cho khu «Mã mới»."""
        shared(x_web_secret)
        if not config.voucher_feed:
            return JSONResponse({"error": "closed"}, status_code=503)
        tick = time.monotonic()
        if vouchers_cache.get("until", 0) < tick:
            with service.repo.connect() as conn:
                vouchers_cache.update(items=voucher_feed(conn, clock()), until=tick + VOUCHER_CACHE_SEC)
        push_key = config.push_public if topics is not None and config.voucher_push_on else ""
        return {"items": vouchers_cache["items"], "push_key": push_key}

    @app.get("/voucher-photo/{post_id}")
    def voucher_photo(post_id: int, x_web_secret: str | None = Header(None)):
        """PLAN-240: ảnh bài mã (WebP nhỏ sale_relay đã giữ)."""
        shared(x_web_secret)
        file = voucher_photos.path_of(post_id) if config.voucher_feed and 0 < post_id < 10**12 else None
        if file is None or not file.is_file():
            raise HTTPException(status_code=404)
        return FileResponse(file, media_type="image/webp", headers={"cache-control": "public, max-age=86400"})

    def topic_body(body: dict) -> tuple[str, str, str]:
        endpoint = str(body.get("endpoint") or "")[:1024]
        keys = body.get("keys") if isinstance(body.get("keys"), dict) else {}
        return endpoint, str(keys.get("p256dh") or ""), str(keys.get("auth") or "")

    @app.post("/push/topic")
    async def push_topic(request: Request, x_web_secret: str | None = Header(None), x_client_ip: str | None = Header(None)):
        """PLAN-240: bật / tắt / hỏi báo mã của một trình duyệt. {action: on|off|status, endpoint, keys}.
        Chỉ lưu endpoint + khoá (không gắn người dùng); chỉ máy chủ đẩy quen biết."""
        shared(x_web_secret)
        if topics is None or not config.voucher_push_on:
            return JSONResponse({"error": "closed"}, status_code=503)
        if not limit.ok("topic:" + (x_client_ip or "?")[:64]):
            return JSONResponse({"error": "busy"}, status_code=429)
        body = await _json_body(request)
        action = body.get("action")
        endpoint, p256dh, auth = topic_body(body)
        if not endpoint_ok(endpoint):
            raise HTTPException(status_code=400)
        if action == "status":
            return {"on": topics.has(endpoint)}
        if action == "off":
            topics.unsubscribe(endpoint, clock())
            return {"ok": True, "on": False}
        if action != "on" or not B64URL.fullmatch(p256dh) or not B64URL.fullmatch(auth):
            raise HTTPException(status_code=400)
        topics.subscribe(endpoint, p256dh, auth, clock())
        logger.info("[Web] bật báo mã")
        return {"ok": True, "on": True}

    @app.post("/search")
    def search(body: dict, x_web_secret: str | None = Header(None), x_client_ip: str | None = Header(None)):
        """PLAN-238: tìm món Shopee theo chữ cho ô tìm kiếm web: AddLiveTag Market Search + giá hôm nay (như bot quét
        deal, không gọi thẳng Shopee). Chỉ xem: bấm món → /kiem-tra báo giá + hoàn."""
        if not config.secret or not x_web_secret or not hmac.compare_digest(config.secret, x_web_secret):
            raise HTTPException(status_code=403)
        if not config.search_enabled:
            return JSONResponse({"error": "closed"}, status_code=503)
        q = " ".join(str(body.get("q") or "")[:200].split())[:60].lower()
        if len(q) < 2:
            return JSONResponse({"error": "short"}, status_code=400)
        if parse_shopee_target(q) is not None:
            return {"link": True, "items": [], "tiktok": []}
        tick = time.monotonic()
        hit = finder.cached("q:" + q, tick)
        if hit is not None:
            return JSONResponse(hit[1], status_code=hit[0])
        busy = finder.take((x_client_ip or "?")[:64], tick, clock().strftime("%Y-%m-%d"))
        if busy:
            logger.info("[Web] tìm kiếm hết lượt (%s)", busy)
            return JSONResponse({"error": "limit", "scope": busy}, status_code=429)
        items: list[dict] | None
        try:
            items = search_market(q, market, service.price_history)
        except Exception as exc:  # nguồn lỗi / hết lượt
            logger.warning("[Web] tìm kiếm lỗi: %s", type(exc).__name__)
            items = None
        tiktok_items: list[dict] = []
        if tiktok is not None:
            try:
                tiktok_items = [r for r in tiktok.tiktok_search(q, SEARCH_MAX) if r["in_stock"] and r["image"]
                                and r["sold"] >= OUTFIT_MIN_SOLD][:SEARCH_MAX]
                tiktok_items.sort(key=lambda r: side_item(q, r["name"]))
            except Exception as exc:  # AccessTrade lỗi: vẫn trả phần Shopee
                logger.warning("[Web] tìm TikTok lỗi: %s", type(exc).__name__)
        if items is None and not tiktok_items:
            return JSONResponse({"error": "source"}, status_code=502)
        items = items or []
        result = {"link": False, "items": items, "tiktok": tiktok_items}
        # Ra ít món (nguồn chập chờn?): chỉ nhớ ngắn, lượt sau tìm lại.
        thin = len(items) < SEARCH_FEW or (tiktok is not None and len(tiktok_items) < SEARCH_FEW)
        finder.remember(["q:" + q], 200, result, tick, ttl=SEARCH_FEW_CACHE_SEC if thin else None)
        logger.info("[Web] tìm kiếm ra %d món Shopee, %d món TikTok", len(items), len(tiktok_items))
        return result

    @app.post("/outfit")
    def outfit(body: dict, x_web_secret: str | None = Header(None), x_client_ip: str | None = Header(None)):
        """PLAN-252 «Phối với món này»: {key, lan} hỏi lại món đã biết; máy chủ web gửi thêm {name, price, image} cho món
        mới (trình duyệt của khách không gửi thẳng được). Không phải đồ mặc → sets rỗng, web ẩn mục."""
        if not config.secret or not x_web_secret or not hmac.compare_digest(config.secret, x_web_secret):
            raise HTTPException(status_code=403)
        if stylist is None or not config.outfit_enabled:
            return JSONResponse({"error": "closed"}, status_code=503)
        key, name = str(body.get("key") or ""), " ".join(str(body.get("name") or "").split())[:200]
        seed = body.get("lan") if isinstance(body.get("lan"), int) else 0
        if not OUTFIT_KEY.fullmatch(key) or not 0 <= seed <= 50:
            return JSONResponse({"error": "bad"}, status_code=400)
        if name:
            if stylist.known(key) is None and styles_gate.take((x_client_ip or "?")[:64], time.monotonic(),
                                                               clock().strftime("%Y-%m-%d")):
                return JSONResponse({"error": "limit"}, status_code=429)
            item = {"item_id": int(key[1:]), "name": name, "price": _vnd(body.get("price")), "image": str(body.get("image") or "")[:500]}
            tag = stylist.learn(key, item, clock())
        else:
            found = stylist.known(key)
            if found is None:
                return JSONResponse({"error": "not_found"}, status_code=404)
            item, tag = found[0], found[1]
        if tag is None:
            return {"sets": []}
        return {"sets": stylist.outfits(key, item, tag, seed), "kind": tag.kind, "gender": tag.gender}

    @app.post("/quote-tiktok")
    def quote_tiktok(body: dict, x_web_secret: str | None = Header(None), x_client_ip: str | None = Header(None)):
        """PLAN-238: báo giá món TikTok Shop cho /kiem-tra: RioHub `/products` (chỉ đọc, RioHub đệm 24 giờ) + cùng cách
        tính hoàn của bot (giá thấp nhất × % hoa hồng, chính sách mức thấp nhất). Không tạo link, không ghi sổ."""
        if not config.secret or not x_web_secret or not hmac.compare_digest(config.secret, x_web_secret):
            raise HTTPException(status_code=403)
        if not config.quote_enabled or not service.tiktok_open():
            return JSONResponse({"error": "closed"}, status_code=503)
        pid = str(body.get("id") or "")
        if not pid.isdigit() or not 10 <= len(pid) <= 25:
            return JSONResponse({"error": "bad_id"}, status_code=400)
        key, tick, moment = "t:" + pid, time.monotonic(), clock()
        hit = gate.cached(key, tick)
        if hit is not None:
            return JSONResponse(hit[1], status_code=hit[0])
        busy = gate.take((x_client_ip or "?")[:64], tick, moment.strftime("%Y-%m-%d"))
        if busy:
            return JSONResponse({"error": "limit", "scope": busy}, status_code=429)
        try:
            products, _missing = service.riohub.get_products([pid])
        except Exception as exc:  # RioHub lỗi: web quay về nút mở bot
            logger.warning("[Web] báo giá TikTok lỗi: %s", type(exc).__name__)
            return JSONResponse({"error": "source"}, status_code=502)
        product = next((p for p in products if product_id_of(p) == pid), None)
        prices = price_range_vnd(product) if product else None
        rate_bps = commission_rate_bps(product) if product else None
        name = product_title(product) if product else None
        if not prices or rate_bps is None or not name:
            result = {"error": "not_found"}
            gate.remember([key], 404, result, tick)
            return JSONResponse(result, status_code=404)
        price = prices[0]  # khoảng giá: báo theo mức thấp, như bot (PLAN-085 A4)
        priced = cashback_for(price * rate_bps // 10_000, service._resolve_for(None, moment))
        image = str(product_image(product) or "")
        result = {"id": pid, "name": name[:300], "price": price, "cashback": max(0, int(priced.cashback_vnd or 0)),
                  "image": image if image.startswith("https://") and '"' not in image else ""}
        gate.remember([key], 200, result, tick)
        return result

    @app.get("/tiktok-app/{code}")
    def tiktok_app_link(code: str, x_web_secret: str | None = Header(None)):
        """PLAN-283: trang /tiktok/mua/<mã> hỏi link mở app + link thường của một link TikTok."""
        if not config.secret or not x_web_secret or not hmac.compare_digest(config.secret, x_web_secret):
            raise HTTPException(status_code=403)
        found = tiktok_app.targets(service.repo, code)
        return JSONResponse(found or {"error": "not_found"}, status_code=200 if found else 404)

    @app.post("/quote")
    def quote(body: dict, x_web_secret: str | None = Header(None), x_client_ip: str | None = Header(None)):
        """Báo giá món Shopee cho /kiem-tra: cùng nguồn và cùng chính sách bot (mức hạng thấp nhất). Chỉ xem: không tạo
        link, không sub_id khách, không ghi sổ link. Nút «Mua có hoàn» trên web vẫn dẫn vào bot / ví."""
        if not config.secret or not x_web_secret or not hmac.compare_digest(config.secret, x_web_secret):
            raise HTTPException(status_code=403)
        if not config.quote_enabled:
            return JSONResponse({"error": "closed"}, status_code=503)
        url = str(body.get("url") or "")[:MAX_TEXT].strip()
        target = parse_shopee_target(url)
        if target is None:
            return JSONResponse({"error": "not_shopee"}, status_code=400)
        key = f"i:{target.shop_id}:{target.item_id}" if target.item_id else f"u:{target.short_url or target.original_url}"
        moment, tick = clock(), time.monotonic()
        state: dict = {"target": target}

        def direct() -> dict:
            """Link «Mua luôn, không nhận hoàn tiền» khi không báo được giá: khách không đăng nhập vẫn mua được."""
            known = state["target"]
            ids = (known.shop_id, known.item_id) if known.shop_id and known.item_id else product_ids(state.get("payload"))
            try:
                return {"buy_url": build_an_redir(canonical_product_url(*ids), config.affiliate_id, CHECK_SUB_ID)} if ids else {}
            except ValueError:
                return {}

        hit = gate.cached(key, tick)
        if hit is not None:
            return JSONResponse(hit[1], status_code=hit[0])
        busy = gate.take((x_client_ip or "?")[:64], tick, moment.strftime("%Y-%m-%d"))
        if busy:
            logger.info("[Web] báo giá hết lượt (%s)", busy)
            return JSONResponse({"error": "limit", "scope": busy, **direct()}, status_code=429)
        deadline = tick + float(service.settings.product_quote_deadline_sec)
        try:
            found, _target, source = service.quote_link(target, moment, deadline, state)
            priced = cashback_for(found.sure_commission_vnd, service._resolve_for(None, moment))
        except ProductDataError as exc:
            logger.info("[Web] báo giá không được code=%s", exc.code)
            status, result = (404, {"error": "not_found"}) if exc.code == "not_found" else (502, {"error": "source"})
            result.update(direct())
            gate.remember([key], status, result, tick)
            return JSONResponse(result, status_code=status)
        except Exception as exc:  # chính sách / mạng: web quay về nút mở bot
            logger.warning("[Web] báo giá lỗi: %s", type(exc).__name__)
            return JSONResponse({"error": "source", **direct()}, status_code=502)
        product = f"https://shopee.vn/product/{found.shop_id}/{found.item_id}"
        try:
            buy = build_an_redir(product, config.affiliate_id, CHECK_SUB_ID)
        except ValueError:
            buy = product
        result = {"shop_id": found.shop_id, "item_id": found.item_id, "name": found.name[:300], "price": found.price_vnd,
                  "cashback": max(0, int(priced.cashback_vnd or 0)), "shop": found.shop_name or "", "source": source,
                  "price_day": dated_price(found, source) or "",
                  "buy_url": buy, "image": shopee_image(((state.get("payload") or {}).get("productInfo") or {}).get("imageUrl"))}
        gate.remember([key, f"i:{found.shop_id}:{found.item_id}"], 200, result, tick)
        return result

    return app


# Chữ đứng trước tên món thì món đó là đồ đi kèm: «Khay giấy lót nồi chiên», «Ốp lưng iPhone».
_SIDE_WORDS = frozenset("khay giấy lót ốp dây túi hộp vỉ miếng kệ nắp phụ kiện giá đỡ bao vỏ đế tấm cho".split())
_HEAD_WORDS = 3
_WORD = re.compile(r"[^\W_]+")
_BRACKETS = re.compile(r"[\[(【{][^\])】}]*[\])】}]")


def side_item(q: str, name: str) -> bool:
    """True khi `name` không phải chính món `q` (đồ đi kèm, món chỉ nhắc tới): tên hàng Việt để món chính ở đầu.
    Dùng để xếp xuống dưới, không bỏ món."""
    def plain(text: str) -> list[str]:
        marks = unicodedata.normalize("NFKD", text.lower().replace("đ", "d"))
        return _WORD.findall("".join(c for c in marks if not unicodedata.combining(c)))
    title = unicodedata.normalize("NFKC", _BRACKETS.sub(" ", name)).lower()
    want, words = plain(q), plain(title)
    for at in range(min(_HEAD_WORDS, len(words))):
        if want and words[at:at + len(want)] == want:
            return any(w in _SIDE_WORDS for w in _WORD.findall(title)[:at])
    return True


def search_market(q: str, market, history) -> list[dict]:
    """PLAN-238: AddLiveTag Market Search theo chữ, giá hôm nay từ lịch sử giá khi có. Món thiếu lịch sử giá (nguồn
    chập chờn / chưa theo dõi) dùng giá thấp nhất trong kết quả tìm, không bỏ món. Bỏ món hết hàng, < 4,5★, bán < 30."""
    products: dict[int, dict] = {}
    for product in market.top(q, limit=SEARCH_LIMIT):
        try:
            products.setdefault(int(product.get("itemId")), product)
        except (TypeError, ValueError):
            continue
    if not products:
        return []
    try:
        stats = history.stats(sorted(products), days=30)
    except PriceWatchError as exc:
        logger.info("[Web] tìm kiếm: lịch sử giá lỗi %s, dùng giá trong kết quả tìm", exc)
        stats = {}
    found = []
    for item_id, product in products.items():
        try:
            shop_id = int(product.get("shopId"))
            rating, sold = float(product.get("rating") or 0), int(product.get("sold30d") or 0)
        except (TypeError, ValueError):
            continue
        stat = stats.get(item_id)
        image = shopee_image(product.get("imageUrl"))
        if stat is not None and stat.in_stock is False or not image or rating < OUTFIT_MIN_RATING or sold < OUTFIT_MIN_SOLD:
            continue
        price, usual = (stat.price, stat.usual) if stat is not None and stat.price > 0 else (_vnd(product.get("priceMin"))
                                                                                            or _vnd(product.get("price")), 0)
        if price <= 0:
            continue
        found.append({"item_id": item_id, "shop_id": shop_id, "name": str(product.get("productName") or "")[:200],
                      "price": price, "usual": usual if usual > price else 0, "rating": rating, "sold_30d": sold,
                      "image": image, "shop": str(product.get("shopName") or "")[:80]})
    found.sort(key=lambda r: (side_item(q, r["name"]), -r["sold_30d"]))
    return found[:SEARCH_MAX]


def _vnd(value: object) -> int:
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


async def _json_body(request: Request) -> dict:
    """Thân JSON là object; hỏng / không phải object → 400 (không để lỗi 500)."""
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=400) from None
    if not isinstance(body, dict):
        raise HTTPException(status_code=400)
    return body


def start_push_loop(sender: PushSender | VoucherPusher, every: float = PUSH_EVERY_SEC) -> threading.Thread:
    """Luồng nền gửi đẩy mỗi `every` giây; lỗi chỉ ghi log, không dừng kênh web."""
    def loop() -> None:
        while True:
            try:
                sender.run_once()
            except Exception:
                logger.exception("[WebPush] vòng gửi lỗi")
            time.sleep(every)
    thread = threading.Thread(target=loop, name="web-push", daemon=True)
    thread.start()
    return thread


def main() -> None:
    configure_logging()
    path = _default_dotenv()
    settings = load_settings(dotenv_path=path)
    config = WebConfig.from_env({**dotenv_values(path)}, settings.bot_token, settings.affiliate_id)
    if not config.secret:
        logger.error("WEB_CHANNEL_SECRET chưa có trong .env, không chạy kênh web")
        raise SystemExit(2)
    repo = TrackingRepository(settings.db_path)
    repo.migrate()
    store = WebStore(repo)
    store.migrate()
    admin_notifier = AdminNotifier(repo=repo, telegram=None, enabled=settings.admin_notifications_enabled,
                                   chat_id=settings.admin_chat_id,
                                   customer_notifications_enabled=settings.customer_notifications_enabled,
                                   customer_notification_test_ids=settings.customer_notification_test_ids)
    service = CashbackService(settings, repo, ProductDataClient(settings.api_key, settings.product_data_url),
                              admin_notifier=admin_notifier)
    push = None
    if config.push_on:
        push = PushStore(repo)
        push.migrate()
        start_push_loop(PushSender(push, config.push_private, config.push_subject))
    topics = None
    if config.voucher_push_on:
        topics = TopicStore(repo)
        topics.migrate()
        start_push_loop(VoucherPusher(topics, config.push_private, config.push_subject),
                        every=VOUCHER_PUSH_EVERY_SEC)
    stylist = Stylist(repo)
    stylist.migrate()
    threading.Thread(target=stylist.stock, name="phoi-do", daemon=True).start()  # gắn nhãn kho sẵn cho khách đầu tiên
    app = create_app(config, store, service, service.wallet, push=push, topics=topics, stylist=stylist)
    logger.info("[Web] kênh web bật=%s cổng=%s đẩy=%s báo mã=%s", config.enabled, config.port, push is not None,
                topics is not None)
    uvicorn.run(app, host="127.0.0.1", port=config.port, log_level="warning")


if __name__ == "__main__":
    main()

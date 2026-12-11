"""Chống phá trang công khai (PLAN-205, chủ bot 08/12/2026: «làm sao để hệ thống không bị phá»).

Store-api chỉ nghe 127.0.0.1, khách vào qua Cloudflare tunnel, nên `CF-Connecting-IP` là IP thật của người gọi.
- `PageCache`: trang HTML dựng lại tối đa mỗi TTL giây cho mỗi khoá (đường dẫn + tham số đã chuẩn hoá). Script gọi dồn
  dập không tốn thêm CPU, và không chiếm luồng của API đại lý / webhook SePay chạy chung tiến trình.
- `RateLimiter`: cửa sổ trượt theo IP, quá giới hạn thì trả 429. Bộ nhớ có trần: tối đa MAX_IPS IP, dọn IP cũ.
- `SECURITY_HEADERS`: không cho nhúng iframe, không đoán kiểu file, CSP chỉ cho script/style trong trang và ảnh https.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable

PAGE_TTL = 60
PAGE_MAX = 64
RATE_LIMIT = 60
RATE_WINDOW = 60
MAX_IPS = 20_000

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": (
        # Cloudflare Web Analytics (beacon từ static.cloudflareinsights.com, gửi số liệu về cloudflareinsights.com) và
        # script chống bot Cloudflare tự chèn dưới /cdn-cgi/ cùng tên miền ('self').
        # GA4 gắn trong mã nguồn (PLAN-216): gtag.js từ googletagmanager.com, gửi hit về *.google-analytics.com.
        "default-src 'none'; script-src 'self' 'unsafe-inline' https://static.cloudflareinsights.com "
        "https://www.googletagmanager.com; style-src 'unsafe-inline'; img-src https: data:; connect-src 'self' "
        "https://cloudflareinsights.com https://*.google-analytics.com https://*.analytics.google.com "
        "https://www.googletagmanager.com; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
}


class PageCache:
    def __init__(self, ttl: float = PAGE_TTL, size: int = PAGE_MAX, clock: Callable[[], float] = time.monotonic):
        self._ttl, self._size, self._clock = ttl, size, clock
        self._items: OrderedDict[str, tuple[float, str]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str, build: Callable[[], str]) -> str:
        now = self._clock()
        with self._lock:
            hit = self._items.get(key)
            if hit and now - hit[0] < self._ttl:
                return hit[1]
        page = build()
        with self._lock:
            self._items[key] = (now, page)
            self._items.move_to_end(key)
            while len(self._items) > self._size:
                self._items.popitem(last=False)
        return page


class RateLimiter:
    def __init__(self, limit: int = RATE_LIMIT, window: float = RATE_WINDOW, max_ips: int = MAX_IPS,
                 clock: Callable[[], float] = time.monotonic):
        self._limit, self._window, self._max_ips, self._clock = limit, window, max_ips, clock
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def allow(self, ip: str) -> bool:
        now = self._clock()
        with self._lock:
            hits = self._hits.get(ip)
            if hits is None:
                hits = self._hits[ip] = deque()
            self._hits.move_to_end(ip)
            while hits and now - hits[0] >= self._window:
                hits.popleft()
            while len(self._hits) > self._max_ips:
                self._hits.popitem(last=False)
            if len(hits) >= self._limit:
                return False
            hits.append(now)
            return True


def client_ip(headers, fallback: str | None) -> str:
    """IP thật qua Cloudflare. Không có header (gọi nội bộ) thì dùng IP kết nối."""
    return (headers.get("cf-connecting-ip") or fallback or "unknown").strip()[:64]

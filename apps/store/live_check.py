"""Kiểm tra acc Muse trắng còn sống ngay trước khi giao (PLAN-275).

Hỏi `muse.ai/api/session` bằng cookie của acc, đi qua proxy riêng (`MUSE_CHECK_PROXY`). Chỉ hỏi, không redeem, không
đánh thức máy ảo; cookie trong kho hỏi xong vẫn dùng được. 200 = sống. 401 hai lần liền = chết. Còn lại (proxy hỏng,
Muse chặn, hết giờ, nội dung lạ) = không biết. Không ghi cookie, email hay proxy ra log.
"""

from __future__ import annotations

import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

import requests

logger = logging.getLogger("store")

SITE = "https://muse.ai"
SESSION_API = f"{SITE}/api/session"
HEADERS = {
    "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/140.0.0.0 Safari/537.36"),
    "Origin": SITE,
    "Referer": f"{SITE}/thread/new",
    "Accept": "application/json",
}
WORKERS = 6
REQUEST_SEC = 6
BUDGET_SEC = 12.0  # khách đang chờ trên màn hình: quá giờ thì acc còn lại coi như không biết


def proxy_url(raw: str) -> str:
    """Nhận `host:port:user:pass` (kiểu shop proxy giao), `host:port` hoặc URL đầy đủ. Trống = ''."""
    raw = raw.strip()
    if not raw or "://" in raw:
        return raw
    if re.match(r"[^:@]+:\d+:[^:]+:", raw):  # xét trước «@»: mật khẩu có thể chứa ký tự đó
        host, port, user, password = raw.split(":", 3)
        return f"http://{quote(user, safe='')}:{quote(password, safe='')}@{host}:{port}"
    return f"http://{raw}"


def cookie_of(content: str) -> str | None:
    """Cookie trong dòng hàng `email|…|…|cookie`; None = không phải dạng này."""
    parts = content.split("|", 3)
    cookie = parts[3].strip() if len(parts) == 4 else ""
    return cookie if re.search(r"(?:^|;\s*)hatch_sess=[^;]", cookie) and cookie.isascii() and cookie.isprintable() else None


class MuseChecker:
    def __init__(self, proxy: str):
        self._proxy = proxy_url(proxy)

    def _status(self, cookie: str) -> int:
        with requests.Session() as session:  # phiên riêng: cookie Muse trả về cho acc này không dính sang acc khác
            session.trust_env = False
            return session.get(SESSION_API, headers={**HEADERS, "Cookie": cookie}, timeout=REQUEST_SEC,
                               allow_redirects=False,
                               proxies={"http": self._proxy, "https": self._proxy}).status_code

    def _alive(self, content: str, deadline: float) -> bool | None:
        cookie = cookie_of(content)
        if cookie is None:
            return None
        rejected = 0
        for _ in range(3):
            if time.monotonic() >= deadline:
                return None
            try:
                status = self._status(cookie)
            except (requests.RequestException, ValueError) as exc:
                logger.warning("[Store] kiểm tra acc Muse lỗi mạng: %s", type(exc).__name__)
                continue
            if status == 200:
                return True
            if status != 401:
                logger.warning("[Store] kiểm tra acc Muse: HTTP %s", status)
                return None
            rejected += 1
            if rejected == 2:
                return False
        return None

    def check(self, items: list[dict], deadline: float) -> dict[int, bool | None]:
        """{số tài khoản: True sống / False chết / None không biết}."""
        with ThreadPoolExecutor(max_workers=min(WORKERS, len(items) or 1), thread_name_prefix="muse-check") as pool:
            return dict(zip([item["id"] for item in items],
                            pool.map(lambda item: self._alive(item["content"], deadline), items)))

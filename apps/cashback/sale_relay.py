"""Tự động chuyển tiếp (Relay) tin săn sale từ các kênh Telegram lớn (PLAN-106).

- Quét định kỳ các kênh Telegram công khai (mặc định: nhomsansale).
- Tự động phát hiện tất cả link Shopee (s.shopee.vn, shp.ee, shopee.vn).
- Giải mã link đích thực tế, loại bỏ mã tiếp thị của người khác.
- Thay thế hoàn toàn bằng link tiếp thị Affiliate của chủ bot (s.shopee.vn/an_redir).
- Đăng kèm ảnh banner và nút bấm 1 chạm vào kênh trung gian (ZT báo mã) và gửi khách.
"""

from __future__ import annotations

import html
import hashlib
import ipaddress
import json
import logging
import re
import socket
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

import requests

from cashback.db import TrackingRepository, enqueue_event
from cashback.messages import fit_html
from cashback.money import format_vnd
from cashback.redact import error_brief
from cashback.telegram_api import TelegramApi
from cashback import voucher_photos

logger = logging.getLogger("cashback")

DEFAULT_CHANNELS = ["nhomsansale", "sansaletele", "chaytui1"]
POLL_INTERVAL_SEC = 15  # mã hết lượt rất nhanh; quét sát, không chờ 1,5 phút
REQUEST_TIMEOUT = (3.0, 5.0)
SUB_ID = "AUTOSALE"
# Mã trên web tính riêng với kênh ZT báo mã và tin bot (cùng AUTOSALE), để báo cáo Shopee tách được đơn từ web.
WEB_SUB_ID = "WEBMAMOI"  # khu «Mã mới» trên web (đúng 8 ký tự)
PUSH_SUB_ID = "WEBPUSHM"  # nút mở thẳng Shopee trong thông báo đẩy
WEB_HTML_MAX = 40_000  # link an_redir dài hơn link rút gọn: không cắt theo khổ tin Telegram
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB
HEAD_TIMEOUT = (2.0, 3.0)
MAX_HOPS = 3
CODES_PER_POST = 20  # voucher_posts.message_id = post_id * 100 + thứ tự mã
# Bài tổng hợp mã có ~20 link. Giới hạn cũ 10 làm link thứ 11 trở đi giữ nguyên link rút gọn của kênh nguồn
# (chủ bot 2026-10-31: «FULL MÃ SHOPEE» relay:65102, [10]–[20] chưa bọc affiliate).
# Trần an toàn. Link vượt trần bị BỎ, không để nguyên (PLAN-253: trần cũ 30 làm lọt 134 link của người khác).
MAX_LINKS_PER_POST = 100
RETRY_SCANS = 5  # bài chưa đổi được link nào (mạng / Shopee trục trặc): thử lại bấy nhiêu lượt quét rồi mới bỏ
# Luồng nền nên chờ bridge rút gọn lâu hơn mặc định: hụt một lượt là breaker 30 s, cả bài rơi về an_redir dài.
# Đo thật 2026-10-31: 2,1–2,5 s / link, 21 link hết 44 s.
SHORTEN_TIMEOUT = 6.0
CODE_FRESH_FOR = timedelta(hours=24)  # mã đã có trong voucher_posts trong khoảng này thì không ghi lại
DEDUP_WINDOW = timedelta(hours=12)  # Khoảng thời gian chống trùng deal giữa các kênh relay (12 giờ)

RELAY_POSTS_KEEP = timedelta(hours=48)
RELAY_POSTS_SQL = """
CREATE TABLE IF NOT EXISTS relay_posts (
    post_id INTEGER PRIMARY KEY,
    message_html TEXT NOT NULL,
    reply_markup_json TEXT,
    created_at TEXT NOT NULL
)
"""

_ALLOWED_SHOPEE_HOSTS = frozenset({
    "shopee.vn",
    "www.shopee.vn",
    "s.shopee.vn",
    "shp.ee",
    "vn.shp.ee",
    "shope.ee",
})

# Link rút gọn: phải HEAD để biết trang đích. Host khác (shopee.vn…) đã là trang đích, không gọi thêm.
_SHORT_HOSTS = frozenset({"s.shopee.vn", "shp.ee", "vn.shp.ee", "shope.ee"})
_REDIRECTS = (301, 302, 303, 307, 308)
_LABEL_WORDS = ("mã", "voucher", "giảm", "lưu mã")
_SEND_WORDS = ("mã", "voucher", "giảm", "lưu mã", "hoàn xu")

# Một lượt quét chạy trong luồng nền (tick); mở link trong pool chung, mỗi luồng một Session giữ kết nối TLS.
_running = threading.Lock()
_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="sale-relay-link")
_local = threading.local()
# Cache trong một lượt quét (run_once): {"dns": {host: an_toàn}, "links": {link gốc: link đã bọc}}. Ngoài lượt quét
# (gọi lẻ, test) = None: luôn kiểm tra lại.
_RUN: dict[str, dict] | None = None
_failed: dict[tuple[str, int], int] = {}  # (kênh, bài) → số lượt quét đã hỏng

_ALLOWED_PHOTO_HOSTS = frozenset({
    "telesco.pe",
    "tele.pe",
    "telegram.org",
    "cdn.telegram.org",
    "cdn1.telesco.pe",
    "cdn4.telesco.pe",
    "cdn.tele.pe",
})

_TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "mmp_pid", "uls_trackid", "gads_t_sig", "affiliate_id", "sub_id",
    "af_sub_siteid", "c", "is_from_login", "smtt", "deep_and_deferred_rec",
    "pid", "af_click_lookback", "c_name", "af_dp", "af_web_dp", "af_adset",
    "af_ad", "af_channel", "source", "entry_point",
}


def _is_allowed_shopee_host(hostname: str) -> bool:
    if not hostname:
        return False
    host = hostname.lower()
    return host in _ALLOWED_SHOPEE_HOSTS or host.endswith(".shopee.vn")


def _public_host(hostname: str) -> bool:
    """Mọi IP của host đều là IP công khai (chống SSRF, DNS rebinding). Lỗi DNS: ngoại lệ, người gọi xử lý."""
    cache = _RUN["dns"] if _RUN is not None else None
    if cache is not None and hostname in cache:
        return cache[hostname]
    ok = True
    for _, _, _, _, sockaddr in socket.getaddrinfo(hostname, None):
        ip = ipaddress.ip_address(sockaddr[0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast \
                or ip.is_unspecified:
            ok = False
            break
    if cache is not None:
        cache[hostname] = ok
    return ok


def is_safe_shopee_url(url: str) -> bool:
    """Kiểm tra URL Shopee an toàn, chống SSRF và DNS rebinding."""
    try:
        parsed = urlparse(url)
        if parsed.scheme.lower() != "https":
            return False
        if parsed.username or parsed.password:
            return False
        hostname = (parsed.hostname or "").lower()
        if not _is_allowed_shopee_host(hostname):
            return False
        return _public_host(hostname)
    except Exception:
        return False


def is_safe_photo_url(url: str) -> bool:
    """Kiểm tra URL ảnh an toàn (chỉ nhận HTTPS từ CDN Telegram hợp lệ)."""
    try:
        parsed = urlparse(url)
        if parsed.scheme.lower() != "https":
            return False
        if parsed.username or parsed.password:
            return False
        hostname = (parsed.hostname or "").lower()
        if not hostname:
            return False
        if not any(hostname == h or hostname.endswith("." + h) for h in _ALLOWED_PHOTO_HOSTS):
            return False
        return _public_host(hostname)
    except Exception:
        return False


def _unwrap(raw: str) -> str:
    """Lấy origin_link nếu raw đã là link an_redir (chống double-wrapping)."""
    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or "").lower()
        if host in {"s.shopee.vn", "shp.ee", "shope.ee"} and parsed.path.rstrip("/") == "/an_redir":
            origin = (parse_qs(parsed.query).get("origin_link") or [""])[0].strip()
            if origin:
                return _unwrap(origin)
    except Exception:
        pass
    return raw


def _is_tracking_param(param_name: str) -> bool:
    lower = param_name.lower()
    return (
        lower in _TRACKING_PARAMS
        or lower.startswith(("an_", "af_", "utm_", "sp_"))
    )


def _clean_shopee_url(raw_url: str) -> str:
    """Loại bỏ các tham số tiếp thị của người khác, giữ nguyên link gốc sạch."""
    try:
        unwrapped = _unwrap(raw_url)
        parsed = urlparse(unwrapped)
        params = parse_qs(parsed.query)
        clean_params = {k: v for k, v in params.items() if not _is_tracking_param(k)}
        new_query = urlencode(clean_params, doseq=True)
        return f"{parsed.scheme}://{parsed.netloc}{parsed.path}" + (f"?{new_query}" if new_query else "")
    except Exception:
        return raw_url


def _session() -> requests.Session:
    session = getattr(_local, "session", None)
    if session is None:
        session = _local.session = requests.Session()
        session.headers["User-Agent"] = "Mozilla/5.0"
    return session


def _head(url: str) -> requests.Response:
    return _session().head(url, allow_redirects=False, timeout=HEAD_TIMEOUT)


def _https(url: str) -> str:
    """http:// của host Shopee → https:// (host lạ giữ nguyên để kiểm tra an toàn chặn)."""
    if url.startswith("http://") and _is_allowed_shopee_host((urlparse(url).hostname or "").lower()):
        return "https://" + url[7:]
    return url


# Link rút gọn của mình → (link đích sạch, affiliate_id), để dựng link cùng đích với sub_id khác mà không gọi lại Shopee.
_TARGETS: dict[str, tuple[str, str]] = {}
_TARGETS_MAX = 5000


def _an_redir(clean: str, affiliate_id: str, sub_id: str) -> str:
    return "https://s.shopee.vn/an_redir?" + urlencode({"origin_link": clean, "affiliate_id": affiliate_id, "sub_id": sub_id})


def with_sub_id(url: str, sub_id: str) -> str:
    """Link của mình → cùng đích, sub_id khác. Không biết đích (link tạo trước khi khởi động lại) thì giữ nguyên."""
    clean, affiliate_id = _TARGETS.get(url, ("", ""))
    if not clean:
        parsed = urlparse(url)
        if (parsed.hostname or "").lower() != "s.shopee.vn" or parsed.path != "/an_redir":
            return url
        query = parse_qs(parsed.query)
        clean, affiliate_id = query.get("origin_link", [""])[0], query.get("affiliate_id", [""])[0]
    return _an_redir(clean, affiliate_id, sub_id) if clean and affiliate_id else url


def for_web(text: str, buttons: list[list[dict]]) -> tuple[str, list[list[dict]]]:
    """Bài đã đổi link → bản cho web, mọi link mang `WEB_SUB_ID`."""
    def swap(found: re.Match) -> str:
        link = found.group(0).rstrip(".,)")
        return with_sub_id(link, WEB_SUB_ID) + found.group(0)[len(link):]
    return _LINK.sub(swap, text), [[{**b, "url": with_sub_id(b["url"], WEB_SUB_ID)} if b.get("url") else b for b in row] for row in buttons]


def resolve_shopee_link(url: str, affiliate_id: str, sub_id: str = SUB_ID) -> str:
    """Lấy link đích thực tế và bọc bằng link Affiliate của mình. Không làm được thì trả "" — không bao giờ trả lại link
    gốc hay bọc một link rút gọn chưa mở: link đó có thể mang mã tiếp thị của người khác (PLAN-253).

    Chỉ HEAD link rút gọn; link an_redir lấy origin_link luôn, trang shopee.vn không gọi thêm.
    """
    if not affiliate_id or not affiliate_id.isdigit():
        return ""

    current_url = _https(url)
    for _ in range(MAX_HOPS):
        if not is_safe_shopee_url(current_url):
            return ""
        current_url = _unwrap(current_url)
        if (urlparse(current_url).hostname or "").lower() not in _SHORT_HOSTS:
            break
        resp = None
        for _attempt in range(2):  # mạng chập chờn: thử lại một lần
            try:
                resp = _head(current_url)
                break
            except Exception as exc:
                logger.debug("[SaleRelay] Resolve error on %s: %s", current_url, exc)
        if resp is None or resp.status_code not in _REDIRECTS or "Location" not in resp.headers:
            break
        current_url = _https(urljoin(current_url, resp.headers["Location"].strip()))

    current_url = _unwrap(current_url)
    if not is_safe_shopee_url(current_url) or (urlparse(current_url).hostname or "").lower() in _SHORT_HOSTS:
        return ""

    clean = _clean_shopee_url(current_url)
    try:
        from cashback.shopee_shortener import shorten_shopee_url
        short = shorten_shopee_url(clean, sub_id=sub_id, timeout=SHORTEN_TIMEOUT)
        if short:
            if len(_TARGETS) >= _TARGETS_MAX:
                _TARGETS.pop(next(iter(_TARGETS)), None)
            _TARGETS[short] = (clean, affiliate_id)
            return short
    except Exception as exc:
        logger.debug("[SaleRelay] Shorten bridge error on %s: %s", clean, exc)

    try:
        return _an_redir(clean, affiliate_id, sub_id)
    except Exception:
        return ""


def _resolve(link: str, affiliate_id: str) -> str:
    """resolve_shopee_link, dùng lại kết quả khi một link gặp lại trong cùng lượt quét."""
    cache = _RUN["links"] if _RUN is not None else None
    if cache is not None and link in cache:
        return cache[link]
    result = resolve_shopee_link(link, affiliate_id)
    if cache is not None:
        cache[link] = result
    return result


def _is_shopee_url_candidate(url_str: str) -> bool:
    """Kiểm tra sơ bộ cú pháp link Shopee khi bóc tách HTML bài viết."""
    try:
        parsed = urlparse(url_str)
        if parsed.scheme.lower() not in ("http", "https"):
            return False
        if parsed.username or parsed.password:
            return False
        hostname = (parsed.hostname or "").lower()
        return _is_allowed_shopee_host(hostname)
    except Exception:
        return False


_POST_ID = re.compile(r'data-post="[^"]+/(\d+)"')
_PHOTO = re.compile(r"background-image:url\('([^']+)'\)")
_POST_TEXT = re.compile(r"tgme_widget_message_text[^>]*>(.*?)</div>", re.DOTALL)
_BR = re.compile(r"<br\s*/?>")
_TAG = re.compile(r"<[^>]+>")
_LINK = re.compile(r"https?://[^\s<>\"']+")
# Link đầy đủ hoặc tên miền trần («nhomsansale.com/fb», «t.me/x»). Chỉ đuôi tên miền hay gặp, để «ok.Fb» không khớp.
_ANY_LINK = re.compile(
    r"https?://[^\s<>\"']+"
    r"|(?<![\w@/.])(?:[a-z0-9-]+\.)+(?:com|net|org|vn|me|io|co|info|biz|xyz|link|shop|site|store|online|top|click"
    r"|app|ly|gl|cc|to|tv|gg)\b(?:/[^\s<>\"']*)?",
    re.IGNORECASE,
)


def parse_channel_html(html_text: str) -> list[dict[str, Any]]:
    """Bóc tách các bài viết từ HTML của trang t.me/s/<channel>."""
    posts: list[dict[str, Any]] = []
    blocks = html_text.split("tgme_widget_message_wrap")
    for block in blocks[1:]:
        msg_id_match = _POST_ID.search(block)
        if not msg_id_match:
            continue
        msg_id = int(msg_id_match.group(1))

        # Photo
        photos = _PHOTO.findall(block)
        photo_url = photos[0] if photos else None

        # Text
        text_match = _POST_TEXT.search(block)
        raw_html = text_match.group(1) if text_match else ""

        # Convert simple HTML tags to plain / standard
        clean_text = _BR.sub("\n", raw_html)
        clean_text = _TAG.sub(" ", clean_text)
        clean_text = html.unescape(clean_text).strip()

        # Find raw links and strictly filter against allowed Shopee domains
        links = _LINK.findall(raw_html + " " + clean_text)
        shopee_links = [
            lnk.rstrip(".,)")
            for lnk in links
            if _is_shopee_url_candidate(lnk.rstrip(".,)"))
        ]

        posts.append({
            "id": msg_id,
            "text": clean_text,
            "photo_url": photo_url,
            "shopee_links": list(dict.fromkeys(shopee_links)),
        })
    return posts


# --- Bóc mã giảm giá từ bài tổng hợp ------------------------------------------------------------------------------

# Mã: chữ HOA + số ASCII 4–20 ký tự, có ít nhất một chữ. Chữ HOA tiếng Việt (MÃ, GIẢM) không khớp vì \b Unicode.
_CODE = re.compile(r"(?<![\w/])(?=[A-Z0-9]*[A-Z])[A-Z0-9]{4,20}(?![\w/])")
# Từ HOA hay gặp trong bài săn sale nhưng không phải mã.
_NOT_CODES = frozenset({
    "SHOPEE", "SALE", "VOUCHER", "FREESHIP", "XTRA", "LIVE", "MALL", "FLASH", "DEAL", "CODE", "LINK", "FREE",
    "SHOP", "SPAYLATER", "SPAY", "TIKTOK", "LAZADA", "HTTPS", "HTTP",
    # Chữ hô hào viết HOA (đo trên 240 bài chaytui1). Nhận nhầm là mã thì bài sau có cùng chữ bị coi là trùng 12 giờ.
    "BACK", "CANH", "EXTRA", "TRANG", "TRONG", "FULL", "SVIP", "MPVC", "USER", "BANNER", "GAME", "LIST", "KHUNG",
    "LOAD", "NHANH", "NGON", "CHECK", "CLUB", "COMBO", "TMALL", "SHOPEEPAY", "SHOPEEVIP",
})
# Viết HOA mà không phải mã: số tiền «100K», «2TR», giờ «9H15», dung tích / cân nặng «190ML», «350G».
_AMOUNT_TOKEN = re.compile(r"\d+(?:K|M|TR|D|ML|G|KG)|\d{1,2}H\d{0,2}", re.I)
_URL_SPAN = re.compile(r"https?://\S+")
_AMOUNT = r"(\d+(?:[.,]\d+)*)\s*(k|nghìn|ngàn|tr|triệu|m|đ|d|vnđ|vnd)?(?![a-zà-ỹ])"
_PERCENT = re.compile(r"(\d{1,3}(?:[.,]\d+)?)\s*%")
_MAX = re.compile(r"(?:tối đa|toi da|max)\s*:?\s*" + _AMOUNT, re.I)
_MIN = re.compile(r"(?:đơn\s*(?:tối thiểu|từ|tt)|don\s*(?:toi thieu|tu)|đtt|min)\s*:?\s*" + _AMOUNT, re.I)
_OFF_AMOUNT = re.compile(r"(?:giảm|giam|-)\s*:?\s*" + _AMOUNT, re.I)
_UNITS = {"k": 1_000, "nghìn": 1_000, "ngàn": 1_000, "tr": 1_000_000, "triệu": 1_000_000, "m": 1_000_000}


def _vnd(number: str, unit: str | None) -> int:
    """«50k» → 50000, «1,5tr» → 1500000, «199.000đ» → 199000."""
    unit = (unit or "").lower()
    if unit in _UNITS:
        return int(round(float(number.replace(",", ".")) * _UNITS[unit]))
    return int(re.sub(r"[.,]", "", number))


def extract_voucher_codes(text: str) -> list[dict]:
    """Bóc các mã giảm giá trong một bài tổng hợp, mỗi mã một dict theo thứ tự xuất hiện (bỏ mã trùng).

    Điều kiện của mã lấy trong đoạn của mã đó: từ đầu dòng (mã đứng sau trên cùng dòng: từ chính mã) tới trước mã
    kế tiếp; dòng không có mã thì thuộc mã phía trên. Từ toàn chữ mà không kèm mức giảm thì bỏ. Khoá: code, discount (chữ gốc «15%» / «50k»),
    discount_percent, discount_vnd, max_discount_vnd, min_spend_vnd (None khi bài không ghi).
    """
    text = text or ""
    scan = _URL_SPAN.sub(lambda m: " " * len(m.group()), text)  # mã trong URL không tính, giữ nguyên vị trí
    hits = [m for m in _CODE.finditer(scan)
            if m.group() not in _NOT_CODES and not _AMOUNT_TOKEN.fullmatch(m.group())]
    found: list[dict] = []
    seen: set[str] = set()
    for index, hit in enumerate(hits):
        line_start = scan.rfind("\n", 0, hit.start()) + 1
        previous = hits[index - 1] if index else None
        start = hit.start() if previous and previous.end() > line_start else line_start
        following = hits[index + 1] if index + 1 < len(hits) else None
        if following is None:
            end = len(scan)
        else:
            next_line = scan.rfind("\n", 0, following.start()) + 1
            end = following.start() if next_line <= hit.start() else next_line
        segment = scan[start:end].replace(hit.group(), " ")
        if hit.group() in seen:
            continue
        seen.add(hit.group())
        maximum, minimum = _MAX.search(segment), _MIN.search(segment)
        rest = segment
        for labelled in (maximum, minimum):
            if labelled:  # số «tối đa» / «đơn từ» không phải mức giảm
                rest = rest.replace(labelled.group(), " ")
        percent = _PERCENT.search(rest)
        off = None if percent else _OFF_AMOUNT.search(rest)
        if hit.group().isalpha() and not (percent or off or maximum or minimum):
            continue  # toàn chữ mà không kèm mức giảm nào: tên hãng («LULU đầm, váy»), không phải mã
        found.append({
            "code": hit.group(),
            "discount": percent.group().replace(" ", "") if percent else
            (off.group(1) + (off.group(2) or "") if off else None),
            "discount_percent": float(percent.group(1).replace(",", ".")) if percent else None,
            "discount_vnd": _vnd(off.group(1), off.group(2)) if off else None,
            "max_discount_vnd": _vnd(maximum.group(1), maximum.group(2)) if maximum else None,
            "min_spend_vnd": _vnd(minimum.group(1), minimum.group(2)) if minimum else None,
        })
    return found


def _only_ours(text: str, ours: list[str]) -> tuple[str, int]:
    """Chốt chặn cuối. Trong `text`, link của mình đang là dấu giữ chỗ «\\0<số>\\0», nên link Shopee nào còn đọc được
    đều chưa đổi: gỡ đi, dòng không còn link nào của mình thì bỏ cả dòng. Xong mới điền link của mình vào."""
    dropped = 0
    lines = []
    for line in text.split("\n"):
        bad = [m.group(0) for m in _ANY_LINK.finditer(line) if _shopee_like(m.group(0))]
        if bad:
            dropped += len(bad)
            if "\0" not in line:
                continue
            for link in sorted(bad, key=len, reverse=True):
                line = line.replace(link, "")
        lines.append(line)
    return re.sub(r"\0(\d+)\0", lambda m: ours[int(m.group(1))], "\n".join(lines)), dropped


def _shopee_like(link: str) -> bool:
    host = (urlparse(link if "://" in link else f"https://{link}").hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in ("shopee.vn", "shp.ee", "shope.ee"))


def process_post_content(post: dict[str, Any], affiliate_id: str) -> tuple[str, str | None, list[dict]]:
    """Thay thế link trong bài thành link Affiliate và dựng inline keyboard. Link chưa đổi được bị bỏ khỏi bài."""
    text = post["text"]
    old_links = post.get("shopee_links", [])

    if not old_links:
        return text, None, []

    bounded_links = old_links[:MAX_LINKS_PER_POST]

    if len(bounded_links) == 1:
        link_map = {bounded_links[0]: _resolve(bounded_links[0], affiliate_id)}
    else:
        link_map = dict(zip(bounded_links, _POOL.map(lambda lnk: _resolve(lnk, affiliate_id), bounded_links)))

    # Một lượt thay: link mới chèn vào không bị link cũ ngắn hơn thay tiếp.
    pattern = re.compile("|".join(map(re.escape, sorted(link_map, key=len, reverse=True))))
    ours = [v for v in dict.fromkeys(link_map.values()) if v]
    text = pattern.sub(lambda m: f"\0{ours.index(link_map[m.group(0)])}\0" if link_map[m.group(0)] else m.group(0), text.replace("\0", ""))
    text, dropped = _only_ours(text, ours)
    if dropped:
        logger.warning("[SaleRelay] bài %s: bỏ %d link chưa đổi được sang link của mình", post.get("id"), dropped)

    # Nút bấm mở Shopee (chỉ hiện nút nếu bài có ít hơn 4 link, nếu bài quá nhiều link thì để link trong bài cho gọn)
    buttons: list[list[dict]] = []
    first_link = next((v for v in link_map.values() if v), None)
    if first_link and len(link_map) <= 3:
        lowered = text.lower()
        is_voucher = any(k in lowered for k in _LABEL_WORDS)
        label = "🎟 Lưu mã trên Shopee ↗" if is_voucher else "🛒 Mua ngay trên Shopee ↗"
        buttons.append([{"text": label, "url": first_link}])

    return text, first_link, buttons


def post_html(text: str, buttons: list[list[dict]] | None) -> str:
    """Bài relay → HTML Telegram gọn: không in URL an_redir dài giữa bài, chỉ giữ link Shopee.

    Link trùng nút bấm thì bỏ khỏi chữ (nút đã mở link đó); link Shopee khác thành <a href>«🔗 Lưu mã» /
    «🔗 Mua ngay»</a>. Link không phải Shopee (kể cả tên miền trần «nhomsansale.com/fb») bị bỏ cùng dòng chứa nó;
    cụm (ngăn bởi dòng trống / «.») có link mà không còn link Shopee nào thì bỏ cả cụm. Chữ còn lại escape như cũ.
    Dòng «.» ngăn cụm của kênh nguồn thành dòng trống (chủ bot 2026-10-31: Zalo hiện dấu chấm lẻ trơ trọi).
    """
    button_urls = {b.get("url") for row in buttons or [] for b in row if isinstance(b, dict) and b.get("url")}
    label = "🔗 Lưu mã" if any(k in text.lower() for k in _LABEL_WORDS) else "🔗 Mua ngay"
    separators = ("", ".")
    groups: list[list[str]] = [[]]  # các cụm dòng; mỗi dòng ngăn cụm đứng riêng một cụm
    for raw in text.split("\n"):
        line = re.sub(r"[ \t]{2,}", " ", raw).strip()
        if line in separators:
            groups += [[line], []]
        else:
            groups[-1].append(line)
    out: list[str] = []
    for group in groups:
        if group and group[0] in separators:
            if out and out[-1] not in separators:
                out.append("")
            continue
        kept: list[str] = []
        linked = has_shopee = False
        for line in group:
            rendered, shopee, other = _render_line(line, button_urls, label)
            linked = linked or shopee or other
            has_shopee = has_shopee or shopee
            if other and not shopee:
                continue
            kept.append(re.sub(r"[ \t]{2,}", " ", rendered).strip())
        if has_shopee or not linked:
            out.extend(kept)
    while out and out[-1] in separators:
        out.pop()
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


# --- Bản gọn cho khách Zalo ---------------------------------------------------------------------------------------

# Chủ bot 2026-10-31: tin mã trên Zalo quá dài, chỉ giữ ít link chất lượng. 6 link an_redir dài (bridge rút gọn hụt)
# vẫn vừa một tin Zalo 2000 ký tự.
ZALO_MAX_LINKS = 6
MIN_QUALITY = 2
_VN = timezone(timedelta(hours=7))
_A_HREF = re.compile(r'<a href="([^"]+)"')
_DEAL = re.compile(r"\d+\s*%|\d+\s*(?:k|tr)\s*/\s*\d+\s*(?:k|tr|đ)", re.I)  # «25%», «35K/129K», «80K/0Đ»
_DAY = re.compile(r"mã ngày (\d{1,2})/(\d{1,2})", re.I)
# (mẫu, điểm). Áp cho cả dòng tiêu đề cụm (📌 ÁP TOÀN SÀN (LỌC USER)…) lẫn dòng mã.
_QUALITY = (
    (re.compile(r"toàn sàn|đa số|không lọc"), 2),  # ai cũng dùng được
    (re.compile(r"/\s*0\s*đ"), 1),  # đơn từ 0Đ
    (re.compile(r"sẵn ví"), 1),  # không phải bấm lưu
    (re.compile(r"xtra|vip"), 1),
    (re.compile(r"lọc (?:user|acc)"), -4),  # đa số tài khoản không nhận được
    (re.compile(r"game|quét qr|\bxu\b"), -3),  # phải chơi / chuyển tiền, hoặc chỉ là xu
    (re.compile(r"lưu sớm"), -2),  # chưa dùng được bây giờ
    (re.compile(r"áp list"), -1),  # chỉ áp vài sản phẩm
)


def _quality(text: str, today) -> int | None:
    """Điểm một mục mã (càng cao càng dễ dùng); None: mã đã quá ngày («Mã ngày 29/10»)."""
    plain = html.unescape(_TAG.sub("", text)).lower()
    for day, month in _DAY.findall(plain):
        try:
            date = today.replace(month=int(month), day=int(day))
        except ValueError:
            continue
        if date > today + timedelta(days=180):  # «Mã ngày 31/12» đọc vào tháng 1: năm trước
            date = date.replace(year=date.year - 1)
        if date < today:
            return None
    plain = plain.replace("không lọc", "không lọc ok")  # «( Không lọc acc )» không bị trừ như «lọc acc»
    score = 2 if _DEAL.search(plain) else 0
    for pattern, points in _QUALITY:
        if pattern.search(plain.replace("không lọc ok", "") if points < 0 else plain):
            score += points
    return score


def zalo_digest(message_html: str, now: datetime | None = None, limit: int = ZALO_MAX_LINKS) -> str:
    """Bài nhiều link (HTML của post_html) → bản gọn cho khách Zalo: chỉ giữ tối đa `limit` link chất lượng nhất.

    Cụm = các dòng giữa hai dòng trống; mục = dòng có link + các dòng không link ngay sau nó. Mục chấm theo _quality
    (cùng chữ của tiêu đề cụm), chọn điểm cao trước tới khi đủ `limit` link, rồi in lại theo thứ tự cũ. Mục điểm dưới
    MIN_QUALITY bỏ (nếu không mục nào đạt thì lấy mục điểm cao nhất), mã quá ngày luôn bỏ. Cụm đầu không link (tên bài)
    giữ. Bài ít link giữ nguyên.
    """
    total = len(set(_A_HREF.findall(message_html)))
    if total <= limit:
        return message_html
    today = (now or datetime.now(timezone.utc)).astimezone(_VN).date()
    sections: list[tuple[list[str], list[list[str]]]] = []
    for block in message_html.split("\n\n"):
        head: list[str] = []
        items: list[list[str]] = []
        for line in block.split("\n"):
            if _A_HREF.search(line):
                items.append([line])
            elif items:
                items[-1].append(line)
            else:
                head.append(line)
        sections.append((head, items))
    ranked = []
    for s_index, (head, items) in enumerate(sections):
        for i_index, item in enumerate(items):
            score = _quality("\n".join(head + item), today)
            if score is not None:
                ranked.append((-score, s_index, i_index, set(_A_HREF.findall("\n".join(item)))))
    ranked.sort(key=lambda row: row[:3])

    def pick(min_score: float) -> tuple[set, set]:
        chosen: set[tuple[int, int]] = set()
        links: set[str] = set()
        for neg_score, s_index, i_index, urls in ranked:
            if -neg_score < min_score:
                break
            if urls <= links or len(links | urls) > limit:
                continue
            chosen.add((s_index, i_index))
            links |= urls
        return chosen, links

    chosen, links = pick(MIN_QUALITY)
    if not chosen:
        chosen, links = pick(float("-inf"))
    out = []
    for s_index, (head, items) in enumerate(sections):
        kept = [line for i_index, item in enumerate(items) if (s_index, i_index) in chosen for line in item]
        if kept or (s_index == 0 and not items):
            out.append("\n".join(head + kept))
    out.append(f"<i>ⓘ Bản gọn: bot chọn {len(links)}/{total} link dễ dùng nhất, bỏ mã lọc tài khoản, game, mã cũ.</i>")
    return "\n\n".join(out)


def _render_line(line: str, button_urls: set, label: str) -> tuple[str, bool, bool]:
    """(HTML của dòng, có link Shopee, có link khác). Link Shopee trùng nút thì bỏ khỏi chữ nhưng vẫn tính là Shopee."""
    parts: list[str] = []
    shopee = other = False
    last = 0
    for found in _ANY_LINK.finditer(line):
        token = found.group()
        url = token.rstrip(".,)")
        parts.append(html.escape(line[last:found.start()]))
        full = url if url.lower().startswith(("http://", "https://")) else "https://" + url
        if _is_shopee_url_candidate(full):
            shopee = True
            if full != url:
                parts.append(html.escape(url))  # tên miền trần Shopee: để nguyên chữ như trước (chưa bọc affiliate)
            elif url not in button_urls:
                parts.append(f'<a href="{html.escape(url, quote=True)}">{label}</a>')
        else:
            other = True
        parts.append(html.escape(token[len(url):]))
        last = found.end()
    parts.append(html.escape(line[last:]))
    return "".join(parts), shopee, other


def _download_safe_photo(photo_url: str) -> bytes | None:
    """Tải ảnh an toàn bằng streaming, kiểm soát Content-Length và chống OOM/DoS."""
    if not is_safe_photo_url(photo_url):
        return None
    try:
        with requests.get(
            photo_url,
            headers={"User-Agent": "Mozilla/5.0"},
            stream=True,
            timeout=(3.0, 5.0),
        ) as resp:
            if resp.status_code != 200:
                return None
            cl = resp.headers.get("Content-Length")
            if cl and cl.isdigit() and int(cl) > MAX_IMAGE_BYTES:
                logger.warning("[SaleRelay] Photo Content-Length %s exceeds %s", cl, MAX_IMAGE_BYTES)
                return None
            content = bytearray()
            for chunk in resp.iter_content(chunk_size=65536):
                content.extend(chunk)
                if len(content) > MAX_IMAGE_BYTES:
                    logger.warning("[SaleRelay] Photo exceeded MAX_IMAGE_BYTES %s", MAX_IMAGE_BYTES)
                    return None
            return bytes(content)
    except Exception as exc:
        logger.debug("[SaleRelay] Download photo error: %s", exc)
        return None


def send_to_channel(
    telegram: TelegramApi,
    channel_id: int,
    text: str,
    photo_url: str | None,
    buttons: list[list[dict]],
    on_photo: Callable[[bytes], object] | None = None,
) -> bool:
    """Gửi bài vào kênh Telegram trung gian (kèm ảnh và nút nếu có). `on_photo`: nhận ảnh đã tải (PLAN-240: giữ ảnh
    cho web), kể cả bài dài gửi dạng chữ."""
    markup = {"inline_keyboard": buttons} if buttons else None
    safe_text = post_html(text, buttons)

    long_text = len(safe_text) > 1000
    img_bytes = _download_safe_photo(photo_url) if photo_url and (on_photo or not long_text) else None
    if img_bytes and on_photo:
        try:
            on_photo(img_bytes)
        except Exception as exc:
            logger.debug("[SaleRelay] on_photo error: %s", type(exc).__name__)

    # Nếu bài dài hơn 1000 ký tự (bài tổng hợp khung giờ), ưu tiên gửi tin nhắn chữ đầy đủ (tối đa 4000 ký tự)
    if long_text:
        try:
            telegram.send_message(channel_id, fit_html(safe_text, 4000), reply_markup=markup)
            return True
        except Exception as exc:
            logger.warning("[SaleRelay] sendMessage long text error: %s", exc)
            return False

    if img_bytes:
        try:
            data = {
                "chat_id": channel_id,
                "caption": fit_html(safe_text, 1000),
                "parse_mode": "HTML",
            }
            if markup:
                data["reply_markup"] = json.dumps(markup)
            files = {"photo": ("image.jpg", img_bytes, "image/jpeg")}
            resp = requests.post(
                f"{telegram._base}/sendPhoto",
                data=data,
                files=files,
                timeout=telegram._timeout,
            )
            if resp.status_code == 200 and resp.json().get("ok"):
                return True
        except Exception as exc:
            logger.debug("[SaleRelay] sendPhoto error: %s, fallback to text", error_brief(exc))

    # Fallback gửi tin nhắn chữ
    try:
        telegram.send_message(channel_id, fit_html(safe_text, 4000), reply_markup=markup)
        return True
    except Exception as exc:
        logger.warning("[SaleRelay] sendMessage error: %s", exc)
        return False


DM_MIN_CODES = 3  # nhắn riêng khách: bài phải có từ bấy nhiêu mã dễ dùng, deal lẻ chỉ đăng kênh
_TERMS = re.compile(r"tối đa|\d+\s*(?:k|tr)\s*/\s*\d+\s*(?:k|tr|đ)", re.I)  # dòng mã thật: có mức tối đa hoặc «35K/99K»


def usable_codes(text: str, now: datetime | None = None) -> int:
    """Số dòng mã khách thường dùng được trong bài (bỏ mã lọc tài khoản, game, xu, lưu sớm, mã quá ngày)."""
    today = (now or datetime.now(timezone.utc)).astimezone(_VN).date()
    lines = {line.strip() for line in text.split("\n") if _TERMS.search(line)}
    return sum((_quality(line, today) or 0) >= 1 for line in lines)


def get_subscribers(repo: TrackingRepository, now: datetime | None = None) -> list[int]:
    """Khách bật báo mã và còn được nhắn lúc này (tối đa 2 tin mỗi ngày, trong 8h–22h: `voucher.can_receive`)."""
    from cashback.voucher import can_receive
    with repo.connect() as conn:
        return can_receive(conn, now or datetime.now(timezone.utc))


def record_post(repo: TrackingRepository, post_id: int, text: str, buttons: list[list[dict]]) -> None:
    """Lưu bài mã cho khu mã giảm giá trên web và báo đẩy (web_vouchers đọc bảng này). Tách khỏi tin nhắn riêng: khách chỉ
    nhận 2 tin mỗi ngày nhưng web phải có đủ bài. Link đổi sang sub_id của web."""
    text, buttons = for_web(text, buttons)
    now = datetime.now(timezone.utc)
    markup = json.dumps({"inline_keyboard": buttons}, ensure_ascii=False) if buttons else None
    with repo.connect() as conn:
        conn.execute(RELAY_POSTS_SQL)
        conn.execute("DELETE FROM relay_posts WHERE created_at < ?", ((now - RELAY_POSTS_KEEP).strftime("%Y-%m-%dT%H:%M:%SZ"),))
        conn.execute("INSERT OR IGNORE INTO relay_posts (post_id, message_html, reply_markup_json, created_at) VALUES (?, ?, ?, ?)",
                     (post_id, fit_html(post_html(text, buttons), WEB_HTML_MAX), markup, now.strftime("%Y-%m-%dT%H:%M:%SZ")))


def enqueue_for_subscribers(
    repo: TrackingRepository,
    post_id: int,
    text: str,
    buttons: list[list[dict]],
    subscribers: list[int],
) -> int:
    """Xếp hàng tin mã/deal cho khách Telegram. Không gửi Zalo (ID âm) — săn deal qua kênh ZT báo mã (2026-11-20)."""
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    markup_json = json.dumps({"inline_keyboard": buttons}, ensure_ascii=False) if buttons else None
    full_html = post_html(text, buttons)
    message_html = fit_html(full_html, 4000)
    queued = 0

    with repo.connect() as conn:
        for user_id in subscribers:
            if user_id <= 0:
                continue  # Zalo: không blast deal/mã DM
            event_key = f"relay:{post_id}:{user_id}"
            if enqueue_event(
                conn,
                event_key=event_key,
                event_type="VOUCHER",
                chat_id=user_id,
                message_html=message_html,
                audience="customer",
                category="voucher",
                reply_markup_json=markup_json,
                source_ref=f"relay:{post_id}",
                now=stamp,
            ):
                queued += 1
    return queued


# In-memory timestamp theo dõi lần quét cuối
_LAST_TICK: float = 0.0


def tick(repo: TrackingRepository, telegram: TelegramApi, affiliate_id: str | None) -> threading.Thread | None:
    """Gọi mỗi vòng poll. Tới lượt (POLL_INTERVAL_SEC) và chưa có lượt nào đang chạy thì quét trong luồng nền:
    tải trang kênh, mở link, tải ảnh không chặn vòng lặp nhận tin của bot."""
    global _LAST_TICK
    now_ts = time.time()
    if not affiliate_id or now_ts - _LAST_TICK < POLL_INTERVAL_SEC or not _running.acquire(blocking=False):
        return None
    _LAST_TICK = now_ts

    def work() -> None:
        try:
            run_once(repo, telegram, affiliate_id)
        except Exception as exc:
            logger.warning("[SaleRelay] tick unexpected error: %s", error_brief(exc))
        finally:
            _running.release()

    thread = threading.Thread(target=work, name="sale-relay", daemon=True)
    thread.start()
    return thread


def run_once(repo: TrackingRepository, telegram: TelegramApi, affiliate_id: str) -> None:
    """Một lượt quét mọi kênh nguồn (chạy đồng bộ). Cache DNS và link chỉ sống trong lượt này."""
    global _RUN
    # Lấy kênh đích: mặc định kênh ZT báo mã
    raw_channel = repo.get_state("voucher_channel") or "-1004496405998"
    try:
        target_channel_id = int(raw_channel)
    except ValueError:
        return
    _RUN = {"dns": {}, "links": {}}
    try:
        for chan in DEFAULT_CHANNELS:
            try:
                _scan_channel(chan, repo, telegram, affiliate_id, target_channel_id)
            except Exception as exc:
                logger.warning("[SaleRelay] Scan %s error: %s", chan, exc)
    finally:
        _RUN = None


def source_channel_id(channel_name: str) -> int:
    """channel_id của kênh nguồn trong voucher_posts: số âm 10 chữ số, không trùng id kênh Telegram thật (-100…)."""
    return -(zlib.crc32(channel_name.encode()) or 1)


def store_codes(repo: TrackingRepository, channel_name: str, post_id: int, text: str, url: str | None,
                now: datetime | None = None) -> int:
    """Ghi các mã bóc từ bài (extract_voucher_codes) vào voucher_posts để /magiam hiện. Trả số mã đã ghi.

    sent = 0: voucher.tick không gửi lại (relay đã tự xếp hàng gửi khách). Mã đã có trong 24 giờ qua (AddLiveTag
    hoặc bài trước) thì giữ bản cũ, kể cả trạng thái hết mã.
    """
    codes = extract_voucher_codes(text)[:CODES_PER_POST]
    if not codes:
        return 0
    moment = now or datetime.now(timezone.utc)
    stamp = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    since = (moment - CODE_FRESH_FOR).strftime("%Y-%m-%dT%H:%M:%SZ")
    channel_id = source_channel_id(channel_name)
    saved = 0
    with repo.connect() as conn:
        for index, found in enumerate(codes):
            if conn.execute("SELECT 1 FROM voucher_posts WHERE code = ? AND created_at >= ? LIMIT 1",
                            (found["code"], since)).fetchone():
                continue
            cursor = conn.execute(
                "INSERT OR IGNORE INTO voucher_posts (channel_id, message_id, code, name, discount, max_discount, "
                "min_spend, used_percent, url, status, created_at, updated_at) "
                "VALUES (?, ?, ?, '', ?, ?, ?, NULL, ?, 'live', ?, ?)",
                (channel_id, post_id * 100 + index, found["code"], found["discount"] or "",
                 "" if found["max_discount_vnd"] is None else format_vnd(found["max_discount_vnd"]),
                 "" if found["min_spend_vnd"] is None else format_vnd(found["min_spend_vnd"]),
                 url, stamp, stamp))
            saved += cursor.rowcount
    return saved


def extract_dedup_keys(text: str, links: list[str]) -> list[str]:
    """Trích xuất các khóa định danh duy nhất (dedup keys) cho bài viết để chống đăng trùng giữa các kênh.

    Bao gồm:
    - Mã voucher (ví dụ: code:VIP25)
    - Link Shopee sạch (ví dụ: url:shopee.vn/m/goi-shopeevip hoặc url:shopee.vn/product/123/456)
    - Content hash của 120 ký tự chữ đầu tiên (loại bỏ dấu câu/khoảng trắng)
    """
    keys: list[str] = []

    # 1. Mã voucher
    for item in extract_voucher_codes(text):
        code = item.get("code")
        if code:
            keys.append(f"code:{code.upper()}")

    # 2. Link Shopee sạch
    for link in links:
        if not link:
            continue
        clean = _clean_shopee_url(link)
        try:
            parsed = urlparse(clean)
            host = (parsed.hostname or "").lower()
            if host in _ALLOWED_SHOPEE_HOSTS:
                path = parsed.path.rstrip("/")
                if path and path not in {"", "/"}:
                    keys.append(f"url:{host}{path}")
        except Exception:
            pass

    # 3. Content hash (bỏ ký tự đặc biệt, khoảng trắng, emoji)
    cleaned_text = re.sub(r"[\s\W_]+", "", text.lower())[:120]
    if len(cleaned_text) >= 25:
        keys.append(f"text:{hashlib.sha256(cleaned_text.encode('utf-8')).hexdigest()[:16]}")

    return list(dict.fromkeys(keys))


def is_duplicate_deal(repo: TrackingRepository, keys: list[str], now: datetime | None = None) -> tuple[bool, str | None]:
    """Kiểm tra xem bất kỳ khóa nào của bài viết đã được đăng trong vòng DEDUP_WINDOW chưa."""
    if not keys:
        return False, None
    moment = now or datetime.now(timezone.utc)
    since = (moment - DEDUP_WINDOW).strftime("%Y-%m-%dT%H:%M:%SZ")
    with repo.connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS relay_dedup (
                key TEXT PRIMARY KEY,
                channel_name TEXT NOT NULL,
                post_id INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        placeholders = ",".join("?" for _ in keys)
        row = conn.execute(
            f"SELECT key, channel_name, post_id FROM relay_dedup WHERE key IN ({placeholders}) AND created_at >= ? LIMIT 1",
            (*keys, since),
        ).fetchone()
        if row:
            return True, f"{row[0]} (đã đăng từ {row[1]} #{row[2]})"
    return False, None


def mark_deal_posted(repo: TrackingRepository, keys: list[str], channel_name: str, post_id: int, now: datetime | None = None) -> None:
    """Lưu các khóa định danh vào DB sau khi đăng thành công và dọn dẹp các khóa quá 48 giờ."""
    if not keys:
        return
    moment = now or datetime.now(timezone.utc)
    stamp = moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    expire_cutoff = (moment - timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with repo.connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS relay_dedup (
                key TEXT PRIMARY KEY,
                channel_name TEXT NOT NULL,
                post_id INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute("DELETE FROM relay_dedup WHERE created_at < ?", (expire_cutoff,))
        rows = [(k, channel_name, post_id, stamp) for k in keys]
        conn.executemany("INSERT OR REPLACE INTO relay_dedup (key, channel_name, post_id, created_at) VALUES (?, ?, ?, ?)", rows)


def _scan_channel(
    channel_name: str,
    repo: TrackingRepository,
    telegram: TelegramApi,
    affiliate_id: str,
    target_channel_id: int,
) -> None:
    state_key = f"relay_seen:{channel_name}"
    last_id_str = repo.get_state(state_key)
    last_id = int(last_id_str) if last_id_str and last_id_str.isdigit() else None

    url = f"https://t.me/s/{channel_name}"
    resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=REQUEST_TIMEOUT)
    if resp.status_code != 200:
        return

    posts = parse_channel_html(resp.text)
    if not posts:
        return

    # Lần đầu tiên chạy: chỉ lưu ID lớn nhất hiện tại, không gửi ồ ạt các tin cũ trong lịch sử
    if last_id is None:
        max_id = max(p["id"] for p in posts)
        repo.set_state(state_key, str(max_id))
        logger.info("[SaleRelay] Khởi tạo kênh %s với post_id=%s", channel_name, max_id)
        return

    new_posts = [p for p in posts if p["id"] > last_id]
    if not new_posts:
        return

    # Sắp xếp từ cũ đến mới để đăng đúng thứ tự
    new_posts.sort(key=lambda p: p["id"])

    for post in new_posts:
        text, first_link, buttons = process_post_content(post, affiliate_id)
        if not first_link and post.get("shopee_links"):
            key = (channel_name, post["id"])
            _failed[key] = _failed.get(key, 0) + 1
            if _failed[key] < RETRY_SCANS:
                logger.warning("[SaleRelay] bài %s chưa đổi được link nào, lượt sau thử lại", post["id"])
                return  # giữ nguyên mốc để không mất bài và không đảo thứ tự
            logger.warning("[SaleRelay] bài %s bỏ: %d lượt không đổi được link", post["id"], _failed[key])
        _failed.pop((channel_name, post["id"]), None)
        try:
            # Bài một link: link lưu mã là link đó; bài nhiều link không biết link nào của mã nào, để trống.
            store_codes(repo, channel_name, post["id"], post["text"],
                        first_link if len(post.get("shopee_links") or []) == 1 else None)
        except Exception as exc:
            logger.warning("[SaleRelay] store_codes error for post %s: %s", post["id"], exc)

        if not first_link:
            repo.set_state(state_key, str(post["id"]))
            continue

        # 1. Bài nhiều mã dễ dùng -> nhắn riêng khách còn lượt hôm nay. Xét trước bộ lọc trùng của kênh: bài tổng hợp
        # buổi chiều hay có vài link của buổi sáng, mà khách đã có mức tối đa riêng (đọc lại từng bài vì mỗi bài tốn một lượt).
        is_voucher = any(k in text.lower() for k in _SEND_WORDS)
        rich = is_voucher and usable_codes(text) >= DM_MIN_CODES
        if rich:
            try:
                record_post(repo, post["id"], text, buttons)
                enqueue_for_subscribers(repo, post["id"], text, buttons, get_subscribers(repo))
            except Exception as exc:
                logger.warning("[SaleRelay] enqueue_for_subscribers error for post %s: %s", post["id"], exc)

        # Check trùng deal giữa các kênh relay (bỏ qua nếu link/mã/nội dung đã phát gần đây)
        all_links = [first_link] + (post.get("shopee_links") or [])
        dedup_keys = extract_dedup_keys(post["text"], all_links)
        is_dup, dup_info = is_duplicate_deal(repo, dedup_keys)
        if is_dup:
            logger.info("[SaleRelay] Bỏ qua bài trùng %s từ %s: %s", post["id"], channel_name, dup_info)
            repo.set_state(state_key, str(post["id"]))
            continue

        sent_ok = False
        if is_voucher and not rich:
            try:
                record_post(repo, post["id"], text, buttons)
            except Exception as exc:
                logger.warning("[SaleRelay] record_post error for post %s: %s", post["id"], exc)
        keep_photo = (lambda data, pid=post["id"]: voucher_photos.save(pid, data)) if is_voucher else None
        try:
            # 2. Đăng vào kênh trung gian (ZT báo mã)
            sent_ok = send_to_channel(telegram, target_channel_id, text, post["photo_url"], buttons, keep_photo)
        except Exception as exc:
            logger.warning("[SaleRelay] send_to_channel error for post %s: %s", post["id"], exc)

        if sent_ok:
            try:
                mark_deal_posted(repo, dedup_keys, channel_name, post["id"])
            except Exception as exc:
                logger.debug("[SaleRelay] mark_deal_posted error: %s", exc)

        # Cập nhật post_id đã xử lý để tránh phát lại trùng lặp ở chu kỳ sau
        repo.set_state(state_key, str(post["id"]))
        logger.info("[SaleRelay] Đã chuyển tiếp bài %s từ %s (sent_ok=%s)", post["id"], channel_name, sent_ok)

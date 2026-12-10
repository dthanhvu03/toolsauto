"""«Người mua nói gì» trên thẻ deal: đánh giá thật của người mua Shopee, không qua AI (chủ bot duyệt 09/12).

Mỗi món lấy tỉ lệ đánh giá 4–5★ (từ `rating_by_star` của Shopee), tối đa hai nhãn khen nhiều nhất («Đóng Gói Cẩn Thận
1.445») và MỘT câu nguyên văn của người mua 4–5★: ngắn, rõ ý, không link / số điện thoại. Câu dài thì cắt ở cuối câu
hoặc dấu phẩy, thêm «…»; không sửa chữ nào của khách.

Hai nguồn, nguồn trước lỗi thì sang nguồn sau (không phụ thuộc một cách):
1. ChoCode `get_item_ratings` (1 lượt / món). Khoá dùng chung với Cashbot (10 lượt / phút), nên mỗi món cách
   CHOCODE_GAP giây.
2. Cầu nối shopee-mcp `/api/product_reviews` (mở trang sản phẩm bằng tài khoản mua, xếp hàng chung với link rút gọn
   của Cashbot) — chỉ dùng khi ChoCode lỗi, mỗi món cách BRIDGE_GAP giây.

Chống antibot: một luồng nền đọc từng món; đánh giá ít đổi nên mỗi món đọc lại sau REFRESH; nguồn báo chặn / hết lượt
→ nguồn đó nghỉ COOLDOWN; trang web không bao giờ chờ nguồn.

Bấm mới xem (chủ bot 10/12/2026: «khách cần bấm vào xem review thì mới hiển thị, làm tất cả sản phẩm trên web»): thẻ món
nào cũng có ô «Xem đánh giá» gập sẵn. Món chưa có trong đệm thì lúc khách bấm mới đọc đúng món đó (`lookup`), chỉ qua
ON_DEMAND_SOURCES, cách nhau ON_DEMAND_GAP giây, tối đa ON_DEMAND_DAILY lượt / ngày (lượt ChoCode dùng chung với Cashbot).
"""

from __future__ import annotations

import json
import logging
import random
import re
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

logger = logging.getLogger("store_bot")

CACHE_PATH = Path(__file__).resolve().parents[2] / "storage/db/config/site_buyer_reviews.json"
CHOCODE_URL = "https://shopee-api.chocode.com.vn/v1/shopee/get_item_ratings"
REFRESH = 3 * 86400
RETRY = 12 * 3600
COOLDOWN = 6 * 3600
CHOCODE_GAP = (20.0, 40.0)
BRIDGE_GAP = (90.0, 180.0)
MAX_ITEMS = 60
MAX_QUOTES = 8  # chủ bot 10/12/2026: lọc nhiều đánh giá có chữ để khách xem được nhiều hơn
MAX_TAGS = 4
ROWS = 20  # đánh giá mỗi lượt ChoCode (cùng 1 lượt dù lấy 6 hay 20); ChoCode từ chối thì lùi về ROWS_FALLBACK
ROWS_FALLBACK = 6
FMT = 2  # đệm ghi trước FMT (6 đánh giá / lượt, 3 câu) → đọc lại ngay, không chờ REFRESH
ON_DEMAND_SOURCES = ("chocode",)  # cầu nối shopee-mcp xếp hàng chung với link rút gọn Cashbot: không cho khách bấm gọi
ON_DEMAND_GAP = 12.0  # ≤ 5 lượt / phút; ChoCode giới hạn 10 lượt / phút cho cả khoá
ON_DEMAND_DAILY = 100
ON_DEMAND_WAIT = 15.0  # khách bấm cùng lúc: chờ lượt trước tối đa bấy nhiêu giây
ICT = timezone(timedelta(hours=7))
QUOTE_MIN, QUOTE_MAX = 25, 200  # bảng đánh giá (PLAN-213) đủ chỗ cho câu dài hơn thẻ cũ
MIN_TAG = 10  # nhãn khen ít hơn 10 lượt chưa nói lên gì
BLOCKED = ("auth_required", "captcha", "antibot", "429", "418", "403", "402", "quota")

_LINK = re.compile(r"https?://|www\.|\.com|\.vn\b|zalo|fb\.|facebook", re.I)
_PHONE = re.compile(r"\d[\d .\-]{7,}\d")
_REPEAT = re.compile(r"(.)\1{4,}")  # «dddddd», «.......» — chữ độn lấy xu
_SPACE = re.compile(r"\s+")
_SENTENCE = re.compile(r"(?<=[.!?…])\s+|\n+")
# Dòng mẫu Shopee điền sẵn: «Chất lượng sản phẩm:tốt», «Tay cầm:tay cam vua van…» — trả lời theo mẫu, không phải câu khách tự viết.
_TEMPLATE = re.compile(r"^\s*[^\W\d][^:\d\n]{1,30}:[^\n]*$", re.M)
_BULLET = re.compile(r"^\s*[-•*+]\s*", re.M)


@dataclass(frozen=True)
class Review:
    stars: tuple[int, int, int, int, int]  # số đánh giá 1★…5★
    quote: str = ""  # câu hay nhất (đệm cũ); câu đầy đủ ở `quotes`
    quote_star: int = 0
    author: str = ""
    tags: tuple[tuple[str, int], ...] = field(default_factory=tuple)
    quotes: tuple[tuple[str, int, str], ...] = field(default_factory=tuple)  # (câu, sao, người viết), tối đa MAX_QUOTES

    @property
    def total(self) -> int:
        return sum(self.stars)

    @property
    def happy(self) -> int:
        """% đánh giá 4–5★ (làm tròn xuống, để 99,6% không thành 100%)."""
        return (self.stars[3] + self.stars[4]) * 100 // self.total if self.total else 0


Fetch = Callable[[int, int], dict]  # (shop_id, item_id) → {"stars": [5 số], "rows": [{star, comment, author}], "tags": [[tên, số]]}


def _snippet(comment: str) -> str:
    """Đoạn đầu nguyên văn, dài QUOTE_MIN–QUOTE_MAX ký tự; không cắt được gọn thì ''."""
    text = _SPACE.sub(" ", _BULLET.sub("", _TEMPLATE.sub("", comment))).strip()
    if len(text) < QUOTE_MIN or _LINK.search(text) or _PHONE.search(text) or _REPEAT.search(text):
        return ""
    if len(text) <= QUOTE_MAX:
        return text
    taken = ""
    for part in _SENTENCE.split(text):
        if len(taken) + len(part) + 1 > QUOTE_MAX:
            break
        taken = f"{taken} {part}".strip()
    if len(taken) >= QUOTE_MIN:
        return taken + ("" if taken.endswith(("…", ".", "!", "?")) else "…")
    cut = text[:QUOTE_MAX - 1]
    at = max(cut.rfind(","), cut.rfind(";"))
    if at < QUOTE_MIN:
        at = cut.rfind(" ")
    return cut[:at].rstrip(" ,;") + "…" if at >= QUOTE_MIN else ""


def pick_many(rows: Iterable[dict], limit: int = MAX_QUOTES) -> list[tuple[str, int, str]]:
    """Câu của người mua 4–5★, ưu tiên nhiều lượt thích rồi đầy đủ ý; bỏ câu trùng."""
    ranked: list[tuple[tuple[int, int], str, int, str]] = []
    for row in rows:
        try:
            star = int(row.get("star") or 0)
            quote = _snippet(str(row.get("comment") or ""))
            likes = int(row.get("likes") or 0)
        except (TypeError, ValueError, AttributeError):
            continue
        if star < 4 or not quote or any(quote == r[1] for r in ranked):
            continue
        ranked.append(((likes, min(len(quote), 90)), quote, star, str(row.get("author") or "")[:24]))
    ranked.sort(key=lambda r: r[0], reverse=True)
    return [(q, star, author) for _rank, q, star, author in ranked[:limit]]


def pick(rows: Iterable[dict]) -> tuple[str, int, str]:
    """(câu trích, số sao, người viết) — câu hay nhất; không có thì rỗng."""
    best = pick_many(rows, 1)
    return best[0] if best else ("", 0, "")


def build(raw: dict) -> Review | None:
    try:
        stars = tuple(max(0, int(n)) for n in raw["stars"])
    except (KeyError, TypeError, ValueError):
        return None
    if len(stars) != 5 or not sum(stars):
        return None
    quotes = pick_many(raw.get("rows") or [])
    quote, star, author = quotes[0] if quotes else ("", 0, "")
    tags = []
    for tag in raw.get("tags") or []:
        try:
            name, count = str(tag[0]).strip(), int(tag[1])
        except (TypeError, ValueError, IndexError):
            continue
        if name and count >= MIN_TAG and len(name) <= 40:
            tags.append((name, count))
    tags.sort(key=lambda t: -t[1])
    return Review(stars, quote, star, author, tuple(tags[:MAX_TAGS]), tuple(quotes))  # type: ignore[arg-type]


def _raise(response: requests.Response, body: object) -> None:
    detail = body.get("detail") or body.get("error_msg") or body.get("error") if isinstance(body, dict) else ""
    raise RuntimeError(f"{response.status_code} {detail or ''}".strip())


def chocode_reviews(api_key: str, url: str = CHOCODE_URL) -> Fetch:
    def fetch(shop_id: int, item_id: int) -> dict:
        params = {"shop_id": shop_id, "item_id": item_id, "limit": ROWS, "offset": 0, "type": 0}
        response = requests.get(url, params=params, headers={"X-API-Key": api_key}, timeout=30)
        if response.status_code in (400, 422):  # nguồn không nhận ROWS: lấy như cũ
            response = requests.get(url, params={**params, "limit": ROWS_FALLBACK}, headers={"X-API-Key": api_key},
                                    timeout=30)
        try:
            body = response.json()
        except ValueError:
            body = {}
        data = body.get("data") if isinstance(body, dict) else None
        summary = data.get("item_rating_summary") if isinstance(data, dict) else None
        if response.status_code != 200 or not isinstance(summary, dict):
            _raise(response, body)
        by_star = summary.get("rating_by_star") or {}
        return {"stars": [by_star.get(f"{n}_star", 0) for n in range(1, 6)],
                "rows": [{"star": r.get("rating_star"), "comment": r.get("comment"), "likes": r.get("like_count"),
                          "author": r.get("author_username")} for r in data.get("ratings") or [] if isinstance(r, dict)],
                "tags": [[t.get("name"), t.get("count")] for t in data.get("rating_tag_filters") or [] if isinstance(t, dict)]}

    return fetch


def bridge_reviews(base_url: str) -> Fetch:
    url = base_url.rstrip("/") + "/api/product_reviews"

    def fetch(shop_id: int, item_id: int) -> dict:
        response = requests.get(url, params={"shop_id": shop_id, "item_id": item_id, "filter": "all", "page": 1}, timeout=60)
        try:
            body = response.json()
        except ValueError:
            body = {}
        reviews = body.get("reviews") if isinstance(body, dict) else None
        summary = reviews.get("summary") if isinstance(reviews, dict) else None
        if response.status_code != 200 or not isinstance(summary, dict):
            _raise(response, body)
        stars = summary.get("stars") or {}
        return {"stars": [stars.get(str(n), 0) for n in range(1, 6)],
                "rows": [{"star": r.get("star"), "comment": r.get("comment"), "likes": r.get("like_count"),
                          "author": r.get("author")} for r in reviews.get("reviews") or [] if isinstance(r, dict)],
                "tags": []}

    return fetch


@dataclass
class Source:
    name: str
    fetch: Fetch
    gap: tuple[float, float]
    rest_until: float = 0.0


class BuyerReviews:
    def __init__(self, sources: list[Source], cache_path: Path | None = CACHE_PATH, clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep, background: bool = True):
        self._sources, self._cache_path, self._clock, self._sleep = sources, cache_path, clock, sleep
        self._background = background
        self._lock = threading.Lock()
        self._busy = False
        self._items: dict[int, tuple[float, bool, Review | None]] = {}  # item → (lúc đọc, đọc được, đánh giá)
        self._demand_lock = threading.Lock()
        self._demand_last = 0.0
        self._demand_day = ""
        self._demand_count = 0
        self._read()

    def _read(self) -> None:
        if self._cache_path is None or not self._cache_path.exists():
            return
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8"))
            rest = data.get("rest") or {}
            for source in self._sources:
                source.rest_until = float(rest.get(source.name) or 0)
            old = int(data.get("fmt") or 1) < FMT
            for k, v in data["items"].items():
                review = Review(tuple(v[2][0]), v[2][1], v[2][2], v[2][3], tuple(tuple(t) for t in v[2][4]),
                                tuple(tuple(q) for q in (v[2][5] if len(v[2]) > 5 else []))) if v[2] else None
                # Câu lưu theo bộ lọc cũ mà bộ lọc nay loại (vd dòng mẫu «Tay cầm:…») → đọc lại ngay, không chờ REFRESH.
                stale = old or bool(review and review.quote and not _snippet(review.quote.rstrip("…")))
                self._items[int(k)] = (0.0 if stale else float(v[0]), bool(v[1]), review)
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            logger.warning("[Site] tệp đệm đánh giá hỏng: %s", type(exc).__name__)

    def _write(self) -> None:
        if self._cache_path is None:
            return
        with self._lock:
            data = {"fmt": FMT, "rest": {s.name: s.rest_until for s in self._sources},
                    "items": {str(k): [at, ok, [list(r.stars), r.quote, r.quote_star, r.author, [list(t) for t in r.tags],
                                                [list(q) for q in r.quotes]]
                                       if r else None] for k, (at, ok, r) in self._items.items()}}
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self._cache_path)
        except OSError as exc:
            logger.warning("[Site] không ghi được tệp đệm đánh giá: %s", type(exc).__name__)

    def get(self, item_id: int) -> Review | None:
        with self._lock:
            hit = self._items.get(item_id)
            return hit[2] if hit else None

    def lookup(self, shop_id: int, item_id: int) -> tuple[bool, Review | None]:
        """Khách bấm «Xem đánh giá»: (đã có câu trả lời, đánh giá). Có trong đệm thì trả ngay; chưa có / quá hạn thì đọc
        đúng món này qua ON_DEMAND_SOURCES. Hết lượt ngày, nguồn đang nghỉ, đông khách → (False, bản cũ nếu có)."""
        now = self._clock()
        with self._lock:
            hit = self._items.get(item_id)
            due = self._due(item_id, now)
        old = hit[2] if hit else None
        if not due:
            return bool(hit and hit[1]), old
        source = next((s for s in self._sources if s.name in ON_DEMAND_SOURCES), None)
        if source is None or not self._demand_lock.acquire(timeout=ON_DEMAND_WAIT):
            return old is not None, old
        try:
            now = self._clock()
            day = datetime.fromtimestamp(now, ICT).strftime("%Y-%m-%d")
            if day != self._demand_day:
                self._demand_day, self._demand_count = day, 0
            if now < source.rest_until or self._demand_count >= ON_DEMAND_DAILY:
                return old is not None, old
            wait = self._demand_last + ON_DEMAND_GAP - now
            if wait > 0:
                self._sleep(wait)
            self._demand_last, self._demand_count = self._clock(), self._demand_count + 1
            try:
                review, ok = build(source.fetch(shop_id, item_id)), True
            except Exception as exc:
                reason = str(exc) or type(exc).__name__
                if any(mark in reason.lower() for mark in BLOCKED):
                    with self._lock:
                        source.rest_until = self._clock() + COOLDOWN
                logger.warning("[Site] đánh giá khách bấm %s qua %s lỗi: %s", item_id, source.name, reason[:80])
                review, ok = None, False
        finally:
            self._demand_lock.release()
        with self._lock:
            self._items[item_id] = (self._clock(), ok, review if ok else old)
        self._write()
        return (True, review) if ok else (old is not None, old)

    def _due(self, item_id: int, now: float) -> bool:
        hit = self._items.get(item_id)
        return hit is None or now - hit[0] >= (REFRESH if hit[1] else RETRY)

    def want(self, pairs: Iterable[tuple[int, int]]) -> None:
        """Món chưa đọc / quá hạn → một luồng nền đọc lần lượt, giãn cách ngẫu nhiên."""
        now = self._clock()
        with self._lock:
            if self._busy or not any(s.rest_until <= now for s in self._sources):
                return
            todo = [p for p in dict.fromkeys(pairs) if self._due(p[1], now)][:MAX_ITEMS]
            if not todo:
                return
            self._busy = True
        if self._background:
            threading.Thread(target=self._run, args=(todo,), name="site-buyer-reviews", daemon=True).start()
        else:
            self._run(todo)

    def _one(self, shop_id: int, item_id: int) -> tuple[Source | None, Review | None, bool]:
        """(nguồn đã gọi cuối, đánh giá, đọc được). Nguồn báo chặn → nghỉ COOLDOWN; lỗi thường → thử nguồn sau."""
        used = None
        for source in self._sources:
            if self._clock() < source.rest_until:
                continue
            if used is not None:
                self._sleep(random.uniform(*used.gap))
            used = source
            try:
                return source, build(source.fetch(shop_id, item_id)), True
            except Exception as exc:
                reason = str(exc) or type(exc).__name__
                if any(mark in reason.lower() for mark in BLOCKED):
                    with self._lock:
                        source.rest_until = self._clock() + COOLDOWN
                    logger.warning("[Site] đánh giá: %s báo chặn / hết lượt (%s), nghỉ %s giờ",
                                   source.name, reason[:60], COOLDOWN // 3600)
                else:
                    logger.warning("[Site] đánh giá %s qua %s lỗi: %s", item_id, source.name, reason[:80])
        return used, None, False

    def _run(self, todo: list[tuple[int, int]]) -> None:
        try:
            last: Source | None = None
            for shop_id, item_id in todo:
                if not any(self._clock() >= s.rest_until for s in self._sources):
                    return
                if last is not None:
                    self._sleep(random.uniform(*last.gap))
                last, review, ok = self._one(shop_id, item_id)
                with self._lock:
                    old = self._items.get(item_id, (0, False, None))[2]
                    self._items[item_id] = (self._clock(), ok, review if ok else old)
                self._write()
        finally:
            with self._lock:
                self._busy = False
            self._write()

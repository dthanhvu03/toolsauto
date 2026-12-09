"""«Mẫu giống, giá thấp hơn» trên thẻ deal (chủ bot yêu cầu 09/12): ChoCode `get_image_search_cheaper_options`.

Shopee tìm theo ẢNH của món, sắp giá tăng dần. Lượt thử 09/12 (túi HAPAS 497K) cho thấy kết quả thô lẫn hàng rác: món đầu
là miếng dán khoá túi 35K, nhiều món 0–2 lượt bán. Nên chỉ giữ món:
- giá MIN_RATIO–MAX_RATIO giá deal (rẻ hơn thật, không phải phụ kiện), còn hàng, trạng thái bình thường;
- đánh giá ≥ MIN_STAR, ≥ MIN_RATINGS lượt đánh giá, đã bán ≥ MIN_SOLD;
- tên chung ≥ MIN_COMMON chữ có nghĩa với tên deal (miếng dán khoá «túi» chỉ chung chữ «túi» → bỏ), và cùng loại món:
  có cả hai chữ đầu tên deal (09/12 lọt: dập ghim cho giá đỡ điện thoại Deli Bear, vòng tay cho vòng cổ thú cưng);
- không phải hàng tặng («[GIFT]…»); cùng lượng / cỡ (deal ghi 1kg, 140x70 thì món kia cũng vậy) và cùng số món combo
  (combo 2 túi, «2 áo» không so với 1);
- mỗi shop một món, khác shop / món của deal; tối đa MAX_ALTS món.

Chỉ một nguồn (cầu nối shopee-mcp không có tìm theo ảnh): ChoCode lỗi thì thẻ không hiện phần này, không ảnh hưởng gì
khác. Mỗi món một lượt gọi, luồng nền cách GAP giây (khoá dùng chung Cashbot, 10 lượt / phút), đọc lại sau REFRESH; báo
chặn / hết lượt → nghỉ COOLDOWN. Giá hiện là giá lúc đọc («~»); khách bấm thì Cashbot báo giá và tiền hoàn thật.
"""

from __future__ import annotations

import json
import logging
import random
import re
import threading
import time
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import requests

logger = logging.getLogger("store_bot")

CACHE_PATH = Path(__file__).resolve().parents[2] / "storage/db/config/site_cheaper.json"
URL = "https://shopee-api.chocode.com.vn/v1/shopee/get_image_search_cheaper_options"
IMAGE = "https://down-vn.img.susercontent.com/file/{}_tn"
UNIT = 100_000
REFRESH = 3 * 86400
RETRY = 12 * 3600
COOLDOWN = 6 * 3600
GAP = (20.0, 40.0)
MAX_ITEMS = 60
LIMIT = 30  # một lượt gọi lấy 30 ứng viên rẻ nhất
MIN_RATIO, MAX_RATIO = 0.25, 0.85
MIN_STAR, MIN_RATINGS, MIN_SOLD = 4.6, 20, 100
MIN_COMMON = 2
MAX_ALTS = 3
BLOCKED = ("captcha", "antibot", "429", "418", "403", "402", "quota")

_WORD = re.compile(r"[^\W\d_]{2,}")
# Chữ chung chung không nói lên món gì.
_STOP = {"nam", "nữ", "cho", "và", "các", "loại", "mẫu", "mới", "hàng", "chính", "hãng", "cao", "cấp", "giá", "rẻ",
         "siêu", "hot", "sale", "set", "combo", "free", "ship", "freeship", "tặng", "kèm", "phong", "cách", "thời",
         "trang", "đẹp", "xinh", "size", "màu", "nhiều", "có", "không", "với", "của", "một", "dùng", "loai", "kiểu"}


_GIFT = re.compile(r"\b(gift|quà tặng|hàng tặng|tặng kèm không bán|không bán)\b|\[\s*(gift|quà|tặng)", re.I)
# Lượng của món: «1.4KG», «500ml», «34 viên»… và số món trong combo: «combo 2», «x2», «2 túi».
_AMOUNT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(kg|gr|g|ml|lít|l|viên|miếng|tờ|cuộn)(?![\w])", re.I)
_PACK = re.compile(r"(?<![^\W\d_])(?:combo|set|bộ|x)\s*(\d{1,2})\b|\b(\d{1,2})\s*(?:túi|chai|hộp|gói|lon|cái|chiếc|đôi|áo|quần|bộ)\b",
                   re.I)
_SIZE = re.compile(r"(\d{2,4})\s*[x*×]\s*(\d{2,4})\s*(?:cm|mm|m)?\b", re.I)  # «140x70cm», «70*140»


_TAGS = re.compile(r"\[[^\]]*\]|\([^)]*\)|【[^】]*】")


def _head(name: str) -> list[str]:
    """Hai chữ có nghĩa đầu tên (bỏ nhãn [..]): thường là loại món — «Giá đỡ…», «Hộp đựng…», «Túi xách…»."""
    text = unicodedata.normalize("NFC", _TAGS.sub(" ", name)).lower()
    return [w for w in _WORD.findall(text) if w not in _STOP][:2]


def same_kind(deal: str, alt: str) -> bool:
    """Cùng loại món: tên món kia có cả hai chữ đầu tên deal (giá đỡ điện thoại Deli Bear không so với dập ghim Deli Bear,
    vòng cổ thú cưng không so với vòng tay)."""
    return set(_head(deal)) <= _words(alt)


def _amounts(name: str) -> set[str]:
    text = unicodedata.normalize("NFC", name)
    return ({f"{float(n.replace(',', '.')):g}{u.lower().replace('gr', 'g').replace('lít', 'l')}" for n, u in _AMOUNT.findall(text)}
            | {"x".join(sorted((a, b), key=int)) for a, b in _SIZE.findall(text)})


def _pack(name: str) -> int:
    """Số món trong combo (1 nếu không ghi)."""
    counts = [int(a or b) for a, b in _PACK.findall(unicodedata.normalize("NFC", name)) if int(a or b) >= 2]
    return max(counts, default=1)


def same_amount(deal: str, alt: str) -> bool:
    """Không so món 1 túi với combo 2 túi, hay gói 1kg với gói 1,4kg."""
    if _pack(deal) != _pack(alt):
        return False
    want = _amounts(deal)
    return not want or bool(want & _amounts(alt))


def fits(deal: str, alt: str) -> bool:
    """Các luật theo tên: cùng loại, cùng lượng / cỡ / số món combo, không phải hàng tặng."""
    return same_kind(deal, alt) and same_amount(deal, alt) and not _GIFT.search(alt)


@dataclass(frozen=True)
class Alt:
    item_id: int
    shop_id: int
    name: str
    image: str  # mã ảnh Shopee
    price: int
    star: float
    sold: int

    @property
    def thumb(self) -> str:
        return IMAGE.format(self.image) if re.fullmatch(r"[\w-]{8,80}", self.image) else ""


def _words(name: str) -> set[str]:
    text = unicodedata.normalize("NFC", name).lower()
    return {w for w in _WORD.findall(text) if w not in _STOP}


def pick(rows: Iterable[dict], shop_id: int, item_id: int, name: str, price: int) -> list[Alt]:
    """Món giống, rẻ hơn thật và đáng tin từ kết quả thô, rẻ nhất trước."""
    want = _words(name)
    found: dict[int, Alt] = {}
    for row in rows:
        try:
            basic = row.get("item_basic") or row
            alt_price = int(basic.get("price") or 0) // UNIT
            rating = basic.get("item_rating") or {}
            counts = rating.get("rating_count") or [0]
            alt = Alt(int(basic["itemid"]), int(basic["shopid"]), str(basic.get("name") or "").strip()[:120],
                      str(basic.get("image") or ""), alt_price, float(rating.get("rating_star") or 0),
                      int(basic.get("historical_sold") or 0))
            ok = (alt.item_id != item_id and alt.shop_id != shop_id and alt.name
                  and MIN_RATIO * price <= alt.price <= MAX_RATIO * price
                  and int(basic.get("stock") or 0) > 0 and basic.get("item_status", "normal") == "normal"
                  and alt.star >= MIN_STAR and int(counts[0] or 0) >= MIN_RATINGS and alt.sold >= MIN_SOLD
                  and len(want & _words(alt.name)) >= MIN_COMMON
                  and fits(name, alt.name))
        except (TypeError, ValueError, KeyError, AttributeError, IndexError):
            continue
        if ok and (alt.shop_id not in found or alt.price < found[alt.shop_id].price):
            found[alt.shop_id] = alt
    return sorted(found.values(), key=lambda a: a.price)[:MAX_ALTS]


Fetch = Callable[[str], list[dict]]  # ảnh món → kết quả thô


def chocode_cheaper(api_key: str, url: str = URL) -> Fetch:
    def fetch(image_url: str) -> list[dict]:
        response = requests.post(url, json={"image_url": image_url, "limit": LIMIT, "offset": 0},
                                 headers={"X-API-Key": api_key}, timeout=40)
        try:
            body = response.json()
        except ValueError:
            body = {}
        data = body.get("data") if isinstance(body, dict) else None
        if response.status_code != 200 or not isinstance(data, dict):
            detail = (body.get("detail") or body.get("error_msg")) if isinstance(body, dict) else ""
            raise RuntimeError(f"{response.status_code} {detail or ''}".strip())
        return [row for row in data.get("items") or [] if isinstance(row, dict)]

    return fetch


@dataclass(frozen=True)
class Want:
    shop_id: int
    item_id: int
    name: str
    price: int
    image: str  # link ảnh đầy đủ của deal


class Cheaper:
    def __init__(self, fetch: Fetch | None, cache_path: Path | None = CACHE_PATH, clock: Callable[[], float] = time.time,
                 sleep: Callable[[float], None] = time.sleep, background: bool = True):
        self._fetch, self._cache_path, self._clock, self._sleep = fetch, cache_path, clock, sleep
        self._background = background
        self._lock = threading.Lock()
        self._busy = False
        self._rest_until = 0.0
        self._items: dict[int, tuple[float, bool, int, list[Alt]]] = {}  # deal → (lúc đọc, đọc được, giá deal lúc đọc, món)
        self._read()

    def _read(self) -> None:
        if self._cache_path is None or not self._cache_path.exists():
            return
        try:
            data = json.loads(self._cache_path.read_text(encoding="utf-8"))
            self._rest_until = float(data.get("rest_until") or 0)
            self._items = {int(k): (float(v[0]), bool(v[1]), int(v[2]), [Alt(*row) for row in v[3]])
                           for k, v in data["items"].items()}
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            logger.warning("[Site] tệp đệm món rẻ hơn hỏng: %s", type(exc).__name__)

    def _write(self) -> None:
        if self._cache_path is None:
            return
        with self._lock:
            data = {"rest_until": self._rest_until,
                    "items": {str(k): [at, ok, paid, [[a.item_id, a.shop_id, a.name, a.image, a.price, a.star, a.sold]
                                                      for a in alts]] for k, (at, ok, paid, alts) in self._items.items()}}
        try:
            self._cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._cache_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self._cache_path)
        except OSError as exc:
            logger.warning("[Site] không ghi được tệp đệm món rẻ hơn: %s", type(exc).__name__)

    def get(self, item_id: int, price: int, name: str = "") -> list[Alt]:
        """Món rẻ hơn deal giá `price` hiện tại (giá deal giảm thêm thì món không còn rẻ hơn bị bỏ). Lọc lại theo tên
        lúc hiển thị, để món lưu theo luật cũ không hiện sai."""
        with self._lock:
            hit = self._items.get(item_id)
            alts = hit[3] if hit else []
        return [a for a in alts if a.price <= MAX_RATIO * price and (not name or fits(name, a.name))]

    def _due(self, want: Want, now: float) -> bool:
        hit = self._items.get(want.item_id)
        if hit is None:
            return True
        dropped = want.price < hit[2] * 0.8  # deal giảm thêm hơn 20%: món đã đọc có thể không còn rẻ hơn, đọc lại sớm
        return now - hit[0] >= (REFRESH if hit[1] and not dropped else RETRY)

    def want(self, wants: Iterable[Want]) -> None:
        """Deal chưa đọc / quá hạn → một luồng nền đọc lần lượt, giãn cách ngẫu nhiên."""
        if self._fetch is None:
            return
        now = self._clock()
        with self._lock:
            if self._busy or now < self._rest_until:
                return
            todo = list({w.item_id: w for w in wants if w.image and self._due(w, now)}.values())[:MAX_ITEMS]
            if not todo:
                return
            self._busy = True
        if self._background:
            threading.Thread(target=self._run, args=(todo,), name="site-cheaper", daemon=True).start()
        else:
            self._run(todo)

    def _run(self, todo: list[Want]) -> None:
        try:
            for n, want in enumerate(todo):
                if n:
                    self._sleep(random.uniform(*GAP))
                try:
                    alts = pick(self._fetch(want.image), want.shop_id, want.item_id, want.name, want.price)
                    with self._lock:
                        self._items[want.item_id] = (self._clock(), True, want.price, alts)
                except Exception as exc:
                    reason = str(exc) or type(exc).__name__
                    with self._lock:
                        old = self._items.get(want.item_id, (0, False, want.price, []))
                        self._items[want.item_id] = (self._clock(), False, old[2], old[3])
                    if any(mark in reason.lower() for mark in BLOCKED):
                        with self._lock:
                            self._rest_until = self._clock() + COOLDOWN
                        logger.warning("[Site] món rẻ hơn: ChoCode báo chặn / hết lượt (%s), nghỉ %s giờ",
                                       reason[:60], COOLDOWN // 3600)
                        return
                    logger.warning("[Site] món rẻ hơn %s lỗi: %s", want.item_id, reason[:80])
                self._write()
        finally:
            with self._lock:
                self._busy = False
            self._write()

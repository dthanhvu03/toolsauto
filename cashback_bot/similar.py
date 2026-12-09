"""«Mẫu giống, giá thấp hơn» (chủ bot yêu cầu 09/12): ChoCode `get_image_search_cheaper_options`.

Một bộ luật cho hai nơi: thẻ deal trên web chondogiadung (`store_bot/site/cheaper.py`, đọc nền) và nút
«🔎 Mẫu giống rẻ hơn» trên thẻ link Shopee của Cashbot (`Finder`, khách bấm mới đọc).

Shopee tìm theo ẢNH của món, sắp giá tăng dần. Lượt thử 09/12 (túi HAPAS 497K) cho thấy kết quả thô lẫn hàng rác: món đầu
là miếng dán khoá túi 35K, nhiều món 0–2 lượt bán. Nên chỉ giữ món:
- giá MIN_RATIO–MAX_RATIO giá deal (rẻ hơn thật, không phải phụ kiện), còn hàng, trạng thái bình thường;
- đánh giá ≥ MIN_STAR, ≥ MIN_RATINGS lượt đánh giá, đã bán ≥ MIN_SOLD;
- tên chung ≥ MIN_COMMON chữ có nghĩa với tên deal (miếng dán khoá «túi» chỉ chung chữ «túi» → bỏ), và cùng loại món:
  có cả hai chữ đầu tên deal (09/12 lọt: dập ghim cho giá đỡ điện thoại Deli Bear, vòng tay cho vòng cổ thú cưng);
- không phải hàng tặng («[GIFT]…»); cùng lượng / cỡ (deal ghi 1kg, 140x70 thì món kia cũng vậy) và cùng số món combo
  (combo 2 túi, «2 áo» không so với 1);
- mỗi shop một món, khác shop / món của deal; tối đa MAX_ALTS món.

Bot: khoá ChoCode dùng chung (10 lượt / phút, cả lượt soát giá deal và web), nên mỗi khách bấm cách USER_GAP, cả bot
tối đa DAILY_CAP lượt / ngày, hai lượt gọi cách nhau ≥ CALL_GAP; kết quả lưu theo món REFRESH (món web đã đọc thì dùng
luôn tệp đệm của web, không gọi). ChoCode báo chặn / hết lượt → nghỉ COOLDOWN.
"""

from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from cashback_bot.messages import BotReply
from cashback_bot.money import format_vnd

logger = logging.getLogger("cashback_bot")

URL = "https://shopee-api.chocode.com.vn/v1/shopee/get_image_search_cheaper_options"
IMAGE = "https://down-vn.img.susercontent.com/file/{}_tn"
UNIT = 100_000
REFRESH = 3 * 86400
RETRY = 12 * 3600
COOLDOWN = 6 * 3600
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


def still_cheaper(alts: Iterable[Alt], price: int, name: str = "") -> list[Alt]:
    """Lọc lại lúc hiển thị: giá deal giảm thêm thì món không còn rẻ hơn bị bỏ; món lưu theo luật tên cũ cũng bỏ."""
    return [a for a in alts if a.price <= MAX_RATIO * price and (not name or fits(name, a.name))]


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


def blocked(reason: str) -> bool:
    return any(mark in reason.lower() for mark in BLOCKED)


def load_items(path: Path | None) -> tuple[float, dict[int, tuple[float, bool, int, list[Alt]]]]:
    """Tệp đệm (dùng chung dạng với web): (nghỉ tới, món → (lúc đọc, đọc được, giá deal lúc đọc, các món rẻ hơn))."""
    if path is None or not path.exists():
        return 0.0, {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return float(data.get("rest_until") or 0), {
            int(k): (float(v[0]), bool(v[1]), int(v[2]), [Alt(*row) for row in v[3]]) for k, v in data["items"].items()}
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        logger.warning("[Similar] tệp đệm món rẻ hơn %s hỏng: %s", path.name, type(exc).__name__)
        return 0.0, {}


def save_items(path: Path | None, rest_until: float, items: dict[int, tuple[float, bool, int, list[Alt]]]) -> None:
    if path is None:
        return
    data = {"rest_until": rest_until,
            "items": {str(k): [at, ok, paid, [[a.item_id, a.shop_id, a.name, a.image, a.price, a.star, a.sold]
                                              for a in alts]] for k, (at, ok, paid, alts) in items.items()}}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    except OSError as exc:
        logger.warning("[Similar] không ghi được tệp đệm %s: %s", path.name, type(exc).__name__)


# --- Nút trên thẻ link Cashbot ------------------------------------------------------------------------------------

CONFIG_DIR = Path(__file__).resolve().parents[1] / "storage/db/config"
BOT_CACHE = CONFIG_DIR / "bot_similar.json"
SITE_CACHE = CONFIG_DIR / "site_cheaper.json"  # web đọc nền các món deal trang chủ
CALLBACK = "u:sm:"
BUTTON = "🔎 Mẫu giống rẻ hơn"
USER_GAP = 60
DAILY_CAP = 150
CALL_GAP = 8.0
MAX_KEEP = 2000

WORKING = "🔎 Đang tìm mẫu giống giá thấp hơn, khoảng nửa phút nữa bot gửi nhé."
TOO_SOON = "Bạn vừa tìm xong, đợi khoảng 1 phút rồi bấm lại nhé."
BUSY = "Hôm nay lượt tìm mẫu rẻ hơn đã hết, mai bạn bấm lại nhé."
NO_LINK = "Không thấy món của nút này nữa, bạn dán lại link món nhé."
FAILED = "🔎 Tạm thời chưa tìm được mẫu giống rẻ hơn cho <b>{name}</b>. Bạn bấm lại sau ít phút nhé."
NONE_FOUND = ("🔎 Chưa thấy mẫu nào giống <b>{name}</b> mà rẻ hơn rõ rệt.\n\n"
              "Bot chỉ gợi ý món cùng loại, cùng cỡ / lượng, từ 4,6 sao và bán từ 100 cái. Món bạn chọn đang là lựa chọn ổn.")
NOTE = "Shop khác nên chất lượng có thể khác. Bấm một món để bot báo giá và tiền hoàn trước khi mua."


def card_row(link_id: int | None) -> tuple:
    """Hàng nút 🔎 trên thẻ món Shopee (thẻ chọn mã FB / IG, thẻ link)."""
    return (((BUTTON, f"{CALLBACK}{link_id}"),),) if link_id else ()


def _sold(count: int) -> str:
    return f"{count / 1000:.1f}k".replace(".0k", "k").replace(".", ",") if count >= 1000 else str(count)


def _short(name: str, size: int) -> str:
    name = " ".join(name.split())
    return name if len(name) <= size else name[:size - 1].rstrip() + "…"


def result_reply(name: str, price: int, alts: list[Alt] | None) -> BotReply:
    """Tin kết quả: mỗi món một dòng và một nút; bấm nút = `u:dl:` (bot tạo link như khi khách tự dán)."""
    title = html.escape(_short(name, 70))
    if alts is None:
        return BotReply(FAILED.format(name=title))
    if not alts:
        return BotReply(NONE_FOUND.format(name=title))
    lines = ["🔎 <b>Mẫu giống, giá thấp hơn</b>", f"So với: {title} · {format_vnd(price)}", ""]
    for n, alt in enumerate(alts, 1):
        star = f"{alt.star:.1f}".replace(".", ",")
        lines.append(f"{n}. {html.escape(_short(alt.name, 80))}\n    ~{format_vnd(alt.price)} · {star} sao · "
                     f"Bán {_sold(alt.sold)}")
    lines += ["", NOTE]
    keyboard = tuple(((f"{n}. ~{format_vnd(a.price)} · {_short(a.name, 28)}", f"u:dl:{a.shop_id}:{a.item_id}"),)
                     for n, a in enumerate(alts, 1))
    return BotReply("\n".join(lines), inline_keyboard=keyboard)


@dataclass(frozen=True)
class Item:
    shop_id: int
    item_id: int
    name: str
    price: int


class Finder:
    """Tìm khi khách bấm. `ask` (luồng nhận tin) giữ chỗ hoặc từ chối; `find` (luồng nền) đọc tệp đệm hay gọi ChoCode."""

    def __init__(self, fetch: Fetch | None, cache_path: Path | None = BOT_CACHE, site_path: Path | None = SITE_CACHE,
                 clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep):
        self._fetch, self._cache_path, self._site_path = fetch, cache_path, site_path
        self._clock, self._sleep = clock, sleep
        self._lock = threading.Lock()
        self._call_lock = threading.Lock()
        self._last_call = 0.0
        self._asked: dict[int, float] = {}
        self._day, self._used = "", 0
        self._rest_until, self._items = load_items(cache_path)

    @property
    def enabled(self) -> bool:
        return self._fetch is not None

    def ask(self, user: int) -> str | None:
        """Câu từ chối (toast), hoặc None = đã giữ một lượt cho khách."""
        now = self._clock()
        day = datetime.fromtimestamp(now, timezone(timedelta(hours=7))).strftime("%Y-%m-%d")
        with self._lock:
            if now - self._asked.get(user, -USER_GAP) < USER_GAP:
                return TOO_SOON
            if day != self._day:
                self._day, self._used = day, 0
            if self._used >= DAILY_CAP or now < self._rest_until:
                return BUSY
            self._asked[user] = now
            self._used += 1
        return None

    def _cached(self, item: Item, now: float) -> list[Alt] | None:
        _rest, site = load_items(self._site_path)
        with self._lock:
            hits = [self._items.get(item.item_id), site.get(item.item_id)]
        for hit in hits:
            if hit and hit[1] and now - hit[0] < REFRESH and item.price >= hit[2] * 0.8:
                return still_cheaper(hit[3], item.price, item.name)
        return None

    def find(self, item: Item, image: Callable[[], str]) -> list[Alt] | None:
        """Các món rẻ hơn ([] = không có), None = lỗi / chặn / thiếu ảnh. `image` chỉ gọi khi phải hỏi ChoCode."""
        now = self._clock()
        cached = self._cached(item, now)
        if cached is not None or self._fetch is None:
            return cached
        try:
            url = image()
        except Exception as exc:
            logger.warning("[Similar] không lấy được ảnh món %s: %s", item.item_id, type(exc).__name__)
            return None
        if not url:
            return None
        with self._call_lock:  # khoá dùng chung 10 lượt / phút: hai khách bấm cùng lúc thì lượt sau chờ
            wait = self._last_call + CALL_GAP - self._clock()
            if wait > 0:
                self._sleep(wait)
            self._last_call = self._clock()
            try:
                alts = pick(self._fetch(url), item.shop_id, item.item_id, item.name, item.price)
            except Exception as exc:
                reason = str(exc) or type(exc).__name__
                if blocked(reason):
                    with self._lock:
                        self._rest_until = self._clock() + COOLDOWN
                    logger.warning("[Similar] ChoCode báo chặn / hết lượt (%s), nghỉ %s giờ", reason[:60], COOLDOWN // 3600)
                    self._save()
                else:
                    logger.warning("[Similar] tìm món rẻ hơn %s lỗi: %s", item.item_id, reason[:80])
                return None
        with self._lock:
            self._items[item.item_id] = (self._clock(), True, item.price, alts)
            if len(self._items) > MAX_KEEP:
                for key in sorted(self._items, key=lambda k: self._items[k][0])[:len(self._items) - MAX_KEEP]:
                    del self._items[key]
        self._save()
        return alts

    def _save(self) -> None:
        with self._lock:
            rest, items = self._rest_until, dict(self._items)
        save_items(self._cache_path, rest, items)


def link_item(repo, user: int, link_id: str) -> Item | None:
    """Món Shopee của dòng link `link_id` (dòng của chính khách, đang chọn mã hay đã có link). Thẻ chọn mã chưa ghi giá
    vào dòng link: giá nằm trong phiên chọn `ch:<id>`."""
    if not link_id.isdigit():
        return None
    with repo.connect() as conn:
        row = conn.execute(
            "SELECT shop_id, item_id, product_name, price_vnd FROM link_requests WHERE id = ? AND telegram_user_id = ? "
            "AND link_status IN ('choice', 'created') AND platform = 'shopee'", (int(link_id), user)).fetchone()
    if row is None or not row[0] or not row[1]:
        return None
    price = row[3]
    if not price:
        try:
            price = json.loads(repo.get_state(f"ch:{link_id}") or "{}").get("price_vnd")
        except (ValueError, AttributeError):
            price = None
    if not isinstance(price, int) or price <= 0:
        return None
    return Item(int(row[0]), int(row[1]), str(row[2] or "Sản phẩm Shopee"), price)

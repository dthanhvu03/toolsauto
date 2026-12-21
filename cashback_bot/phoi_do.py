"""«Phối với món này» (PLAN-252, chủ bot 21/12/2026): khách dán link một món mặc → 2–3 bộ ghép từ kho món web đang có.

AI chỉ đọc ảnh MÓN KHÁCH DÁN (loại, màu, gu). Việc ghép là luật ở đây, nên chỉ đưa ra món có thật trong kho, có giá.
Nhãn của món trong kho đọc từ tên. AI hỏng thì món khách dán cũng đọc nhãn từ tên; không nhận ra loại → không phối.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from urllib.parse import urlsplit

import requests

from app.core.ai.native_fallback import call_native_gemini_vision
from cashback_bot import deals
from cashback_bot.gu_scan import GUS, PLAIN_WORDS, _words as _clean, load as load_gu, wearable

logger = logging.getLogger("cashback_bot")

KINDS = {"ao": "Áo", "ao_khoac": "Áo khoác", "dam": "Đầm", "vay": "Chân váy", "quan": "Quần", "giay": "Giày dép",
         "tui": "Túi", "ao_dai": "Áo dài", "bo": "Nguyên bộ", "phu_kien": "Phụ kiện"}
STYLES = tuple(s for s, cats in GUS.items() if set(cats) <= {"nu", "nam"} and s != "giay-tui")
COLORS = ("đen", "trắng", "kem", "be", "xám", "nâu", "xanh navy", "xanh dương", "xanh jean", "xanh lá", "xanh rêu", "đỏ", "đỏ đô",
          "hồng", "cam", "vàng", "tím", "bạc")
NEUTRAL = {"đen", "trắng", "kem", "be", "xám", "nâu", "xanh navy", "xanh jean", "bạc"}
# Cặp màu nổi vẫn hợp nhau (ngoài cùng màu và màu trung tính).
PAIRS = {frozenset(p) for p in (("xanh dương", "hồng"), ("xanh rêu", "cam"), ("tím", "hồng"), ("đỏ đô", "hồng"), ("đỏ", "hồng"),
                                ("vàng", "xanh dương"), ("xanh lá", "vàng"), ("xanh rêu", "xanh lá"), ("đỏ", "đỏ đô"))}
# Gu đứng cạnh nhau vẫn thuận mắt; gu khác hẳn (đi tiệc × street) thì không ghép.
NEAR = {"basic": {"han-quoc", "street", "cong-so", "lich-lam", "am-ap", "vintage", "nang-tho", "y2k", "sexy"},
        "banh-beo": {"nang-tho", "di-tiec", "han-quoc"}, "nang-tho": {"banh-beo", "vintage", "han-quoc", "basic"},
        "sexy": {"di-tiec", "y2k", "basic"}, "di-tiec": {"sexy", "banh-beo", "cong-so"}, "y2k": {"street", "sexy", "basic"},
        "street": {"y2k", "basic", "han-quoc", "vintage"}, "han-quoc": {"basic", "nang-tho", "street", "banh-beo", "am-ap", "cong-so"},
        "vintage": {"nang-tho", "street", "basic"}, "cong-so": {"basic", "lich-lam", "han-quoc", "di-tiec"},
        "lich-lam": {"cong-so", "basic"}, "am-ap": {"han-quoc", "basic", "street"}, "tet": set()}
# Món khách dán → các công thức bộ (mỗi ô là một hoặc vài loại thay nhau được).
RECIPES: dict[str, dict[str, tuple[tuple[tuple[str, ...], ...], ...]]] = {
    "nu": {"ao": ((("quan",), ("giay",), ("tui",)), (("vay",), ("giay",), ("tui",)), (("quan", "vay"), ("ao_khoac",), ("tui",))),
           "ao_khoac": ((("ao",), ("quan",), ("giay",)), (("dam",), ("giay",), ("tui",)), (("ao",), ("vay",), ("tui",))),
           "vay": ((("ao",), ("giay",), ("tui",)), (("ao",), ("ao_khoac",), ("tui",)), (("ao",), ("giay",))),
           "quan": ((("ao",), ("giay",), ("tui",)), (("ao",), ("ao_khoac",), ("tui",)), (("ao",), ("giay",))),
           "dam": ((("giay",), ("tui",)), (("ao_khoac",), ("tui",)), (("giay",), ("tui",))),
           "ao_dai": ((("giay",), ("tui",)), (("giay",), ("tui",))), "bo": ((("giay",), ("tui",)), (("ao_khoac",), ("tui",))),
           "giay": ((("ao",), ("quan",), ("tui",)), (("dam",), ("tui",)), (("ao",), ("vay",), ("tui",))),
           "tui": ((("ao",), ("quan",), ("giay",)), (("dam",), ("giay",)), (("ao",), ("vay",), ("giay",)))},
    "nam": {"ao": ((("quan",), ("giay",)), (("quan",), ("ao_khoac",)), (("quan",), ("giay",))),
            "ao_khoac": ((("ao",), ("quan",), ("giay",)), (("ao",), ("quan",))),
            "quan": ((("ao",), ("giay",)), (("ao",), ("ao_khoac",)), (("ao",), ("giay",))),
            "giay": ((("ao",), ("quan",)), (("ao",), ("quan",), ("ao_khoac",)))},
}
SETS = 3
WEAR_CATS = {"nu", "nam", "tetnu", "tetnam", "thethao"}
NEAR_ENOUGH = 0.8
MAX_USES = 1  # mỗi món kho xuất hiện nhiều nhất bấy nhiêu bộ
_ORDER = (  # tên món → loại; xét từ trên xuống, cụm đứng SỚM nhất trong tên thắng khi cùng nhóm
    ("bo", ("set bộ", "đồ bộ", "bộ đồ", "set đồ", "set áo", "set váy", "set quần", "bộ quần áo", "set", "bộ")),
    ("ao_dai", ("áo dài",)), ("vay", ("chân váy", "chân vayd")),
    ("ao_khoac", ("áo khoác", "áo blazer", "blazer", "áo cardigan", "cardigan", "áo phao", "áo vest", "áo hoodie zip", "áo gile", "bomber")),
    ("dam", ("đầm", "váy")), ("quan", ("quần", "chân quần")),
    ("giay", ("giày", "giầy", "dép", "sandal", "sandan", "boot", "boots", "guốc", "sneaker", "sục")),
    ("tui", ("túi xách", "túi đeo", "túi kẹp", "túi tote", "túi cầm tay", "túi da", "túi vải", "túi dự tiệc", "túi vintage", "túi nữ", "túi",
             "balo", "ba lô")),
    ("ao", ("áo", "sơ mi", "hoodie", "sweater")),
)
# Có chữ này thì không đem phối: đồ lót / đồ ngủ / đồ tập nước không mặc ra đường, còn lại là vật dụng lẫn vào từ khoá.
SKIP = ("vợt", "keo", "ví", "gậy", "bóng", "in tên", "cặp sách", "du lịch", "lót", "ngủ", "nội y", "bikini", "đồ bơi", "bra", "quần tất", "tất", "vớ", "túi rác", "túi zip", "túi đựng", "túi giặt", "túi hút", "túi lọc",
        "túi giữ nhiệt", "túi ngủ", "miếng", "móc", "mắc", "giá", "kệ", "tủ", "khung", "lót giày", "dây giày", "xịt", "khử mùi", "máy", "bọc",
        "hộp", "nịt", "gen", "định hình", "bầu", "tạp dề", "chống nắng", "ốp", "bàn", "mưa", "cúc", "decal", "sticker", "đệm", "bảo hộ")
_COLOR_WORDS = {"đen": "đen", "trắng": "trắng", "kem": "kem", "be": "be", "xám": "xám", "ghi": "xám", "nâu": "nâu", "xanh navy": "xanh navy",
                "navy": "xanh navy", "xanh than": "xanh navy", "xanh dương": "xanh dương", "xanh biển": "xanh dương", "jean": "xanh jean",
                "jeans": "xanh jean", "denim": "xanh jean", "bò": "xanh jean", "xanh lá": "xanh lá", "xanh rêu": "xanh rêu", "rêu": "xanh rêu",
                "đỏ đô": "đỏ đô", "đỏ": "đỏ", "hồng": "hồng", "cam": "cam", "vàng": "vàng", "tím": "tím", "bạc": "bạc"}


@lru_cache(maxsize=4096)
def _words(name: str) -> str:
    return _clean(name)


# Phần chỉ gu trong từ khoá quét («váy bánh bèo» → «bánh bèo»), như `gu_scan.fits`. Tính sẵn một lần: kho có hơn nghìn món.
_STYLE_PHRASES = {slug: tuple({f" {core} " for words in GUS[slug].values() for keyword in words
                               if (core := " ".join(w for w in _clean(keyword).split() if w not in PLAIN_WORDS))}) for slug in STYLES}


@dataclass(frozen=True)
class Tag:
    kind: str
    gender: str  # nu | nam | "" (cả hai)
    colors: tuple[str, ...]
    styles: tuple[str, ...]
    tone: str = ""  # sang | thuong | "" (hợp cả hai)


# Chữ quyết định độ trang trọng. Đầm dạ hội không đi giày thể thao, hoodie không đi giày tây.
_DRESSY = ("cao gót", "giày tây", "oxford", "dự tiệc", "dạ hội", "đi tiệc", "quần tây", "quần âu", "áo vest", "vest", "sang trọng", "sang chảnh")
_CASUAL = ("sneaker", "thể thao", "hoodie", "balo", "ba lô", "jogger", "áo nỉ", "khoác nỉ", "trùm đầu", "gym", "chạy bộ", "pickleball", "cargo", "dép", "kẹp ngón",
           "đế bệt thể thao", "local brand", "áo phông", "croptop", "crop top")


def tone_of(name: str, styles: tuple[str, ...] = ()) -> str:
    text = _words(name)
    casual, dressy = any(f" {w} " in text for w in _CASUAL), any(f" {w} " in text for w in _DRESSY)
    if casual != dressy:
        return "thuong" if casual else "sang"
    return "sang" if not casual and "di-tiec" in styles[:1] else ""


def kind_of(name: str) -> str:
    text = _words(name)
    if any(f" {w} " in text for w in SKIP) or not wearable(name):
        return ""
    best: tuple[int, int, str] | None = None
    for rank, (kind, words) in enumerate(_ORDER):
        spots = [text.find(f" {w} ") for w in words]
        spots = [s for s in spots if s >= 0]
        if spots and (best is None or (min(spots), rank) < best[:2]):
            best = (min(spots), rank, kind)
    # Giày, túi đứng muộn trong tên thường là quà tặng hay chữ mô tả của món khác («vợt … tặng túi»).
    if best and best[2] in ("giay", "tui") and len(text[:best[0]].split()) > 5:
        return ""
    return best[2] if best else ""


def colors_of(name: str) -> tuple[str, ...]:
    """Tên kê từ 3 màu trở lên là danh sách phân loại, không phải màu trong ảnh → coi như chưa rõ."""
    text, found = _words(name), []
    for word in sorted(_COLOR_WORDS, key=len, reverse=True):
        if f" {word} " in text:
            text = text.replace(f" {word} ", "  ")
            if _COLOR_WORDS[word] not in found:
                found.append(_COLOR_WORDS[word])
    return tuple(found) if len(found) <= 2 else ()


def styles_of(name: str) -> tuple[str, ...]:
    text = _words(name)
    return tuple(slug for slug, phrases in _STYLE_PHRASES.items() if any(p in text for p in phrases))


def gender_of(name: str, cat: str = "") -> str:
    text = _words(name)
    nu, nam = " nữ " in text, " nam " in text
    if " unisex " in text or (nu and nam):
        return ""
    if nu != nam:
        return "nu" if nu else "nam"
    return {"nu": "nu", "tetnu": "nu", "nam": "nam", "tetnam": "nam"}.get(cat, "nu" if kind_of(name) in ("dam", "vay") else "")


def tag_name(name: str, cat: str = "") -> Tag | None:
    kind = kind_of(name)
    if not kind:
        return None
    styles = styles_of(name)
    return Tag(kind, gender_of(name, cat), colors_of(name), styles, tone_of(name, styles))


PROMPT = """Bạn là stylist thời trang Việt Nam. Ảnh là ảnh bán hàng của món: «{name}».
Trả về DUY NHẤT một JSON, không giải thích:
{{"wear": true, "kind": "...", "gender": "nu|nam|ca_hai", "colors": ["..."], "styles": ["..."]}}
Luật:
- Chỉ xét MÓN ĐƯỢC BÁN theo tên trên, bỏ qua đồ khác người mẫu đang mặc và chữ quảng cáo trong ảnh.
- wear = false nếu món không phải đồ mặc ra đường của người lớn (đồ lót, đồ ngủ, đồ bơi, đồ trẻ em, vật dụng).
- kind thuộc: {kinds}.
- colors: 1–2 màu chính của món trong ảnh, chọn trong: {colors}. Ảnh có nhiều màu để chọn thì lấy màu to, rõ nhất.
- styles: 1–2 gu hợp nhất, chọn trong: {styles}."""


def prompt(name: str) -> str:
    return PROMPT.format(name=" ".join(name.split())[:200].replace("«", "").replace("»", ""), colors=", ".join(COLORS),
                         kinds=", ".join(f"{k} ({v})" for k, v in KINDS.items()), styles=", ".join(STYLES))


def parse_tag(raw: str | None) -> Tag | None | bool:
    """Tag; False khi AI nói món không phối được; None khi không đọc được câu trả lời."""
    found = re.search(r"\{.*\}", raw or "", re.S)
    try:
        data = json.loads(found.group(0)) if found else None
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    if data.get("wear") is False:
        return False
    kind = str(data.get("kind") or "").strip()
    if kind not in KINDS:
        return None

    def pick(key: str, allowed: tuple[str, ...]) -> tuple[str, ...]:
        values = data.get(key) if isinstance(data.get(key), list) else []
        return tuple(dict.fromkeys(v for v in (str(x).strip().lower() for x in values) if v in allowed))[:2]

    gender = str(data.get("gender") or "")
    return Tag(kind, gender if gender in ("nu", "nam") else "", _ai_colors(data.get("colors")), pick("styles", STYLES))


def _ai_colors(values: object) -> tuple[str, ...]:
    """AI hay ghi «nâu nhạt», «xanh đen»: quy về màu trong danh sách."""
    out: list[str] = []
    for value in values if isinstance(values, list) else []:
        text = str(value).strip().lower()
        out += [text] if text in COLORS else list(colors_of(text))[:1]
    return tuple(dict.fromkeys(out))[:2]


def color_score(a: tuple[str, ...], b: tuple[str, ...]) -> float:
    """1 = hợp, 0 = chưa rõ, -1 = chỏi. Chỉ cần một cặp màu nổi chỏi nhau là cả hai món chỏi."""
    if not a or not b:
        return 0.0
    loud_a, loud_b = [c for c in a if c not in NEUTRAL], [c for c in b if c not in NEUTRAL]
    if not loud_a or not loud_b:
        return 1.0 if (loud_a or loud_b or set(a) != set(b)) else 0.7
    ok = all(x == y or frozenset((x, y)) in PAIRS for x in loud_a for y in loud_b)
    return 0.6 if ok else -1.0


def style_score(a: tuple[str, ...], b: tuple[str, ...]) -> float:
    if not a or not b:
        return 0.0
    if set(a) & set(b):
        return 1.0
    return 0.4 if any(y in NEAR.get(x, ()) or x in NEAR.get(y, ()) for x in a for y in b) else -1.0


def price_score(a: int, b: int) -> float:
    ratio = max(a, b, 1) / max(min(a, b), 1)
    return 0.4 if ratio <= 2 else 0.0 if ratio <= 4 else -0.6


def compose(item: dict, tag: Tag, stock: list[tuple[dict, Tag]], seed: int = 0) -> list[list[dict]]:
    """Tối đa SETS bộ, mỗi bộ là danh sách món kho (kèm `kind`) đi cùng `item`. `seed` > 0: đổi sang món kế tiếp."""
    gender = tag.gender or "nu"
    recipes = RECIPES[gender].get(tag.kind)
    if not recipes:
        return []
    pools: dict[str, list[tuple[dict, Tag]]] = {}
    for row, t in stock:
        if row["item_id"] != item["item_id"] and t.gender in ("", gender):
            pools.setdefault(t.kind, []).append((row, t))
    used: dict[int, int] = {}
    out: list[list[dict]] = []
    for recipe in recipes[:SETS]:
        chosen: list[tuple[dict, Tag]] = []
        for slot in recipe:
            rated = []
            for kind in slot:
                for row, t in pools.get(kind, ()):
                    if used.get(row["item_id"], 0) >= MAX_USES:
                        continue
                    friends = [(item["price"], tag)] + [(r["price"], x) for r, x in chosen]
                    colors = [color_score(x.colors, t.colors) for _, x in friends]
                    looks = [style_score(x.styles, t.styles) for _, x in friends]
                    if min(colors) < 0 or min(looks) < 0 or any({x.tone, t.tone} == {"sang", "thuong"} for _, x in friends):
                        continue
                    score = 2 * looks[0] + 1.5 * colors[0] + sum(looks[1:]) * 0.5 + sum(colors[1:]) * 0.7 \
                        + price_score(item["price"], row["price"]) + min(row.get("sold_30d", 0), 3000) / 6000 \
                        + (0.5 if t.gender == gender else 0) + (0.3 if tag.tone and t.tone == tag.tone else 0)
                    rated.append((score, row["item_id"], row, t))
            if not rated:
                continue
            rated.sort(key=lambda r: (-r[0], r[1]))
            # Trong các món gần ngang điểm, xoay theo mã món khách dán để không phải ai cũng thấy đúng một đôi giày.
            near = [r for r in rated[:12] if r[0] >= rated[0][0] - NEAR_ENOUGH] if not seed else rated[:12]
            _, _, row, t = near[(item["item_id"] + seed) % len(near)]
            chosen.append((row, t))
        # Thiếu món mặc chính (quần cho áo…) thì chưa thành bộ.
        if len(chosen) < min(2, len(recipe)) or not any(t.kind in recipe[0] for _, t in chosen):
            continue
        for row, _ in chosen:
            used[row["item_id"]] = used.get(row["item_id"], 0) + 1
        out.append([{**row, "kind": t.kind} for row, t in chosen])
    return out


def stock(repo) -> list[tuple[dict, Tag]]:
    """Món mặc trong kho web (gu + đánh giá cao + góc Tết), kèm nhãn đọc từ tên và gu mà bot đã quét được."""
    rows: dict[int, dict] = {}
    styles: dict[int, list[str]] = {}

    def add(raw: dict, cat: str, slug: str = "") -> None:
        try:
            item_id, price = int(raw["item_id"]), int(raw["price"])
            row = {"item_id": item_id, "shop_id": int(raw["shop_id"]), "name": str(raw["name"]), "price": price, "cat": cat,
                   "image": deals.shopee_image(raw.get("image")), "sold_30d": int(raw.get("sold_30d") or 0),
                   "rating": float(raw.get("rating") or 0), "usual": int(raw.get("usual") or 0)}
        except (KeyError, TypeError, ValueError):
            return
        if price <= 0 or not row["image"]:
            return
        rows.setdefault(item_id, row)
        if slug in STYLES:
            styles.setdefault(item_id, []).append(slug)

    for slug, shelf in load_gu(repo).items():
        for raw in shelf.values():
            add(raw, str(raw.get("cat") or ""), slug)
    for key in (deals.TOP_KEY, deals.SHOWCASE_KEY):
        for raw in deals._load(repo, key, {}).values():
            if raw.get("cat") in WEAR_CATS:
                add(raw, str(raw["cat"]))
    out = []
    for item_id, row in rows.items():
        tag = tag_name(row["name"], row["cat"])
        if tag:
            merged = tuple(dict.fromkeys([*styles.get(item_id, []), *tag.styles]))
            out.append((row, replace(tag, styles=merged, tone=tag.tone or tone_of(row["name"], merged))))
    return out


# --- Đọc ảnh món khách dán, nhớ nhãn ---------------------------------------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS web_outfit_tags (
    item_key TEXT PRIMARY KEY,
    item TEXT NOT NULL,
    tag TEXT,
    source TEXT NOT NULL CHECK (source IN ('ai', 'name')),
    created_at TEXT NOT NULL
);
"""
AI_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
AI_PER_DAY = 150
AI_TOGETHER = 2
RETRY_NAME = timedelta(hours=6)  # nhãn đoán từ tên vì AI hỏng: sau ngần ấy giờ thử AI lại
STOCK_SEC = 600
IMAGE_MAX_BYTES = 6_000_000
IMAGE_HOSTS = (".shopee.vn", ".susercontent.com", ".tiktokcdn.com", ".ibyteimg.com", ".tiktokcdn-us.com")


def image_ok(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and f".{parts.hostname or ''}".endswith(IMAGE_HOSTS) and not parts.port


def read_photo(name: str, url: str) -> str | None:
    """Tải ảnh món vào file tạm, nhờ AI đọc, xoá file trong finally."""
    with requests.get(url, timeout=8, stream=True, allow_redirects=False) as res:
        if res.status_code != 200:
            return None
        body = res.raw.read(IMAGE_MAX_BYTES + 1, decode_content=True)
    if len(body) > IMAGE_MAX_BYTES:
        return None
    handle, path = tempfile.mkstemp(suffix=".jpg", prefix="phoi_do_")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(body)
        return call_native_gemini_vision(prompt(name), path, models=AI_MODELS)[0]
    finally:
        os.unlink(path)


class Stylist:
    """Dùng chung cho cả kênh web: nhớ nhãn món khách dán trong DB, nhớ kho đã gắn nhãn trong bộ nhớ STOCK_SEC giây."""

    def __init__(self, repo, read: Callable[[str, str], str | None] = read_photo):
        self.repo, self.read = repo, read
        self.lock, self.slots = threading.Lock(), threading.BoundedSemaphore(AI_TOGETHER)
        self.shelf: tuple[float, list[tuple[dict, Tag]]] | None = None
        self.day = ("", 0)

    def migrate(self) -> None:
        with self.repo.connect() as conn:
            conn.executescript(SCHEMA)

    def stock(self) -> list[tuple[dict, Tag]]:
        with self.lock:
            now = time.monotonic()
            if self.shelf is None or now - self.shelf[0] > STOCK_SEC:
                self.shelf = (now, stock(self.repo))
            return self.shelf[1]

    def _take(self, today: str) -> bool:
        with self.lock:
            day, used = self.day if self.day[0] == today else (today, 0)
            self.day = (day, used + (used < AI_PER_DAY))
            return used < AI_PER_DAY

    def known(self, key: str) -> tuple[dict, Tag | None, str, str] | None:
        with self.repo.connect() as conn:
            row = conn.execute("SELECT item, tag, source, created_at FROM web_outfit_tags WHERE item_key = ?", (key,)).fetchone()
        if row is None:
            return None
        raw = json.loads(row[1]) if row[1] else None
        tag = Tag(raw["kind"], raw["gender"], tuple(raw["colors"]), tuple(raw["styles"]), raw["tone"]) if raw else None
        return json.loads(row[0]), tag, row[2], row[3]

    def learn(self, key: str, item: dict, now: datetime) -> Tag | None:
        """Nhãn của món khách dán. Tên không nói tới đồ mặc thì khỏi gọi AI."""
        old = self.known(key)
        fresh = old and (old[2] == "ai" or now - datetime.fromisoformat(old[3]) < RETRY_NAME)
        if old and fresh:
            return old[1]
        guess = tag_name(item["name"])
        if guess is None:
            return None
        seen: Tag | None | bool = None
        if image_ok(item["image"]) and self.slots.acquire(blocking=False):
            try:
                if self._take(now.strftime("%Y-%m-%d")):
                    seen = parse_tag(self.read(item["name"], item["image"]))
            except Exception as exc:  # AI / mạng hỏng: dùng nhãn từ tên
                logger.warning("[Phối đồ] không đọc được ảnh: %s", type(exc).__name__)
            finally:
                self.slots.release()
        if isinstance(seen, Tag):
            tag = replace(seen, gender=seen.gender or guess.gender, colors=seen.colors or guess.colors, styles=seen.styles or guess.styles)
            tag = replace(tag, tone=tone_of(item["name"], tag.styles))
        else:
            tag = None if seen is False else guess
        with self.repo.connect() as conn:
            conn.execute("INSERT INTO web_outfit_tags (item_key, item, tag, source, created_at) VALUES (?, ?, ?, ?, ?) "
                         "ON CONFLICT(item_key) DO UPDATE SET item = excluded.item, tag = excluded.tag, source = excluded.source, "
                         "created_at = excluded.created_at",
                         (key, json.dumps(item, ensure_ascii=False), json.dumps(asdict(tag), ensure_ascii=False) if tag else None,
                          "name" if seen is None else "ai", now.astimezone(timezone.utc).isoformat(timespec="seconds")))
        logger.info("[Phối đồ] nhãn mới nguồn=%s loại=%s", "tên" if seen is None else "ai", tag.kind if tag else "-")
        return tag

    def outfits(self, key: str, item: dict, tag: Tag, seed: int) -> list[list[dict]]:
        return compose(item, tag, self.stock(), seed)

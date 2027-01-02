"""«Tết này mặc gì?» (PLAN-212, chủ bot 10/12/2026): outfit từ bảng Pinterest chủ bot tự lưu + món Shopee tương ứng.

Luồng (luồng nền, gọi từ vòng poll Cashbot, không chặn bot):
1. Đọc RSS các bảng trong `storage/db/config/tet_outfits.json` (mỗi RUN_EVERY, hoặc ngay khi đổi danh sách bảng). RSS
   Pinterest trả khoảng 25 pin mới nhất mỗi bảng; pin đã đọc được giữ lại trong kho.
2. Pin mới: tải ảnh `i.pinimg.com` vào file tạm, nhờ AI đọc ảnh (`AIUseCases.describe_image`), xoá file ngay. AI trả JSON:
   các món trong bộ (loại, tên, từ khoá tìm), màu, phong cách, dịp mặc, dáng người hợp. Tối đa ANALYZE_MAX pin / lượt.
3. Mỗi món: tìm trong kho trưng bày Tết (`deals_tet_showcase`) trước, thiếu thì AddLiveTag Market Search + lịch sử giá
   (cùng nguồn lượt quét deal, không gọi Shopee). Làm mới món mỗi MATCH_EVERY.
Kết quả ở `bot_state.tet_outfits`; web (`apps/store/site/outfits.py`) chỉ đọc. Không lưu gì của khách.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import threading
import time as clock
import xml.etree.ElementTree as ET
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests

import brand
from toolsauto.core.ai.use_cases import AIUseCases
from cashback import deals
from cashback.db import TrackingRepository
from cashback.deals import shopee_image
from cashback.outfit_catalog import BODIES, COLORS, GENDERS, KINDS, OCCASIONS, STORE_KEY, STYLES, pin_image
from cashback.sale_calendar import ICT

logger = logging.getLogger(__name__)

CONFIG_PATH = Path(__file__).resolve().parents[2] / "storage/db/config/tet_outfits.json"
RUN_KEY = "tet_outfits_run"
RUN_EVERY = timedelta(hours=6)
RUN_HOURS = range(7, 23)  # giờ VN: không chạy ban đêm
MATCH_EVERY = timedelta(hours=24)
ANALYZE_MAX = 10  # pin mới AI đọc mỗi lượt
MATCH_MAX = 12  # outfit tìm lại món mỗi lượt
MAX_TRIES = 3  # AI lỗi bấy nhiêu lần thì bỏ pin
DEALS_WAIT = 20 * 60  # giây chờ lượt quét deal xong trước khi tìm món
KEEP_PINS = 400
PER_PIECE = 3  # món Shopee mỗi món trong bộ
SEARCH_LIMIT = 20
MIN_RATING = deals.MIN_RATING
MIN_SOLD = deals.SEASONAL_MIN_SOLD
RSS_MAX_BYTES = 2_000_000
IMAGE_MAX_BYTES = 6_000_000
HTTP_HEADERS = {"User-Agent": f"Mozilla/5.0 (compatible; {brand.SITE_DOMAIN.split('.')[0]}-outfits/1.0)"}
SHELF_CAT = {"nu": "tetnu", "nam": "tetnam"}

PROMPT = """Bạn là stylist thời trang Việt Nam. Ảnh là một outfit (bộ đồ) trên Pinterest, bảng «{board}», đồ {gender}.
Tiêu đề pin: «{title}».
Trả về DUY NHẤT một JSON, không giải thích, theo khuôn:
{{"is_outfit": true,
  "pieces": [{{"kind": "...", "name": "...", "keyword": "..."}}],
  "colors": ["..."], "style": "...", "occasions": ["..."], "bodies": ["..."],
  "summary": "..."}}
Luật:
- is_outfit = false nếu ảnh không phải người mặc / phối đồ (ảnh chữ, đồ ăn, phong cảnh…).
- pieces: 2 đến 5 món nhìn thấy rõ. kind thuộc: {kinds}.
  name: tên món ngắn bằng tiếng Việt kèm màu và chất liệu nếu thấy (vd «áo dài lụa đỏ»).
  keyword: cụm từ khách Việt gõ tìm món đó trên Shopee, 3–6 chữ, có chữ «{gender_word}» khi là quần áo / giày / túi.
- colors: tối đa 3 màu chủ đạo, chọn trong: {colors}.
- style: một trong {styles}.
- occasions: 1–3 dịp hợp, chọn trong: {occasions}.
- bodies: dáng người mặc bộ này đẹp, chọn trong: {bodies}.
- summary: 1 câu tiếng Việt (≤ 25 chữ) vì sao bộ này đẹp ngày Tết, không quảng cáo quá đà."""

_running = threading.Lock()
_PIN_ID = re.compile(r"/pin/(\d{5,25})")
_PIN_IMAGE = re.compile(r'src="(https://i\.pinimg\.com/[^"\s]+)"')
_WORD = re.compile(r"[^\wÀ-ỹ]+")
_STOP = {"nữ", "nam", "cho", "và", "màu", "dáng", "kiểu", "phong", "cách", "đẹp", "mới", "tết"}


# --- Cấu hình bảng ---------------------------------------------------------------------------------------------------


def rss_url(raw: object) -> str | None:
    """Link bảng hoặc link RSS của bảng Pinterest → link RSS; link lạ → None."""
    text = str(raw or "").strip()
    parts = urlsplit(text)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not (host == "pinterest.com" or host.endswith(".pinterest.com")):
        return None
    path = parts.path.rstrip("/")
    if not re.fullmatch(r"/[\w.-]+/[\w.%-]+(\.rss)?", path):
        return None
    return f"https://www.pinterest.com{path if path.endswith('.rss') else path + '.rss'}"


def boards(path: Path = CONFIG_PATH) -> list[dict]:
    """[{rss, gender, label}] hợp lệ trong file cấu hình; thiếu file / sai định dạng → []."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    found = []
    for row in raw.get("boards", []) if isinstance(raw, dict) else []:
        if not isinstance(row, dict):
            continue
        url, gender = rss_url(row.get("rss") or row.get("url")), str(row.get("gender") or "")
        if url and gender in GENDERS:
            found.append({"rss": url, "gender": gender, "label": str(row.get("label") or "")[:60]})
    return found


def _fingerprint(rows: list[dict]) -> str:
    return hashlib.sha1(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]


# --- RSS -------------------------------------------------------------------------------------------------------------


def parse_rss(body: bytes, board: dict) -> list[dict]:
    """Pin trong một RSS bảng: mã pin, link pin, ảnh, tiêu đề. Mục thiếu ảnh / mã thì bỏ."""
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        return []
    pins = []
    for item in root.iter("item"):
        link = (item.findtext("link") or item.findtext("guid") or "").strip()
        found = _PIN_ID.search(link)
        image = _PIN_IMAGE.search(item.findtext("description") or "")
        if not found or not image or not pin_image(image.group(1)):
            continue
        pins.append({"pin": found.group(1), "url": f"https://www.pinterest.com/pin/{found.group(1)}/",
                     "image": pin_image(image.group(1)), "title": " ".join((item.findtext("title") or "").split())[:160],
                     "board": board["label"], "gender": board["gender"], "rss": board["rss"]})
    return pins


def fetch_rss(url: str) -> bytes:
    response = requests.get(url, headers=HTTP_HEADERS, timeout=20)
    response.raise_for_status()
    return response.content[:RSS_MAX_BYTES]


# --- AI đọc ảnh ------------------------------------------------------------------------------------------------------


def _pick(values: object, allowed, limit: int) -> list[str]:
    seen: list[str] = []
    for value in values if isinstance(values, list) else []:
        text = str(value).strip().lower()
        if text in allowed and text not in seen:
            seen.append(text)
    return seen[:limit]


def parse_analysis(raw: str | None) -> dict | None:
    """JSON AI trả → outfit đã kiểm (loại, dịp… đúng danh sách). Không đọc được / không phải outfit → None."""
    if not raw:
        return None
    found = re.search(r"\{.*\}", raw, re.S)
    try:
        data = json.loads(found.group(0)) if found else None
    except ValueError:
        return None
    if not isinstance(data, dict) or data.get("is_outfit") is False:
        return None
    pieces = []
    for piece in data.get("pieces") if isinstance(data.get("pieces"), list) else []:
        if not isinstance(piece, dict):
            continue
        kind = str(piece.get("kind") or "").strip()
        name = " ".join(str(piece.get("name") or "").split())[:60]
        keyword = " ".join(str(piece.get("keyword") or "").split())[:60]
        if kind in KINDS and name and keyword:
            pieces.append({"kind": kind, "name": name, "keyword": keyword})
    if len(pieces) < 2:
        return None
    style = str(data.get("style") or "").strip()
    return {"pieces": pieces[:5], "colors": _pick(data.get("colors"), COLORS, 3),
            "style": style if style in STYLES else "", "occasions": _pick(data.get("occasions"), OCCASIONS, 3),
            "bodies": _pick(data.get("bodies"), BODIES, 3),
            "summary": " ".join(str(data.get("summary") or "").split())[:200]}


def _ai_describe(prompt: str, image_path: str) -> str | None:
    text, _meta = AIUseCases.describe_image(prompt, image_path)
    return text


def analyze(pin: dict, describe: Callable[[str, str], str | None] = _ai_describe,
            download: Callable[[str], bytes] | None = None) -> dict | None:
    """Tải ảnh pin vào file tạm, nhờ AI đọc, xoá file trong finally."""
    body = (download or _download)(pin["image"])
    handle, path = tempfile.mkstemp(suffix=".jpg", prefix="outfit_")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(body)
        prompt = PROMPT.format(board=pin.get("board") or "Tết", gender=GENDERS[pin["gender"]].lower(),
                               gender_word=GENDERS[pin["gender"]].lower(), title=pin.get("title") or "",
                               kinds=", ".join(KINDS), colors=", ".join(COLORS), styles=", ".join(STYLES),
                               occasions=", ".join(OCCASIONS), bodies=", ".join(BODIES))
        return parse_analysis(describe(prompt, path))
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def _download(url: str) -> bytes:
    if not pin_image(url):
        raise ValueError("pin image host")
    response = requests.get(url, headers=HTTP_HEADERS, timeout=20)
    response.raise_for_status()
    if len(response.content) > IMAGE_MAX_BYTES:
        raise ValueError("pin image too large")
    return response.content


# --- Tìm món Shopee --------------------------------------------------------------------------------------------------


def _words(text: str) -> list[str]:
    return [w for w in _WORD.split(text.lower()) if w]


def _fits(keyword: str, name: str) -> bool:
    """Tên món khớp từ khoá: có đủ 2 chữ đầu (loại món: «áo dài», «chân váy») và ≥ 60% chữ chính."""
    core = [w for w in _words(keyword) if w not in _STOP]
    have = set(_words(name))
    if not core or not all(w in have for w in core[:2]):
        return False
    return sum(w in have for w in core) >= max(1, round(len(core) * 0.6))


def _row(item_id: int, shop_id: int, name: str, price: int, usual: int, rating: float, sold: int, image: str,
         shop: str) -> dict:
    return {"item_id": item_id, "shop_id": shop_id, "name": name[:200], "price": price, "usual": usual,
            "rating": rating, "sold_30d": sold, "image": image, "shop": shop[:80]}


def from_shelf(keyword: str, gender: str, shelf: dict) -> list[dict]:
    rows = [r for r in shelf.values() if isinstance(r, dict) and r.get("cat") == SHELF_CAT[gender]
            and _fits(keyword, str(r.get("name") or ""))]
    rows.sort(key=lambda r: -int(r.get("sold_30d") or 0))
    return [_row(int(r["item_id"]), int(r["shop_id"]), str(r.get("name") or ""), int(r["price"]),
                 int(r.get("usual") or 0), float(r.get("rating") or 0), int(r.get("sold_30d") or 0),
                 str(r.get("image") or ""), str(r.get("shop") or "")) for r in rows]


def from_market(keyword: str, market, history, pause: Callable[[float], None]) -> list[dict]:
    """AddLiveTag Market Search + lịch sử giá (giá hôm nay, còn hàng), như lượt quét deal."""
    products: dict[int, dict] = {}
    for product in market.top(keyword, limit=SEARCH_LIMIT):
        try:
            products.setdefault(int(product.get("itemId")), product)
        except (TypeError, ValueError):
            continue
    if not products:
        return []
    stats = history.stats(sorted(products), days=30)
    pause(len(products) * 60 / deals.HISTORY_ITEMS_PER_MIN)
    found = []
    for item_id, product in products.items():
        stat = stats.get(item_id)
        try:
            shop_id = int(product.get("shopId"))
            rating, sold = float(product.get("rating") or 0), int(product.get("sold30d") or 0)
        except (TypeError, ValueError):
            continue
        image = shopee_image(product.get("imageUrl"))
        if stat is None or stat.price <= 0 or stat.in_stock is False or not image or rating < MIN_RATING \
                or sold < MIN_SOLD:
            continue
        found.append(_row(item_id, shop_id, str(product.get("productName") or ""), stat.price, stat.usual, rating,
                          sold, image, str(product.get("shopName") or "")))
    found.sort(key=lambda r: -r["sold_30d"])
    return found


def match(outfit: dict, shelf: dict, market, history, pause: Callable[[float], None]) -> list[dict]:
    """Mỗi món trong bộ: tối đa PER_PIECE món Shopee, kho trưng bày trước rồi AddLiveTag; không trùng món giữa các món."""
    used: set[int] = set()
    pieces = []
    for piece in outfit["pieces"]:
        keyword = piece["keyword"]
        if GENDERS[outfit["gender"]].lower() not in keyword.lower() and piece["kind"] != "phu_kien":
            keyword = f"{keyword} {GENDERS[outfit['gender']].lower()}"
        items = [r for r in from_shelf(keyword, outfit["gender"], shelf) if r["item_id"] not in used][:PER_PIECE]
        if len(items) < PER_PIECE:
            seen = used | {r["item_id"] for r in items}
            extra = [r for r in from_market(keyword, market, history, pause) if r["item_id"] not in seen]
            items += extra[:PER_PIECE - len(items)]
        used.update(r["item_id"] for r in items)
        pieces.append({**piece, "items": items})
    return pieces


# --- Lượt chạy -------------------------------------------------------------------------------------------------------


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(repo: TrackingRepository, key: str) -> dict:
    try:
        value = json.loads(repo.get_state(key) or "{}")
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _save(repo: TrackingRepository, key: str, value: dict) -> None:
    repo.set_state(key, json.dumps(value, ensure_ascii=False))


def merge_pins(current: dict, found: list[dict], wanted: set[str], now: datetime) -> dict:
    """Pin mới thêm vào; pin cũ giữ phân tích; bảng đã bỏ khỏi cấu hình thì pin của bảng đó bỏ; tối đa KEEP_PINS."""
    merged = {k: v for k, v in current.items() if isinstance(v, dict) and v.get("rss") in wanted}
    for pin in found:
        old = merged.get(pin["pin"], {})
        merged[pin["pin"]] = {**old, **pin, "seen": _stamp(now)}
    newest = sorted(merged.items(), key=lambda kv: kv[1].get("seen", ""), reverse=True)[:KEEP_PINS]
    return dict(newest)


def run(repo: TrackingRepository, rows: list[dict], market, history, now: datetime,
        describe: Callable[[str, str], str | None] = _ai_describe, fetch: Callable[[str], bytes] = fetch_rss,
        download: Callable[[str], bytes] | None = None, pause: Callable[[float], None] = clock.sleep) -> dict:
    """Một lượt: đọc RSS → AI đọc pin mới → tìm món cho outfit đến hạn. Trả tóm tắt lượt (cũng lưu ở RUN_KEY)."""
    found, failed = [], 0
    for board in rows:
        try:
            found += parse_rss(fetch(board["rss"]), board)
        except (requests.RequestException, ValueError) as exc:
            failed += 1
            logger.warning("[Outfits] RSS %s lỗi: %s", board["label"] or board["rss"], type(exc).__name__)
    pins = merge_pins(_load(repo, STORE_KEY), found, {b["rss"] for b in rows}, now)
    analyzed = 0
    for pin in [p for p in pins.values() if not p.get("analyzed") and int(p.get("tries") or 0) < MAX_TRIES][:ANALYZE_MAX]:
        try:
            outfit = analyze(pin, describe, download)
        except (requests.RequestException, ValueError, OSError) as exc:
            logger.warning("[Outfits] pin %s: tải / đọc ảnh lỗi %s", pin["pin"], type(exc).__name__)
            pin["tries"] = int(pin.get("tries") or 0) + 1
            continue
        if outfit is None:
            pin["tries"] = int(pin.get("tries") or 0) + 1
            if pin["tries"] >= MAX_TRIES:
                pin.update(analyzed=_stamp(now), outfit=False)
            continue
        pin.update(outfit, analyzed=_stamp(now), outfit=True, matched="")
        analyzed += 1
    shelf = _load(repo, deals.SHOWCASE_KEY)
    due = _stamp(now - MATCH_EVERY)
    matched = 0
    # Dùng chung khoá lượt quét deal: hai luồng cùng gọi lịch sử giá AddLiveTag thì vượt 600 món / phút (429).
    locked = deals._running.acquire(timeout=DEALS_WAIT)
    for pin in [] if not locked else sorted((p for p in pins.values() if p.get("outfit") and (p.get("matched") or "") < due),
                      key=lambda p: p.get("matched") or "")[:MATCH_MAX]:
        try:
            pin["pieces"] = match(pin, shelf, market, history, pause)
        except Exception as exc:  # AddLiveTag lỗi: giữ món cũ, lượt sau thử lại
            logger.warning("[Outfits] tìm món pin %s lỗi: %s", pin["pin"], type(exc).__name__)
            break
        pin["matched"] = _stamp(now)
        matched += 1
    if locked:
        deals._running.release()
    _save(repo, STORE_KEY, pins)
    result = {"at": _stamp(now), "boards": len(rows), "rss_failed": failed, "pins": len(pins), "analyzed": analyzed,
              "matched": matched, "outfits": sum(1 for p in pins.values() if p.get("outfit")),
              "config": _fingerprint(rows)}
    _save(repo, RUN_KEY, result)
    return result


def tick(repo: TrackingRepository, service, now: datetime | None = None, rows: list[dict] | None = None) -> None:
    """Gọi mỗi vòng poll: có bảng, trong giờ chạy, đến hạn (hoặc vừa đổi danh sách bảng) thì chạy một lượt ở luồng nền."""
    moment = now or datetime.now(timezone.utc)
    rows = boards() if rows is None else rows
    if not rows or moment.astimezone(ICT).hour not in RUN_HOURS:
        return
    last = _load(repo, RUN_KEY)
    if last.get("config") == _fingerprint(rows) and last.get("at", "") > _stamp(moment - RUN_EVERY):
        return
    if not _running.acquire(blocking=False):
        return
    _save(repo, RUN_KEY, {**last, "at": _stamp(moment), "config": _fingerprint(rows), "status": "running"})

    def work() -> None:
        try:
            run(repo, rows, deals.MarketSearchClient(service.settings.api_key), service.price_history, moment)
        except Exception:
            logger.exception("[Outfits] lượt lỗi bất ngờ")
        finally:
            _running.release()

    threading.Thread(target=work, name="tet-outfits", daemon=True).start()

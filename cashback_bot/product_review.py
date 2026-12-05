"""PLAN-202: so hai shop cung loai mon tu review Shopee, de dang bai Threads.

Co review_threads_enabled mac dinh tat. Danh sach cap shop de trong cho den khi co shop_id va item_id.
Khong goi bridge khi co tat hoac cache con han. Khong chen ten nguoi review, gia sau ma, hay phan tram giam.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from urllib.request import urlopen

from cashback_bot.db import TrackingRepository
from cashback_bot.shopee_shortener import get_bridge_url

FLAG_KEY = "review_threads_enabled"
OK_TTL = timedelta(hours=6)
ERROR_TTL = timedelta(minutes=15)
_WORD = re.compile(r"\w{3,}", re.UNICODE)


@dataclass(frozen=True)
class CatalogShop:
    label: str
    shop_id: str
    item_id: str


@dataclass(frozen=True)
class ComparisonDraft:
    text: str
    pair_key: str
    bindings: dict[str, str]
    receipt: dict


# Loai mon -> shop theo thu tu uu tien. Dong hang can la shop sau trong cung loai.
# SSIXMEN va POLOMANOR la vi du, chua co ma san pham.
CATALOG: dict[str, tuple[CatalogShop, ...]] = {}


def enabled(repo: TrackingRepository) -> bool:
    return repo.get_state(FLAG_KEY) == "1"


def _now(now: datetime | None) -> datetime:
    if now is None:
        now = datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    return now.astimezone(timezone.utc)


def _hash(value: str) -> str:
    import hashlib
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _comments(payload: dict) -> list[str]:
    comments = []
    for row in payload.get("reviews") or []:
        text = str(row.get("comment") or "").strip()
        if text:
            comments.append(text)
    return comments[:6]


def _summary(payload: dict) -> dict | None:
    summary = payload.get("summary")
    if not isinstance(summary, dict):
        return None
    stars = summary.get("stars") or {}
    try:
        return {
            "rating_total": int(summary.get("rating_total") or 0),
            "stars": {str(star): int(stars.get(str(star), stars.get(star, 0)) or 0) for star in range(1, 6)},
        }
    except (TypeError, ValueError):
        return None


def repeated_phrases(comments: list[str]) -> list[str]:
    """Chi giu cum 2 tu xuat hien o it nhat 2 review trong mau."""
    counts: dict[str, int] = {}
    for comment in comments:
        words = _WORD.findall(comment.casefold())
        seen = set()
        for first, second in zip(words, words[1:]):
            phrase = f"{first} {second}"
            if phrase in seen:
                continue
            seen.add(phrase)
            counts[phrase] = counts.get(phrase, 0) + 1
    ranked = sorted((phrase for phrase, count in counts.items() if count >= 2), key=lambda item: (-counts[item], item))
    return ranked[:3]


def _side(shop: CatalogShop, name: str, payload: dict) -> dict | None:
    comments = _comments(payload)
    summary = _summary(payload)
    if not comments or summary is None or not name.strip():
        return None
    return {
        "label": shop.label,
        "shop_id": shop.shop_id,
        "item_id": shop.item_id,
        "name": name.strip(),
        "summary": summary,
        "comments": comments,
        "phrases": repeated_phrases(comments),
    }


def compose(category: str, left: dict, right: dict) -> str | None:
    if left["shop_id"] == right["shop_id"] and left["item_id"] == right["item_id"]:
        return None
    if category.strip().casefold() == "":
        return None
    lines = [f"{category}: {left['label']} và {right['label']}", ""]
    for side in (left, right):
        stars = side["summary"]["stars"]
        lines.append(f"{side['label']} — {side['name']}")
        lines.append(
            f"{side['summary']['rating_total']} đánh giá. "
            f"5 sao {stars['5']}, 4 sao {stars['4']}, 3 sao {stars['3']}, 2 sao {stars['2']}, 1 sao {stars['1']}."
        )
        lines.append(f"Trong {len(side['comments'])} review có chữ của mẫu này.")
        if side["phrases"]:
            lines.append("Hay gặp trong mẫu: " + "; ".join(side["phrases"]) + ".")
        else:
            lines.append("Mẫu này chưa có ý nào lặp lại ở hai review.")
        lines.append("")
    lines.append("Đây là tóm tắt đánh giá người mua của hai shop, không phải shop đã dùng.")
    text = "\n".join(lines).strip()
    if "%" in text or "thắng" in text.casefold():
        return None
    return text


def same_post(text: str, receipt: dict) -> bool:
    if receipt.get("kind") != "review_compare":
        return False
    try:
        expected = compose(receipt["category"], receipt["left"], receipt["right"])
    except (KeyError, TypeError):
        return False
    return expected == text and receipt.get("pair_key")


def _bindings(text: str, left: dict, right: dict) -> dict[str, str]:
    body = json.dumps({"left": left, "right": right}, ensure_ascii=False, sort_keys=True)
    return {
        "context_sha256": _hash(body),
        "voice_sha256": _hash("review-compare-v1"),
        "policy_sha256": _hash("no-offer-no-winner-no-reviewer-name"),
        "draft_sha256": _hash(text),
    }


def _pair_key(category: str, left: dict, right: dict) -> str:
    shops = sorted((f"{left['shop_id']}:{left['item_id']}", f"{right['shop_id']}:{right['item_id']}"))
    return category.casefold() + "|" + "|".join(shops)


def _fresh(row, now: datetime) -> bool:
    fetched = datetime.fromisoformat(row["fetched_at"])
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=timezone.utc)
    age = now - fetched
    limit = OK_TTL if row["status"] == "ok" else ERROR_TTL
    return age < limit


def _read_cache(conn, shop: CatalogShop, now: datetime) -> dict | None:
    row = conn.execute(
        "SELECT status, fetched_at, report_json, sample_count FROM product_review_cache WHERE shop_id = ? AND item_id = ?",
        (shop.shop_id, shop.item_id),
    ).fetchone()
    if row is None or not _fresh(row, now):
        return None
    report = json.loads(row["report_json"])
    report["status"] = row["status"]
    return report


def _write_cache(conn, shop: CatalogShop, status: str, report: dict, now: datetime) -> None:
    conn.execute(
        """
        INSERT INTO product_review_cache (shop_id, item_id, status, fetched_at, report_json, sample_count)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(shop_id, item_id) DO UPDATE SET
            status = excluded.status,
            fetched_at = excluded.fetched_at,
            report_json = excluded.report_json,
            sample_count = excluded.sample_count
        """,
        (shop.shop_id, shop.item_id, status, now.isoformat(), json.dumps(report, ensure_ascii=False),
         len(report.get("comments") or [])),
    )


def _load_shop(conn, shop: CatalogShop, now: datetime, fetcher) -> dict | None:
    cached = _read_cache(conn, shop, now)
    if cached is not None:
        return cached if cached.get("status") == "ok" else None
    try:
        detail = fetcher.detail(shop.shop_id, shop.item_id)
        reviews = fetcher.reviews(shop.shop_id, shop.item_id)
        side = _side(shop, str(detail.get("name") or ""), reviews)
        status = "ok" if side else "unavailable"
        stored = side or {"comments": []}
    except Exception:
        status = "unavailable"
        stored = {"comments": []}
        side = None
    _write_cache(conn, shop, status, stored, now)
    return side


def draft_comparison(*, used_pair_keys: set[str] | None = None, now: datetime | None = None,
                     repo: TrackingRepository | None = None, fetcher=None) -> ComparisonDraft | None:
    """Tra ve bai so sanh khi co bat va co du hai shop. Co tat hoac thieu du lieu thi None."""
    if repo is None:
        repo = TrackingRepository(os.environ.get("CASHBACK_DB_PATH") or "./data/cashback.sqlite")
    if not enabled(repo):
        return None
    moment = _now(now)
    reader = fetcher or _BridgeFetcher()
    used = used_pair_keys or set()
    with repo.connect() as conn:
        for category, shops in CATALOG.items():
            ready = []
            for shop in shops:
                side = _load_shop(conn, shop, moment, reader)
                if side is not None:
                    ready.append(side)
                if len(ready) == 2:
                    break
            if len(ready) < 2:
                continue
            text = compose(category, ready[0], ready[1])
            if text is None:
                continue
            pair_key = _pair_key(category, ready[0], ready[1])
            if pair_key in used:
                continue
            return ComparisonDraft(
                text=text,
                pair_key=pair_key,
                bindings=_bindings(text, ready[0], ready[1]),
                receipt={"kind": "review_compare", "category": category, "pair_key": pair_key,
                         "left": ready[0], "right": ready[1]},
            )
    return None


class _BridgeFetcher:
    def detail(self, shop_id: str, item_id: str) -> dict:
        payload = _get("/api/product_detail", shop_id, item_id)
        detail = payload.get("detail") if isinstance(payload, dict) else None
        name = ""
        if isinstance(detail, dict):
            name = str(detail.get("title") or detail.get("name") or "")
        return {"name": name}

    def reviews(self, shop_id: str, item_id: str) -> dict:
        payload = _get("/api/product_reviews", shop_id, item_id, {"filter": "with_comments", "page": "1"})
        reviews = payload.get("reviews") if isinstance(payload, dict) else None
        return reviews if isinstance(reviews, dict) else {}


def _get(path: str, shop_id: str, item_id: str, extra: dict | None = None) -> dict:
    params = {"shop_id": shop_id, "item_id": item_id, "timeout_ms": "20000"}
    if extra:
        params.update(extra)
    url = get_bridge_url() + path + "?" + urlencode(params)
    with urlopen(url, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))

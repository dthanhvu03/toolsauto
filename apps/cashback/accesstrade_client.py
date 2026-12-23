"""AccessTrade publisher API — phần chỉ đọc (PLAN-232 / PLAN-238): tìm món TikTok Shop theo chữ cho ô tìm kiếm web.

`GET /v2/tiktokshop_product_feeds` đọc được khi tài khoản CHƯA đăng ký chiến dịch TikTok (thử 18/12). Không tạo link,
không đọc đơn ở đây. Header `Authorization: Token …` (không ghi khoá ra log). AccessTrade giới hạn 10 lệnh / phút.
"""

from __future__ import annotations

import logging
from urllib.parse import urlsplit

import requests

logger = logging.getLogger(__name__)

API_URL = "https://api.accesstrade.vn"
IMAGE_HOSTS = ("ibyteimg.com", "tiktokcdn.com", "tiktokcdn-us.com", "byteimg.com")


class AccessTradeError(Exception):
    pass


def _int(value: object) -> int:
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


def _amount(price: object) -> int:
    """{"minimum_amount": "81000", "maximum_amount": "99000"} → giá thấp nhất."""
    return _int(price.get("minimum_amount") or price.get("maximum_amount")) if isinstance(price, dict) else 0


def _https(url: object, hosts: tuple[str, ...]) -> str:
    text = str(url or "")
    host = (urlsplit(text).hostname or "").lower()
    ok = text.startswith("https://") and any(host == h or host.endswith("." + h) for h in hosts) and '"' not in text
    return text if ok else ""


def parse_tiktok(product: dict) -> dict | None:
    """Một món trong `data.products` → dòng cho web; thiếu id / giá / link thì bỏ."""
    pid = str(product.get("id") or "")
    price = _amount(product.get("sales_price"))
    link = _https(product.get("detail_link"), ("tiktok.com",))
    if not pid.isdigit() or price <= 0 or not link:
        return None
    original = _amount(product.get("original_price"))
    shop = product.get("shop") if isinstance(product.get("shop"), dict) else {}
    try:
        rating = round(float(product.get("rating_star") or 0), 1)
    except (TypeError, ValueError):
        rating = 0.0
    return {"id": pid, "name": str(product.get("title") or "")[:200], "price": price,
            "usual": original if original > price else 0, "sold": _int(product.get("units_sold")), "rating": rating,
            "shop": str(shop.get("name") or "")[:80], "image": _https(product.get("main_image_url"), IMAGE_HOSTS),
            "link": f"https://www.tiktok.com/view/product/{pid}", "in_stock": product.get("has_inventory") is not False}


class AccessTradeClient:
    def __init__(self, api_key: str, url: str = API_URL, timeout: float = 15):
        self._api_key = api_key
        self._url = url
        self._timeout = timeout

    def tiktok_search(self, keyword: str, limit: int = 20) -> list[dict]:
        params = {"title_keywords": keyword, "limit": limit, "sort_field": "BEST_SELLERS"}
        try:
            response = requests.get(self._url + "/v2/tiktokshop_product_feeds", params=params, timeout=self._timeout,
                                    headers={"Authorization": f"Token {self._api_key}", "Content-Type": "application/json"})
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise AccessTradeError(type(exc).__name__) from exc
        data = payload.get("data") if isinstance(payload, dict) else None
        if response.status_code != 200 or not isinstance(data, dict) or not isinstance(data.get("products"), list):
            raise AccessTradeError(f"http_{response.status_code}")
        rows = [parse_tiktok(p) for p in data["products"] if isinstance(p, dict)]
        return [r for r in rows if r is not None]

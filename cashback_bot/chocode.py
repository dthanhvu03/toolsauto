"""Giá Shopee hiện tại của món deal, qua ChoCode (PLAN-205 §13, chuyển vào bot ở PLAN-206).

Lịch sử giá AddLiveTag ghi sai thang ở một số món (08/12: rèm 7545794832 ghi 63.000đ cả 30 ngày, Shopee bán
149.999đ–245.000đ), nên lượt quét deal soát giá bằng ChoCode `get_product_info_batch`: một lượt gọi cho cả lô món.
Gói miễn phí 1.000 lượt / tháng, 10 lượt / phút; gọi lỗi hay hết lượt thì `deals.verify_prices` quay về AddLiveTag.

Giá lấy `price_vnd` (giá đang bán của phân loại hiện trên thẻ Shopee). Không lấy `price` / `price_display`: hai trường
này đã trừ voucher sàn (08/12: `MAUREFT12NEW100` −100k) mà không phải khách nào cũng dùng được.
"""

from __future__ import annotations

from collections.abc import Iterator

import requests

from cashback_bot.price_watch import PricePoint, PriceWatchError

URL = "https://shopee-api.chocode.com.vn/v1/shopee/get_product_info_batch"
BATCH = 50
UNIT = 100_000  # giá thô Shopee: 388.000đ ghi 38800000000


def _whole(value: object) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def parse(row: object) -> tuple[int, PricePoint] | None:
    """(item_id, giá đang bán) của một dòng; dòng lạ thì None."""
    if not isinstance(row, dict):
        return None
    item_id = _whole(row.get("item_id"))
    card = row.get("item_card_display_price") if isinstance(row.get("item_card_display_price"), dict) else {}
    promo = _whole(card.get("applied_product_promo_price"))
    price = _whole(row.get("price_vnd")) or (promo // UNIT if promo else None)
    if item_id is None or price is None:
        return None
    sold_out = bool(row.get("is_sold_out")) or row.get("stock") == 0
    return item_id, PricePoint(price, False, False if sold_out else True)


def strike(row: object) -> int:
    """Giá gạch Shopee hiện trên thẻ (0 = không có)."""
    card = row.get("item_card_display_price") if isinstance(row, dict) else None
    value = _whole(card.get("strikethrough_price")) if isinstance(card, dict) else None
    return value // UNIT if value else 0


class ChoCodePrices:
    def __init__(self, api_key: str, url: str = URL, timeout: float = 90):
        self._api_key = api_key
        self._url = url
        self._timeout = timeout

    def latest(self, pairs: list[tuple[int, int]]) -> dict[int, PricePoint]:
        """Giá của từng (shop_id, item_id). Lỗi mạng, hết lượt, Shopee chặn: PriceWatchError."""
        found: dict[int, PricePoint] = {}
        for rows in self.batches(pairs):
            found.update(p for p in map(parse, rows) if p)
        return found

    def batches(self, pairs: list[tuple[int, int]]) -> Iterator[list]:
        """Dòng thô từng lô BATCH món, mỗi lô một lượt gọi. Lô lỗi: PriceWatchError (các lô trước đã trả vẫn dùng được)."""
        for start in range(0, len(pairs), BATCH):
            body = {"items": [[shop, item] for shop, item in pairs[start:start + BATCH]]}
            try:
                response = requests.post(self._url, json=body, headers={"X-API-Key": self._api_key},
                                         timeout=self._timeout)
                payload = response.json()
            except (requests.RequestException, ValueError) as exc:
                raise PriceWatchError(f"chocode_{type(exc).__name__}") from exc
            if isinstance(payload, dict):  # bản bọc {"data": {"items": [...]}} hoặc báo lỗi {"detail": ...}
                payload = (payload.get("data") or {}).get("items") if isinstance(payload.get("data"), dict) else None
            if response.status_code != 200 or not isinstance(payload, list):
                raise PriceWatchError(f"chocode_http_{response.status_code}")
            yield payload

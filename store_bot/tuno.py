"""Client API tunoshop.site (nguồn hàng thứ hai, PLAN-230).

Khác FatCat ở điểm quan trọng nhất: POST /orders KHÔNG có mã chống mua trùng.
Gửi hai lần là mất tiền hai lần. Vì vậy:
- Mỗi đơn chỉ gọi `buy` một lần; Fulfiller giữ chỗ trong DB trước khi gọi.
- Lịch sử ví trong /me có dòng «purchase» kèm mã đơn: so trước / sau để biết lệnh mua đã ăn chưa và trừ bao nhiêu.
- Chỉ coi là đã giao khi phản hồi có đúng số món đã đặt. Mọi trường hợp khác trả PENDING, kèm `raw` để admin xem.
- Nội dung phản hồi chứa tài khoản khách mua: không ghi ra log.
"""

from __future__ import annotations

import json
import logging

import requests

from store_bot.upstream import DELIVERED, PENDING, REJECTED, BuyResult, UpstreamError

logger = logging.getLogger("store_bot")

REJECT_STATUSES = {400, 401, 402, 403, 404, 409, 422, 429}
READ_TIMEOUT = 20
BUY_TIMEOUT = 60
RAW_MAX_CHARS = 500_000
_ITEM_LISTS = ("items", "accounts", "lines", "goods", "data")
_ITEM_TEXTS = ("content", "text", "data", "result", "items", "accounts")
_NESTED = ("order", "data", "result")


class NotSent(UpstreamError):
    """Chưa gửi lệnh mua: chắc chắn chưa mất tiền, thử lại được."""


class TunoClient:
    def __init__(self, base_url: str, api_key: str):
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._formats: dict[str, str | None] = {}

    def _get(self, path: str) -> dict:
        try:
            response = requests.get(f"{self._base}{path}", headers=self._headers, timeout=READ_TIMEOUT)
        except requests.RequestException as exc:
            raise UpstreamError(type(exc).__name__) from exc
        if response.status_code != 200:
            raise UpstreamError(f"http {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise UpstreamError("không phải JSON") from exc
        if not isinstance(payload, dict):
            raise UpstreamError("phản hồi lạ")
        return payload

    def products(self) -> list[dict]:
        """Danh sách món, đổi về đúng dạng `sync_upstream` đang đọc của FatCat (thêm `ref` = sku)."""
        products = self._get("/products").get("products")
        if not isinstance(products, list) or not products:
            raise UpstreamError("thiếu products")  # danh sách rỗng coi là lỗi, kẻo ẩn hết món đang bán
        self._formats = {str(p.get("sku") or "").strip(): _format(p) for p in products if isinstance(p, dict)}
        rows = []
        for item in products:
            row = _product_row(item)
            if row is not None:
                rows.append(row)
        if not rows:
            raise UpstreamError("không đọc được món nào")
        return rows

    def balance(self) -> int:
        return self.snapshot()[0]

    def snapshot(self) -> tuple[int, dict[str, int]]:
        """(số dư, {mã đơn: số tiền đã trừ} của các lần mua trong lịch sử ví), đọc cùng một lượt."""
        # /me còn chứa thông tin cá nhân chủ tài khoản: chỉ lấy đúng hai thứ này, không trả / ghi phần còn lại.
        payload = self._get("/me")
        user = payload.get("user")
        value = _money(user.get("balance")) if isinstance(user, dict) else None
        if value is None:
            raise UpstreamError("thiếu số dư")
        orders = {}
        for row in payload.get("ledger") or []:
            if isinstance(row, dict) and row.get("kind") == "purchase" and row.get("reference"):
                amount = _money(row.get("amount"))
                if amount is not None:
                    orders[str(row["reference"])] = abs(amount)
        return value, orders

    def buy(self, sku: str, quantity: int) -> BuyResult:
        if sku not in self._formats:  # tiến trình API không chạy đồng bộ nên chưa biết định dạng của món
            try:
                self.products()
            except UpstreamError as exc:
                raise NotSent(f"không đọc được danh sách món: {exc}") from exc
            if sku not in self._formats:
                raise NotSent("nguồn không còn món này trong danh sách")
        body = {"sku": sku, "quantity": quantity}
        if self._formats[sku]:
            body["format"] = self._formats[sku]
        try:
            response = requests.post(f"{self._base}/orders", json=body, headers=self._headers, timeout=BUY_TIMEOUT)
        except requests.RequestException as exc:
            logger.warning("[Store] TunoShop mua lỗi mạng: %s", type(exc).__name__)
            return BuyResult(PENDING, message=type(exc).__name__)
        code, raw = response.status_code, response.text[:RAW_MAX_CHARS]
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if code in REJECT_STATUSES:
            return BuyResult(REJECTED, status_code=code, message=_message(payload), raw=raw)
        if not 200 <= code < 300:
            return BuyResult(PENDING, status_code=code, message=_message(payload) or f"http {code}", raw=raw)
        items = find_items(payload, quantity)
        if items is None:
            return BuyResult(PENDING, status_code=code, message="không đọc được hàng trong phản hồi", raw=raw)
        return BuyResult(DELIVERED, items, _order_id(payload), status_code=code, raw=raw)


def _format(item: dict) -> str | None:
    """Định dạng nhận hàng: Muse lấy cookie nguyên bản (như khi mua trên bot của họ), món Dola lấy đủ trường."""
    if "muse_raw" in (item.get("cookieFormats") or ()):
        return "muse_raw"
    return "full" if item.get("formatEnabled") else None


def order_code(reference: str) -> str:
    """order:8e462381-… → 8E462381, đúng mã khách / chủ bot thấy trên bot TunoShop."""
    return reference.rpartition(":")[2][:8].upper()


def _product_row(item) -> dict | None:
    if not isinstance(item, dict):
        return None
    sku, price = str(item.get("sku") or "").strip(), _money(item.get("unitPrice") or item.get("price"))
    if not sku or not price or price <= 0:
        return None
    name = str(item.get("name") or sku).strip()
    description = str(item.get("description") or "").strip()
    hours = _money(item.get("warrantyHours")) or 0
    if hours and "BH" not in name.upper():
        name = f"{name} (BH {hours}H)"
    return {"ref": sku, "name": name, "description": description, "price_vnd": price,
            "stock": (_money(item.get("stock")) or 0) if item.get("active", True) else 0}


def find_items(payload, quantity: int) -> list[str] | None:
    """Các món trong phản hồi mua. Chưa có mẫu phản hồi thật nên chỉ nhận khi số món khớp ĐÚNG số đã đặt."""
    if not isinstance(payload, dict):
        return None
    for source in (payload, *(payload[k] for k in _NESTED if isinstance(payload.get(k), dict))):
        for key in _ITEM_LISTS:
            found = source.get(key)
            if isinstance(found, list) and len(found) == quantity and all(
                    isinstance(x, str) and x.strip() for x in found):
                return [x.strip() for x in found]
        for key in _ITEM_TEXTS:
            text = source.get(key)
            if isinstance(text, str):
                lines = [line.strip() for line in text.splitlines() if line.strip()]
                if len(lines) == quantity:
                    return lines
    return None


def _order_id(payload) -> str | None:
    for source in (payload.get("order"), payload):
        if isinstance(source, dict):
            for key in ("code", "orderId", "order_id", "id"):
                if isinstance(source.get(key), (str, int)) and not isinstance(source.get(key), bool):
                    return str(source[key])[:60]
    return None


def _money(value) -> int | None:
    """API trả tiền dạng chuỗi ("700"). Không phải số thì None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None


def _message(payload) -> str:
    if not isinstance(payload, dict):
        return ""
    value = payload.get("message") or payload.get("error") or payload.get("detail") or ""
    return (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))[:200]

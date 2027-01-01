"""Client API MITA — canboso.com, Buyer API v2 (nguồn hàng thứ tư). Tài liệu: https://canboso.com/api/swagger

POST /purchase bắt buộc `Idempotency-Key`: gửi lại đúng yêu cầu cũ cùng mã thì trả lại đơn cũ, không trừ ví lần hai.
Vẫn chạy theo khung nguồn thêm: đọc ví trước / sau, không chắc kết quả thì dừng chờ admin.
- 409 dùng chung cho «hết hàng», «đang mua dở», «trùng mã»: chỉ khi lời báo nói rõ hết hàng mới coi là từ chối.
- Vượt hạn mức gọi thì bị khoá tăng dần tới 6 giờ: gặp 429 là nghỉ đủ `Retry-After`, không gọi gì trong lúc đó.
- Món nâng chính chủ (PLAN-284) chỉ lấy loại cần email hoặc số điện thoại khách. Món đòi mật khẩu (Copilot, VieON) hay
  mã trên TV (đổi liên tục) thì bỏ. MITA nhận đơn, trừ tiền, trả «paid»; người bán làm tay xong mới «completed»:
  hỏi lại bằng `GET /orders?orderCode=`.
- Khoá nằm trong địa chỉ và thân yêu cầu, phản hồi mua chứa tài khoản khách: không ghi cả hai ra log.
"""

from __future__ import annotations

import logging
import math
import re
import time

import requests

from store.customer_input import EMAIL, PHONE
from store.tp import shop_description
from store.tuno import NotSent
from store.upstream import DELIVERED, PENDING, REJECTED, BuyResult, UpstreamError

logger = logging.getLogger("store")

READ_TIMEOUT = 20
BUY_TIMEOUT = 60
RAW_MAX_CHARS = 500_000
REST_DEFAULT, REST_MAX = 60, 6 * 3600  # giây nghỉ sau 429 khi thiếu / quá mức `Retry-After`
REJECT_STATUSES = {400, 401, 403, 404, 429}
_OUT_OF_STOCK = re.compile(r"hết hàng|không đủ (hàng|số lượng|tồn)|tồn kho|out of stock|inventory|stock", re.IGNORECASE)
# Món `upgrade_account` không ghi cần gì ngoài «tài khoản»: chỉ mở món đã đọc mô tả và biết chắc không đòi mật khẩu.
_ACCOUNT_KINDS = ((re.compile(r"youtube", re.IGNORECASE), EMAIL), (re.compile(r"fpt play.*chính chủ", re.IGNORECASE), PHONE))
WAIT_STATUSES = {"paid", "pending", "processing"}


class MitaClient:
    def __init__(self, base_url: str, api_key: str, clock=time.monotonic):
        self._base, self._key, self._clock = base_url.rstrip("/"), api_key, clock
        self._rest_until = 0.0

    def _resting(self) -> int:
        return max(0, math.ceil(self._rest_until - self._clock()))

    def _rest(self, response) -> None:
        wait = _money(response.headers.get("Retry-After"))
        self._rest_until = self._clock() + min(wait if wait and wait > 0 else REST_DEFAULT, REST_MAX)

    def _get(self, path: str, **params: str) -> dict:
        if left := self._resting():
            raise UpstreamError(f"đang nghỉ {left} giây vì gọi quá hạn mức")
        try:
            response = requests.get(f"{self._base}{path}", params={"key": self._key, **params}, timeout=READ_TIMEOUT)
        except requests.RequestException as exc:
            raise UpstreamError(type(exc).__name__) from None  # lời lỗi gốc có địa chỉ kèm khoá
        if response.status_code == 429:
            self._rest(response)
        payload = _json(response)
        if response.status_code != 200 or not isinstance(payload, dict) or payload.get("success") is False:
            raise UpstreamError(f"http {response.status_code}")
        return payload

    def products(self) -> list[dict]:
        """Danh sách món, đổi về đúng dạng `sync_upstream` đọc (`ref` = productId)."""
        items = self._get("/products").get("products")
        if not isinstance(items, list) or not items:
            raise UpstreamError("thiếu products")  # danh sách rỗng coi là lỗi, kẻo ẩn hết món đang bán
        rows = [row for row in map(_product_row, items) if row is not None]
        if not rows:
            raise UpstreamError("không có món nào bot bán được")
        return rows

    def balance(self) -> int:
        payload = self._get("/balance")
        value = _money(payload.get("balance"))
        if payload.get("currency") != "VND" or value is None:
            raise UpstreamError("ví không phải VND hoặc thiếu số dư")
        return value

    def snapshot(self) -> tuple[int, dict[str, int]]:
        """(số dư, lịch sử mua). Lịch sử chỉ có 10 đơn gần nhất: tiền đã trừ tính theo phản hồi mua và chênh số dư."""
        return self.balance(), {}

    def order(self, order_code: str, quantity: int) -> BuyResult:
        """Tra một đơn đã đặt. DELIVERED khi MITA báo xong (kèm hàng nếu có) · PENDING khi còn làm · REJECTED khi trạng
        thái lạ (huỷ, hoàn…) để admin xem. Lỗi mạng / quá hạn mức ném UpstreamError."""
        rows = self._get("/orders", orderCode=order_code).get("orders")
        row = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else None
        if row is None or str(row.get("orderCode") or "").lower() != order_code.lower():
            raise UpstreamError("không thấy đơn")
        status = str(row.get("status") or "")
        if status in WAIT_STATUSES:
            return BuyResult(PENDING, upstream_order_id=order_code, message=status)
        if status != "completed":
            return BuyResult(REJECTED, upstream_order_id=order_code, message=f"MITA báo trạng thái «{status[:40]}»")
        delivery = row.get("delivery")
        return BuyResult(DELIVERED, _goods(delivery, quantity), order_code)

    def buy(self, ref: str, quantity: int, request_id: str | None = None, needs: str | None = None,
            customer_input: str | None = None) -> BuyResult:
        if not request_id:
            raise ValueError("MITA cần request_id để không mua trùng")
        if left := self._resting():
            raise NotSent(f"đang nghỉ {left} giây vì gọi quá hạn mức")
        # `request_id` chỉ có 12 ký tự đầu của mã món, mà mã MITA tạo cùng lúc thì giống nhau phần đầu: thêm phần cuối.
        headers = {"Idempotency-Key": f"{request_id}-{ref[-12:]}"}
        body = {"key": self._key, "product_id": ref, "quantity": quantity}
        if needs:
            if not customer_input or quantity != 1:
                raise NotSent("thiếu email / số điện thoại của khách")
            # Theo tài liệu, nâng cấp một tài khoản cũng nhận `customer_email`; số điện thoại thì gửi `customer_accounts`.
            body |= {"customer_email": customer_input} if needs == EMAIL else {"customer_accounts": [customer_input]}
        try:
            response = requests.post(f"{self._base}/purchase", json=body, headers=headers, timeout=BUY_TIMEOUT)
        except requests.RequestException as exc:
            logger.warning("[Store] MITA mua %s lỗi mạng: %s", request_id, type(exc).__name__)
            return BuyResult(PENDING, message=type(exc).__name__)
        code, raw, payload = response.status_code, response.text[:RAW_MAX_CHARS], _json(response)
        message = _message(payload)
        if code == 429:
            self._rest(response)
        if code in REJECT_STATUSES or (code == 409 and _OUT_OF_STOCK.search(message)):
            short = code == 400 and isinstance(payload, dict) and isinstance(payload.get("payment"), dict)
            return BuyResult(REJECTED, status_code=402 if short else code, message=message, raw=raw)  # 402 = ví thiếu
        if code != 200 or not isinstance(payload, dict) or payload.get("success") is not True:
            return BuyResult(PENDING, status_code=code, message=message or f"http {code}", raw=raw)
        return _result(payload, quantity, code, raw, bool(needs))


def _goods(delivery, quantity: int) -> list[str]:
    """Hàng của đơn, mỗi món một dòng. Phần nguồn tặng thêm ghi chung vào món cuối để khách nhận đủ mà số món đã bán,
    giá vốn và tiền hoàn vẫn tính theo số khách mua."""
    accounts = delivery.get("accounts") if isinstance(delivery, dict) else None
    items = [line for line in map(_account_line, accounts) if line] if isinstance(accounts, list) else []
    if len(items) > quantity:
        items = [*items[:quantity - 1], "\n🎁 Tặng thêm: ".join(items[quantity - 1:])]
    return items


def _result(payload: dict, quantity: int, code: int, raw: str, by_hand: bool = False) -> BuyResult:
    order, payment, delivery = (payload.get(k) if isinstance(payload.get(k), dict) else {} for k in ("order", "payment", "delivery"))
    order_code = str(order.get("orderCode") or "")[:60] or None
    charged = _money(payment.get("amount")) if payment.get("currency") == "VND" else None
    items = _goods(delivery, quantity)
    status = str(order.get("status") or "")
    if status == "completed" and (by_hand or len(items) >= quantity):
        return BuyResult(DELIVERED, items, order_code, charged, code, raw=raw)
    note = "MITA chờ người bán xử lý tay" if status == "paid" else f"MITA trả {len(items)}/{quantity} món, trạng thái «{status}»"
    return BuyResult(PENDING, items, order_code, charged, code, message=note, raw=raw)


def _account_line(account) -> str:
    """Một tài khoản trên một dòng như các nguồn khác: user|password|email khôi phục|hạn|ghi chú."""
    if isinstance(account, str):
        return " ".join(account.split())
    if not isinstance(account, dict):
        return ""
    parts = (account.get(k) for k in ("user", "password", "verifyEmail", "expiryText", "otherInfo"))
    return "|".join(" ".join(str(p).split()) for p in parts if p is not None and str(p).strip())


def _customer_needs(kind, needs: dict, name: str) -> tuple[bool, str | None]:
    """(bot bán được không, thông tin cần khách đưa)."""
    email, account, months = (bool(needs.get(k)) for k in ("customerEmail", "customerAccounts", "slotMonths"))
    if kind == "account":
        return not (email or account or months), None
    if kind == "slot":
        return email and not account and not months, EMAIL
    if kind == "upgrade_account" and account and not months:
        found = next((what for pattern, what in _ACCOUNT_KINDS if pattern.search(name)), None)
        return found is not None, found
    return False, None


def _product_row(item) -> dict | None:
    if not isinstance(item, dict):
        return None
    needs, price = item.get("purchaseRequirements") or {}, item.get("price") or {}
    ref, cost = str(item.get("productId") or "").strip(), _money(price.get("amount"))
    if not ref or not cost or cost <= 0 or price.get("currency") != "VND":
        return None
    name = str(item.get("name") or ref).strip()
    known, kind = _customer_needs(item.get("productType"), needs, name)
    if not known:
        return None
    row = {"ref": ref, "name": name, "description": shop_description(item.get("description"), name), "price_vnd": cost,
           "stock": max(_money((item.get("availability") or {}).get("available")) or 0, 0)}
    if kind:
        return {**row, "needs": kind, "max_quantity": 1}  # mỗi đơn một tài khoản khách
    fixed = _money(needs.get("quantityFixed"))
    return {**row, "max_quantity": fixed} if fixed else row


def _json(response):
    try:
        return response.json()
    except ValueError:
        return None


def _money(value) -> int | None:
    """Tiền / số lượng dạng số hoặc chuỗi; phần lẻ làm tròn lên để không tính thiếu vốn."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return math.ceil(float(value))
    except (TypeError, ValueError, OverflowError):
        return None


def _message(payload) -> str:
    value = payload.get("message") if isinstance(payload, dict) else ""
    return value[:200] if isinstance(value, str) else ""

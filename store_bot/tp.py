"""Client API Connect của TP — bot.zero4h.com (nguồn hàng thứ ba, PLAN-257).

Giống FatCat ở điểm quan trọng nhất: POST /buy có mã chống mua trùng (`request_id`). Gửi lại cùng mã và cùng nội dung
thì TP trả lại đơn cũ, không trừ ví lần hai. Bot dùng một mã cố định cho mỗi đơn (`aistore-<mã đơn>`), nên kể cả khi
admin bấm «mua lại» đơn chưa rõ kết quả thì cũng chỉ lấy lại đơn cũ.

Mã gồm cả mã món (`aistore-<mã đơn>-<mã món>`), để đơn đổi nguồn sang món TP khác không trùng mã.
Vẫn chạy theo khung nguồn thêm (PLAN-230): đọc ví trước / sau, không chắc kết quả thì dừng chờ admin.
Phản hồi mua chứa tài khoản khách: không ghi ra log.
"""

from __future__ import annotations

import json
import logging
import re
import time

import requests

from store_bot.upstream import DELIVERED, PENDING, REJECTED, BuyResult, UpstreamError

logger = logging.getLogger("store_bot")

# 409: trùng mã khác nội dung, hết hàng, giá đổi. Theo tài liệu TP, các mã này không trừ ví.
REJECT_STATUSES = {400, 401, 402, 403, 404, 409, 422, 429}
READ_TIMEOUT = 20
BUY_TIMEOUT = 60
POLL_SEC = 40  # đơn «processing» (TP đang lấy hàng ở nguồn của họ): hỏi lại trong khoảng này rồi để admin xem
POLL_EVERY = 4
RAW_MAX_CHARS = 500_000
SKIP_FULFILLMENT = {"manual", "email"}  # bot không thu email; đơn làm tay khiến khách chờ lâu
UNKNOWN_STOCK = 5  # món mới chưa từng đọc được tồn (báo giá lỗi); món cũ thì giữ số lần trước. Hết thật thì TP trả 409
QUOTE_MAX = 20  # mỗi lượt đồng bộ hỏi tồn thật tối đa ngần này món (TP cho 30 lần đọc / phút)
QUOTE_GAP = 0.3
SOURCE_UNAVAILABLE = "source_unavailable"  # lỗi báo giá: nguồn của TP cho món này đang không lấy được hàng
UNAVAILABLE_ROUNDS = 3  # TP báo lỗi trên chập chờn: chỉ coi là hết hàng khi báo ngần này lượt đồng bộ liền
DONE, WAITING, REFUNDED = "completed", ("processing",), "refunded"
# Câu TP mời người mua nhắn riêng cho họ: khách của shop đọc không biết nhắn ai, nên bỏ cả dòng.
_CONTACT_LINE = re.compile(r"\b(ib|inbox|nh[ắa]n\s+(ri[êe]ng|tin)|li[êe]n\s+h[ệe]|zalo|tele(gram)?)\b|t\.me/|(?<![\w.])@[A-Za-z]\w{3,}\b",
                           re.IGNORECASE)
_WARRANTY_CODE = re.compile(r"\((fw|nw|bhf|kbh|w\d+[hd])\)", re.IGNORECASE)
_MENTIONS_WARRANTY = re.compile(r"b[ảa]o\s*h[àa]nh|\bkbh\b|\bbh\w*\b|warrant", re.IGNORECASE)


def request_id(order_id: int, ref: str) -> str:
    """Cố định theo đơn và món: gửi lại vẫn cùng mã; đơn đổi sang món TP khác (PLAN-258) thì mã khác, không bị 409."""
    return f"aistore-{int(order_id)}-{''.join(c for c in str(ref) if c.isalnum())[:12]}"


class TPClient:
    def __init__(self, base_url: str, api_key: str, sleep=time.sleep):
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._sleep = sleep
        self._unavailable: dict[str, int] = {}  # món → số lượt liền TP báo source_unavailable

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
        if isinstance(payload, list):
            payload = {"products": payload}
        if not isinstance(payload, dict):
            raise UpstreamError("phản hồi lạ")
        return payload

    def products(self) -> list[dict]:
        """Danh sách món, đổi về đúng dạng `sync_upstream` đọc (thêm `ref` = id sản phẩm TP)."""
        payload = self._get("/products")
        items = next((payload[k] for k in ("products", "data", "items") if isinstance(payload.get(k), list)), None)
        if not items:
            raise UpstreamError("thiếu products")  # danh sách rỗng coi là lỗi, kẻo ẩn hết món đang bán
        rows = [row for row in map(_product_row, items) if row is not None]
        if not rows:
            raise UpstreamError("không đọc được món nào")
        self._real_stock([row for row in rows if row.get("stock_guess")])
        return rows

    def _real_stock(self, rows: list[dict]) -> None:
        """Món TP lấy từ nguồn khác: danh sách không có tồn, nhưng báo giá (`/quote`) có.
        Đọc được thì bỏ cờ `stock_guess`; lỗi thì để cờ, `sync_upstream` giữ số tồn lần trước.
        TP báo `source_unavailable` (nguồn của TP không lấy được hàng) `UNAVAILABLE_ROUNDS` lượt liền thì coi như
        hết hàng tới khi có lại; báo lẻ thì giữ số lần trước, để món không nhảy 0 ↔ có hàng và đăng kênh «hàng mới về»."""
        for asked, row in enumerate(rows[:QUOTE_MAX]):
            if asked:
                self._sleep(QUOTE_GAP)
            try:
                response = requests.get(f"{self._base}/products/{row['ref']}/quote?qty=1", headers=self._headers,
                                        timeout=READ_TIMEOUT)
            except requests.RequestException:
                continue
            payload = _json(response)
            if response.status_code == 429:
                return  # hết lượt đọc: để lượt sau
            ref = str(row["ref"])
            if isinstance(payload, dict) and payload.get("error") == SOURCE_UNAVAILABLE:
                self._unavailable[ref] = self._unavailable.get(ref, 0) + 1
                if self._unavailable[ref] >= UNAVAILABLE_ROUNDS:
                    row["stock"] = 0
                    row.pop("stock_guess", None)
                continue
            if response.status_code != 200 or not isinstance(payload, dict):
                continue
            stock = _money(payload.get("stock"))
            if stock is not None:
                self._unavailable.pop(ref, None)
                row["stock"] = max(stock, 0)
                row.pop("stock_guess", None)

    def balance(self) -> int:
        payload = self._get("/me")
        for source in (payload, payload.get("wallet"), payload.get("data"), payload.get("user")):
            if isinstance(source, dict):
                for key in ("balance", "balance_vnd", "wallet_balance"):
                    value = _money(source.get(key))
                    if value is not None:
                        return value
        raise UpstreamError("thiếu số dư")

    def snapshot(self) -> tuple[int, dict[str, int]]:
        """(số dư, lịch sử mua). TP không trả lịch sử ví trong /me: tiền đã trừ tính theo chênh lệch số dư."""
        return self.balance(), {}

    def buy(self, ref: str, quantity: int, request_id: str | None = None) -> BuyResult:
        if not request_id:
            raise ValueError("TP cần request_id để không mua trùng")
        body = {"request_id": request_id, "product_id": ref, "qty": quantity}
        try:
            response = requests.post(f"{self._base}/buy", json=body, timeout=BUY_TIMEOUT,
                                     headers={**self._headers, "Idempotency-Key": request_id})
        except requests.RequestException as exc:
            logger.warning("[Store] TP mua %s lỗi mạng: %s", request_id, type(exc).__name__)
            return BuyResult(PENDING, message=type(exc).__name__)
        code, raw = response.status_code, response.text[:RAW_MAX_CHARS]
        payload = _json(response)
        if code in REJECT_STATUSES:
            return BuyResult(REJECTED, status_code=code, message=_message(payload), raw=raw)
        if not 200 <= code < 300 or not isinstance(payload, dict):
            return BuyResult(PENDING, status_code=code, message=_message(payload) or f"http {code}", raw=raw)
        order_code = str(payload.get("order_code") or "")[:60] or None
        waited = 0
        while payload.get("status") in WAITING and order_code and waited < POLL_SEC:
            self._sleep(POLL_EVERY)
            waited += POLL_EVERY
            try:
                again = requests.get(f"{self._base}/orders/{order_code}", headers=self._headers, timeout=READ_TIMEOUT)
            except requests.RequestException:
                continue
            fresh = _json(again)
            if again.status_code == 200 and isinstance(fresh, dict):
                payload, raw = fresh, again.text[:RAW_MAX_CHARS]
        return _result(payload, quantity, order_code, code, raw)


def _result(payload: dict, quantity: int, order_code: str | None, code: int, raw: str) -> BuyResult:
    status = str(payload.get("status") or "")
    charged = _money(payload.get("charged"))
    if status == REFUNDED:
        return BuyResult(REJECTED, [], order_code, status_code=code, message="TP đã hoàn tiền đơn này", raw=raw)
    accounts = payload.get("accounts")
    items = [str(x).strip() for x in accounts if str(x).strip()] if isinstance(accounts, list) else []
    if status == DONE and len(items) == quantity:
        return BuyResult(DELIVERED, items, order_code, charged, code, raw=raw)
    note = {"processing": "TP đang lấy hàng", "waiting_manual": "TP chờ shop xử lý tay",
            "review": "TP cần shop kiểm tra"}.get(status) or f"TP trả {len(items)}/{quantity} món, trạng thái «{status}»"
    return BuyResult(PENDING, items, order_code, charged, code, message=note, raw=raw)


def _product_row(item) -> dict | None:
    if not isinstance(item, dict):
        return None
    ref = str(item.get("id") or item.get("product_id") or "").strip()
    price = _money(next((item[k] for k in ("price", "unit_price", "price_vnd") if item.get(k) is not None), None))
    fulfillment = str(item.get("fulfillment") or "").lower()
    if not ref or not price or price <= 0 or fulfillment in SKIP_FULFILLMENT or item.get("require_email") is True:
        return None  # bot không thu email người mua
    stock = _money(item.get("stock"))
    unknown = stock is None and fulfillment == "supplier" and item.get("active") is not False
    if stock is None:
        stock = UNKNOWN_STOCK if fulfillment == "supplier" else 0
    if item.get("active") is False:
        stock = 0
    name = str(item.get("name") or ref).strip()
    return {"ref": ref, "name": name, "description": shop_description(item.get("description"), name),
            "price_vnd": price, "stock": max(stock, 0), **({"stock_guess": True} if unknown else {})}


def shop_description(raw, name: str) -> str:
    """Mô tả TP cho khách của shop: bỏ dòng mời nhắn riêng TP; TP không nhắc bảo hành thì thêm dòng đọc từ tên món.
    TP để trống thì trả rỗng (bot giữ mô tả đang có)."""
    lines = [line.rstrip() for line in str(raw or "").replace("\r\n", "\n").split("\n")]
    kept = "\n".join(line for line in lines if not _CONTACT_LINE.search(line)).strip()
    kept = re.sub(r"\n{3,}", "\n\n", kept)
    if not kept:
        return ""
    line = warranty_line(name)
    return kept if _MENTIONS_WARRANTY.search(kept) or not line else f"{kept}\n\n{line}"


def warranty_line(name: str) -> str:
    """Bảo hành theo mã TP trong tên: FW = full, NW = không, W12H / W1D / W25D = có hạn; không mã thì rỗng."""
    found = _WARRANTY_CODE.findall(name or "")
    code = found[-1].lower() if found else ""
    if code in {"fw", "bhf", "full"}:
        return "🛡 Bảo hành: full trong thời hạn gói."
    if code in {"nw", "kbh"}:
        return "🛡 Không bảo hành — kiểm tra ngay khi nhận."
    match = re.fullmatch(r"w(\d+)([hd])", code)
    if match:
        return f"🛡 Bảo hành: {match[1]} {'giờ' if match[2] == 'h' else 'ngày'} kể từ lúc nhận hàng."
    return ""


def _json(response):
    try:
        return response.json()
    except ValueError:
        return None


def _money(value) -> int | None:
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

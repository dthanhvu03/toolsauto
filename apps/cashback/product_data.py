"""Product Data API và cửa kiểm tra cache. HTTP 200 chưa đủ để đưa số tiền."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import threading
import time
from urllib.parse import urlencode

import requests

from cashback.deadline_http import DeadlineHttpError, remaining, request_bytes
from cashback.shopee_url import ShopeeTarget, canonical_product_url, is_canonical_product_url

_VALID_SOURCES = {"api", "db"}
# Mức hoa hồng Shopee mọi đơn thật đều được (đối chiếu AMS 2026-10-27). Phần AddLiveTag báo cao hơn
# chỉ là «có thể được thêm», không đưa vào số hoàn dự kiến để khách không bị hụt.
SHOPEE_BASE_BPS = 250
_BROKEN_STATUS = {"stale", "skipped", "not_found", "error"}


class ProductDataError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class ProductQuote:
    item_id: int
    shop_id: int
    name: str
    price_vnd: int
    commission_vnd: int
    last_update: datetime
    data_source: str
    api_status: str
    product_url: str
    # Thông tin thêm cho thống kê (PLAN-064). Thiếu thì None, không chặn báo giá.
    category: str | None = None
    shop_name: str | None = None
    seller_commission_vnd: int | None = None
    shopee_commission_vnd: int | None = None
    commission_rate_bps: int | None = None
    is_xtra: bool | None = None
    is_capped: bool | None = None

    @property
    def sure_commission_vnd(self) -> int:
        """Hoa hồng dùng để báo hoàn: Shopee Comm tối đa SHOPEE_BASE_BPS, cộng XTRA. Thiếu phần tách thì giữ tổng."""
        if self.shopee_commission_vnd is None:
            return self.commission_vnd
        base = min(self.shopee_commission_vnd, self.price_vnd * SHOPEE_BASE_BPS // 10_000)
        return min(self.commission_vnd, base + (self.seller_commission_vnd or 0))


def _whole_vnd(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _parse_last_update(raw: object) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = raw.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue
        return parsed.replace(tzinfo=timezone.utc)
    return None


def _text(value: object, limit: int = 120) -> str | None:
    if not isinstance(value, str) or not value.strip() or value.strip() == "None":
        return None
    return value.strip()[:limit]


def _flag(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str) and value.strip() in {"True", "False"}:
        return value.strip() == "True"
    return None


def _rate_bps(value: object) -> int | None:
    """"12" hay "12.5" (phần trăm) thành bps. Sai định dạng thì None."""
    try:
        bps = round(float(str(value).strip()) * 100)
    except ValueError:
        return None
    return bps if 0 <= bps <= 10_000 else None


def quote_from_payload(payload: dict, now: datetime, max_age_hours: int) -> ProductQuote:
    if payload.get("status") != "success":
        raise ProductDataError("api_status")
    warning = payload.get("warning")
    if isinstance(warning, str) and warning.strip():
        raise ProductDataError("stale")
    info = payload.get("productInfo")
    if not isinstance(info, dict):
        raise ProductDataError("not_found")
    product_status = info.get("status")
    if isinstance(product_status, str) and product_status in _BROKEN_STATUS:
        raise ProductDataError("stale" if product_status == "stale" else product_status)
    if isinstance(product_status, str) and product_status not in {"success", ""}:
        raise ProductDataError("api_status")

    source = info.get("dataSource")
    if source not in _VALID_SOURCES:
        raise ProductDataError("stale")

    updated = _parse_last_update(info.get("lastUpdate"))
    if updated is None:
        raise ProductDataError("missing_last_update")
    if updated > now + timedelta(minutes=10):
        raise ProductDataError("missing_last_update")
    if now - updated > timedelta(hours=max_age_hours):
        raise ProductDataError("too_old")

    price = _whole_vnd(info.get("price"))
    if price is None or price <= 0:
        raise ProductDataError("missing_price")
    commission = _whole_vnd(info.get("commission"))
    if commission is None or commission < 0:
        raise ProductDataError("missing_commission")

    item_id = _whole_vnd(info.get("itemId"))
    shop_id = _whole_vnd(info.get("shopId"))
    name = info.get("productName")
    if item_id is None or item_id <= 0 or shop_id is None or shop_id <= 0:
        raise ProductDataError("not_found")
    if not isinstance(name, str) or not name.strip():
        raise ProductDataError("not_found")

    product_url = canonical_product_url(shop_id, item_id)
    reported = info.get("productLink") or info.get("originLink")
    if isinstance(reported, str) and is_canonical_product_url(reported.strip()):
        if reported.strip() != product_url:
            raise ProductDataError("bad_product_link")

    return ProductQuote(
        item_id=item_id,
        shop_id=shop_id,
        name=name.strip(),
        price_vnd=price,
        commission_vnd=commission,
        last_update=updated,
        data_source=source,
        api_status="success",
        product_url=product_url,
        category=_text(info.get("catName")),
        shop_name=_text(info.get("shopName")),
        seller_commission_vnd=_whole_vnd(info.get("sellerComFinal")),
        shopee_commission_vnd=_whole_vnd(info.get("shopeeComFinal")),
        commission_rate_bps=_rate_bps(info.get("totalRatePercent")),
        is_xtra=_flag(info.get("isXtra")),
        is_capped=_flag(info.get("isCapped")),
    )


RECENT_PRICE_HOURS = 24
OLD_PRICE_MAX_HOURS = 90 * 24


def product_ids(payload: object) -> tuple[int, int] | None:
    """(shop_id, item_id) AddLiveTag đã đọc ra từ link, kể cả khi giá trong đó không dùng được."""
    info = payload.get("productInfo") if isinstance(payload, dict) else None
    if not isinstance(info, dict):
        return None
    shop, item = _whole_vnd(info.get("shopId")), _whole_vnd(info.get("itemId"))
    return (shop, item) if shop and item and shop > 0 and item > 0 else None


def old_quote_from_payload(payload: object, now: datetime, max_hours: int = OLD_PRICE_MAX_HOURS) -> ProductQuote:
    """Giá cũ AddLiveTag còn giữ: trong 24 giờ thì dùng ngay cho nhanh, cũ hơn chỉ dùng khi mọi nguồn giá mới đều hỏng. Người gọi phải ghi ngày của giá (``last_update``)
    cho khách thấy. Thiếu giá, hoa hồng hay ngày thì vẫn ProductDataError, không tự suy ra số."""
    if not isinstance(payload, dict) or not isinstance(payload.get("productInfo"), dict):
        raise ProductDataError("not_found")
    info = {**payload["productInfo"], "dataSource": "db"}
    if info.get("status") == "stale":
        info["status"] = "success"
    return quote_from_payload({**payload, "warning": None, "productInfo": info}, now, max_hours)


class ProductDataClient:
    def __init__(self, api_key: str, url: str, timeout: float = 20, min_interval_sec: float = 0.35):
        self._api_key = api_key
        self._url = url
        self._timeout = timeout
        self._min_interval_sec = max(0.0, float(min_interval_sec))
        self._guard = threading.Lock()
        self._last_call_at = 0.0

    def _respect_rate_limit(self, deadline: float | None = None) -> None:
        if self._min_interval_sec <= 0:
            return
        acquired = self._guard.acquire() if deadline is None else self._guard.acquire(timeout=remaining(deadline))
        if not acquired:
            raise DeadlineHttpError("timeout")
        try:
            now = time.monotonic()
            wait = self._min_interval_sec - (now - self._last_call_at)
            if wait > 0:
                if deadline is not None and wait >= remaining(deadline):
                    raise DeadlineHttpError("timeout")
                time.sleep(wait)
            if deadline is not None:
                remaining(deadline)
            self._last_call_at = time.monotonic()
        finally:
            self._guard.release()

    def fetch(self, target: ShopeeTarget, *, deadline: float | None = None) -> dict:
        params: dict[str, str] = {}
        if target.item_id:
            params["item_id"] = str(target.item_id)
        elif target.short_url:
            params["url"] = target.short_url
        else:
            raise ProductDataError("invalid_link")
        try:
            call_end = None if deadline is None else min(deadline, time.monotonic() + self._timeout)
            self._respect_rate_limit(call_end)
            if call_end is not None:
                status, raw = request_bytes(
                    "GET", self._url + ("&" if "?" in self._url else "?") + urlencode(params),
                    deadline=call_end, headers={"X-API-Key": self._api_key, "Accept": "application/json"},
                )
                if status != 200:
                    raise ProductDataError("http_error")
                try:
                    payload = json.loads(raw)
                except (ValueError, UnicodeError, RecursionError):
                    raise ProductDataError("invalid_json") from None
                if not isinstance(payload, dict):
                    raise ProductDataError("invalid_json")
                return payload
            response = requests.get(
                self._url,
                params=params,
                headers={"X-API-Key": self._api_key},
                timeout=self._timeout,
            )
        except DeadlineHttpError as exc:
            raise ProductDataError(exc.code) from None
        except requests.Timeout as exc:
            raise ProductDataError("timeout") from exc
        except requests.RequestException as exc:
            raise ProductDataError("transport") from exc
        if response.status_code != 200:
            raise ProductDataError("http_error")
        try:
            payload = response.json()
        except ValueError as exc:
            raise ProductDataError("invalid_json") from exc
        if not isinstance(payload, dict):
            raise ProductDataError("invalid_json")
        return payload

"""Chính sách hoàn tiền cho web chondogiadung.id.vn (PLAN-205 §11).

Web (store-api, tiến trình khác) chỉ đọc kho Cashbot, không dựng được admin panel để chọn chính sách. Vòng poll ghi
chính sách đang áp cho khách mới (mức hạng thấp nhất, nên số trên web không cao hơn số bot báo) vào `bot_state`; web
đọc rồi tính bằng đúng `pricing.cashback_for`. Chỉ ghi khi chính sách đổi hoặc bản cũ quá REWRITE_SEC giây.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from cashback_bot.pricing import PolicyResolution

KEY = "web_cashback_policy"
REWRITE = timedelta(hours=1)
FIELDS = ("pricing_version", "share_bps", "fee_bps", "tax_reserve_bps", "other_reserve_vnd", "rounding_unit")


def to_json(policy: PolicyResolution) -> dict:
    return {field: getattr(policy, field) for field in FIELDS}


def from_json(raw: str | None) -> PolicyResolution | None:
    """Chính sách web đọc lại; thiếu hay hỏng thì None (web không hiện số hoàn)."""
    try:
        data = json.loads(raw or "")
        return PolicyResolution(**{field: data["policy"][field] for field in FIELDS})
    except (ValueError, KeyError, TypeError, AttributeError):  # CalculationError cũng là ValueError
        return None


def publish(repo, service, now: datetime | None = None) -> bool:
    """Ghi chính sách hiện tại nếu đổi hoặc đã cũ. Trả True khi có ghi."""
    moment = now or datetime.now(timezone.utc)
    policy = to_json(service._resolve_for(None, moment))
    try:
        old = json.loads(repo.get_state(KEY) or "{}")
        fresh = moment - datetime.fromisoformat(old["at"]) < REWRITE
    except (ValueError, KeyError, TypeError):
        old, fresh = {}, False
    if old.get("policy") == policy and fresh:
        return False
    repo.set_state(KEY, json.dumps({"policy": policy, "at": moment.isoformat()}, sort_keys=True))
    return True

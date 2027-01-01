"""Hạn mức SePay: đếm giao dịch tiền vào trong kỳ, đủ số thì shop xác nhận tay (chủ bot, 31/12/2026).

Bot ngừng tự cộng KHÔNG làm SePay ngừng tính phí: phải tắt «Cho phép vượt gói» ở my.sepay.vn (trang Số dư). Tắt rồi thì
quá hạn mức SePay không gửi gì sang nữa, nên phía bot phải tự biết để báo khách và admin đúng cách.

Đang cộng phí SePay vào giá món (PLAN-289, state `markup_fee`) thì khách đã trả phí: không còn hạn mức, bot tự cộng mọi lượt.
"""

from __future__ import annotations

from datetime import datetime, timezone

from store import pricing
from store.config import Settings
from store.db import ICT, StoreRepository


def cycle_start(now: datetime, reset_day: int) -> datetime:
    """Đầu kỳ đang chạy, 0 giờ VN ngày ``reset_day``."""
    local = now.astimezone(ICT)
    start = local.replace(day=reset_day, hour=0, minute=0, second=0, microsecond=0)
    if start > local:
        start = start.replace(year=start.year - 1, month=12) if start.month == 1 else start.replace(month=start.month - 1)
    return start


def next_cycle(now: datetime, reset_day: int) -> datetime:
    start = cycle_start(now, reset_day)
    return start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1)


def used(settings: Settings, repo: StoreRepository, now: datetime | None = None) -> int:
    return repo.sepay_count_since(cycle_start(now or datetime.now(timezone.utc), settings.sepay_reset_day))


def limit(settings: Settings, repo: StoreRepository) -> int | None:
    """Hạn mức đang áp dụng. None: phí đã nằm trong giá món nên không giới hạn."""
    return None if pricing.fee_of(repo.get_state(pricing.FEE_KEY)) else settings.sepay_monthly_limit


def auto(settings: Settings, repo: StoreRepository, now: datetime | None = None) -> bool:
    """SePay có đang tự cộng tiền không: có khoá và kỳ này chưa hết hạn mức."""
    if settings.sepay_webhook_key is None:
        return False
    most = limit(settings, repo)
    return most is None or used(settings, repo, now) < most

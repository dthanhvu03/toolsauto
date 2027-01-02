"""Ô giờ tiếp theo của một kênh. Không gọi nơi đăng.

Giờ của kênh: admin đặt ở trang Key Buffer (`channel_prefs`, tra theo id kênh) thì dùng giờ đó; chưa đặt thì giờ mặc định.
Mỗi khung giờ một bài, giờ Việt Nam. Đủ bài trong ngày thì sang ngày sau.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from toolsauto.features.buffer import channel_prefs
from toolsauto.features.buffer.when import ICT, accept_ts, now_ict

LOOKAHEAD_DAYS = 14
DAILY_LIMIT = 3

# YouTube Shorts, khán giả Việt: nghỉ trưa và tối sau bữa cơm (anh 06/12 — «giờ vàng YouTube»).
# Chỉ 2 ô: Buffer chỉ cho hẹn trước 2 bài YouTube mỗi ngày; ô thứ 3 (17:30) bị từ chối và từng làm
# tự xếp lịch thử lại 747 lần tối 11/12 (chủ bot duyệt bỏ 17:30, 13/12).
# Áp cho mọi kênh có tên «YouTube: …» (channel_sync đặt tiền tố này).
YOUTUBE_HOURS: tuple[tuple[int, int], ...] = ((11, 30), (20, 30))
DEFAULT_HOURS: tuple[tuple[int, int], ...] = ((9, 0), (14, 0), (19, 0))


def default_hours(name: str) -> list[tuple[int, int]]:
    """Giờ mặc định (chưa xét cài đặt riêng của admin)."""
    return list(YOUTUBE_HOURS if "youtube:" in (name or "").casefold() else DEFAULT_HOURS)


def channel_hours(name: str, channel_id: str | None = None) -> list[tuple[int, int]]:
    """Giờ trong ngày. Có id kênh và admin đã đặt giờ riêng thì dùng giờ đó; không thì giờ mặc định."""
    if channel_id:
        custom = channel_prefs.hours_for(channel_id)
        if custom:
            return custom
    return default_hours(name)


def daily_limit(name: str, channel_id: str | None = None) -> int:
    """Số bài tối đa mỗi ngày của kênh (bằng đúng số ô giờ định sẵn)."""
    return len(channel_hours(name, channel_id))


def slots_label(name: str, channel_id: str | None = None) -> str:
    return channel_prefs.format_hours(channel_hours(name, channel_id))


def _on_day(ts: int, day: date) -> bool:
    return datetime.fromtimestamp(int(ts), ICT).date() == day


def next_free_slot(
    name: str,
    taken: list[int] | set[int],
    now: datetime | None = None,
    skip_days: set[date] | None = None,
    channel_id: str | None = None,
) -> tuple[int | None, str | None]:
    """Ô kế còn trống, chưa đủ số bài trong ngày. Giờ đã qua thì bỏ."""
    hours = channel_hours(name, channel_id)
    limit = len(hours)
    stamps = [int(ts) for ts in taken if ts]
    occupied = set(stamps)
    blocked = skip_days or set()
    moment = now_ict(now)
    for offset in range(LOOKAHEAD_DAYS):
        day = (moment + timedelta(days=offset)).date()
        if day in blocked:
            continue
        if sum(1 for ts in stamps if _on_day(ts, day)) >= limit:
            continue
        for hour, minute in hours:
            try:
                target = datetime(day.year, day.month, day.day, hour, minute, tzinfo=ICT)
            except ValueError:
                continue
            ts, _err = accept_ts(int(target.timestamp()), moment)
            if ts is None or ts in occupied:
                continue
            return ts, None
    return None, "Hết ô trống trong 14 ngày."

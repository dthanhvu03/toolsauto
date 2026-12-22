"""Cờ dừng dùng chung cho tiến trình chạy lâu (PLAN-261).

Hàm bắt SIGTERM chỉ bật cờ. Vòng lặp tự xem cờ ở chỗ an toàn (giữa hai video, giữa hai bước) rồi thoát,
thay vì ``sys.exit`` ngay trong hàm bắt tín hiệu — cách cũ cắt ngang lúc đang cắt video hoặc đang gọi Buffer.
"""
from __future__ import annotations

import threading

_stop = threading.Event()


def request() -> None:
    _stop.set()


def requested() -> bool:
    return _stop.is_set()


def wait(seconds: float) -> bool:
    """Ngủ tối đa ``seconds``; có lệnh dừng thì dậy ngay. Trả True khi đã có lệnh dừng."""
    return _stop.wait(max(0.0, float(seconds)))


def reset() -> None:
    """Chỉ cho test."""
    _stop.clear()

"""Mùa Tết trên trang chủ (chủ bot 10/12/2026: «làm 1 và 2»): dải đếm ngược tới Tết và lịch săn sale tới Tết.

- Ngày mùng 1 Tết tra bảng `cashback_bot.sale_calendar.TET` (chung với danh mục deal «Sắm Tết»). Hết bảng thì không hiện gì.
- Hiện từ SHOW_DAYS ngày trước Tết đến hết ngày 30 Tết; mùng 1 thì ẩn.
- «Nên đặt trước» = Tết trừ SHIP_DAYS ngày: sát Tết các đơn vị giao hàng nghỉ dần, đơn đặt muộn dễ về sau Tết.
- Các dịp sale lấy từ `cashback_bot.sale_calendar` (cùng lịch Cashbot dùng để nhắc khách), web không tự đặt lịch riêng.
Hàm thuần, không đọc DB, không gọi mạng.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from cashback_bot import sale_calendar

TET = sale_calendar.TET
SHOW_DAYS = sale_calendar.TET_SEASON_DAYS
SHIP_DAYS = 12
STEMS = ("Giáp", "Ất", "Bính", "Đinh", "Mậu", "Kỷ", "Canh", "Tân", "Nhâm", "Quý")
BRANCHES = ("Tý", "Sửu", "Dần", "Mão", "Thìn", "Tỵ", "Ngọ", "Mùi", "Thân", "Dậu", "Tuất", "Hợi")
KIND_NOTES = {"mid": "Sale giữa tháng", "payday": "Sale lương về", "double": "Ngày đôi", "blackfriday": "Black Friday"}


def year_name(year: int) -> str:
    """2027 → «Đinh Mùi»."""
    return f"{STEMS[(year - 4) % 10]} {BRANCHES[(year - 4) % 12]}"


@dataclass(frozen=True)
class SaleDay:
    day: date
    label: str  # 12.12 · 25/12
    note: str  # Sinh nhật Shopee · Ngày đôi …
    tier: str  # peak · super · double · mini (sale_calendar)
    late: bool  # sau hạn nên đặt: hàng có thể về sau Tết


@dataclass(frozen=True)
class TetPlan:
    tet: date
    today: date
    order_by: date
    sales: tuple[SaleDay, ...]

    @property
    def days_left(self) -> int:
        return (self.tet - self.today).days

    @property
    def name(self) -> str:
        return year_name(self.tet.year)

    @property
    def ship_late(self) -> bool:
        return self.today > self.order_by


def _note(event: sale_calendar.SaleEvent) -> str:
    if event.tier == "peak":
        return "Sinh nhật Shopee" if (event.day.month, event.day.day) == (12, 12) else "Sale lớn nhất năm"
    if (event.day.month, event.day.day) == (12, 25):
        return "Giáng sinh"
    return KIND_NOTES.get(event.kind, "Sale")


def plan(today: date) -> TetPlan | None:
    """Lịch tới Tết gần nhất; ngoài mùa (xa hơn SHOW_DAYS ngày, đã tới Tết, hết bảng) thì None."""
    tet = sale_calendar.next_tet(today)
    if not sale_calendar.tet_season(today):
        return None
    order_by = tet - timedelta(days=SHIP_DAYS)
    sales = tuple(SaleDay(e.day, e.label, _note(e), e.tier, e.day > order_by)
                  for e in sale_calendar.events(today, tet - timedelta(days=1)))
    return TetPlan(tet, today, order_by, sales)

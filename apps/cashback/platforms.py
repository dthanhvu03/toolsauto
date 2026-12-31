"""Sàn của một đơn / một kỳ thanh toán (PLAN-280): nơi duy nhất biết đơn nào của Shopee, đơn nào của TikTok Shop.

Đơn hai sàn nằm chung bảng `shopee_conversions` (cột `platform`), sổ hoàn `cashback_entries` không có cột sàn nên nhận
theo mã đơn: TikTok bắt đầu bằng «tt:» (kể cả dòng «:clawback:», «:ref»). Kỳ thanh toán nhận theo mã «tiktok-…».
Chữ trên màn viết sẵn cho Shopee; `Platform.named` đổi sang tên sàn của đơn / kỳ đang xem.
"""

from __future__ import annotations

from dataclasses import dataclass

CONVERSION_PREFIX = "tt:"
REF_PREFIX = "tiktok-"


@dataclass(frozen=True)
class Platform:
    code: str
    name: str  # tên ngắn trong câu
    title: str  # tên trên tiêu đề màn
    icon: str
    source: str  # nguồn dữ liệu đơn

    def named(self, text: str) -> str:
        return text.replace("Shopee", self.name)

    def entries(self, column: str = "conversion_id") -> str:
        """Điều kiện SQL lấy dòng sổ / đơn của sàn này theo cột mã đơn."""
        sign = "=" if self is TIKTOK else "!="
        return f"substr({column}, 1, {len(CONVERSION_PREFIX)}) {sign} '{CONVERSION_PREFIX}'"

    def batches(self, column: str = "shopee_payment_ref") -> str:
        """Điều kiện SQL lấy kỳ thanh toán của sàn này (kỳ chưa có mã là kỳ Shopee nhập tay)."""
        sign = "LIKE" if self is TIKTOK else "NOT LIKE"
        return f"COALESCE({column}, '') {sign} '{REF_PREFIX}%'"


SHOPEE = Platform("shopee", "Shopee", "Shopee", "🛒", "báo cáo Shopee")
TIKTOK = Platform("tiktok", "TikTok", "TikTok Shop", "🎵", "RioHub (TikTok Shop)")
ALL = (SHOPEE, TIKTOK)


def get(code: str | None) -> Platform | None:
    """Sàn theo mã; mã rỗng hoặc lạ = None (mọi sàn)."""
    return next((p for p in ALL if p.code == code), None)


def of_conversion(conversion_id: str | None) -> Platform:
    return TIKTOK if str(conversion_id or "").startswith(CONVERSION_PREFIX) else SHOPEE


def of_ref(payment_ref: str | None) -> Platform:
    return TIKTOK if (payment_ref or "").startswith(REF_PREFIX) else SHOPEE

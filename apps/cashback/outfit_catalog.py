"""Nhãn và kiểm tra dùng chung cho «Tết này mặc gì?» (PLAN-212): Cashbot ghi kho, web (store-api) đọc kho.

Tách khỏi `apps/cashback/outfits.py` để web không phải nạp phần AI / gọi mạng của Cashbot.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

STORE_KEY = "tet_outfits"
_SIZE = re.compile(r"^/(\d+x\d*|originals)/")

GENDERS = {"nu": "Nữ", "nam": "Nam"}

KINDS = {"ao_dai": "Áo dài", "ao": "Áo", "ao_khoac": "Áo khoác", "dam": "Đầm", "vay": "Chân váy", "quan": "Quần",
         "giay": "Giày dép", "tui": "Túi", "phu_kien": "Phụ kiện"}
STYLES = {"truyen_thong": "Truyền thống", "thanh_lich": "Thanh lịch", "tre_trung": "Trẻ trung", "ca_tinh": "Cá tính"}
OCCASIONS = {"chuc_tet": "Chúc Tết họ hàng", "di_chua": "Đi lễ chùa", "tiec": "Tiệc tất niên",
             "choi_xuan": "Đi chơi xuân", "chup_anh": "Chụp ảnh Tết"}
BODIES = {"gay": "Người gầy", "can_doi": "Dáng cân đối", "day_dan": "Người đầy đặn"}
COLORS = ("đỏ", "hồng", "cam", "tím", "vàng", "nâu", "be", "kem", "trắng", "xám", "bạc", "đen", "xanh dương", "xanh navy",
          "xanh lá", "xanh rêu")


def pin_image(raw: str) -> str:
    """Ảnh pin cỡ 564px (đủ nét cho thẻ và cho AI); chỉ nhận https://i.pinimg.com."""
    parts = urlsplit(raw)
    if parts.scheme != "https" or parts.hostname != "i.pinimg.com" or '"' in raw:
        return ""
    return f"https://i.pinimg.com{_SIZE.sub('/564x/', parts.path)}"

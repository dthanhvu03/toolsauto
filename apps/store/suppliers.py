"""Các nguồn hàng của AI Store (PLAN-230).

FatCat là nguồn gốc, chạy như cũ qua `Fulfiller.client`. Nguồn thêm sau khai ở `extra_suppliers`: mỗi nguồn có
client riêng, ví riêng, công tắc riêng (state `supplier_on:<mã>`, mặc định TẮT: không gọi mạng, không hiện món).

Món của nguồn khác FatCat được cấp `upstream_id` nội bộ từ EXTRA_ID_BASE trở lên. Mã thật bên nguồn nằm ở
`products.upstream_ref`.
"""

from __future__ import annotations

from dataclasses import dataclass

from store.mita import MitaClient
from store.tp import TPClient
from store.tuno import TunoClient

FATCAT = "fatcat"
TUNO = "tuno"
TP = "tp"  # bot.zero4h.com (PLAN-257)
MITA = "mita"  # canboso.com
LABELS = {FATCAT: "FatCat", TUNO: "TunoShop", TP: "TP", MITA: "MITA"}
ICONS = {FATCAT: "🐱", TUNO: "🐟", TP: "⚡", MITA: "🍀"}
# Nguồn có mã chống mua trùng: gửi lệnh mua kèm request_id cố định theo đơn.
IDEMPOTENT = {TP, MITA}
# Nguồn có mô tả đáng đọc lại mỗi lượt đồng bộ (món admin đã tự sửa thì giữ nguyên).
FRESH_DESCRIPTION = {TP, MITA}
EXTRA_ID_BASE = 1_000_000_000
# Đích «mức chung của nguồn» trong nút tăng giá (a:mkh:<đích>…). Số dương là id sản phẩm.
MARKUP_TARGETS = {FATCAT: 0, TUNO: -1, TP: -2, MITA: -3}


def label(code: str) -> str:
    return LABELS.get(code, code)


def icon(code: str) -> str:
    return ICONS.get(code, "🏭")


def markup_key(code: str) -> str:
    """Khoá state của mức tăng chung từng nguồn (FatCat giữ khoá cũ)."""
    return "markup" if code == FATCAT else f"markup_all:{code}"


def on_key(code: str) -> str:
    return f"supplier_on:{code}"


def funds_key(code: str) -> str:
    """Khoá state giữ số dư ví nguồn. FatCat giữ khoá cũ để không phải chuyển dữ liệu."""
    return "upstream_balance" if code == FATCAT else f"upstream_balance:{code}"


def funds_base_key(code: str) -> str:
    return "funds_base" if code == FATCAT else f"funds_base:{code}"


@dataclass(frozen=True)
class Supplier:
    """Nguồn không có mã chống mua trùng: mỗi đơn chỉ được gửi lệnh mua một lần."""
    code: str
    client: object

    @property
    def label(self) -> str:
        return label(self.code)


def extra_suppliers(settings) -> tuple[Supplier, ...]:
    """Nguồn thêm có khoá trong .env. Có khoá vẫn chưa bán gì cho tới khi admin bật trong bot."""
    found = []
    if settings.tuno_api_key:
        found.append(Supplier(TUNO, TunoClient(settings.tuno_api_url, settings.tuno_api_key)))
    if settings.tp_api_key:
        found.append(Supplier(TP, TPClient(settings.tp_api_url, settings.tp_api_key)))
    if settings.mita_api_key:
        found.append(Supplier(MITA, MitaClient(settings.mita_api_url, settings.mita_api_key)))
    return tuple(found)

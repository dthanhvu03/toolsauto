"""Mức mã giảm theo kênh: một nguồn cho web và hai bot (PLAN-223).

Mặc định nằm ở DEFAULTS; muốn đổi thì ghi `storage/db/config/offers.json`, ví dụ
`{"fb": {"percent": 24, "cap_vnd": 200000}, "ig": {"percent": 22}}`, rồi restart store-api, cashback-bot, cashback-zalo.
Đọc một lần lúc khởi động để web và bot không lệch nhau giữa chừng. Facebook và Instagram là hai chương trình khác nhau,
nên hai mức khác nhau là đúng. `cap_vnd` None: chưa có số đã kiểm chứng, không nơi nào được hiện mức trần.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, replace
from pathlib import Path

logger = logging.getLogger("cashback_bot")

CONFIG_PATH = Path(__file__).resolve().parents[1] / "storage/db/config/offers.json"


@dataclass(frozen=True)
class Offer:
    channel: str
    label: str
    percent: int
    cap_vnd: int | None = None

    @property
    def short(self) -> str:
        return f"{self.label} {self.percent}%"

    @property
    def cap_text(self) -> str:
        return f"tối đa {self.cap_vnd:,}đ".replace(",", ".") if self.cap_vnd else ""


DEFAULTS = {"fb": Offer("fb", "Facebook", 24), "ig": Offer("ig", "Instagram", 22)}


def load(path: Path = CONFIG_PATH) -> dict[str, Offer]:
    """Mức đang dùng. Tệp thiếu, hỏng hoặc có số vô lý thì giữ mặc định của kênh đó."""
    found = dict(DEFAULTS)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return found
    except (OSError, ValueError) as exc:
        logger.warning("[Offers] không đọc được %s: %s", path.name, type(exc).__name__)
        return found
    for channel, base in DEFAULTS.items():
        row = data.get(channel) if isinstance(data, dict) else None
        if not isinstance(row, dict):
            continue
        percent, cap = row.get("percent", base.percent), row.get("cap_vnd", base.cap_vnd)
        if type(percent) is int and 1 <= percent <= 90 and (cap is None or type(cap) is int and cap > 0):
            found[channel] = replace(base, percent=percent, cap_vnd=cap)
        else:
            logger.warning("[Offers] mức %s không hợp lệ, giữ mặc định", channel)
    return found


CURRENT = load()
FB, IG = CURRENT["fb"], CURRENT["ig"]
BOTH = f"{FB.short} / {IG.short}"

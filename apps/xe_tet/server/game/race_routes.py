"""Tên tỉnh theo % quãng đường cho 3 xe chế độ đua (PLAN-204 §3.1): đọc `routes.json` (OSRM, không gọi mạng).

Cả 3 xe xuất bến Miền Đông (TP.HCM): Bắc về Hà Nội theo QL1 ven biển, Trung về Huế qua Tây Nguyên, Nam về Cà Mau.
Màn hình chỉ hiện %, không hiện km — ba quãng dài khác nhau mà đua công bằng theo %.
"""

import json
from functools import lru_cache

from .network import DATA, steady
from .provinces import BY_KEY

DEPARTURE = "hcm_miendong"
ROUTE_DEST = {"bac": "hanoi", "trung": "hue", "nam": "camau"}


@lru_cache(maxsize=1)
def _routes() -> dict[str, tuple[float, tuple[tuple[int, str], ...]]]:
    data = json.loads(DATA.read_text(encoding="utf-8"))["departures"][DEPARTURE]["routes"]
    out = {}
    for team, dest in ROUTE_DEST.items():
        r = data[dest]
        out[team] = (float(r["km"]), steady(tuple((km, p) for km, p in r["places"])))
    return out


def total_km(team: str) -> float:
    return _routes()[team][0]


def place_at(team: str, pct: float) -> tuple[str, str | None]:
    """(tỉnh xe đang qua, tỉnh kế tiếp) ở `pct` % quãng đường; về tới nơi thì tỉnh kế là None."""
    km_total, places = _routes()[team]
    km = max(0.0, min(100.0, pct)) / 100.0 * km_total
    idx = max((i for i, (start, _) in enumerate(places) if km >= start), default=0)
    here = places[idx][1]
    nxt = places[idx + 1][1] if idx + 1 < len(places) else None
    if pct >= 100:
        here, nxt = ROUTE_DEST[team], None
    return BY_KEY[here].name, (BY_KEY[nxt].name if nxt else None)

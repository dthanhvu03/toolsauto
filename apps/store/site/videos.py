"""Món trong video: đọc `site_videos.json` do ToolsAuto ghi, dựng JSON cho /danh-muc/video/<số>, đếm người vào.

Lượt đếm nằm trong bảng `state` của AI Store: khoá `vid:<số>:<xem|mua>:<YYYYMMDD giờ VN>`. Không lưu gì về người xem.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from cashback.pricing import PolicyResolution
from store.site.cashback import cash_vnd
from store.site.deals import ICT

logger = logging.getLogger("store")

PATH = Path(__file__).resolve().parents[3] / "storage/db/config/site_videos.json"
KINDS = ("xem", "mua")


class VideoSource:
    """Danh sách video, chỉ đọc lại khi file đổi. File hỏng hay đang thiếu thì giữ bản cũ."""

    def __init__(self, path: Path | None = PATH):
        self._path, self._stamp, self._videos = path, 0.0, {}

    def get(self, video_id: int) -> dict | None:
        if self._path is not None:
            try:
                stamp = self._path.stat().st_mtime
                if stamp != self._stamp:
                    self._videos = json.loads(self._path.read_text(encoding="utf-8"))["videos"]
                    self._stamp = stamp
            except (OSError, ValueError, KeyError) as exc:
                logger.warning("[Site] không đọc được danh sách video: %s", type(exc).__name__)
        return self._videos.get(str(video_id))


def _offer(raw: dict | None, policy: PolicyResolution | None) -> dict | None:
    if not raw:
        return None
    price, rate = int(raw.get("price") or 0), int(raw.get("rate_bps") or 0)
    return {**{k: raw.get(k) or "" for k in ("name", "image", "link", "page", "product_id", "shop")},
            "price": price, "cashback": cash_vnd(price * rate // 10_000, policy)}


def video_json(raw: dict, policy: PolicyResolution | None) -> dict:
    at = raw.get("at")
    return {"id": raw["id"], "checked": datetime.fromtimestamp(at, ICT).isoformat() if at else None,
            "source": raw.get("source") or "", "page": raw.get("page") or "", "way": raw.get("way") or "",
            "shopee": _offer(raw.get("shopee"), policy), "tiktok": _offer(raw.get("tiktok"), policy)}


def count_key(video_id: int, kind: str, now: datetime | None = None) -> str:
    return f"vid:{int(video_id)}:{kind}:{(now or datetime.now(ICT)).astimezone(ICT):%Y%m%d}"

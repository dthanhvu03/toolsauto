"""Đọc món bán kèm từ giỏ hàng gắn trên video TikTok gốc.

Trang video công khai nhúng sẵn JSON; món nằm ở `itemStruct.anchors[]`, trong `extra` (JSON lồng trong chuỗi).
Đây là đúng món người bán gắn vào video, không phải đoán từ hình.
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

from toolsauto.core.yt_dlp_path import impersonate_args, yt_dlp_cmd

PAGE_TIMEOUT_SEC = 90
PRODUCT_ANCHOR = 33
_STATE_RE = re.compile(r'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', re.S)


class BasketError(Exception):
    """Không đọc được trang video (khác với «video không có giỏ hàng»)."""


def image_url(key: str) -> str:
    """Khoá ảnh sản phẩm TikTok → link ảnh công khai 800px."""
    if key.startswith("https://"):
        return key
    return f"https://p16-oec-sg.ibyteimg.com/{key}~tplv-aphluv4xwc-resize-jpeg:800:800.jpeg?from=1"


def parse_basket(html: str) -> list[dict]:
    """Món trong giỏ, theo thứ tự trên video. Video không bán gì ⇒ `[]`; trang lạ ⇒ BasketError."""
    found = _STATE_RE.search(html)
    if not found:
        raise BasketError("trang TikTok không có dữ liệu video")
    try:
        detail = json.loads(found.group(1))["__DEFAULT_SCOPE__"]["webapp.video-detail"]
        item = detail["itemInfo"]["itemStruct"]
    except (ValueError, KeyError, TypeError) as exc:
        raise BasketError("video đã xoá, riêng tư hoặc TikTok đổi cách trình bày") from exc
    products: dict[str, dict] = {}
    for anchor in item.get("anchors") or []:
        for part in _load(anchor.get("extra"), list):
            if not isinstance(part, dict) or part.get("type") != PRODUCT_ANCHOR:
                continue
            raw = _load(part.get("extra"), dict)
            pid = str(raw.get("product_id") or "")
            if not pid.isdigit():
                continue
            images = [image_url(str(k)) for k in raw.get("img") or [] if k]
            if not images and raw.get("cover"):
                images = [image_url(str(raw["cover"]))]
            products.setdefault(pid, {"product_id": pid, "title": str(raw.get("title") or "").strip(), "images": images})
    return list(products.values())


def _load(raw: object, kind: type):
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return kind()
    return raw if isinstance(raw, kind) else kind()


def fetch_basket(url: str) -> list[dict]:
    """Tải trang video (không tải video) rồi đọc giỏ hàng."""
    with tempfile.TemporaryDirectory(prefix="basket-") as tmp:
        cmd = yt_dlp_cmd(*impersonate_args(), "--skip-download", "--write-pages", "--no-warnings", "-q",
                         url.split("#")[0])
        try:
            done = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=PAGE_TIMEOUT_SEC)
        except subprocess.TimeoutExpired as exc:
            raise BasketError("TikTok trả lời quá chậm") from exc
        for page in Path(tmp).glob("*.dump"):
            html = page.read_text(encoding="utf-8", errors="ignore")
            if "__UNIVERSAL_DATA_FOR_REHYDRATION__" in html:
                return parse_basket(html)
    raise BasketError((done.stderr.strip().splitlines() or ["không tải được trang video"])[-1][:200])

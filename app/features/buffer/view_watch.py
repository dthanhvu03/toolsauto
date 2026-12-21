"""Báo Telegram khi một video TikTok của mình bắt đầu lên view (PLAN-256).

Đọc số view công khai trên trang kênh bằng yt-dlp: không cần đăng nhập, không tốn lượt Buffer. TikTok không công bố video có
lên đề xuất hay không, nên dấu hiệu dùng ở đây là view vượt hẳn mức thường ngày của chính kênh đó.
"""
from __future__ import annotations

import html
import json
import logging
import os
import statistics
import subprocess
import time
from pathlib import Path

from app.config import RUNTIME_CONFIG_DIR
from app.core import settings as runtime_settings
from app.core.notifier.service import NotifierService
from app.core.yt_dlp_path import impersonate_args, yt_dlp_cmd

logger = logging.getLogger(__name__)

PATH: Path = RUNTIME_CONFIG_DIR / "view_watch.json"
CHECK_SEC = 30 * 60
FETCH_LAST = 30
FETCH_TIMEOUT_SEC = 60
FIRST_MIN = 500  # kênh nhỏ: dưới mức này chưa gọi là lên
FIRST_RATIO = 2  # gấp mấy lần mức thường ngày thì báo lần đầu
STEPS = (1_000, 2_000, 5_000, 10_000, 20_000, 50_000, 100_000, 200_000, 500_000, 1_000_000, 2_000_000, 5_000_000, 10_000_000)
SETTLED_SEC = 2 * 86400  # video cũ hơn mức này mới dùng để tính mức thường ngày
OLD_SEC = 7 * 86400  # video cũ lần đầu nhìn thấy (vì video khác bị xoá) thì chỉ ghi mốc, không báo
KEEP = 200


def tiktok_handles() -> list[str]:
    """Kênh TikTok đang gắn trong Buffer; tên có dạng «TikTok: trnvp89»."""
    rows = runtime_settings.get_json("BUFFER_CHANNELS") or []
    names = [str(r.get("name") or "").split(":")[-1].strip().lstrip("@") for r in rows
             if isinstance(r, dict) and str(r.get("service") or "").lower() == "tiktok"]
    return [name for name in dict.fromkeys(names) if name and " " not in name]


def fetch(handle: str) -> list[dict]:
    """Các video mới nhất: id, view, tim, ngày đăng, lời. Lỗi thì trả rỗng."""
    cmd = yt_dlp_cmd("--flat-playlist", "--dump-json", "--playlist-end", str(FETCH_LAST), "--no-warnings",
                     *impersonate_args(), f"https://www.tiktok.com/@{handle}")
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=FETCH_TIMEOUT_SEC)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("[View] không đọc được @%s: %s", handle, type(exc).__name__)
        return []
    rows = []
    for line in done.stdout.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict) and item.get("id") and isinstance(item.get("view_count"), int):
            rows.append({"id": str(item["id"]), "views": item["view_count"], "likes": int(item.get("like_count") or 0),
                         "ts": int(item.get("timestamp") or 0), "title": str(item.get("title") or "").strip()})
    if not rows:
        logger.warning("[View] @%s không trả số view: %s", handle, (done.stderr or "").strip()[-160:])
    return rows


def usual(rows: list[dict], now: float) -> int:
    """View thường ngày: số ở giữa của các video đã đăng hơn 2 ngày."""
    views = [r["views"] for r in rows if r["ts"] and now - r["ts"] > SETTLED_SEC]
    return int(statistics.median(views)) if len(views) >= 5 else 0


def level(views: int, normal: int) -> int:
    """Mốc cao nhất đã qua (0 = chưa lên). Mốc đầu theo kênh, sau đó theo các mốc chung."""
    first = max(FIRST_MIN, normal * FIRST_RATIO)
    return max([step for step in (first, *(s for s in STEPS if s > first)) if views >= step], default=0)


def _num(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def _message(handle: str, row: dict, normal: int, gained: int, minutes: int) -> str:
    lines = [f"🔥 <b>TikTok {html.escape(handle)}</b>: video đang lên, {_num(row['views'])} view"]
    if normal:
        lines.append(f"Gấp {row['views'] / normal:.1f} lần mức thường ngày ({_num(normal)} view)".replace(".", ",", 1))
    if gained > 0 and minutes > 0:
        lines.append(f"Thêm {_num(gained)} view trong {minutes} phút · {_num(row['likes'])} tim")
    if row["title"]:
        lines.append(html.escape(row["title"][:90]))
    lines.append(f"https://www.tiktok.com/@{handle}/video/{row['id']}")
    return "\n".join(lines)


def _read() -> dict:
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_name(f"{PATH.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, PATH)


def check(*, now: float | None = None) -> int:
    """Maintenance gọi mỗi vòng; tự giãn 30 phút. Lần đầu thấy kênh chỉ ghi mốc. Trả số tin đã báo."""
    moment = time.time() if now is None else float(now)
    data = _read()
    if moment - float(data.get("checked_at") or 0) < CHECK_SEC:
        return 0
    data["checked_at"] = moment
    channels = data.setdefault("channels", {})
    messages = []
    for handle in tiktok_handles():
        rows = fetch(handle)
        if not rows:
            continue
        old = channels.get(handle)
        videos = dict((old or {}).get("videos") or {})
        minutes = round((moment - float((old or {}).get("at") or moment)) / 60)
        normal = usual(rows, moment)
        for row in rows:
            before = videos.pop(row["id"], None)
            reached = level(row["views"], normal)
            told = int((before or {}).get("told") or 0)
            quiet = old is None or (before is None and row["ts"] and moment - row["ts"] > OLD_SEC)
            if reached > told and not quiet:
                messages.append(_message(handle, row, normal, row["views"] - int((before or {}).get("views") or 0), minutes))
            videos[row["id"]] = {"views": row["views"], "told": max(told, reached)}
        channels[handle] = {"at": moment, "usual": normal, "videos": dict(list(videos.items())[-KEEP:])}
    _save(data)  # ghi mốc trước khi gửi: gửi hỏng thì mất một tin, không gửi lặp mỗi vòng
    for message in messages:
        NotifierService._broadcast(message)
    if messages:
        logger.info("[View] đã báo %d video đang lên", len(messages))
    return len(messages)

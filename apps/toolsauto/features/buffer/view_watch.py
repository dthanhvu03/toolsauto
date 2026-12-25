"""Báo Telegram khi một video của mình bắt đầu lên view (PLAN-256): TikTok, Facebook, YouTube.

Chỉ đọc số view công khai trên trang kênh, không tốn lượt Buffer (trừ một lượt duy nhất hỏi địa chỉ trang). Nền tảng không
cho biết video có lên đề xuất hay không, nên dấu hiệu là view vượt hẳn mức thường ngày của chính kênh đó.
Mỗi tối thêm một tin tổng kết: từng trang thêm bao nhiêu view từ tin tối trước, video nào tăng mạnh nhất.
"""
from __future__ import annotations

import html
import json
import logging
import os
import statistics
import subprocess
import time
from datetime import datetime
from pathlib import Path

from toolsauto.config import RUNTIME_CONFIG_DIR
from toolsauto.constants import JobStatus
from toolsauto.core import settings as runtime_settings
from toolsauto.core.database.models import Job
from toolsauto.core.notifier.service import NotifierService
from toolsauto.core.yt_dlp_path import impersonate_args, yt_dlp_cmd
from toolsauto.features.buffer.client import BufferError, _gql_string
from toolsauto.features.buffer.manager import get_buffer_manager
from toolsauto.features.buffer.when import ICT
from toolsauto.features.viral_intake.facebook_scraper import reel_views

logger = logging.getLogger(__name__)

PATH: Path = RUNTIME_CONFIG_DIR / "view_watch.json"
CHECK_SEC = 30 * 60
FACEBOOK_SEC = 3 * 3600  # phiên Facebook còn dùng để quét nguồn, đọc thưa cho khỏi bị để ý
ADDRESS_RETRY_SEC = 24 * 3600
ACTIVE_SEC = 14 * 86400  # trang Facebook / YouTube không có bài trong 14 ngày thì không theo dõi
FETCH_LAST = 30
FETCH_TIMEOUT_SEC = 60
FIRST_MIN = 500  # kênh nhỏ: dưới mức này chưa gọi là lên
FIRST_RATIO = 2  # gấp mấy lần mức thường ngày thì báo lần đầu
STEPS = (1_000, 2_000, 5_000, 10_000, 20_000, 50_000, 100_000, 200_000, 500_000, 1_000_000, 2_000_000, 5_000_000, 10_000_000)
SETTLED_SEC = 2 * 86400  # video cũ hơn mức này mới dùng để tính mức thường ngày
OLD_SEC = 7 * 86400  # video cũ lần đầu nhìn thấy (vì video khác bị xoá) thì chỉ ghi mốc, không báo
SETTLED_AT, OLD_AT = 8, 20  # nơi không cho ngày đăng: tính theo thứ tự trong danh sách, mới trước
KEEP = 200
SUMMARY_HOUR = 21  # giờ Việt Nam
SUMMARY_LATE_HOUR = 22  # Facebook bận tới giờ này thì gửi với số đọc gần nhất
SUMMARY_FRESH_SEC = 3600  # số Facebook mới hơn mức này thì khỏi đọc lại trước khi tổng kết
STALE_SEC = 4 * 3600
TOP = 3
LABEL = {"tiktok": "TikTok", "facebook": "Facebook", "youtube": "YouTube"}


def _channels(db, now: float) -> list[dict]:
    """TikTok đang gắn, và trang Facebook / YouTube còn đăng bài gần đây."""
    active = {row[0] for row in db.query(Job.target_page).filter(
        Job.platform == "buffer", Job.status == JobStatus.DONE, Job.schedule_ts > int(now - ACTIVE_SEC)).distinct()}
    rows = []
    for item in runtime_settings.get_json("BUFFER_CHANNELS") or []:
        if not isinstance(item, dict):
            continue
        cid, service = str(item.get("id") or ""), str(item.get("service") or "").lower()
        name = str(item.get("name") or "").removeprefix(f"{LABEL.get(service, '')}:").strip()
        if cid and (service == "tiktok" or (service in LABEL and cid in active)):
            rows.append({"id": cid, "service": service, "name": name})
    return rows


def _address(channel: dict, pages: dict, now: float) -> str:
    """Địa chỉ trang. TikTok lấy từ tên; nơi khác hỏi Buffer một lần rồi nhớ."""
    if channel["service"] == "tiktok":
        return f"https://www.tiktok.com/@{channel['name'].lstrip('@')}"
    known = pages.get(channel["id"]) or {}
    if known.get("url") or now - float(known.get("tried_at") or 0) < ADDRESS_RETRY_SEC:
        return str(known.get("url") or "")
    url = ""
    try:
        client = get_buffer_manager().get_client_for_channel(channel["id"])
        if client is not None:
            data = client.execute(
                f"query ChannelLink {{ channel(input: {{ id: {_gql_string(channel['id'])} }}) {{ externalLink }} }}", purpose="status")
            url = str((data.get("channel") or {}).get("externalLink") or "").strip()
    except BufferError as exc:
        logger.info("[View] chưa hỏi được địa chỉ %s: %s", channel["name"], exc)
    pages[channel["id"]] = {"url": url, "tried_at": now}
    return url


def _listing(url: str, now: float) -> list[dict]:
    """TikTok / YouTube qua yt-dlp. Lỗi thì trả rỗng."""
    tiktok = "tiktok.com" in url
    page = url if tiktok else f"{url.rstrip('/')}/shorts"
    cmd = yt_dlp_cmd("--flat-playlist", "--dump-json", "--playlist-end", str(FETCH_LAST), "--no-warnings",
                     *(impersonate_args() if tiktok else ()), page)
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=FETCH_TIMEOUT_SEC)
    except (OSError, subprocess.TimeoutExpired) as exc:
        logger.warning("[View] không đọc được %s: %s", url, type(exc).__name__)
        return []
    rows = []
    for line in done.stdout.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if not (isinstance(item, dict) and item.get("id") and isinstance(item.get("view_count"), int)):
            continue
        vid, ts = str(item["id"]), int(item.get("timestamp") or 0)
        rows.append({
            "id": vid, "views": item["view_count"], "likes": int(item.get("like_count") or 0),
            "title": str(item.get("title") or "").strip(),
            "link": f"{url}/video/{vid}" if tiktok else f"https://www.youtube.com/shorts/{vid}",
            "settled": now - ts > SETTLED_SEC if ts else len(rows) >= SETTLED_AT,
            "old": now - ts > OLD_SEC if ts else len(rows) >= OLD_AT,
        })
    if not rows:
        logger.warning("[View] %s không trả số view: %s", url, (done.stderr or "").strip()[-160:])
    return rows


def _facebook(pages: list[tuple[str, int]]) -> list[dict]:
    return [{"id": vid, "views": views, "likes": 0, "title": "", "link": f"https://www.facebook.com/reel/{vid}",
             "settled": n >= SETTLED_AT, "old": n >= OLD_AT} for n, (vid, views) in enumerate(pages)]


def usual(rows: list[dict]) -> int:
    """View thường ngày: số ở giữa của các video đã đăng đủ lâu."""
    views = [r["views"] for r in rows if r["settled"]]
    return int(statistics.median(views)) if len(views) >= 5 else 0


def level(views: int, normal: int) -> int:
    """Mốc cao nhất đã qua (0 = chưa lên). Mốc đầu theo kênh, sau đó theo các mốc chung."""
    first = max(FIRST_MIN, normal * FIRST_RATIO)
    return max([step for step in (first, *(s for s in STEPS if s > first)) if views >= step], default=0)


def _num(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def _span(minutes: int) -> str:
    return f"{minutes} phút" if minutes < 90 else f"{round(minutes / 60)} giờ"


def _message(channel: dict, row: dict, normal: int, gained: int, minutes: int) -> str:
    lines = [f"🔥 <b>{LABEL[channel['service']]} {html.escape(channel['name'])}</b>: video đang lên, {_num(row['views'])} view"]
    if normal:
        ratio = f"{row['views'] / normal:.1f}".replace(".", ",")
        lines.append(f"Gấp {ratio} lần mức thường ngày ({_num(normal)} view)")
    if gained > 0 and minutes > 0:
        likes = f" · {_num(row['likes'])} tim" if row["likes"] else ""
        lines.append(f"Thêm {_num(gained)} view trong {_span(minutes)}{likes}")
    if row["title"]:
        lines.append(html.escape(row["title"][:90]))
    lines.append(row["link"])
    return "\n".join(lines)


def _compare(channel: dict, rows: list[dict], old: dict | None, now: float) -> tuple[dict, list[str]]:
    """So với lần đọc trước → (trạng thái mới, tin cần gửi). Lần đầu thấy kênh chỉ ghi mốc."""
    videos = dict((old or {}).get("videos") or {})
    day = (old or {}).get("day") or {"at": float((old or {}).get("at") or now), "views": {k: v["views"] for k, v in videos.items()}}
    base = dict(day["views"])  # view lúc tin tổng kết trước; video đăng sau đó không có tên ở đây
    minutes = round((now - float((old or {}).get("at") or now)) / 60)
    normal, messages = usual(rows), []
    for row in rows:
        before = videos.pop(row["id"], None)
        reached, told = level(row["views"], normal), int((before or {}).get("told") or 0)
        quiet = old is None or (before is None and row["old"])
        if reached > told and not quiet:
            messages.append(_message(channel, row, normal, row["views"] - int((before or {}).get("views") or 0), minutes))
        if before is None and quiet:
            base[row["id"]] = row["views"]
        videos[row["id"]] = {"views": row["views"], "told": max(told, reached)}
    videos = dict(list(videos.items())[-KEEP:])
    return {"at": now, "name": channel["name"], "usual": normal, "videos": videos,
            "day": {"at": day["at"], "views": {k: v for k, v in base.items() if k in videos}}}, messages


def _link(channel: dict, vid: str) -> str:
    return {"facebook": f"https://www.facebook.com/reel/{vid}", "youtube": f"https://www.youtube.com/shorts/{vid}",
            "tiktok": f"https://www.tiktok.com/@{channel['name'].lstrip('@')}/video/{vid}"}[channel["service"]]


def _clock(ts: float) -> str:
    return datetime.fromtimestamp(ts, ICT).strftime("%H:%M %d/%m")


def _summary(channels: list[dict], state: dict, now: float) -> str:
    """Tin tổng kết tối; đặt lại mốc cho tối sau. Chưa đọc được kênh nào thì trả rỗng."""
    pages, best, since = [], [], now
    for channel in channels:
        seen = state.get(channel["id"]) or {}
        day = seen.get("day")
        if not day:
            continue
        gains = {vid: max(v["views"] - day["views"].get(vid, 0), 0) for vid, v in seen["videos"].items()}
        fresh = sum(vid not in day["views"] for vid in gains)
        best += [(gain, channel, vid, seen["videos"][vid]["views"]) for vid, gain in gains.items() if gain]
        pages.append((sum(gains.values()), channel, fresh, seen["at"]))
        since = min(since, day["at"])
        seen["day"] = {"at": seen["at"], "views": {vid: v["views"] for vid, v in seen["videos"].items()}}
    if not pages:
        return ""
    pages.sort(key=lambda p: -p[0])
    lines = [f"📊 <b>Tổng kết view</b>: thêm {_num(sum(p[0] for p in pages))} view", f"<i>Tính từ {_clock(since)}</i>", ""]
    for gain, channel, fresh, at in pages:
        lines.append(f"• {LABEL[channel['service']]} <b>{html.escape(channel['name'])}</b>: "
                     + (f"+{_num(gain)} view" if gain else "không tăng") + (f" · {fresh} video mới" if fresh else "")
                     + (f" (số lúc {_clock(at)})" if now - at > STALE_SEC else ""))
    if best:
        lines += ["", "🏆 <b>Tăng mạnh nhất</b>"]
        lines += [f"{n}. +{_num(gain)} view, đang có {_num(views)} · {html.escape(channel['name'])}\n{_link(channel, vid)}"
                  for n, (gain, channel, vid, views) in enumerate(sorted(best, key=lambda b: -b[0])[:TOP], 1)]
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


def check(db, *, now: float | None = None) -> int:
    """Maintenance gọi mỗi vòng; tự giãn 30 phút (Facebook 3 giờ). Trả số tin đã báo."""
    moment = time.time() if now is None else float(now)
    data = _read()
    if moment - float(data.get("checked_at") or 0) < CHECK_SEC:
        return 0
    data["checked_at"] = moment
    state, pages = data.setdefault("channels", {}), data.setdefault("pages", {})
    channels = _channels(db, moment)
    db.commit()  # nhả giao dịch trước khi đọc mạng cả phút
    found: list[tuple[dict, list[dict]]] = []
    facebook: dict[str, dict] = {}
    clock = datetime.fromtimestamp(moment, ICT)
    today = clock.date().isoformat()
    evening = clock.hour >= SUMMARY_HOUR and data.get("summary_day") != today
    facebook_age = moment - float(data.get("facebook_at") or 0)
    facebook_due = facebook_age >= (SUMMARY_FRESH_SEC if evening else FACEBOOK_SEC)
    for channel in channels:
        if channel["service"] == "facebook" and not facebook_due:
            continue
        url = _address(channel, pages, moment)
        if url and channel["service"] == "facebook":
            facebook[url] = channel
        elif url:
            found.append((channel, _listing(url, moment)))
    if facebook:
        views = reel_views(list(facebook))
        if views is None:  # phiên quét đang bận, vòng sau thử lại
            evening = evening and clock.hour >= SUMMARY_LATE_HOUR
        else:
            data["facebook_at"] = moment
            found += [(facebook[url], _facebook(rows)) for url, rows in views.items()]
    messages: list[str] = []
    for channel, rows in found:
        if rows:
            state[channel["id"]], new = _compare(channel, rows, state.get(channel["id"]), moment)
            messages += new
    risen = len(messages)
    if evening and (summary := _summary(channels, state, moment)):
        data["summary_day"] = today
        messages.append(summary)
    _save(data)  # ghi mốc trước khi gửi: gửi hỏng thì mất một tin, không gửi lặp mỗi vòng
    for message in messages:
        NotifierService._broadcast(message)
    if risen:
        logger.info("[View] đã báo %d video đang lên", risen)
    if len(messages) > risen:
        logger.info("[View] đã gửi tin tổng kết tối")
    return len(messages)

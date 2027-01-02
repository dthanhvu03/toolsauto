"""PLAN-273: canh bất thường, nhắn Telegram cho chủ bot. Chạy bằng systemd timer, tách khỏi mọi bot nên bot chết vẫn báo.

- Chỉ đọc trạng thái máy; không tự sửa, không khởi động lại gì, không gọi Shopee / Buffer / AI.
- Lỗi phải thấy 2 lần liền mới báo; ổn 2 lần liền mới báo hết. Còn lỗi thì nhắc lại sau 24 giờ. Bình thường thì im.
- Phần nào không đo được thì giữ nguyên trạng thái cũ, và lâu quá thì báo là không đo được.
- Gửi Telegram lỗi thì giữ tin trong file trạng thái, lượt sau gửi lại.

Chạy tay: ``venv/bin/python scripts/ops_alert.py --dry-run`` (in ra, không gửi, không ghi).
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "apps"), str(ROOT)]

import brand  # noqa: E402
from toolsauto import config  # noqa: E402
from toolsauto.core.notifier.telegram_client import TelegramClient  # noqa: E402
from toolsauto.core.storage import offsite  # noqa: E402

ICT = ZoneInfo("Asia/Ho_Chi_Minh")
STATE_PATH = ROOT / "storage/db/config/ops_alert_state.json"
LOG_DIR = ROOT / "storage/logs"
CASHBACK_DB = ROOT / "storage/data/cashback.sqlite"

CONFIRM_RUNS = 2
REMIND_SEC = 24 * 3600
GAP_SEC = 20 * 60
MAX_OUTBOX = 40

SITE_LABEL = brand.SITE_DOMAIN.split(".")[0]
UNITS = {
    "cashback-bot": "Bot cashback Telegram", "cashback-zalo": "Bot cashback Zalo", "store-bot": "Bot AI Store",
    "store-api": "API AI Store", "cashback-web": "API web cashback", "store-web": f"Web {SITE_LABEL}",
    "muse2api": "Muse (AI chính)", "cloudflared": "Đường ra internet của web", "postgresql": "Kho dữ liệu ToolsAuto",
}
PM2_APPS = {
    "Maintenance": "ToolsAuto nền", "Web_Dashboard": "Bảng điều khiển ToolsAuto", "Threads_Growth": "Bot tìm khách Threads",
    "9Router_Gateway": "Cổng AI 9Router",
}
URLS = {
    f"{brand.SITE_URL}/": f"Trang chủ {SITE_LABEL}", f"{brand.SITE_URL}/ai-store": "Trang AI Store",
    "http://127.0.0.1:8000/health": "Bảng điều khiển ToolsAuto (trong máy)",
}
HEARTBEATS = {"telegram_heartbeat": "Bot cashback Telegram", "zalo_heartbeat": "Bot cashback Zalo"}
HEARTBEAT_MAX_SEC = 10 * 60
BACKUPS = {
    "ToolsAuto": (ROOT / "storage/db/backups", "toolsauto_db_*.sql.gz"),
    "Cashback": (ROOT / "storage/data/backups", "cashback-*.sqlite"),
    "AI Store": (ROOT / "storage/data/backups/store", "store-*.sqlite"),
}
BACKUP_MAX_SEC = 30 * 3600
DISKS = {"/": ("Ổ Linux", 30), "/mnt/c": ("Ổ C", 15)}  # GB trống tối thiểu
AI_WINDOW = timedelta(minutes=60)
MUSE_WINDOW = "-3h"
AI_MIN_FAILS = 5
MUSE_MIN_FAILS = 3
_STAMP = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)")


def _run(*args: str) -> str:
    return subprocess.run(args, capture_output=True, text=True, timeout=30, check=True).stdout


# ── Từng phần đo: trả {mã lỗi: câu báo}; ném lỗi nghĩa là không đo được ─────────────────────────────


def check_unit() -> dict[str, str]:
    bad = {}
    for unit, name in UNITS.items():
        state = _run("systemctl", "show", unit, "-p", "ActiveState", "--value").strip()
        if state != "active":
            bad[f"unit:{unit}"] = f"{name} ngừng. Chạy: systemctl restart {unit}"
    return bad


def _pm2() -> list[dict]:
    raw = _run("pm2", "jlist")
    return json.loads(raw[raw.index("["):])


def check_pm2() -> dict[str, str]:
    status = {app["name"]: app["pm2_env"]["status"] for app in _pm2()}
    return {f"pm2:{app}": f"{name} ngừng. Chạy: pm2 restart {app}"
            for app, name in PM2_APPS.items() if status.get(app) != "online"}


def check_web() -> dict[str, str]:
    bad = {}
    for url, name in URLS.items():
        try:
            code = httpx.get(url, timeout=15, follow_redirects=True).status_code
            problem = f"trả mã {code}" if code >= 400 else ""
        except httpx.HTTPError as exc:
            problem = type(exc).__name__
        if problem:
            bad[f"web:{url}"] = f"{name}: không mở được ({problem})"
    return bad


def check_heartbeat(now: float | None = None) -> dict[str, str]:
    now = now or time.time()
    db = sqlite3.connect(f"file:{CASHBACK_DB}?mode=ro", uri=True, timeout=10)
    try:
        rows = dict(db.execute("SELECT key, value FROM bot_state WHERE key IN (?, ?)", tuple(HEARTBEATS)))
    finally:
        db.close()
    return {f"heartbeat:{key}": f"{name}: đứng im quá 10 phút"
            for key, name in HEARTBEATS.items() if now - float(rows.get(key) or 0) > HEARTBEAT_MAX_SEC}


def _recent_app_log(now: datetime) -> list[str]:
    """Dòng log ToolsAuto trong khoảng ``AI_WINDOW``. Tiến trình cũ có thể còn ghi file hôm trước nên đọc hai file mới nhất."""
    files = sorted(LOG_DIR.glob("app.log*"), key=lambda p: p.stat().st_mtime, reverse=True)[:2]
    if not files:
        raise FileNotFoundError("app.log")
    since = (now - AI_WINDOW).strftime("%Y-%m-%d %H:%M:%S")
    lines = []
    for path in files:
        with path.open("rb") as fh:
            fh.seek(max(0, path.stat().st_size - 3_000_000))
            text = fh.read().decode("utf-8", "replace")
        lines += [line for line in text.splitlines() if (m := _STAMP.match(line)) and m[1] >= since]
    return sorted(lines)


def ai_down(lines: list[str]) -> bool:
    """Từ lượt trả lời được gần nhất, mọi tầng AI đã trượt ít nhất ``AI_MIN_FAILS`` lần."""
    fails = 0
    for line in lines:
        if "All API tiers failed" in line or "All tiers failed" in line:
            fails += 1
        elif "AI FALLBACK" in line and "succeeded" in line:
            fails = 0
    return fails >= AI_MIN_FAILS


def check_ai() -> dict[str, str]:
    codes = re.findall(r'/chat/completions HTTP/1\.1" (\d+)',
                       _run("journalctl", "-u", "muse2api", "--since", MUSE_WINDOW, "--no-pager", "-o", "cat"))
    bad = {}
    if len(codes) >= MUSE_MIN_FAILS and "200" not in codes[-MUSE_MIN_FAILS:]:
        bad["ai:muse"] = "Muse không trả lời. Chạy: systemctl restart muse2api"
    # Muse vừa trả lời được thì các lượt trượt trước đó không còn tính.
    if codes[-1:] != ["200"] and ai_down(_recent_app_log(datetime.now(timezone.utc))):
        bad["ai:all"] = "AI ngừng hẳn, cả Muse lẫn Gemini"
    return bad


def check_backup(now: float | None = None) -> dict[str, str]:
    now = now or time.time()
    bad = {}
    for name, (folder, pattern) in BACKUPS.items():
        newest = max((p.stat().st_mtime for p in folder.glob(pattern)), default=0)
        if now - newest > BACKUP_MAX_SEC:
            bad[f"backup:{name}"] = f"{name}: quá 30 giờ chưa sao lưu"
    return bad


def check_offsite() -> dict[str, str]:
    ok, message = offsite.check_root()
    return {} if ok else {"offsite:drive": f"Sao lưu ngoài máy không chạy. {message.split('. ')[0]}"}


def check_disk() -> dict[str, str]:
    bad = {}
    for path, (name, minimum) in DISKS.items():
        free = shutil.disk_usage(path).free / 1024**3
        if free < minimum:
            bad[f"disk:{path}"] = f"{name} còn {free:.0f} GB"
    return bad


CHECKS: dict[str, tuple[str, Callable[[], dict[str, str]]]] = {
    "unit": ("dịch vụ", check_unit), "pm2": ("tiến trình ToolsAuto", check_pm2), "web": ("trang web", check_web),
    "heartbeat": ("nhịp bot cashback", check_heartbeat), "ai": ("AI", check_ai), "backup": ("sao lưu", check_backup),
    "offsite": ("sao lưu ngoài máy", check_offsite), "disk": ("ổ đĩa", check_disk),
}


def crash_counts() -> dict[str, list[int]]:
    """{tên: [số lần khởi động lại, 1 nếu lần gần nhất là tự sập]}. Lệnh restart tay không tính là sập."""
    counts = {}
    for unit in UNITS:
        counts[f"unit:{unit}"] = [int(_run("systemctl", "show", unit, "-p", "NRestarts", "--value").strip() or 0), 1]
    for app in _pm2():
        if app["name"] in PM2_APPS:
            env = app["pm2_env"]
            counts[f"pm2:{app['name']}"] = [int(env.get("restart_time") or 0), int(bool(env.get("exit_code")))]
    return counts


# ── Quyết định báo gì ──────────────────────────────────────────────────────────────────────────────


def _ago(seconds: float) -> str:
    minutes = int(seconds // 60)
    return f"{minutes // 60} giờ {minutes % 60} phút" if minutes >= 60 else f"{minutes} phút"


def decide(problems: dict[str, str], unmeasured: set[str], crashes: dict[str, list[int]], state: dict,
           now: float) -> tuple[list[str], dict]:
    """Trả (các dòng cần báo, trạng thái mới). ``unmeasured``: phần đo lỗi lượt này, giữ nguyên lỗi cũ của phần đó."""
    lines: list[str] = []
    last_run = state.get("last_run")
    if last_run and now - last_run > GAP_SEC:
        lines.append(f"💤 Máy vừa chạy lại sau {_ago(now - last_run)}")

    names = {f"unit:{k}": v for k, v in UNITS.items()} | {f"pm2:{k}": v for k, v in PM2_APPS.items()}
    seen = state.get("crashes", {})
    for key, (count, crashed) in crashes.items():
        if key in seen and count > seen[key] and crashed:
            lines.append(f"⚠️ {names.get(key, key)} tự sập, đã mở lại ({count - seen[key]} lần)")

    items: dict[str, dict] = {}
    old = state.get("items", {})
    for key in old.keys() | problems.keys():
        item = dict(old.get(key) or {"bad": 0, "good": 0, "since": now, "alerted": 0})
        if key in problems:
            item.update(bad=item["bad"] + 1, good=0, text=problems[key])
            due = not item["alerted"] or now - item["alerted"] >= REMIND_SEC
            if item["bad"] >= CONFIRM_RUNS and due:
                again = f" (vẫn còn sau {_ago(now - item['since'])})" if item["alerted"] else ""
                lines.append(f"🔴 {item['text']}{again}")
                item["alerted"] = now
        elif key.split(":", 1)[0] not in unmeasured:
            item.update(good=item["good"] + 1)
            if not item["alerted"]:
                continue
            if item["good"] >= CONFIRM_RUNS:
                lines.append(f"✅ Hết lỗi sau {_ago(now - item['since'])}: {item['text'].split('. ')[0]}")
                continue
        items[key] = item
    counts = seen | {key: count for key, (count, _) in crashes.items()}
    return lines, {"last_run": now, "items": items, "crashes": counts, "outbox": state.get("outbox", [])}


def measure() -> tuple[dict[str, str], set[str], dict[str, list[int]]]:
    problems: dict[str, str] = {}
    unmeasured: set[str] = set()
    for key, (name, check) in CHECKS.items():
        try:
            problems.update(check())
        except Exception as exc:  # một phần đo hỏng không được làm im các phần còn lại
            unmeasured.add(key)
            problems[f"measure:{key}"] = f"Không kiểm được phần {name}"
            print(f"không đo được {key}: {exc!r}", file=sys.stderr)
    try:
        crashes = crash_counts()
    except Exception as exc:
        crashes = {}
        print(f"không đọc được số lần sập: {exc!r}", file=sys.stderr)
    return problems, unmeasured, crashes


def load_state(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError):
        return {}


def save_state(path: Path, state: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def deliver(lines: list[str], state: dict, now: float, send: Callable[[str], object]) -> None:
    """Gửi tin mới cùng tin lượt trước chưa gửi được. Gửi lỗi thì giữ lại trong ``state``."""
    stamp = datetime.fromtimestamp(now, ICT).strftime("%H:%M %d/%m")
    outbox = (state["outbox"] + [f"{line} · {stamp}" for line in lines])[-MAX_OUTBOX:]
    if outbox and send("🛡 <b>Giám sát</b>\n" + "\n".join(html.escape(line, quote=False) for line in outbox)):
        outbox = []
    state["outbox"] = outbox


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="in kết quả đo, không gửi, không ghi trạng thái")
    args = parser.parse_args()
    problems, unmeasured, crashes = measure()
    if args.dry_run:
        print("\n".join(problems.values()) or "Không thấy bất thường.")
        print(json.dumps(crashes, ensure_ascii=False))
        return 0
    now = time.time()
    lines, state = decide(problems, unmeasured, crashes, load_state(STATE_PATH), now)
    client = TelegramClient(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHAT_ID)
    deliver(lines, state, now, client.send_message)
    save_state(STATE_PATH, state)
    print(f"{len(problems)} bất thường, {len(lines)} dòng mới, {len(state['outbox'])} dòng chờ gửi lại")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

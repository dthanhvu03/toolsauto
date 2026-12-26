"""Mở cửa sổ Chromium để chủ bot đăng nhập muse.ai một lần, rồi tự nối tài khoản vào cổng Muse.

Chạy nền từ /console → «Kết nối AI» → thẻ Muse → «Mở cửa sổ đăng nhập».
`--quiet`: không mở cửa sổ, chỉ đọc lại cookie từ hồ sơ đã đăng nhập (dùng khi phiên hết hạn).
Cookie chỉ nằm trong máy: hồ sơ Chromium và cổng Muse ở 127.0.0.1.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "apps") not in sys.path:
    sys.path.insert(0, str(_ROOT / "apps"))

import requests  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

import toolsauto.config as config  # noqa: E402

NEEDED = ("hatch_sess", "hatch_native_auth_device")
SITE = "https://muse.ai/"
WAIT_SEC = 15 * 60
POLL_SEC = 3
LABEL = "Muse"


def say(step: str, message: str, **extra) -> None:
    """Ghi trạng thái cho thẻ Muse đọc. Không bao giờ ghi giá trị cookie."""
    path = Path(config.MUSE_LOGIN_STATE_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"step": step, "message": message, "pid": os.getpid(), "at": int(time.time()), **extra}, f, ensure_ascii=False)
    tmp.replace(path)
    print(f"[login_muse] {step}: {message}", flush=True)


def gateway(method: str, path: str, *, timeout: float = 20, **kw) -> dict:
    key = Path(config.MUSE2API_KEY_FILE).read_text(encoding="utf-8").strip()
    r = requests.request(method, f"{config.MUSE2API_URL}{path}", timeout=timeout,
                         headers={"Authorization": f"Bearer {key}"}, **kw)
    r.raise_for_status()
    return r.json()


def session_cookies(context) -> tuple[dict[str, str], dict[str, int]]:
    """Cookie phiên Muse đang có trong hồ sơ."""
    cookies, expires = {}, {}
    for c in context.cookies(SITE):
        name, value = str(c.get("name") or ""), str(c.get("value") or "")
        if not name.startswith("hatch_") or not value:
            continue
        cookies[name] = value
        if (end := int(float(c.get("expires") or 0))) > 0:
            expires[name] = end
    return cookies, expires


def register(cookies: dict[str, str], expires: dict[str, int]) -> bool:
    """Thay cookie cho tài khoản Muse đang có, chưa có thì tạo mới. Trả về phiên dùng được chưa."""
    mine = [a for a in gateway("GET", "/admin/accounts")["data"] if a.get("label") == LABEL]
    if mine:
        account = gateway("PATCH", f"/admin/accounts/{mine[0]['id']}",
                          json={"cookies": cookies, "cookie_expires": expires})["account"]
        fresh = False
    else:
        account = gateway("POST", "/admin/accounts",
                          json={"label": LABEL, "cookies": cookies, "cookie_expires": expires})["account"]
        fresh = True
    say("checking", "Đang hỏi Muse xem phiên dùng được chưa.")
    if gateway("POST", f"/admin/accounts/{account['id']}/renew", timeout=90).get("ok"):
        gateway("POST", f"/admin/accounts/{account['id']}/reset")
        return True
    if fresh:  # vừa tạo mà Muse không nhận: bỏ đi, khỏi để tài khoản hỏng trong danh sách
        gateway("DELETE", f"/admin/accounts/{account['id']}")
    return False


def run(profile_dir: Path, quiet: bool) -> int:
    say("opening", "Đang đọc lại hồ sơ đăng nhập." if quiet else "Đang mở cửa sổ đăng nhập trên máy chủ.")
    profile_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        context = pw.chromium.launch_persistent_context(
            str(profile_dir), headless=quiet, locale="vi-VN", timezone_id="Asia/Ho_Chi_Minh",
            viewport={"width": 1280, "height": 860}, args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(SITE, wait_until="domcontentloaded", timeout=60_000)
            deadline = time.monotonic() + (20 if quiet else WAIT_SEC)
            told = False
            while True:
                cookies, expires = session_cookies(context)
                if all(n in cookies for n in NEEDED):
                    say("saving", "Đã thấy đăng nhập, đang nối tài khoản.")
                    ok = register(cookies, expires)
                    say("done" if ok else "error",
                        "Xong. Muse đã sẵn sàng, anh đóng cửa sổ được rồi."
                        if ok else "Đăng nhập rồi nhưng Muse chưa nhận phiên. Anh thử đăng nhập lại.")
                    return 0 if ok else 2
                if time.monotonic() >= deadline:
                    say("error", "Hồ sơ này chưa đăng nhập Muse." if quiet
                        else "Hết 15 phút chờ mà chưa thấy đăng nhập. Anh bấm mở lại cửa sổ nhé.")
                    return 2
                if not quiet and not told:
                    say("waiting", "Cửa sổ đã mở. Anh đăng nhập muse.ai trong cửa sổ đó, xong em tự nối.")
                    told = True
                time.sleep(POLL_SEC if not quiet else 1)
        finally:
            context.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile-dir", default=str(config.MUSE_LOGIN_PROFILE_DIR))
    parser.add_argument("--quiet", action="store_true", help="không mở cửa sổ, chỉ đọc lại cookie")
    args = parser.parse_args()
    try:
        return run(Path(args.profile_dir), args.quiet)
    except Exception as exc:  # cửa sổ bị tắt, Muse đổi trang, cổng Muse chết…
        say("error", f"Lỗi khi đăng nhập: {type(exc).__name__}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

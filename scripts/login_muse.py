"""Đăng nhập muse.ai một lần rồi tự nối tài khoản vào cổng Muse (muse2api).

Ba cách chạy, đều gọi từ /console → «Kết nối AI» → thẻ Muse:
  --contact <email|số>  Muse gửi mã về cho chủ bot; chạy ngầm nên dùng được cả trên điện thoại.
  (không tham số)       mở cửa sổ Chromium trên máy chủ để chủ bot tự đăng nhập.
  --quiet               không mở gì, chỉ đọc lại cookie từ hồ sơ đã đăng nhập.
  --label <tên>         nối vào tài khoản tên này (quản lý nhiều account); mặc định «Muse».
Cookie chỉ nằm trong máy: hồ sơ Chromium và cổng Muse đều ở 127.0.0.1. Mã dùng xong là xoá.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "apps") not in sys.path:
    sys.path.insert(0, str(_ROOT / "apps"))

import requests  # noqa: E402
from playwright.sync_api import Error as PlaywrightError  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

import toolsauto.config as config  # noqa: E402

NEEDED = ("hatch_sess", "hatch_native_auth_device")
SITE = "https://muse.ai/"
ACCOUNT = "Muse"  # tài khoản đang đăng nhập; đặt trong main() theo --label
WINDOW_SEC = 15 * 60       # chủ bot tự đăng nhập trong cửa sổ
CODE_WAIT_SEC = 10 * 60    # chờ chủ bot nhập mã vào thẻ Muse
STEP_SEC = 60              # chờ Muse hiện bước sau
AFTER_CODE_SEC = 25        # chờ Muse nhận mã
CONTACT_BOX = "form input:not([type=hidden])"
CODE_BOX = ("input[autocomplete='one-time-code'], input[inputmode='numeric'], "
            "input[type='tel'], input[name*='code' i], input[placeholder*='code' i]")


def say(step: str, message: str) -> None:
    """Ghi trạng thái cho thẻ Muse đọc. Không bao giờ ghi cookie, địa chỉ hay mã."""
    path = Path(config.MUSE_LOGIN_STATE_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"step": step, "message": message, "label": ACCOUNT,
                   "pid": os.getpid(), "at": int(time.time())}, f, ensure_ascii=False)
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


def logged_in(context) -> tuple[dict[str, str], dict[str, int]] | None:
    cookies, expires = session_cookies(context)
    return (cookies, expires) if all(n in cookies for n in NEEDED) else None


def register(cookies: dict[str, str], expires: dict[str, int]) -> bool:
    """Nối cookie vào tài khoản cùng tên (đăng nhập lại), chưa có tên đó thì tạo mới. Trả về phiên dùng được chưa."""
    mine = [a for a in gateway("GET", "/admin/accounts")["data"] if a.get("label") == ACCOUNT]
    if mine:
        account = gateway("PATCH", f"/admin/accounts/{mine[0]['id']}",
                          json={"cookies": cookies, "cookie_expires": expires})["account"]
        fresh = False
    else:
        account = gateway("POST", "/admin/accounts",
                          json={"label": ACCOUNT, "cookies": cookies, "cookie_expires": expires})["account"]
        fresh = True
    say("checking", "Đang hỏi Muse xem phiên dùng được chưa.")
    if gateway("POST", f"/admin/accounts/{account['id']}/renew", timeout=90).get("ok"):
        gateway("POST", f"/admin/accounts/{account['id']}/reset")
        return True
    if fresh:  # vừa tạo mà Muse không nhận: bỏ đi, khỏi để tài khoản hỏng trong danh sách
        gateway("DELETE", f"/admin/accounts/{account['id']}")
    return False


def finish(context) -> int:
    """Đã thấy đăng nhập: nối tài khoản và báo kết quả."""
    got = logged_in(context)
    if got is None:
        say("error", "Chưa thấy Muse nhận đăng nhập. Anh thử lại nhé.")
        return 2
    say("saving", "Đã đăng nhập, đang nối tài khoản.")
    ok = register(*got)
    say("done" if ok else "error",
        "Xong. Muse đã sẵn sàng." if ok else "Đăng nhập rồi nhưng Muse chưa nhận phiên. Anh thử lại nhé.")
    return 0 if ok else 2


def wait_logged_in(context, page, seconds: float, gone: str) -> int:
    """Chờ cookie phiên hiện ra trong hồ sơ."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if logged_in(context):
            return finish(context)
        page.wait_for_timeout(2000)
    say("error", gone)
    return 2


def page_says(page) -> str:
    """Vài chữ Muse đang hiện để biết kẹt ở đâu; che email và số điện thoại."""
    text = " ".join(page.inner_text("body").split())
    return re.sub(r"\S+@\S+|\+?\d[\d .-]{6,}\d", "…", text)[:160]


def take_code() -> str | None:
    """Mã chủ bot vừa nhập trên thẻ Muse; đọc xong là xoá file."""
    path = Path(config.MUSE_LOGIN_CODE_FILE)
    try:
        code = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    path.unlink(missing_ok=True)
    return code or None


def type_code(page, code: str) -> None:
    """Muse có thể dùng một ô mã, hoặc nhiều ô mỗi ô một số."""
    boxes = page.locator(CODE_BOX)
    if boxes.count() > 1:
        for i in reversed(range(boxes.count())):  # nhập lại lần hai: xoá mã sai trước đó
            boxes.nth(i).fill("")
        boxes.first.click()
        page.keyboard.type(code, delay=90)
        return
    boxes.first.fill(code)
    submit = page.locator("form").filter(has=page.locator(CODE_BOX)).locator("button[type=submit]")
    if submit.count() and submit.first.is_enabled():
        submit.first.click()


def ask_for_code(page, contact: str) -> bool:
    """Điền địa chỉ rồi bấm gửi. True khi Muse đã hiện ô nhập mã."""
    page.get_by_text("Log in", exact=False).first.click()
    page.wait_for_selector(CONTACT_BOX, timeout=20_000)
    page.locator(CONTACT_BOX).first.fill(contact)
    page.locator("form button[type=submit]").first.click()
    try:
        page.wait_for_selector(CODE_BOX, timeout=STEP_SEC * 1000)
    except PlaywrightError:
        say("error", f"Muse chưa hiện ô nhập mã. Trang đang báo: {page_says(page)}")
        return False
    return True


def run(profile_dir: Path, *, quiet: bool = False, contact: str = "") -> int:
    say("opening", "Đang mở Muse." if contact or quiet else "Đang mở cửa sổ đăng nhập trên máy chủ.")
    profile_dir.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        context = pw.chromium.launch_persistent_context(
            str(profile_dir), headless=quiet or bool(contact), locale="vi-VN",
            timezone_id="Asia/Ho_Chi_Minh", viewport={"width": 1280, "height": 860},
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(SITE, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(2500)
            if logged_in(context):
                result = finish(context)
                if result == 0 or quiet:  # hồ sơ còn đăng nhập sẵn
                    return result
                context.clear_cookies()  # cookie cũ đã chết: bỏ đi, nếu không sẽ tưởng là đã đăng nhập
                say("opening", "Phiên cũ đã hết, đang đăng nhập lại.")
                page.goto(SITE, wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(2500)
            if quiet:
                say("error", "Hồ sơ này chưa đăng nhập Muse.")
                return 2
            if not contact:
                say("waiting", "Cửa sổ đã mở trên máy chủ. Anh đăng nhập muse.ai trong đó, xong em tự nối.")
                return wait_logged_in(context, page, WINDOW_SEC,
                                      "Hết 15 phút chờ mà chưa thấy đăng nhập. Anh mở lại cửa sổ nhé.")
            if not ask_for_code(page, contact):
                return 2
            take_code()  # bỏ mã cũ còn sót, khỏi điền nhầm
            say("need_code", "Muse đã gửi mã. Anh nhập trong 10 phút nhé.")
            deadline = time.monotonic() + CODE_WAIT_SEC
            while time.monotonic() < deadline:
                if code := take_code():
                    say("checking", "Đang gửi mã cho Muse.")
                    type_code(page, code)
                    until = time.monotonic() + AFTER_CODE_SEC
                    while time.monotonic() < until and not logged_in(context):
                        page.wait_for_timeout(1000)
                    if logged_in(context):
                        return finish(context)
                    if not page.locator(CODE_BOX).first.is_visible():
                        say("error", f"Muse hỏi thêm một bước máy chưa biết làm. Trang đang báo: {page_says(page)}")
                        return 2
                    say("need_code", "Mã chưa đúng hoặc đã hết hạn. Anh nhập lại mã mới nhé.")
                page.wait_for_timeout(1500)
            say("error", "Hết 10 phút chờ nhập mã. Anh bấm gửi mã lại nhé.")
            return 2
        finally:
            Path(config.MUSE_LOGIN_CODE_FILE).unlink(missing_ok=True)
            context.close()


def profile_for(base: Path, label: str) -> Path:
    """Mỗi tài khoản một hồ sơ Chromium riêng, để phiên của tài khoản này không lẫn tài khoản kia."""
    slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
    return base if slug in ("", "muse") else base.with_name(f"{base.name}-{slug}")


def main() -> int:
    global ACCOUNT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile-dir", default=str(config.MUSE_LOGIN_PROFILE_DIR))
    parser.add_argument("--label", default="Muse", help="tên tài khoản; tên mới = thêm mới, tên cũ = đăng nhập lại")
    parser.add_argument("--quiet", action="store_true", help="không mở gì, chỉ đọc lại cookie")
    parser.add_argument("--contact", default="", help="email hoặc số điện thoại để Muse gửi mã")
    args = parser.parse_args()
    ACCOUNT = " ".join(args.label.split()) or "Muse"
    try:
        return run(profile_for(Path(args.profile_dir), ACCOUNT), quiet=args.quiet, contact=args.contact.strip())
    except Exception as exc:  # cửa sổ bị tắt, Muse đổi trang, cổng Muse chết…
        say("error", f"Lỗi khi đăng nhập: {type(exc).__name__}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

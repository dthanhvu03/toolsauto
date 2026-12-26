"""Thẻ «Muse» trong màn «Kết nối AI»: quản lý dịch vụ muse2api chạy riêng ở /home/vu/muse2api.

Chỉ gọi API quản lý của nó trong máy. Khoá và cookie không bao giờ gửi ngược ra màn hình.
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Literal

import psutil
import requests
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import toolsauto.config as config

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/muse")

NEEDED = ("hatch_sess", "hatch_native_auth_device")
PAIR = re.compile(r"\b(hatch_\w+)=([^;\s\x22\x27^]+)")
TEST_MODEL = "muse-chat"
TEST_TIMEOUT = 90
DOWN = "Dịch vụ Muse chưa chạy. Trên máy chủ gõ: systemctl restart muse2api"
LOGIN_SCRIPT = config.BASE_DIR / "scripts" / "login_muse.py"
LOGIN_LOG = config.LOGS_DIR / "login_muse.log"
QUIET_SEC = 120  # đọc lại cookie từ hồ sơ: mở Chromium ẩn, thường dưới 30 giây
STUCK_SEC = 20 * 60  # cửa sổ đăng nhập chờ tối đa 15 phút; quá mốc này coi như đã bỏ
EXPIRED = "Muse không nhận phiên đăng nhập này nữa. Anh dán cookie mới ở dưới."
WHY = {
    "no_account_available": "Chưa có tài khoản Muse nào dùng được.",
    "account_busy": "Tài khoản đang bận trả lời, thử lại sau ít phút.",
}


class AccountBody(BaseModel):
    label: str = Field(default="", max_length=60)
    cookies: str = Field(min_length=10, max_length=3_000_000)


class LoginBody(BaseModel):
    # Có địa chỉ: Muse gửi mã về đó, chạy ngầm. Bỏ trống: mở cửa sổ trên máy chủ.
    contact: str = Field(default="", max_length=120)
    label: str = Field(default="", max_length=60)  # tên tài khoản; để trống = «Muse»


class CodeBody(BaseModel):
    code: str = Field(min_length=4, max_length=12, pattern=r"^[0-9A-Za-z -]+$")


class AskBody(BaseModel):
    text: str = Field(min_length=1, max_length=500)


def _call(method: str, path: str, *, timeout: float = 10, **kw: Any) -> dict[str, Any]:
    try:
        key = Path(config.MUSE2API_KEY_FILE).read_text(encoding="utf-8").strip()
        r = requests.request(method, f"{config.MUSE2API_URL}{path}", timeout=timeout, headers={"Authorization": f"Bearer {key}"}, **kw)
        data = r.json()
    except requests.Timeout as exc:
        raise HTTPException(504, "Muse trả lời quá lâu, thử lại sau.") from exc
    except (OSError, ValueError) as exc:  # lỗi nối mạng của requests cũng là OSError
        logger.warning("[Muse] không gọi được dịch vụ: %s", type(exc).__name__)
        raise HTTPException(503, DOWN) from exc
    if r.status_code >= 400:
        err = data.get("error") if isinstance(data.get("error"), dict) else {}
        raise HTTPException(502, WHY.get(str(err.get("code")), f"Muse báo lỗi: {str(err.get('message') or r.status_code)[:200]}"))
    return data


def _expiry(value: Any) -> int:
    """Hạn cookie về giây; không ghi hạn hay ghi kiểu lạ thì 0."""
    try:
        moment = float(value)
    except (TypeError, ValueError):
        return 0
    return int(moment / 1000 if moment > 1e11 else moment) if moment > 1e9 else 0


def _from_json(node: Any, found: dict[str, tuple[str, int]]) -> None:
    """Đi hết cây JSON: danh sách cookie, {tên: giá trị}, storage_state, HAR… đều gom về một chỗ."""
    if isinstance(node, list):
        for item in node:
            _from_json(item, found)
    elif isinstance(node, dict):
        name, value = node.get("name"), node.get("value")
        if isinstance(name, str) and isinstance(value, str):
            if name.startswith("hatch_") and value:
                found[name] = (value, next((e for k in ("expirationDate", "expires", "expiry") if (e := _expiry(node.get(k)))), 0))
            elif name.lower() == "cookie":
                _from_text(value, found)
        for key, item in node.items():
            if isinstance(item, (dict, list)):
                _from_json(item, found)
            elif isinstance(item, str) and item and key.startswith("hatch_"):
                found[key] = (item, 0)
            elif isinstance(item, str) and key.lower() == "cookie":
                _from_text(item, found)


def _from_text(text: str, found: dict[str, tuple[str, int]]) -> None:
    """cookies.txt (7 cột cách nhau bằng tab), dòng Cookie, hoặc lệnh «Copy as cURL»."""
    for line in text.splitlines():
        cols = line.strip().split("\t")
        if len(cols) == 7 and cols[5].startswith("hatch_"):
            found[cols[5]] = (cols[6], _expiry(cols[4]))
        else:
            found.update({name: (value, 0) for name, value in PAIR.findall(line)})


def parse_cookies(raw: str) -> tuple[dict[str, str], dict[str, int]]:
    """Tự nhận dạng nội dung anh dán hoặc tải lên. Chỉ giữ cookie phiên Muse (``hatch_*``), trả kèm hạn nếu có."""
    text, found = raw.strip().lstrip("\ufeff"), {}
    try:
        _from_json(json.loads(text), found)
    except RecursionError as exc:
        raise HTTPException(422, "File này lồng quá sâu, không đọc được.") from exc
    except ValueError:
        _from_text(text, found)
    if missing := [n for n in NEEDED if n not in found]:
        why = f"Thiếu cookie {', '.join(missing)}" if found else "Không thấy cookie Muse trong nội dung này"
        raise HTTPException(422, f"{why}. Anh đăng nhập muse.ai rồi lấy lại nhé.")
    if (ends := [found[n][1] for n in NEEDED if found[n][1]]) and min(ends) < time.time():
        raise HTTPException(422, "Cookie trong này đã hết hạn. Anh đăng nhập lại muse.ai rồi lấy cookie mới.")
    return {k: v for k, (v, _) in found.items()}, {k: e for k, (_, e) in found.items() if e}


def _alive(pid: Any) -> bool:
    try:
        return psutil.Process(int(pid)).status() != psutil.STATUS_ZOMBIE
    except (TypeError, ValueError, OverflowError, psutil.Error):
        return False


def _login_state() -> dict[str, Any]:
    """Lần đăng nhập gần nhất: tới bước nào, cửa sổ còn mở không."""
    try:
        got = json.loads(Path(config.MUSE_LOGIN_STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"step": "none", "message": "", "label": "", "at": None, "running": False}
    step, at = str(got.get("step") or "none"), int(got.get("at") or 0)
    running = step in ("opening", "waiting", "need_code", "saving", "checking") and _alive(got.get("pid")) and time.time() - at < STUCK_SEC
    return {"step": step if running or step in ("done", "error", "none") else "error",
            "message": str(got.get("message") or "")[:300], "label": str(got.get("label") or "")[:60],
            "at": at or None, "running": running}


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write(text)


def _run_login(*, quiet: bool = False, contact: str = "", label: str = "") -> subprocess.Popen | None:
    """Chạy scripts/login_muse.py. Quiet: chờ xong tại chỗ. Còn lại: chạy nền, rời phiên web."""
    argv = [sys.executable, str(LOGIN_SCRIPT)]
    if label:
        argv += ["--label", label]
    argv += ["--quiet"] if quiet else (["--contact", contact] if contact else [])
    env = {**os.environ, "PYTHONPATH": str(config.BASE_DIR / "apps"), "DISPLAY": os.environ.get("DISPLAY") or ":0"}
    if quiet:
        subprocess.run(argv, env=env, capture_output=True, timeout=QUIET_SEC, check=False)
        return None
    Path(config.LOGS_DIR).mkdir(parents=True, exist_ok=True)
    with open(LOGIN_LOG, "a", encoding="utf-8") as log:
        return subprocess.Popen(argv, stdout=log, stderr=log, env=env, start_new_session=True)


def _relogin_from_profile(label: str = "") -> bool:
    """Phiên chết: thử đọc lại cookie từ hồ sơ đã đăng nhập của đúng tài khoản, khỏi phiền chủ bot."""
    if not Path(config.MUSE_LOGIN_PROFILE_DIR).is_dir() or _login_state()["running"]:
        return False
    try:
        _run_login(quiet=True, label=label)
    except (OSError, subprocess.SubprocessError):
        logger.warning("[Muse] không đọc lại được hồ sơ đăng nhập")
        return False
    return _login_state()["step"] == "done"


def _account(a: dict[str, Any]) -> dict[str, Any]:
    meta = a.get("meta") or {}
    quota = meta.get("quota") or {}
    cooling = a.get("status") == "cooling" and float(a.get("cooldown_until") or 0) > time.time()
    ends = [e for n in NEEDED if (e := int((a.get("cookie_expires") or {}).get(n) or 0))]
    state = "off" if not a.get("enabled") else "invalid" if a.get("status") == "invalid" else "cooling" if cooling else "ok"
    return {
        "id": a["id"], "label": a.get("label") or "Tài khoản Muse", "state": state,
        "error": EXPIRED if state == "invalid" else str(a["last_error"])[:200] if a.get("last_error") else None,
        "last_used_at": int(a.get("last_used_at") or 0) or None, "renewed_at": int(meta.get("renewed_at") or 0) or None,
        "expires_at": min(ends) if ends else None,
        "success": a.get("success_count") or 0, "fail": a.get("fail_count") or 0,
        "quota": {"plan": quota.get("plan"), "used_pct": quota.get("weekly_used_pct"), "checked_at": int(quota["checked_at"])} if quota.get("checked_at") else None,
    }


@router.get("")
def muse() -> dict:
    try:
        accounts = _call("GET", "/admin/accounts", timeout=4)["data"]
        stats = _call("GET", "/admin/stats", timeout=4)
    except HTTPException as exc:
        return {"running": False, "error": exc.detail, "accounts": [], "calls": 0, "errors": 0, "login": _login_state()}
    return {"running": True, "error": None, "accounts": [_account(a) for a in accounts],
            "calls": stats["total"], "errors": stats["errors"], "login": _login_state()}


CONTACT = re.compile(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}|\+?[0-9][0-9 .-]{7,17}")


@router.post("/login")
def login(body: LoginBody | None = None) -> dict:
    """Đăng nhập muse.ai rồi tự nối: gửi mã về địa chỉ (dùng được trên điện thoại), hoặc mở cửa sổ trên máy chủ."""
    contact = " ".join((body.contact if body else "").split())
    label = " ".join((body.label if body else "").split())
    if contact and not CONTACT.fullmatch(contact):
        raise HTTPException(422, "Địa chỉ chưa đúng. Nhập email, hoặc số điện thoại như Muse đang dùng.")
    if _login_state()["running"]:
        return {"ok": False, "message": "Đang có một lần đăng nhập Muse chạy rồi, anh chờ xong nhé."}
    Path(config.MUSE_LOGIN_CODE_FILE).unlink(missing_ok=True)
    try:
        proc = _run_login(contact=contact, label=label)
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("[Muse] không chạy được phần đăng nhập: %s", type(exc).__name__)
        raise HTTPException(500, "Không mở được trình duyệt trên máy chủ.") from exc
    if proc:  # ghi ngay, khỏi bấm hai lần trong lúc tiến trình đang khởi động
        _write_private(Path(config.MUSE_LOGIN_STATE_FILE), json.dumps(
            {"step": "opening", "message": "Đang mở Muse.", "label": label or "Muse",
             "pid": proc.pid, "at": int(time.time())}, ensure_ascii=False))
    return {"ok": True, "message": "Đang nhờ Muse gửi mã, chờ chút nhé." if contact
            else "Đang mở cửa sổ trên máy chủ, anh đăng nhập ở đó nhé."}


@router.post("/login/code")
def login_code(body: CodeBody) -> dict:
    """Chủ bot nhập mã Muse vừa gửi. Mã chỉ ghi ra file để tiến trình đăng nhập đọc rồi xoá ngay."""
    state = _login_state()
    if not state["running"] or state["step"] != "need_code":
        return {"ok": False, "message": "Lần đăng nhập này đã kết thúc. Anh bấm gửi mã lại nhé."}
    _write_private(Path(config.MUSE_LOGIN_CODE_FILE), re.sub(r"[ -]", "", body.code))
    return {"ok": True, "message": "Đang gửi mã cho Muse."}


@router.post("/accounts")
def add_account(body: AccountBody) -> dict:
    cookies, expires = parse_cookies(body.cookies)
    acc = _call("POST", "/admin/accounts", json={"label": body.label.strip(), "cookies": cookies, "cookie_expires": expires})["account"]
    try:
        res = _call("POST", f"/admin/accounts/{acc['id']}/renew", timeout=60)
    except HTTPException as exc:
        return {"ok": False, "message": f"Đã lưu tài khoản nhưng chưa kiểm được. {exc.detail}"}
    if res.get("ok"):
        return {"ok": True, "message": "Đã nối tài khoản Muse."}
    if res.get("error"):  # Muse từ chối phiên: bỏ luôn, khỏi để tài khoản hỏng trong danh sách
        _call("DELETE", f"/admin/accounts/{acc['id']}")
        return {"ok": False, "message": "Muse không nhận cookie này nên chưa lưu. Anh đăng nhập lại muse.ai rồi chép cookie mới."}
    return {"ok": False, "message": "Đã lưu, nhưng Muse chưa báo phiên sẵn sàng. Bấm «Kiểm tra lại» sau ít phút."}


@router.post("/accounts/{account_id}/{action}")
def account_action(account_id: str, action: Literal["renew", "quota", "on", "off", "remove"]) -> dict:
    if not account_id.removeprefix("acc_").isalnum():
        raise HTTPException(404, "Không có tài khoản này.")
    path = f"/admin/accounts/{account_id}"
    if action == "remove":
        _call("DELETE", path)
        return {"ok": True, "message": "Đã gỡ tài khoản Muse khỏi máy."}
    if action in ("on", "off"):
        _call("PATCH", path, json={"enabled": action == "on"})
        return {"ok": True, "message": "Đã bật tài khoản." if action == "on" else "Đã tạm tắt tài khoản."}
    if action == "quota":
        _call("GET", f"{path}/quota?refresh=1", timeout=TEST_TIMEOUT)
        return {"ok": True, "message": "Đã đọc hạn mức."}
    if _call("POST", f"{path}/renew", timeout=60).get("ok"):
        _call("POST", f"{path}/reset")
        return {"ok": True, "message": "Tài khoản còn dùng được."}
    label = next((a.get("label") or "" for a in _call("GET", "/admin/accounts")["data"] if a["id"] == account_id), "")
    if _relogin_from_profile(label):
        return {"ok": True, "message": "Phiên cũ hết hạn, em đã tự lấy lại cookie từ hồ sơ đăng nhập."}
    return {"ok": False, "message": "Phiên Muse đã hết. Anh đăng nhập lại ở mục bên dưới nhé."}


@router.post("/ask")
def ask(body: AskBody) -> dict:
    started = time.monotonic()
    data = _call("POST", "/v1/chat/completions", timeout=TEST_TIMEOUT, json={"model": TEST_MODEL, "messages": [{"role": "user", "content": body.text}]})
    answer = str((data.get("choices") or [{}])[0].get("message", {}).get("content") or "").strip()
    return {"ok": bool(answer), "answer": answer[:4000], "seconds": round(time.monotonic() - started, 1)}

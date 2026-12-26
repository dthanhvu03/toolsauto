"""Thẻ «Muse» trong màn «Kết nối AI»: quản lý dịch vụ muse2api chạy riêng ở /home/vu/muse2api.

Chỉ gọi API quản lý của nó trong máy. Khoá và cookie không bao giờ gửi ngược ra màn hình.
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Literal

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
EXPIRED = "Muse không nhận phiên đăng nhập này nữa. Anh dán cookie mới ở dưới."
WHY = {
    "no_account_available": "Chưa có tài khoản Muse nào dùng được.",
    "account_busy": "Tài khoản đang bận trả lời, thử lại sau ít phút.",
}


class AccountBody(BaseModel):
    label: str = Field(default="", max_length=60)
    cookies: str = Field(min_length=10, max_length=3_000_000)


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
        return {"running": False, "error": exc.detail, "accounts": [], "calls": 0, "errors": 0}
    return {"running": True, "error": None, "accounts": [_account(a) for a in accounts], "calls": stats["total"], "errors": stats["errors"]}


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
    return {"ok": False, "message": "Phiên Muse đã hết hoặc chưa sẵn sàng. Nếu vẫn vậy thì dán cookie mới."}


@router.post("/ask")
def ask(body: AskBody) -> dict:
    started = time.monotonic()
    data = _call("POST", "/v1/chat/completions", timeout=TEST_TIMEOUT, json={"model": TEST_MODEL, "messages": [{"role": "user", "content": body.text}]})
    answer = str((data.get("choices") or [{}])[0].get("message", {}).get("content") or "").strip()
    return {"ok": bool(answer), "answer": answer[:4000], "seconds": round(time.monotonic() - started, 1)}

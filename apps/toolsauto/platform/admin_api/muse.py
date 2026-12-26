"""Thẻ «Muse» trong màn «Kết nối AI»: quản lý dịch vụ muse2api chạy riêng ở /home/vu/muse2api.

Chỉ gọi API quản lý của nó trong máy. Khoá và cookie không bao giờ gửi ngược ra màn hình.
"""
from __future__ import annotations

import json
import logging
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
    cookies: str = Field(min_length=10, max_length=60_000)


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


def parse_cookies(raw: str) -> dict[str, str]:
    """Đọc dòng Cookie của trình duyệt hoặc JSON xuất từ tiện ích. Chỉ giữ cookie phiên Muse (``hatch_*``)."""
    text = raw.strip()
    try:
        if text[:1] in "[{":
            data = json.loads(text)
            pairs = data.items() if isinstance(data, dict) else [(c.get("name"), c.get("value")) for c in data]
        else:
            if text.lower().startswith("cookie:"):
                text = text[7:]
            pairs = [p.strip().partition("=")[::2] for p in text.split(";")]
    except (ValueError, AttributeError) as exc:
        raise HTTPException(422, "Không đọc được cookie anh dán. Dán nguyên dòng Cookie hoặc nguyên đoạn JSON.") from exc
    out = {str(k).strip(): str(v).strip() for k, v in pairs if k and v and str(k).strip().startswith("hatch_")}
    if missing := [n for n in NEEDED if not out.get(n)]:
        raise HTTPException(422, f"Thiếu cookie {', '.join(missing)}. Anh đăng nhập muse.ai rồi chép lại nhé.")
    return out


def _account(a: dict[str, Any]) -> dict[str, Any]:
    meta = a.get("meta") or {}
    quota = meta.get("quota") or {}
    cooling = a.get("status") == "cooling" and float(a.get("cooldown_until") or 0) > time.time()
    state = "off" if not a.get("enabled") else "invalid" if a.get("status") == "invalid" else "cooling" if cooling else "ok"
    return {
        "id": a["id"], "label": a.get("label") or "Tài khoản Muse", "state": state,
        "error": EXPIRED if state == "invalid" else str(a["last_error"])[:200] if a.get("last_error") else None,
        "last_used_at": int(a.get("last_used_at") or 0) or None, "renewed_at": int(meta.get("renewed_at") or 0) or None,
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
    cookies = parse_cookies(body.cookies)
    acc = _call("POST", "/admin/accounts", json={"label": body.label.strip(), "cookies": cookies})["account"]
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

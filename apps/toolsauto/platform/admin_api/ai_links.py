"""Màn «Kết nối AI» của /console: cổng AI (9Router) và cookie Gemini (PLAN-265 đợt 12)."""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import toolsauto.config as config
from toolsauto.core.ai.pipeline import AICaptionPipeline
from toolsauto.core.ai.runtime import pipeline
from toolsauto.core.observability.health import HealthService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ai-links")

KEY_COOKIES = ("__Secure-1PSID", "__Secure-1PSIDTS", "__Secure-3PSID", "SID", "HSID", "SSID", "APISID", "SAPISID")


class GatewayBody(BaseModel):
    enabled: bool = True
    base_url: str = Field(min_length=8, max_length=300, pattern=r"^https?://\S+$")
    model: str = Field(min_length=1, max_length=120)
    # Bỏ trống = giữ khoá đang lưu. Khoá không bao giờ gửi ngược ra màn hình.
    api_key: str = Field(default="", max_length=500)


def _gateway() -> dict[str, Any]:
    with pipeline._config_lock:
        now = {"enabled": pipeline.enabled, "base_url": pipeline.base_url, "model": pipeline.default_model, "has_key": bool(pipeline.api_key)}
    last = AICaptionPipeline.load_shared_runtime_state()
    return {**now, "last": {k: last.get(k) for k in ("provider", "model", "latency_ms", "fail_reason", "circuit_state", "ts")} if last else None}


def _gemini() -> dict[str, Any]:
    path = Path(config.GEMINI_COOKIES_FILE)
    out: dict[str, Any] = {"exists": path.is_file(), "valid": HealthService.get_gemini_health()["is_valid"],
                           "rejected": Path(config.GEMINI_COOKIES_INVALID_FLAG).exists(), "updated_at": None, "cookies": [], "error": None}
    if not out["exists"]:
        return out
    try:
        out["updated_at"] = int(path.stat().st_mtime)
        for c in json.loads(path.read_text(encoding="utf-8")):
            if c.get("name") in KEY_COOKIES:
                expiry = int(c.get("expiry") or 0)
                out["cookies"].append({"name": c["name"], "expires_at": expiry or None, "expired": 0 < expiry < time.time()})
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        logger.warning("[AI links] không đọc được file cookie Gemini: %s", type(exc).__name__)
        out["error"] = "File cookie bị hỏng, cần đăng nhập lại."
    return out


@router.get("")
def ai_links() -> dict:
    return {"gateway": _gateway(), "gemini": _gemini()}


@router.post("/gateway")
def save_gateway(body: GatewayBody) -> dict:
    path = Path(pipeline.CONFIG_PATH)
    data: dict[str, Any] = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            # Ghi đè lúc này là mất khoá và cổng dự phòng đang lưu.
            raise HTTPException(409, "File cấu hình cổng AI đang hỏng nên chưa lưu, để khỏi mất khoá cũ.") from exc
    data.update(enabled=body.enabled, base_url=body.base_url.strip(), default_model=body.model.strip())
    if body.api_key.strip():
        data["api_key"] = body.api_key.strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    if not pipeline.reload_config():
        raise HTTPException(500, "Đã lưu file nhưng web chưa nạp được cấu hình mới.")
    return {"ok": True, "message": "Đã lưu cổng AI."}


@router.post("/gateway/test")
def test_gateway(body: GatewayBody) -> dict:
    with pipeline._config_lock:
        saved = pipeline.api_key
    res = pipeline.test_connection(body.base_url.strip(), body.api_key.strip() or saved, body.model.strip())
    if res["ok"]:
        return {"ok": True, "message": f"Kết nối được sau {res['latency_ms']} ms, model {res['model']}."}
    return {"ok": False, "message": f"Không kết nối được: {str(res.get('fail_reason') or res.get('message'))[:300]}"}


@router.post("/gemini/login")
def gemini_login() -> dict:
    try:
        HealthService.start_gemini_login()
    except OSError as exc:
        raise HTTPException(500, f"Không mở được Chrome: {exc}") from exc
    return {"ok": True, "message": "Đã mở Chrome trên máy chủ, anh đăng nhập Google ở cửa sổ đó."}


@router.post("/gemini/clear")
def gemini_clear() -> dict:
    for path in (config.GEMINI_COOKIES_FILE, config.GEMINI_COOKIES_INVALID_FLAG):
        Path(path).unlink(missing_ok=True)
    return {"ok": True, "message": "Đã xoá cookie Gemini."}

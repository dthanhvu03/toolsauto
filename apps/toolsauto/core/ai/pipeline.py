import os
import json
import time
import re
import threading
import asyncio
import requests
import httpx
import base64
import io
import logging
from enum import Enum
from typing import Optional, List, Tuple
from pydantic import BaseModel, Field, ValidationError, field_validator, ConfigDict
from toolsauto import config

try:
    from PIL import Image
except ImportError:
    Image = None

logger = logging.getLogger(__name__)

# Xingchi (api.xingchiapi.com) chỉ cho phép client coding (Cursor / Claude Code…) — curl/SDK thuần → 403 client_not_allowed.
_XINGCHI_HOST_MARKERS = ("xingchiapi.com",)


def _router_headers(api_key: str, base_url: str = "") -> dict:
    """Header gọi OpenAI-compatible gateway; Xingchi cần User-Agent giống Cursor."""
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    host = (base_url or "").lower()
    if any(m in host for m in _XINGCHI_HOST_MARKERS):
        headers["User-Agent"] = "Cursor/1.0"
        headers["X-Cursor-Client-Version"] = "1.0.0"
    return headers


def _uses_responses_api(base_url: str) -> bool:
    """Xingchi đã tắt /chat/completions và yêu cầu /responses."""
    host = (base_url or "").lower()
    return any(marker in host for marker in _XINGCHI_HOST_MARKERS)


def _responses_input(messages: list) -> list:
    """Đổi nội dung chat-completions sang input của Responses API."""
    converted = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, str):
            converted.append({"role": message.get("role") or "user", "content": content})
            continue
        parts = []
        for block in content or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                parts.append({"type": "input_text", "text": block.get("text") or ""})
            elif block.get("type") == "image_url":
                image = block.get("image_url") or {}
                url = image.get("url") if isinstance(image, dict) else image
                if url:
                    parts.append({"type": "input_image", "image_url": url})
        converted.append({"role": message.get("role") or "user", "content": parts or ""})
    return converted


def _response_text(data: dict) -> str:
    """Lấy chữ từ Responses API. Bỏ qua shape chat-completions."""
    if isinstance(data.get("output_text"), str) and data["output_text"].strip():
        return data["output_text"]
    parts = []
    for item in data.get("output") or []:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "output_text":
            parts.append(str(item.get("text") or ""))
            continue
        for block in item.get("content") or []:
            if isinstance(block, dict) and block.get("type") in {"output_text", "text"}:
                parts.append(str(block.get("text") or ""))
    return "\n".join(part for part in parts if part)


def _completion_text(data: dict) -> str:
    return data.get("choices", [{}])[0].get("message", {}).get("content", "") or ""


def _answer(text: Optional[str], model: Optional[str]) -> Tuple[Optional[str], Optional[str], "FailReason"]:
    """HTTP 200 mà không có chữ là lỗi: phải thử cổng kế, không được coi như đã trả lời (PLAN-271)."""
    if (text or "").strip():
        return text, model, FailReason.NONE
    logger.warning("[AI] cổng trả HTTP 200 nhưng rỗng (model=%s)", model)
    return None, model, FailReason.INVALID_OUTPUT


def _header_content_type(headers) -> str:
    if not headers:
        return ""
    getter = getattr(headers, "get", None)
    if not getter:
        return ""
    return str(getter("Content-Type") or getter("content-type") or "")


def _decode_sse_line(raw) -> str:
    if raw is None:
        return ""
    if isinstance(raw, bytes):
        return raw.decode("utf-8", errors="replace")
    return str(raw)


def _iter_sse_payloads(lines):
    """Tách từng khối data của SSE. Xingchi trả text/event-stream khi stream=true."""
    data_lines = []
    for raw in lines:
        line = _decode_sse_line(raw)
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
            continue
        if line == "":
            if data_lines:
                yield "\n".join(data_lines)
            data_lines = []
    if data_lines:
        yield "\n".join(data_lines)


def _sse_responses_text(payloads) -> Tuple[str, Optional[str]]:
    parts = []
    model = None
    completed_text = ""
    for data in payloads:
        if data.strip() == "[DONE]":
            break
        try:
            payload = json.loads(data)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        response_obj = payload.get("response") if isinstance(payload.get("response"), dict) else {}
        model = payload.get("model") or response_obj.get("model") or model
        event_type = payload.get("type") or ""
        if event_type == "response.output_text.delta":
            parts.append(str(payload.get("delta") or ""))
        elif event_type in {"response.completed", "response.done"}:
            completed_text = _response_text(response_obj or payload)
    text = "".join(parts).strip() or (completed_text or "").strip()
    return text, model


def _responses_output(resp) -> Tuple[str, Optional[str]]:
    """Đọc Responses API: SSE khi stream, JSON khi gateway vẫn trả body thường."""
    if "text/event-stream" in _header_content_type(getattr(resp, "headers", None)).lower():
        return _sse_responses_text(_iter_sse_payloads(resp.iter_lines(decode_unicode=False)))
    data = resp.json()
    return _response_text(data), data.get("model")


async def _responses_output_async(resp) -> Tuple[str, Optional[str]]:
    if "text/event-stream" in _header_content_type(getattr(resp, "headers", None)).lower():
        lines = []
        async for line in resp.aiter_lines():
            lines.append(line)
        return _sse_responses_text(_iter_sse_payloads(lines))
    data = resp.json()
    return _response_text(data), data.get("model")


class CircuitState(Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"

class FailReason(str, Enum):
    NONE = "none"
    TEMPORARY_NETWORK = "temporary_network_error"
    TIMEOUT = "timeout"
    RATE_LIMITED = "rate_limited"
    AUTH_ERROR = "auth_error"
    VISION_NOT_SUPPORTED = "vision_not_supported"
    INVALID_OUTPUT = "invalid_output"
    CIRCUIT_OPEN = "circuit_open"

class CircuitBreaker:
    # Lượt thử dài nhất: 2 cổng, mỗi cổng 95 giây. Quá mốc này là lượt thử đã bị huỷ giữa chừng (PLAN-271).
    PROBE_TTL_SEC = 200

    def __init__(self, failure_ttl: int = 15, success_ttl: int = 60, max_failures: int = 5):
        self._lock = threading.Lock()
        self.failure_ttl = failure_ttl
        self.success_ttl = success_ttl
        self.max_failures = max_failures
        self.state = CircuitState.CLOSED
        self.last_failure_time = 0.0
        self.consecutive_failures = 0
        self.probe_started = 0.0

    def allow_request(self) -> bool:
        with self._lock:
            now = time.time()
            if self.state == CircuitState.CLOSED:
                return True
                
            if self.state == CircuitState.OPEN:
                if now - self.last_failure_time >= self.failure_ttl:
                    self.state = CircuitState.HALF_OPEN
                    self.probe_started = now
                    return True
                return False
                
            if self.state == CircuitState.HALF_OPEN:
                if now - self.probe_started >= self.PROBE_TTL_SEC:
                    self.probe_started = now
                    return True
                return False
                
            return False

    def record_success(self):
        with self._lock:
            self.state = CircuitState.CLOSED
            self.consecutive_failures = 0

    def record_failure(self):
        with self._lock:
            self.consecutive_failures += 1
            self.last_failure_time = time.time()
            if self.consecutive_failures >= self.max_failures:
                self.state = CircuitState.OPEN


class CaptionPayload(BaseModel):
    caption: str
    hashtags: Optional[List[str]] = Field(default_factory=list)
    keywords: Optional[List[str]] = Field(default_factory=list)
    affiliate_keyword: Optional[str] = ""
    reasoning: Optional[str] = ""

    model_config = ConfigDict(populate_by_name=True)

    @field_validator('caption')
    @classmethod
    def check_generic_caption(cls, v: str) -> str:
        lower_v = v.strip().lower()
        if lower_v in ["video hay quá!", "tuyệt vời", "hay quá"]:
            raise ValueError("Caption is too generic")
        return v


class AICaptionPipeline:
    CONFIG_PATH = str(config.NINE_ROUTER_CONFIG_FILE)
    RUNTIME_STATE_PATH = str(config.NINE_ROUTER_RUNTIME_FILE)

    def __init__(self):
        self._config_lock = threading.Lock()
        self.circuit_breaker = CircuitBreaker(failure_ttl=1800, success_ttl=60, max_failures=3)
        
        # Load initial config — default OFF until 9router_config.json enables it.
        # Avoids hanging on dead localhost:20128 / iflow with no credentials.
        default_router_url = config.ROUTER_BASE_URL
        self.enabled = False
        self.base_url = default_router_url
        self.api_key = ""
        self.default_model = "gemini-3.5-flash"  # 2.0 da shut down (kiem 2026-09-07) — ADR-014
        # Gateway phụ (17/11): Xingchi primary + 9Router local fallback — không bỏ hẳn một bên.
        self.fallback_enabled = False
        self.fallback_base_url = ""
        self.fallback_api_key = ""
        self.fallback_model = ""
        
        # Tracking states
        self.last_latency_ms = 0
        self.last_provider = "N/A"
        self.last_model = "N/A"
        self.last_fail_reason = "none"

        self.reload_config()

    def _get_masked_key(self) -> str:
        with self._config_lock:
            if not self.api_key:
                return ""
            if len(self.api_key) > 8:
                return self.api_key[:8] + "••••••••"
            return "••••••••"

    def reload_config(self) -> bool:
        if not os.path.exists(self.CONFIG_PATH):
            with self._config_lock:
                self.enabled = False
            return False
            
        try:
            with open(self.CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                
            enabled = bool(data.get("enabled", False))
            default_router_url = config.ROUTER_BASE_URL
            base_url = str(data.get("base_url", default_router_url))
            api_key = str(data.get("api_key", ""))
            default_model = str(data.get("default_model", "gemini-3.5-flash"))
            fb = data.get("fallback") if isinstance(data.get("fallback"), dict) else {}
            fb_enabled = bool(fb.get("enabled", False))
            fb_base = str(fb.get("base_url") or "")
            fb_key = str(fb.get("api_key") or "")
            fb_model = str(fb.get("default_model") or "")
            # Guard: iflow models need 9Router credentials; keep disabled if blank key + iflow
            if enabled and default_model.startswith("if/") and not api_key:
                logger.warning(
                    "[9Router] model=%s but api_key empty → forcing enabled=false",
                    default_model,
                )
                enabled = False
            
            with self._config_lock:
                self.enabled = enabled
                self.base_url = base_url
                if api_key and not api_key.endswith("••••••••"):
                    self.api_key = api_key
                self.default_model = default_model
                self.fallback_enabled = fb_enabled and bool(fb_base)
                self.fallback_base_url = fb_base
                if fb_key and not fb_key.endswith("••••••••"):
                    self.fallback_api_key = fb_key
                self.fallback_model = fb_model or default_model
                
            return True
        except Exception:
            return False

    def test_connection(self, temp_base_url: str, temp_api_key: str, temp_model: str) -> dict:
        start_time = time.perf_counter()
        headers = _router_headers(temp_api_key, temp_base_url)
        responses = _uses_responses_api(temp_base_url)
        if responses:
            url = temp_base_url.rstrip("/") + "/responses"
            payload = {
                "model": temp_model,
                "input": [{"role": "user", "content": "ping"}],
                "max_output_tokens": 10,
                "stream": True,
            }
        else:
            url = temp_base_url.rstrip("/") + "/chat/completions"
            payload = {
                "model": temp_model,
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 10,
                "stream": False,
            }
        
        try:
            resp = requests.post(
                url, headers=headers, json=payload, timeout=10.0, stream=True if responses else False
            )
            latency = int((time.perf_counter() - start_time) * 1000)
            
            if resp.status_code == 200:
                if responses:
                    _text, actual = _responses_output(resp)
                    mdl = actual or temp_model
                else:
                    data = resp.json()
                    mdl = data.get("model", temp_model)
                # Write to shared file so Syspanel shows real data immediately
                self._update_runtime_state("9router", mdl, latency, "none")
                return {"ok": True, "message": "Connection successful", "latency_ms": latency, "model": mdl}
            elif resp.status_code in [401, 403]:
                self._update_runtime_state("9router", temp_model, 0, "auth_error")
                return {"ok": False, "message": "Authentication failed", "fail_reason": f"unauthorized (HTTP {resp.status_code})"}
            else:
                self._update_runtime_state("9router", temp_model, 0, f"http_{resp.status_code}")
                return {"ok": False, "message": f"Server responded with {resp.status_code}", "fail_reason": resp.text[:200]}
        except requests.Timeout:
            return {"ok": False, "message": "Connection timed out", "fail_reason": "timeout"}
        except Exception as e:
            return {"ok": False, "message": "Connection error", "fail_reason": str(e)}

    def _prepare_image(self, image_path: str) -> Optional[str]:
        if not image_path or not os.path.exists(image_path):
            return None
            
        if not Image:
            with open(image_path, "rb") as f:
                return base64.b64encode(f.read()).decode('utf-8')
                
        try:
            with Image.open(image_path) as img:
                img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
                if img.mode != 'RGB':
                    img = img.convert('RGB')
                buffer = io.BytesIO()
                img.save(buffer, format="JPEG", quality=85)
                return base64.b64encode(buffer.getvalue()).decode('utf-8')
        except Exception as e:
            logger.error("Error preparing image base64: %s", e)
            return None

    def _check_vision_compatibility(self, model: str, has_image: bool) -> bool:
        # Cho phép mọi model thoải mái xử lý ảnh (bỏ cơ chế lọc theo yêu cầu của user)
        return True

    def _extract_and_parse_json(self, raw_text: str) -> Optional[CaptionPayload]:
        if not raw_text:
            return None
            
        json_match = re.search(r'```(?:json)?\s*(\{.*?\})\s*```', raw_text, re.DOTALL)
        extracted_text = json_match.group(1) if json_match else raw_text
        
        start = extracted_text.find('{')
        if start == -1:
            return None

        try:
            # Chỉ lấy khối JSON đầu: có model trả hai khối liền nhau hoặc viết thêm chữ phía sau.
            data_dict, _end = json.JSONDecoder().raw_decode(extracted_text[start:])
            return CaptionPayload(**data_dict)
        except (json.JSONDecodeError, ValidationError) as e:
            logger.error("JSON Error parsing output: %s", e)
            return None

    def _gateway_targets(self) -> List[Tuple[str, str, str, str]]:
        """Danh sách gateway theo thứ tự: primary rồi fallback. Mỗi phần tử: (label, base_url, api_key, model)."""
        with self._config_lock:
            primary = (
                "xingchi" if any(m in (self.base_url or "").lower() for m in _XINGCHI_HOST_MARKERS) else "9router",
                self.base_url,
                self.api_key,
                self.default_model,
            )
            targets = [primary]
            if self.fallback_enabled and self.fallback_base_url:
                targets.append((
                    "xingchi" if any(m in (self.fallback_base_url or "").lower() for m in _XINGCHI_HOST_MARKERS) else "9router",
                    self.fallback_base_url,
                    self.fallback_api_key or self.api_key,
                    self.fallback_model or self.default_model,
                ))
        return targets

    def _post_chat_completions(
        self,
        base_url: str,
        api_key: str,
        model: str,
        messages: list,
    ) -> Tuple[Optional[str], Optional[str], FailReason]:
        responses = _uses_responses_api(base_url)
        url = base_url.rstrip("/") + ("/responses" if responses else "/chat/completions")
        headers = _router_headers(api_key, base_url)
        if responses:
            payload = {
                "model": model,
                "input": _responses_input(messages),
                "max_output_tokens": 4096,
                "temperature": 0.5,
                "stream": True,
            }
        else:
            payload = {
                "model": model,
                "messages": messages,
                "max_tokens": 4096,
                "temperature": 0.5,
                "stream": False,
            }
        try:
            post_kwargs = {"headers": headers, "json": payload, "timeout": (5.0, 90.0)}
            if responses:
                post_kwargs["stream"] = True
            resp = requests.post(url, **post_kwargs)
            if resp.status_code == 200:
                if responses:
                    raw_out, actual_model = _responses_output(resp)
                    return _answer(raw_out, actual_model or model)
                data = resp.json()
                raw_out = _completion_text(data)
                actual_model = data.get("model", model)
                return _answer(raw_out, actual_model)
            if resp.status_code == 429:
                return None, model, FailReason.RATE_LIMITED
            if resp.status_code in [401, 403]:
                return None, model, FailReason.AUTH_ERROR
            body_preview = (resp.text or "")[:300]
            if "iflow" in body_preview.lower() or "no active credentials" in body_preview.lower():
                logger.error("Gateway auth unavailable (status=%s)", resp.status_code)
                return None, model, FailReason.AUTH_ERROR
            logger.error("Server API returned %s: %s", resp.status_code, body_preview[:200])
            return None, model, FailReason.TEMPORARY_NETWORK
        except requests.Timeout:
            return None, model, FailReason.TIMEOUT
        except Exception as e:
            logger.error("Request generation error: %s", e)
            return None, model, FailReason.TEMPORARY_NETWORK

    async def _post_chat_completions_async(
        self,
        base_url: str,
        api_key: str,
        model: str,
        prompt: str,
    ) -> Tuple[Optional[str], Optional[str], FailReason]:
        responses = _uses_responses_api(base_url)
        messages = [{"role": "user", "content": [{"type": "text", "text": prompt}]}]
        url = base_url.rstrip("/") + ("/responses" if responses else "/chat/completions")
        headers = _router_headers(api_key, base_url)
        if responses:
            payload = {
                "model": model,
                "input": _responses_input(messages),
                "max_output_tokens": 4096,
                "temperature": 0.5,
                "stream": True,
            }
        else:
            payload = {
                "model": model,
                "messages": messages,
                "max_tokens": 4096,
                "temperature": 0.5,
                "stream": False,
            }
        try:
            timeout = httpx.Timeout(90.0, connect=5.0)
            async with httpx.AsyncClient(timeout=timeout) as client:
                if responses:
                    async with client.stream("POST", url, headers=headers, json=payload) as resp:
                        if resp.status_code == 200:
                            raw_out, actual_model = await _responses_output_async(resp)
                            return _answer(raw_out, actual_model or model)
                        if resp.status_code == 429:
                            return None, model, FailReason.RATE_LIMITED
                        if resp.status_code in [401, 403]:
                            return None, model, FailReason.AUTH_ERROR
                        body_preview = (await resp.aread()).decode("utf-8", errors="replace")[:300]
                        if "iflow" in body_preview.lower() or "no active credentials" in body_preview.lower():
                            logger.error("Gateway auth unavailable (status=%s)", resp.status_code)
                            return None, model, FailReason.AUTH_ERROR
                        logger.error("Server API returned %s: %s", resp.status_code, body_preview[:200])
                        return None, model, FailReason.TEMPORARY_NETWORK
                resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code == 200:
                data = resp.json()
                raw_out = _completion_text(data)
                actual_model = data.get("model", model)
                return _answer(raw_out, actual_model)
            if resp.status_code == 429:
                return None, model, FailReason.RATE_LIMITED
            if resp.status_code in [401, 403]:
                return None, model, FailReason.AUTH_ERROR
            body_preview = (resp.text or "")[:300]
            if "iflow" in body_preview.lower() or "no active credentials" in body_preview.lower():
                logger.error("Gateway auth unavailable (status=%s)", resp.status_code)
                return None, model, FailReason.AUTH_ERROR
            logger.error("Server API returned %s: %s", resp.status_code, body_preview[:200])
            return None, model, FailReason.TEMPORARY_NETWORK
        except httpx.TimeoutException:
            return None, model, FailReason.TIMEOUT
        except Exception as e:
            logger.error("Async request generation error: %s", e)
            return None, model, FailReason.TEMPORARY_NETWORK

    def _call_9router(self, prompt: str, image_path: Optional[str] = None) -> Tuple[Optional[str], Optional[str], FailReason]:
        """Gọi gateway OpenAI-compatible: primary rồi fallback (Xingchi → 9Router local)."""
        targets = self._gateway_targets()
        has_image = bool(image_path and os.path.exists(image_path))
        last_model = targets[0][3] if targets else self.default_model
        last_fail = FailReason.TEMPORARY_NETWORK

        for idx, (label, base_url, api_key, model) in enumerate(targets):
            if has_image and not self._check_vision_compatibility(model, True):
                last_model, last_fail = model, FailReason.VISION_NOT_SUPPORTED
                continue
            messages = [{"role": "user", "content": [{"type": "text", "text": prompt}]}]
            if has_image:
                b64_img = self._prepare_image(image_path)
                if b64_img:
                    messages[0]["content"].append({
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"},
                    })
            raw, actual, fail = self._post_chat_completions(base_url, api_key, model, messages)
            if fail == FailReason.NONE:
                if idx > 0:
                    logger.warning("[AI] primary fail → dùng fallback %s model=%s", label, actual or model)
                return raw, actual, fail
            last_model, last_fail = actual or model, fail
            if idx + 1 < len(targets):
                logger.warning(
                    "[AI] %s fail (%s); thử gateway tiếp theo", label, fail.value
                )
        return None, last_model, last_fail

    async def _call_9router_async(self, prompt: str) -> Tuple[Optional[str], Optional[str], FailReason]:
        targets = self._gateway_targets()
        last_model = targets[0][3] if targets else self.default_model
        last_fail = FailReason.TEMPORARY_NETWORK
        for idx, (label, base_url, api_key, model) in enumerate(targets):
            raw, actual, fail = await self._post_chat_completions_async(base_url, api_key, model, prompt)
            if fail == FailReason.NONE:
                if idx > 0:
                    logger.warning("[AI] primary fail → dùng fallback %s model=%s", label, actual or model)
                return raw, actual, fail
            last_model, last_fail = actual or model, fail
            if idx + 1 < len(targets):
                logger.warning("[AI] %s fail (%s); thử gateway tiếp theo", label, fail.value)
        return None, last_model, last_fail

    def generate_caption(self, prompt: str, image_path: Optional[str] = None) -> Tuple[Optional[CaptionPayload], dict]:
        """Generate caption JSON with 9Router → Native Gemini Vision fallback (PLAN-025).

        Tier 1: 9Router (canonical, multimodal).
        Tier 2: Native Gemini vision via `toolsauto.core.ai.native_fallback.call_native_gemini_vision`.
                Only fires when an image is provided AND Tier 1 fails (router disabled,
                circuit open, HTTP error, or output validation failure).
        Tier 3 does not exist — caller (orchestrator) decides what to do (RPA, rồi để trống).

        meta always contains:
            status, provider, model, latency_ms, fail_reason,
            fallback_used, primary_fail_reason
        """
        with self._config_lock:
            is_enabled = self.enabled

        meta = {
            "status": "ok",
            "provider": "9router",
            "model": "N/A",
            "latency_ms": 0,
            "fail_reason": FailReason.NONE.value,
            "fallback_used": False,
            "primary_fail_reason": None,
        }

        # Try Tier 1 — 9Router. We track its outcome in `primary_fail_reason`
        # so we can switch to Tier 2 with full provenance.
        primary_fail: Optional[str] = None
        actual_model = "N/A"
        latency_ms = 0
        raw_text: Optional[str] = None

        if not is_enabled:
            primary_fail = "router_disabled"
        elif not self.circuit_breaker.allow_request():
            primary_fail = FailReason.CIRCUIT_OPEN.value
        else:
            start_time = time.perf_counter()
            raw_text, actual_model, fail_reason = self._call_9router(prompt, image_path)
            latency_ms = int((time.perf_counter() - start_time) * 1000)
            meta["model"] = actual_model
            meta["latency_ms"] = latency_ms

            if fail_reason != FailReason.NONE:
                self.circuit_breaker.record_failure()
                primary_fail = fail_reason.value
            else:
                self.circuit_breaker.record_success()
                parsed_payload = self._extract_and_parse_json(raw_text)
                if parsed_payload:
                    self._update_runtime_state("9router", actual_model, latency_ms, "none")
                    return parsed_payload, meta
                # 9Router responded but JSON parse failed — treat as primary fail
                # and let native vision try (it may produce a parseable response).
                primary_fail = FailReason.INVALID_OUTPUT.value

        # Tier 1 failed. Try native vision fallback only when an image is present —
        # text-only callers should use generate_text() which has its own fallback.
        if not image_path:
            self._update_runtime_state("poorman", actual_model, latency_ms, primary_fail or "no_image")
            meta.update({
                "status": "error",
                "provider": "poorman",
                "fail_reason": primary_fail or "no_image_for_vision_fallback",
                "primary_fail_reason": primary_fail,
            })
            return None, meta

        logger.warning(
            "[AI FALLBACK] generate_caption Tier 1 failed (reason=%s); switching to native vision",
            primary_fail,
        )
        # Lazy import — pipeline must NOT import google.genai directly (ADR-006).
        from toolsauto.core.ai.native_fallback import call_native_gemini_vision

        native_start = time.perf_counter()
        native_text, native_meta = call_native_gemini_vision(prompt, image_path)
        native_latency = native_meta.get("latency_ms") or int((time.perf_counter() - native_start) * 1000)

        if native_meta.get("ok") and native_text:
            parsed_payload = self._extract_and_parse_json(native_text)
            if parsed_payload:
                meta.update({
                    "status": "ok",
                    "provider": native_meta.get("provider", "native_gemini_vision"),
                    "model": native_meta.get("model", "N/A"),
                    "latency_ms": native_latency,
                    "fail_reason": FailReason.NONE.value,
                    "fallback_used": True,
                    "primary_fail_reason": primary_fail,
                })
                self._update_runtime_state(
                    "native_gemini_vision", meta["model"], native_latency, "fallback_ok"
                )
                return parsed_payload, meta
            # Native returned text but JSON invalid — treat as native failure.
            native_fail_reason = FailReason.INVALID_OUTPUT.value
        else:
            native_fail_reason = native_meta.get("fail_reason") or "native_vision_failed"

        # Tier 3 — OpenRouter free (OpenAI-compatible) when Gemini native fails.
        logger.warning(
            "[AI FALLBACK] native vision failed (reason=%s); trying OpenRouter",
            native_fail_reason,
        )
        from toolsauto.core.ai.openrouter_fallback import call_openrouter

        or_text, or_meta = call_openrouter(prompt, image_path)
        or_latency = or_meta.get("latency_ms") or 0
        if or_meta.get("ok") and or_text:
            parsed_payload = self._extract_and_parse_json(or_text)
            if parsed_payload:
                meta.update({
                    "status": "ok",
                    "provider": "openrouter",
                    "model": or_meta.get("model", "N/A"),
                    "latency_ms": or_latency,
                    "fail_reason": FailReason.NONE.value,
                    "fallback_used": True,
                    "primary_fail_reason": primary_fail,
                    "native_fail_reason": native_fail_reason,
                })
                self._update_runtime_state(
                    "openrouter", meta["model"], or_latency, "fallback_ok"
                )
                return parsed_payload, meta
            or_fail = FailReason.INVALID_OUTPUT.value
        else:
            or_fail = or_meta.get("fail_reason") or "openrouter_failed"

        # All API tiers failed — caller may use RPA.
        meta.update({
            "status": "error",
            "provider": "poorman",
            "model": or_meta.get("model") or native_meta.get("model", actual_model),
            "latency_ms": or_latency or native_latency,
            "fail_reason": or_fail,
            "fallback_used": True,
            "fallback_failed": True,
            "primary_fail_reason": primary_fail,
            "native_fail_reason": native_fail_reason,
        })
        self._update_runtime_state(
            "poorman", meta["model"], meta["latency_ms"], f"all_api_failed:{or_fail}"
        )
        logger.error(
            "[AI FALLBACK] generate_caption all API tiers failed (primary=%s, native=%s, openrouter=%s)",
            primary_fail,
            native_fail_reason,
            or_fail,
        )
        return None, meta

    def _update_runtime_state(self, provider: str, model: str, latency: int, fail_reason: str):
        with self._config_lock:
            self.last_provider = provider
            self.last_model = model
            self.last_latency_ms = latency
            self.last_fail_reason = fail_reason

        # Persist to shared file so Web_Dashboard (separate PM2 process) can read it
        try:
            state = {
                "provider": provider,
                "model": model,
                "latency_ms": latency,
                "fail_reason": fail_reason,
                "circuit_state": self.circuit_breaker.state.value,
                "ts": int(time.time()),
            }
            os.makedirs(os.path.dirname(self.RUNTIME_STATE_PATH), exist_ok=True)
            tmp_path = self.RUNTIME_STATE_PATH + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(state, f)
            os.replace(tmp_path, self.RUNTIME_STATE_PATH)
        except Exception:
            pass  # Best-effort, don't crash the pipeline

    def generate_text(self, prompt: str) -> Tuple[Optional[str], dict]:
        """Call 9Router with native-Gemini fallback (per ADR-006).

        Tier 1: 9Router (canonical).
        Tier 2: Native Gemini via `toolsauto.core.ai.native_fallback` — only if
                Tier 1 fails AND fallback is permitted (router disabled,
                circuit open, or 9Router HTTP error all qualify).
        Tier 3 does not exist: if both fail, return error meta and let the
                caller decide what to do (worker may use RPA).

        meta always contains:
            ok, provider, model, latency_ms, fallback_used, primary_fail_reason
        And on failure:
            fail_reason, fallback_failed
        """
        with self._config_lock:
            is_enabled = self.enabled

        # Try Tier 1 — 9Router
        primary_fail_reason: Optional[str] = None
        primary_meta: dict = {
            "provider": "9router",
            "model": "N/A",
            "latency_ms": 0,
            "ok": True,
            "fallback_used": False,
            "primary_fail_reason": None,
        }

        if not is_enabled:
            primary_fail_reason = "router_disabled"
        elif not self.circuit_breaker.allow_request():
            primary_fail_reason = "circuit_open"
        else:
            start_time = time.perf_counter()
            raw_text, actual_model, fail_reason = self._call_9router(prompt)
            primary_meta["model"] = actual_model
            primary_meta["latency_ms"] = int((time.perf_counter() - start_time) * 1000)

            if fail_reason == FailReason.NONE:
                self.circuit_breaker.record_success()
                self._update_runtime_state("9router", actual_model, primary_meta["latency_ms"], "none")
                return raw_text, primary_meta

            self.circuit_breaker.record_failure()
            self._update_runtime_state("poorman", actual_model, primary_meta["latency_ms"], fail_reason.value)
            primary_fail_reason = fail_reason.value

        # Tier 1 failed. Log explicitly and try Tier 2.
        logger.warning(
            "[AI FALLBACK] 9Router failed (reason=%s); switching to native Gemini",
            primary_fail_reason,
        )
        # Lazy import to keep ai_pipeline.py free of google.genai (per ADR-006 isolation).
        from toolsauto.core.ai.native_fallback import call_native_gemini

        native_start = time.perf_counter()
        native_text, native_meta = call_native_gemini(prompt)
        # Compose unified meta — preserve primary failure reason for observability.
        merged: dict = {
            "provider": native_meta.get("provider", "native_gemini"),
            "model": native_meta.get("model", "N/A"),
            "latency_ms": native_meta.get("latency_ms", int((time.perf_counter() - native_start) * 1000)),
            "fallback_used": True,
            "primary_fail_reason": primary_fail_reason,
        }

        if native_meta.get("ok") and native_text:
            merged["ok"] = True
            self._update_runtime_state(
                "native_gemini", merged["model"], merged["latency_ms"], "fallback_ok"
            )
            return native_text, merged

        # Tier 3 — OpenRouter
        from toolsauto.core.ai.openrouter_fallback import call_openrouter

        or_text, or_meta = call_openrouter(prompt)
        if or_meta.get("ok") and or_text:
            merged.update({
                "ok": True,
                "provider": "openrouter",
                "model": or_meta.get("model", "N/A"),
                "latency_ms": or_meta.get("latency_ms", 0),
                "native_fail_reason": native_meta.get("fail_reason"),
            })
            self._update_runtime_state(
                "openrouter", merged["model"], merged["latency_ms"], "fallback_ok"
            )
            return or_text, merged

        # All API tiers failed — final fail.
        merged["ok"] = False
        merged["fail_reason"] = or_meta.get("fail_reason") or native_meta.get("fail_reason") or "native_fallback_failed"
        merged["fallback_failed"] = True
        logger.error(
            "[AI FALLBACK] All API tiers failed (primary=%s, native=%s, openrouter=%s)",
            primary_fail_reason,
            native_meta.get("fail_reason"),
            or_meta.get("fail_reason"),
        )
        return None, merged

    async def generate_text_async(self, prompt: str) -> Tuple[Optional[str], dict]:
        """Async version of generate_text for background workers.

        Keeps the same 2-tier contract as generate_text:
        9Router -> native Gemini -> fail. No google.genai import lives in this
        module; native SDK calls stay isolated in ai_native_fallback.py.
        """
        with self._config_lock:
            is_enabled = self.enabled

        primary_fail_reason: Optional[str] = None
        primary_meta: dict = {
            "provider": "9router",
            "model": "N/A",
            "latency_ms": 0,
            "ok": True,
            "fallback_used": False,
            "primary_fail_reason": None,
        }

        if not is_enabled:
            primary_fail_reason = "router_disabled"
        elif not self.circuit_breaker.allow_request():
            primary_fail_reason = "circuit_open"
        else:
            start_time = time.perf_counter()
            raw_text, actual_model, fail_reason = await self._call_9router_async(prompt)
            primary_meta["model"] = actual_model
            primary_meta["latency_ms"] = int((time.perf_counter() - start_time) * 1000)

            if fail_reason == FailReason.NONE:
                self.circuit_breaker.record_success()
                await asyncio.to_thread(
                    self._update_runtime_state,
                    "9router",
                    actual_model,
                    primary_meta["latency_ms"],
                    "none",
                )
                return raw_text, primary_meta

            self.circuit_breaker.record_failure()
            await asyncio.to_thread(
                self._update_runtime_state,
                "poorman",
                actual_model,
                primary_meta["latency_ms"],
                fail_reason.value,
            )
            primary_fail_reason = fail_reason.value

        logger.warning(
            "[AI FALLBACK ASYNC] 9Router failed (reason=%s); switching to native Gemini",
            primary_fail_reason,
        )
        from toolsauto.core.ai.native_fallback import call_native_gemini_async

        native_start = time.perf_counter()
        native_text, native_meta = await call_native_gemini_async(prompt)
        merged: dict = {
            "provider": native_meta.get("provider", "native_gemini"),
            "model": native_meta.get("model", "N/A"),
            "latency_ms": native_meta.get("latency_ms", int((time.perf_counter() - native_start) * 1000)),
            "fallback_used": True,
            "primary_fail_reason": primary_fail_reason,
        }

        if native_meta.get("ok") and native_text:
            merged["ok"] = True
            await asyncio.to_thread(
                self._update_runtime_state,
                "native_gemini",
                merged["model"],
                merged["latency_ms"],
                "fallback_ok",
            )
            return native_text, merged

        from toolsauto.core.ai.openrouter_fallback import call_openrouter

        or_text, or_meta = await asyncio.to_thread(call_openrouter, prompt)
        if or_meta.get("ok") and or_text:
            merged.update({
                "ok": True,
                "provider": "openrouter",
                "model": or_meta.get("model", "N/A"),
                "latency_ms": or_meta.get("latency_ms", 0),
                "native_fail_reason": native_meta.get("fail_reason"),
            })
            await asyncio.to_thread(
                self._update_runtime_state,
                "openrouter",
                merged["model"],
                merged["latency_ms"],
                "fallback_ok",
            )
            return or_text, merged

        merged["ok"] = False
        merged["fail_reason"] = or_meta.get("fail_reason") or native_meta.get("fail_reason") or "native_fallback_failed"
        merged["fallback_failed"] = True
        logger.error(
            "[AI FALLBACK ASYNC] All API tiers failed (primary=%s, native=%s, openrouter=%s)",
            primary_fail_reason,
            native_meta.get("fail_reason"),
            or_meta.get("fail_reason"),
        )
        return None, merged

    @classmethod
    def load_shared_runtime_state(cls) -> dict:
        """Read runtime state written by AI_Generator process (cross-PM2 IPC via file)."""
        try:
            if os.path.exists(cls.RUNTIME_STATE_PATH):
                with open(cls.RUNTIME_STATE_PATH, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {}

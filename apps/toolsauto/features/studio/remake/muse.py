"""Gọi dịch vụ Muse trên máy (muse2api): tạo một đoạn video 5 giây, và đọc ảnh khi cổng AI chính hỏng (PLAN-285)."""
from __future__ import annotations

import base64
import logging
import time
from pathlib import Path

import requests

import toolsauto.config as config
from toolsauto.features.studio.contracts import StageError

logger = logging.getLogger(__name__)

CLIP_SEC = 5  # độ dài đã thử thật và Muse làm đúng
# muse2api cho mỗi tài khoản 5 phút (tối đa 7 nếu thẻ video đã hiện) rồi đổi sang tài khoản kia; thêm thời gian chờ
# tài khoản rảnh, mở trang và gửi ảnh. Phải thấp hơn ``taskqueue.STALE_AFTER_SEC``.
CLIP_TIMEOUT_SEC = 19 * 60
POLL_SEC = 5
_WAITING = ("queued", "running")


def _call(method: str, path: str, *, timeout: float = 30, **kw) -> requests.Response:
    try:
        key = Path(config.MUSE2API_KEY_FILE).read_text(encoding="utf-8").strip()
        r = requests.request(method, f"{config.MUSE2API_URL}{path}", timeout=timeout, headers={"Authorization": f"Bearer {key}"}, **kw)
    except OSError as exc:  # gồm cả lỗi nối mạng của requests
        raise StageError(f"không gọi được dịch vụ Muse ({type(exc).__name__})") from exc
    if r.status_code >= 400:
        raise StageError(f"Muse báo lỗi {r.status_code}: {_message(r)}")
    return r


def _message(r: requests.Response) -> str:
    try:
        return str((r.json().get("error") or {}).get("message") or "")[:200]
    except (ValueError, AttributeError):
        return ""


def _data_url(image: Path) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(image.read_bytes()).decode()


def read_image(prompt: str, image: Path) -> str:
    content = [{"type": "text", "text": prompt}, {"type": "image_url", "image_url": {"url": _data_url(image)}}]
    data = _call("POST", "/v1/chat/completions", timeout=150,
                 json={"model": "muse-chat", "messages": [{"role": "user", "content": content}]}).json()
    return str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "")


def make_clip(prompt: str, size: str, out: Path, first_frame: Path | None = None) -> None:
    """Tạo một đoạn rồi ghi ra ``out`` (ghi tạm rồi đổi tên: file đã có thì chắc chắn trọn vẹn)."""
    body = {"prompt": prompt, "size": size, "duration": CLIP_SEC}
    if first_frame is not None:
        body["image"] = _data_url(first_frame)
    task_id = _call("POST", "/v1/videos", json=body).json()["id"]
    deadline = time.monotonic() + CLIP_TIMEOUT_SEC
    state: dict = {"status": "queued"}
    try:
        while time.monotonic() < deadline:
            state = _call("GET", f"/v1/videos/{task_id}").json()
            if state["status"] not in _WAITING:
                break
            time.sleep(POLL_SEC)
    finally:
        if state["status"] in _WAITING:  # bỏ ngang thì nhả tài khoản, không để nó chờ tiếp vô ích
            try:
                _call("POST", f"/admin/tasks/{task_id}/cancel")
            except StageError as exc:
                logger.warning("[STUDIO] không huỷ được việc Muse %s: %s", task_id, exc)
    url = (state.get("result") or {}).get("url")
    if not url:
        raise StageError("Muse không trả video: " + str((state.get("error") or {}).get("message") or f"quá {CLIP_TIMEOUT_SEC // 60} phút chưa xong")[:200])
    part = out.with_suffix(".part")
    part.write_bytes(_call("GET", f"/v1/media/{url.rsplit('/', 1)[-1]}", timeout=120).content)
    part.replace(out)

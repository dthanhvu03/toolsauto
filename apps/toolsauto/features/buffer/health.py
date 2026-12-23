"""Tình trạng từng key Buffer cho trang Key Buffer: trang mất kết nối, key bị khoá, sắp hết lượt, bài hỏng.

Maintenance gọi ``refresh`` định kỳ, nút «Kiểm tra lại» trên web gọi ``refresh(force=True)``. Mỗi key tốn một request.
Kết quả nằm trong file để Web đọc mà không phải gọi Buffer. File chỉ có mã băm của key, không có key.
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

from toolsauto.config import RUNTIME_CONFIG_DIR
from toolsauto.features.buffer import key_registry
from toolsauto.core.database.models import Job
from toolsauto.features.buffer import cooldown_store, send_guard
from toolsauto.features.buffer.channel_sync import scanned_channels
from toolsauto.features.buffer.client import BufferClient, BufferError
from toolsauto.features.buffer.queue_job import PUBLISH_ERROR_PREFIX, channel_failing
from toolsauto.features.buffer.when import format_ict

logger = logging.getLogger(__name__)

PATH: Path = RUNTIME_CONFIG_DIR / "buffer_health.json"
CHECK_SEC = 6 * 60 * 60
CHECK_BROKEN_SEC = 3 * 60 * 60
FORCE_GAP_SEC = 30  # bấm liên tục không đốt lượt gọi
LOW_QUOTA_RATIO = 0.20
_SERVICE = {"facebook": "Facebook", "tiktok": "TikTok", "instagram": "Instagram", "youtube": "YouTube"}


def _read() -> dict:
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(kid: str, entry: dict) -> None:
    """Đọc lại ngay trước khi ghi: Maintenance và Web cùng ghi file này."""
    data = _read()
    data[kid] = entry
    try:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PATH.with_name(f"{PATH.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, PATH)
    except OSError as exc:
        logger.warning("[Buffer] Không ghi được file tình trạng key: %s", exc)


def _channel_ids(kid: str) -> list[str]:
    from toolsauto.features.buffer.manager import _read_channels_file

    entry = _read_channels_file().get(kid)
    rows = entry.get("channels") if isinstance(entry, dict) else None
    return [str(c["id"]) for c in rows or [] if isinstance(c, dict) and c.get("id")]


def refresh(*, force: bool = False, now: float | None = None) -> int:
    """Hỏi Buffer tình trạng các trang của từng key đang bật. Trả số key đã hỏi được."""
    moment = time.time() if now is None else float(now)
    stored = _read()
    done = 0
    for row in key_registry.enabled_buffer_rows():
        secret = row["secret"]
        kid = cooldown_store.key_id(secret)
        old = stored.get(kid) if isinstance(stored.get(kid), dict) else {}
        broken = bool(old.get("error") or any((old.get("disconnected") or {}).values()))
        gap = FORCE_GAP_SEC if force else CHECK_BROKEN_SEC if broken else CHECK_SEC
        if moment - float(old.get("tried_at") or 0) < gap:
            continue
        ids = _channel_ids(kid)
        client = BufferClient(secret)
        if not ids or client.cooldown_remaining() > 0:
            continue
        entry = {**old, "tried_at": moment}
        try:
            states = client.channel_disconnected(ids)
            limit, remaining = client.budget()
            entry.update(checked_at=moment, error=None, disconnected=states, limit=limit, remaining=remaining)
            done += 1
        except BufferError as exc:
            if exc.status_code == 401:
                entry.update(checked_at=moment, error="unauthorized")
            logger.warning("[Buffer] Không kiểm tra được key slot %s: %s", row.get("slot"), exc)
        _save(kid, entry)
    return done


def _last_failure(db, channel_id: str) -> tuple[int, str] | None:
    """(giờ hẹn, lý do) của bài hỏng gần nhất lúc đăng."""
    row = (
        db.query(Job.schedule_ts, Job.last_error)
        .filter(
            Job.platform == "buffer",
            Job.target_page == channel_id,
            Job.last_error.like(f"{PUBLISH_ERROR_PREFIX}:%"),
        )
        .order_by(Job.schedule_ts.desc(), Job.id.desc())
        .first()
    )
    return (int(row[0] or 0), row[1][len(PUBLISH_ERROR_PREFIX) + 2:]) if row else None


def _channel_notice(db, channel: dict, entry: dict) -> dict | None:
    cid, name = str(channel.get("id") or ""), channel.get("name") or "Trang"
    service = _SERVICE.get(str(channel.get("service") or "").lower(), "mạng xã hội")
    state = (entry.get("disconnected") or {}).get(cid)
    if state:
        return {"level": "error", "text": f"{name}: mất kết nối {service}, bài hẹn sẽ hỏng. Vào Buffer bấm Reconnect ở trang này."}
    if not cid:
        return None
    if not channel_failing(db, cid):
        paused = send_guard.block_reason(db, cid)
        return {"level": "warn", "text": f"{name}: {paused}"} if paused else None
    failure = _last_failure(db, cid)
    if state is False and failure and float(entry.get("checked_at") or 0) > failure[0]:
        return {"level": "warn", "text": f"{name}: đã kết nối. Trước đó hỏng liên tiếp nên bot chờ bài kế tiếp lên được rồi mới xếp thêm."}
    reason = f" Lỗi gần nhất: {failure[1]}" if failure else ""
    return {"level": "error", "text": f"{name}: hỏng liên tiếp, bot đang tạm ngừng xếp bài.{reason}"}


def overview(db) -> dict[int, dict]:
    """Thông báo theo slot, đọc từ file và DB, không gọi Buffer."""
    stored = _read()
    channels: dict[int, list[dict]] = {}
    for channel in scanned_channels():  # key_registry.board() không có mã trang
        channels.setdefault(channel["slot"], []).append(channel)
    out: dict[int, dict] = {}
    for row in key_registry.enabled_buffer_rows():
        slot = row.get("slot")
        entry = stored.get(cooldown_store.key_id(row["secret"]))
        entry = entry if isinstance(entry, dict) else {}
        notices: list[dict] = []
        if entry.get("error") == "unauthorized":
            notices.append({"level": "error", "text": "Buffer từ chối key này. Lấy key mới ở Buffer rồi bấm Đổi key."})
        until = cooldown_store.until(row["secret"])
        locked = until > time.time()
        if locked:
            notices.append({"level": "error", "text": f"Hết lượt gọi, Buffer khoá key tới {format_ict(int(until))}. Trong lúc này bot không xếp được bài mới."})
        for channel in channels.get(slot) or []:
            notice = _channel_notice(db, channel, entry)
            if notice:
                notices.append(notice)
        limit, remaining = entry.get("limit"), entry.get("remaining")
        if not locked and limit and remaining is not None and remaining <= limit * LOW_QUOTA_RATIO:
            notices.append({"level": "warn", "text": f"Sắp hết lượt gọi Buffer: còn {remaining}/{limit}."})
        out[slot] = {
            "notices": notices,
            "checked_at": entry.get("checked_at"),
            "quota": None if locked or not limit or remaining is None else {"limit": limit, "remaining": remaining},
        }
    return out

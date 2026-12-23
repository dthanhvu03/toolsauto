"""Sổ key tập trung.

Đợt này chỉ nhóm Buffer. File chứa secret, quyền 600, không ghi secret ra log.
Kênh và cooldown vẫn nhận diện bằng key_id (SHA-256 rút gọn), không bằng vị trí dòng.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from toolsauto.config import RUNTIME_CONFIG_DIR
from toolsauto.features.buffer.cooldown_store import key_id

PATH: Path = RUNTIME_CONFIG_DIR / "key_registry.json"


def mask_key(key: str) -> str:
    clean = (key or "").strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return f"····{clean[-4:]}"
    return f"{clean[:4]}····{clean[-4:]}"


def load() -> dict:
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"version": 1, "keys": []}
    if not isinstance(data, dict):
        return {"version": 1, "keys": []}
    keys = data.get("keys")
    if not isinstance(keys, list):
        data["keys"] = []
    return data


def save(data: dict) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_name(f"{PATH.name}.{os.getpid()}.tmp")
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, PATH)
    os.chmod(PATH, 0o600)


def buffer_secrets() -> list[str] | None:
    """Secret các key Buffer đang bật, theo slot.

    None khi chưa có sổ hoặc file không đọc được — caller giữ đường .env.
    Sổ đọc được nhưng không còn key bật thì trả danh sách rỗng.
    """
    if not PATH.is_file():
        return None
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("keys"), list):
        return None
    rows = _buffer_rows(data)
    return [row["secret"] for row in rows if row.get("enabled", True) and row.get("secret")]


def board() -> list[dict]:
    """Dòng cho giao diện: không có secret."""
    if not PATH.is_file():
        return []
    channels = _channels_by_key()
    out = []
    for row in _buffer_rows(load()):
        kid = row.get("key_id") or ""
        out.append({
            "slot": row.get("slot"),
            "label": row.get("label") or "",
            "mask": mask_key(row.get("secret") or ""),
            "enabled": bool(row.get("enabled", True)),
            "channels": channels.get(kid, []),
            "sources": list(row.get("sources") or []),
        })
    return out


def ensure_buffer_seeded() -> None:
    """Chép key đang chạy trong .env vào sổ, giữ thứ tự slot. Sổ đã có dòng Buffer thì không đụng."""
    if PATH.is_file() and _buffer_rows(load()):
        return
    secrets = _env_buffer_keys()
    if not secrets:
        return
    data = load()
    channels = _channels_by_key()
    for index, secret in enumerate(secrets, 1):
        kid = key_id(secret)
        names = channels.get(kid) or []
        label = names[0]["name"] if names else f"Tài khoản {index}"
        data["keys"].append(_new_row(index, label, secret))
    save(data)


def add_buffer_key(label: str, secret: str) -> tuple[dict, str]:
    """Thêm key vào slot kế tiếp. Key đã có thì trả đúng slot cũ, không tạo số mới."""
    ensure_buffer_seeded()
    clean = (secret or "").strip()
    if len(clean) < 8:
        raise ValueError("Key quá ngắn.")
    data = load()
    for row in _buffer_rows(data):
        if row.get("secret") == clean:
            return _public(row), "exists"
    slot = max((int(row.get("slot") or 0) for row in _buffer_rows(data)), default=0) + 1
    name = (label or "").strip()[:80] or f"Tài khoản {slot}"
    row = _new_row(slot, name, clean)
    data.setdefault("keys", []).append(row)
    save(data)
    return _public(row), "created"


def replace_buffer_key(slot: int, secret: str) -> dict:
    """Đổi secret của một slot. Số slot và nguồn đã gắn giữ nguyên. key_id tính lại."""
    clean = (secret or "").strip()
    if len(clean) < 8:
        raise ValueError("Key quá ngắn.")
    data = load()
    target = None
    for row in _buffer_rows(data):
        if int(row.get("slot") or 0) == int(slot):
            target = row
            break
    if target is None:
        raise KeyError(slot)
    for row in _buffer_rows(data):
        if row.get("secret") == clean and int(row.get("slot") or 0) != int(slot):
            raise ValueError(f"Key này đang là slot {row.get('slot')}.")
    target["secret"] = clean
    target["key_id"] = key_id(clean)
    save(data)
    return _public(target)


def enabled_buffer_rows() -> list[dict]:
    """Dòng Buffer đang bật (có secret), theo slot. Dùng nội bộ — không đưa ra giao diện."""
    return [row for row in _buffer_rows(load()) if row.get("enabled", True) and row.get("secret")]


def rename_buffer_key(slot: int, label: str) -> dict:
    """Đổi tên hiển thị của một slot. Key, số slot, nguồn giữ nguyên."""
    name = (label or "").strip()[:80]
    if not name:
        raise ValueError("Tên không được để trống.")
    data = load()
    for row in _buffer_rows(data):
        if int(row.get("slot") or 0) == int(slot):
            row["label"] = name
            save(data)
            return _public(row)
    raise KeyError(slot)


def _new_row(slot: int, label: str, secret: str) -> dict:
    return {
        "id": f"buffer:{slot}",
        "service": "buffer",
        "slot": slot,
        "label": label,
        "enabled": True,
        "key_id": key_id(secret),
        "secret": secret,
        "sources": [],
    }


def _public(row: dict) -> dict:
    return {
        "slot": row.get("slot"),
        "label": row.get("label") or "",
        "mask": mask_key(row.get("secret") or ""),
    }


def _buffer_rows(data: dict) -> list[dict]:
    rows = [row for row in data.get("keys") or [] if isinstance(row, dict) and row.get("service") == "buffer"]
    return sorted(rows, key=lambda row: int(row.get("slot") or 0))


def _env_buffer_keys() -> list[str]:
    from toolsauto.features.buffer.manager import parse_api_keys
    import toolsauto.config as config

    keys: list[str] = []
    raw = os.getenv("BUFFER_API_KEYS", "")
    if raw:
        keys.extend(parse_api_keys(raw))
    single = (getattr(config, "BUFFER_API_KEY", None) or os.getenv("BUFFER_API_KEY", "") or "").strip()
    for item in parse_api_keys(single):
        if item not in keys:
            keys.append(item)
    return keys


def _channels_by_key() -> dict[str, list[dict[str, str]]]:
    from toolsauto.features.buffer.manager import CHANNELS_FILE

    try:
        stored = json.loads(CHANNELS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(stored, dict):
        return {}
    out: dict[str, list[dict[str, str]]] = {}
    for kid, entry in stored.items():
        if not isinstance(entry, dict):
            continue
        named = []
        for channel in entry.get("channels") or []:
            if not isinstance(channel, dict) or not channel.get("name"):
                continue
            named.append({
                "name": str(channel.get("name")),
                "service": str(channel.get("service") or ""),
            })
        out[str(kid)] = named
    return out

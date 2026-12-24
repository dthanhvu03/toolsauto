"""Đọc log từng tiến trình cho màn Nhật ký của /console (PLAN-265 đợt 12). Chỉ đọc file, không chạy lệnh máy."""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from toolsauto.core.observability.log_service import LogService
from toolsauto.core.pm2_apps import APP_INFO

router = APIRouter()

TAIL_BYTES = 1_500_000
MAX_DETAIL_LINES = 40
PROBLEMS = {"ERROR", "CRITICAL", "WARNING"}

_LEVEL = re.compile(r"^(?:\[(DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL)\]|(DEBUG|INFO|WARNING|WARN|ERROR|CRITICAL):)\s*", re.IGNORECASE)
_VARYING = re.compile(r"\b(?=[0-9a-zA-Z_-]*\d)[0-9a-zA-Z_-]{6,}\b|\d+")
_SECRETS = (
    (re.compile(r"(?<=bot)\d{6,}:[\w-]{20,}"), "•••"),
    (re.compile(r"(?i)\b(bearer\s+)[\w.~+/=-]{8,}"), r"\1•••"),
    (re.compile(r"(?i)((?:api[_-]?key|token|secret|password|passwd|cookie)[\"']?\s*[=:]\s*[\"']?)[^\s\"'&,;}]{6,}"), r"\1•••"),
    (re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"), "•••"),
)


def mask(text: str) -> str:
    """Che khoá, token, mật khẩu lẫn trong log trước khi đưa ra màn hình."""
    for pattern, put in _SECRETS:
        text = pattern.sub(put, text)
    return text


def _tail(path: Path) -> list[str]:
    try:
        with path.open("rb") as f:
            size = f.seek(0, os.SEEK_END)
            f.seek(max(0, size - TAIL_BYTES))
            data = f.read()
    except OSError:
        return []
    lines = data.decode("utf-8", errors="replace").splitlines()
    return lines[1:] if size > TAIL_BYTES else lines  # dòng đầu có thể bị cắt giữa chừng


def entries(lines: list[str]) -> list[dict[str, Any]]:
    """Gộp dòng nối (traceback, thân nhiều dòng) vào dòng có mức đứng trước nó."""
    out: list[dict[str, Any]] = []
    for raw in lines:
        line = raw.rstrip()
        if not line.strip():
            continue
        hit = _LEVEL.match(line)
        if hit:
            level = (hit[1] or hit[2]).upper()
            out.append({"level": "WARNING" if level == "WARN" else level, "text": line[hit.end():], "detail": []})
        elif line.startswith("Traceback "):
            if out and out[-1]["level"] in PROBLEMS and not out[-1]["detail"]:
                out[-1]["detail"].append(line)  # traceback của chính dòng lỗi vừa ghi
            else:
                out.append({"level": "ERROR", "text": line, "detail": []})
        elif out and (line[0].isspace() or out[-1]["text"].startswith("Traceback ") or out[-1]["detail"]):
            out[-1]["detail"].append(line)
        else:
            out.append({"level": "", "text": line, "detail": []})
    return out


def grouped(rows: list[dict[str, Any]], anywhere: bool) -> list[dict[str, Any]]:
    """Mới nhất trước. Dòng chỉ khác số / mã được gộp thành một, kèm số lần (``anywhere``: gộp cả khi không liền nhau)."""
    out: list[dict[str, Any]] = []
    seen: dict[tuple[str, str], dict[str, Any]] = {}
    for row in reversed(rows):
        key = (row["level"], _VARYING.sub("#", row["text"]))
        old = seen.get(key) if anywhere else (out[-1] if out and out[-1]["key"] == key else None)
        if old:
            old["count"] += 1
            continue
        item = {"key": key, "level": row["level"], "text": mask(row["text"][:600]), "count": 1,
                "detail": mask("\n".join(row["detail"][-MAX_DETAIL_LINES:]))}
        seen[key] = item
        out.append(item)
    return [{k: v for k, v in item.items() if k != "key"} for item in out]


@router.get("/process-log")
def process_log(
    name: str = Query(""),
    view: str = Query("problems", pattern="^(problems|out|error)$"),
    q: str = Query("", max_length=100),
    limit: int = Query(100, ge=10, le=300),
) -> dict:
    apps = [{"name": n, "label": APP_INFO.get(n, {}).get("label") or n} for n in LogService.PM2_LOG_MAP]
    name = name or "Maintenance"
    files = LogService.PM2_LOG_MAP.get(name)
    if files is None:
        raise HTTPException(404, f"Không có tiến trình «{name}».")
    rows: list[dict[str, Any]] = []
    updated = None
    for kind in ("error", "out") if view == "problems" else (view,):
        path = LogService.get_log_path(files[kind])
        rows += entries(_tail(path))
        try:
            updated = max(updated or 0, int(path.stat().st_mtime))
        except OSError:
            continue
    if view == "problems":
        rows = [r for r in rows if r["level"] in PROBLEMS]
    want = q.strip().lower()
    if want:
        rows = [r for r in rows if want in r["text"].lower() or any(want in d.lower() for d in r["detail"])]
    found = grouped(rows, anywhere=view == "problems")
    return {"apps": apps, "name": name, "updated_at": updated, "total": len(found), "items": found[:limit]}

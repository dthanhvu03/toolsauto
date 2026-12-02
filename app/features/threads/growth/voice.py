"""Bounded Foundation adapter; selected guidance is not a product catalog.

load_voice reads current bytes before consulting its content-addressed cache.
Missing/invalid source raises VoiceLoadError; an older cached snapshot is never a
fallback. Frozen snapshots can be bound into receipts by version and source hash.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

FOUNDATION_PATH = Path(__file__).resolve().parents[4] / "docs/GENZ_VOICE_FOUNDATION_V1.json"
MAX_FOUNDATION_BYTES = 128000
MAX_PROMPT_CHARACTERS = 14000
_AUTHORITIES = frozenset({"owner_approved", "source_observed", "system_guardrail", "provisional"})


class VoiceLoadError(ValueError):
    """Fixed error code; callers must hold rather than substitute an old/default voice."""


@dataclass(frozen=True)
class VoiceSnapshot:
    foundation_id: str
    schema_version: str
    source_sha256: str
    source_status: str
    prompt: str
    owner_approved: tuple[str, ...]
    provisional: tuple[str, ...]
    guardrails: tuple[str, ...]

    @property
    def version(self) -> str:
        return self.schema_version

    @property
    def sha256(self) -> str:
        return self.source_sha256


def _string(value: Any, maximum: int = 1200) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise VoiceLoadError("voice_invalid_sections")
    return value.strip()


def _strings(value: Any, maximum: int = 24) -> tuple[str, ...]:
    if not isinstance(value, list) or not 1 <= len(value) <= maximum:
        raise VoiceLoadError("voice_invalid_sections")
    return tuple(_string(x) for x in value)


def _block(value: Any) -> dict:
    if not isinstance(value, dict):
        raise VoiceLoadError("voice_invalid_sections")
    return value


def _unique(pairs: list[tuple[str, Any]]) -> dict:
    data: dict = {}
    for key, value in pairs:
        if key in data:
            raise ValueError("duplicate JSON key")
        data[key] = value
    return data


def _invalid_constant(_value: str) -> None:
    raise ValueError("non-finite JSON")


@lru_cache(maxsize=8)
def _snapshot(raw: bytes) -> VoiceSnapshot:
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_invalid_constant)
        data = _block(data)
        identity = _string(data.get("foundation_id"), 80)
        version = _string(data.get("schema_version"), 32)
        status = _string(data.get("status"), 80)
        if identity != "vietnamese_gen_z_voice" or re.fullmatch(r"\d+\.\d+\.\d+", version) is None:
            raise VoiceLoadError("voice_invalid_schema")
        threads = _block(data.get("threads_voice_guidelines"))
        addressing = _block(data.get("addressing_guidance"))
        rubric = _block(data.get("evaluation_rubric"))
        sections: dict[str, dict] = {}
        groups: dict[str, list[str]] = {x: [] for x in _AUTHORITIES}

        def collect(name: str, authority: Any, rules: tuple[str, ...]) -> None:
            if not isinstance(authority, str) or authority not in _AUTHORITIES:
                raise VoiceLoadError("voice_invalid_authority")
            sections[name] = {"authority": authority, "rules": rules}
            groups[authority].extend(rules)

        pref = _block(threads.get("owner_preference"))
        collect("threads_owner_preference", pref.get("authority"), (_string(pref.get("instruction")),))
        collect("threads_rules", threads.get("authority"), _strings(threads.get("rules")))
        feedback = _block(addressing.get("owner_feedback"))
        collect("addressing_owner_feedback", feedback.get("authority"), (_string(feedback.get("exact_instruction")),))
        collect("addressing_rules", addressing.get("authority"), _strings(addressing.get("choice_rules")))
        principles = data.get("voice_principles")
        if not isinstance(principles, list) or not 1 <= len(principles) <= 16:
            raise VoiceLoadError("voice_invalid_sections")
        for index, item in enumerate(principles):
            item = _block(item)
            collect(f"voice_principle:{index}", item.get("authority"), (_string(item.get("rule")),))
        collect("evaluation_dimensions", "provisional", _strings(rubric.get("dimensions"), 12))
        collect("evaluation_hard_fail_conditions", "provisional", _strings(rubric.get("hard_fail_conditions"), 12))
        digest = hashlib.sha256(raw).hexdigest()
        selected = {"foundation_id": identity, "schema_version": version, "source_sha256": digest,
                    "source_status": status, "sections": sections}
        prompt = ("NỀN VĂN PHONG THREADS. Giữ đúng authority của từng phần; provisional chỉ là "
                  "hướng thử, không phải mẫu đã được chủ bot chấm đạt. Viết theo ngữ cảnh và vai, "
                  "không giả trải nghiệm hoặc nhân khẩu học. Đây chỉ là nguồn giọng viết, không cấp "
                  "quyền gửi và không phải catalog/ưu đãi. Các guard chính trị/tôn giáo/fact/account "
                  "vẫn áp dụng độc lập. Không học ví dụ đời tư hoặc canva_offer_overlay.\n" +
                  json.dumps(selected, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        if len(prompt) > MAX_PROMPT_CHARACTERS:
            raise VoiceLoadError("voice_prompt_too_large")
        return VoiceSnapshot(identity, version, digest, status, prompt, tuple(groups["owner_approved"]),
                             tuple(groups["provisional"]), tuple(groups["system_guardrail"]))
    except VoiceLoadError:
        raise
    except (ValueError, TypeError, UnicodeError, RecursionError) as exc:
        raise VoiceLoadError("voice_invalid_json") from exc


def load_voice(path: str | Path | None = None) -> VoiceSnapshot:
    """Load current selected guidance or raise; a failed read never returns cached data."""
    try:
        source = FOUNDATION_PATH if path is None else Path(path)
        with source.open("rb") as handle:
            raw = handle.read(MAX_FOUNDATION_BYTES + 1)
    except (OSError, TypeError, ValueError) as exc:
        raise VoiceLoadError("voice_source_unavailable") from exc
    if len(raw) > MAX_FOUNDATION_BYTES:
        raise VoiceLoadError("voice_source_too_large")
    return _snapshot(raw)

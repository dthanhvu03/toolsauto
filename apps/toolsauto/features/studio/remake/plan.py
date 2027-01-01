"""Hàm thuần của bước ``remake``: chia đoạn theo nhịp video mẫu và viết lời mô tả cho Muse (PLAN-285)."""
from __future__ import annotations

import json
import re

from toolsauto.features.studio.remake.muse import CLIP_SEC

MAX_SEC = 30.0  # mỗi 5 giây là một lượt tạo, mỗi lượt khoảng 2 phút và tốn hạn mức tuần của Muse
MIN_SCENE_SEC = 1.5  # cảnh ngắn hơn thì gộp vào cảnh trước

# Nhân vật luôn là người mới do AI tạo. Chỉ nhận mã trong danh sách, không nhận mô tả người tự gõ.
CHARACTERS = {
    "nu-toc-ngan": ("Nữ, khoảng 30 tuổi, tóc ngắn", "a fictional Vietnamese woman in her early thirties with a short wavy bob haircut"),
    "nu-toc-dai": ("Nữ, khoảng 28 tuổi, tóc dài", "a fictional Vietnamese woman in her late twenties with long straight dark hair tied back"),
    "nam-tre": ("Nam, khoảng 30 tuổi", "a fictional Vietnamese man in his early thirties with short neat black hair"),
    "nam-trung-nien": ("Nam, khoảng 45 tuổi", "a fictional Vietnamese man in his mid forties with short greying hair and glasses"),
}
OUTFITS = {
    "len-jean": ("Áo len, quần jean", "a loose sage-green knit sweater over a white t-shirt and wide-leg blue jeans"),
    "so-mi": ("Áo sơ mi, quần tây", "a light blue button-up shirt and navy straight trousers"),
    "thun-kaki": ("Áo thun, quần kaki", "a plain white crew-neck t-shirt and beige chinos"),
    "the-thao": ("Đồ thể thao dài", "a navy zip-up track jacket and matching long track pants"),
}

ASK = (
    "This is a contact sheet of one short video shot: {n} frames in reading order, covering {sec:.1f} seconds evenly. "
    "Describe it so that the same timing and movement can be staged again with different people in a different place. "
    "Reply with JSON only: {{\"has_person\": true/false, \"camera\": \"framing, angle, camera motion\", "
    "\"place\": \"kind of place, a few words\", \"action\": \"what happens, in order, with second marks such as 0-1.5s\"}}. "
    "In action describe only body movement and hand gestures, or what the objects do when nobody is in frame. "
    "Never describe face, body shape, clothes, age or identity, and never name or guess who a person is. English, at most 90 words for action."
)


def split(duration: float, scenes: list[float]) -> list[dict]:
    """Đoạn cần tạo: ``{"len", "cont"}``. Cắt ở chỗ video mẫu đổi cảnh; cảnh dài thì chia đều thành đoạn ≤ 5 giây.
    ``cont``: cùng cảnh với đoạn trước → bắt đầu từ khung cuối của đoạn đó cho liền mạch."""
    end = min(float(duration), MAX_SEC)
    cuts = [0.0]
    for t in sorted(scenes):
        if t - cuts[-1] >= MIN_SCENE_SEC and end - t >= MIN_SCENE_SEC:
            cuts.append(float(t))
    out: list[dict] = []
    for a, b in zip(cuts, [*cuts[1:], end]):
        n = max(1, -int(-(b - a) // CLIP_SEC))
        out += [{"start": round(a + i * (b - a) / n, 3), "len": round((b - a) / n, 3), "cont": i > 0} for i in range(n)]
    return out


def size_for(width: int, height: int) -> tuple[str, int, int]:
    """(tỉ lệ gửi Muse, rộng, cao) gần khung của video mẫu nhất."""
    ratio = (width or 9) / (height or 16)
    return ("9:16", 720, 1280) if ratio < 0.8 else ("16:9", 1280, 720) if ratio > 1.25 else ("1:1", 720, 720)


def parse(text: str) -> dict | None:
    """JSON mô tả đoạn từ lời AI (có thể kèm chữ thừa). Thiếu ``action`` coi như không đọc được."""
    found = re.search(r"\{.*\}", text or "", re.DOTALL)
    try:
        data = json.loads(found.group(0)) if found else None
    except ValueError:
        return None
    if not isinstance(data, dict) or not str(data.get("action") or "").strip():
        return None
    return {"has_person": data.get("has_person") is not False,
            **{k: " ".join(str(data.get(k) or "").split())[:900] for k in ("camera", "place", "action")}}


def prompt(seg: dict, *, character: str, outfit: str, setting: str, has_person: bool) -> str:
    place = setting or seg.get("place") or "a bright tidy home"
    who = f"{CHARACTERS[character][1]}, clearly an adult, wearing {OUTFITS[outfit][1]}"
    parts = []
    if seg["cont"]:
        parts.append("Animate this exact first frame and keep the same person, clothes, place and lighting." if has_person
                     else "Animate this exact first frame and keep the same objects, place and lighting.")
    parts.append(f"Setting: {place}.")
    if has_person:
        parts.append(f"Main person: {who}. Everyone is fictional and does not resemble any real person. Everyday, family-friendly mood.")
    parts.append(f"Camera: {seg.get('camera') or 'static smartphone shot'}.")
    parts.append("Realistic phone video, one continuous take with no cuts, natural motion and natural hands, no text, no logo, no watermark.")
    parts.append(f"Action in order, keep this timing: {seg['action']}")
    return " ".join(parts)

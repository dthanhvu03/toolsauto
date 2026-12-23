"""Static guards for queue recovery (claim_next_job đã gỡ cùng luồng đăng Facebook — PLAN-166 / PLAN-261)."""
from pathlib import Path

QUEUE_PY = Path(__file__).resolve().parents[1] / "apps" / "toolsauto" / "core" / "queue" / "queue.py"


def test_recover_caps_tries_to_failed():
    src = QUEUE_PY.read_text(encoding="utf-8")
    assert "WHEN (tries + 1) >= COALESCE(max_tries, 3) THEN 'FAILED'" in src

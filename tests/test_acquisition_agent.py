"""PLAN-194 acquisition tick. No network, no production DB, no public send."""
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "acquisition_agent_tick",
    Path(__file__).resolve().parents[1] / "experiments/first-30k-20261125/agent_tick.py",
)
tick = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(tick)

LEDGER = importlib.util.spec_from_file_location(
    "first30k_continuous_for_agent",
    Path(__file__).resolve().parents[1] / "experiments/first-30k-20261125/continuous.py",
)
ledger = importlib.util.module_from_spec(LEDGER)
LEDGER.loader.exec_module(ledger)

NOW = datetime(2026, 11, 26, 8, 0, tzinfo=timezone.utc)


def status():
    return {
        "at": NOW.isoformat(),
        "status": "ready",
        "public_action_allowed": True,
        "campaign_actions_24h": 2,
        "campaign_cap_24h": 3,
    }


def metrics():
    return {
        "at": NOW.isoformat(),
        "cashbot": {"source_customers": 0, "created_links": 0, "recorded_non_rejected_orders": 0},
        "store": {"customers": 158, "paid_promotion": "held_by_policy"},
    }


def message(text):
    return {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}


def run(tmp_path, poster, checkpoint=None):
    state = tmp_path / "continuous-state.json"
    state.write_text(json.dumps({"paused": False, "history": []}), encoding="utf-8")
    memory = tmp_path / "memory.json"
    saved = {}

    def remember(path, state_path, at):
        saved["report"] = json.loads(Path(path).read_text(encoding="utf-8"))
        saved["at"] = at
        return {"status": "checkpointed"}

    result = tick.run_tick(
        poster, status, metrics, checkpoint or remember,
        tmp_path, state, memory, clock=lambda: NOW,
    )
    saved["result"] = result
    saved["memory"] = json.loads(memory.read_text(encoding="utf-8")) if memory.exists() else None
    return saved


def test_one_request_carries_the_ledger_and_no_tools(tmp_path):
    seen = []

    def poster(payload):
        seen.append(payload)
        return {"output": [message("cycle_result=read_only_slot_open | Con mot luot Cashbot. sk-testsecret https://evil.example/x")]}

    saved = run(tmp_path, poster)
    report = saved["report"]
    assert len(seen) == 1
    assert "tools" not in seen[0]
    assert "campaign_actions_24h" in seen[0]["input"][0]["content"]
    assert report["http_calls"] == 1
    assert report["claims"] == 0
    assert report["public_actions"] == 0
    assert report["cycle_result"] == "read_only_slot_open"
    assert report["status_snapshot"]["campaign_actions_24h"] == 2
    assert "sk-testsecret" not in json.dumps(report)
    assert "https://" not in report["note"]
    assert saved["result"]["submit_permitted"] is False
    assert saved["memory"]["entries"][0]["source_customers"] == 0


def test_tool_call_reply_does_not_send_a_second_request(tmp_path):
    seen = []

    def poster(payload):
        seen.append(payload)
        return {"output": [{"type": "function_call", "name": "claim", "call_id": "bad", "arguments": "{}"}]}

    saved = run(tmp_path, poster)
    assert len(seen) == 1
    assert saved["report"]["http_calls"] == 1
    assert saved["report"]["cycle_result"] == "model_reply_unusable"
    assert saved["report"]["claims"] == 0
    assert saved["report"]["public_actions"] == 0


def test_unusable_reply_saves_shape_and_secret_redacted_text(tmp_path):
    def poster(payload):
        return {"output": [message("No result tag. Bearer privatevalue sk-testsecret https://private.example/item")]}

    saved = run(tmp_path, poster)
    report = saved["report"]
    diagnostic = report["model_reply_diagnostic"]
    assert report["cycle_result"] == "model_reply_unusable"
    assert diagnostic["output_item_types"] == ["message"]
    assert diagnostic["message_content_types"] == ["output_text"]
    assert diagnostic["extracted_text_chars"] > 0
    assert "No result tag." in diagnostic["reply_text_redacted"]
    assert "privatevalue" not in json.dumps(report)
    assert "sk-testsecret" not in json.dumps(report)
    assert "https://" not in json.dumps(report)
    assert "[secret redacted]" in diagnostic["reply_text_redacted"]
    assert "[url redacted]" in diagnostic["reply_text_redacted"]


def test_xingchi_failure_still_checkpoints_real_snapshot(tmp_path):
    def poster(payload):
        raise tick.RouteError("xingchi_http_503")

    saved = run(tmp_path, poster)
    assert saved["report"]["cycle_result"] == "xingchi_unavailable"
    assert saved["report"]["claims"] == 0
    assert saved["report"]["metrics_snapshot"]["cashbot"]["created_links"] == 0


def test_missing_snapshot_does_not_call_model(tmp_path):
    called = False

    def poster(payload):
        nonlocal called
        called = True
        return {"output": []}

    def broken():
        return {}

    result = tick.run_tick(
        poster, broken, metrics, lambda *a, **k: {"status": "checkpointed"},
        tmp_path, tmp_path / "state.json", tmp_path / "memory.json", clock=lambda: NOW,
    )
    assert called is False
    assert result["status"] == "blocked"
    assert list(tmp_path.glob("continuous-cycle-*.json")) == []


def test_real_checkpoint_accepts_the_report(tmp_path):
    def poster(payload):
        return {"output": [message("cycle_result=read_only_slot_open | Ghi so, chua dang.")]}

    state = tmp_path / "continuous-state.json"
    state.write_text(json.dumps({"paused": False, "history": []}), encoding="utf-8")
    result = tick.run_tick(
        poster, status, metrics, ledger.checkpoint,
        tmp_path, state, tmp_path / "memory.json", clock=lambda: NOW,
    )
    stored = json.loads(state.read_text(encoding="utf-8"))
    assert result["status"] == "checkpointed"
    assert stored["last_cycle_result"] == "read_only_slot_open"
    assert stored["last_cycle_trigger"] == "manual"
    assert stored["history"] == []

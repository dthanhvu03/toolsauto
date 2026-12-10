import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


ROOT = Path("/home/vu/toolsauto")
APPLY = ROOT / "experiments/first-30k-20261125/runtime-fix-20261128/apply-20261128T020749Z"
PROOF = ROOT / "experiments/first-30k-20261125/runtime-fix-20261128"
STATE = ROOT / "storage/db/config/morning_shift_state.json"
POLICY = ROOT / "experiments/first-30k-20261125/continuous-policy.json"
CONTINUOUS = ROOT / "experiments/first-30k-20261125/continuous.py"
SCRIPT = ROOT / "experiments/first-30k-20261125/morning_shift.py"
PYTHON = ROOT / "venv/bin/python"


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def morning_processes():
    found = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            args = (entry / "cmdline").read_bytes().split(b"\0")
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue
        if any(arg.decode("utf-8", "replace").endswith("/morning_shift.py") for arg in args if arg):
            found.append(int(entry.name))
    return found


manifest = json.loads((PROOF / "verification.json").read_text(encoding="utf-8"))
for name, expected in manifest["source_sha256"].items():
    actual = sha256(ROOT / name)
    assert actual == expected, f"source hash drift: {name}"

backup_manifest = json.loads((APPLY / "backup-verification.json").read_text(encoding="utf-8"))
for source, entry in backup_manifest["files"].items():
    assert sha256(ROOT / source) == entry["sha256"], f"preflight changed after backup: {source}"
assert backup_manifest["sqlite"]["quick_check"] == "ok"
assert sha256(APPLY / "threads_growth.sqlite") == backup_manifest["sqlite"]["sha256"]

existing = morning_processes()
assert not existing, f"Morning process already running: {existing}"

state = json.loads(STATE.read_text(encoding="utf-8"))
now = datetime.now(timezone.utc)
old_end = datetime.fromisoformat(state["ends_at"])
old_start = datetime.fromisoformat(state["started_at"])
assert old_end.tzinfo is not None and old_end <= now, "old shift has not expired"
ready = state.get("ready")
assert isinstance(ready, dict) and ready.get("phase") == "draft", "unexpected ready item"
ready_shift = datetime.fromisoformat(ready["shift_started_at"])
draft_saved = datetime.fromisoformat(ready["saved_at"])
assert ready_shift == old_start and old_start <= draft_saved <= old_end, "draft is not bound to the expired shift"
assert not state.get("pending_context"), "pending context exists"
run_id = ready.get("agent_run_id")
matches = [job for job in state.get("agent_runs", [])
           if isinstance(job, dict) and job.get("run_id") == run_id]
assert run_id and len(matches) == 1 and matches[0].get("status") in {"blocked", "complete", "bound"}
assert matches[0].get("consumed") is not True
unsafe = {"active", "unknown", "intent", "executing"}
unsafe_jobs = [job.get("status") for job in state.get("agent_runs", [])
               if isinstance(job, dict) and job is not matches[0] and job.get("status") in unsafe]
assert not unsafe_jobs, f"other unsafe agent runs exist: {unsafe_jobs}"

policy = json.loads(POLICY.read_text(encoding="utf-8"))
assert policy.get("store_paid_promotion_enabled") is False, "Store paid-sales hold changed"

env = dict(os.environ)
env["PYTHONDONTWRITEBYTECODE"] = "1"
status_result = subprocess.run(
    [str(PYTHON), "-B", str(CONTINUOUS), "status"],
    cwd=ROOT, env=env, capture_output=True, text=True, check=True,
)
status = json.loads(status_result.stdout)
assert status.get("status") == "ready" and status.get("public_action_allowed") is True
assert status.get("blocked") == []
assert all(status["runtime"]["checks"].values())
assert status["campaign_actions_24h"] < status["campaign_cap_24h"]

log_path = APPLY / "runtime.stdout.log"
with log_path.open("xb") as stdout:
    process = subprocess.Popen(
        [str(PYTHON), "-B", str(SCRIPT)],
        cwd=ROOT, env=env, stdin=subprocess.DEVNULL,
        stdout=stdout, stderr=subprocess.STDOUT, start_new_session=True,
    )

launch = {
    "launched_at_utc": datetime.now(timezone.utc).isoformat(),
    "launched_at_asia_saigon": datetime.now(ZoneInfo("Asia/Saigon")).isoformat(),
    "pid": process.pid,
    "command": [str(PYTHON), "-B", str(SCRIPT)],
    "working_directory": str(ROOT),
    "new_window_hours": 4,
    "source_sha256": manifest["source_sha256"],
    "preflight": {
        "morning_processes_before_launch": existing,
        "prior_shift_ended_at": state["ends_at"],
        "old_ready_phase": ready["phase"],
        "old_ready_lane": ready.get("lane"),
        "old_ready_action": ready.get("action"),
        "old_ready_last_outcome": ready.get("last_outcome"),
        "old_ready_blocked": ready.get("blocked", []),
        "linked_run_status": matches[0]["status"],
        "linked_run_consumed": matches[0].get("consumed"),
        "pending_context_count": len(state.get("pending_context") or {}),
        "plan194_status": status["status"],
        "plan194_public_action_allowed": status["public_action_allowed"],
        "profile_unlocked": status["runtime"]["checks"]["profile_unlocked"],
        "store_paid_promotion_enabled": policy["store_paid_promotion_enabled"],
    },
    "backup_verification": str(APPLY / "backup-verification.json"),
    "stdout_log": str(log_path),
}
(APPLY / "launch.json").write_text(json.dumps(launch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("SOURCE_HASHES=PASS")
print("MORNING_PROCESSES_BEFORE_LAUNCH=0")
print("STATE=expired_shift_with_one_stale_draft; unknown=0; intent=0; pending_context=0")
print("PLAN194=ready; public_action_allowed=true; profile_unlocked=true")
print("STORE_PAID_PROMOTION_ENABLED=false")
print("BACKUPS=PASS state+continuous+policy+threads_growth.sqlite")
print(f"LAUNCHED_PID={process.pid}")
print("SHIFT_WINDOW_HOURS=4")

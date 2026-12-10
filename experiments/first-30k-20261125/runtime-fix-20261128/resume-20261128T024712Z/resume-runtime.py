import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


ROOT = Path("/home/vu/toolsauto")
APPLY = ROOT / "experiments/first-30k-20261125/runtime-fix-20261128/resume-20261128T024712Z"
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
    assert sha256(ROOT / name) == expected, f"source hash drift: {name}"

backup = json.loads((APPLY / "backup-verification.json").read_text(encoding="utf-8"))
for source, entry in backup["files"].items():
    assert sha256(ROOT / source) == entry["sha256"], f"state changed after backup: {source}"
assert backup["sqlite"]["quick_check"] == "ok"
assert sha256(APPLY / "threads_growth.sqlite") == backup["sqlite"]["sha256"]

existing = morning_processes()
assert not existing, f"Morning process already running: {existing}"
state = json.loads(STATE.read_text(encoding="utf-8"))
before = json.loads((APPLY / "morning_shift_state.json").read_text(encoding="utf-8"))
now = datetime.now(timezone.utc)
end = datetime.fromisoformat(state["ends_at"])
assert state["started_at"] == before["started_at"] and state["ends_at"] == before["ends_at"]
assert end.tzinfo is not None and end > now, "authorized shift window expired"
assert not state.get("ready"), "ready draft exists"
assert not state.get("pending_context"), "pending context exists"
unsafe = {"active", "executing", "unknown", "intent", "bound"}
unsafe_runs = [run.get("status") for run in state.get("agent_runs", [])
               if isinstance(run, dict) and run.get("status") in unsafe]
assert not unsafe_runs, f"unsafe agent runs exist: {unsafe_runs}"

policy = json.loads(POLICY.read_text(encoding="utf-8"))
assert policy.get("store_paid_promotion_enabled") is False
env = dict(os.environ)
env["PYTHONDONTWRITEBYTECODE"] = "1"
status_result = subprocess.run(
    [str(PYTHON), "-B", str(CONTINUOUS), "status"],
    cwd=ROOT, env=env, capture_output=True, text=True, check=True,
)
status = json.loads(status_result.stdout)
assert status.get("status") == "ready" and status.get("public_action_allowed") is True
assert status.get("blocked") == [] and all(status["runtime"]["checks"].values())
assert status["campaign_actions_24h"] < status["campaign_cap_24h"]

log_path = APPLY / "runtime.stdout.log"
with log_path.open("xb") as stdout:
    process = subprocess.Popen(
        [str(PYTHON), "-B", str(SCRIPT)], cwd=ROOT, env=env,
        stdin=subprocess.DEVNULL, stdout=stdout, stderr=subprocess.STDOUT,
        start_new_session=True,
    )

launch = {
    "launched_at_utc": datetime.now(timezone.utc).isoformat(),
    "launched_at_asia_saigon": datetime.now(ZoneInfo("Asia/Saigon")).isoformat(),
    "pid": process.pid,
    "command": [str(PYTHON), "-B", str(SCRIPT)],
    "working_directory": str(ROOT),
    "continued_existing_window": {"started_at": state["started_at"], "ends_at": state["ends_at"]},
    "source_sha256": manifest["source_sha256"],
    "preflight": {
        "morning_processes_before_launch": existing,
        "ready": False,
        "pending_context_count": len(state.get("pending_context") or {}),
        "unsafe_agent_run_count": len(unsafe_runs),
        "plan194_status": status["status"],
        "public_action_allowed": status["public_action_allowed"],
        "profile_unlocked": status["runtime"]["checks"]["profile_unlocked"],
        "store_paid_promotion_enabled": policy["store_paid_promotion_enabled"],
    },
    "backup_verification": str(APPLY / "backup-verification.json"),
    "stdout_log": str(log_path),
}
(APPLY / "launch.json").write_text(json.dumps(launch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("SOURCE_HASHES=PASS files=%d" % len(manifest["source_sha256"]))
print("MORNING_PROCESSES_BEFORE_RESUME=0")
print("SAME_WINDOW=PASS ends_at=" + state["ends_at"])
print("STATE_FENCES=PASS ready=none pending_context=0 unsafe_runs=0")
print("PLAN194=ready; public_action_allowed=true; profile_unlocked=true")
print("STORE_PAID_PROMOTION_ENABLED=false")
print("BACKUPS=PASS state+continuous+policy+threads_growth.sqlite")
print(f"RESUMED_PID={process.pid}")

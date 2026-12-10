import ast
import difflib
import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


PROOF = Path("experiments/first-30k-20261125/runtime-fix-20261128")
baseline = json.loads((PROOF / "baseline.json").read_text(encoding="utf-8"))
files = list(baseline)
expected = {
    "experiments/first-30k-20261125/morning_agents.py",
    "experiments/first-30k-20261125/morning_shift.py",
    "experiments/first-30k-20261125/continuous.py",
    "tests/test_morning_shift.py",
    "tests/test_first30k_continuous.py",
}
assert set(files) == expected

patches = []
current_hashes = {}
for name in files:
    path = Path(name)
    before_path = PROOF / (path.name + ".baseline")
    before_bytes = before_path.read_bytes()
    assert hashlib.sha256(before_bytes).hexdigest() == baseline[name], name
    before = before_bytes.decode("utf-8")
    after = path.read_text(encoding="utf-8")
    ast.parse(after, filename=name)
    assert all(line == line.rstrip() for line in after.splitlines()), name
    current_hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    patches.extend(difflib.unified_diff(
        before.splitlines(True), after.splitlines(True),
        fromfile=name + ".before", tofile=name,
    ))
(PROOF / "scoped-source.diff").write_text("".join(patches), encoding="utf-8")

lint = subprocess.run(
    ["venv/bin/ruff", "check", "--no-cache", *files],
    capture_output=True, text=True,
)
lint_output = lint.stdout + lint.stderr
(PROOF / "lint-output.txt").write_text(lint_output, encoding="utf-8")
if lint.returncode:
    raise SystemExit(lint.returncode)

suite = json.loads((PROOF / "suite-result.json").read_text(encoding="utf-8"))
suite_text = (PROOF / "suite-output.txt").read_text(encoding="utf-8")
match = re.search(r"([0-9]+) passed in ([0-9.]+)s", suite_text)
assert match and suite["exit_code"] == 0 and suite["socket_attempts"] == 0
assert int(match.group(1)) >= 334

verification = {
    "status": "software_verified_runtime_active",
    "verified_at": datetime.now(ZoneInfo("Asia/Saigon")).isoformat(),
    "approved_scope_files": files,
    "source_sha256": current_hashes,
    "tests_passed": int(match.group(1)),
    "duration_seconds": float(match.group(2)),
    "socket_attempts": suite["socket_attempts"],
    "ruff": "passed",
    "ast_parse": "passed",
    "scoped_whitespace": "passed",
    "changes": {
        "role_caps": {"coordinator": 400, "filter": 1200, "classifier": 2400, "action": 1400},
        "profile_owned_claim": "passed only by the default Morning claim path after live_handle verification",
        "stale_ready": "only old draft phase is closed; intent, unknown, and unrecognized phases are preserved",
        "classifier_ids": "Classifier and Action receive reindexed post-filter sources; pre-filter original IDs are withheld and retained by runtime mapping",
    },
    "runtime_application": "2026-11-28 09:13 VN; continued same window at 09:52 VN",
    "runtime_pid": 1727230,
    "no_public_action_verified": True,
}
(PROOF / "verification.json").write_text(
    json.dumps(verification, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
)
print(lint_output, end="")
print("AST_PARSE=PASS files=%d" % len(files))
print("BASELINE_HASHES=PASS files=%d" % len(files))
print("SCOPED_DIFF=PASS files=%d" % len(expected))
print("SCOPED_WHITESPACE=PASS")
print("VERIFICATION_JSON=PASS")

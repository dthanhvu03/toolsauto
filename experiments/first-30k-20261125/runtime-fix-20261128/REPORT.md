# PLAN-199 runtime failure fix — 2026-11-28

## Result

The owner-approved code fix is software-verified in the five scoped source/test files listed in `verification.json`.

- Model outputs now have explicit caps: Coordinator 400, Filter 1200, Classifier 2400, Action 1400. No retry or extra request was added.
- The default Morning Shopee claim path marks its profile as owned only inside `before_submit`, reached after `submit_ready` verifies `browser.live_handle()`. Normal status and claim calls retain the profile-unlocked guard.
- A new shift closes only an old ready item with `phase == "draft"` and a different embedded shift. Its associated safe agent run is marked closed/consumed with a `stale_draft` receipt. `intent`, `unknown`, missing-shift, and unrecognized phases are preserved.

## Verification

From `/home/vu/toolsauto`:

```sh
PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B experiments/first-30k-20261125/runtime-fix-20261128/suite-runner.py
```

Actual output:

```text
........................................................................ [ 21%]
........................................................................ [ 43%]
........................................................................ [ 64%]
........................................................................ [ 86%]
..............................................                           [100%]
334 passed in 8.31s
SOCKET_ATTEMPTS=0
```

The runner denies `socket.connect` and `socket.connect_ex` before running the Morning, Threads-growth, and continuous suites.

```sh
PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B experiments/first-30k-20261125/runtime-fix-20261128/scope-runner.py
```

Actual output:

```text
All checks passed!
AST_PARSE=PASS files=5
BASELINE_HASHES=PASS files=5
SCOPED_DIFF=PASS files=5
SCOPED_WHITESPACE=PASS
VERIFICATION_JSON=PASS
```

The independent reviewer identified that the first draft of rollover would also clear an unrecognized phase. The implementation was narrowed to `phase == "draft"`, a preservation regression was added, and the reviewer read back the fix and confirmed the finding resolved. No further finding was reported.

## Runtime boundary

At the time of this software-verification report, the expired 2026-11-27 shift had not been restarted. The owner later authorized runtime application on 2026-11-28. Preflight backups, launch proof, and the first live progress are recorded in `apply-20261128T020749Z/APPLICATION.md`. The stale draft was closed by the new-shift rollover receipt, not replayed. The first pass filtered out all posts; no new public reply, customer, order, or revenue is verified.

**Execution Done. Cần Claude Code verify + handoff.**

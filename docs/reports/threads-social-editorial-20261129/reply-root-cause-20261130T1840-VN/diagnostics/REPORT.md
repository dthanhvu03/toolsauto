# PLAN-201 bounded reply gate diagnostics

Scope is exactly worker.py + tests/test_threads_growth.py, per owner-directed reply root-cause diagnosis amendment. Diagnostic only: no guard, time limit, approval rule, backlog policy, provider call, browser action, database state or publication behavior is changed. No process restart performed by helper.

## Instrumentation

- New `_log_social_gate_hold` records fixed stage/reason enums and integer snapshot_age_ms clamped to [-1,604800000]. It never logs post/account/action IDs, author, text, URL, context hashes or model explanations; unrecognized reader reasons map to a fixed fallback. Logging/classification exceptions are swallowed so they cannot affect the held decision.
- Autoapproval receipt failure now distinguishes stale observation after AI generation from other context/receipt mismatches.
- Initial publication receipt holds distinguish missing/held/changed context, raw-reader budget codes and changed reader fingerprint.
- Preflight retains the exact existing validation and gate booleans, while separately retaining its receipt-valid boolean for diagnostics. A held raw preflight snapshot identifies reader_context_budget_payloads instead of silently incrementing a count.
- `_social_receipt_valid` AST is unchanged. Existing diagnostics/sender/fence/one-submit logic remains authoritative.

## Actual verification

- New tests before instrumentation: **3 failed,391deselected**, all failures only missing expected diagnostic message; draft/approved/no-send guard assertions already held. SOCKET_CONNECT_ATTEMPTS=0.
- Focused after instrumentation: **3 passed,391deselected**, SOCKET_CONNECT_ATTEMPTS=0.
- Full growth after: **393 passed,1 failed**, SOCKET_CONNECT_ATTEMPTS=0. Sole failure is the same preexisting test_checkpoint_safeguards_1411 role fixture that expects Cashbot-only rather than the owner-approved Cashbot+AI Store role. No fixture or guard was changed to hide this result.
- Tests cover61s AI-generation delay remaining draft with context_observation_stale; a reader hash change leaving approved/no-send with reader_snapshot_changed;17raw preflight payloads leaving approved/no-send with reader_context_budget_payloads. Privacy assertions exclude target/action/body/hash values from new logs.
- AST parsing, Ruff, scoped git diff --check PASS.60existing worker functions are unchanged; only approval/publish/nested-preflight definitions changed plus one logger helper. All parent-recorded protected source hashes remain unchanged.

Evidence: worker.py.diff;test_threads_growth.py.diff;pytest-regression-before.txt;pytest-focused-after.txt;pytest-growth-after.txt;static-verification.json;verification.json;ruff.txt;git-diff-check.txt.

This prepares actual live diagnosis. It does not prove historical snapshot age, classify all existing drafts, establish a cause for the two approved actions, or establish a successful public reply. Parent must independently review then handle any authorized safe-boundary reload/natural-cycle observation. PLAN/TASK remain In Progress; no Done/archive/commit/signoff.

**Execution Done. Cần Claude Code verify + handoff.** Diagnostic software milestone only.

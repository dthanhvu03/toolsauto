# PLAN-199 — independent source/integration review

Scope: new morning_agents.py, morning_shift.py integration, tests/test_morning_shift.py. This is Codex source review, not an Anti sign-off or Claude Code handoff.

## Findings repaired before final suite

- Queue/bind exception could leave an ordinary-looking draft. New drafts now carry provenance before binding; failed bind clears/closes the new draft.
- Wrapped RouteError(ReadTimeout) lost timeout classification. A bounded marker preserves the category without logging raw exception data.
- Removing handoff metadata and changing target could attempt legacy downgrade. A durable owner of the one ready slot now prevents it.
- Restart initially searched before resuming work. Exact saved sources/context are now resumed before any new browser/search.
- Crash after completed Action but before queue/bind could replay four model calls. Unconsumed complete jobs now recover.
- Completed nonpublic results could starve the next query/doc_them task. consume_result receipts are persisted with learning/pending_context, marking handled/consumed.
- Malformed namespace/checkpoints now fail closed rather than starting fresh; ordinary legacy drafts preserve their old injected-clock ordering.
- Receipt-failure log now matches the reason saved in state.

## Actual independent isolated probes

Timeout: status=timeout; outcome=analysis_error; calls=1.
All workflow markers removed + target changed: executor_calls=0; outcome=invalid_handoff.
Completed result before queue/bind: same run ID recovered; existing role_calls=4.
Two valid_skip passes: searches2/context0/role_calls8; jobs handled,handled.
doc_them then repeated doc_them after reevaluation: pending_context then blocked_capability; search1/context1/role_calls8; jobs handled,handled.
These probes used fake model/browser/state with sockets blocked; reviewer made no source or runtime writes. No remaining actionable defect found in the inspected final paths.

## Test history and final result

Focused new tests initially had two fixture errors (explicit product relevance and assumed16min draft expiry); fixtures corrected to actual contract. A later full Morning run exposed one genuine legacy-clock ordering regression; source fixed, old assertion retained.
Final focused Morning:130 passed in16.04s, SOCKET_ATTEMPTS=0.46 new parameterized cases preserve84 prior cases.
Root combined Morning/Threads growth/PLAN194:291 passed in14.25s, SOCKET_ATTEMPTS=0. Ruff/AST/scoped whitespace/hash checks pass;15 baseline AST guard comparisons pass.
Eight isolated examples, including fake verified action and unknown/no replay, are in EXAMPLES.md/examples.json.

## Limits

No real model/browser/claim/canary has been exercised. Four model contexts are role separation, not independent-process security sandboxes or proof of semantic correctness.
180s governs admission/post-response checks; synchronous HTTP read timeout is not hard total wall-clock cancellation.
Draft handoff preserves max90min/ends_at; PLAN194 separately enforces current900second context freshness.
Store hold/account guard and profile_unlocked integration canary remain unchanged.

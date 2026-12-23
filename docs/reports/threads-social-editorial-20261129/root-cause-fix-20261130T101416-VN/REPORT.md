# PLAN-201 root-cause remediation — 2026-11-30T10:14:16+07:00

Owner instruction: “triển khai đi em”, covering the bounded hold diagnostics and media-sufficiency correction described in the prior root-cause assessment. Source scope is limited to the already-declared Phase 6 worker/test files.

## Changes

- `app/features/threads/growth/worker.py`: added per-candidate INFO hold categories for context reread failures, context-material validation failures, and planner rejection. Reader reasons are accepted only as short lowercase internal codes. No candidate ID, URL, username, caption, or model explanation is written.
- The context adapter no longer equates media presence/unknown metadata with semantic dependence. It passes `media_state=unknown` when appropriate and `media_required=false`; the topic/fact policy still decides whether visible text is sufficient. A policy result of `uncertain` remains held. No image/video is opened or inferred.
- `tests/test_threads_growth.py`: added integration coverage for self-sufficient captions with absent and attached-media metadata, a media-dependent caption that receives an uncertain policy result, and bounded reader-reason logging without post content/IDs.

## Verification

- Focused Phase 6 integration: **5 passed, 385 deselected**.
- `tests/test_threads_growth.py`: **389 passed, 1 failed**. The sole failure is `test_checkpoint_safeguards_1411`, which asserts `us28qt` has only Cashbot. The same assertion is present in `HEAD` at line 1464 and is unchanged in the diff; the current owner-approved live role includes Cashbot and AI Pass Store. No unrelated test/config adjustment was made.
- `tests/test_threads_social_policy.py tests/test_threads_conversation.py tests/test_threads_context_reader.py`: **213 passed** (run before the final test-only extension; no changes to those modules).
- `py_compile`: exit 0. Ruff: “All checks passed!”. `git diff --check`: exit 0.
- All tests use local fakes; no live model, browser, or public action was invoked by verification.

## Runtime application status

At 10:14:16 VN, active worker PID3915557 remained online, flags/pilot/role were still enabled as previously approved, and the public-action/legacy unsettled queries were empty. A live cycle was still active (`phase=working`; current cycle had 18 scanned posts and 0 sends/errors) when this checkpoint was written. The source patch is not yet loaded by the process. Wait for the safe idle boundary before restarting only `Threads_Growth`; then verify the new reason codes on the next full cycle. The ongoing owner-authorized pilot retains its existing caps and slots.

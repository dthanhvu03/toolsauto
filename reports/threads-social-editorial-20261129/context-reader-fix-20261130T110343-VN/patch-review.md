# Independent Codex review — PLAN-201 context reader fix

Reviewed 2026-11-30T11:23:03+07:00. Verdict: **no material code blocker found** for the bounded reader fix. This is an independent Codex helper review, not Antigravity/Claude sign-off or proof of content quality/customer growth.

## Scope and exact release

Reviewed exact source/test diff against this proof folder's `before/` snapshot. Source scope is only `app/features/threads/growth/browser.py` and `tests/test_threads_context_reader.py`.

- Browser SHA256: `30b5393ee4a330a183cc51272aaff37f3a2baad3175910ba4891dd2ff380e834`.
- Context reader test SHA256: `463f1175accdff4d1e97e5c1cb76b231cd538aac4d7ca5ab9228b2cea64fc579`.
- Both hashes independently match `release-hashes.json` at review time.
- Independently recomputed AST equality for all **31** protected browser/publication functions recorded in `protected-browser-ast.json`; all match before. Lifecycle, capture/embedded reading, search/feed, old reply discovery and public publication/proof methods are unchanged.

## Code assessment

The prefilter serializes JSON with fixed separators and retains every payload containing the necessary actual key tokens `"code":`, `"user":`, and `"caption":`. Every post accepted by the current strict recognition predicate must contain those keys, so the screen preserves that predicate's possible observations. It does not require kind/media/parent fields or an exact requested target. Missing kind remains held by strict validation. False-positive candidates remain subject to the original bounded parser. Serialization failure holds the entire read rather than discarding possible evidence.

All candidate observations are retained, including late duplicates from captured responses. There is no first-target return, payload slicing or acceptance after incomplete traversal. Late changed text/author/kind/native alias/media continue to produce ambiguity.

Pruning applies only after recognizing a post and extracting body, identity, parent/root relations and the existing bounded media fingerprint. Known user/caption/image/video/carousel descendants no longer consume the structural conversation traversal budget. Explicit relation objects at the post and text-post-info levels remain traversed, so inline parents/roots and observed native ID aliases still resolve. Oversized or conflicting media metadata remains held/ambiguous through the unchanged fingerprint and validation checks.

The **16 candidate-payload, 12,000 node, depth40, 128 post, 16,000 text-character and six-turn limits remain unchanged**. Distinct payload/node/depth/post/fanout hold reasons and fixed numeric counters identify actual exhaustion. Logs contain no target URL, post text, author or ID. The fix removes non-post payloads from the conversation allowance; it does not inflate safety limits or bypass parent/identity/topic/media/send guards.

## Verification evidence reviewed

- Before reader suite: **61 passed** (`pytest-baseline.txt`).
- Six added focused regressions before the fix: **3 failed, 3 passed, 61 deselected**, zero socket attempts (`regression-before.txt`). Failures reproduced irrelevant recognized-post user metadata, irrelevant captured JSON payload allowance and a late duplicate blocked before identity comparison.
- Final recorded relevant suite: **712 passed, 1 deselected in42.01s; SOCKET_CONNECT_ATTEMPTS=0; VERIFY_EXIT=0** (`pytest-relevant-after.txt`). Reviewed output; no additional tests were rerun by this review.
- New cases include recognized metadata, irrelevant captures, late duplicate body/author/kind/native alias/media, inline parent/root objects, genuine relevant-post budget exhaustion, missing kind, serialization failure and privacy-bounded numeric diagnostics.

## Live evidence and its limits

Old read-only probe identified payload-count exhaustion at old browser.py374 with26/27 combined payloads; captured responses had no post observations. Updated independent root probe (`live-reader-after.json`) observed two pages with **one candidate payload each**. Case1 passed the structural payload gate and held at `media_metadata_unavailable`; case2 reached `complete`/`bounded_visible_context`. This demonstrates relief of the observed structural payload blocker for those probes while keeping a separate existing media hold intact. It does not prove that every page is readable or every candidate is suitable/sendable.

Initial runtime snapshot (`runtime-verification.json`, observed 2026-11-30T11:20:46.110994+07:00) records PID53060 online and all13 initial checks passing, with zero new stderr bytes. Full natural-cycle and hold-reason checks were still pending in that snapshot; this review does not convert startup/probe proof into public-send or completed-cycle proof.

No further source/test/config edits, tests, browser/provider actions, production database writes or runtime operations were performed by this review. Only this review report was saved.

# PLAN-201 context reader repair — 2026-11-30T11:22:20+07:00

Direct owner instruction: fix the structural context-budget issue. Existing PLAN201 authorizes this bounded amendment. Source/test scope: **browser.py + tests/test_threads_context_reader.py only**. WIP backed up under before/; source-only hash comparison after implementation confirms these two changed and every other captured source/test hash matches. No configuration, role, schema or production data mutation by the operator. Shared profile was used exclusively after a safe idle stop.

## Actual root cause

Read-only two-page probe before editing: combined **26 and27JSON payloads**, both returned from the exact **len(payloads)>16** guard at original browser.py374 before visiting any node. **23captured network responses per page contained zero post observations**; embedded data contained the public post observations. One non-post response had16,629raw values. The worker was safely stopped at11:12VN with no browser children and unifiedunsettled0; probe browser closed and profile lock false. Only shape/count metadata was persisted; no candidate body/ID/URL in the diagnostic report.

Actual guarded trace and per-payload shapes: live-guard-diagnosis.json. These two pages establish the observed transport-payload issue; they do not retrospectively identify every historical hold.

## Implementation

The reader serializes already-materialized JSON with fixed separators and retains every payload containing the necessary post key tokens code/user/caption. This is a conservative superset of the existing post-recognition predicate. No first16slice, targetsubstringfilter or earlyrootreturn; late duplicates remain visible. Serialization failure holds the entire read. The existing16payload limit now applies after this relevance screen.

After recognizing a full post and extracting/validating identity, body, relations and bounded media fingerprint, generic traversal skips its user/caption/image/video/carousel metadata descendants. Explicit parent/root objects elsewhere, including text_post_app_info, remain traversable. Existing topology/order/identity/alias/media/text limits remain. This also corrects an independently reproduced large-user-metadata failure without increasing any bound.

Payload/node/depth/post/fanout failures now use distinct fixed internal codes and numeric counts; no raw text, author, ID or URL is logged. Limits stay16relevantpayloads,12,000visitedvalues,depth40,128posts,16,000textcharacters. Exact scoped diffs and31unchanged protected browser/publication function AST comparisons are saved in browser.py.diff, testsdiff andprotected-browser-ast.json. Publication proof/sending methods are unchanged.

## Verification — actual command outputs

Baseline zero-network reader suite: **61passed in4.14s; SOCKET_CONNECT_ATTEMPTS=0; VERIFY_EXIT=0** (pytest-baseline.txt).

Six new pre-fix regressions: **3failed,3passed,61deselected in3.22s; zero sockets** (regression-before.txt). Failures: unrelated recognized-post user metadata,24irrelevant capturedresponses, and late changedroot failing at broad budget before duplicate validation. Existing parent/root/native-alias and relevant-budget holds pass.

Initial patched reader suite: **67passed in3.00s; zero sockets** (pytest-reader-after.txt). Added further relevant facade/privacy/error cases afterward, covered by final combined run below.

Final command, from repo root:

```text
./venv/bin/python -B reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/verify-no-network.py tests/test_threads_context_reader.py tests/test_threads_growth.py tests/test_threads_public_actions.py tests/test_threads_social_policy.py tests/test_threads_conversation.py -q -p no:cacheprovider --tb=short -k "not checkpoint_safeguards_1411"
```

Actual final output (pytest-relevant-after.txt):

```text
712 passed, 1 deselected in 42.01s
SOCKET_CONNECT_ATTEMPTS=0
VERIFY_EXIT=0
```

The deselected checkpoint test has the already-recorded Cashbot-only role assertion conflicting with current owner-approved two-bot role. It was not edited or reported passing. All selected tests pass. AST and scopedwhitespacepassed; Ruff exit0 “All checks passed!”. Final hashes inrelease-hashes.json.

Read-only patched two-page probe (different fresh public samples): both reach the strict parser with **one relevantpayload**. One returnscomplete/bounded_visible_context; one holdsmedia_metadata_unavailable, preserving the media check. Both no longer hit structural budget. This does not prove every media-backed post can be understood; no model/media download/publicsend occurred in the probe. Browserclosed/profilelockfalse. Actual traces:live-reader-after.json.

## Runtime application and cycle observation

Before restart, sourcehashes/config/roles/otherprocesses/profileunlocked/oldPIDgone/unifiedunsettled all verified. `pm2 restart Threads_Growth` exit0 at11:20:17VN; newPID53060online. Otherprocesses untouched. Initial13checksPASS at11:20:46VN, matchingfreshheartbeat/errornull and0newstderrbytes; source34hashes/config/roles/#2622unchanged except exactreleasedtwofiles already captured. runtime-initial.json retains this initial snapshot; runtime-verification.json will be refreshed for the full naturalcycle.

**Full natural cycle proof pending.** Runtime startup and isolated successful context reading are not a publicsend or growth outcome. No forcedscan/offslotpost, commit/push/archive/Done/signoff.

# PLAN200 phase2 — reader scope gate

Recorded: 2026-11-28T23:42:04.189475+07:00. **Partial implementation; not execution done. Awaiting a specific fourth-file exception.**

## Authority and exact issue

Owner approved the same-account acquisition-queue hold with “anh duyệt em chỗ sung nha”. That approval covered the concrete3file amendment in SCOPE-GATE, not browser.py. Existing plan explicitly says stop if browser.py/runner.py must change. Owner AGENTS also says stop above3files for one bug and on a plan/code conflict. This is the required stop, not an assumed general approval.

Independent review and5real-reader regressions show existing _find_own_post/_embedded_payloads swallow synchronous read errors. The worker cannot distinguish a completed empty lookup from a failed navigation/script/DOM/JSON/scroll read through the existing API. Current partial implementation therefore turns those submitting rows into unconfirmed, preventing later automatic reconciliation. The same-account hold still prevents a resend, but the reader-error acceptance fails.

## Actual executed proof

- Initial implementation suite:170passed/1fixturefailure in9.03s,0socket. Fixed only the test's AI Store fixture, which incorrectly used Cashbot reply copy.
- Application source + required5real-reader regressions: **5failed,171passed in12.55s; SOCKET_CONNECT_ATTEMPTS=0; pytest exit1**. All5failures demonstrate unconfirmed vs expected submitting. Full output pytest-with-real-reader-regression.txt. This is the current source state, not a green release.
- Proposed reader fix loaded from report-only module overlays (application browser not edited): **176passed in7.88s; SOCKET_CONNECT_ATTEMPTS=0; exit0**. Full output pytest-proposal-only.txt. Source overlay is not implementation/runtime proof.
- Additional proposal-only compatibility check: default reader fallback5/5; strict synchronous error propagation5/5; successful empty read stillNone;0socket; exit0. Output reader-strict-opt-in-final.txt. Earlier smoke harness incorrectly assigned a read-only page property; corrected fixture uses adapter.page. No application change from that harness fix.
- Independent patch/AST review: READER-PROPOSAL-REVIEW.md; no additional blocker. AST valid3application source/test files; scoped gitdiffcheck0;8protected source/config hashes unchanged, including browser.py.

Commands (all tests use temporary SQLite/browser/page fakes):

```text
venv/bin/python -B reports/threads-growth-quality-20261128/phase2-20261128T191313-VN/verify-no-network.py
venv/bin/python -B reports/threads-growth-quality-20261128/phase2-20261128T191313-VN/verify-proposal-no-network.py
venv/bin/python -B reports/threads-growth-quality-20261128/phase2-20261128T191313-VN/verify-reader-strict-opt-in.py
git diff --check -- app/features/threads/growth/storage.py app/features/threads/growth/worker.py tests/test_threads_growth.py
```

## Concrete exception for owner/Anti to approve

Expand phase2 from3to4files by adding **app/features/threads/growth/browser.py** only. Exact patch: PROPOSED-reader-error-exception.patch. Add keyword-only strict=False to existing _embedded_payloads and _find_own_post, propagate5synchronous caught errors only in strict mode, and pass the flag through the existing lookup. Worker enables strict for recovery and its post-submit embedded read. Legacy callers keep existing fallback by default. No new reader/crawler/sender, navigation, retry, timeout, schema or setting. Preserve all strict proof/account/parent validation.

Acceptance:5real-reader error regressions pass, all176growth cases pass, defaults5/5unchanged, valid empty read can still become unconfirmed, no production/network/runtime operation. This does not cover every asynchronous _capture failure or prove a public post is absent; absence of proof remains unconfirmed and holds the account.

## Preserved state and next action

Three permitted application source/test files contain the partial work, captured in phase2-partial-source.diff; extensive prior WIP preserved. Browser/runner/acquisition/config and all8protected hashes unchanged. No production DBwrite/provider/customer/public action, runtime restart/stop, commit or push was performed. The existing worker was not stopped by this gate. Do not deploy/restart or label phase2complete from proposal test results.

After explicit owner/Anti fourth-file approval, recheck recorded hashes and apply the exact staged reader patch, rerun applicable verification on actual source, update phase2proof, then open phase3/4sequentially under PLAN. Do not repeat baseline/audit or replay completed stages without drift. Data Foundation/voucher/link integration remains separately scoped.


## Direct owner fourth-file approval — 2026-11-29T00:28:00.332582+07:00

Owner explicitly approved the concrete previous request: “a duyệt em nhé”. This authorizes adding browser.py as the fourth file for the exact opt-in strict-reader patch already staged/reviewed/tested. No restart, production DB write, public/provider action, new architecture or Data Foundation scope is implied. Source/proposal/protected hashes matched before application.

# PLAN200 phase4 — software verified; runtime not applied

Verified 2026-11-29T00:55:45.365146+07:00. Four listed application source/test files only; separate SELECT-only report artifact explicitly allowed byPLAN.

```text
venv/bin/python -B reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/verify-no-network.py tests/test_threads_growth.py tests/test_customer_acquisition.py -q -p no:cacheprovider --tb=short
391 passed in 10.54s
SOCKET_CONNECT_ATTEMPTS=0
VERIFY_EXIT=0
AST_PARSE=PASS FILES=4
GIT_DIFF_CHECK_EXIT=0
PROTECTED_HASHES_UNCHANGED=7/7
```

Full stdout pytest-no-network-final.txt; exact delta phase4-final-source.diff; method audit ast-scope-check.json; hashes verification.json; independent findings/resolution REVIEW.md. Earlier388passrun is superseded by391passrun after adding three zero-yield regressions. A source-write guard initially stopped after storage-only application; affected files were re-read, runner/worker confirmed unchanged, and only remaining writes resumed with anchored matching. No blind write retry or duplicated schema change.

## Measurement semantics

- Nullable keyword TEXT uses existing_EXTRA_COLUMNS; save_post accepts optionalkeyword; both runner save branches carry ScannedPost.keyword. Existing rows retainNULL; no guessed historicalbackfill.
- Successful scan records actual searchedkeyword, overwriting stale parser/fake provenance only in accepted ScannedPost copy. Found is unique thread perkeyword across repeatedrecent/top/account exposure. Successfulzero results explicitly record allfourzeros; failed/unqueried sources do not pretend to have successfulzero observations.
- Qualified is a post passing opportunity+inventory gates beforeAI; ingested is a truthypersisted runner acceptance; posted is a strictlyconfirmednewsend using storedrowkeyword. Dedup is stage/keyword/thread within cycle. Crosskeyword discovery exposures are not people/customers and must not be summed as such.
- Old approved rows with no keyword use explicit empty/unknown bucket. Uncertain sends and recovery confirmations do not inflate new-send counters. Recovered confirmed rows can appear in storedstatus summaries, with confirmationtime rather than reconstructed public-sendtime.
- Finaldebugreport follows existingacted-only conversions.report; query/notification cadence preserved. Globalcustomers remainNone when unqueried/readerror; no inventedzero. Perkeywordcustomers/clicks/orders remainunknown. INFO summaries remain readable Vietnamese. No newstartcode, sender/limits/quiet-hours/roles/linkpolicy/UI changes.

## First real read-only report

Command: venv/bin/python -B reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/keyword-report.py --db /home/vu/toolsauto/data/threads_growth.sqlite

Observed 2026-11-29T00:54:08.303519+07:00; mode=ro/query_only=True; exit0. Storedposts2610, keywordcolumnabsent, knownkeywordposts0. All historic sourcekeywords areunknown; this is a readable baseline, not evidence of live keyword measurement or acquisitionlift. Perkeywordcustomers/click/orders=None. Output production-keyword-snapshot.json. The report imports no GrowthStorage and performs no schema initialization/DDL/backfill; tests use tempSQLite/fakes only. This read does not claim the stored posts were independently rechecked on publicThreads.

Runtime/schema application remains pending;14dayobservation window has NOT been started by this source-only work. Keep/drop keyword decisions require later observeddata, not this unknown baseline. Phase5needs separate ownerfactorchoice/gates; do not open it from this report alone. DataFoundation/product/voucherMXH integration remains pending canonical scope/Anti, no22%promise or provider call.

No productionDBmutation, runtime restart/stop, public/provider/customer action, commit/push, Anti sign-off or taskDone/archive.

**Execution Done. Cần Claude Code verify + handoff.** Phase4softwareonly; fullPLAN/TASKremainInProgress for runtime/Anti gates.

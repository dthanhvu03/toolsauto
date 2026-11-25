# PLAN-192: Optional reup action after original download

## Metadata
| Field | Value |
|---|---|
| **ID** | PLAN-192 |
| Status | Done — scoped deliverables signed off by owner-delegated Codex; archived 2026-11-25 |
| **Executor** | Codex |
| **Created by** | Codex at the user's explicit direction |
| **Related Task** | TASK-078 |
| **Related ADR** | ADR-043, ADR-068, ADR-007 |
| **Created** | 2026-11-23 |
| **Updated** | 2026-11-25 |

## Goal
Let an operator explicitly send an already downloaded original into the existing reup pipeline while preserving download-only behavior as the default.

## Context
- ADR-043 defines `/tai` as a raw download with no DB material, reup processing, caption, or publish queue side effects.
- Telegram `/tai` and web fetch share `fetch_original`; both currently notify with the downloaded file/path.
- The existing viral processor expects a material and a canonical input under `REUP_DIR/<platform>/viral_<id>_*`; `find_source_path` can reuse that file.
- The user approved the opt-in action, not implicit processing. Consent is represented only by pressing the inline button.

## Scope
- `app/features/viral_intake/fetch.py` â€” issue an opaque one-use action token and store download metadata next to the completed file.
- `app/features/viral_intake/download_reup.py` â€” validate and consume metadata; adopt the local file into the existing intake format and create a `ViralMaterial` only on opt-in.
- `app/bootstrap_hooks.py` â€” expose adoption through `viral.reup_download` feature hook.
- `app/features/telegram_bot/command_handler.py` and `app/features/viral_intake/router.py` â€” attach an inline opt-in button to Telegram `/tai` and web-fetch completion messages.
- `app/features/telegram_bot/event_router.py` â€” handle the callback, answer promptly, and invoke the existing `viral.process_one` hook asynchronously.
- Focused tests for the pure adoption/consent rules and both delivery/callback paths.
- This PLAN, TASK-078, ADR-068, and `agents/handoffs/current-status.md` â€” record decision and proof.

## Out of Scope
- Automatic reup on download or on bare-link intake.
- Changing raw-download limits, cookie policy, destination, or Drive behavior.
- Changing existing viral processor transformations, Studio intake, target selection, or scheduling behavior.
- Deleting original downloads, DB migrations, production data changes, deployment, commit/push.

### Owner-directed review completion — 2026-11-25 scope clarification

Owner instructed Codex to continue and perform sign-off itself, and previously authorized commit/push. Review found two separate reuse defects against this plan's existing local-payload-reuse acceptance criterion:

1. Existing URL/material `NEW` was returned before adopting its local source. Repair only `download_reup.py` + `tests/test_download_reup.py`; preserve existing metadata/state and cached files.
2. Processor metadata-failure/missing-stream fallback could download TikTok payload through TikWM before consulting an already adopted cache. Extend this review-fix scope narrowly to `processor.py` + `tests/test_viral_ready_without_account.py`: still run metadata preflight per ADR-032, but prefer a cached source over payload-download fallback when that preflight fails or lacks streams. Preserve no-cache fallback, processing transforms, scheduling and source policies. Each defect is a separate two-file logical change, not a cross-cutting redesign.

Record actual regression output before sign-off; no production processing or external call. Durable dispatch/outbox and Facebook cookie-policy reconciliation remain outside this completion scope. Direct owner delegation substitutes Codex review attribution for pending Anti/Claude assignment, without waiving any acceptance criterion or claiming their identities. No rollout/restart is authorized by sign-off.

## Proposed Approach

**Step 1 â€” Consent contract:** Record ADR-068 as an explicit extension of ADR-043. Add opaque one-use token metadata after successful download; raw download still creates no DB state and does not touch `REUP_DIR`.

**Step 2 â€” Adopt existing file:** Add a viral-intake helper that checks token, one-use state, path containment under `DOWNLOADS_DIR`, file existence, URL/platform, and DB URL uniqueness. Copy the already downloaded file into the expected `REUP_DIR` source name and create a material in the existing intake status. Preserve the original download. Roll back a partially created DB row/canonical copy if adoption fails.

**Step 3 â€” Offer explicit action:** Add inline button to `/tai` success response and web-fetch Telegram notification for both sendable and oversized files. Button data contains only a short opaque token, never a path or URL.

**Step 4 â€” Process callback:** Route callback through `feature_hooks`; acknowledge and remove the action, then run adoption and existing `viral.process_one` asynchronously. Report the resulting material/status to Telegram.

**Step 5 â€” Verify and handoff:** Run focused tests and static checks. Record exact output and remaining review/runtime limits in PLAN-192, TASK-078, and current-status. Do not archive before independent review/sign-off.

## Risks
| Risk | Level | Mitigation |
|---|---|---|
| Callback token replay or concurrent clicks | Medium | Mark token consumed atomically; rely on URL uniqueness and return the existing material outcome for repeat clicks. |
| Forged metadata path escapes download directory | High | Resolve and check path containment before any read/copy; token is random and metadata remains server-side. |
| Existing processor deletes/adopts canonical input on duplicate detection | Medium | Preserve the original `tai-ve` file and test it remains untouched; canonical copy is disposable pipeline input. |
| Processor's yt-dlp metadata preflight still needs network | Medium | Verify flow; this feature avoids downloading the media payload twice, while existing preflight policy remains unchanged. |

## Validation Plan
- [x] Focused service tests for raw-download no-DB/no-reup guarantee and opt-in adoption.
- [x] Focused Telegram tests for markup and callback dispatch/idempotency.
- [x] Focused web notification test for inline action.
- [x] Ruff, py_compile, `git diff --check`, and relevant existing tests.

## Rollback Plan
Remove the opt-in metadata/adoption helper and callback/button wiring from the files in Scope. Keep existing raw download files and existing viral processor unchanged. No database migration or destructive data operation is part of rollback.

## Execution Notes
- Step 0: Startup sequence completed; current status, active plans, PLAN-191, relevant ADRs, and fetch/callback/processor entry points reviewed. PLAN-191 files are pre-existing uncommitted work and are not part of this plan.
- Step 1: ADR-068 records the opt-in boundary. fetch_original writes a random 128-bit action token and JSON sidecar after a successful download; the token expires after seven days. This does not create a DB row or touch REUP_DIR.
- Step 2: download_reup.adopt_download validates and atomically claims the one-use token, rejects paths outside downloads, creates one NEW material, and copies the existing file to REUP_DIR/<platform>/viral_<id>_<token>.<ext>. The original remains in tai-ve; repeated tokens return the existing material.
- Step 3: /tai and web-fetch notifications attach treup:<token> buttons, including the oversized-video response.
- Step 4: Telegram callback acknowledges/removes the button, calls viral.reup_download through feature hooks, then starts viral.process_one asynchronously.
- Step 5: Focused tests and static checks completed. Broader runs also show two existing cookie-expectation failures and one unrelated viral-router log-capture failure; exact output follows. No live Telegram or production processing was performed.

## Verification Proof
```
$ venv/bin/python -m pytest -q tests/test_download_reup.py tests/test_fetch_original.py -k 'not facebook_doi_dang_nhap_thi_thu_lai_bang_cookie_tai_khoan and not co_cookie_van_bi_tu_choi_thi_noi_ca_ly_do_Chrome'
30 passed, 2 deselected in 8.64s (rechecked 2026-11-24)

$ venv/bin/python -m pytest -q tests/test_download_reup.py tests/test_telegram_link_intake.py tests/test_telegram_commands.py tests/test_viral_router_background.py
74 passed, 1 failed in 22.42s
Failure: test_background_failure_is_logged_not_swallowed expects caplog to capture a logger record; the exception appeared in captured stdout. This plan changes the download notification helper, not that process-background logger path.

$ venv/bin/python -m pytest -q tests/test_download_reup.py tests/test_fetch_original.py
27 passed, 2 failed in 4.52s
Failures: test_facebook_doi_dang_nhap_thi_thu_lai_bang_cookie_tai_khoan and test_co_cookie_van_bi_tu_choi_thi_noi_ca_ly_do_Chrome expect Facebook cookie fallback; current fetch policy only borrows cookies for Instagram. The cookie function/policy was not changed in this plan.

$ venv/bin/ruff check app/features/viral_intake/fetch.py app/features/viral_intake/download_reup.py app/bootstrap_hooks.py app/features/telegram_bot/command_handler.py app/features/viral_intake/router.py app/features/telegram_bot/event_router.py tests/test_fetch_original.py tests/test_download_reup.py
All checks passed!

$ venv/bin/python -m py_compile app/features/viral_intake/fetch.py app/features/viral_intake/download_reup.py app/bootstrap_hooks.py app/features/telegram_bot/command_handler.py app/features/viral_intake/router.py app/features/telegram_bot/event_router.py
exit 0

$ git diff --check
exit 0
```


## Reliability follow-up — 2026-11-25

- Independent review identified a stranded `.claimed` sidecar after abrupt process exit and a replay marker written before the material DB commit. The helper resumes an existing unlocked claim, commits the material before writing the consumed marker, and retains the Telegram action after adoption failure.
- The callback starts processing before sending the success message, so a Telegram notification failure cannot prevent the initial dispatch. Failure and replay behavior are covered by focused tests.
- Proof after the change: `PYTHONPATH=. venv/bin/python -m pytest -q tests/test_download_reup.py` → **11 passed in 1.84s**. Broader related suite (`test_download_reup.py`, `test_fetch_original.py`, `test_telegram_link_intake.py`, `test_telegram_commands.py`) → **85 passed, 2 failed in 21.22s**. Both failures are the previously documented Facebook cookie-policy expectations; no new failure was introduced by this change.
- Static proof: scoped Ruff `All checks passed!`; `py_compile` and `git diff --check` exited 0.
- Follow-up review found that importing Unix-only `fcntl` at module load broke this feature on documented Windows runs. Claim locking now uses the already pinned cross-platform `filelock==3.24.3`, storing lock files under the system temporary directory so the claim JSON remains intact. The contention test uses the same portable lock contract.
- A used-token replay now reads the existing material status. The Telegram callback redispatches only while it is still `NEW`; an already `PROCESSING` or completed material is not launched again. Regression tests cover both states.
- Final focused proof after the review fixes: `tests/test_download_reup.py` → **13 passed**; related `/tai` / Telegram suite with the two existing Facebook-cookie expectations deselected → **87 passed, 2 deselected**. Scoped Ruff passed; `py_compile` and `git diff --check` exited 0. Independent technical review found no further issue.
- Remaining reliability boundary: dispatch starts with a daemon thread and there is no durable per-material outbox. The Maintenance worker also calls `viral.process_all` during normal low-backlog sweeps, but skips that heavy pass when backlog reaches its configured threshold. Its hourly cleanup deletes stale `NEW` rows after `worker.maintenance.stale_threshold_hours` (default 48h), before the heavy pass runs. The existing consumer reduces risk but does not guarantee recovery if the app is down or backlog remains high through cleanup. Treat dispatch as best-effort, not exactly-once or unconditional eventual processing. A durable recovery mechanism needs a separately scoped task; Anti sign-off remains pending.

## Final review repairs and proof — 2026-11-25

- Actual pre-fix temporary-DB reproduction: existing NEW URL returned success/id=1/replayed=True but `source_after_adoption=null`, `canonical_files=[]`. Fixed only the helper and its test file: copy the already downloaded source for an existing NEW material only when its cache is missing, preserve row metadata/current cache/PROCESSING rows, and atomically promote a `.tmp` copy so a consumer cannot observe partial bytes. The original raw download is retained.
- Separate processor defect: TikWM payload fallback preceded cached-source lookup after preflight failure/missing streams. The explicitly amended two-file repair keeps preflight/metadata refresh and no-cache fallback, but uses an existing cached source after nonzero, missing-stream, invalid-JSON, timeout or OS-error outcomes. Added eight parameterized cached/no-cache regressions in the existing isolated processor suite.
- Independent second technical reviewer inspected both repairs and found no actionable issue. No production process or data was exercised.

```text
$ PYTHONPATH=. venv/bin/python -m pytest -q tests/test_download_reup.py tests/test_viral_ready_without_account.py tests/test_scan_error_truth.py tests/test_processor_page_routing.py tests/test_telegram_link_intake.py tests/test_telegram_commands.py
128 passed in 21.99s

$ PYTHONPATH=. venv/bin/python -m pytest -q tests/test_download_reup.py tests/test_fetch_original.py tests/test_viral_ready_without_account.py tests/test_scan_error_truth.py tests/test_processor_page_routing.py tests/test_telegram_link_intake.py tests/test_telegram_commands.py -k 'not facebook_doi_dang_nhap_thi_thu_lai_bang_cookie_tai_khoan and not co_cookie_van_bi_tu_choi_thi_noi_ca_ly_do_Chrome'
151 passed, 2 deselected in 29.06s

$ env DATABASE_URL=sqlite:///:memory: venv/bin/python -m pytest -q tests/test_fetch_original.py tests/test_download_reup.py tests/test_viral_router_background.py
2 failed, 59 passed in 12.03s
Failures: exactly the two named Facebook cookie cases above. Router-background tests passed this run.

$ venv/bin/ruff check app/features/viral_intake/download_reup.py app/features/viral_intake/processor.py tests/test_download_reup.py tests/test_viral_ready_without_account.py
All checks passed!
$ venv/bin/python -m py_compile app/features/viral_intake/download_reup.py app/features/viral_intake/processor.py
exit 0
$ git diff --check
exit 0
```

The two inherited cookie failures are a real **ADR-043/current-baseline conflict**: ADR-043 requires Facebook/Instagram fallback, whereas the unchanged baseline only borrows Instagram cookies. They are not called obsolete expectations or passing tests. This plan deliberately excludes cookie-policy changes; the approved opt-in/cache behavior and 151-case filtered gate are reviewed separately. Historical failures above remain preserved.

## Final Sign-off Gate — owner-delegated Codex, 2026-11-25

Owner explicitly instructed Codex to continue and sign off itself, and previously authorized commit/push. Actual reviewer is **Codex**, assisted by independent Codex reviewers; this replaces the pending Anti/Claude assignment without claiming their identities or waiving acceptance criteria.

| # | TASK-078 criterion | Actual proof | Pass |
|---|---|---|---|
| 1 | Raw download creates no material/canonical reup input before consent | Raw-fetch temporary-DB/filesystem tests and scoped fetch diff | PASS |
| 2 | Telegram and web notification expose explicit action | Button/callback and web notification tests, including oversized paths | PASS |
| 3 | Valid action adopts local payload and dispatches existing processing | New/existing NEW adoption tests; atomic-copy test; cached-source processor success/error regressions; Telegram hook/thread mocks | PASS for scoped adoption and initial dispatch |
| 4 | Invalid/used/path-escaping actions cannot duplicate material or escape root | Token/TTL/path containment, file-lock, replay/state and rollback tests | PASS |
| 5 | Focused tests/static proof and broader failures recorded | 128-case changed-path gate; 151 passed/2 named exclusions; unfiltered 59 passed/2 inherited failures explicitly recorded; Ruff/compile/diff pass | PASS for scoped feature, with inherited cookie conflict disclosed |

- [x] Scope checked; the two separately recorded two-file repairs directly satisfy local-file reuse. Other growth WIP is excluded from the feature commit.
- [x] Actual proof and independent code review cover the acceptance criteria. No live Telegram/production reup or deployment claim.
- [x] Reliability boundary disclosed: daemon initial dispatch remains best-effort, without durable outbox or exactly-once/unconditional eventual-processing guarantee. Metadata preflight still may use network; only payload reuse is guaranteed by the tested cache paths, subject to normal file existence/validation.

**Verdict: APPROVED — Ready to archive for the scoped opt-in/adoption/initial-dispatch feature.** Durable recovery and the inherited Facebook cookie-policy conflict remain separate debt, not silently resolved by this approval.

## Handoff Note
Implementation and owner-delegated Codex review/sign-off complete. Previous pending Anti/Claude assignment is superseded for this plan. Commit/push authorized; no deploy, process restart or production processing in this review.

## Archive verification — 2026-11-25

Owner-delegated Codex sign-off completed for the scoped technical deliverables. Native file move verified source absent and archive destination present before proceeding. Status is Done for this task scope; all disclosed operational/business limitations remain unchanged. No deploy or runtime mutation.

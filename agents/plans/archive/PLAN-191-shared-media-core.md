# PLAN-191: Shared media core for reup and Studio

## Metadata
| Field | Value |
|---|---|
| **ID** | PLAN-191 |
| Status | Done — scoped deliverables signed off by owner-delegated Codex; archived 2026-11-25 |
| **Executor** | Codex |
| **Created by** | Codex at the user's explicit direction |
| **Related Task** | TASK-077 |
| **Related ADR** | ADR-061, ADR-007 |
| **Created** | 2026-11-23 |
| **Updated** | 2026-11-25 |

## Goal
Build a small feature-neutral video core for probing, validating, and safely promoting rendered files. Migrate legacy reup and Studio to those primitives while leaving feature-specific decisions in their own modules.

## Context
- `ReupProcessor` currently owns ffprobe parsing, output checks, temp promotion, legacy transforms, optional edit layers, and fallback behavior in one class.
- Studio has its own render graph and separately probes/validates output.
- ADR-061 requires Studio to stay independent from `viral_intake` and places reusable media capabilities in `app/core/media`.
- Exact duplicate detection already occurs before `ReupProcessor`; this plan does not move it into the media core.

## Scope
- `app/core/media/video.py` — add shared `VideoInfo`, probe, validation policy/error, and validate-then-atomic-promote helpers.
- `app/features/viral_intake/reup_processor.py` — delegate metadata/validation/promotion to core; retain preset selection, transformation order, and legacy fallback.
- `app/features/studio/analyze/__init__.py` — use shared probe and map core failures to `StageError`.
- `app/features/studio/render/__init__.py` — use shared output validation/promotion with Studio's existing duration threshold.
- `tests/test_media_video.py` — focused core helper tests.
- Focused existing reup/Studio tests as needed to prove callers preserve their contracts.
- `agents/tasks/TASK-077-shared-media-core.md`, this PLAN, and `agents/handoffs/current-status.md` — workflow evidence.

## Out of Scope
- Download adapters, `/tai`, Telegram/web intake, and adding a new UI action.
- Reordering or changing Buffer scheduling, Studio approval, or target-channel policies.
- Changing crop/preset product behavior, adding transforms, or removing legacy code.
- Replacing Studio's one-pass render graph with ReupProcessor.
- Database/schema changes, production data, deployment, or commit/push.

## Proposed Approach

**Step 1 — Shared contract:** Implement feature-neutral probe metadata and validation/promotion helpers. Core accepts explicit executable, timeout, and validation thresholds; it does not read settings/DB or make publish decisions. Add tests for parsing, invalid inputs, size/dimension/duration gates, and atomic promotion on success/failure.

**Step 2 — Reup integration:** Replace ReupProcessor's duplicate probe/gate/promote implementation with core helpers. Preserve the legacy output thresholds and existing workflow. Add a visible `mode=fast_trim`/fallback marker plus a warning that configured transforms were skipped; do not silently relabel the fallback as a full transformed output.

**Step 3 — Studio integration:** Reuse the same probe in analyze and the same validation/promotion capability in render. Keep Studio's render graph, encoder selection, error policy, and queue transitions unchanged.

**Step 4 — Verification and handoff:** Run focused core, reup, Studio, and static checks. Record exact commands/output here and in TASK-077. Update current-status with completed proof and any remaining review need.

## Risks
| Risk | Level | Mitigation |
|---|---|---|
| Slightly different Reup and Studio validation thresholds | Medium | Keep thresholds explicit caller arguments; test each caller contract. |
| Atomic replacement behavior differs across filesystems | Medium | Promote only within caller's output directory; test failure leaves prior output intact. |
| Fallback warning changes downstream observability | Low | Keep success/path semantics for now; add explicit mode/warning only. |
| Studio render refactor accidentally changes render graph | Medium | Do not edit graph/encoder; replace only probe and final gate/promotion. |

## Validation Plan
- [x] `pytest -q tests/test_media_video.py` (included in the 242-test core/reup run).
- [x] Focused reup tests covering clip/dub/fallback behavior.
- [x] Focused Studio analyze/render tests.
- [x] `ruff check` on changed Python files.
- [x] `git diff --check` and review exact diff/status.

## Rollback Plan
Revert only the files listed in Scope. Existing FFmpeg workflows remain feature-owned; if an integration fails, restore that caller to its prior local probe/gate implementation while retaining tested core helpers only if independently useful. Do not alter production DB or runtime media.

## Execution Notes
- ✅ Step 0: Startup sequence completed; current status, active plan inventory, PLAN-106, relevant ADRs, workflow/rules, and current code paths reviewed. Repository started clean at `cd70186` on `cursor/store-fatcat-actual-cost`.
- ✅ Step 1: Added feature-neutral `VideoInfo`, `VideoOutputPolicy`, `probe_video`, `validate_video_info`, and atomic `promote_video_output` helpers in `app/core/media/video.py`, with focused unit tests.
- ✅ Step 2: Reup delegates probe/quality gate/promotion to core. Its fallback result now reports `mode=fast_trim`, `fallback=true`, skipped stages, warnings, and that configured head trim was not applied; scheduling success semantics remain unchanged.
- ✅ Step 3: Studio analyze and render use the shared probe/output helpers. Studio's render graph, encoder choice, approval, and queue flow remain feature-owned.
- ✅ Step 4: Focused tests and static checks pass; exact proof recorded below. Independent Anti/Claude review remains pending.

**Verification Proof**:
```
$ venv/bin/python -m pytest -q tests/test_media_video.py tests/test_clip_start.py tests/test_dub_layer.py tests/test_subtitle_layer.py
242 passed in 5.12s

$ venv/bin/python -m pytest -q tests/test_studio_pipeline.py
33 passed in 96.27s

$ venv/bin/ruff check app/core/media/video.py app/features/viral_intake/reup_processor.py app/features/studio/analyze/__init__.py app/features/studio/render/__init__.py tests/test_media_video.py
All checks passed!

$ venv/bin/python -m py_compile app/core/media/video.py app/features/viral_intake/reup_processor.py app/features/studio/analyze/__init__.py app/features/studio/render/__init__.py
exit 0

$ git diff --check
exit 0

$ venv/bin/lint-imports
Analyzed 258 files, 800 dependencies. Core should not import features or platform: KEPT.
Studio stages are independent: KEPT. Overall exit 1 because existing Features should be independent contract is BROKEN:
telegram_bot.command_handler -> buffer.queue_job -> buffer.adapter -> buffer.media -> viral_intake.service.
No file in this dependency path was changed by PLAN-191.
```

## Final Sign-off Gate — owner-delegated Codex, 2026-11-25

Owner explicitly instructed “làm tiếp đi êm, sign off luôn đi em”, delegating this completion review/sign-off to Codex in place of the previously pending reviewer assignment. Reviewed by: **Codex**, with an independent Codex technical reviewer; no Antigravity/Claude identity or approval is claimed. Owner also authorized commit/push in the preceding turn; this overrides the earlier commit exclusion only. Deployment and production changes remain outside scope.

| # | TASK-077 criterion | Actual proof | Pass |
|---|---|---|---|
| 1 | Feature-neutral helpers with explicit inputs/results/errors | `VideoInfo`, `VideoOutputPolicy`, `VideoMediaError`; Core isolation contract KEPT | PASS |
| 2 | Reup and Studio share primitives, preserve workflow decisions | Scoped caller diff review; legacy thresholds/presets/transform order and Studio graph/encoder/queue preserved; core/Reup 242 + Studio 33 tests | PASS |
| 3 | Fallback distinguished from full render | `mode=fast_trim`, `fallback=true`, skipped stages, warnings and `head_trim_applied_sec=0` reviewed/tested | PASS |
| 4 | Probe/gates/atomic/caller coverage | Focused suites below; 11 additional temporary offline error/atomic checks passed | PASS |
| 5 | Verification proof recorded | Exact commands/output below and historical Verification Proof section | PASS |

```text
$ venv/bin/python -m pytest -q tests/test_media_video.py tests/test_clip_start.py tests/test_dub_layer.py tests/test_subtitle_layer.py
242 passed in 6.51s
$ venv/bin/python -m pytest -q tests/test_studio_pipeline.py
33 passed in 116.08s
$ venv/bin/ruff check app/core/media/video.py app/features/viral_intake/reup_processor.py app/features/studio/analyze/__init__.py app/features/studio/render/__init__.py tests/test_media_video.py
All checks passed!
$ venv/bin/python -m py_compile app/core/media/video.py app/features/viral_intake/reup_processor.py app/features/studio/analyze/__init__.py app/features/studio/render/__init__.py
exit 0
$ git diff --check
exit 0
$ venv/bin/lint-imports
261 files, 818 dependencies; 3 KEPT / 1 BROKEN.
Core isolation, Studio independence and stages-below-pipeline: KEPT.
Existing Telegram -> Buffer -> viral_intake dependency contract: BROKEN.
```

- [x] Scope checked against the actual diff; unrelated WIP excluded from this plan's commit.
- [x] Proof is actual output and covers the scoped validation plan.
- [x] Independent reviewer found no actionable regression. Every edge of the broken import chain exists in baseline HEAD; no PLAN-191 code introduced it. The unrelated global contract failure is recorded explicitly and is not a failed Core/Studio acceptance criterion.

**Verdict: APPROVED — Ready to archive.** Approval covers the scoped implementation and offline verification. No deployment or production acceptance is claimed.

## Handoff Note
Execution and owner-delegated Codex review/sign-off complete. Previous pending Anti/Claude assignment is superseded for this plan by the direct owner instruction; archival/publication remains recorded in the completion handoff.

## Archive verification — 2026-11-25

Owner-delegated Codex sign-off completed for the scoped technical deliverables. Native file move verified source absent and archive destination present before proceeding. Status is Done for this task scope; all disclosed operational/business limitations remain unchanged. No deploy or runtime mutation.

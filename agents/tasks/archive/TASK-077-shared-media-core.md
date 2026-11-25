# TASK-077: Shared media core for reup and Studio

## Metadata
| Field | Value |
|---|---|
| **ID** | TASK-077 |
| Status | Done — scoped deliverables signed off by owner-delegated Codex; archived 2026-11-25 |
| **Priority** | P1 |
| **Owner** | Codex (user-directed) |
| **Executor** | Codex |
| **Related Plan** | PLAN-191 |
| **Created** | 2026-11-23 |
| **Updated** | 2026-11-25 |

---

## Objective
Create reusable, feature-neutral video inspection and output-validation primitives in `app/core/media`, then use them from both legacy reup and Studio without changing their workflow policies.

## Scope
- Add shared ffprobe metadata, validation, and atomic output-promotion helpers in `app/core/media`.
- Adapt `ReupProcessor` to use those helpers while retaining its legacy preset, optional layers, and fallback policy.
- Adapt Studio analyze/render to use the shared probe and output checks while retaining Studio's render graph and queue behavior.
- Add focused tests for shared helpers and both integrations.
- Record execution proof in PLAN-191 and update current status.

## Out of Scope
- Changing how sources are downloaded or whether a downloaded video is reuped.
- Changing Buffer scheduling, approval, account, or channel behavior.
- Removing legacy crop/preset transformations or changing their product policy.
- Replacing Studio's render graph with the legacy renderer.
- Database/schema changes, production data changes, deployment, or commits.

## Blockers
- None known.

## Acceptance Criteria
- [x] Shared media helpers have explicit inputs/results/errors and no feature/database/settings dependencies.
- [x] ReupProcessor and Studio both use the shared primitives; existing workflow decisions stay in their feature modules.
- [x] Fallback output is identified in the result/metrics so callers can distinguish it from a full render.
- [x] Focused tests cover probe parsing, validation failures, atomic promotion, and caller integrations.
- [x] Verification proof is recorded in PLAN-191.

## Execution Notes
- [x] Step 1: Define shared media helper contracts and focused unit tests.
- [x] Step 2: Migrate ReupProcessor and make fallback outcome explicit.
- [x] Step 3: Migrate Studio analyze/render validation to shared helpers.
- [x] Step 4: Run focused verification and record proof.

## Verification Proof

```
tests/test_media_video.py tests/test_clip_start.py tests/test_dub_layer.py tests/test_subtitle_layer.py: 242 passed in 5.12s
tests/test_studio_pipeline.py: 33 passed in 96.27s
ruff: All checks passed!
py_compile: exit 0
git diff --check: exit 0
lint-imports: Core and Studio contracts KEPT; overall exit 1 from existing Telegram -> Buffer -> viral_intake dependency path (unchanged by this task).
```

## Status History
| Date | Status | Note |
|---|---|---|
| 2026-11-23 | New | User assigned Codex to plan and execute this task. |
| 2026-11-23 | In Progress | PLAN-191 created and execution started. |
| 2026-11-23 | Verified | Shared helpers integrated; focused reup/core and Studio tests plus static checks passed. Independent review/sign-off pending. |
| 2026-11-25 | Verified | Fresh core/reup 242 passed; Studio 33 passed; independent technical review found no actionable regression. Official Claude/Anti review and handoff remain pending. |
| 2026-11-25 | Signed Off | Owner delegated final sign-off to Codex. All five AC PASS; independent review: no findings. Fresh 242 core/Reup + 33 Studio tests pass; scoped static checks pass. Baseline global import-contract failure documented separately. APPROVED — Ready to archive. |

## Owner-delegated final review — 2026-11-25

The owner's direct “làm tiếp ... sign off luôn” instruction supersedes the pending reviewer assignment for this task. Actual reviewer: Codex, assisted by an independent Codex technical reviewer; no Anti/Claude attribution is claimed. PLAN-191 contains the complete criterion-by-criterion sign-off and fresh proof: **242 passed in 6.51s**, **33 passed in 116.08s**, Ruff pass, py_compile/diff check exit 0. Core/Studio import contracts KEPT; unrelated baseline Telegram/Buffer coupling remains documented. Commit/push authorized by the preceding owner request; no deploy or production change.

## Archive verification — 2026-11-25

Owner-delegated Codex sign-off completed for the scoped technical deliverables. Native file move verified source absent and archive destination present before proceeding. Status is Done for this task scope; all disclosed operational/business limitations remain unchanged. No deploy or runtime mutation.

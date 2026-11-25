# TASK-078: Optional reup action after original download

## Metadata
| Field | Value |
|---|---|
| **ID** | TASK-078 |
| Status | Done — scoped deliverables signed off by owner-delegated Codex; archived 2026-11-25 |
| **Priority** | P1 |
| **Owner** | Codex (user-directed) |
| **Executor** | Codex |
| **Related Plan** | PLAN-192 |
| **Related ADR** | ADR-043, ADR-068, ADR-007 |
| **Created** | 2026-11-23 |
| **Updated** | 2026-11-25 |

## Objective
Keep `/tai` and web original downloads as raw downloads by default, while offering an explicit Telegram opt-in to submit the already downloaded file into the existing viral/reup processing flow.

## Scope
- Persist short-lived opt-in metadata beside the downloaded file without creating a `ViralMaterial` before consent.
- Show an inline `Đưa vào reup` action for Telegram `/tai` and web-fetch completion notifications, including files too large to send as Telegram video.
- Validate token and path, adopt the existing local file into the canonical reup input location, create one material, and dispatch existing processing via feature hooks.
- Make duplicate callback handling safe and preserve the user's original `tai-ve` file.
- Add focused tests for consent boundary, token/path validation, adoption, and callback wiring.
- Record proof in PLAN-192 and current-status.

## Out of Scope
- Automatically reup when a file is downloaded or when a bare link is sent.
- Changing `/tai` download rules, maximum size, or Drive copy behavior.
- Changing processor, caption, scheduling, target-page, or Studio policies.
- Database migrations, deleting downloads, production data edits, deployment, or commit/push.

## Acceptance Criteria
- [x] Successful raw download still creates no material or canonical reup input.
- [x] Both notification paths expose an explicit action without changing raw download behavior.
- [x] A valid action adopts the existing file and dispatches existing processing without downloading the media payload again.
- [x] Invalid, missing, or already-used tokens do not create duplicate materials or access paths outside downloads root.
- [x] Focused tests and static checks pass; exact output and broader existing test failures are recorded in PLAN-192.

## Blockers
- None known.


## Verification Proof

See PLAN-192 Verification Proof, Reliability follow-up and final review. Latest changed-path gate: **128 passed in 21.99s**; full related filtered gate **151 passed, 2 deselected in 29.06s**. Unfiltered fetch/adoption/router gate **59 passed, 2 failed in 12.03s**, exactly the inherited Facebook cookie-policy conflict. Scoped Ruff, py_compile and diff check passed. Owner-delegated Codex sign-off is APPROVED for scoped opt-in/adoption/initial dispatch; best-effort daemon dispatch remains explicit.

## Status History
| Date | Status | Note |
|---|---|---|
| 2026-11-23 | New | Owner authorized Codex to implement the optional reup action. |
| 2026-11-23 | Verified | Explicit opt-in adoption and notification/callback wiring implemented; independent review pending. |
| 2026-11-25 | Verified | Portable locking and replay retry for still-NEW material added; 13 focused and 87 related tests passed (2 known cookie tests deselected). Independent technical review found no regression; durable dispatch and official sign-off remain pending. |
| 2026-11-25 | Signed Off | Owner delegated sign-off to Codex; independent review found two payload-reuse defects, now repaired/tested in separate two-file changes. 151 passed/2 disclosed inherited cookie exclusions; all scoped AC PASS. APPROVED — Ready to archive. |

## Owner-delegated final sign-off — 2026-11-25

Codex reviewed all five criteria with independent Codex technical reviewers; exact acceptance table and fresh commands/output are in PLAN-192. The direct owner continuation/sign-off instruction supersedes the pending Anti/Claude assignment and prior commit exclusion, without claiming their identities or deployment acceptance. Existing NEW materials now adopt a missing cached source atomically; processor preflight still runs but cannot take a second payload fallback before reusing available cache. Original raw downloads/metadata/PROCESSING rows and no-cache fallback are preserved. Approval does not promise durable/exactly-once dispatch or resolve the inherited ADR-043/Facebook-cookie conflict. No live processing, restart or production-data change.

## Archive verification — 2026-11-25

Owner-delegated Codex sign-off completed for the scoped technical deliverables. Native file move verified source absent and archive destination present before proceeding. Status is Done for this task scope; all disclosed operational/business limitations remain unchanged. No deploy or runtime mutation.

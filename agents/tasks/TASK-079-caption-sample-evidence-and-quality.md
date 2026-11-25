# TASK-079 — Recover fixed caption evidence and clear factual failures

| Field | Value |
|---|---|
| ID | TASK-079 |
| Status | Blocked by missing exact source assets; no execution/generation started |
| Priority | P1 |
| Owner / reviewer | Codex under owner's 2026-11-25 continuation/sign-off delegation |
| Related plan/task | PLAN-190 / TASK-076, AC8 and AC9 |
| Created | 2026-11-25 VN |

## Why this follow-up exists

Final owner-delegated Codex review completed and REJECTED the current 15-sample caption batch: 9 PASS, 4 FAIL, 2 SOURCE-PENDING. This task records the failed acceptance follow-up required by the workflow; it is not an approval or a new AI-call budget.

Evidence and exact scores: `reports/ai-caption-repair-20261121/signoff-review-20261125.md`. The original `drafts.json` and `sample_manifest.json` remain unchanged.

## Required work / acceptance

- [ ] Recover exact source clips 2033, 2032 and 2061; verify each original manifest SHA256/byte count. Never substitute another video or infer source contents from a title/transcript alone.
- [ ] Preserve the prior 15 outputs, attempts and provider history. Use the already committed Step 2 factual-prompt safeguards; no production keyword rule or forced question.
- [ ] Before more generation, record a safe reproducible harness and explicit per-sample remaining/amended attempt budget in PLAN-190. The original one-rewrite limit is unchanged by this follow-up task. Never run the old AST-only mock diagnostic as generation proof.
- [ ] Correct and re-review 2085/2071/2061/2084, and substantiate 2033/2032. Review all 15 selected final outputs together; each must score >=8/10 and facts 2/2 before AC8 passes.
- [ ] Only after acceptance, perform any separately authorized style rollout/readback with saved before/after values and caller coverage. No publication or bulk rewriting is implied.

## Blocker proof — 2026-11-25

Read-only bounded search of `/tmp` and `/home/vu`, without following symlinks and excluding `.git`, node_modules, virtualenvs and development caches: 10,103 directories / 50,880 files; complete=true, errors=[], elapsed=5.289s. Exact basenames, material/video IDs and manifest byte sizes were checked to catch renamed copies. Candidate files=0, therefore no SHA match available. This does not claim absence on remote/other unsearched storage.

No provider/network/download, replacement asset, production action or file deletion. PLAN-190 stays active and REJECTED for sample acceptance; completed technical changes are signed and published separately.

## Boundaries

No implicit extra generation beyond PLAN-190's budget, no live material service/router/worker, no RPA/browser/cookie fallback, no live settings/caption/schedule writes, no bot restart or growth revival. A later generation pass requires copied/hash-checked source media, redirected temporary/state paths, read-only settings and mocked notifier/scheduler boundaries.

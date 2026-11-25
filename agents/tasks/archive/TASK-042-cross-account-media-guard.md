# TASK-042: Cross-account media publish guard

| Field | Value |
|---|---|
| **ID** | TASK-042 |
| **Plan** | PLAN-041 |
| Status | Done — scoped deliverables signed off by owner-delegated Codex; archived 2026-11-25 |
| **Assignee** | Codex (backend) · Claude Code (UI badge/handoff nếu cần) |
| **Priority** | P1 |
| **Created** | 2026-07-24 |
| **Requested by** | Owner |

## Objective

Chặn cùng một video/media được đăng bởi nhiều account (hoặc tạo job trùng nội dung) — bổ sung lớp ngoài `dedupe_key` hiện tại (chỉ unique trong **1 account**).

## Acceptance Criteria

- [x] Không tạo được job thứ 2 (PENDING/RUNNING/DONE/DRAFT/AI/AWAITING) cùng `content_hash` trên **cùng platform**, ngoại trừ fan-out cùng material sang Page khác đã được ADR-020 phê duyệt; cùng Page vẫn chặn.
- [x] Viral ingest: `viral_material_id` gate + set trên Job
- [x] Manual `create_job` / bulk: hash + assert trước insert
- [x] FAILED không chặn recreate
- [x] Migration `f4a1b2c3d4e5` + partial unique indexes Postgres
- [x] Tests `tests/test_cross_account_media_guard.py` — 4 passed
- [x] UI badge skip dup / job details hash (Phase 3)

## Out of Scope

- Anti-dupe visual ffmpeg (đã có ReupProcessor).
- Topic dedup Threads news (đã có).
- Chặn caption trùng text-only (không media).

## Blockers

- None for implementation. Original platform/indefinite policy is qualified by the approved same-material/different-Page fan-out exception in ADR-020. Anti sign-off and Claude handoff/archive remain pending.

## Completion verification — 2026-11-25

`PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -p no:cacheprovider tests/test_cross_account_media_guard.py tests/test_source_fanout.py tests/test_cashback_plan060.py -q` → **37 passed in 10.75s**, exit 0. This reconciles existing guard behavior with ADR-020; no implementation or migration change.

**Execution Done. Cần Claude Code verify + handoff.**

## Owner-delegated final sign-off — 2026-11-25

All seven criteria PASS under the ADR-020 same-material/different-Page exception. Codex plus an independent Codex technical reviewer reviewed guards, JobService/processor, migrations and actual guard UI source; fresh combined suite 37 passed in 10.75s. Historical local PostgreSQL migration proof is preserved without claiming a fresh production-schema inspection. Owner's direct instruction supersedes the pending reviewer assignment; reviewer identity is Codex, not Anti/Claude. Complete criterion table in PLAN-041. **APPROVED — Ready to archive.**

## Archive verification — 2026-11-25

Owner-delegated Codex sign-off completed for the scoped technical deliverables. Native file move verified source absent and archive destination present before proceeding. Status is Done for this task scope; all disclosed operational/business limitations remain unchanged. No deploy or runtime mutation.

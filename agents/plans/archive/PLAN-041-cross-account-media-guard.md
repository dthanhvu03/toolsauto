# PLAN-041: Cross-account media publish guard

| Field | Value |
|---|---|
| **ID** | PLAN-041 |
| **Task** | TASK-042 |
| Status | Done — scoped deliverables signed off by owner-delegated Codex; archived 2026-11-25 |
| **Executor** | Codex |
| **Created** | 2026-07-24 |

> Policy clarification (2026-11-25): the platform-wide policy below describes the original July implementation. Approved **ADR-020** later permits fan-out of the **same material** to different target Pages, with per-Page DB uniqueness (`l0a7b8c9d0e1`). Manual uploads and other materials with the same hash remain guarded. Apply ADR-020 when assessing current acceptance; do not restore the original blanket guard.

## Problem

Hiện có:

| Lớp | Phạm vi | Gap |
|---|---|---|
| `(account_id, dedupe_key)` unique | 1 account | Acc B vẫn đăng cùng file |
| Claim atomic + mutex | 1 job / account+platform | Không chặn nội dung trùng |
| Reup anti-dupe | Biến đổi vs bản gốc viral | Không chặn cross-account |
| Dispatcher idempotency | Retry cùng job | Không chặn job khác |

Owner muốn: video đã (sắp) đăng account A → account B không đăng lại / không bốc nhầm cùng nội dung.

## Recommended design (default nếu Owner không chọn khác)

**Policy mặc định đề xuất:**

- Unique key = `sha256(file bytes)` trên job media (sau reup nếu có).
- Scope = **cùng `platform`** (facebook vs threads tách silo).
- Trạng thái chặn = job `PENDING | RUNNING | DONE` (không chặn theo `FAILED` / `INVALID` cũ — cho phép retry path tạo mới nếu cần).
- Viral: thêm `jobs.viral_material_id` (nullable FK) + partial unique: 1 material → 1 active job.

### Phương án so sánh

| | A. File content hash | B. Chỉ `viral_material_id` | C. Hybrid (khuyến nghị) |
|---|---|---|---|
| Phức tạp | TB | Thấp | TB+ |
| Cover manual upload | Có | Không | Có |
| Cover viral | Có | Có | Có |
| Rủi ro false positive | File copy đổi 1 byte → khác hash (OK); reup khác hash theo design | Thấp | TB |
| Rollback | Drop index/cột | Drop FK | Drop cả hai |

**Chọn C.** Phase 1 ship B + hash gate ở `JobService.create_job` / viral processor (không bắt buộc unique index hash ngay nếu sợ lock; ưu tiên app-level check + unique index khi ổn).

## Scope (Codex)

### Phase 1 — App-level gate (ít rủi ro)

1. Helper `media_content_hash(path) -> str` (sha256 stream, chunked).
2. Cột nullable: `jobs.content_hash`, `jobs.viral_material_id` (+ Alembic).
3. Trước `db.add(job)`:
   - Nếu có `viral_material_id` và đã tồn tại job active cùng material → raise / skip rõ message.
   - Nếu có `content_hash` và đã tồn tại job active cùng `(platform, content_hash)` khác hoặc cùng account → skip.
4. Viral processor: set `viral_material_id=mat.id`, hash file `_reup` trước create job.
5. Manual / bulk create: hash sau copy file.
6. Tests: create 2 jobs same hash different accounts → job 2 bị chặn; different platforms → OK.

### Phase 2 — DB enforce (sau verify Phase 1)

- Unique index partial Postgres:  
  `(platform, content_hash) WHERE content_hash IS NOT NULL AND status IN ('PENDING','RUNNING','DONE')`  
  (cú pháp partial unique theo status — nếu Postgres version/limit khó: unique `(platform, content_hash)` + app chỉ set hash khi active, clear khi FAILED).
- Unique partial `(viral_material_id) WHERE viral_material_id IS NOT NULL AND status IN (...)`.

### Phase 3 — UI/Handoff (Claude Code)

- Badge / toast khi skip dup.
- Job details hiện `content_hash` ngắn + link material nếu có.
- Update `current-status.md`.

## Files (ước lượng)

- `alembic/versions/*_job_content_hash_viral_fk.py`
- `app/core/database/models/jobs.py`
- `app/core/queue/job.py`
- `app/features/viral_intake/processor.py`
- `tests/test_cross_account_media_guard.py`
- (Phase 3) templates job/viral

## Risks

| Rủi ro | Xác suất | Tác động | Mitigation |
|---|---|---|---|
| Reup đổi hash → cùng viral vẫn tạo 2 job nếu chỉ dựa hash | TB | TB | Bắt buộc `viral_material_id` gate |
| Backfill full disk chậm | TB | Nhẹ | Lazy hash, không full scan Phase 1 |
| Unique index conflict job DONE cũ trùng hash | TB | TB | Partial index / chỉ enforce job mới; Owner quyết định keep oldest |
| Claim “bốc nhầm” | Thấp | — | Không đổi claim; job vẫn bind `account_id` |

## Owner decisions (LOCKED 2026-07-24)

1. Scope unique: **platform** (facebook ≠ threads)
2. Cửa sổ: **mãi** — DONE (và active statuses) chặn vĩnh viễn
3. FAILED / CANCELLED: **cho tạo lại** cùng hash

Active blocking statuses: `PENDING | RUNNING | DONE | DRAFT | AI_PROCESSING | AWAITING_STYLE`

## Status

**Verified** — Phase 1 and Phase 3 acceptance are checked in TASK-042; implementation commit `c0b7ca7` exists locally. Claude/Anti handoff and archive remain pending.

## Verification (Phase 1)

```text
alembic upgrade head → f4a1b2c3d4e5 OK (local Postgres)
pytest tests/test_cross_account_media_guard.py -q → 4 passed
```

## Status

**Verified — Phase 1 + Phase 3 implemented** (Owner locked policy 2026-07-24); handoff/archive pending. Rechecked 2026-11-25: `tests/test_cross_account_media_guard.py` → 5 passed in 2.35s; `tests/test_media_ui_consistency.py` → 5 passed in 1.65s.

### Completion follow-up — 2026-11-25

Read-only reconciliation confirmed that ADR-020 intentionally supersedes the original platform-wide fan-out restriction. No code, migration, data or policy was changed.

```text
$ PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m pytest -p no:cacheprovider tests/test_cross_account_media_guard.py tests/test_source_fanout.py tests/test_cashback_plan060.py -q
37 passed in 10.75s
exit 0
```

The command also checks PLAN-060's offline contracts; it does not provide that plan's real-chat screenshots/acceptance. PLAN-041 execution remains Verified, with official Anti sign-off and Claude handoff/archive pending.

**Execution Done. Cần Claude Code verify + handoff.**

## Final sign-off — Codex under direct owner delegation, 2026-11-25

Owner instructed Codex to continue and sign off itself. This supersedes the pending Anti/Claude reviewer assignment for this completion review; actual reviewers are Codex and an independent Codex technical reviewer, not Antigravity/Claude. Earlier owner commit/push authorization applies.

| # | TASK-042 criterion | Actual proof | Pass |
|---|---|---|---|
| 1 | Duplicate hash guard in six active/done states | `content_hash.py`, guard/fan-out tests; approved ADR-020 same-material/different-Page exception retained | PASS |
| 2 | Viral material gate and Job ID | Guard plus processor assigns hash/material ID before insert | PASS |
| 3 | Manual/bulk hash and pre-insert guard | JobService create/bulk paths reviewed; guard tests | PASS |
| 4 | FAILED allows recreation | Excluded from blocking statuses; regression test | PASS |
| 5 | Migration/partial unique indexes | `f4a1b2c3d4e5` and ADR-020 `l0a7b8c9d0e1` reviewed, including COALESCE per Page; historical local PostgreSQL upgrade proof above | PASS |
| 6 | Guard tests | Fresh combined guard/fan-out/PLAN-060 suite: 37 passed in 10.75s | PASS |
| 7 | Skip badge/error and hash/material UI | Source reviewed: `job_row.html` guard error, `job_details.html` hash/material link, `viral_row.html` duplicate badge | PASS |

- [x] Scope and ADR-020 policy exception checked; no source/migration/policy mutation in this review.
- [x] Proof is actual command output/source inspection. Earlier media-UI tests concern upload formats; guard-specific UI acceptance here is supported by the actual guard UI source, not mislabeled tests.
- [x] No claim of a fresh production-schema migration or live publication test.

**Verdict: APPROVED — Ready to archive.** Handoff/reviewer gate completed by owner-delegated Codex; later operational stop instructions remain in force.

## Archive verification — 2026-11-25

Owner-delegated Codex sign-off completed for the scoped technical deliverables. Native file move verified source absent and archive destination present before proceeding. Status is Done for this task scope; all disclosed operational/business limitations remain unchanged. No deploy or runtime mutation.

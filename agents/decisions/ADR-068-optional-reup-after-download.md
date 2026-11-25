# ADR-068 â€” Explicit opt-in to reup a downloaded original

- Date: 2026-11-23
- Status: Accepted by owner instruction
- Related: ADR-043, ADR-007, PLAN-192, TASK-078

## Context
ADR-043 intentionally makes `/tai <link>` and the web original-download form download-only: no `ViralMaterial`, processing, caption, or publish queue side effects. The owner wants the shared viral/reup core callable from download, Studio, and other feature flows, with each entry point retaining its own behavior. For this task the concrete request is to offer reup after a download without making download itself opt in implicitly.

## Decision
1. A successful original download remains raw by default. It does not create a DB material, place a file in the reup intake directory, or start processing.
2. Telegram `/tai` and web-fetch completion notifications may show an explicit inline `Đưa vào reup` action. Pressing that action is the user's consent to create and process one viral material.
3. The action carries only an opaque one-use token, valid for seven days. Server-side metadata points to the already downloaded file. The opt-in handler validates the token and confirms the file resolves inside `DOWNLOADS_DIR` before adopting it.
4. On valid opt-in, the handler creates the material and copies the existing file into the canonical source location consumed by the current viral processor. It preserves the original download and calls the existing processing hook; it does not create a second media download.
5. Duplicate or replayed callbacks must not create duplicate records. Existing URL/material uniqueness and the token's consumed state determine the result.
6. Caption, Studio routing, processing, destination selection, scheduling, and publish approval remain governed by the existing viral pipeline.

## Consequences
- ADR-043 remains true for a download with no button click; this decision adds an explicit user-selected transition into that pipeline.
- The server stores a small sidecar metadata file next to each successful download; its action expires after seven days. No new database schema is required.
- The existing processor may still perform its metadata preflight; only the media payload download is reused.

## Rejected alternatives
- Automatically enqueue every successful download: violates download-only default and makes `/tai` have hidden production side effects.
- Put URL/path directly in Telegram callback data: callback size constraints and unnecessary path disclosure; use opaque token instead.

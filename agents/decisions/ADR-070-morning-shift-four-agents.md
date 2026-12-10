# ADR-070 — Một điều phối và ba agent chuyên trách Morning shift

Date: 2026-11-27 Asia/Saigon. Status: Accepted — failure fix runtime-applied 2026-11-28 09:13 VN; current shift active, passes2-3 stopped at classifier schema error; business outcome pending. PLAN199/TASK084.

## Context / decision

Owner yêu cầu ba agent lọc/phân loại/hành động và một điều phối, đã chốt thiết kế rồi yêu cầu «oke code đi em».
Bốn context/prompt/output riêng trong một runtime/state owner. Coordinator quản bước/budget/checkpoint; Filter giữ/loại có bằng chứng; Classifier facts-only; Action chọn/soạn từ facts bất biến và duy nhất được capability gửi qua executor cũ.
Code giữ account/policy/claim/quota/unknown/deadline/verified proof. Handoff versioned ràng buộc snapshot/lane/account/shift/payload, persist trước HTTP. Tối đa4HTTP/lượt, không retry ngầm. Không worker/daemon/scheduler/broker/DB/account mới.

## Alternatives / consequences

Một prompt toàn bộ không đáp ứng phân vai. Bốn process độc lập tăng tranh state/profile và duplicate submit, không chọn.
Bốn role calls tăng chi phí/độ trễ, giới hạn bằng early-exit, caps và deadline. Không đảm bảo bốn ý kiến đều đúng.
Role payload/capability là ranh giới nghiệp vụ, không phải sandbox bảo mật giữa process.
Store hold/profile-lock gate giữ nguyên. Real model/browser/canary và áp dụng runtime cần quyền riêng.

## Implementation evidence — 2026-11-27 13:01 VN

PLAN199 implementation software-verified:291combined tests passed, socket attempts0, eight fake examples and final source hashes. Runtime not applied; real model/browser/claim behavior remains unproved.180s admission/postreturn budget is not a hard wall-clock cancellation guarantee. Existing policy/account/financial boundaries unchanged.

## Runtime failure fix evidence — 2026-11-28

The owner-approved repair restores explicit role caps and propagates `profile_owned=True` only from the default Morning submit callback after account identity verification. New-shift cleanup closes only a stale `draft`; `intent`, `unknown`, and unrecognized phases remain untouched. Ordinary claim/status checks and the Store hold are unchanged.

Actual offline proof: 334 Morning + Threads-growth + continuous tests passed in 8.31s with `SOCKET_ATTEMPTS=0`; Ruff, AST, baseline hashes, and five-file scope checks passed. Detailed proof is in `experiments/first-30k-20261125/runtime-fix-20261128/REPORT.md`. This fix has not been loaded into a runtime; no live posting or business outcome is claimed.

## Runtime application evidence — 2026-11-28 09:13 VN

Owner later authorized running the verified build. Preflight and backups passed; one existing Morning process (PID1589760) started for the standard four-hour shift. Startup closed the expired draft with a receipt and preserved existing safety state. Its first pass filtered out all posts; Store remained held. No new public reply or business result is verified. See `experiments/first-30k-20261125/runtime-fix-20261128/apply-20261128T020749Z/APPLICATION.md`.

The second pass reached Coordinator, Filter, and Classifier, then failed with `invalid_schema:duplicate_or_foreign_post_id`; Action did not run. The log confirmed no post was sent. Runtime PID1589760 remained active at09:19VN; no customer or revenue result is verified.

The third pass failed at the same Classifier validation with `invalid_schema:duplicate_or_foreign_post_id`; Action did not run. PID1589760 remained active at09:22VN. No new reply, customer, or revenue result is verified.

# PLAN-198 — Morning shift: phân tích có bằng chứng và khép vòng hành động

Executor: Codex. TASK-083. Date: 2026-11-27 Asia/Saigon. Status: Verified — software only; Claude Code verify/handoff pending; runtime not applied.

## Owner instruction / startup

Chủ bot giao trực tiếp: «em làm luôn đi em», kèm toàn bộ prompt sửa vòng quan sát → đánh giá → hành động → học kết quả. Áp dụng ngoại lệ owner-directed đã ghi trong PLAN-193/194 cho đúng phạm vi yêu cầu này; không nhận chữ ký Anti/Claude. Đã đọc current-status, inventory plans/tasks active và archive, đầy đủ PLAN-196/197, RULES, WORKFLOW và ADR-066/067 trước sửa code. WIP có sẵn giữ nguyên.

## Scope

Ba file code/test:
1. `experiments/first-30k-20261125/morning_shift.py`: orchestration, nhật ký versioned, truy vấn theo kết quả model, doc_them có giới hạn, nháp linkless theo policy; bảo toàn submit guards.
2. `experiments/first-30k-20261125/morning_analysis.py`: helper thuần cho schema phân tích, bằng chứng, diagnostic an toàn và dữ kiện học; không I/O/network.
3. `tests/test_morning_shift.py`: regression và ví dụ giả cho từng nhánh.

Docs/proof: PLAN này, TASK-083, current-status, MORNING-SHIFT-SPEC.md và proof trong `experiments/first-30k-20261125/closed-loop-20261127/`.

Không sửa browser/shared policy, lịch, tài khoản, sản phẩm, giá/ví/schema khách. Không restart/stop ca, mở browser thật, gọi Xingchi/vendor thật, gửi thật, commit/push/archive. Không tự coi việc triển khai là quyền bật thêm loại hành động.

## Execution sequence

1. Lưu baseline/hash; thống nhất schema nhỏ, phân biệt empty/invalid/truncated/timeout/request error với valid skip. Lý do/bằng chứng theo từng bài, không đổi chon=0 thành mọi bài khac.
2. Kết nối parser mới; nhật ký versioned chỉ học từ record hợp lệ, tách feed/query, query đề xuất có nguồn bằng chứng. Không dùng buyer=len(posts) hoặc raw token làm open_need.
3. Nối bo_qua/doc_them/hoi_ro/ho_tro/de_nghi. Đọc thêm có giới hạn và blocked_capability rõ; mọi nháp công khai dùng chung claim/quota/unknown theo tài khoản, policy chặn phải hiện rõ. Không giảm điều kiện món hoặc gửi.
4. Test socket-blocked trên dữ liệu tạm, reviewer độc lập, lint/AST/scoped diff; ví dụ cô lập cho từng nhánh; cập nhật đặc tả/proof/handoff.

## Acceptance / proof required

- Phân tích lỗi không thành valid skip; diagnostics giới hạn và redact secrets.
- Nhãn riêng, bằng chứng, lý do, dữ kiện thiếu được giữ đúng; lịch sử cũ được nhận diện legacy và không làm nguồn học đã xác nhận.
- Keyword từ model chỉ được dùng khi gắn với quan sát đã kiểm chứng; feed không làm sai số liệu query.
- doc_them có tiếp tục/giới hạn; hoi_ro/ho_tro tạo nháp chỉ khi policy cho phép; blocked_policy tách khỏi không có nhu cầu.
- Submit: atomic state, current account/target, intent/unknown, deadline/stop, PLAN194 claim/record và full reply-parent/content/link proof còn nguyên.
- Baseline và final suite thực tế, 0 live socket attempts, source/runtime boundaries và next apply conditions được ghi tại đây.

## Risks / rollback

Output cũ không lưu raw nên không thể quy nguyên nhân cho 13 lần bo_qua lịch sử. Schema mới có thể bị model thật trả sai: fail closed, không gọi thật trong triển khai. Khả năng đọc ảnh không có thì báo blocked_capability. Rollback chỉ source theo baseline đã lưu, không rollback/ghi đè state hoặc ledger sản xuất. Bản trên đĩa chỉ được áp dụng khi chủ bot cho phép restart sau kiểm tra intent/unknown.

## Execution Notes / Verification Proof

### Steps 1–3 — implementation / initial verification

- Baseline read-back: five source/policy copies matched byte-for-byte; hashes and preexisting PID/shift metadata in `closed-loop-20261127/baseline-manifest.json`. Original Morning source SHA256 `f13b86aa5be96d031b4bd171cd4c2b25c4e69539880a658291a86de5f1da1578`.
- Added pure strict JSON protocol with per-post evidence, explicit empty/invalid/truncated/timeout/request errors, bounded redacted diagnostic. Live path never falls back to the old line parser. Legacy helpers remain for compatibility tests only.
- Research schema v2 learns only validated records, separates feed/actual query, persists model query with cited relevant unresolved records; legacy rows tagged v1 without discarding safety/history fields. One model request per research pass, same one ReadTimeout retry; output budget explicitly bounded at 2400 tokens to fit the per-post schema (was 480).
- doc_them persists one pending exact-target read for the next pass, then one reevaluation; missing media/parent capability and repeated doc_them are explicit blocks. Linkless hoi_ro/ho_tro drafts retain policy, claim, full body/parent proof and unknown guards. No policy file changed.
- Initial combined run before updating four intentional old test expectations: `4 failed, 209 passed in 20.77s`, `SOCKET_ATTEMPTS=0`. Failures covered prior shortlist exclusion, legacy schema annotation, valid_skip naming, and an out-of-scope synthetic context example. No failure was hidden as a live skip.
- After meaningful expectation/context updates and two extra regressions, isolated Morning suite: `54 passed in 2.70s`, global socket connect/connect_ex denied, `SOCKET_ATTEMPTS=0`; Ruff tests passed. Final combined suite and independent review pending.

### Preserved policy/runtime blockers

- Existing policy holds Store paid promotion and supplies only the us28qt shared ledger. Store public actions are reported `blocked_policy` (`store_sales_hold` / `store_account_guard_unavailable`), never silently granted a new account guard.
- Existing `continuous.runtime()` requires profile_unlocked, while before-submit claim sees the browser open. No runtime guard is overridden or bypassed in this change. A real rejection is preserved with exact blocked reasons; live claim/browser integration remains a canary gate, not something offline tests prove.
- The historical 13 bo_qua responses were not persisted as raw model text; their cause cannot be reconstructed. Tests demonstrate new diagnostic separation, not a retroactive diagnosis.

No claim of live behavior, publication, acquisition or business outcome.

### Step 4 — recovered continuation and final verification (2026-11-27 11:52 VN)

- Resumed the owner's unfinished implementation instruction from chat “Rà soát đặc tả Morning shift (2)”. No new scope or runtime authority inferred. Recovered 221-pass suite and verified all source hashes matched; original proof retained as pre-clarification-suite-*.
- A final read-only review reproduced one additional defect: a sales sentence was accepted as hoi_ro and became draft_ready/still_fits=true. Fixed within the same three source/test files with nine finite missing-field/question pairs and shared valid_clarification; both parser and saved-draft validation reject ads, wrong-topic questions, appended clauses and unsupported missing. Added 24 regression cases. REVIEW.md records review and intermediate failures honestly.
- Current final source hashes match suite-result.json, examples.json and verification.json. browser.py, continuous.py and continuous-policy.json match the preimplementation baseline byte-for-byte. The scoped-source.diff includes exactly morning_shift.py, new morning_analysis.py and test_morning_shift.py; whitespace checks pass.
- Updated MORNING-SHIFT-SPEC.md to describe disk code, strict statuses/schema, v2 learning, bounded next-query/context, linkless actions, finite clarification/support contracts, policy blocks and application conditions. Added EXAMPLES.md + examples.json and reproducible proof runners.

Actual command (from /home/vu/toolsauto, WSL):

```sh
PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/closed-loop-20261127/suite-runner.txt
```

Actual output:

```text
PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/closed-loop-20261127/suite-runner.txt
pytest.main arguments: ['tests/test_morning_shift.py', 'tests/test_threads_growth.py', 'tests/test_first30k_continuous.py', '-q', '-p', 'no:cacheprovider', '--tb=short']
........................................................................ [ 29%]
........................................................................ [ 58%]
........................................................................ [ 88%]
.............................                                            [100%]
245 passed in 14.62s
SOCKET_ATTEMPTS=0
```

The runner blocks socket.connect/connect_ex before pytest.main; browser/model/DB/state fixtures use fakes or temporary paths. AST parse passed for all three scoped files. The earlier proof-runner-only isatty failure is retained in runner-initial-suite-*; it was repaired before the old 221-pass run.

```sh
venv/bin/ruff check --no-cache experiments/first-30k-20261125/morning_shift.py experiments/first-30k-20261125/morning_analysis.py tests/test_morning_shift.py
```
```text
All checks passed!
```

```sh
PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/closed-loop-20261127/examples-runner.txt
```
```text
OFFLINE_EXAMPLES=7
bo_qua: valid_skip
doc_them: pending_context -> draft_ready
hoi_ro: draft_ready
ho_tro: draft_ready
de_nghi: draft_ready
blocked_policy: blocked_policy
blocked_capability: pending_context -> blocked_capability
ERROR_STATUSES=empty_output,invalid_json,truncated_output,timeout
SOCKET_ATTEMPTS=0
```

The public examples use a fake browser and injected fake claim/record, each exactly once. No actual browser session/model/vendor request, public action or production state write was performed by verification.

| Acceptance | Evidence |
|---|---|
| Analysis failure distinct from valid skip; bounded redacted diagnostics | Parser regressions, suite-output.txt, four error examples |
| Per-post evidence/reason/state retained; legacy not confirmed learning | v2 observations, choose-zero/legacy/resolved tests, baseline diff |
| Model next query affects later research; feed/query provenance separate | next_query tests and hoi_ro/de_nghi examples with source=validated_model |
| doc_them continues once or reports capability/budget block | doc_them + blocked_capability examples, budget/rediscovery tests |
| Public drafts respect policy, claim/unknown/full proof | Shared/linkless guard tests; policy-block example; REVIEW.md |
| Final bounded scope/source/runtime proof | verification.json, scoped-source.diff, source hashes and REVIEW.md |

### Confirmed defects versus historical uncertainty

Confirmed from saved baseline: read_decision defaulted missing/invalid action to bo_qua; _observe counted len(posts) as buyers and raw token matches as open_need; research was saved before validated model results; only de_nghi could progress to a draft. The new protocol addresses these defects. The historical 13 bo_qua replies were not retained raw, so their individual cause and actual unmet demand cannot be reconstructed.

### Application conditions / remaining gates

- Software verification is complete. This is not live-model or live-publication proof and not a customer/revenue result.
- Read-only snapshot at 11:51 VN: PID 4152400 still existed, ready phase null, counters 3/0 (preexisting), started_at 08:41:36 VN and ends_at 12:41:36 VN on 27/11/2026. No restart or new four-hour window was performed. Do not treat disk edits as loaded by that process.
- Morning state hash advanced between the two read-only snapshots while runtime remained active; no full-file unchanged claim is made. The verification code redirected state to temporary paths. continuous-state hash stayed equal between these snapshots; policy/shared source matches baseline.
- Keep Store hold/account guard and PLAN194 profile_unlocked integration constraint as blockers. No code/policy bypass was made. A separately authorized solution and bounded canary are required for live claims.
- Before applying only on owner instruction: back up current state + PLAN194 ledger; inspect ready/intent/unknown, ends_at, stop status and profile ownership. Preserve safety history and the active deadline. Existing intent becomes unknown and cannot resend. Expired main startup creates a new four-hour window, so never run it merely to debug.
- Rollback is source-only from preserved baseline (the new helper is unused by old source); never overwrite current production state/ledger from old copies. No restart/stop, policy/schedule/account/product/money/customer DB change, commit/push/archive was authorized or performed here.

**Execution Done. Cần Claude Code verify + handoff.**

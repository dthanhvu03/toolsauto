# PLAN-199 — Morning shift: điều phối và ba agent chuyên trách

Executor: Codex. TASK-084. ADR-070. Date: 2026-11-27 Asia/Saigon. Status: Diagnostics software verified2026-11-28 (340tests/0sockets); public reply reconciled12:04VN, Morning replies4/closed220/ready=null, DBunknown0. PID1727230 stopped11:25VN; continuation waiting for existing campaign_spacing until12:44:55VN within the original09:13–13:13VN window. No customer/order/revenue verified; Store held. Actual launch/progress proof pending.

> Current follow-up authority: owner approved the bounded catalog/schema improvement on2026-11-27. Latest proof is328tests/0sockets in catalog-acquisition-20261127. Historical5400token/Coordinator/shared-parser statements below describe the original implementation; current preexisting WIP is explicitly reconciled in the approved follow-up addendum and preserved. Runtime not applied by this follow-up.

## Owner approval / startup

Owner chốt bốn agent: ba agent lọc, phân loại, hành động cùng một điều phối; sau bản thiết kế đã yêu cầu «oke code đi em». Đây là quyền triển khai đúng thiết kế, theo ngoại lệ owner-directed PLAN-193/194/198; không giả chữ ký Anti/Claude. Đã đọc current-status (PLAN198 được áp dụng lúc 11:59), active/archive inventory, đầy đủ PLAN198, RULES/WORKFLOW, ADR066/067. Giữ WIP.

## Goal / scope

Bốn agent có context/prompt/output riêng:
- Coordinator: xử lý/nghỉ, giao bước, quản ngân sách/job/handoff bền và tổng hợp kết quả.
- Filter: evidence/reason giữ hoặc loại từng bài; không biến filter reject thành nhãn khac hay nhu cầu đã xác nhận.
- Classifier: facts-only về nhãn/need/evidence/state/missing/can_help/product/next_query; không gửi.
- Action: nhận facts bất biến, chọn/soạn tối đa một hành động; duy nhất được cấp capability gọi guarded executor.

Ba file code/test:
1. NEW experiments/first-30k-20261125/morning_agents.py — bốn role protocol, adapters, budget/checkpoint và Action handoff/receipt.
2. experiments/first-30k-20261125/morning_shift.py — tích hợp pipeline vào research và Action gateway trước executor cũ; per-role HTTP không retry ngầm.
3. tests/test_morning_shift.py — regression cô lập cho vai trò/handoff/budget/recovery và guards hiện có.

Docs/proof: PLAN này, TASK084, ADR070, current-status, MORNING-SHIFT-SPEC.md và multi-agent-20261127/.

Không sửa morning_analysis.py, browser, shared policy, PLAN194 helper, account, lịch, provider, sản phẩm/giá/ví/DB khách hoặc UI. Không worker/daemon/scheduler/broker mới. Không restart/stop, mở browser/model/vendor hay gửi thật, commit/push/archive trong triển khai này.

## Design boundaries

- Một runtime/state writer, profile tuần tự; bốn model role riêng dùng cùng route hiện có.
- Tối đa bốn actual HTTP requests/lượt, mỗi role một lần: Coordinator400/Filter1200/Classifier2400/Action1400 output tokens, tổng5400. Không retry ReadTimeout trong pipeline; API legacy giữ nguyên. Deadline admission/postreturn min(created+180giây,ends_at), check stop trước và sau request. HTTP read timeout không phải hard total wall-clock cancellation; không tuyên bố cưỡng bức ngắt đúng180giây.
- Coordinator chọn process/rest trong lane/account/snapshot code đã cố định, không đổi quyền/lịch/deadline.
- Filter trả đủ ID, keep boolean + evidence/reason. Sau lọc lưu mapping ID gốc sang ID liên tiếp rõ ràng, metrics lọc tách facts học.
- Adapter Classifier thêm action=bo_qua/reply rỗng/choose0 để parse_analysis kiểm facts; provisional không thành final skip. Action chỉ sửa action/reply/support/reason; merge rồi strict parse trên đúng snapshot.
- Handoff versioned: run ID/role/stage/lane/account/shift/deadline/snapshot hash/ID mapping/payload hash/timestamps. Persist budget trước request, output đã validate sau stage. Restart không reset budget.
- Chỉ kết quả cuối hợp lệ mới học/tạo draft. Filter reject không sinh classification. Lỗi stage có diagnostic redact, không thành valid_skip.
- Draft ràng buộc handoff/facts/target/text/action. Action dispatch check trước browser/claim; interrupted executing thành unknown, không phát lại. blocked_policy chưa submit giữ draft trong giới hạn.
- Giữ atomic state, unknown/intent/replied/closed/deadline/stop/current-account/target/PLAN194 claim-record/full parent-body-link proof.
- Bảo toàn external legacy-query fix: schema1 không làm cạn seed, query_history và v2 vẫn chống lặp.
- doc_them giữ một read/TTL/cùng ca/budget cũ; context đổi cần phân loại mới. Không bypass Store hold/profile_unlocked.

## Execution sequence / acceptance

1. Baseline/hash và ADR trước code; pure protocols + checkpoint budget.
2. Tích hợp runner và single Action capability, handoff/recovery, giữ state/legacy.
3. Test fake model/browser/temp state: vai trò, schema/transport/mapping/facts, unknown/replay/stale/tamper, actual attempts/token/deadline/restart.
4. Combined Morning+Threads growth+PLAN194 socket-denied; Ruff/AST/scoped diff; ví dụ bốn vai trò/nghỉ/lỗi/chặn; reviewer; spec/proof/handoff.

Acceptance: bốn distinct role calls khi thành công; early-exit đúng; chỉ Action có submit capability; filter reject không thành classification; facts validated mới học; một fake submit/claim/record; unknown/replay không gửi lại; giữ guards/policy; proof khớp source hashes.

## Risks / rollback

Model thật chưa gọi, schema có thể sai nên fail closed. Nhiều request hơn PLAN198 nhưng có cap/persist trước HTTP, không tăng public quota. Namespace state mới bên cạnh safety cũ, không migrate production. Rollback chỉ source theo baseline; helper mới không được source cũ dùng. Không restore production state/ledger cũ. Active process không tự nạp code; áp dụng cần yêu cầu riêng sau backup và kiểm intent/unknown/deadline.

## Execution Notes / Verification Proof

- Sáu baseline copies khớp byte và SHA256, có metadata runtime chỉ đọc trong multi-agent-20261127/baseline-manifest.json. Không chép DB khách vào proof.
- Implementation/tests/examples/review completed; final commands/output/hash below. Không mark Done/archive hoặc coi offline là proof vận hành.

### Step 1–2 checkpoint

- Root integration AST parse passed. 15 comparisons PASS in integration-guard-proof.json: original guarded executor body, legacy-query fix, pending context/state, account/claim/record/full-proof functions and main unchanged. New Action gateway wraps the original executor; default research delegates to role pipeline, fixture analyst seam retained. Module/tests being completed; no runtime action.


### Final implementation / verification — 2026-11-27 13:01 VN

- Implemented four real role protocols with separate prompts/outputs in morning_agents.py, one runtime/state. Coordinator process/rest dispatches fixed Filter→Classifier→Action workflow; no unrestricted planner, extra daemon or public rights.
- Filter returns evidence/reasons and explicit original-ID mapping; only kept sources reach facts validation. Classifier cannot act; Action cannot rewrite facts. Final merge goes through unchanged morning_analysis parser.
- Max4actual HTTP attempts:400/1200/2400/1400 output caps. Budget checkpoint precedes callback; pipeline adapter disables hidden ReadTimeout retry. Real HTTP is mocked in tests, including4post_responses calls and a timeout with1attempt.
- Exact pending snapshot resumes before new search. Uncertain inflight is not replayed; unconsumed complete results recover; nonpublic receipt commits with learning/pending_context to prevent starvation.
- New drafts bind provenance/facts/target/text and handoff chain. Only Action gets the zero-argument executor capability; original guarded executor body is unchanged. Legacy compatibility and its last-moment clock test preserved.
- Independent reviewer findings and repairs recorded in REVIEW.md; no remaining actionable defect found in bounded review. This is not Anti/Claude sign-off.
- Source hashes match final suite/examples/verification. morning_analysis.py, browser.py, continuous.py and continuous-policy.json remain byte-identical to baseline.15 AST guard/main/state/query/executor comparisons PASS; scoped-source.diff contains exactly the three scoped source/test files.

Actual command (WSL /home/vu/toolsauto):

```sh
PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/multi-agent-20261127/suite-runner.txt
```

Actual output:

```text
PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/multi-agent-20261127/suite-runner.txt
pytest.main arguments: ['tests/test_morning_shift.py', 'tests/test_threads_growth.py', 'tests/test_first30k_continuous.py', '-q', '-p', 'no:cacheprovider', '--tb=short']
........................................................................ [ 24%]
........................................................................ [ 49%]
........................................................................ [ 74%]
........................................................................ [ 98%]
...                                                                      [100%]
291 passed in 14.25s
SOCKET_ATTEMPTS=0
```

The runner installs denies for socket.connect/connect_ex before pytest.main, uses no cache/bytecode writes. Model/browser/claim/record and state/DB are fake or temporary in verification. Focused Morning130passed in16.04s (46new parameterized cases), final combined291passed in14.25s.

```sh
venv/bin/ruff check --no-cache experiments/first-30k-20261125/morning_agents.py experiments/first-30k-20261125/morning_shift.py tests/test_morning_shift.py
```
```text
All checks passed!
```

```sh
PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/multi-agent-20261127/examples-runner.txt
```
```text
FOUR_AGENT_EXAMPLES=8
four_roles_verified_fake_action: valid; role_requests=4
uncertain_action_no_replay: valid; role_requests=4
filter_id_mapping: valid; role_requests=4
coordinator_rest: not_run; role_requests=1
filtered_out: not_run; role_requests=2
classifier_invalid_json: invalid_json; role_requests=3
wrapped_timeout: timeout; role_requests=1
restart_reuses_coordinator: valid; role_requests=4
SOCKET_ATTEMPTS=0
```

Examples are simulated only. Fake verified action used1browser call/1claim/1record; replay used0extra. Unknown used1claim/0records and no retry. Restart used1prior+3remaining roles, total4, same run ID.

| Acceptance | Actual evidence |
|---|---|
| Four distinct agents/prompts, bounded budget | Default-path fake HTTP test; four role handoffs in examples.json; token cap5400 |
| Filter provenance/remap, no synthetic classification | Mapping and early-exit tests/examples; no intermediate learning regressions |
| Facts immutable and strict final actions | Action-forgery/schema/support/clarification regressions; unchanged parser hash |
| Durable resume/budget/receipt, no starvation | Crash-afterCoordinator + complete handoff tests; doc_them/valid_skip continuation |
| Action only, no duplicate/unknown bypass | Capability test; tamper/downgrade/replay/unknown tests and fake action examples |
| Existing runtime/public guard invariants |15ASTmatches; all Threads/PLAN194 suites; shared source/policy hashes |
| Reviewable source/proof/spec | verification.json/scoped-source.diff/REVIEW.md/EXAMPLES.md and updated MORNING-SHIFT-SPEC.md |

### Runtime/application boundary and next action

- No runtime restart/stop, real model/browser/vendor call, public action, policy/provider/account/schedule/product/money/customer DB change, commit/push/archive performed.
- Read-only end snapshot at12:59VN on27/11/2026 found0Morning processes. State retains original08:41:36–12:41:36VN window, ready null and preexisting counters3/0. Process ended without this implementation controlling it; raw stop log is retained in runtime-readonly-end.json. These counters are not four-agent output.
- Morning state hash changed between read-only snapshots; no full-state immutability claim. continuous-state hash stayed equal. Verification paths were temporary.
- New code remains on disk, not applied. Starting main after the expired window would create a new four-hour shift, so it was NOT run for a canary.
- Before owner-authorized application: backup current Morning state+PLAN194 ledger; inspect ready/intent/unknown/active jobs and profile locks; preserve safety history. Use explicit owner-approved window; never reset budget/handoff/unknown to force progress.
- Store paid hold/account guard and PLAN194 profile_unlocked-versus-open-browser integration gate remain. Do not bypass them; bounded real canary requires separate owner authority and agreed solution.
-180s is admission/postreturn deadline, not hard total cancellation. Draft binding retains90minute/end cap while real PLAN194 context freshness remains900seconds.
- Rollback only source via baseline; module is unused by old source. Never overwrite current state/ledger from old copies. Task is Verified software-only, not Done/archive, business/real-model behavior unproved.

**Execution Done. Cần Claude Code verify + handoff.**

## Owner-authorized runtime application of failure fix — 2026-11-28 09:13 VN

Owner explicitly requested “chạy code mới đi em”. The verified runtime failure fix was loaded once into the existing Morning main after preflight. No process was running; the old shift ended 2026-11-27 22:04 VN.

- Before launch: one stale Shopee `draft` from the expired shift (`tuong_tac`, prior `claim_error`) and exactly one matching unconsumed `blocked` agent run. No pending context, `intent`, or `unknown` state. The draft was not forced or replayed.
- PLAN-194 status was ready with all runtime checks passing and no existing unknown own-post fence. Store paid promotion remained disabled. No limit, policy, schedule, or account change.
- Byte/hash backups of Morning state, PLAN-194 continuous state, and policy passed. SQLite online backup returned `PRAGMA quick_check=ok` and retained six tables. Proof: `experiments/first-30k-20261125/runtime-fix-20261128/apply-20261128T020749Z/`.
- Source hashes matched the software-verified build. Exactly one process launched: PID1589760, existing `venv/bin/python -B experiments/first-30k-20261125/morning_shift.py`, detached session. New standard window: **2026-11-28 09:13:17–13:13:17 Asia/Saigon**.
- Startup log confirms the stale draft was closed. State readback: one `stale_draft` receipt consumed; `ready=none`; prior replied count3 retained; closed count increased218→219.
- First pass: Shopee query “Áo Thun Nữ Tay Bồng Viền Chun Nhún Ngực Nhẹ có nên mua”; Coordinator and Filter ran; all posts were filtered out, with no interaction. Store logged “đang giữ, không gọi model”. No new public reply or business result was verified.
- Readback at09:15VN found PID1589760 alive. Exact launch and first-progress evidence: `apply-20261128T020749Z/APPLICATION.md`, `launch.json`, and `runtime.stdout.log`.

### Second-pass readback — 2026-11-28 09:19 VN

- New query: “Áo Thun Nữ Tay Bồng Viền Chun Nhún Ngực Nhẹ xin review”. Coordinator and Filter completed; Classifier failed `invalid_schema:duplicate_or_foreign_post_id`; Action did not run and the log says no post was sent.
- Store remained held. State still has3 replied,219 closed, no ready draft; latest run is terminal_error after three role calls. PID1589760 remained alive, resting before its next pass.
- Exact log and state evidence appended to `experiments/first-30k-20261125/runtime-fix-20261128/apply-20261128T020749Z/APPLICATION.md`. No new customer, order, or revenue result is verified.

### Third-pass readback — 2026-11-28 09:22 VN

- Third query reached Coordinator, Filter, and Classifier, then failed again with `invalid_schema:duplicate_or_foreign_post_id`. Action did not run; the log confirms no send. Store remained held.
- PID1589760 was alive and resting. State remains3 replies,219 closed, no ready draft, with one stale-draft receipt. Exact log evidence is in the application record.

The authorized four-hour runtime remains active under existing claim, quota, profile, unknown, and Store-hold guards. Customer conversion, orders, and revenue remain unverified.

### Follow-up acquisition audit — 2026-11-27 (no source implementation)

Owner requested improvements and noted available tokens. Current source has preexisting WIP beyond this plan's verified cap/coordinator/parser boundaries, so the explicit owner AGENTS PLAN/code-conflict gate was honored. Existing WIP was neither reverted nor approved.

Actual current baseline: 301 passed in7.70s; SOCKET_ATTEMPTS=0; exit0. Pure current-function reproduction: exhausted20Shopee/10Store seeds with concrete example catalog still returns[]. choose_queries ignores catalog_names; Action schema guidance also omits the existing tuong_tac option.

Concrete bounded follow-up and exact evidence/hashes: experiments/first-30k-20261125/acquisition-improvement-audit-20261127.md. Proposed source scope is morning_shift.py/test_morning_shift.py, with optional morning_agents.py prompt reconciliation (maximum3files). Catalog queries remain bootstrap hypotheses, not observed demand. Antigravity plan reconciliation or explicit owner exception is required before source implementation. No source edits, live application, model/browser/public action, production state/DB change, restart, commit/push/archive.

### Owner-approved bounded acquisition follow-up — APPROVED 2026-11-27

Owner explicitly answered "oke em cho đồng ý" to reconciling PLAN199 with current code and implementing catalog query selection, prompt-schema consistency and tests in at most three source/test files. This is the specific exception to the PLAN/code-conflict stop gate; no Anti/Claude signature is claimed.

Current input baseline is the already-present WIP: ROLE_CAPS=None for each role, Coordinator prompt process-only and existing newsfeed/tuong_tac behavior in morning_analysis.py. Preserve these inputs; do not attribute them to this follow-up or reuse historical 291-test/5400-cap proof as current proof. None does not guarantee unlimited provider context or budget. Max four role requests/pass and existing deadlines remain.

Approved scope: morning_shift.py (normalized query dedup and bounded catalog bootstrap after validated-model and existing seed choices), morning_agents.py (list existing tuong_tac in Action schema only), tests/test_morning_shift.py (regressions). Catalog hypotheses have source=catalog_bootstrap, no invented evidence or confirmed buyer demand.

No new model request, production-state namespace, public-action permission, product/account/provider/policy/schedule/financial/customer DB change, restart/new shift, commit/push/archive. Baseline/copies and incremental diff: experiments/first-30k-20261125/catalog-acquisition-20261127/. Implement, run socket-denied suites/lint/AST, independent review, and update TASK084/spec/proof/handoff. Runtime application remains separate.

## Verified acquisition follow-up — 2026-11-27 17:35 VN

- Exactly three source/test files changed relative to the owner-approved input baseline: morning_shift.py, morning_agents.py, test_morning_shift.py. Existing WIP preserved.
- Selection order: validated observed model query > unchanged unused seed > bounded catalog bootstrap > existing newsfeed fallback. Catalog bootstrap is not evidence of customer demand and does not invent evidence_ids.
- Catalog handling: at most24 supplied names,500raw chars/name; Unicode/whitespace normalization; URL/control/command-like/generic-only rejection; whole-word product prefix at most80chars/10words; three finite suffixes; final query at most100chars/14words. Query history and duplicates use the same normalized key. No extra model call or state namespace.
- Action schema now explicitly lists existing tuong_tac. This changes guidance only, not action permissions.
- Actual final combined suite: **328 passed in8.22s; SOCKET_ATTEMPTS=0**, exit0 (baseline301;27newparameterizedcases). Ruff, AST and scoped whitespace pass.74existing Morning functions unchanged; shared parser/browser/PLAN194/policy hashes unchanged. Incremental diff and hashes retained.
- Before/after synthetic examples: exhausted seeds returned[] before; now Micro Boya BY-V/CapCut Pro receive catalog queries, three variants each without replay; invalid command-like name rejected. These are fixtures, not actual inventory research or buyer demand.
- Independent review found one raw '&' rejection gap, repaired with regression; final read-back found no remaining actionable finding. This is not Anti/Claude sign-off.
- Proof: experiments/first-30k-20261125/catalog-acquisition-20261127/{verification.json,suite-output.txt,baseline.json,scoped-source.diff,examples.json,REVIEW.md,*-runner.txt}. Commands below reproduce verification; model/browser/public actions are fake or absent.
- No live application, restart/new shift, real model/browser/vendor/public action, policy/account/provider/schedule/product/price/wallet/customer DB change, commit/push/archive. Existing guards and token WIP unchanged.
- Next: Claude Code verify + handoff; owner-authorized runtime application remains separate, with existing ready/intent/unknown/deadline/profile/Store gates retained. Software is Verified, not task Done/archive or business-goal completion.

Actual commands from /home/vu/toolsauto (WSL):

    PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/catalog-acquisition-20261127/suite-runner.txt
    PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/catalog-acquisition-20261127/lint-runner.txt
    PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/catalog-acquisition-20261127/examples-runner.txt

Actual suite output:

    328 passed in 8.22s
    SOCKET_ATTEMPTS=0

Actual Ruff/AST output:

    All checks passed!
    AST_PARSE=PASS
    UNCHANGED_MORNING_FUNCTIONS=74
    ONLY_ACTION_CLASS_PROMPT_CHANGED=PASS
    SHARED_GUARD_HASHES_UNCHANGED=PASS
    SCOPED_WHITESPACE=PASS

**Execution Done. Cần Claude Code verify + handoff.**

### Owner-authorized runtime application — 2026-11-27 18:03:59 VN

Owner explicitly requested "em nạp vào ca chạy đi em". This authorizes applying the verified catalog acquisition code to the Morning runtime. Preflight found no live Morning process, old window expired17:47:53VN27Nov, ready=null, no pending context or active/complete/bound/blocked/executing/unknown Morning jobs, no profile locks/owners, shared own_posts unknown count0. Starting the existing main opens its standard4hwindow; retain all safety history/counters/ledger and Store hold. No schedule/provider/policy/financial/public-right changes or guard bypass.

Verified source hashes match328-test software proof. Morning state/continuous state/policy were byte-backed-up and read back; growth SQLite backup quick_check=ok. Backup/application proof folder: experiments/first-30k-20261125/catalog-acquisition-20261127/apply-20261127T110359Z. No old-state restoration. Next: launch exactly one detached existing runtime, inspect new window/PID/first progress and record actual application proof.

## Runtime application — 2026-11-27 18:07:22 VN

Owner explicitly requested loading the code into the running shift. The old shift had already ended17:47:53VN27Nov2026 and no Morning process remained. The existing main was started once and opened its standard four-hour window.

- Live PID192253; correct venv Python -B morning_shift.py; process start identity verified.
- New shift **18:04:00–22:04:00 on27November2026 Asia/Saigon**.
- Before launch: ready=null, no pending context or unsafe active/complete/bound/blocked/executing/unknown Morning jobs, no profile owner/lock, shared own_posts unknown count0.
- Verified source hashes matched the328-test build before/after launch. All three old replied records and217closed records remained; counters3/0 unchanged at first-pass readback. Nothing was reset to force progress.
- Byte backups of Morning state, PLAN194 continuous state and policy were read back; growth SQLite backup quick_check=ok. Backup/application artifacts in experiments/first-30k-20261125/catalog-acquisition-20261127/apply-20261127T110359Z.
- Actual runtime log11:04:00Z: catalog query 'Tai nghe Bluetooth Lenovo LE302 với chất lượng âm thanh mua ở đâu'. Coordinator completed. Thus the new catalog-selection path and live model dispatch were exercised.
- **First-pass limitation:** Filter request timed out at18:05:27VN with zero text; job terminal_error. Classifier/Action were not called, ready stayed null and log states 'lỗi khi đọc bài, chưa gửi'. Store logged 'đang giữ, không gọi model', then runtime rested two minutes. This is not a successful four-role pass or a new posting/customer/order.
- Independent read-only verification confirmed PID/window/history/query/Coordinator completion/Filter timeout/no-send.
- Existing Store hold, quota/claim/unknown/deadline/profile guards remain; no source/policy/provider/account/schedule/product/price/wallet/customer DB changes, guard bypass, commit/push/archive. No old-state restoration.
- Software application is complete. Provider timeout and known submit/profile guard integration remain operational limitations; no complete pipeline/live posting/business proof claimed.

Actual launch used subprocess.Popen([venv/bin/python,'-B',morning_shift.py],cwd=/home/vu/toolsauto,start_new_session=True,stdin=DEVNULL,stdout=runtime.stdout.log,stderr=STDOUT), PYTHONDONTWRITEBYTECODE=1. Source/state readbacks and exact fresh log lines are retained in launch.json, startup-verification.json, progress-verification.json and application-result.json.

**Execution Done. Cần Claude Code verify + handoff.** Runtime loaded; first full pass/business outcome pending.

## Post-application log check — 2026-11-28

# Morning shift log check — 2026-11-28 07:26:08 VN

Read-only review of logs/morning-shift.log, persisted Morning state and Linux process table. No source, state, policy, process or public action was changed.

- Applied shift: 2026-11-27 18:04–22:04 Asia/Saigon. Final line: 2026-11-27 15:04:00,508 ca sáng dừng.
- PID192253 is no longer running.
- 31 jobs:15 terminal errors (12 provider timeouts;2 duplicate/foreign post-ID schema failures;1 invalid public reply),12 filtered out,2 handled,1 closed,1 blocked.
- Four-role passes completed for4 posts, with actions doc_them, bo_qua, hoi_ro and tuong_tac blocked. This is not evidence of a successful new public reply.
- Current counters remain Shopee3 / Store0, with3 replied records. No new reply or sale is verified.
- Catalog-derived query path was exercised (examples include women's shirt, mop and handbag). Results include provider/schema errors, filtered posts and two draft-ready observations.
- Store remained held and did not call the model.
- A Shopee interaction draft remains with last_outcome=blocked_policy, blocked=[claim_error]. Log shows repeated profile_unlocked then claim_error; it was not posted. The draft belongs to the expired shift and must not be forced or replayed.
- No customer conversion, link click, order or revenue is verified.

Actual readback summary:
runs=31; statuses={"terminal_error": 15, "filtered_out": 12, "handled": 2, "closed": 1, "blocked": 1}; errors={"timeout:timeout": 12, "invalid_schema:duplicate_or_foreign_post_id": 2, "invalid_schema:post_1:invalid_public_reply": 1}; sent={"shopee": 3, "store": 0}; process=[]

Next before another shift: preserve the stale draft/claim history, investigate provider timeouts and the existing profile-unlocked/claim integration, and verify the draft-expiry path. Do not bypass policy/claim or replay the held draft.

## Owner-approved runtime failure fix — 2026-11-28

Owner directly requested: “em fix đi em”. This authorizes a bounded repair of the three observed post-application failures, without widening public-action rights.

Scope:
1. morning_agents.py: restore explicit Coordinator/Filter/Classifier/Action output caps 400/1200/2400/1400; no retry or extra request.
2. continuous.py + morning_shift.py: carry an explicit profile_owned=True claim flag only from the already-open, identity-verified Morning browser. Ordinary status/claim calls still require an unlocked profile.
3. morning_shift.py: when a new four-hour shift starts, close only an old draft/bound/blocked/complete ready item whose embedded shift differs; preserve unknown/intent and append a stale-draft closure receipt so it cannot block the new shift.
4. Tests: update/add focused regressions in tests/test_morning_shift.py and tests/test_first30k_continuous.py.

No retry loop, claim bypass, unknown replay, Store hold lift, policy/account/provider/schedule/product/price/wallet/customer DB change, live browser/model/vendor call, or public action is authorized. Preserve current WIP and all existing guards. Baseline copies/hashes: experiments/first-30k-20261125/runtime-fix-20261128/.

## Runtime failure fix verification — 2026-11-28 08:51 VN

- Restored role output caps: Coordinator 400, Filter 1200, Classifier 2400, Action 1400. No retry or extra model request.
- The default Morning Shopee submit callback passes `profile_owned=True` only after the already-open browser verifies `live_handle()`. Normal `status()` and normal claims still require an unlocked profile.
- Shift rollover now closes only an old `ready.phase == "draft"` item with a different embedded shift. It marks the linked `bound`/`blocked`/`complete` agent run closed/consumed and adds a `stale_draft` receipt. `intent`, `unknown`, missing-shift and unrecognized phases are preserved.
- Actual verification: **334 passed in 8.31s; SOCKET_ATTEMPTS=0** for Morning, Threads growth and continuous suites. Ruff passed; AST parse, baseline hashes, exact five-file scoped diff and whitespace checks passed.
- Independent review found the initial rollover would clear an unrecognized phase; the fix was narrowed to `draft`, regression added, and reviewer readback confirmed the finding resolved.
- Reproducible runners and actual output/hashes: `experiments/first-30k-20261125/runtime-fix-20261128/` (`suite-runner.py`, `scope-runner.py`, `suite-output.txt`, `suite-result.json`, `lint-output.txt`, `scoped-source.diff`, `verification.json`).
- This is software verification only. No runtime restart/application or live provider/browser/public action occurred; no claim of successful posting, customer conversion, order, or revenue. Applying this fix to a new shift remains pending separate owner instruction.

**Execution Done. Cần Claude Code verify + handoff.**

### Read-only runtime continuation check — 2026-11-28 10:42 VN

- At03:02:47Z (10:02:47VN), the supplied `request_error` had `text_length=0`; the worker failed closed, did not confirm a send, kept Store held, and rested3minutes. Current diagnostics persist only normalized `request_error`, not the original exception class/message, so root cause is not identifiable from this record.
- Follow-on log: one Classifier schema failure around03:07Z; all candidates filtered at03:10Z; a four-role pass completed03:13–03:16Z. The runtime initially logged no publication proof at03:17:18Z and persisted the item as `unknown`.
- Read-only Threads page verification around03:39Z shows a reply by `@us28qt` under the target post. The reply text matches the saved draft exactly; the displayed age (~23minutes) aligns with its03:16:20Z saved_at. Reply permalink: `https://www.threads.com/@us28qt/post/DgRRQgxmN_C`. This confirms one public reply.
- Latest read-only state at10:42VN still has replies3, closed220, ready phase `unknown`, `agent_last_outcome=unknown`, pending context false; PID1727230 remains active in the09:13:17–13:13:17VN window. The current runtime guard will not resubmit an unknown item, but the ready lock blocks further research. The loop's repeated “gửi sau … giây” is a rest-timer message only.
- Actual evidence: `logs/morning-shift.log` through03:40Z; sanitized `storage/db/config/morning_shift_state.json` readback; process readback `ps -o pid,ppid,lstart,stat,cmd -p 1727230`; public target and reply pages; code read at `experiments/first-30k-20261125/morning_shift.py` (`research_pass`, `execute_ready`, main loop). No manual source/state/policy/process/public action was made; active runtime continued its own log/state updates.
- Next: do not resend. Preserve the reply permalink plus unknown/claim history; reconcile the internal reply counter and PLAN-194 receipt only after the active single-writer process is safely stopped or handed off. One reply is verified; customer conversion, order, and revenue are not.

### Owner-authorized bounded request diagnostics fix — 2026-11-28

Owner directly asked: “vậy em tìm nguyên nhân rồi fix cho anh, anh muốn kiến tiền rò em”. This authorizes a narrow code fix for actionable request-failure diagnostics and safe resumption of the already-authorized current shift after verification.

- The03:02:47Z Classifier request failure cannot be retrospectively classified: only generic `request_error` was persisted. It happened after Coordinator and Filter succeeded and before Action; it was a model HTTP call failure, not a Threads post-fetch failure.
- Inspection found `agent_tick.post_responses()` already wraps transport exceptions as exception-class-only `RouteError`, labels HTTP failures with an HTTP status, and labels response-shape errors, but `morning_agents.run_pipeline()` discards those distinctions and persists only generic analysis status. This error-path observability loss is the confirmed code defect; the underlying transient provider/network condition for the old event is unknown.
- Contemporaneous `chat_completions_disabled` 400s in `logs/app.log` are emitted by `app.core.orchestrator` during TikTok viral-intake caption generation and followed by its configured fallback. They use a different caller path and are not evidence for the Morning direct `/responses` failure; do not change shared routing for this fix.
- Maximum source/test scope: `experiments/first-30k-20261125/agent_tick.py`, `experiments/first-30k-20261125/morning_agents.py`, `tests/test_morning_shift.py`. Add only allowlisted transport/response category, HTTP status, and sanitized request-id metadata; no exception message/body/prompt/URL/key persistence, no retry, route/provider change, or public-action behavior change.
- After offline verification: stop the current single writer gracefully, back up and read back Morning state, PLAN-194 continuous state/policy and growth DB, freshly verify the exact public reply, record it once through the existing PLAN-194 receipt path, update Morning counters/handoff, then restart the same main only if it preserves the original09:13:17–13:13:17VN window and all gates pass. Do not extend the shift or resend.

### Diagnostics verification and safe runtime continuation — 2026-11-28 12:04 VN

- Fresh current-build command: `PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B experiments/first-30k-20261125/runtime-fix-20261128/request-diagnostics-20261128T0450Z/verify-and-backup.py` → **340 passed in 11.16s; SOCKET_ATTEMPTS=0; AST_PARSE=PASS; BACKUP=PASS; SQLite quick_check=ok, 7 tables; Morning processes=[]; source hashes unchanged**. Exact output, result JSON, hashes and backup manifest are in `experiments/first-30k-20261125/runtime-fix-20261128/request-diagnostics-20261128T0450Z/`.
- Focused diagnostics review independently ran **5 passed, 172 deselected in 5.47s**; Ruff on the three approved source/test files returned `All checks passed!`. Reviewer found no actionable defect and explicitly did not claim Anti/Claude sign-off. Review artifact is in the same folder. The earlier chat-only claim of346 tests was not used as proof.
- Threads was freshly read at12:00VN from the exact public permalink. Accessibility readback showed author `us28qt`, matching reply body, parent `@_ngt.fank` and matching target post. No public action occurred during readback.
- With the writer confirmed stopped, existing `PLAN-194 continuous.record()` accepted the fresh proof: `posted_verified`, slot `p30k194-0952080ec64e8c243282845d`, exact permalink, `submit_again=false`. Morning state now counts the reply once (replied/shopee_sent3→4), clears ready, preserves all220 closed records and the original09:13:17–13:13:17VN window; prior unknown handoff is retained in the sealed job reconciliation receipt. SQLite has0 unknown own_posts and records the same posted permalink. Policy hash remains unchanged. Proof: `plan194-receipt.json` and `reconciliation.json`.
- Resume preflight at12:04VN returned `blocked=[campaign_spacing]`, `campaign_actions_24h=1/3`, with all runtime checks passing and the growth DB unknown fence cleared. This is the existing 45-minute spacing gate from the new readback; do not bypass it. The window remains active until13:13:17VN. The first launch attempt stopped before spawning; no main process is active. Recheck read-only at/after12:45VN and resume exactly once only if PLAN-194 reports ready and the original window remains open; otherwise leave stopped and record the gate.

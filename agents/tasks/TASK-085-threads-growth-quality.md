# TASK-085 — Chất lượng và độ trễ Threads Growth

- Status: In Progress — context-first đã áp runtime29/11 lúc13:27–13:28VN,PID3593794online,2kếtquả ngữ cảnh đã lưu lúc13:31VN; vòng đầu còn chạy. Bộ chính482pass/rộng490pass+3fixturefailcũ. Guard#2622unconfirmed giữ nguyên;14ngày/Claudehandoff/AntiSignoffchờ.
- Owner: Codex cho các pha được PLAN-200 mở. Claude Code không sửa worker.
- PLAN: PLAN-200
- Date: 2026-11-28 Asia/Saigon

## Objective

Tăng chất lượng cuộc hội thoại và hiệu quả từng reply của Threads Growth. Giữ nhịp inbox và follow-up khi một vòng quét đang chạy. Tránh gửi lại khi kết quả đăng chưa chắc. Không lấy tăng số reply làm mục tiêu.

## Acceptance criteria

1. Pha 1 có test chứng minh tác vụ inbox, hàng chờ hoặc follow-up đến hạn được gọi giữa các từ khóa, và cùng lúc chỉ một browser của profile đó.
2. Pha 2 có test chứng minh crash sau lúc bấm gửi không để hàng `approved` bị gửi lại khi chưa kiểm tra bằng chứng.
3. Không tăng quota, không bật `@anlinh`, không đổi giờ nghỉ, không thêm worker hay Redis.
4. Proof runtime của pha đã làm là log hoặc lệnh thật. Unit test một mình không được ghi là runtime pass.

## Blockers

- Working tree đang bẩn. Không revert file ngoài phạm vi pha.
- Pha 3 trở đi chưa được bắt đầu cho đến khi pha trước có proof trong PLAN.
- Thử nghiệm 16/4 và thử nghiệm link đang hoãn. Không triển khai trong lượt đầu.

## Out of scope

Sửa gateway `chat_completions_disabled`, HTML, ví, giá, đơn Shopee, Morning shift.

## Execution checkpoint — 2026-11-28 14:19:57 VN

- Chỉ pha 1 đã triển khai trong `worker.py` và `tests/test_threads_growth.py`. Không reload/restart, commit hoặc push.
- Baseline 105 passed in 12.62s; acceptance 118 passed in 12.49s (13 ca mới). Network-deny run: 118 passed in 6.40s, SOCKET_CONNECT_ATTEMPTS=0. AST và scoped diff check PASS.
- Proof đầy đủ và tên test tại PLAN-200 > Pha 1 > Verification Proof; artifacts `reports/threads-growth-quality-20261128/phase1-20261128T071316Z/`. Rà soát độc lập không có blocker.
- Runtime browser thật chưa kiểm chứng; cần chủ bot cho tải lại worker và thu log xen kẽ cùng vòng. Không ghi runtime pass từ unit test.
- Pha 2–5 chưa thực hiện. Anti Sign-off và Claude verify/handoff còn chờ.

**Execution Done. Cần Claude Code verify + handoff.** Phạm vi: phần mềm pha 1.

## Runtime observation — 2026-11-28 14:28:05 VN

- Chủ bot đã reload; đọc thực tế PID 2528734 khớp script growth. Sáu search có profile-open xen giữa; vòng 28/11 kết thúc 14:26:06 VN, scanned60, errors[], dm_checks1, followup_checks0.
- Dấu hiệu runtime nhả browser mà PLAN-200 yêu cầu đã có. Chưa trực tiếp quan sát tác vụ đến hạn chạy giữa từ khóa, chưa đo độ trễ khách hoặc browser overlap runtime.
- Proof: PLAN-200 > Pha 1 > Runtime readback và `reports/threads-growth-quality-20261128/phase1-20261128T071316Z/runtime-20261128T0723Z.json`.
- Ghi chú “chờ chủ bot cho reload” ở checkpoint 14:19 là lịch sử, đã được cập nhật bằng observation này. Pha 2–5, Anti Sign-off và Claude verify/handoff vẫn chờ. Không sửa source hoặc commit trong lượt đọc log.

## Readable logging follow-up — 2026-11-28 15:02:33 VN

- Chủ bot trực tiếp yêu cầu sửa cách ghi log đã xem mẫu. Thực hiện đúng2file source/test; không mở pha2–5.
- INFO tiếng Việt cho tiến độ/kết quả/việc cần chủ shop; raw report và chi tiết browser xuống DEBUG riêng process Growth. Cảnh báo/lỗi không bị hạ. Đã sửa và test ca chỉ failedDM để không báo sạch lỗi.
- Actual proof:132passed in8.62s; SOCKET_CONNECT_ATTEMPTS=0; AST business33functions và138test/helper cũ giữ nguyên;6shared source hashes giữ nguyên; handler routing/diff check PASS; review lại không blocker.
- Proof và preview dữ liệu giả: `reports/threads-growth-quality-20261128/readable-logs-20261128T075426Z/`. PLAN200 bổ sung Execution Notes/Verification Proof cho log, không thay các pha hoặc Anti gate cũ.
- Software-verified only cho log mới. Không reload/restart/stop, không commit/push. Runtime nhả browser pha1 trước đó vẫn là proof lịch sử; chưa có runtime log hiển thị mới.

**Execution Done. Cần Claude Code verify + handoff.** Toàn TASK vẫn In Progress.

## Owner-authorized logging restart — 2026-11-28 15:33:51 VN

- Đã thực hiện đúng `pm2 restart Threads_Growth`, exit0; PID2573560 online, restart count4. Các process khác không đổi metadata qua đối chiếu.
- Log mới thật15:31:53–15:32:18VN ngày28/11 xác nhận khởi động/đọc hộp tin tiếng Việt.0tin gửi/0lượt cần chủ shop ở lần đọc hộp tin này.
- Proof: `reports/threads-growth-quality-20261128/readable-logs-20261128T075426Z/restart-20261128T153049-VN/runtime-verification.json` và hai file log INFO. Chỉ xác nhận phần đã quan sát, chưa khẳng định cả vòng.
- Bổ sung này thay trạng thái “runtime log mới chưa reload” ở checkpoint software; pha2–5 vẫn chưa mở. Không sửa code hoặc commit/push; toàn TASK chưa Done.

## Owner-authorized logs UI follow-up — 2026-11-28 16:28:59 VN

- Chủ bot trực tiếp giao Codex làm UI/UX Nhật ký; bounded amendment trong PLAN-200. Hoàn tất3frontend files, build assets; không mở pha2–5.
- Nhật ký mặc định Hoạt động theo bộ phận, có Threads/Video/Bảo trì/AI/Tất cả; nhớ lựa chọn, tìm/lọc Cần chú ý, chi tiết nguồn, tạm dừng/làm mới. Sự kiện hệ thống giữ riêng.
- Fresh proof:20API cases pass, unmocked fetch0; TypeScript exit0; browser fixture9/9desktop1440/mobile390; scoped diff check exit0; served index/JS/CSS HTTP200 và bytes/hash khớp;18nguồn PM2 đọc được;8protected source hashes và old hashed assets giữ nguyên. Independent review no blocker.
- Browser QA là fixture; không tuyên bố nghiệm thu authenticated UI hoặc điện thoại thật. Static/live-source readback được thực hiện riêng. Proof: `reports/threads-growth-quality-20261128/logs-ui-20261128T085643Z/REPORT.md`, PLAN-200 > UI Verification Proof.
- Không restart, DB/config/quota/account/schedule/customer action, commit/push. Toàn TASK vẫn In Progress; pha2–5, Anti/Claude gate giữ nguyên.

**Execution Done. Cần Claude Code verify + handoff.** Riêng UI Nhật ký.

## Logs UI refinement — 2026-11-28 17:26:48 VN

- Chủ bot yêu cầu Nhật ký chuyên nghiệp hơn; thực hiện bounded amendment PLAN-200 trong2frontend files. Khung gọn, chọn bộ phận bên cạnh, toolbar tìm/lọc/cập nhật, dòng log thẳng cột; chi tiết và sao chép mở trên dòng. Có xem thêm100mục, không đổi dữ liệu tải/API.
- Fresh proof:TypeScript/build exit0;20API cases pass;17/17browser fixture320/390/768/1440; independent extra2/2(1024multi-source và150rowshow-more); timestamp overflow finding fixed/retested; no remaining blocker. Dòng đầu405.5pxdesktop,471–490.5pxmobile/tablet. Không request lạ/page errors.
- Đã phục vụ đúng preview đãQA; index/JS/CSSHTTP200+byte match.6API/backend protected hashes, domain component và assets cũ giữ nguyên. Proof: `reports/threads-growth-quality-20261128/logs-polish-20261128T165349-VN/REPORT.md` và PLAN-200 > Refinement Verification Proof.
- Fixture QA không là authenticated live/điện thoại thật. Không restart/DB/config/quota/customer action/commit/push; toàn TASK In Progress, pha2–5 và Anti/Claude gate chưa đóng.

**Execution Done. Cần Claude Code verify + handoff.** Riêng UI refinement.


## Phase2 preflight gate — 2026-11-28 19:15:14 VN

- Owner requested implementation; preflight/baseline complete, application source unchanged. Baseline132passed in6.92s, SOCKET_CONNECT_ATTEMPTS=0.
- New quota risk: moving ambiguous sends out of posted removes their confirmed-post quota charge. Proposed same-account acquisition post_queue hold requires Anti scope approval or explicit owner exception before code under AGENTS. No KPI inflation/schema/cap change.
- Exact guard/acceptance/evidence: `reports/threads-growth-quality-20261128/phase2-20261128T191313-VN/SCOPE-GATE.md`. Phase2 implementation/new tests/runtime remain pending; phase3/4/DF/link not started. Task stays In Progress; no Done/archive/sign-off.


### Phase2 owner exception approved — 2026-11-28T23:29:28.048745+07:00

Owner explicitly approved the same-account acquisition post_queue hold in SCOPE-GATE. Implement only the existing3file phase2 scope; verified source backups/protected hashes still match. Implementation/test in progress; no runtime action or Anti sign-off claimed.


### Phase2 blocked by explicit fourth-file reader gate — 2026-11-28T23:42:04.189475+07:00

Owner hold approval recorded; partial3fileimplementation only. Required real-reader regressions:171passed/5failed/0socket. Proposal-onlystrictreaderpatch176passed/0socket plus defaults5/5/strict5/5; not applied to browser.py and not runtime proof. Need owner/Anti4th-fileexception under PLAN/AGENTS. Full evidence/patch at phase2report READER-SCOPE-GATE.md. ExistingWIP/8protectedhashes preserved; no runtime/process/DBproduction/provider/public/commit/push. Phase2notDone; phase3/4/DF/link remain gated.


## Direct owner fourth-file approval — 2026-11-29T00:28:00.332582+07:00

Owner explicitly approved the concrete previous request: “a duyệt em nhé”. This authorizes adding browser.py as the fourth file for the exact opt-in strict-reader patch already staged/reviewed/tested. No restart, production DB write, public/provider action, new architecture or Data Foundation scope is implied. Source/proposal/protected hashes matched before application.


### Phase2 software verified — 2026-11-29T00:29:50.124138+07:00

Owner approved4thfile; exactpatch applied, actualsource176passed/10.70s/0socket/exit0; AST4PASS/diffcheck0/otherprotected7unchanged. Proof phase2REPORT.md + verification-final.json. Supersedes prior pending-reader gate for softwareonly. No runtime/public/provider/DBproductionwrite/process/commit/push or Anti signoff. Phase3canstartsequentially; task remainsInProgress.


### Phase3 verified; phase4 opens sequentially — 2026-11-29T00:43:50.028000+07:00

Phase3combined369pass/9.02s/0socket/exit0, independentreview no remainingblocker, AST3PASS/diffcheck0/protected6unchanged. Proof phase3REPORT.md/verification.json. No runtimeapplication. Phase4starts only now in4listedsourcefiles; keywordnullable + truthfulpostmetrics, no keywordcustomers/click/orders. Backups/readback/protected7hashes at `reports/threads-growth-quality-20261128/phase4-20261129T004350-VN`. TaskInProgress; DF/linkscope/AntiGate unchanged.


### Phase4 software verified / implementation handoff — 2026-11-29T00:55:45.365146+07:00

Finalcombinedgrowth+customer391passed/10.54s/0socket/exit0; independentreviewzeroyieldfindingfixed, AST4PASS/diffcheck0/7protectedhashesunchanged. Proof `reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/REPORT.md` + verification.json. SourcePhases2–4completewithinassignedscopes, withowner4thfileexceptionphase2.

Readonlyproductionreportmode=ro/queryonly:2610storedposts, no keywordcolumn/knownsource0; historicalattributionunknown. No productionmutation/runtimeapply/restart/stop/public/provider/customeraction/commit/push. Runtime/14daymeasurement/Claudeverify/AntiSignoffstillpending; phase5/DF/voucherintegrationnotopened. FulltaskInProgress, noDone/archive.

**Execution Done. Cần Claude Code verify + handoff.** Softwareexecutiononly.

## Runtime readback after authorized apply — 2026-11-29 08:32 VN

- PM2: `Threads_Growth` PID3269070 online, restart count6, uptime38m. Heartbeat PID matched, phase waiting, age28.1s (stale threshold180s), error_type null.
- New log bytes since pre-restart offsets: app.log 340 lines / 49,398 bytes; Growth stdout67 lines / 7,550 bytes; stderr14 lines / 658 bytes. No log file truncated/rotated.
- Two post-restart full cycles (07:54:06 and08:14:08 VN): each scanned60 posts from6 keywords; each keyword fetched10 and qualified0; ingested0, posted0, failed0, errors[]. Reviewed/blocked26/26 then21/21. Inbox checked once per cycle, sent0; follow-up pages checked0.
- Stderr preserves one restart-boundary traceback ending in KeyboardInterrupt at worker.py:130 watchdog_sleep/signal.alarm. Current worker/heartbeat remain healthy; the two cycles report no errors.
- Query-only SQLite readback: keyword column present, 2,612 rows, known non-empty keyword0, null/empty2,612; status counts failed19/pending32/posted513/rejected2048.
- Result: runtime path is live and two cycles completed; no qualified posts, new ingestion, reply, or customer/order outcome was observed. Keyword provenance on new posts remains untested; due-service interleaving is still not directly proven. No database write or customer/provider/public action.
- Proof output and limits are recorded in PLAN-200 under “Runtime readback after owner-authorized apply”. Keep TASK In Progress; 14-day observation, Claude handoff, Anti Sign-off remain pending.

## Continued runtime observation — 2026-11-29 09:26:57 VN

- Same Growth PID3269070/restarts6 online; heartbeatworking age19.9s/error null at09:25:39VN. Stderr unchanged since07:50:11VN.
- Three further complete cycles08:36:03/08:57:31/09:18:25VN, each scanned60/ingested0/posted0/failed0/errors[]. Five scans since restart total300search occurrences, not unique posts.
- Readonly DB09:26:50VN:2615rows (+3), rejected2051 (+3), posted513/pending32/failed19 unchanged. Known keyword3, unknown2612.
- Rows2617/2618/2619 preserve actual keywords; runner logs identify2seller/promotion and1low customer likelihood(score5) rejection after the first opportunity gate. These persist for audit but return no ingest result; no new public reply was observed.
- Keyword provenance now observed on3new rejected rows; successfulsend/ambiguity guards, due-service interleaving and14day outcomes remain pending. Detailed actual output/limits in PLAN-200 > Continued runtime proof. No source/config/DB/process/customer/provider/public action; TASK InProgress, Anti/Claude gates unchanged.

## Customer-count correction / acquisition diagnosis — 2026-11-29 10:10 VN

- Root readonly Store join confirmed1NEW Threads-source user joined08:03:24VN, source threads_ai_auto_anlinh, SAME user's MuseAI1B BH2D order done/nonrefunded08:07:28–30VN and1paidtopup. No customer identity copied. This establishes a real Store outcome, not attribution to current Cashbot scans.
- customers=null means conversions.report skipped when report.acted false (worker1014–1016), not0customers. Prior observation's lack of verified outcome was incomplete measurement; do not repeat as absence of customers.
- Seven current Growth cycles:420searchoccurrences,180reviewed,176firstgateblocks,4AI-rejected,0ingested/posted/failed,errors[]all7. Raw harvest738/42searches truncated to10/search before freshness. No unique-person claim.
- Public sample review found no clearCashbot buyer in creator-cart/promotion/payment-support examples; fourth postpurchaseinquiry score25. Most candidates never reach AI; rigid literal-platform/need gate and query/offer mismatch are evidenced bottlenecks.240freshness/dedupe exclusions and176gateblocks have no detailed retained reasons, so false-negative rate remains unknown.
- Actual output/query/source/limits/proposed audit are in PLAN200 > Acquisition diagnosis and customer-count correction. No source/config/DB/process/public/provider/customer actions. InProgress; next implementation requires its own approved scope; Anti/Claude gates remain open.

## Owner-directed agent-first feature

Owner explicitly approved implementing context-first analysis before semantic rejection. Four source/test files and acceptance are listed in PLAN-200 owner-directed feature addendum. Software implementation/verification starts; no runtime reload or customer action yet. Proof/backup reports/threads-growth-quality-20261128/contextual-20261129T111828-VN. Anti/Claude handoff unchanged.


## Context-first software verified / current runtime hold — 2026-11-29T13:18:37.300800+07:00

- Required Growth+customer acquisition482passed/0failed; wider490passed/3failed/28.03s/sockets0. The3failures exactly match pre-feature baseline, not a fully green wider suite. Product-binding defect fixed;9newregressions passed after4failed beforefix. Original82contextualcases+9new=91additional vs391baseline. Independentreview no remainingblocker.
- Only approvedfeature4source/testfiles; protected7hashesunchanged. RuffF/E9/AST/diffPASS. After combined suite only an unused worker import was removed, proven by exact AST equivalence/consumersearch0/importsmoke0socket; no logic/testchanged. Final hashes/delta andactualoutput in `reports/threads-growth-quality-20261128/contextual-20261129T111828-VN/resume-20261129T131223-VN/REPORT.md` and release-verification.json.
- Runtime13:13:23VN unchangedPID3269070online/restarts6;contextualreceipts0/newfeatureunapplied.17cycles16scans960occurrences,1ingested,0confirmedacquisitionreplies,1separateownpost.8cyclesheld for localrow#2622cashbot/us28qt unconfirmed since11:04:22VN; do not inferunsent/clear/reapprove/retry.16customersnull are unqueried,not0. Readonly proof `reports/threads-growth-quality-20261128/contextual-20261129T111828-VN/resume-runtime/REPORT.md`.
- Context-first softwareexecutioncomplete. Runtimeapply/reconciliation, real-modelhumanclassificationcheck,14dayoutcomes,Claudehandoff/AntiSignoffpending; no runtime/process/productionDB/provider/public/customeraction/commit/push. TaskInProgress; noDone/archive.

**Execution Done. Cần Claude Code verify + handoff.** Context-first software scope only.


### Owner-authorized context-first runtime apply — 2026-11-29T13:27:19.217480+07:00

Owner explicitly says “vay em cho chay code moi di em”. Apply only the reviewed context-first release to Threads_Growth at a fresh quiescent waiting phase. Release/source4hashes and protected7hashes matched before action; required482pass and wider3knownbaselinefail proof retained. Current PID3269070/restarts6,heartbeatphasewaiting; restart not yet run. Preserve existingquota/roles/config and unconfirmedrow#2622; do not clear/reapprove/retry it. No sourceedit,otherprocessrestart,environmentupdate,commit/push,phase5/DF/voucher change. Capture actual process/heartbeat/newlog/SELECT-onlyreceipt proof before claiming runtime success. Evidence `reports/threads-growth-quality-20261128/contextual-runtime-20261129T132719-VN`. FullPLAN/TASK remainInProgress; Anti/Claude gates unchanged.


### Context-first runtime applied and actual reader observed — 2026-11-29T13:33:04.194913+07:00

- Direct owner reload executed once at safe waiting boundary13:27:55VN(age69.5s/PID3269070/errornull). Actual `pm2 restart Threads_Growth` exit0; oldPID3269070 exited,newPID3593794online/restarts7,workerstart13:27:59VN. Other projectedPM2processmetadata unchanged; noenvupdate/config/role/quota/sourcechange.
- At13:31:44VN heartbeatPIDmatches3593794,working,age11.6s,errornull. Sixsearches→28freshcandidates13:30:54. ActualINFOcontextdecisions13:31:08/13:31:33 and2newpersistedreceipts(local2623/2624,cashbot/irrelevant/rejected),evidencequotes1/2/bodySHAmatch;0contextreaderrors inthispartialreadback. This establishes actual newsemanticexecution, not only processreload. Firstcompletecycle notyetobserved; no accuracy/growth/sendclaim.
- Unconfirmedrow#2622bytehashunchanged; no clear/reapprove/retry. Same-accountguard preserved. Source4/protected7hashesmatchreviewedrelease. Stderrgained557bytes/1KeyboardInterruptatoldworkerrestartboundary; newprocessonline/noimportsyntaxfatalmarkers. No manualproductionDBwrite or forcedmodel/browser/provider/customer/publicoperation; authorizedworker naturally persistedclassifications. Nootherprocessrestart/commit/push/phase5/DF/voucher.
- Proof actualcommand/state/log/SELECT-onlyreceipts: `reports/threads-growth-quality-20261128/contextual-runtime-20261129T132719-VN/REPORT.md` + runtime-verification.json,first-context-result.json. Runtimeapplyseparategate nowfulfilled for initial execution; fullPLAN/TASKInProgress,14day/humanclassificationevaluation/Claudeverifyhandoff/AntiSignoffremainpending.

**Execution Done. Cần Claude Code verify + handoff.** Runtimeapply + initialsemanticexecution only; firstcycle completion notyetverified.

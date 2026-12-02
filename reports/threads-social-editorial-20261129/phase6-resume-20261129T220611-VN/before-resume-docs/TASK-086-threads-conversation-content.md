# TASK-086 — us28qt: hội thoại rộng và content theo Foundation

| Field | Value |
|---|---|
| ID | TASK-086 |
| Status | In Progress — owner approved software execution;3original/dayVN amendment |
| Priority | P1 |
| Owner | Chủ bot/Antigravity duyệt scope và gate |
| Executor | Codex — owner-approved |
| Created by | Codex theo yêu cầu trực tiếp lên plan ngày29/11/2026 |
| Related Plan | PLAN-201 |
| Related ADR | ADR-071 Accepted by owner for PLAN-201 scope |

## Objective

Xây nhánh tương tác tự nhiên và đăng content riêng cho us28qt, theo ngữ cảnh và Foundation, loại chính trị/tôn giáo, rồi giới thiệu hai bot đúng lúc. Kết quả kỹ thuật là khả năng hội thoại/content/sendguard có proof; phản hồi/khách thật cần đo sau pilot.

## Scope đề xuất

- Tách social suitability khỏi commercialfit; conversation có thể bot_target=null.
- Cổng topic/fact/media ở source, draft, operator-edit và mỗi incomingturn; uncertainheld.
- Adapter Foundation/versionhash, addressing và review cảbatch.
- Context reader/last6publicturns/7daywindow, theo cả comment dưới own-post; không enrich đời tư.
- Editorial path riêng, pool10ý tưởng/8nháp CONTENT-201, không salefooter tự động.
- Hai bảng additive trong GrowthSQLite, actionledger/CAS/strictproof/single-submit/unconfirmedhold chung; ADR duyệt trước schema/coreflow.
- Một worker/profile hiện có, flagsdefaultoff, roleus28qt→hai bot chỉ tại gate được duyệt; anlinhdisabled.
- Pilot7ngày 3original/3opener/2newfollowup tốiđa/ngày, nằm trongtrầnchung20reply/ngày3/giờ; follow-up hiện đangcounterriêng15/ngày nên budgetchung làthayđổi phải duyệt.

Chi tiết từng pha/file và hai feature4file nằm trong PLAN-201; không execute vượt scope.

## Out of scope

Không implement hoặc đăng/tươngtác trong lượt lậpplan. Không coldDM/like/follow/newautomation/process/Redis/UI,customerbotcode/DB,tiền/giá/providerbuy/Shopeesync/voucher/modelrouting. Không giải phóng#2622,không revivePLAN189,không commit/push.

## Blockers/gates

- Owner approved plan execution with3original/day; human-corpus/shadow/runtime/unresolved gates still apply before any new public lane.
- Role hiệnus28qtCashbot-only; hai bot cầnphêduyệt rõ.
- Own-post/follow-up legacy chưa đủdurablefence; không cho nhánhmới đi vòng.
- #2622unconfirmed ở checkpointđãđọc, phải re-read trướcactivation; khôngclear/retry.
- Foundation cóprovisionalparts,ownerratingschưacótoànbộ; cầnreviewnháp vàcorpus thật.
- Workingtreebẩn; giữWIP/hash/diff từngpha. Source/media/counterthiếu khôngđượcbịa.

## Acceptance Criteria — đồng bộ PLAN-201

- [ ] AC1: Ordinarysocialconversation không cần buyerintent/botmention/link/CTA/câuhỏi; target=null hợp lệ cho us28qt enabled+socialflag, editorial còn own_posts; không serves(None)/gán bot giả.
- [ ] AC2: Politics/religion/mixedblocked ởmọigiaiđoạn; uncertainheld; harmlesswordsaccepted.
- [ ] AC3: Fact/opinion/joke/media/injection/providerfail đượcxửlýđúng; không fallbacksendablehoặcbịafacts.
- [ ] AC4: Foundationversion/hash/addressing vàownerreviewrõ; khôngcopycaption/trảinghiệmhoặclặpbàicũ.
- [ ] AC5: Publicmemory/parent/speakerđúng; monitorownpostreplies; stop/refusal/topictransition/tamperguard.
- [ ] AC6: Bridge cócontext/quyền/catalog/copy/linkhợplệ; khôngmởanlinhhoặctựchuyểnbottráirole.
- [ ] AC7: Pre-submitclaim fence ledger+native atomic, exacttext/oneclick/strictproof; restart/delay/timeout/feature-off/expiry/oldroutekhônggửilặp; old-identical original không proof; unknownheld.
- [ ] AC8: Khôngbypass#2622/otherunresolved; budgetchung20rolling24h/3rolling1h khôngcộngthêm; legacy/projectiondedupe atomic vàreservationsgiữquatoggle; neworiginal3/ngàyVN riêng.
- [ ] AC9: Singleworker/profile,quiet/checkpoint/disabled/spacing/caps/deadline/defaultoff; khôngautoresumeoldjobs.
- [ ] AC10: Editorial khôngautofooter; draft/send/proofstatesriêng; sourcelearning/facts/media cótrace.
- [ ] AC11: Mock/tempDB/socketdeny tests cóactualproof;3baselinefixturefailđượcso sánhtrungthực.
- [ ] AC12: Pilotchỉsauapproval; đootherresponses/continuations/confirmedactions/botoutcomesriêng; unknownkhôngthành0.

## Execution Notes / Verification Proof

29/11/2026: PLAN201 software scope owner-approved; ADR071 accepted by owner for this scope only. Phases 1A/1B/2/3/4 and 5B have helper verification recorded in PLAN201 and `reports/threads-social-editorial-20261129/execution-20261129T142424-VN/`. Final targeted results: 87/171/69/65/34/74 passed respectively; all used zero-socket verification. These are helper contract proofs, not full feature/real-model/human-corpus/runtime proof. Phase5A and phase6 integration remain in progress; no production schema/role/runtime/public send. Flags defaultoff; #2622 unchanged; Anti/Claude and human-corpus review gates pending.

## Status History

| Date | Status | Note |
|---|---|---|
| 2026-11-29 | Planned — draft | Chủ bot yêu cầu Codex lênplan đểxem, chưaapproveexecute. |

Anti sign-off/Claudehandoff chưa thực hiện; không markVerified/Done/archive từbảndraft.

Planning review clarified: unresolved safety reader survives feature-off/expiry; rollback must not run a guard-incompatible publisher. These are proposed implementation acceptance, not current runtime changes.

Owner approval 2026-11-29T14:24:24.891635+07:00: implement PLAN201with3original/day at11:45/17:30/20:15VN initialtestslots; replycaps/guardunchanged. Sourcehashbaseline28match; proof reports/threads-social-editorial-20261129/execution-20261129T142424-VN. No runtimeapply orpublicsend fromthischeckpoint.


| 2026-11-29 | In Progress — software helpers verified | Phases 1A/1B/2/3/4/5B proof recorded; next phase 5A durable safe-public-action integration, then phase 6 worker wiring. No runtime activation or public action. |


Phase 5A continuation hold (2026-11-29): `phase5A/AUDIT.md` records a read-only reproduction that the Phase2 ledger accepts a receipt missing observed author/body, plus a native timestamp overwrite. The required invariant fix belongs at the SocialStorage transition boundary, adding `social_storage.py` and its regression tests beyond the four Phase5A declared files. Stop and get Antigravity scope amendment before Phase5A/6 integration; no public/runtime action.


Phase 5A scope hold resolved on 2026-11-29 after owner instruction to continue PLAN-201. Added the canonical `social_storage.py` proof/native invariant and `tests/test_threads_social_storage.py` regression coverage to the four sender files; no wrapper bypass. Proof: `reports/threads-social-editorial-20261129/execution-20261129T142424-VN/phase5A/REPORT.md` — 97 public-action tests and 85 ledger tests passed, both zero socket attempts; Ruff/AST/whitespace/diff checks passed. Next: Phase 6 worker/search/runner integration; flags remain default-off and runtime/public-action gates remain pending.

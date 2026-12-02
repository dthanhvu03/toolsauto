# PLAN-201 — Vá kiểm tra tài khoản và xác nhận một reply thật

Cập nhật 2026-11-30T20:12:43.350060+07:00.

## Kết quả

**Đã đăng đúng một reply mới**, nativecreated20:04:07 ngày 30/11/2026 giờVN.

Link: https://www.threads.com/@us28qt/post/DgXeBAMGNYI

Nội dung: “Bớt canh token, chuyển sang canh giờ kẻo hỏi một câu rồi tò mò thêm mười câu =)))”

Bài cha: https://www.threads.com/@ronaldtran_com/post/DgXMtCoGBD5

## Sửa đúng phạm vi đã duyệt

Chỉ sửa `GrowthBrowser.live_handle` trongbrowser.py và thêmtestsởtests/test_threads_growth.py. Danh tính lấy từnav/role=navigation ngoài nội dung, có ba điểmHome/Search/Activity; các profileroot cùngorigin phải đồng thuận. Không dùng cachedhandle, authorhayURLđangxem, khôngclickđiềuhướngfallback. Unknown/malformed/conflict/URLraceheld; checkpointvẫnpropagate. Composer/publisher/fence/proof/worker/adapter/configgiữ nguyên trong lần bổ sung.

25regressions thực tế fail trước→25pass sau. Bộ rộng866pass/1knownhistoricalrolefixturedeselected/0socket. Ruff/diffcheckexit0. IndependentCodexsource review không có blocker; không phải Anti/Claude sign-off. Probe thật19:58:13–19:58:42VN:3identityreadsus28qt,URLvàinlinecomposer không đổi.

## Một click và đối chiếu bằng chứng

Nháp mới tạo/duyệt bằngcanonicalflow sau freshpostAIreread. Pin exactaction/text/hash/parent/source/config. Driverinvocation1,hook+claim1,inlineclick1,fallback0,khôngretry. Claimat20:04:06.522VN,nativecreated20:04:07VN. Phản hồi tức thời chưa cóproof, giữunconfirmed đúng thiết kế; không nhận thành công từtoast.

Đọc lại bài nguồn: observedauthorus28qt,exacttext/codeDgXeBAMGNYI,is_replytrue,reply_level1. Serverreply_to_post_id4041755062343045369 khớp observedroot.pk4041755062343045369 vàrootcodeDgXMtCoGBD5. Timestampnative sauattempt. Chuẩn hóa quan hệ từforeignkeythật, không suy từURLtrang. Unchangedstrict_public_proofvàSocialStorage._valid_proofđềupass. Canonicalfinish_actionchỉđốichiếuunconfirmed→posted; đọc lạiposted/proofvalid. Không gửi lại/reset/reapprove. Bảnfailed_before_submitcũ giữ nguyên; cảhai lần kiểm chứng cộng lạiđúng1actualclick.

## Trạng thái và hạn chế còn lại

- 17/17finalchecksPASS;Threads_Growthstopped/PID0,browserđóng,unsettled0. Lịch đăng/tương tác tự động vẫn đangdừng theo chỉ đạo.
- Cấu hình/role/limits/sourcepins/#2622/9processkhác/legacyGrowthrows/backlog/failedactioncũ giữhash. Không chạm luồng khách,tiền,providerconfig; khôngcommit/archive/signoff.
- Khâu tự nhận proofngay saugửi vẫn thiếu fieldnative `reply_to_post_id` trongparserhiệncó. Lần này đãđốichiếubằngchứngthậtthànhcông; khônggọi đâylà chứngminhauto-confirmđãhoànchỉnh. Phần sửa parserkhácchưagiao vàchưa thực hiện.
- Không suy ra khách/đơn/doanhthu từreplynày. FullPLAN-201/TASK-086vẫnInProgresscho pilot/review/outcomes.

## Proof

`pytest-identity-before.txt`, `after-verification-0.txt`, `pytest-wide-after.txt`, `independent-identity-review.md`, `live-identity-after.json`, `verified-release.json`, `fresh-preparation.json`, `one-send/one-reply-result.json`, `strict-reconciliation-observation.json`, `strict-reconciliation-persisted.json`, `reply-under-parent.png`, `runtime-final.json`. Read-onlyprofileRepliesprobeđãgặppublication_budget_nodes; nókhôngsửadữliệu vàkhôngđượcdùngđểchứngminhposted.

**Execution Done. Cần Claude Code verify + handoff.** Identityrepairandexactly-one-real-replymilestonecomplete; fullPLAN/TASKnotDone/archived.

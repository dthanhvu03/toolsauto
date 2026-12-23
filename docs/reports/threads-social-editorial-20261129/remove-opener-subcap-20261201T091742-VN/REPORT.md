# Đã gỡ trần riêng opener3/24h — Threads Growth

Cập nhật 09:36:46 ngày 01/12/2026 giờ Việt Nam. PLAN-201 / TASK-086, Executor Codex; chủ bot duyệt trực tiếp “bỏ trần đi em” sau chẩn đoán hàng31approved.

## Kết quả

Đã gỡ giới hạn riêng **3 bình luận mở chuyện trong rolling24h** ở cả preflight của worker và atomic claim trong ledger. Bản mới đã nạp lúc **09:34:48 ngày 01/12/2026**, PID **766008**, online; startup **10/10 kiểm tra đạt**. Đọc cuối vẫn cùng PID/heartbeat khớp/error null, tài khoản us28qt ACTIVE, stderr mới0byte.

Các giới hạn tiếp tục áp dụng: sharedreply **20/rolling24h và3/rolling1h**, follow-up mới2/24h, bài gốc3/ngàyVN theo slot11:45/17:30/20:15, giãn cách, quiet00:30–06:30, pilot đến06/12/2026 23:49:02, quyền account, chính sách/ngữ cảnh, exacttext, atomicclaim, strictproof và giữ unconfirmed khi kết quả chưa rõ. Chỉ us28qt; anlinh không bật.

## Phạm vi source/test đúng ba file

- app/features/threads/growth/worker.py: bỏ so usage opener24h với trần riêng ở preflight; giữ tương thích cấu hình0/âm là tắt nhánh.
- app/features/threads/growth/social_storage.py: bỏ nhánh claim trả opener_cap tại3/24h; các guard liền kề giữ nguyên.
- tests/test_threads_social_storage.py: cập nhật expectation cũ, thêm tempSQLite/fake-worker regressions cho lượt thứtư, trần chung, unknownhold và zero-off.

Chỉ hai method production thay đổi: publish_social_actions và claim_action; 61 method worker khác và26 method storage khác được bảo toàn. Rà soát độc lập còn kiểm full module AST sau khi loại đúng hai method, không có drift khác. Đủ38hash release hiện tại khớp. Không sửa config/UI/schema/customer/provider hoặc commit/push/archive.

Key tương thích social_openers_per_day vẫn hiện số3 trong snapshot cấu hình; **giá trị dương không còn là trần gửi**. Key chỉ tiếp tục cho phép0/âm tắt nhánh tại các gate vốn có; không sửa registry/UI trong scope này. Bộ đếm opener_24h giữ để đo, không dùng làm trần riêng nữa. Không thay thế bằng một số giả rất lớn.

## Proof kiểm thử

Trước sửa source, regression chọn lọc thực sự cho **3failed/1passed/87deselected**,0sockets: claim lượt opener thứtư và preflight cấu hình dương1/3 đều bị chặn. Zero-off đã pass. Sau vá, cả module đạt:

```text
COMMAND ["venv/bin/python", "reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/verify-no-network.py", "tests/test_threads_social_storage.py", "-q", "-p", "no:cacheprovider", "--tb=short"]
........................................................................ [ 79%]
...................                                                      [100%]
91 passed in 5.07s
SOCKET_CONNECT_ATTEMPTS=0
VERIFY_EXIT=0
```

Bộ rộng9module: **1failed,1183passed in71.24s**, SOCKET_CONNECT_ATTEMPTS=0, VERIFY_EXIT=1. Một lỗi duy nhất là test_checkpoint_safeguards_1411 đang giả định role chỉcashbot trong khi quyền chủ bot đã duyệt làcashbot+ai_store; cùng lỗi baseline đã được tái hiện trước vá trong evidence reply-parent-parser. Không sửa fixture/roles để làm xanh.

Lệnh bộ rộng: `["venv/bin/python", "reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/verify-no-network.py", "tests/test_threads_growth.py", "tests/test_customer_acquisition.py", "tests/test_threads_social_policy.py", "tests/test_threads_conversation.py", "tests/test_threads_editorial.py", "tests/test_threads_social_config.py", "tests/test_threads_context_reader.py", "tests/test_threads_social_storage.py", "tests/test_threads_public_actions.py", "-q", "-p", "no:cacheprovider", "--tb=short"]`. Output đầy đủ: pytest-wide-final.txt. Ruff/py_compile/gitdiffcheck ba file đều exit0; source-patch-verification.json/test-scope-verification.json chứng minh scope. Independent Codex review: không còn blocker source/test; không phải Anti/Claude sign-off. Existing tests xác nhận shared20/3, followup2, original3/slots, spacing, bindings/authorization và legacy/unconfirmedholds còn hoạt động.

## Proof nạp runtime

Đã chờ vòng cũ kết thúc. Safe boundary 2026-12-01T09:33:40.487390+07:00: phasewaiting, heartbeat tuổi3.2s khớpPID391869,0browserchildren/profileunlocked/unsettled0. pm2stop exit0, oldPID về0/profilefree; sau đó chỉ restart Threads_Growth exit0, newPID766008. Không cắt browser đang đọc/gửi.

Startup runtime-initial.json đạt10/10: onlinePIDmới/heartbeatmới/errornull/stderr0/ACTIVE/configroleslimits/38hashes/unsettled0/nineotherprocesses/#2622 đều đúng. Đọc cuối 09:36:46 tiếp tục khớp. Không restart process nào khác; không operator cập nhật DB sản xuất, reset/reapprove/backlog sweep hoặc ép gửi thử.

## Trạng thái hàng chờ và giới hạn kết luận

Hiện 34 action approved trong snapshot; Không có submitting/unconfirmed canonical hoặc legacy ở lần đọc cuối. Số hàng có thể thay đổi do worker tự chạy. Chưa có vòng tự nhiên hoàn tất sau nạp (last_cycle=null).

Chưa dùng startup hoặc fake test để tuyên bố31nháp đều gửi được hay có reply thật mới sau lần nạp này. Worker sẽ xét tự nhiên theo các guard hiện có. Hai receipt cũ, ngữ cảnh có thể đổi và batch20cũnhất vẫn là hành vi cũ ngoài scope; không xóa/duyệt lại hoặc chỉnh chúng trong lượt gỡ trần.

Nếu lần gửi tự nhiên có kết quả mơ hồ thì tiếp tục hold và đối chiếu bằng chứng, không retry mù. Pilot outcomes/owner voice ratings/Anti/Claude review vẫn pending, fullPLAN/TASK InProgress.

## Bằng chứng

reports/threads-social-editorial-20261129/remove-opener-subcap-20261201T091742-VN: before-runtime.json, before/, pytest-opener-subcap-before.txt, pytest-opener-subcap-after.txt, pytest-wide-final.txt, software-final-verification.json, source-patch-verification.json, test-scope-verification.json, independent-review.md, verified-release.json, safe-stop-watch.json, safe-stop-command.txt, pre-reload-database.json, reload-command.txt, runtime-initial.json, runtime-final.json và logs.

**Execution Done. Cần Claude Code verify + handoff.** Hoàn tất mốc gỡ trần riêng opener và nạp runtime; không markDone toàn PLAN/TASK hoặc nhận kết quả kinh doanh.

# Bản vá xác nhận reply Threads — 30/11/2026

Cập nhật 23:15:37 ngày 30/11/2026 giờ Việt Nam. PLAN-201 / TASK-086, Executor: Codex. Đây là hoàn tất mốc vá parser đã được chủ bot duyệt; toàn PLAN/TASK vẫn In Progress.

## Kết quả đã kiểm chứng

- Bản vá hai file đã được nạp vào Threads_Growth lúc 23:05:10 ngày 30/11/2026. Đọc lại hiện tại: PID 391869 online; tài khoản us28qt ACTIVE/enabled; anlinh vẫn disabled.
- Reply cũ thực sự được tạo lúc **22:05:52 ngày 30/11/2026**, được đối chiếu và ghi posted lúc **23:05:09**. Hai mốc này khác nhau; không phải một reply mới lúc 23:05.
- Permalink: https://www.threads.com/@us28qt/post/DgXr8qWCaKz
- Nội dung: “Tên đồng nghiệp thì quên chứ mục tiêu nghỉ hưu sớm vẫn nhớ như in =)))”. Bằng chứng trực tiếp đúng us28qt, nguyên văn, loại reply và bài cha DgXibnZkwMY; cả hai canonical validators đã PASS.
- Không còn submitting/unconfirmed ở cả ledger và ba bảng legacy. Không gửi lại, reset hoặc duyệt lại action đã gửi. Trong thao tác đối chiếu, tất cả hàng Growth khác được bảo toàn theo hash.

## Phạm vi bản vá

Chỉ app/features/threads/growth/browser.py và tests/test_threads_public_actions.py. Trong production module, chỉ method _reply_observation thay đổi; 51 hàm khác được bảo toàn.

Parser nhận reply_to_post_id tại node hoặc text_post_app_info và giải qua ID/PK thật của parent đã quan sát trong cùng payload. Giữ nguyên kiểm tra tác giả, nguyên văn, loại reply, đúng parent và số kết quả. Dữ liệu thiếu, sai định dạng, ID trùng/không nhất quán, compound-ID khác owner, hoặc parent mâu thuẫn đều không tạo proof. Không suy parent từ URL và không nâng ngân sách parser.

SHA-256 browser.py: 2a65d7d737fcb5a2d69583b2c23078ce09334c0a84c54ca52cbbf5c65d71cf54

SHA-256 test: cb2a7f0e9e3dd4f530547901f6a6f1b61f87368e4fedc206889b5719c5f85d89

Đối chiếu hiện tại khớp đủ 38 hash của release. Không sửa lại source hoặc chạy lại các bộ test đã hoàn tất trong lượt tiếp tục này.

## Kiểm thử và rà soát thực tế

Kết quả lưu từ lượt triển khai trước, được tái sử dụng vì hash không đổi:

- Hồi quy trên bản trước vá: 21 failed / 27 passed, zero socket attempts (test-before-verification.json). Các ca bổ sung từ rà soát compound-ID ban đầu 12 failed / 1 passed; đã được sửa trước release cuối.
- Bộ liên quan: **344 passed in 18.68s**, SOCKET_CONNECT_ATTEMPTS=0, VERIFY_EXIT=0.
- Bộ rộng: **1 failed, 1177 passed in 42.94s**, SOCKET_CONNECT_ATTEMPTS=0, VERIFY_EXIT=1. Lỗi test_checkpoint_safeguards_1411 giả định role chỉ có cashbot trong khi role chủ bot đã duyệt gồm cashbot + ai_store. Cùng lỗi được tái hiện bằng method trước vá; không sửa fixture hoặc quyền tài khoản để làm xanh test.
- Ruff exit0, py_compile exit0, scoped git diff --check exit0; toàn bộ test definitions có trước được giữ nguyên.
- Rà soát Codex độc lập: **21/21 pure/adversarial checks PASS**, gồm hai capture Threads thật, legacy/partial IDs và ID/owner conflicts. Không còn blocker của scope này; đây không phải Anti/Claude sign-off.

Lệnh và output bộ liên quan đã lưu nguyên văn:

```text
COMMAND ["venv/bin/python", "reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/verify-no-network.py", "tests/test_threads_public_actions.py", "tests/test_threads_context_reader.py", "tests/test_threads_social_storage.py", "-q", "-p", "no:cacheprovider", "--tb=short"]
........................................................................ [ 20%]
........................................................................ [ 41%]
........................................................................ [ 62%]
........................................................................ [ 83%]
........................................................                 [100%]
344 passed in 18.68s
SOCKET_CONNECT_ATTEMPTS=0
VERIFY_EXIT=0
```

Lệnh bộ rộng cùng output đầy đủ ở pytest-wide-final.txt; so sánh lỗi cũ ở pytest-known-prepatch-role-fixture.txt. Static commands/output nằm trong software-final-verification.json.

## Bằng chứng sống và nạp runtime

23:02:53 ngày 30/11: đọc trực tiếp permalink bằng bản parser đã review, tự tìm đúng quan hệ cha từ native reply_to_post_id; both_canonical_validators_pass=true. Đây là lượt chỉ đọc với dữ liệu thật, không phải lần gửi thử. Bước discovery trên profile trước đó gặp publication_budget_nodes; dùng một permalink đã quan sát để đọc bounded và xác minh. Không nhận đã sửa vấn đề budget discovery riêng này.

23:05:09: canonical finish_action chuyển đúng opener:us28qt:DgXibnZkwMY từ unconfirmed sang posted sau strict proof. Các hash bảo vệ trước/sau giống nhau. Chỉ sau đó khởi động lại Threads_Growth; startup 23:05:12 đạt **11/11 kiểm tra**.

Đọc lại 23:15:37:

- PM2: online, PID 391869, vẫn là PID đã nạp bản cuối; không restart thêm.
- Heartbeat: 23:06:40, phase=working, error=None, khớp PID. Tuổi 537.2 giây; ngưỡng stale do status công bố 2700 giây. Kiểm tra riêng heartbeat <180s tại 23:13:17 không đạt (tuổi 396.8s), nên không gọi heartbeat hiện tại là mới trong ba phút hoặc dùng nó để tuyên bố đã hết vòng. Không đổi threshold của ứng dụng.
- Chưa ghi nhận vòng tự nhiên hoàn tất sau lần nạp này (last_cycle=null).
- Stderr từ thời điểm nạp: 0 byte; session ACTIVE, roles/config/limits nguyên trạng, zero unsettled; cả chín process khác giữ nguyên metadata đã đối chiếu.

## Lịch và giới hạn tiếp tục áp dụng

Chỉ us28qt; tối đa ba bài gốc/ngày theo slot 11:45, 17:30, 20:15 giờ Việt Nam với jitter hiện có. Reply chung 20/rolling24h, 3/rolling1h; opener 3/ngày và nhánh follow-up mới 2/ngày là trần con. Quét 20 phút; giờ nghỉ 00:30–06:30. Pilot kết thúc 23:49:02 ngày 06/12/2026. Nếu kết quả gửi chưa rõ, tiếp tục giữ unconfirmed và chặn public send mới.

## Phần chưa được chứng minh và bước kế tiếp

Chưa có một reply mới sau bản vá được kiểm chứng tự xác nhận ngay trong worker tự nhiên. Live read đã chứng minh parser nhận được quan hệ reply thật; không đồng nhất điều đó với future end-to-end automatic confirmation. Không ép gửi thêm chỉ để tạo proof. Chưa ghi nhận vòng tự nhiên hoàn tất sau lần nạp này (last_cycle=null).

Lỗi RuntimeError xác nhận bài gốc trước đó vẫn thiếu stack/nhánh lịch sử; không gán nguyên nhân đó cho parser reply. Các draft cũ gặp reader_snapshot_changed/preflight_invalid vẫn giữ guard; không sửa hoặc bulk approve backlog trong scope này. Owner voice ratings, pilot outcomes, số khách/đơn/doanh thu và Anti/Claude review vẫn chưa hoàn tất.

Bước tiếp theo: quan sát chu kỳ/tương tác tự nhiên trong pilot đã bật, kiểm tra proof của action mới khi có; kết quả mơ hồ thì đối chiếu chỉ đọc, không retry mù. Rủi ro mới hoặc sửa thêm source cần scope riêng.

## Hồ sơ bằng chứng

Thư mục: reports/threads-social-editorial-20261129/reply-parent-parser-20261130T223030-VN

Nguồn chính: verified-release.json, software-final-verification.json, pytest-relevant-final.txt, pytest-wide-final.txt, pytest-known-prepatch-role-fixture.txt, independent-review.md, live-readonly-parser-proof.json, reconciled-existing-reply.json, final-reload-command.txt, runtime-final-initial.json, continuation-runtime.json, continuation-final-runtime.json và log kèm theo.

Lượt tiếp tục này chỉ đọc runtime/DB/config/process/source và hoàn tất báo cáo/checkpoint. Không mở browser, public send, sửa production DB/config, restart, commit/push/archive hoặc ký thay reviewer.

**Execution Done. Cần Claude Code verify + handoff.** Hoàn tất mốc sửa parser, đối chiếu reply thật và nạp runtime; không mark Done toàn PLAN/TASK.

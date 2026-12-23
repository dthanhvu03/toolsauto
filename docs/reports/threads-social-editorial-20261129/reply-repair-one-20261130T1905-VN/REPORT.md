# PLAN-201 — Tiếp tục vá reply, kiểm chứng một lần

Cập nhật 2026-11-30T19:48:45.294724+07:00.

## Kết quả thực tế

- Ba lỗi đã giao được vá trong đúng worker.py, browser.py và tests/test_threads_growth.py. Đọc lại ngữ cảnh sau AI, ràng buộc nội dung ổn định, dùng chung bộ lọc JSON trước gửi. Giữ ngưỡng60giây và các cổng chính sách/danh tính/bài cha/hạn mức/fence/bằng chứng.
- Root integration đã phát hiện một lệch mã lỗi ở reader; sửa bảo toàn contract cũ. Sau sửa:154passed/536deselected/0socket. Bộ rộng:841passed/1knownhistoricalrolefixturedeselected/0socket. Bộ Growth trước đó408passed/1knownrolefixturefailure. Ruff và scoped diff-check exit0.
- Tạo đúng một nháp mới từ bài vừa đọc; AI xong được đọc lại rồi approved bằng canonical flow. Nội dung: “Thứ hai chưa tới mà đã phá được nửa ngày chủ nhật 😭”. Không duyệt hay sửa backlog cũ.
- Chạy đúng một reply invocation, một canonical claim lúc19:41:57VN30/11/2026. Đây là timestamp giữ chỗ/fence, KHÔNG phải bằng chứng đã bấm gửi. Inline trảFalse, fallbackclick0, submit_attemptedFalse. Driver báo “Reply submit unavailable before click” lúc19:43:04VN. Canonical statefailed_before_submit; posted_at/proof_urlnull. **0lần bấm gửi,0reply đã đăng trong lần kiểm chứng này. Không retry.**

## Blocker mới có bằng chứng

`GrowthBrowser.live_handle()` gọi `_discover_own_handle()`. Hàm adapter ưu tiên bấm liên kết Profile để xác nhận danh tính. Publisher gọi live_handle trong check ngay trước claim, lúc composer đã mở. Source này vi phạm contract không điều hướng trong pre-submit check.

Probe thật chỉ đọc19:46:42–19:47:15VN: đọc bàihttps://www.threads.com/@eunaeee___/post/DgU-47BE4HB với contextcomplete; gọi live_handle trảus28qt nhưng URL đổi thànhhttps://www.threads.com/@us28qt. Không composer/model/claim/submit; row giữ nguyên và browser đóng. Điều này xác nhận navigation side effect; lần gửi trước không ghi URL theo từng bước nên không bịa telemetry lịch sử chưa có.

Phần sửa bổ sung cần giao rõ: xác minh tài khoản bằng dữ liệu live đáng tin trên chính trang, không điều hướng hoặc lấy cached handle làm proof; không lấy handle của tác giả bài làm tài khoản đăng nhập. Nếu chưa chứng minh được thì hold trước claim. Thêm regression composer/URL ổn định và identity mismatch/unknown. Scope đề xuất browser.py + tests/test_threads_growth.py; public_actions.py/adapter.py và giới hạn giữ nguyên nếu đủ, nếu cần mở file khác thì phải xin scope riêng. **Chưa sửa lỗi mới này hoặc gửi lần nữa** theo quy tắc dừng khi phát sinh ngoài PLAN. Không reset/reapprove failed action.

## Trạng thái cuối

- Threads_Growth stopped/PID0; browser đóng;0canonical+legacy unsettled. Do worker đang dừng, lịch đăng/tương tác tự động cũng chưa tiếp tục.
- 15/15finalprotected-statechecksPASS: hiệu lực cấu hình/role/limits/sourcepins/row2622/nineotherprocesses giữ nguyên; toàn bộ legacy DBrows và action/conversation ngoài bản mới giữ hash.
- Không commit/push/archive, không self-signoff, không sửa luồng khách/tiền/providerconfig. Hai original đã có trước giữ nguyên; không suy ra kết quả khách hàng.
- FullPLAN-201/TASK-086 vẫnInProgress. Mục tiêu anh giao gửi một reply thật **chưa đạt**.

## Proof

`resume-verification-0.txt`, `resume-wide-tests.txt`, `root-review-and-protected-functions.json`, `fresh-preparation.json`, `one-reply-manifest.json`, `one-run-execute.txt`, `one-send/one-reply-result.json`, `one-send/driver-observation.json`, `live-identity-navigation.json`, `runtime-final.json`. Original helper proof ởbrowser/ vàworker/. Root reviewed helper source independently; external child review unavailable due omitted task payloads, không nhận externalreview/Anti/Claude sign-off.

**Execution Done. Cần Claude Code verify + handoff.** Chỉ milestone vá3điểm/kiểm chứng1invocation/chẩn đoán; chưa hoàn tất mục tiêu1replythật, không markDone.

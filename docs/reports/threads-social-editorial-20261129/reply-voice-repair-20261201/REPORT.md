# Bản vá giảm reply lặp và giọng văn máy móc — PLAN-201

Cập nhật 2026-12-01T12:41:27.396514+07:00 (giờ Việt Nam). Đã hoàn tất phần kiểm tra/báo cáo bị ngắt ở chat trước; không sửa thêm source hoặc khởi động lại tiến trình trong lượt tiếp tục này.

## Thay đổi đã triển khai

Đúng ba file source/test của bản sửa: `app/features/threads/growth/conversation.py`, `app/features/threads/growth/worker.py`, `tests/test_threads_growth.py`. Thêm lịch sử reply gần nhất của account, kiểm tra câu giống nhau/cùng khuôn, hướng viết bám một chi tiết cụ thể và một lượt đánh giá giọng viết. Kiểm tra lại lịch sử ngay trước gửi. Receipt mới gắn với câu viết/ngữ cảnh/Foundation/lịch sử; thay đổi dữ liệu thì giữ lại để đánh giá mới.

31 approved +80 draft thế hệ cũ còn nguyên; không được chọn gửi ở thế hệ mới. Bộ chọn lọc thế hệ trước LIMIT20. Giữ context fingerprint của acquisition, giới hạn chung20reply/24h+3/1h, bài gốc3/ngày theo slot11:45/17:30/20:15, mọi kiểm tra danh tính/ngữ cảnh/quyền/claim/proof/unknown.

## Proof phần mềm

Source release hiện tại khớp40/40 SHA256 trong `software-final-verification.json`; 37 đường dẫn ngoài ba file sửa được bảo vệ. Bằng chứng kiểm thử là output thực tế đã lưu từ chat trước và được đối chiếu lại với source hiện tại, không phải chạy model/test mới trong lượt tiếp tục.

- `pytest-regression-final.txt`:33 passed,434 deselected; SOCKET_CONNECT_ATTEMPTS=0; VERIFY_EXIT=0.
- `pytest-current-cap-regression.txt`:6 passed,467 deselected; SOCKET_CONNECT_ATTEMPTS=0; VERIFY_EXIT=0.
- `pytest-wide-final.txt`:1,235 passed,3 deselected in54.42s; SOCKET_CONNECT_ATTEMPTS=0; VERIFY_EXIT=0. File giữ nguyên full command và actual output.
- Ruff:All checks passed; py_compile và scoped git diff --check exit0, actual commands/output trong `software-final-verification.json`.

Ngoại lệ phải giữ rõ: lần wide đầu có1,218 pass/3 fail. Ba tham số `[0-0]`, `[1-1]`, `[3-1]` của `tests/test_threads_social_storage.py::test_worker_opener_preflight_uses_shared_budget_and_preserves_disabled_lane` dùng fixture SimpleNamespace cũ, thiếu helper/receipt thế hệ mới nên không còn tương thích sau bản vá. Chưa sửa file thứ tư; không gọi đây là lỗi baseline đã có sẵn và không báo full suite xanh hoàn toàn. Sáu ca dùng worker hiện hành kiểm tra riêng lane-off0, bỏ subcap dương1/3, cap chung và unknown hold.

## Mẫu so sánh từ nội dung đã lưu

`cached-shadow.json`:6 ngữ cảnh,21/24 lượt gọi được phép,4 mẫu qua đánh giá và2 mẫu giữ lại; không đăng hoặc thêm action production từ phép thử này.

- Học tiếng Anh: đoạn tư vấn cũ86 từ được thay bằng “Học phí tầm bao nhiêu một tháng thì thấy vừa sức?”
- Chuyện chăm con: “Nghỉ mà vẫn phải nghe ngóng xem con có cần gì không thì vẫn là đang trực thôi.”
- Học marketing: “Đang muốn chuyển hẳn sang làm marketing hay học thêm để hỗ trợ công việc hiện tại?”

Đây là kiểm tra mẫu có giới hạn; chưa có điểm chấm của chủ bot hoặc proof chất lượng reply mới ngoài công khai.

## Runtime thật sau nạp

`pm2 restart Threads_Growth` exit0 lúc2026-12-01T12:31:05.781802+07:00. Snapshot đầu lúc2026-12-01T12:31:35.813242+07:00 có7/7checksPASS. Không restart thêm khi tiếp tục.

Snapshot cuối `2026-12-01T12:39:22.114430+07:00`:15/15checksPASS; cùng PID842338/restart8/online, sessionACTIVE. Heartbeat age453.33s nằm trong threshold2700s của phaseworking; `last_cycle=null`, chưa chứng minh hoàn tất vòng đầu hay ổn định dài hạn.

- all40_release_hashes_match: PASS
- effective_config_roles_limits_unchanged: PASS
- unknown_exactly_preserved: PASS
- session_active: PASS
- pilot_active: PASS
- existing_unknown_hold_active: PASS
- no_legacy_opener_selected: PASS
- same_growth_process_online: PASS
- other_processes_unchanged: PASS
- heartbeat_matches_process: PASS
- heartbeat_within_reported_threshold: PASS
- heartbeat_error_null: PASS
- row2622_preserved: PASS
- public_action_ledger_preserved: PASS
- stderr_no_new_bytes: PASS

Ledger public actions cùng growth_posts/own_posts/followups có fingerprint giữ nguyên so với lúc nạp; growth_conversations thay đổi tự nhiên khi worker đánh giá candidate. Số action đủ thế hệ mới để gửi tại snapshot:0. Lượt `opener:us28qt:DgXqruQElVS` submitted11:16:56VN vẫn unconfirmed/errorunconfirmed_observation, nguyên toàn bộ dữ liệu; account-wide hold còn hiệu lực. Không đối chiếu outcome/reset/retry/reapprove/gửi thử trong bản sửa giọng.

Log mới có `reply_style_held`, xác nhận gate giọng viết chạy thật và giữ candidate; còn có media_metadata hold. Stderr tăng0bytes, nhưng stdout có lỗi Xingchi400 và9Router503/upstream404. Một lần native Gemini fallback thành công sau24.461s; lần tiếp theo đang chạy ở snapshot. Không kết luận không có lỗi hoặc mọi lời gọi AI đều thành công; provider routing không thay đổi. Actual logdelta:`continuation-new-stdout.txt` và `continuation-new-stderr.txt`.

## Trạng thái và phần còn mở

Bản sửa phần mềm/nạp/kiểm tra ban đầu đã hoàn tất. Full PLAN-201/TASK-086 vẫn In Progress: vòng đầu/pilot outcome, chủ bot chấm giọng/corpus, Claude verify và Anti sign-off còn chờ. Pilot giữ hạn06/12/2026 lúc23:49:02VN. Lượt11:16 cần đối chiếu riêng theo scope được giao; giữ chặn publicsend cho tới khi có proof thật. Ba fixture không tương thích cần scope riêng nếu cập nhật. Không commit/archive/self-sign-off.

Independent continuation review: `continuation-independent-review.md`; review không phát hiện blocker trong scope này và không thay thế Anti/Claude.

**Execution Done. Cần Claude Code verify + handoff.** Chỉ milestone bản vá reply voice; không mark toàn bộ PLAN/TASK Done.

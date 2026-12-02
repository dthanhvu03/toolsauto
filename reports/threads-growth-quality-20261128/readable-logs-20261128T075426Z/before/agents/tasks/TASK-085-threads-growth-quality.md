# TASK-085 — Chất lượng và độ trễ Threads Growth

- Status: In Progress — pha 1 software-verified; runtime đã thấy mở lại profile giữa từ khóa và hết vòng 14:26:06 VN. Tác vụ đến hạn xen kẽ chưa trực tiếp quan sát. Pha 2 chưa bắt đầu; toàn TASK chưa Verified/Done.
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

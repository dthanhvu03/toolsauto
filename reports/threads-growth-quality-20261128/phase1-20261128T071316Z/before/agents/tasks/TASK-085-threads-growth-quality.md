# TASK-085 — Chất lượng và độ trễ Threads Growth

- Status: Planned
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

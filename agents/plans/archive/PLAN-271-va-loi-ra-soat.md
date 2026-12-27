# PLAN-271 — Vá lỗi từ đợt rà soát 26/12

**Executor:** Claude Code (chủ bot giao trực tiếp 26/12/2026: «vá hết đi») · **Trạng thái:** code xong, đã vào thư mục chính 27/12, đã nạp 27/12 11:01–11:04Z

## Phạm vi
- Mọi lỗi mục A, B, C, D trong `docs/reports/ra-soat-thuat-toan-20261226/README.md`.
- Không làm mục E (gom pattern, tách hàm dài): đổi cấu trúc lớn, cần PLAN riêng.
- Threads C1: đường gửi đã chạy được mặc định tắt trong code; chủ bot bảo bật cho @anlinh 27/12 (`comment_replies` = true trong `threads_growth_accounts.json`). Hàng tồn quá 48 giờ bị bỏ, không xả.

## Cách làm
- Vá trong worktree riêng, mỗi lỗi một test đỏ trước, xanh sau. Đưa vào thư mục chính khi cả bộ test không đỏ thêm.
- Không sửa dữ liệu thật, không thêm cột nếu tránh được, không tự restart.

## Proof
- Chạy từng nhóm file trên bản vá, 27/12, 0 lỗi: store 1310, cashback 1851, lõi 1210 (1 bỏ qua), phần còn lại (video, Threads, studio, Buffer) 2682, xe_tet 321. Ruff sạch.
- Test mới: `tests/test_store_plan271.py`, `test_cashback_plan271.py`, `test_plan271_core.py`, `test_plan271_media_threads.py`; đa số đỏ trên code cũ, phần xanh cả hai là test giữ nguyên hành vi.
- Bộ test đầy đủ trên code CŨ không chạy xong (máy quá tải), không dùng làm đối chứng.
- Build console + overlay xe_tet đạt. Web: chủ bot build + restart 11:04Z, trang chủ / mã giảm giá / ai-store trả 200.
- Khe hở còn lại: chạy thử không chặn bài đã nằm trên Buffer và nút «Đăng ngay» / «Nhân bản» Telegram; 2 bài huỷ trước 27/12 chưa có dấu nên còn có thể bị xếp lại; DM giống hệt gửi trước lượt đọc kế vẫn sót; tải video quá 30 phút vẫn bị nhận lại; lô web chết giữa một món thì món đó làm tay; hàng đợi ghi chú overlay chưa có trần.

## Nạp / rollback
- Chủ bot restart các dịch vụ. Rollback: trả lại code cũ.

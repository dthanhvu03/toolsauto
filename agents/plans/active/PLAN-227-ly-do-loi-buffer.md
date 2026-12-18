# PLAN-227 — Lưu lý do Buffer báo lỗi, tạm ngừng trang hỏng liên tiếp

- **Yêu cầu (chủ bot, 2026-12-16):** log Buffer chỉ ghi «status=error» rồi xoá bài, không biết vì sao; trang Hoa Lệ Đây hỏng 3/3 bài 15–16/12. Chủ bot đồng ý sửa; Claude thực hiện.
- **Lý do lỗi:** `post_statuses` hỏi thêm `error { message rawError }` (Post.error, tài liệu developers.buffer.com) trong cùng request, không tốn thêm suất. Ghi vào `jobs.last_error` và tin báo Telegram kèm tên trang.
- **Tạm ngừng:** 3 bài gần nhất đã biết kết quả đều hỏng lúc đăng → vòng tự xếp không xếp thêm khi trang còn bài chờ kết quả; hết bài chờ thì xếp một bài thử, ưu tiên video chưa từng hỏng. Một bài lên được là tự chạy lại. Trang khác không ảnh hưởng. Nút xếp tay không bị chặn. Bài đã hẹn trên Buffer giữ nguyên.
- **Test:** `tests/test_buffer_publish_errors.py` (6 đạt). Bộ Buffer còn 32 lỗi ở cluster / fuzz / e2e cluster, có sẵn, không thuộc phần sửa.
- **Chưa làm:** trường `error` chưa thử với API thật. Uyển Nhi / Sống Nhẹ Tuổi 40 chưa có xác nhận đã đăng từ ~27/11 (bot bỏ lượt hỏi để giữ suất).
- **LIVE 11:19Z 16/12** (Claude restart PM2 `Maintenance`, chủ bot đồng ý); log: Hoa Lệ Đây «Tạm ngừng xếp bài». Trường `error` chưa có lượt gọi thật nào. Chưa commit.

## Đợt 2 (16/12) — hỏi được kết quả của tài khoản #1
- **Lỗi:** key #1 còn 704/2000 (< mức giữ 1400) nên `PostStatuses` bị chặn; 104 bài quá giờ của `…9cde9a` (72) và `…9cde9b` (32) không có kết quả. Vòng hỏi còn lặp cả 23 bài chưa tới giờ.
- **Sửa:** `client.py`: purpose `status` (hỏi kết quả + xoá bài hỏng) giữ 10% thay vì 70%. `sync_posted.py`: chỉ hỏi bài đã tới giờ, bài trong 24 giờ trước, bài cũ đã có trả lời mà chưa rõ thì 24 giờ hỏi lại; trên 3 kết quả / vòng thì gộp một tin Telegram.
- **Proof:** 3 test mới đạt, ruff sạch; `tests/test_buffer*.py` 437 đạt, 30 hỏng đều ở `test_buffer_cluster*` (có từ trước).
- **LIVE 12:21Z 16/12** (Claude restart, chủ bot đồng ý). Vòng đầu: 15 bài đã lên, 10 hỏng; trường `error` đọc được thật: Buffer mất quyền đăng Facebook («Invalid Credentials», «session has been invalidated») ở cả Hoa Lệ Đây, Uyển Nhi, Sống Nhẹ Tuổi 40; cả 3 trang đang tự ngừng xếp thêm. **Chờ:** chủ bot kết nối lại 3 trang trên Buffer. Chưa commit.

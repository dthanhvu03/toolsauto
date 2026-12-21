# PLAN-254 — Không gửi video dưới chuẩn TikTok sang Buffer

Executor: Claude Code (chủ bot duyệt 21/12/2026) · Trạng thái: code + test trên máy

- Bằng chứng: kênh trnvp89 (key ZVsP) 8/11–24/11 có 756 lệnh hỏng vì rộng < 360px (33 video), 24 lệnh vì < 23 hình/giây (1 video). Hết suất 30 ngày, khoá 24/11 → 19/12.
- Đã có từ 18/12 (PLAN-229): video bị từ chối 3 lần thì bỏ, trang nghỉ, trần 30 lệnh/ngày.
- Thêm: `send_guard.misfit` đo file trước khi tạo job và trước khi hỏi suất; chỉ kênh TikTok; áp cả hẹn tay; báo một lần mỗi video; không đo được thì cho qua.
- Nạp: restart pm2 `Maintenance`, `Web_Dashboard`.
- Còn lại: trnvp89 hết video, nguồn #8 #9 cạn, cần nguồn mới.

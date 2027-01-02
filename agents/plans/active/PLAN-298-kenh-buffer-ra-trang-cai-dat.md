# PLAN-298: Kênh Buffer khai ở trang cài đặt, không ghi trong code

- Ngày: 02/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «có em, làm phần Buffer trước rồi làm tiếp Threads đi em»)
- Trạng thái: ĐANG CHẠY từ 02/01/2027 (chủ bot duyệt)

Trước: mã 3 kênh gắn link món, giờ riêng của 4 kênh, ngôn ngữ của Trump Dump và 3 email tài khoản nằm trong code.
Sau: «Kênh & key Buffer» → «Cài đặt từng kênh», mỗi kênh chọn giờ, ngôn ngữ và «Không gắn / Gắn link món / Ghi mã món» (`BUFFER_CHANNEL_PREFS`).
Kênh mới mặc định không gắn. Tên trang trong báo cáo lấy từ `site_videos.json`. Nút giờ trong Telegram chỉ còn ghi giờ.
Kênh bị tắt gắn link hoặc gỡ khỏi Buffer vẫn giữ nguồn trong số liệu, vì bài cũ còn mang link.

Nạp: lưu cài đặt 5 kênh TRƯỚC (`BUFFER_CHANNEL_PREFS` đang trống), rồi mới đưa code và restart Web_Dashboard, Maintenance, Studio, cashback-bot.

Proof: 155 video, 9 kênh thật, code cũ và mới ra kết quả giống hệt (giờ, ngôn ngữ, lời bài, nguồn số liệu, việc bình luận).
Rollback: `git revert` commit này; cài đặt mới đọc được bằng code cũ nên không phải xoá.

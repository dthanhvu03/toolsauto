# PLAN-229 — Chặn bot gửi lặp lệnh Buffer từ chối

**Executor:** Claude Code (chủ bot yêu cầu trực tiếp 17/12)

- **Gốc:** lệnh bị từ chối vẫn trừ lượt; vòng quét chỉ dừng khi được nhận bài, nên một kiểu từ chối bot không nhận ra thì thử hết mọi video, lặp 5 phút / vòng. 11/12: 741 lệnh hỏng trên key YouTube (hạn mức 1000 / 30 ngày) → khoá tới 05/01. Tương tự 17/11, 27/11, 06/12 (video không đọc được), 19–24/11 (TikTok < 360px).
- **Sửa:** `app/features/buffer/send_guard.py` (mới), gọi trong `auto_schedule_ready`:
  - video bị từ chối nghỉ 24 giờ; 3 lần thì bỏ + báo Telegram (lỗi hệ thống như «could not be read», lỗi mạng thì chỉ nghỉ, không bỏ);
  - trang bị từ chối 3 lệnh liên tiếp nghỉ 1 → 2 → 4 → 6 giờ, hết giờ nghỉ chỉ thử một lệnh; báo Telegram một lần;
  - trần 30 lệnh / key / ngày VN; ngày Buffer báo đủ bài thì không gửi lại ngày đó trong 24 giờ.
  - Mốc đếm từ 17/12 (`GUARD_SINCE`), không tính lỗi cũ. Nút hẹn tay không bị chặn. Trang Key Buffer hiện dòng vàng khi trang đang nghỉ.
- **Proof:** 6 test mới; tái hiện 100 video + lỗi lạ: tắt chặn 600 lệnh / 30 phút, bật chặn ≤ 10 lệnh / 24 giờ. `tests/test_buffer*.py` 447 đạt, 30 hỏng ở `test_buffer_cluster*` có từ trước; `test_edit_post_gui_kem_gio_va_chu` hỏng từ trước (hàm giả thiếu `purpose`). Dữ liệu thật: không trang / video nào bị chặn oan.
- **LIVE 17/12** (Claude restart, chủ bot đồng ý). Chưa commit.

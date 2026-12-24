# PLAN-266 — Đưa TunoShop Sniper vào kho

**Executor:** Claude Code (chủ bot yêu cầu trực tiếp 24/12/2026) · **Trạng thái:** xong

- **Mục tiêu:** đặt app Windows TunoShop Sniper vào cây thư mục và mở lên.
- **Phạm vi:** `apps/tuno_sniper/` (`run.sh`, `README.md`, `bin/` ngoài git), một dòng trong `README.md` gốc. Không đụng `apps/store/`.
- **Kiểm tra file:** Defender không báo gì; app Tauri, địa chỉ máy chủ duy nhất tìm thấy trong file là tunoshop.site; không có chữ ký số. Chỉ soi tĩnh, không có mã nguồn.
- **Proof:** mở mới 4 giây, gọi lần hai không mở trùng, cửa sổ phản hồi và hiện giao diện. Chưa đăng nhập, chưa mua thử.
- **Rollback:** đóng app, xoá `apps/tuno_sniper/` và dòng trong `README.md`.

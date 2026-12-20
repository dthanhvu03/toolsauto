# PLAN-243 — Làm lại giao diện đăng nhập web

- Executor: Claude Code · Chủ bot giao trực tiếp 20/12/2026 · Liên quan: PLAN-235, PLAN-242
- `web/components/LoginButtons.tsx` dùng chung cho tờ «Mua có hoàn», /vi, /dang-nhap: nút Google chính thức (chữ ngắn) + nút Telegram tiếng Việt tự vẽ, cùng cỡ; Zalo gập lại; nhắc số hoàn của món; trạng thái đang đăng nhập.
- Telegram: `Telegram.Login.auth` với `WEB_TELEGRAM_BOT_ID` (số công khai, đặt ở storage/db/config/store-web.env). Cửa sổ bị chặn / đóng giữa chừng / thiếu ID → nút chính thức của Telegram. Máy chủ vẫn kiểm chữ ký như cũ, không đổi Python.
- Trong Zalo / Facebook / Threads: mời mở Safari / Chrome, tới /vi?link=<món>.
- Sửa câu riêng tư sai: web có lưu tên hiển thị (trước ghi «không lưu tên»).
- Proof: tsc sạch, build OK; bản thử với script Google / Telegram thật: 390, 320, 1280px không tràn; đóng cửa sổ và chặn cửa sổ Telegram → nút dự phòng; Google giả → link mua tại chỗ; 0 lỗi trang. Chưa đăng nhập bằng tài khoản thật.
- Trạng thái: chủ bot duyệt, nạp 20/12: thêm WEB_TELEGRAM_BOT_ID vào store-web.env → build + restart store-web.

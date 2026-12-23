# PLAN-265 — Gộp bảng điều khiển về MỘT giao diện (React), bỏ dần Classic (Jinja)

| | |
|---|---|
| Người giao | Chủ bot, trực tiếp 23/12: «gộp lại và tái cấu trúc đúng là 1 giao diện hoàn chỉnh, câu từ nghiệp vụ đúng, sắp xếp lại toàn bộ» |
| Executor | Claude Code (UX) — phần cần API JSON mới ghi rõ ở từng bước |
| Trạng thái | Bước 1 XONG trong code (chờ restart Web_Dashboard) · bước 2–5 chưa làm |

## Hiện trạng (rà 23/12)

Cùng một tool có 3 khung: React `/app` (`apps/admin`), Jinja «hang động» (`templates/layouts/app.html`), Jinja sáng
(`layouts/app_light.html`, 5 trang Cashback). Menu Classic trỏ về trang Classic nên người dùng rơi lại giao diện cũ.

## Menu thống nhất (bước 1, dùng cho cả 3 khung)

- Tổng quan
- **Nguồn & kho video**: Nguồn video · Kho video
- **Dựng video**: Dự án dựng · Phim tài liệu từ audio · Lấy video từ TikTok · Nguyên liệu dựng · Kênh & mẫu dựng
- **Đăng bài**: Lịch đăng · Kênh & key Buffer
- **Nội dung & AI**: Prompt AI · Từ khoá cấm
- **Khách & doanh thu**: Threads kéo khách · Khách các bot · Tiền hai bot · Hoàn tiền Cashbot
- **Hệ thống**: Nhật ký · Cài đặt · Panel hệ thống · Loại dữ liệu · Cơ sở dữ liệu · Tin báo Telegram

Tên giữ nguyên vì đang được nhắc ở tin Telegram / tài liệu: Panel hệ thống, Tiền hai bot, Khách các bot, Threads kéo khách.

## Bước 1 — một menu, một tên gọi (XONG)

- `apps/admin/src/app/nav.ts`, `templates/layouts/app.html`, `app_light.html`: cùng nhóm, cùng tên, mọi mục trỏ trang React.
- Tên trang khớp tên menu (Kho video, Prompt AI, Cơ sở dữ liệu, Dự án dựng, Phim tài liệu từ audio, Kênh & key Buffer…).
- Trang Cài đặt: hết chữ tiếng Anh. Nút «Classic» → «Giao diện cũ». Tên tool thống nhất «ToolsAuto».
- Chưa gỡ trang Classic nào: nút «Giao diện cũ» ở từng trang vẫn mở được để làm việc React chưa có.

## Bước 2 — bù phần chỉ thiếu giao diện (API đã sẵn)

- Nguồn video: hiện ngưỡng view / số video / lỗi lần quét; thêm nguồn không gắn kênh; CẢNH BÁO: đổi kênh ở React đang
  ghi đè danh sách nhiều kênh thành một kênh.
- Kho video: lọc theo view tối thiểu, thêm trạng thái (DRAFTED, DUPLICATE, REUP, BOOST_PENDING) và nền tảng, ô đếm theo
  trạng thái, ảnh thu nhỏ + nút tải file reup.
- Nhật ký: lọc theo job và theo nguồn sự kiện.
- Cơ sở dữ liệu: tìm dòng, số dòng, tổng số, xuất CSV, xoá dòng, bảng kết quả SQL.
- Từ khoá cấm: sửa từ khoá, nhóm, nhập / xuất CSV, danh sách cho phép, kết quả thử dễ đọc (API đều JSON sẵn).
- Cài đặt: ô chọn cho giá trị dạng danh sách, hiện mặc định + khoảng cho phép, báo lỗi từng dòng, cho sửa giá trị từ .env.
- Prompt AI: nút chèn biến, mở thẳng một prompt bằng `?key=`.

## Bước 3 — cần API JSON mới (hàm xử lý đã có)

- Kho video: caption AI (viết / viết lại, chép), lý do lỗi, cắt lại (khung hình, điểm cắt), chia phần, reup lại theo
  mẫu, tải bản gốc.
- Nguồn video: sửa ngưỡng từng nguồn, quét tất cả.
- Nhật ký: loại sự kiện (hoạt động / kỹ thuật), chi tiết sự kiện.
- Lịch đăng: chi tiết job.
- Cài đặt: đưa về mặc định. Prompt AI: chạy thử.
- Panel hệ thống: 9Router (trạng thái, cấu hình, thử), cookie Gemini, ảnh chụp bot, thông tin / dọn / vacuum DB, dung
  lượng thư mục, trạng thái worker.
- Hoàn tiền Cashbot: 5 trang chỉ đọc (tổng quan, danh sách khách, một khách, tìm mã, một link) → trang React.
- Sức khoẻ hệ thống (`/health`): đưa số liệu vào Panel hệ thống; GIỮ `GET /health` cho `ta.sh` và extension.

## Bước 4 — chủ bot quyết

- Bỏ các nút job Facebook cũ (duyệt nháp, chạy ngay, đổi style)? Worker FB đã gỡ khỏi pm2.
- Bỏ tab sự cố / báo cáo AI ở Nhật ký? Không còn nơi nào ghi sự cố mới.
- Cho huỷ / dời lịch Buffer trên web (tốn lượt gọi Buffer)? Hiện chỉ làm qua Telegram.
- Giữ nút «Quét ngay» (quét danh sách đối thủ TikTok gắn theo tài khoản, khác Nguồn video)?
- Các lệnh mạnh ở Panel (kéo Git, dừng / khởi động toàn bộ, kill Chrome, VNC) có đưa sang React không?

## Bước 5 — gỡ Classic

Từng trang đủ chức năng thì: đường cũ chuyển hướng sang trang React (trang React phải đọc `?q=`, `?job_id=`), bỏ nút
«Giao diện cũ», xoá template + test gắn với HTML cũ. Giữ: `/login`, `GET /health`, `/health/gemini/cookie-sync`,
`/app/logs/tail`, `/viral/{id}/phone|reup-preview|reup-thumb|frame/{idx}`, router `/compliance/*` (React đang gọi).
Sửa câu Telegram còn nhắc nút «Tải file» / «Sao chép» của Classic (`core/notifier/formatting.py`).

## Proof bước 1

- `npm run build` (apps/admin) sạch. Test dựng trang / menu: xem current-status.

# PLAN-284: MITA nâng chính chủ, tự tra đơn, giao hàng tặng

- Ngày: 31/12/2026 · Người làm: Claude Code (chủ bot giao trực tiếp: «vậy em hết đi em»)
- Trạng thái: đã nạp 01/01/2027 06:16Z, 12 món (#323–#334) đang bán. Chưa có lệnh mua MITA thật nào cho loại món này.

## Làm gì
1. Bot hỏi email / số điện thoại khách trước khi mua, chỉ nhận đúng một email hoặc một số, có màn soát lại. Mỗi lần nhập dùng cho một đơn. Chưa có thông tin thì không trừ tiền, không ra QR.
2. MITA trả «paid» (người bán làm tay): đơn sang `working`, bot hỏi `GET /orders?orderCode=` mỗi 3 phút, tối đa 10 đơn / lượt, xong thì báo khách. Trạng thái lạ → admin. Quá 24 giờ → báo admin một lần, vẫn hỏi tiếp. Không bao giờ tự mua lại.
3. Hàng MITA tặng thêm ghi vào món cuối với nhãn «Tặng thêm».
4. Món này không bán qua API đại lý, không ghép nguồn dự phòng.

## Món mở được (12)
Gemini Pro 1 / 3 / 12 tháng, Canva Pro 1 năm, Office 365 Premium 1 năm, Adobe 1 tháng, iCloud 2TB 3 / 6 / 12 tháng, FPT Play chính chủ 3 / 6 tháng, YouTube Premium 30 ngày. Giá = vốn + 10% theo mức đang đặt.
Không mở: Copilot + Office, VieON (đòi mật khẩu), FPT Play TV 1 tháng (mã trên TV đổi liên tục).

## File
`apps/store/customer_input.py` (mới), `mita.py`, `fulfill.py`, `db.py` (cột `products.needs`, `orders.customer_input`), `bot.py`, `messages.py`, `api_server.py`, `tests/test_store_customer_input.py`.

## Kiểm chứng
- 872 test shop qua (150 + 388 + 334), trong đó 20 test mới; ruff sạch.
- Chạy thử trên bản sao DB thật, chặn mạng, dùng danh sách MITA đã tải: 0 món cũ đổi giá / trạng thái, thêm 12 món ẩn, giá đúng +10%.

## Còn lại
- Đã xong: sao lưu DB, restart store-bot + store-api, đồng bộ MITA, mở 12 món. Mô tả #334 bỏ dòng nguồn xin mail + mật khẩu + 2FA (mô tả này từ nay không tự cập nhật theo nguồn).
- Ví MITA 25.000đ, chưa đủ vốn món nào: chủ bot nạp thêm, không thì đơn nằm chờ ví.
- Theo dõi đơn thật đầu tiên: MITA có nhận `customer_email` / `customer_accounts` đúng như tài liệu không.

## Quay lại
Ẩn 12 món trong bot, restart bản `2c666684`. Hai cột mới để nguyên, bản cũ bỏ qua.

# PLAN-295: Nút «Mua hộ khách» cho admin

- Ngày: 02/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «có em, làm nút Mua hộ khách đi em»)
- Trạng thái: ĐANG CHẠY từ 03:19Z 02/01/2027 (chủ bot duyệt)

## Lý do
Đơn mua từ tài khoản admin bị coi là admin tự mua, không vào doanh thu khách, lãi, kệ bán chạy. Web đưa khách sang Zalo nên admin hay mua hộ.

## Cách chạy
- Nút «🤝 Mua hộ khách» ở tin giao hàng và ở chi tiết đơn (🧾 Đơn của shop), chỉ hiện với đơn của admin; đơn cũ cũng bấm được.
- Gõ tên / Zalo → cột mới `orders.for_customer` (`migrate()` tự thêm, đơn cũ để NULL). Có giá trị: đơn tính là của khách ở stats, cashflow, bán chạy (bot + web), web quản trị.
- Bot gửi một khối chữ bấm là chép (tên món, mã đơn, bảo hành, hàng, cách dùng); dài quá 3.900 ký tự thì gửi file.
- Đổi tên, bỏ đánh dấu được. Ô «Tìm đơn» nhận thêm tên / số Zalo.
- Dòng tiền thêm «Khách trả qua anh» = giá đơn trên shop. Admin thu khách giá khác thì số này không biết.

## Proof
868 bài store + 8 bài web quản trị đạt, ruff + import-linter đạt. Thử trên bản sao DB thật: đánh dấu #140 → khách 73 → 74 đơn, lãi +3.300đ; admin 17 → 16 đơn.

## Nạp / rollback
Restart `store-bot store-api` TRƯỚC (thêm cột), rồi `pm2 restart Web_Dashboard`. Rollback: trả code cũ, restart; cột thừa không ảnh hưởng.

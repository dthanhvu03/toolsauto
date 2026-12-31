# PLAN-281 — Hạn mức SePay 50 giao dịch / tháng

| | |
|---|---|
| Trạng thái | ĐANG CHẠY từ 15:55 31/12/2026 (chủ bot duyệt restart); xác nhận tay đến 0h 01/01/2027. Chờ chủ bot tắt «Cho phép vượt gói» |
| Duyệt | Chủ bot, 31/12/2026: «sepay cho 50 giao dịch / tháng, hơn thì 700đ / giao dịch, em cho hạn mức 50 xong ngừng, để anh xác nhận tay» |
| Executor | Claude Code (chủ bot giao trực tiếp) |

## Dữ kiện
- SePay chỉ tính giao dịch **tiền vào**, kể cả khoản không khớp mã nạp (bảng giá sepay.vn).
- Bot ngừng tự cộng thì SePay **vẫn tính phí**. Muốn ngừng thật phải tắt «Cho phép vượt gói» ở my.sepay.vn → Hóa đơn → Số dư. Tắt rồi thì hết hạn mức SePay không gửi gì sang nữa, khoản bị bỏ không gửi bù.
- Tài liệu không ghi rõ hạn mức tính lại ngày nào: đang để ngày 1, đổi bằng `STORE_SEPAY_RESET_DAY`.
- Tháng 12: bot đã tự cộng 78 lượt.

## Cách làm
1. `apps/store/sepay.py`: đếm tiền vào trong kỳ (bảng mới `sepay_events`, gộp mã đã cộng trước đó).
2. Đủ `STORE_SEPAY_MONTHLY_LIMIT` (50): báo admin một lần, ngừng tự cộng. SePay còn gửi sang thì chỉ báo admin kèm nút ✅.
3. Lúc xác nhận tay: tin «Yêu cầu nạp» kêu chuông, khách thấy «Shop xác nhận tiền», mã nạp sống 12 giờ thay vì 5 phút để bấm ✅ là bot vẫn tự giao.
4. Đầu kỳ mới tự cộng lại, không phải làm gì.

## Rollback
Đặt `STORE_SEPAY_MONTHLY_LIMIT` số lớn, hoặc trả code cũ rồi restart. Bảng mới để nguyên, code cũ không đọc.

## Kiểm thử
`tests/test_store_sepay_quota.py` (6). Có sẵn từ trước, không do phần này: `test_store_discounts.py::test_coupon_on_reserve_goods` lúc đạt lúc hỏng (bản cũ hỏng 5/12 lần) — đơn mua hàng dự trữ có mã giảm đôi khi ra «chờ» thay vì giao ngay, cần xem riêng.

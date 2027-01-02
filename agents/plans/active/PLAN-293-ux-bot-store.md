# PLAN-293: Bot AI Store dễ mua hơn

- Ngày: 02/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «check lại ui ux tele lần nữa để nâng cao trải nghiệm khách hàng»)
- Trạng thái: ĐANG CHẠY từ 02:41Z 02/01/2027 (chủ bot duyệt)

## Số đo trước khi sửa (30 ngày tới 02/01, khách mới)
90 vào bot → 59 xem món → 31 chọn mua → 28 tạo QR → 25 trả tiền. Rơi nhiều nhất trước bước chọn mua. 22 khách có mã hết hạn / huỷ, 11 mua lại.

## Đã sửa
1. Gõ tên món là ra món (trước đây về trang chủ, kể cả khi đang ở thẻ món / màn nạp tiền). Câu hỏi dài vẫn để AI trả lời, kèm nút món được nhắc.
2. Món hết hàng: nút «🔔 Báo tôi khi có hàng», có hàng thì nhắn riêng một lần (`apps/store/waitlist.py`, state `want:*`, giữ 30 ngày). Bỏ đoạn hướng dẫn dài ở món chưa mua được.
3. Mã thanh toán hết hạn: thêm nút «🔁 Lấy mã mới» đúng món, đúng số lượng.
4. Hai món trùng tên khác giá: nút ghi thêm bảo hành. Bỏ hình trang trí trong tên.
5. Đơn hàng, QR, tin giao hàng: tên món dễ đọc, không còn mã «(NW)»; tin giao hàng có dòng bảo hành. Màn admin giữ tên gốc.
6. Chưa có đơn nào: thêm nút Mua hàng. Hỗ trợ: ví dụ mã đơn đúng dạng AIS-.

## Đo sau khi nạp
So lại phễu sau 14 ngày, cùng lúc với báo cáo PLAN-292.

## Nạp / rollback
Restart `store-bot` / trả code cũ và restart.

# PLAN-289: Cộng phí SePay 700đ vào giá mỗi món AI Store

- Ngày: 02/01/2027 (giờ VN) · Người làm: Claude Code (chủ bot giao trực tiếp: «để sepay thì mình +700đ vào mỗi món cho anh đi em để anh bật webhook»)
- Trạng thái: ĐANG CHẠY từ 17:55Z 01/01/2027 (chủ bot duyệt). 130 món cộng 700đ. Chờ chủ bot bật webhook và «Cho phép vượt gói».

## Cách làm
1. State `markup_fee` (`v700` / `v0`): cộng đúng 700đ vào giá món có giá nhập từ 5.000đ, sau khi đã tính mức tăng; món giá riêng (🔒) cũng cộng. Đồng bộ nguồn không cộng chồng.
2. Nút bật / tắt: /admin → 💲 Giá bán của nguồn bất kỳ → «💳 Cộng phí SePay 700đ/món (mọi nguồn)».
3. Đang cộng phí thì bỏ hạn mức 50 giao dịch (PLAN-281): bot tự cộng mọi lượt. Tắt phí thì hạn mức áp dụng lại.
4. Gõ giá bán cho một món: số gõ là giá khách thấy, phí đã nằm trong đó.

## Không cộng
Hai món shop làm tay (#37 Claude Pro chính chủ, #58 Page Facebook), giá riêng đã hứa cho từng khách, khuyến mãi đặt theo số tiền.

## Món rẻ giữ giá cũ
Chủ bot 02/01: «mấy món này họ mua sl lớn nên giá tốt tốt tí». Món giá nhập dưới 5.000đ (mail, Muse, clone, proxy VN) không cộng.

## Đơn lẻ dưới 5 cái (ĐANG CHẠY từ 18:04Z 01/01/2027, chủ bot duyệt)
Chủ bot: «làm cộng 700đ cho đơn dưới 5 cái … đừng để là phí, cứ hiển thị giá».
- Món lãi dưới 700đ/cái, đơn dưới 5 cái trả bằng QR: tổng = số lượng × giá + 700đ một lần. Từ 5 cái, hoặc ví đủ tiền hàng: giá thường. Đang áp dụng cho 7 món: #46 #47 #48 #49 #50 #312 #320.
- Khách chỉ thấy «Mua 1 cái: 1.100đ», «Từ 5 cái, hoặc trả bằng số dư ví: 400đ/cái» và tổng đơn. Web hiện giá mua 1 cái.
- Số cộng lưu ở `topups.intent_extra`, nằm trong `orders.total`, không nằm trong `unit_price`. Không giao được món nào thì hoàn cả số này; giao thiếu thì hoàn theo giá từng món.
- Giá riêng đã hứa cho khách và API đại lý không đổi. Tắt phí SePay thì phần này tự tắt.
- Kiểm: 802 bài store, ruff, import-linter đạt; chạy trên bản sao DB ra đúng 7 món.

## Nạp
Restart `store-bot store-api` → bật nút → chủ bot bật webhook và «Cho phép vượt gói» trên my.sepay.vn → xem khoản đầu có tự cộng.

## Rollback
Bấm «Bỏ phí SePay», hoặc trả code cũ và restart.

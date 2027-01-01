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
Chủ bot 02/01: «mấy món này họ mua sl lớn nên giá tốt tốt tí». Món giá nhập dưới 5.000đ (mail, Muse, clone, proxy VN) không cộng. Khách mua lẻ 1–3 mail thì lãi nhỏ hơn phí 700đ của lần chuyển đó.

## Nạp
Restart `store-bot store-api` → bật nút → chủ bot bật webhook và «Cho phép vượt gói» trên my.sepay.vn → xem khoản đầu có tự cộng.

## Rollback
Bấm «Bỏ phí SePay», hoặc trả code cũ và restart.

# PLAN-302: Gắn mã giới thiệu Wibi vào món bán ở AI Store

- Ngày: 02/01/2027 · Người làm: Claude Code (chủ bot giao)
- Trạng thái: ĐANG CHẠY từ 02/01/2027 (chủ bot duyệt)

8 món «Muse AI … video» (nguồn MITA) dặn khách dùng code tại wibi.pro. Link trong mô tả được đổi thành link giới thiệu của shop
ngay khi đồng bộ nguồn, nên có ở thẻ món, nút hướng dẫn sau khi mua và trên web. Tên miền viết trơn bỏ đuôi để Telegram không tự biến thành link không mã.
Khai ở `STORE_REFERRAL_LINKS` (`.env`), thêm trang khác thì cách nhau dấu phẩy. Code: `apps/store/referral.py`.

Proof: thử trên dữ liệu thật (chỉ đọc): đúng 8 món đổi; mở link thì trang đặt cookie mã giới thiệu 30 ngày.
Rollback: bỏ trống `STORE_REFERRAL_LINKS` rồi restart store-bot; lượt đồng bộ sau trả mô tả về như cũ.

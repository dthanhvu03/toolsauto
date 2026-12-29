# PLAN-274 — AI Store: nhiều món cùng về thì gộp một tin

**Executor:** Claude Code (chủ bot giao trực tiếp 29/12/2026) · **Trạng thái:** code xong, chờ chủ bot restart store-bot

- **Lỗi:** 29/12 08:07, 63 món nguồn mita cùng có hàng lại, bot nhắn riêng từng món cho 186 khách. Mỗi khách nhận 21 tin trước khi chủ bot restart lúc 08:42; 42 tin còn lại bị bỏ.
- **Sửa:** một món thì tin như cũ; từ hai món thì kênh một bài, mỗi khách một tin (12 món đầu + «và N món nữa», nút Xem sản phẩm). Món về thêm trong lúc đang gửi thì gộp vào tin kế.
- **Giữ nguyên:** mỗi món tối đa một lần / 24 giờ, nút tắt báo của khách, công tắc của admin.
- **Rollback:** trả lại code cũ, restart store-bot.

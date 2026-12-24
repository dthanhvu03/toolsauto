# PLAN-268 — AI Store: khuyến mãi có hạn

**Executor:** Claude Code (chủ bot yêu cầu trực tiếp 24/12/2026) · **Trạng thái:** đã nạp 24/12 (08:39Z)

- **Mục tiêu:** giảm giá một món trong vài giờ, khách thấy giá cũ gạch ngang + «−20%» + giờ hết, hết giờ tự về giá thường.
- **Lưu:** state `promo:<món>` = `<mức>|<lúc hết>` (`p2000` = giảm 20%, `g1500` = còn 1.500đ). Không ghi vào `products.price` vì mỗi lượt đồng bộ ghi lại cột đó.
- **Áp giá lúc đọc (`db._with_promo`, gọi trong `_shown`, `buy`, `open_unpaid_order`, `switch_source`):** bot, QR, API đại lý, trang AI Store cùng một giá. Khi đang khuyến mãi `Product.price` là giá khuyến mãi, `regular_price` là giá thường.
- **Không lỗ:** không đặt được mức bằng / dưới giá vốn; vốn tăng giữa đợt thì giá khuyến mãi dừng ở giá vốn.
- **CTV / đại lý:** không giảm chồng, lấy giá nào thấp hơn (`ctv_price`, `reseller_price`).
- **Hết giờ lúc khách đang mua:** nút xác nhận mang theo giá đã hiện; giá vừa tăng thì hiện lại màn xác nhận, chưa trừ tiền. Mã QR đã tạo giữ giá lúc tạo.
- **Nguồn dự phòng (PLAN-258):** giá thấp có thể loại nguồn dự phòng vì không đủ lãi tối thiểu; màn xem lại cảnh báo nếu món sẽ thành hết hàng.
- **Trong bot:** món → «🔥 Khuyến mãi» → mức → thời gian → xem lại → «Chạy + báo khách» (kênh + tin riêng) hoặc «Chạy, không báo»; «⏹ Dừng khuyến mãi». Hết giờ bot báo admin (im lặng).
- **Các màn chỉnh giá (mức tăng, giá CTV, giá lệch, web admin)** dùng giá thường.
- **Chưa làm:** AI trả lời tin nhắn Threads (`dm_agent.catalog`) đọc thẳng `products.price` nên vẫn báo giá thường; chưa có khuyến mãi cả shop cùng lúc.
- **Proof:** `tests/test_store_promo.py` 11 đạt; toàn bộ test store + bots_finance 603 đạt; import-linter 4 kept; chạy thử trên bản sao DB thật (chặn mạng): món khác không đổi, dừng thì về như cũ.
- **Nạp:** `ta restart store`, rồi `ta restart web`.
- **Rollback:** dừng các khuyến mãi (hoặc quay về code cũ: state `promo:*` bị bỏ qua, giá là giá thường).

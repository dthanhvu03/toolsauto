# PLAN-269 — AI Store: mã giảm giá, giảm nhiều món một lúc, hạ giá bán lâu dài

**Executor:** Claude Code (chủ bot chọn trực tiếp 24/12/2026) · **Trạng thái:** đã nạp 24/12 (09:11Z)

## Hạ giá lâu dài
- Món nguồn ngoài → 💲 giá riêng: nút −500đ, −1.000đ, −10%, «✍️ Gõ giá bán». Đổi thành mức cộng thêm riêng của món (`v<số>`) nên đồng bộ nguồn không kéo giá về cũ.
- Sàn: trên giá vốn; món FatCat không dưới giá lẻ FatCat (mức cộng thêm không âm).

## Giảm nhiều món một lúc
- Hàng hoá → «🔥 Khuyến mãi» (`kma`): cả shop / từng nguồn / món shop tự bán → % → thời gian → xem lại → chạy. Ghi cùng state `promo:<món>` của PLAN-268.
- Món hết lãi hoặc mất nguồn dự phòng ở mức đó thì giữ giá thường. Món đang có đợt khác thì đổi sang đợt mới. Khách nhận một tin chung.
- Món thêm vào shop sau khi bấm chạy không nằm trong đợt.

## Mã giảm giá
- Hàng hoá → «🎟 Mã giảm giá» (`cpn`), gõ `TET10 10% 50 7` (mã, mức, lượt, ngày). Mức theo % hoặc số tiền cho cả đơn. State `coupon:<MÃ>`; tên mã không dùng lại được.
- Khách: màn xác nhận mua có «🎟 Nhập mã giảm giá» (chỉ khi có mã còn dùng được). Mỗi khách một lần mỗi mã.
- Đếm lượt từ dữ liệu thật: đơn có `orders.coupon` khác failed + mã QR đang chờ có `topups.coupon`. Đơn lỗi / QR huỷ tự trả lượt.
- Không cộng dồn với khuyến mãi, giá CTV: lấy giá thấp nhất; mã không làm rẻ hơn thì không trừ lượt. Không dưới giá vốn, không giảm quá 90%.
- QR có mã giữ giá đã báo dù mã hết hạn lúc khách chuyển khoản. QR đã huỷ rồi mới trả mà lượt không còn thì tính giá thường.
- Chỉ dùng trong bot, không dùng ở API đại lý, đơn trả sau, Stars.

## Giá hiện = giá thu
- Màn xác nhận, QR và `buy` cùng tính bằng `db._sale_unit`. Giá thật cao hơn giá đã hiện thì `buy` ném `price_changed`, chưa trừ tiền, hiện lại màn xác nhận. Trước đây CTV mua món phải lấy ở nguồn dự phòng đắt hơn có thể bị trừ cao hơn giá đã hiện.

## Proof
- `tests/test_store_discounts.py` 23 đạt; toàn bộ test store + bots_finance 626 đạt; import-linter 4 kept.
- Bản sao DB thật (chặn mạng): nâng cấp giữ nguyên orders / topups / products / ledger / users.
- Lãi mỏng: mã 10% đưa 29/54 món đang bán về đúng giá vốn; màn tạo mã có cảnh báo.

## Nạp / rollback
- `ta restart store` (tạo 3 cột) rồi `ta restart web`.
- Rollback: dừng mã + khuyến mãi trong bot; code cũ bỏ qua các cột và state mới.

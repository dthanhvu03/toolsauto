# PLAN-226 — Món riêng bán qua liên hệ (AI Store)

- **Yêu cầu (chủ bot, 2026-12-16):** «Claude chính chủ 1 tháng (KBH)» là hàng riêng, khách phải liên hệ khi mua; bấm vào sản phẩm phải có chỗ liên hệ.
- **Làm:** cột `products.contact_only`. Món bật cờ: màn sản phẩm thay nút mua bằng «💬 Nhắn shop để mua» (mở chat, soạn sẵn tên món + giá) và «🆘 Nhờ shop nhắn cho tôi» (báo admin kèm tên món). `repo.buy` từ chối, API đại lý không liệt kê. Admin bật / tắt ở màn sản phẩm; hàng FatCat không đổi được.
- **Dữ liệu:** đã bật cờ cho món #36. Kho món này có 1 dòng nội dung «5» (gõ nhầm số lượng): trước khi restart store-bot, ai mua sẽ nhận đúng chữ «5».
- **Test:** `tests/test_store_contact_product.py`.
- **LIVE** 16/12 sau restart. Chờ chủ bot bấm thử món #36 trên Telegram. Chưa commit.

## Bổ sung 16/12: trả trước, có mã đơn (thay luồng «nhắn trước khi mua» ở trên)

- **Yêu cầu (chủ bot):** phải có mã đơn để theo dõi; khách chuyển khoản trước rồi nhắn kèm mã đơn (chủ bot làm trung gian).
- **Làm:** món `contact_only` mua như món thường (ví / QR SePay, mỗi đơn 1 món). Trả xong tạo đơn trạng thái mới `orders.status = 'shop'`, không đụng kho, không vào luồng FatCat. Khách nhận mã đơn + nút mở chat đã soạn sẵn mã; xem lại ở 🧾 Đơn hàng. Admin có tin báo kèm khách + mã, danh sách `aso`, nút «Đã làm xong» (`a:od`) và «Huỷ, hoàn tiền vào ví» (`a:oq` hỏi lại → `a:or`). Doanh thu chỉ tính khi bấm xong. Không tự hoàn theo giờ.
- **Đại lý (API):** vẫn không thấy, không mua được.
- **Test:** 367 passed, 3 failed (3 lỗi có sẵn từ trước, không liên quan). **LIVE** 16/12 11:12 sau restart cả hai (webhook SePay chạy ở store-api); chờ chủ bot thử đơn thật. Chưa commit.
- **Giá 16/12 (chủ bot giao đặt):** vốn 310k / 380k / 450k → bán KBH 360k (#36, giữ giá) · BH7D 420k · BHF 490k (hạ từ 440k / 520k sau khi đối chiếu Claude Pro chính hãng $20 ≈ 525k chưa thuế); 2 món mới tạo cùng kiểu shop làm trực tiếp. Giá vốn chưa ghi trong bot: ghi vào cột vốn sẽ làm lệch đối chiếu ví FatCat (`reconcile_funds`).
- **Tự ghi giá gốc (16/12, LIVE sau restart):** cột `products.shop_cost` (310k / 380k / 450k), admin sửa bằng «🏷 Giá gốc» (`a:cg`). Bấm «Đã làm xong» ghi một khoản chi gắn mã đơn, cùng giao dịch, một lần; đơn huỷ không ghi. Không dùng `unit_cost` nên không ảnh hưởng đối chiếu ví FatCat. Test 368 passed, 3 failed có sẵn.

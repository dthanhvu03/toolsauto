# PLAN-264 — AI Store: món shop tự bán chọn «trả trước» hoặc «làm trước, trả sau»

| | |
|---|---|
| Người giao | Chủ bot, trực tiếp trong phiên 23/12 |
| Executor | Claude Code |
| Trạng thái | Code + test xong, đã push · CHỜ chủ bot restart `store-bot store-api` rồi thử một đơn |

## Yêu cầu

Món shop làm trực tiếp (`contact_only`): khách hỏi còn hàng, nhắn admin, không bắt buộc trả trước; đơn phải tự cập nhật
khi khách trả. Admin cấu hình từng món: trả trước rồi làm (như cũ) hoặc làm trước trả sau.

## Cách làm

- `products.pay_later` (mặc định 0 = trả trước). Admin đổi ở màn món: nút «🕓 Đổi sang: làm trước, trả sau».
- Món trả sau: shop bấm ✅ Còn hàng → khách có nút «🤝 Đặt làm, trả sau» → đơn `unpaid`, không trừ ví.
- Admin «✅ Đã làm xong, báo khách trả» → đơn `made`, ghi giá gốc vào khoản chi, bot nhắn khách số phải trả + nút thanh toán.
- Khách trả: đủ ví thì trừ ví; thiếu thì QR đúng số thiếu (state `duepay:<mã nạp>` → SePay / admin cộng tiền là bot tự trả đơn).
  Trả khi shop chưa làm xong → đơn thành `shop` (đã trả, chờ làm) và đi tiếp như đơn trả trước.
- Admin ở đơn `made`: «✅ Đã nhận tiền ngoài bot» (done, không đụng ví), «🔔 Nhắc khách trả», «🚫 Khách không trả, đóng đơn»
  (failed; giá gốc đã ghi giữ nguyên thành lỗ).
- Doanh thu chỉ tính khi đơn `done`: `unpaid` / `made` nằm ngoài mọi thống kê (các câu đếm đều lọc `done` / `partial`).

## File

`apps/store/db.py`, `apps/store/messages.py`, `apps/store/bot.py`, `tests/test_store_pay_later.py`.

## Proof

- `tests/test_store_pay_later.py`: 10 test qua (đổi chế độ, phải hỏi trước, không ra hai đơn, trả ví, trả QR, trả trước khi
  làm xong, thu ngoài bot, đóng nợ thành lỗ, huỷ đơn chưa làm).
- `tests/test_store_*.py tests/test_bots_*.py`: 559 qua. ruff sạch. lint-imports 4 kept.

## Chưa làm / lưu ý

- Chưa chạy trên bot thật: cột `pay_later` được thêm lúc bot khởi động lại. 4 món shop tự bán hiện vẫn là trả trước.
- Tiền thu ngoài bot vào doanh thu / lãi nhưng không vào «tiền nạp» của báo cáo dòng tiền (không đi qua ví).
- Chưa làm: nút gán một khoản «tiền vào không khớp mã» cho đơn đang chờ trả; ảnh QR gửi cho admin để dán vào khung chat.

## Bổ sung 23/12 (chủ bot yêu cầu sau khi thử đơn #80)

- Shop bấm ✅ Còn hàng → tin báo khách và màn món có nút «💬 Nhắn admin để trao đổi» (mở chat admin, soạn sẵn tên món + giá)
  kèm dòng nhắc khách liên hệ; áp dụng cho cả món trả trước lẫn trả sau. Test: `tests/test_store_ask_stock.py`
  (`test_confirmed_stock_offers_chat_with_admin`). Bộ test store 552 qua.
- Đã nạp lần đầu 10:47Z (cột `pay_later` có trong DB; đơn #80 `unpaid` ở món #37). Phần bổ sung này CHỜ restart lần nữa.
- Chủ bot đổi ý sau khi thử: món trả sau KHÔNG có nút «Đặt làm, trả sau» cho khách. Shop báo còn hàng → khách chỉ có nút
  «💬 Nhắn admin»; chốt qua chat xong admin bấm «🤝 Mở đơn trả sau cho khách» ở tin hỏi hàng (`a:ho`) → đơn `unpaid`, bot báo
  khách mã đơn. Phần «Cách làm» ở trên đọc theo ý này. Bộ test store qua lại sau khi đổi.

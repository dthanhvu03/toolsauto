# PLAN-257 — Nguồn hàng thứ ba «TP» (bot.zero4h.com) cho AI Store

- Executor: Claude Code (chủ bot giao trực tiếp 22/12/2026: «tham khảo 2 nguồn fatcat và tuno để làm cho nguồn TP»)
- Trạng thái: đang làm

## Bối cảnh
TP có API Connect cho CTV: `GET /me`, `GET /products`, `GET /products/ID/quote`, `POST /buy`, `GET /orders/CODE`,
xác thực `Authorization: Bearer`. Khác TunoShop: **có mã chống mua trùng** (`request_id` / `Idempotency-Key`), gửi lại
cùng mã và nội dung thì trả đơn cũ, không trừ ví lần hai.

## Cách làm
Gắn như nguồn thêm (khung PLAN-230 của TunoShop): ví riêng, công tắc riêng (mặc định TẮT), giá bán riêng, món mới để ẩn
cho admin chọn mở. Thêm phần của FatCat: mỗi đơn mang một `request_id` cố định `aistore-<mã đơn>`, nên nút «mua lại» của
admin với đơn chưa rõ kết quả chỉ lấy lại đơn cũ chứ không mua lần hai.

- `store_bot/tp.py`: client. `products()` đổi về dạng `sync_upstream` đọc; bỏ món `fulfillment` = `manual` / `email`
  (bot không thu email, đơn tay khách phải chờ lâu). `buy()` gửi `request_id`; trạng thái `processing` thì hỏi lại
  `GET /orders/CODE` trong ~40 giây; `completed` đủ số món mới là đã giao; `refunded` là bị từ chối.
- `store_bot/suppliers.py`, `store_bot/config.py`: khai nguồn `tp`, khoá `TP_API_KEY` (không có khoá thì không có nguồn).
- `store_bot/fulfill.py`: truyền `request_id` cho nguồn nào nhận (TunoShop bỏ qua).
- Test giả lập, không gọi mạng.

## Ngoài phạm vi
- Không gọi `POST /buy` thật. Lần mua thử đầu tiên do chủ bot tự bấm trong bot.
- Không tự bật nguồn, không tự mở món.

## Cần kiểm khi có khoá
- Tên trường thật của `/products` và `/me` (client đọc nhiều tên có thể có).
- `stock: null` (hàng lấy từ nguồn khác): tạm coi còn `UNKNOWN_STOCK` món; hết hàng thì TP trả 409, ví không đổi → hoàn khách.

## Proof
- 22/12: `tests/test_store_tp.py` 15 passed (giao hàng, cùng request_id khi admin mua lại không trừ ví lần hai, hết hàng hoàn
  khách, đọc món / ví, bỏ món email / làm tay, hỏi lại đơn processing, thiếu hàng không đoán).
- `tests/test_store_suppliers.py` 45 passed; các test_store_* khác 293 passed; ruff sạch.
- `tests/test_store_bot.py`: 3 lỗi không dính tới nguồn hàng (2 test trang web công khai, 1 test báo ví FatCat).
- Chưa chạy thật: chờ chủ bot dán `TP_API_KEY` và tự khởi động lại store-bot / store-api.

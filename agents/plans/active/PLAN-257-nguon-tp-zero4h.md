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

## Bổ sung 22/12 — tồn kho thật + mô tả món
- TP không trả mô tả (chỉ id, name, price, price_tiers, stock, fulfillment). `/quote` có `stock` thật cho món `supplier`.
- `TPClient.products()` hỏi `/products/ID/quote?qty=1` cho món supplier (tối đa `QUOTE_MAX=20`/lượt, cách 0,3s; 429 thì dừng, lỗi khác giữ `UNKNOWN_STOCK=5`). 16 món supplier, đồng bộ 180s → ~17 lần đọc / lượt, dưới mức 30/phút.
- Mô tả 32 món TP viết tay, bảo hành theo mã trong tên của TP (FW = full, NW = không, W12H / W1D / W3D / W25D; không mã → «nguồn không ghi»). Không nhắc tên nguồn. Bản cũ: `storage/db/config/backup-tp-desc-20261222.json`. Đồng bộ không ghi đè mô tả nguồn thêm.
- Proof: `tests/test_store_tp.py` 16 passed (+ test báo giá lỗi / 429); fill + suppliers + price_check 90 passed; `test_store_bot.py` chỉ còn 3 lỗi cũ.

## Bổ sung 22/12 (chiều) — TP trả mô tả
- TP thêm `description`, `require_email`, `category_*`, `icon`. 30/32 món có mô tả.
- `tp.shop_description`: bỏ dòng mời nhắn riêng TP (ib / inbox / liên hệ / zalo / tele / @handle / t.me; email không tính); không nhắc bảo hành thì thêm dòng theo mã trong tên (FW / NW / W12H / W1D / W25D). Rỗng → giữ mô tả cũ.
- `require_email = true` → bỏ qua món (bot không thu email).
- `sync_upstream(refresh_description=True)` cho TP: cập nhật mô tả mỗi lượt, trừ món admin đã sửa ✏️ (state `desc_own:<id>`, ghi trong `update_product`).
- Đã áp ngay 30 món (#74 ChatGPT Plus giờ ghi «BẢO HÀNH 25 NGÀY»); 2 món TP để trống giữ bản cũ. Bản trước: `storage/db/config/backup-tp-desc-before-source-20261222.json`.
- Proof: test_store_tp 20 passed (+4); fill/suppliers/price_check 74 passed; test_store_bot chỉ còn lỗi cũ test_low_fatcat_wallet…

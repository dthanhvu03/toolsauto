# Data Foundation

Ngày ghi: 2026-11-28. File này xuất lại yêu cầu và nguồn đã đối chiếu, để đọc một chỗ.

Data Foundation là lớp dữ liệu cho hướng chia sẻ link Shopee trên Threads: sản phẩm, link affiliate, voucher mạng xã hội, và bằng chứng từng món còn đúng. Đây chưa phải module trong code. Chưa có schema, chưa có API tạo link cho Threads, và mức giảm 22% chưa được xác minh là đang áp dụng.

Nguồn chi tiết: `reports/threads-growth-quality-20261128/datafoundation-voucher-20261128T190004-VN/REPORT.md`.

## Việc cần làm

Nhánh Threads cần đủ bốn thứ trước khi nhắc một ưu đãi trong bài hoặc reply:

1. Sản phẩm là sản phẩm nào, giá và thông tin lấy lúc nào.
2. Link affiliate thường, và link Meta (có chữ ký voucher MXH) nếu ký được.
3. Điều kiện voucher: loại, mức giảm, trần, đơn tối thiểu, phạm vi, hạn, còn lượt hay không.
4. Bằng chứng: nguồn nào, lúc nào thấy, lúc nào kiểm lại. Thiếu thì để trống, không điền 22% cho đủ.

Kênh tracking trong URL (`fb` / `ig`) và kênh đăng bài (Threads) là hai việc khác nhau. Có `channel_type=fb` không có nghĩa link đó hợp lệ khi đăng trên Threads.

## Những gì code đang có

| Việc | Chỗ trong code | Giới hạn |
|---|---|---|
| Nhận ra URL đã ký Meta | `cashback_bot/affipad.py` — marker `fb_content_id`, `encrypted_payload`, `sm_sig_id` | Marker chỉ là hình dạng URL. Không chứng minh chữ ký còn hiệu lực hay voucher áp được. |
| Đọc kênh fb/ig | `meta_channel()` | Chỉ đọc `channel_type`. Không có giá trị thì trả về trống. |
| Ký tracking-only | `AffiPadClient.sign_tracking_only()` | Gọi AffiPad `POST /v1/convert`, `trackingOnly: true`. Không resolve sản phẩm, không kiểm affiliate đầu vào. `subId` bị bỏ qua ở bước này. |
| Tạo link cho khách Cashbot | `cashback_bot/service.py` | Ký thất bại thì quay về affiliate thường. Không được gọi lại luồng này bằng cách giả khách để lấy link cho Threads. |
| Tin mã giảm giá | `cashback_bot/voucher.py`, bảng `voucher_posts` | Có code, tên, mức giảm, trần, đơn tối thiểu, % đã dùng, url, status, thời điểm. `status=live` là trạng thái tin nguồn, không phải điều kiện checkout của một khách hay một sản phẩm. |
| Deal cho nội dung Threads | `app/features/threads/growth/content.py` — `load_deals()` | Link trong kho deal không tự mang voucher Meta và không tự gắn attribution Threads. |

Lịch sử 17/11/2026 (PLAN-174) và mô tả Instagram 22% (PLAN-104) là dữ liệu cũ. Không dùng các bản ghi đó để kết luận hôm nay voucher 22% còn lượt hoặc còn áp dụng.

`docs/GENZ_VOICE_FOUNDATION_V1.json` và membership foundation là việc khác. Không dùng hai file đó làm Data Foundation.

## Bốn nhóm dữ liệu

Chưa được duyệt thành bảng hay DTO. Đây là danh sách cần có trước khi viết module.

### Sản phẩm

Khóa shop/item, URL chuẩn, tham chiếu catalog, thời điểm và nguồn của giá.

### Link

Hai biến thể tách nhau: affiliate thường và link Meta đã ký. Mỗi link ghi provider, lúc tạo, kênh tracking (`fb` hoặc `ig`), kênh phân phối (Threads), và campaign do hệ thống quản lý.

Không tái dùng sub-ID hoặc link cá nhân của một khách. Gắn attribution trước, ký sau. Sau khi ký thì không sửa query.

### Voucher

Loại voucher mạng xã hội, mã nếu nguồn thật sự trả mã, tỷ lệ hoặc mức giảm, giảm tối đa, đơn tối thiểu, phạm vi (sản phẩm, shop, tài khoản, thiết bị, kênh), thời hạn, và tình trạng hết lượt khi nguồn có nói.

Thiếu trường nào thì để unknown. Không hardcode 22%, trần, hay lịch nạp mã. Voucher MXH, voucher shop, giảm giá sản phẩm và cashback là bốn thứ riêng. Không cộng dồn và không suy ra giá khách phải trả.

### Bằng chứng

Mỗi kết luận có nguồn, `observed_at`, `verified_at`, và `expires_at` nếu nguồn có hạn thật. Tạo link thành công không nâng voucher thành «áp dụng được». URL có marker Meta không nâng chữ ký thành «đã xác minh».

## Khi nào được nhắc ưu đãi trong bài

Chỉ nhắc một con số khi bằng chứng còn mới và đúng sản phẩm, đúng kênh. Ký link lỗi thì ghi affiliate thường và bỏ câu hứa voucher. Voucher không rõ hoặc hết lượt thì không viết 22% và không viết giá sau mã.

Hàng rào Threads hiện có vẫn giữ: đúng một link, đúng người gửi, quota, giờ nghỉ, và lượt gửi chưa xác minh thì không gửi tiếp.

## Việc AffiPad không làm hộ

Theo tài liệu công khai `https://docs.affipad.com/api` (trackingOnly), bước ký tracking-only:

- không resolve sản phẩm
- không tạo hoặc kiểm tra affiliate của URL đầu vào
- bỏ qua `subId` / `subIds`
- vẫn tốn quota khi request thành công
- short link có thể làm rơi query lúc redirect

Vì vậy một lần ký thành công, hoặc POC ngắn ngày 17/11, chưa phải bằng chứng hành trình voucher trên Threads. Chưa có tài liệu Shopee chính thức xác nhận ưu đãi MXH 22% đang áp cho một sản phẩm hoặc một tài khoản cụ thể vào ngày ghi yêu cầu này.

Signed URL, payload và token không ghi vào file này.

## Chưa làm

- Chưa có file hay bảng tên Data Foundation.
- Chưa sinh link mới, chưa gọi AffiPad trong lượt ghi yêu cầu.
- Chưa kiểm live mức 22%.
- Chưa nối vào worker Threads.

Trước khi worker được dùng link này, cần chốt điểm đặt module, schema tối thiểu, và quy tắc độ mới. Thử offline trước: ký được nhưng voucher chưa rõ, ký fail, hết hạn hoặc hết lượt, mức giảm đổi, đúng affiliate và campaign, query không bị sửa sau ký, không trộn kênh tracking với kênh đăng.

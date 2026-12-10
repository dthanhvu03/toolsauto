# PLAN-213 — Đánh giá người mua: bấm mới hiện, mọi thẻ món Shopee

- **Executor:** Claude Code (chủ bot giao trực tiếp, 10/12/2026)
- **Yêu cầu:** «khi khách cần bấm vào xem review đánh giá sản phẩm thì mới hiển thị thôi, làm tất cả sản phẩm trên web, hiện tại có chỗ có chỗ không»
- **Trạng thái:** Code xong, chờ chủ bot `systemctl restart store-api`

## Vì sao trước đây «có chỗ có chỗ không»
Lời người mua chỉ có trên thẻ deal trang chủ, và chỉ khi luồng nền đã đọc xong món đó (tối đa 60 món, 3 ngày đọc lại).
Góc Tết, Flash Sale, outfit Tết không có đánh giá.

## Scope
1. Mọi thẻ món Shopee có ô gập `<details class="rv">` «Xem đánh giá», mặc định đóng: deal (trang chủ), góc Tết `/tet`,
   Flash Sale (thẻ Python + thẻ JS trong `flash.html`), món chính outfit `/tet/mac-gi`.
   TikTok (bổ sung cùng ngày): ô dựng sẵn từ điểm + tổng số đánh giá RioHub, link «Xem tất cả trên TikTok»; RioHub
   không có số theo sao / lời người mua. Dải ngang nhỏ (Flash/giá đang cao/TikTok trên trang chủ) giữ gọn,
   không thêm ô.
2. Ruột ô (`review_fragment`): % chấm 4–5★, số đánh giá theo sao, nhãn khen nhiều, tối đa 3 lời người mua, link affiliate
   «Xem tất cả đánh giá trên Shopee».
3. Món đã có trong đệm thì dựng sẵn bên trong ô; chưa có thì `app.js` đọc `/danh-gia/<shop>/<item>` khi khách mở.
4. `/danh-gia/<shop>/<item>`: chỉ món đang bày trên web (404 món lạ); `BuyerReviews.lookup` đọc đúng món qua ChoCode
   (không qua cầu nối 9224), cách nhau ≥ 12 giây, tối đa 100 lượt/ngày giờ VN, tôn trọng nguồn đang nghỉ; kết quả vào
   đệm `storage/db/config/site_buyer_reviews.json` (thêm 3 câu trích, đọc được đệm cũ).
5. Bỏ bong bóng lời người mua và số đánh giá khỏi dòng sao trên thẻ deal (nay nằm trong ô gập).

## Files
`store_bot/site/buyer_reviews.py`, `store_bot/site/__init__.py`, `store_bot/api_server.py`, `store_bot/site/ui/{app.js,app.css,flash.html}`,
`tests/test_store_site_buyer_reviews.py`, `tests/test_tet_outfits.py`.

## Proof
- `pytest tests/test_store_site_*.py tests/test_tet_outfits.py tests/test_cashback_tet_deals.py` → 125 passed.
- Ảnh chụp dữ liệu giả, chặn mạng: thẻ đóng / mở đúng; hai thẻ (có / chưa có đệm) hiện giống nhau.

## Sau khi restart
Mở một thẻ ở `/tet` và `/flash-sale`, bấm «Xem đánh giá»: thấy % sao + lời người mua, hoặc «Chưa tải được» nếu hết lượt ngày.

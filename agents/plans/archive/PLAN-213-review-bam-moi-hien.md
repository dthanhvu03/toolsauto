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

## Đợt 2 (cùng ngày): phương án A — bảng trượt từ dưới lên
Chủ bot thấy ô gập trong thẻ chưa ổn → em vẽ 3 phương án (https://claude.ai/artifact/4fkZtCMZwkKYcQLgUnuQ1h), chủ bot chọn A
và dặn «lọc nhiều đánh giá text để được xem nhiều hơn».
- Thẻ: dòng sao «★ 4,8 · 2k đánh giá ›» là nút (`.rv-open`), bỏ hàng «Xem đánh giá» dưới nút mua; dòng «Bán …/tháng» riêng.
  Flash (không có điểm sao) và món outfit: nút «Xem đánh giá».
- Bảng (`<dialog class="rv-sheet">`, app.js dựng một lần): đầu là ảnh / tên / giá của thẻ, giữa là ruột đánh giá, đáy là bản
  sao nút mua của chính thẻ. Esc / bấm nền / nút X để đóng. Ruột dựng sẵn (`<template class="rv-pre">`) hoặc đọc /danh-gia/.
- Nhiều lời người mua hơn: ChoCode lấy 20 đánh giá / lượt (ChoCode từ chối 400/422 thì lùi về 6), giữ tối đa 8 câu 4–5 sao
  có chữ, câu dài tới 200 ký tự, 4 nhãn khen. Đệm ghi `fmt: 2`; đệm cũ (không có fmt) đọc lại ngay ở luồng nền (~60 món,
  20–40 giây / món ≈ 30 phút, ~60 lượt ChoCode).
- Proof: 126 passed; trình duyệt chặn mạng: bảng món có đệm / món đọc qua /danh-gia/ / TikTok / chế độ tối, không lỗi JS.

## Vòng 3 — nút đánh giá nổi hơn (10/12)
- `.rv-open` thành viên thuốc xanh lá có viền + bóng nhẹ, chữ đậm xanh đậm, bỏ gạch chân; tối dùng `--leaf`.
- Có sao mà chưa có số lượt: nhãn «Đánh giá» (thay «Xem đánh giá») cho vừa thẻ hẹp.
- Proof: 4 trang × 320/360/390/620/1280px lệch nút mua 0px, cao nút 30px không đổi; «12,3k đánh giá» không cắt từ 340px trở lên (320px còn «…» với lượt ≥10k). 129 test pass. Commit 4f7b16c8.
- Live 10/12 sau restart: 4 trang × 5 cỡ lệch 0px, không cắt chữ, bảng mở 8 lời. Phát hiện «5,05,8k» dính số → thêm dấu «·» giữa điểm và số lượt (commit sau 4f7b16c8); đo lại bằng nhãn live, 320–1280px không cắt.
- Live sau restart 10:19Z: dấu «·» đã lên; chỉ còn «129k đánh giá» TikTok 320px thiếu 3px → sao 12px ở ≤359px (commit kế tiếp); đo lại bằng nhãn live 4 trang × 320–1280 không cắt.
- Live sau restart 10:22Z: 4 trang × 320/360/390/620/1280 lệch 0px, không cắt chữ (kể cả «129k» TikTok 320px), không lỗi JS, bảng mở 8 lời. Vòng 3 xong.

- 11/12: chủ bot cho archive → Done.

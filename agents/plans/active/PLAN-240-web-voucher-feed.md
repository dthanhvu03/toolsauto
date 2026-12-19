# PLAN-240: Khu «Mã mới» trên web + báo mã qua thông báo đẩy

- Executor: Claude Code (chủ bot giao trực tiếp 18/12/2026: «mình có thông báo đẩy rồi thì làm khu có mã giảm giá, như ZT báo mã»)
- Liên quan: PLAN-104 (báo mã), PLAN-106 (sale relay → kênh ZT báo mã), PLAN-237 (Web Push)

## Mục tiêu
1. Trang /ma-giam-gia có khu «Mã mới 24 giờ»: đúng các bài kênh ZT báo mã đã đăng (chữ + nút «Lưu mã» đã gắn affiliate).
2. Khách bấm «Báo tôi khi có mã mới» (không cần đăng nhập) → máy nhận thông báo đẩy khi kênh có bài mới.

## Nguồn dữ liệu (chỉ đọc, không gọi Shopee/nguồn ngoài)
- Bài relay đã lưu trong `admin_notifications` (`source_ref = 'relay:<post_id>'`, HTML đã lọc chỉ còn link Shopee
  qua `sale_relay.post_html`). Lấy một dòng mỗi bài, 24 giờ gần nhất, tối đa 20 bài.
- Không dùng `voucher_posts` (mã bóc tự động từ bài có nhiều chữ rác: USER, TRANG, FULL…).

## Thay đổi
- `cashback_bot/web_vouchers.py` (mới): `feed()` đọc + chuyển HTML thành đoạn chữ/link (chỉ link Shopee),
  bảng additive `web_push_topics` (endpoint, khoá; không gắn người dùng), `VoucherPusher` gửi đẩy.
- `cashback_bot/web_channel.py`: `GET /vouchers`, `POST /push/topic` (on/off/status), luồng nền gửi.
- Web: `components/VoucherFeed.tsx`, `components/VoucherAlertToggle.tsx`, `LiveRefresh.tsx`, route `/api/bao-ma`, trang /ma-giam-gia.

## Quy tắc gửi (chủ bot 18/12: «ZT báo mã phải realtime, mã phải kịp thời, dùng tất cả các loại»)
- Bài mới là đẩy ngay (luồng 15 giây), mỗi bài một thông báo, mọi giờ (không giờ yên lặng: mã 0h quan trọng).
- Trần an toàn 40 tin/ngày (phòng kênh nguồn spam); một lượt tối đa 3 bài mới nhất; bài quá 30 phút không đẩy.
- Máy chủ đẩy lạ bị chặn (`endpoint_ok`); 404/410 → tắt đăng ký. Giới hạn bật/tắt theo IP.
- Trang /ma-giam-gia động (không ISR), kênh web đệm 10 giây, trang đang mở tự làm mới 15 giây.

## Cờ / rollback
- `WEB_VOUCHER_FEED_ENABLED` (khu mã), `WEB_VOUCHER_PUSH_ENABLED` (gửi đẩy). Tắt cờ + restart cashback-web là gỡ.
- Bảng mới additive, không sửa bảng cũ. Backup data/cashback.sqlite trước restart.

## Verify
- pytest tests/test_cashback_web_vouchers.py; bản sao web :3100 với stub; Playwright 390px.

## Proof
- pytest web: 38 passed (test_cashback_web_vouchers + push + channel + search). Bộ cashback đầy đủ: 55 failed như HEAD.
- Dữ liệu thật (chỉ đọc): 13 bài 24 giờ, mỗi bài có nút Lưu mã Shopee.
- Bản sao :3100 + stub chặn mạng: 390px không tràn, không lỗi trang; 6 bài + «Xem thêm 7 bài cũ hơn»;
  /api/bao-ma status→on→status đúng, thiếu Origin 403; bài mới hiện trên trang đang mở sau 14 giây.

## Vòng 2 (18/12 tối, chủ bot: «UI không thẩm được», «lấy ảnh», «như này nè» – mẫu app Voucher hôm nay)
- Khu đổi thành «Voucher hôm nay»: vé ngang (cuống trái ảnh/biểu tượng + loại, răng cưa, «Giảm 35%», «Tối đa… đơn từ…»,
  thời gian đăng, nút Lưu mã), thanh lọc theo loại, bài gom nhiều mã tách từng vé (`toTickets` trong web/lib/vouchers.ts).
  Không có thanh % đã dùng / hạn dùng vì nguồn không có số liệu (không bịa).
- Ảnh: `cashback_bot/voucher_photos.py` (WebP ≤720px, `storage/media/voucher_img/<post_id>.webp`, xoá sau 48 giờ);
  `sale_relay.send_to_channel(on_photo=…)` giữ ảnh bài mã (cần restart cashback-bot); `GET /voucher-photo/{id}`;
  Next `/api/anh-ma/[id]` (cần WAF cho phép GET). Lấy bù ảnh 24 giờ: scratchpad backfill_voucher_photos.py (đọc t.me/s).
- pytest: 170 passed (web vouchers + sale_relay + adversarial m1 + web channel/push/search).

## Vòng 3 (18/12, chủ bot duyệt «đọc ngầm»): «Dán link tìm voucher cho món» (kiểu NOTI)
- /ma-giam-gia: khung «Tìm voucher to, giảm sâu cho món cần mua» (ô dán link → /kiem-tra?link=…#voucher) +
  «Sản phẩm đã tìm» lưu localStorage trên máy khách (web/lib/history.ts), xoá từng món / xoá tất cả, «Tìm voucher mới».
- /kiem-tra (món Shopee): khu «Voucher dùng được cho món này» (components/VoucherMatch.tsx): mã shop (store-api
  `GET /api/site/shop-vouchers`, chỉ đọc đệm, `ShopVouchers.ask()` chen shop lên đầu hàng đọc nền, không gọi cầu nối ngay)
  + mã toàn sàn / ngành hàng từ kênh ZT; ước tính «Giá sau mã ≈» = giá − mã shop tốt nhất − mã sàn tốt nhất.
  Mã chỉ có % không rõ mức tối đa thì không ước tính tiền; bỏ mã một shop / cận date / kênh video / deal.
- pytest store: tests/test_store_site_shop_vouchers.py 6 passed; store_site + store_bot 277 passed, 3 failed như HEAD.
- Bản sao :3100 + store-api giả :8191 (đọc tệp đệm mã shop thật, không mạng): KRIK1000K «Mua thêm 21K để dùng mã»,
  Giá sau mã ≈ 359.250đ; lịch sử ghi sau khi tìm; 390px không tràn, không lỗi trang.

## Vòng 4 (19/12, chủ bot: «sao không có popup thông báo như app»)
- Popup mời bật kiểu app (components/VoucherPrompt.tsx): ở /ma-giam-gia, 4 giây sau khi vào, bảng trượt lên từ đáy
  (trên tab đáy) «Nhận mã giảm giá ngay khi có?» · Bật thông báo / Để sau. Chỉ hiện khi máy chưa bật và chưa chặn;
  «Để sau» / đóng → 3 ngày không hỏi lại (localStorage md_bao_ma_hoi); quyền trình duyệt chỉ xin khi khách bấm Bật.
  iPhone chưa thêm vào màn hình chính: hướng dẫn Chia sẻ → Thêm vào MH chính.
- Thông báo nổi trong trang (VoucherList `useNewTicket`): trang đang mở mà LiveRefresh tải về mã mới → thẻ «Mã mới vừa về»
  trượt xuống ở đầu màn hình (vd «Toàn sàn · Giảm đến 50%»), bấm để cuộn tới danh sách, tự ẩn sau 8 giây.
- Logic bật/tắt tách ra web/lib/voucherPush.ts (dùng chung nút trong trang + popup, phát sự kiện md:bao-ma để đồng bộ).
- Proof: tsc sạch; bản sao :3100 + stub chặn mạng: popup hiện sau ~3s (390px + 1280px), Để sau → tải lại không hỏi;
  iPhone ra hướng dẫn; bài mã mới → thông báo nổi sau 8s, tự ẩn. Không đổi backend.
- Ghi nhận: tới 19/12 11h (giờ VN) mới 1 máy bật báo mã, 1 lượt đẩy (18/12 22h29); từ đó kênh nguồn chưa có bài mã mới.

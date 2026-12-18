# PLAN-238 — Lấy mã ngay ở trang món · ô tìm kiếm · ví kiểu ví điện tử

- Executor: Claude Code (chủ bot giao trực tiếp 18/12)
- Status: DONE 18/12 (WAF đã mở /tim-kiem, kiểm trên tên miền thật)
- Liên quan: PLAN-214 (mã giảm FB/IG), PLAN-235 (ví web), PLAN-236 (web như app)

## Yêu cầu (chủ bot 18/12)
«lúc bấm vào sản phẩm có nút lấy mã, tự dán link qua mã để lấy mã giảm giá; ô tìm kiếm nữa; phần ví sao giống chat
trên tele, không có hướng nào khác à». Chủ bot chọn: ví **kiểu ví điện tử**; tìm kiếm **cả trên Shopee**.

## Scope
1. Trang món (/deal/…): khung «Lấy mã giảm» dùng sẵn link món (không phải dán), cùng API /ma-giam, ghi rõ không hoàn tiền.
2. Tìm kiếm: ô tìm ở trang đầu + nút tìm trên thanh trên → /tim-kiem?q=. Gõ chữ: AddLiveTag Market Search + giá hôm nay
   (hàm `outfits.from_market` bot đang dùng, không gọi thẳng Shopee); dán link → /kiem-tra. Kết quả bấm → /kiem-tra
   (giá + hoàn + mua). cashback-web POST /search: cờ WEB_SEARCH_ENABLED, lượt / IP / giờ, lượt / ngày, ≤ 4 lượt / phút
   (lịch sử giá AddLiveTag giới hạn 600 món / phút / IP, dùng chung với lượt quét deal), nhớ kết quả 6 giờ.
3. Ví: thẻ số dư + hàng nút (Rút tiền · Đơn hàng · Hỗ trợ · Điều khoản) mở tờ trượt từ dưới; khung «Tạo link mua có
   hoàn» là ô dán + thẻ kết quả; danh sách đơn gần đây, thông báo. Bỏ bong bóng chat. Lõi vẫn là bot (không đổi luồng tiền).

## Rollback
Web: revert commit + build store-web. Tìm kiếm: WEB_SEARCH_ENABLED=0 + restart cashback-web.

## Đã làm (18/12, chưa nạp)
- Trang món: `VoucherBox item=…` (link https://shopee.vn/product/<shop>/<item>, không ô dán), đặt dưới khung giá.
- Tìm kiếm: cashback-web POST /search (`outfits.from_market`, bỏ món < 30 bán / < 4,5★ / hết hàng); Next /tim-kiem
  (món deal web khớp chữ trước, rồi «Trên Shopee»; dán link → /kiem-tra); nút kính lúp trên thanh trên; ô tìm ở trang đầu.
- Ví: `components/WalletBot.tsx` (LinkMaker + WalletActions + tờ trượt), bỏ BotPanel / ActButton và CSS chat cũ.

## Proof
- tests/test_cashback_web_search.py 3 test (+ web_channel 15, web_push 5): 23 passed; ruff sạch; tsc sạch.
- Bản sao (kênh web thật DB tạm, chặn mạng, nguồn tìm giả; Next :3100; Chromium 390px + 1280px), không lỗi trang:
  trang món bấm «Facebook» → gửi /ma-giam `{"link":"https://shopee.vn/product/1518614535/41586856443","kenh":"fb"}`
  (chặn ở trình duyệt, không gọi thật); tìm «nồi chiên» ra món bán chạy, bấm → /kiem-tra; dán link vào tìm → /kiem-tra;
  ví: thẻ số dư, Đơn hàng / Hỗ trợ mở tờ trượt với danh sách lựa chọn, Tạo link ra thẻ kết quả.

## Nạp (cần chủ bot duyệt)
1. Thêm WEB_SEARCH_ENABLED=1 vào .env. 2. Backup data/cashback.sqlite. 3. Restart cashback-web.
4. Build + restart store-web. 5. Thử một lượt tìm thật trên tên miền (gọi AddLiveTag 1 lần). 6. Commit + push.

## Nạp 18/12
- WEB_SEARCH_ENABLED=1, backup cashback-before-web-search-20261218T111727Z.sqlite, restart cashback-web, build + restart store-web.
- Thử thật qua 127.0.0.1:3000: «nồi chiên» → 17 món (log «tìm kiếm ra 17 món»), 1,2 giây. Trang món có khung lấy mã; trang đầu có ô tìm.
- Tên miền: /tim-kiem 403 (Cloudflare WAF) → chủ bot thêm đường dẫn /tim-kiem vào luật cho phép.
- 11:20Z sau khi mở WAF: /tim-kiem 200, «máy hút bụi» 15 món, dán link → 307 /kiem-tra.

## Sửa 18/12 (chủ bot: «gõ polo ra có 1 sản phẩm»)
- 11:50Z «polo» ra 1 món rồi bị nhớ 6 giờ. Gọi lại nguồn: Market Search 20 món, 17 có lịch sử giá → lượt trước lịch sử giá
  (chung giới hạn với lượt quét deal) chỉ trả vài món, `from_market` bỏ hết món thiếu lịch sử.
- Sửa: `web_channel.search_market` — món thiếu lịch sử giá dùng priceMin / price của Market Search; lịch sử giá lỗi vẫn trả
  kết quả; lấy 30 món nguồn, trả ≤ 20; kết quả < 5 món chỉ nhớ 10 phút. 3 test mới, 27 passed.

## TikTok trong ô tìm kiếm (chủ bot 18/12)
- `cashback_bot/accesstrade_client.py` (chỉ đọc): `GET /v2/tiktokshop_product_feeds` (BEST_SELLERS) — đọc được khi chưa
  đăng ký chiến dịch. Chỉ nhận link tiktok.com, ảnh ibyteimg / tiktokcdn; bỏ món hết hàng / bán < 30.
- /search trả thêm `tiktok`; một nguồn lỗi vẫn trả nguồn kia. Cờ `WEB_SEARCH_TIKTOK_ENABLED` + `ACCESSTRADE_API_KEY`.
- Bấm món TikTok → /kiem-tra: POST /quote-tiktok (RioHub `/products` chỉ đọc, chỉ khi TikTok mở «all»): giá thấp ×
  % hoa hồng → hoàn theo chính sách mức thấp nhất, như bot (khớp số bot báo). Chung giới hạn lượt với /quote.
- 32 test web đạt (8 mới). Bản sao: mục «Trên TikTok Shop»; kiểm tra món TikTok ra «được hoàn ≈10.500đ» (nguồn giả).
- Nạp 12:03Z: WEB_SEARCH_TIKTOK_ENABLED=1, backup cashback-before-tiktok-search-20261218T120330Z.sqlite, restart cashback-web,
  build + restart store-web. Tên miền thật: «polo» → 20 Shopee + 20 TikTok (3,8 giây lần đầu); món TikTok Everest
  81.000đ → kiểm tra «được hoàn ≈1.730đ», có ảnh ibyteimg (0,78 giây).

# PLAN-232 — Nối AccessTrade vào bot hoàn tiền và web

- Executor: Claude Code (chủ bot yêu cầu trực tiếp 18/12/2026)
- Căn cứ: tài liệu https://developers.accesstrade.vn/ (đã đọc 18/12: Authentication, Tạo tracking link, Lấy danh sách đơn hàng v2, Lấy danh sách giao dịch, Campaigns, TikTok Shop v1/v2).
- Trạng thái: CHỜ CHỦ BOT DUYỆT + cấp access key. Chưa gọi AccessTrade lần nào.

## Điều tài liệu chưa trả lời (phải thử thật, mỗi lần gọi chủ bot duyệt)
1. Đơn TikTok qua AccessTrade có nằm trong `GET /v1/transactions` không, `merchant` là gì.
2. Mã khách gắn vào link có quay về trong đơn không. Báo cáo chỉ có `utm_*` (không có `sub1..4`) → gắn mã khách vào `utm_content`.
3. Tài khoản đã được duyệt những chiến dịch nào (`GET /v1/campaigns?approval=successful`): TikTok Shop, Shopee, Lazada?

## Các bước
**B0 — thử (chủ bot làm cùng, không code):** key vào `.env` `ACCESSTRADE_API_KEY` (không in ra log). 1 lần đọc campaigns. 1 link TikTok thử (`utm_content` = mã link bot). Chủ bot mua 1 đơn nhỏ. Sau 1–2 ngày đọc `/v1/transactions` theo `update_time`, xem đơn + `utm_content`. Không đạt → dừng ở đây.

**B1 — client** `cashback_bot/accesstrade_client.py`: `create_tiktok_link` (v2, `minify` khi chỉ cần link), `search_tiktok_products` (v2), `transactions(update_time_start/end)`, `campaigns`. Header `Authorization: Token …`. Tự giới hạn 10 lệnh/phút, lùi 2→4→8 giây khi 429/5xx/`success:false`. Cờ `ACCESSTRADE_ENABLED` mặc định tắt.

**B2 — tạo link trong bot:** khách dán link TikTok → (theo quyết định Q2) tạo link AccessTrade, gắn `utm_content` = sub_id của link bot; thẻ báo khách dùng `product_commission.rate` nhân chính sách hoàn hiện hành. Lỗi / «not part of the campaign» → lùi về luồng RioHub hiện tại. Không đổi giá, không đổi tỉ lệ hoàn.

**B3 — đồng bộ đơn:** vòng nền 60 phút, đọc `/v1/transactions` theo `update_time` (cửa sổ ≤ 31 ngày), ghi vào `shopee_conversions` với `platform='tiktok'`, `last_seen_source='accesstrade'`, `conversion_id='at:<id>'`. Trạng thái: 0 → chờ, 1 → duyệt, 2 → huỷ (giữ `reason_rejected`). Ghép khách qua `utm_content` → link → user. Chỉ thêm cột / bảng (additive), backup trước khi bật.

**B4 — tiền:** AccessTrade không có API thanh toán. Kỳ thanh toán làm như TikTok/RioHub hiện tại: chủ bot nhập số thực nhận, bấm xác nhận → mới vào ví khách. Không tự chuyển tiền.

**B5 — web:** trang /tiktok lấy món từ `GET /v2/tiktokshop_product_feeds` (bán chạy / hoa hồng cao), lưu đệm 2 giờ, nút mua = link AccessTrade gắn mã web. Ô dán link TikTok trên web dùng cùng luồng B2.

## An toàn / rollback
Cờ tắt = về y nguyên luồng RioHub. Dữ liệu chỉ thêm. Không lưu thông tin cá nhân ngoài mã link. Log có cấu trúc, không ghi token.

## Quyết định chủ bot (18/12)
- Q1: TikTok **và cả Shopee** (thêm một nguồn bên cạnh cách lấy đơn hiện tại), nếu tài khoản được duyệt chiến dịch.
- Q2: TikTok: AccessTrade là **dự phòng** khi RioHub lỗi / món không thuộc chương trình. Shopee: dự phòng tương tự (rút gọn link khi cầu nối lỗi, đối chiếu đơn); nguồn đơn chính vẫn là cookie hiện tại.

## B0 — kết quả gọi thử 18/12 (chủ bot duyệt)
- `GET /v1/campaigns?approval=successful`: chỉ 1 chiến dịch đã đăng ký: «ACCESSTRADE Referral» (id 6136638414227853852). `limit` tối đa 50 (quá 50 trả `{"message": "Max limited is 50"}`, body là chuỗi JSON lồng).
- Danh sách mọi chiến dịch: trường `approval` ở đây KHÔNG phải trạng thái đăng ký của tài khoản (Shopee Smartlink hiện «successful» nhưng tạo link báo chưa đăng ký).
- `POST /v1/product_link/create` Shopee Smartlink (campaign 4751584435713464237): `success:false`, `status_code "07"`, «You have not registered for campaign…». Không tạo link nào.
- Chiến dịch liên quan: «Shopee Việt Nam Smartlink» (id 4751584435713464237, cookie 7 ngày, đơn lên sau 24 giờ, đơn huỷ trong 24 giờ không hiện), «TIKTOK SHOP CPS» (id 6648523843406889655, cookie 14 ngày, link hết hạn sau 100 ngày, mở đăng ký cho Publisher từ 5 ATSP, trả tiền tháng T+1 ngày 18/25), Lazada Cashback (5249638763776692551).
- CHỜ: chủ bot đăng ký chiến dịch Shopee Smartlink và TikTok Shop CPS trên pub2.accesstrade.vn.

## Gọi thử đọc dữ liệu 18/12 ~12:00Z (chủ bot duyệt 4 lượt, chỉ GET, tài khoản mới duyệt «Referral»)
1. `GET /v1/datafeeds?campaign=shopee&limit=5` → 200, total **11.963** món Shopee, cập nhật 18/12 01:30; có tên, giá, ảnh,
   url shopee.vn/product/…, aff_link (go.isclix.com). Không có số bán / sao; tài liệu không có tham số tìm theo chữ.
2. `GET /v1/top_products?merchant=shopee` (11–18/12) → 200, 0 món.
3. `GET /v1/offers_informations/coupon?URL=<món Shopee>` → 200, 0 mã.
4. `GET /v2/tiktokshop_product_feeds?title_keywords=polo&sort_field=BEST_SELLERS` → 200, total_count **359**; mỗi món: tên,
   giá bán / giá gốc, % + số tiền hoa hồng, số đã bán, sao, còn hàng, shop, ảnh, link TikTok. → Đọc được khi CHƯA đăng ký.
Chưa thử tạo link TikTok (có thể cần đăng ký «TIKTOK SHOP CPS»).

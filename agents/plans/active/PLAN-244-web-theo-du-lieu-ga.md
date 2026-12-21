# PLAN-244 — Sửa web theo dữ liệu GA 20/12
Executor: Claude Code. Nguồn: bản yêu cầu chủ bot gửi 21/12/2026 (P0 → P1 → P2). Chỉ sửa `web/`, không đổi backend, hoa hồng, điều kiện mã.

## Phạm vi
- P0.1 `/ma-giam-gia`: màn hình đầu điện thoại có 3 mã nổi bật + nút lưu cao ≥48px; giải thích dài xuống dưới.
- P0.2 GA: một chỗ gửi event (`web/lib/track.ts`), đúng nghĩa từng hành động, không gửi URL sản phẩm.
- P1.1 Tìm không dấu trong kho web (deal, đánh giá cao, Tết, TikTok) trước, nguồn ngoài tải sau.
- P1.2 `?need=` ở `/ma-giam-gia`; canonical giữ `/ma-giam-gia`; giữ UTM trong phiên.
- P1.3 Lưu ý ngắn cạnh nút.
- P2 link cũ `/?cat=…` về đúng trang (301), kiểm canonical / robots / sitemap / PWA.

## Kết quả
Trạng thái: ĐÃ NẠP 02:04Z 21/12 (commit 20ad78c4, chủ bot duyệt), kiểm trên tên miền thật đạt. Đã push.

| Event | Trước | Sau |
|---|---|---|
| page_view | Gửi nguyên `?link=` khách dán và chữ tìm kiếm | Địa chỉ sạch, một lần mỗi trang |
| voucher_view | Chưa có | Thẻ hiện ≥60% trong 1 giây, một lần mỗi mã mỗi lần tải |
| voucher_get | Chỉ nút Facebook / Instagram, tính cả khi bấm lúc ô trống | Bấm lưu mã, hoặc lấy được mã FB / IG thật |
| voucher_copy | Chưa có | Chép mã nhập tay, mã shop |
| marketplace_outbound_click | Không rõ loại | `destination_type`: voucher, product, cashback_link |
| link_paste | Bất kỳ chữ nào dán vào ô, một lần mỗi trang | Đúng link Shopee / TikTok, gồm nút Dán và gợi ý bàn phím |
| check_click | Chỉ khi bấm nút | Mọi cách gửi ô; `intent` cashback / voucher |
| cashback_open | Ghi nhầm là buy_via_bot | Mở tờ «Mua có hoàn» |
| cashback_link_create | Chưa có | Tạo link thành công, một lần mỗi link |
| buy_via_bot | Lẫn «Mua có hoàn» trên web | Chỉ khi mở Telegram / Zalo, kèm tên bot |
| search_submit, search_no_result | Chưa có | Từ khoá không dấu, bỏ email và dãy số dài |

Mọi event kèm source_page + UTM của phiên. Cách kiểm: gtag.js thật trên bản thử, chặn và giải mã mọi gói `/collect` (không gửi về GA thật).

- Nút lưu mã đầu tiên (390px): 988px → 264px; cả 3 nút 48px nằm trên thanh tab ở cao 664px. Không tràn ngang ở 360 / 390 / 430 / 1280.
- Tìm kiếm: chuot, chuột, tai nghe, sac, ao am, do o tro đều 12 món; vali chưa có trong kho → 9 món gần đúng + mã + ô dán link.
- `/?cat=tetnam`: 404 → 301 `/tet`. `/icon.svg` đã 200 từ trước. Đường dẫn lạ ở gốc ra 403 do WAF Cloudflare (Next trả 404 đúng).
- Sửa kèm: bài «Deal 119K» từng hiện sai thành «Giảm 119K»; popup báo mã lùi 4 → 25 giây (hoặc ngay sau khi lưu một mã) vì che nút.
- pytest 39 đạt; tsc sạch.
- Quay lại: build cũ ở scratchpad phiên, hoặc `git revert` rồi build.

# PLAN-207 — Làm lại giao diện chondogiadung theo việc của khách

- **Executor:** Claude Code (UX). Chủ bot yêu cầu trực tiếp 08/12/2026: «làm toàn bộ cho anh, icon thật nhé, đừng lấy emoji».
- **Trạng thái:** Done 08/12 (chủ bot restart store-api 10:09Z, kiểm trên web thật).

## Vì sao
Chủ bot: giao diện «đơn giản mà không logic và nghiệp vụ». Trang hiện chia theo nguồn dữ liệu (Deal Shopee / Flash / TikTok),
không theo việc khách cần làm:

| Khách | Cần | Trước PLAN-207 |
|---|---|---|
| Đã có món muốn mua (đông nhất) | Biết món này hoàn bao nhiêu, lấy link | Không có ô dán link |
| Lướt xem gì rẻ | Món rẻ thật | Có, chia 3 tab |
| Canh Flash Sale | Giờ, món, nhắc giờ | Tab riêng |
| Lần đầu nghe «hoàn tiền» | Có thật không, nhận tiền ra sao | Chỉ giải thích cách lọc deal |

Nghiệp vụ: web là cửa đưa khách vào bot hoàn tiền (khách gắn bó, mua lại). «Mua ngay» (affiliate thẳng) là đường phụ.

## Đối chiếu khi khách dán link trên web
Web không biết khách là ai. Hoàn tiền dựa trên link riêng bot tạo cho từng khách (sub_id = mã khách), đơn đồng bộ về khớp
sub_id. Vì vậy ô dán link **chỉ chuyển khách vào bot đúng món**, web không tự tạo link mua:
- Telegram + link dài Shopee (`-i.<shop>.<item>`, `/product/<shop>/<item>`) → `?start=w_<shop>_<item>`.
- Telegram + link TikTok có mã sản phẩm → `?start=tt_<id>`.
- Link rút gọn (s.shopee.vn, vt.tiktok.com…) hoặc Zalo (không nhận tham số) → chép link vào bộ nhớ, mở bot, nhắc dán.

## Phạm vi
1. Trang chủ mới: ô dán link + chọn Telegram / Zalo → Flash đang diễn ra (dải ngang) → Giảm thật hôm nay (lưới, lọc,
   tìm, sắp xếp) → TikTok bán chạy (dải ngang) → Nhận tiền hoàn thế nào (4 bước + điều kiện ghi nhận) → Hỏi đáp.
2. Một kiểu thẻ chung cho cả 3 nguồn: một nút chính «Mua · hoàn ~X» vào bot; dòng phụ «Mua thẳng, không hoàn».
3. Chọn kênh Telegram / Zalo nhớ trên máy; chọn Zalo thì nút trên thẻ chép link món rồi mở bot Zalo.
4. Biểu tượng thật: bộ Lucide (ISC) nhúng SVG, bỏ emoji ở danh mục, nút, tiêu đề.
5. Flash, TikTok dùng chung khung, thẻ, biểu tượng mới. AI Store chuyển xuống chân trang.
6. Giữ màu mệnh Mộc (xanh lá + navy/xanh dương), sáng/tối, tốc độ tải (thẻ Flash dựng từ JSON).

Không làm: số liệu hoàn tiền công khai (08/12 mới 2 lượt rút, 188.836đ; hiện lên làm giảm tin), ước tính hoàn ngay trên web.

## Cách triển khai an toàn
Mẫu HTML/CSS đọc từ đĩa mỗi lượt: sửa file cũ là web đang chạy đổi ngay với mã Python cũ (sự cố 500 ngày 08/12). Giao
diện mới nằm ở `store_bot/site/ui/`; mã Python mới đọc từ đó. Chỉ khi restart store-api web mới chuyển. File cũ xoá ở
commit dọn sau khi restart.

## Kết quả (08/12) — `d60d358`, `c4931e9`
- Trang chủ: ô dán link + chọn Telegram / Zalo → dải Flash đang diễn ra (giá ChoCode, % hoàn) → Giảm thật hôm nay → dải
  TikTok bán chạy → Nhận tiền hoàn thế nào (4 bước + điều kiện ghi nhận) → Hỏi đáp. AI Store xuống chân trang.
- Thẻ chung: nút chính «Mua có hoàn tiền» (số hoàn ở nhãn ảnh, vừa màn 320px), dòng phụ «Mua thẳng, không hoàn».
- Biểu tượng Lucide v0.468.0 (ISC) sinh từ `frontend/node_modules` bằng `store_bot/site/ui/build_icons.py` (44 biểu tượng).
- Cài đặt mới `STORE_CASHBOT_ZALO_URL` (mặc định link bot Zalo chủ bot gửi 12/11; `off` để tắt). `start_links.templates`
  thêm `tiktok`, `web`.
- Kiểm trên trình duyệt (Playwright, cổng xem thử 8093, dữ liệu sao chép): link `-i.<shop>.<item>`, `/product/<shop>/<item>`,
  link TikTok → mở bot đúng món; link rút gọn → chép + mở bot; chọn Zalo → chép đúng link món + mở zalo.me, nhớ lựa chọn;
  không lỗi JS; nút không tràn ở iPhone SE.
- Test: 5 test mới (`test_store_site_ui.py`), cập nhật test cũ theo chữ mới; bản sạch 76 passed. 3 lỗi cũ test_store_bot.py không đổi.
- **Sau khi chủ bot restart store-api:** xoá mẫu cũ `store_bot/site/{deals,flash,tiktok}.html`, `site.css`, `site.js`.

## Sau restart (08/12, 10:09Z)
- Web thật (chondogiadung.id.vn), Playwright: 4 kiểu link Telegram đúng mã món / `start=web`; Zalo chép đúng link món + mở
  zalo.me ở trang chủ và Flash; nhớ kênh; không lỗi JS của web. Console chỉ báo script Cloudflare tự chèn (beacon, challenge)
  bị CSP `script-src 'unsafe-inline'` chặn — có từ trước, không thuộc PLAN này.
- Giá Flash khung 17:00: 799/799 món một lượt (giãn 6,5 giây), 0 hết suất.
- `6557314`: xoá mẫu cũ `site/{deals,flash,tiktok}.html`, `site.css`, `site.js`.

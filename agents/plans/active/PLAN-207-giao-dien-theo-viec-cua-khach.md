# PLAN-207 — Làm lại giao diện chondogiadung theo việc của khách

- **Executor:** Claude Code (UX). Chủ bot yêu cầu trực tiếp 08/12/2026: «làm toàn bộ cho anh, icon thật nhé, đừng lấy emoji».
- **Trạng thái:** đang làm.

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

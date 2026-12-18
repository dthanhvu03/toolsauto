# PLAN-224 — Sắp lại menu web chondogiadung

- Executor: Claude Code
- Căn cứ: chủ bot 15/12/2026: «tái cấu trúc ui ux đi em, menu lộn xộn quá em».
- Trạng thái: đang làm

## Hiện trạng (đo trên web thật, 390 + 1280px)
- Menu chính: Trang chủ, Sắm Tết, Flash Sale, TikTok, Nhận hoàn. «Nhận hoàn» là neo giữa trang chủ, không phải trang.
- Mã giảm giá, Hoàn tiền, Tra cứu đơn chỉ có ở chân trang, trong một dãy 9 link không chia nhóm.
- Danh mục trang chủ / TikTok: 15 nút, 4 nút là Tết.

## Làm
1. Menu chính (máy tính + thanh dưới điện thoại, cùng 4 mục): Săn deal, Mã giảm giá, Hoàn tiền, Tra cứu đơn.
2. Trang mua hàng (/, /flash-sale, /tiktok, /tet, /tet/mac-gi) có tab phụ: Deal hôm nay, Flash Sale, TikTok Shop, Sắm Tết (trong mùa).
3. Chân trang 3 nhóm: Săn deal, Tiền của bạn, Hỗ trợ.
4. Trang chủ / TikTok: 4 danh mục Tết gộp thành «Sắm Tết»; link cũ ?cat=tetnu… vẫn mở nhóm này. /tet giữ đủ danh mục con.

## Không đổi
Đường dẫn, giá, link mua, ô dán link, nút nổi «Lấy mã giảm» (PLAN-215), thứ tự nội dung trang chủ, AI Store.

## File
`store_bot/site/__init__.py`, `ui/app.css`, `ui/home.html`, `ui/tiktok.html`, test site.

## Rollback
Trả lại các đoạn trên, restart store-api. Không có DB.

## Proof (2026-12-15)
- Test site / Tết / EXP-REV-001 đạt, gồm `tests/test_store_site_menu.py` mới.
- Xem trước trên bản sao DB, chặn mạng ngoài, 320 / 390 / 768 / 1280px, 8 trang: không lỗi JS; từ 390px trở lên không tràn ngang.
- Kèm theo: sửa tràn ngang có sẵn (hàng lọc giá ở 320–390px); còn /tiktok ở 320px tràn 44px do ô dán link (có từ trước), chân trang không còn bị nút nổi che.
- Chờ: `systemctl restart store-api`, rồi kiểm web thật.

## Đợt 2 — rà co giãn (chủ bot 15/12: «responsive tệ lắm»)
- Menu mới đã live (store-api restart 12:29 UTC). Đợt này chỉ sửa HTML / CSS nên live ngay, không cần restart.
- Trang thông tin: khung tiêu đề cùng bề rộng nội dung, thẻ 2 cột, ô dán link đủ rộng, dòng hướng dẫn đọc được.
- Từ 720px menu lên thanh trên; điện thoại: nút nổi thu tròn, vùng bấm lớn hơn, hai nút mã cạnh nhau.
- Lỗi cũ: /tiktok tràn ở ≤360px, /tet/mac-gi ô số đo đè nhau, chữ khung giờ Flash mất ở nền tối.
- Đo trên web thật: 10 trang × 9 cỡ (320–1920px).

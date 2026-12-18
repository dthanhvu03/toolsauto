# PLAN-218 — Tái cấu trúc web, giai đoạn 1 (sửa nhanh)

- Executor: Claude Code
- Căn cứ: bản «Tái cấu trúc web Chợ Đồ Gia Dụng — trình anh duyệt» (12/12/2026) chủ bot dán; mục 9, giai đoạn 1.
- Trạng thái: đang làm

## Đối chiếu với web thật (Playwright 12/12, 390px + 1280px, có JS/CSS)
| Điểm trong bản đề xuất | Thực tế | Làm |
|---|---|---|
| Trang Tết mở đầu bằng túi rác, cây lau nhà | Đúng (thứ tự «Nổi bật» xoay vòng theo góc bán chạy, góc dọn nhà lên trước) | Có |
| Nút chính thẻ là «Mua ngay», mua qua bot là dòng phụ | Đúng (quyết định 10/12) | Có, đảo lại theo bản đề xuất |
| Khối 71/341/32/2 nổi bật | Desktop: chiếm cột trái dưới tiêu đề. «2 khách» đã đứng đầu khối (CSS order) | Có: chuyển xuống mục «Nhận tiền hoàn thế nào» |
| Đồng hồ Flash «--:--:--» | Chỉ thấy khi không chạy JS; trình duyệt thật đếm đúng | Có: máy chủ in sẵn số còn lại |
| Ba cảnh báo mã ở màn đầu | Đã gói trong <details> đóng sẵn | Không (giữ lưu ý mua theo quy tắc) |
| Tên bot | Trang chủ còn 2 chỗ «Cashbot» hiện ra cho khách | Có: đổi sang @<username bot> |

## Scope
- `store_bot/site/__init__.py`: `_cta`, `_mixed`, `_countdown`, chữ «Cashbot» hiển thị; chuyển `__PROOF__`.
- `store_bot/site/ui/home.html`, `ui/flash.html` (thẻ dựng bằng JS), `ui/app.css`.
- Test site.

## Ngoài scope (giai đoạn 2–3, chờ chủ bot quyết mục 10)
Hero mới, ảnh chụp bot, ba dòng tiền bạc, bằng chứng mới, lịch mã trên trang chủ, trang SEO, sự kiện đo phễu, thu gọn catalogue.

## Proof
- pytest site + tết + store: 270 passed; 3 hỏng sẵn ở test_store_bot (không liên quan). Thêm tests/test_store_site_plan218.py (3 test); sửa 6 test theo thứ bậc nút mới.
- Xem trước bằng code mới (DB chỉ đọc, chặn mạng), Playwright 390px + 1280px:
  - Thẻ món: nút chính xanh «Mua qua bot / được hoàn ~107K», dòng phụ «Mua ngay, không hoàn»; nút các thẻ thẳng hàng.
  - Trang Tết «Nổi bật»: bao lì xì, hộp quà, hạt điều, dây treo trang trí, bánh kẹo (trước: đồ dọn nhà đứng đầu).
  - Trang chủ: hero chỉ còn tiêu đề + ô dán link; số liệu (2 khách đứng đầu) xuống dưới «Nhận tiền hoàn thế nào», máy tính 4 ô một hàng.
  - Chữ «Cashbot» hiện cho khách → «@zt_shopee_bot».
- Live 12/12 09:30 VN sau restart: 4 trang nút chính «Mua qua bot», không còn «Cashbot» / «--:--:--», Tết đầu trang Bao lì xì, Hộp quà, Hạt điều, Dây treo, Bánh kẹo, Giỏ quà.

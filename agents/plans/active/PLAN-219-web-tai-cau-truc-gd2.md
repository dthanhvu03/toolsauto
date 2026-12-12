# PLAN-219 — Tái cấu trúc web, giai đoạn 2

- Executor: Claude Code (chủ bot 12/12: «anh làm theo em đề xuất»)
- Căn cứ: bản tái cấu trúc 12/12/2026 mục 4 (khối 1–3), 6, 8, 9 giai đoạn 2. Tiếp PLAN-218.
- Trạng thái: đang làm

## Quyết định (chủ bot giao em đề xuất)
1. Lời hứa chính: «kiểm tra trước khi chốt» — dùng.
2. Ảnh chụp bot: chưa có ảnh thật → khung «Ví dụ tin bot trả lời» dựng bằng HTML theo đúng mẫu tin bot
   (`cashback_bot.messages._render_card`), món/giá/số hoàn thật của hôm nay, ghi rõ là ví dụ. Không làm ảnh giả.
3. Danh tính người vận hành: không công khai thông tin cá nhân; hỗ trợ = nhắn trong bot. Chủ bot quyết sau.
4. Bảng so sánh hoàn tiền / mã giảm: để sau (cần số liệu thật theo nhóm món).
5. Hiện số hoàn ngay trên web: giai đoạn 3; giữ luồng qua Telegram/Zalo.

## Scope
- Trang chủ hero: tiêu đề «Sắp chốt đơn? Dán link vào đây trước», nút «Kiểm tra món của tôi», ba dòng tiền bạc
  ngay dưới ô, mã giảm FB/IG thành lựa chọn phụ thu gọn, dải đếm ngược Tết xuống dưới hero.
- Khung ví dụ tin bot (món hoàn mức điển hình thay vì món hoàn cao nhất) + dòng kiểm tra đúng tên bot.
- Trang /tiktok: ô dán link TikTok Shop ở đầu trang (dùng chung JS ô dán của trang chủ).
- GA4: sự kiện phễu `link_paste`, `check_click`, `buy_via_bot`, `voucher_get` (chỉ tên kênh, không URL).

## Ngoài scope
- Lịch mã theo khung giờ trên trang chủ: chưa có nguồn dữ liệu mã theo khung → cần PLAN riêng.
- Ảnh rút tiền thật, danh tính, trang SEO, thu gọn catalogue (giai đoạn 3).

## Proof
- Test: `tests/test_store_site_plan219.py` 4 test mới (ví dụ chọn món % giữa + ghi «Ví dụ tin bot trả lời» + dòng bot chính chủ; hero: ô dán → 3 dòng tiền → ví dụ, mã giảm nằm trong `<details class="mg-more">`; ô dán riêng trang TikTok; 4 sự kiện phễu GA không mang URL).
- Sửa 3 test cũ theo markup mới (ví dụ bot thay `.eg`; trang flash: kiểm `an_redir` trong href, vì code nhận link giờ ở app.js dùng chung).
- `pytest tests/test_store_site*.py tests/test_tet*.py tests/test_store_*.py`: 368 passed, 3 failed (3 lỗi cũ của test_store_bot.py: chữ «Không nạp ví», api/buy, ví FatCat; không liên quan).
- Dựng offline (chặn mạng, DB chỉ đọc), chụp 390px/1280px: desktop ví dụ bot cột trái dưới tiêu đề, ô dán + dòng tiền cột phải; mobile thứ tự tiêu đề → ô dán → dòng tiền → ví dụ. Món ví dụ thật: Thùng 30 gói mì VIFON, hoàn ~4%, deal trong trang ~1–12%.
- Sửa thêm khi chụp: chữ gợi ý ô dán TikTok dùng màu của hero tối (khó đọc trên nền sáng) → `.tt-check .hint{color:var(--muted)}`.
- Chờ: chủ bot `systemctl restart store-api` → em kiểm live.
- GA4: link_paste/check_click cũng gửi `channel` (commit 7fd318e5), khớp chiều «Kênh thao tác».
- Live 12/12 02:54Z (chủ bot restart store-api): `/` có hero mới, ví dụ bot (mì VIFON, @zt_shopee_bot), mục gập mã giảm; `/tiktok` có ô dán; không lộ `__` ở cả 4 trang. Playwright trên web thật (chặn sàn/bot/Google): link_paste, check_click (trang chủ + TikTok), voucher_get facebook + instagram, buy_via_bot đều bắn kèm channel.
- Chờ: chủ bot xác nhận thấy trong GA4 Realtime → archive.

# PLAN-245 — Trang «Chọn gu» gom cả kho món theo gu
Executor: Claude Code (chủ bot nhờ trực tiếp 21/12/2026). Chỉ `web/`, không gọi thêm nguồn ngoài.
- `/danh-muc/gu` (chọn 1–3 gu, lọc nam/nữ, mức giá) và `/danh-muc/gu/<gu>` (link riêng để đăng). Nằm dưới `/danh-muc` vì WAF Cloudflare chặn đường dẫn gốc lạ.
- Chia gu theo tên món (`web/lib/gu.ts`); món trẻ em không vào gu thời trang; món không rõ gu ở mục «Tất cả».
- Nhớ gu trên máy khách, trang chủ có hàng gu. GA: `gu_pick`.
- Trạng thái: bản xem trước, CHƯA nạp; chờ chủ bot duyệt ảnh.
- Kiểm 21/12 (bản thử :3100): 23 gu trên 2.092 món; 360/390/1280 không tràn ngang, không lỗi trang; chọn/bỏ/phối gu, lọc giá, nút mua chạy; gu lạ 404; tsc sạch. Ảnh: `docs/research/plan-245/`.
- Đã nạp 21/12/2026, commit 2fa28f42; tên miền thật: trang gu 200, gu lạ 404, sitemap 24 link, canonical đúng.

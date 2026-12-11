# PLAN-216 — GA4 gắn thẳng trong mã nguồn web (thay Zaraz)

- Executor: Claude Code (template / JS / header CSP) — yêu cầu trực tiếp của chủ bot 11/12/2026
- Measurement ID: G-YMJCXVCWQY (giữ property hiện có)

## Scope
- `store_bot/config.py`: `site_ga4_id` (env `STORE_SITE_GA4_ID`, mặc định G-YMJCXVCWQY, rỗng = tắt).
- `store_bot/site/__init__.py`: thẻ gtag chính thức trong <head> mọi trang site (5 mẫu ui + /ai-store);
  sự kiện `marketplace_outbound_click {marketplace: shopee|tiktok}` (chỉ tên sàn, không URL).
- Mẫu: `__GA__` trong <head>; bộ lọc đổi URL bằng replaceState gốc (không qua bản gtag bọc) → 1 page_view / lượt xem.
- `store_bot/site/guard.py`: CSP mở googletagmanager.com + google-analytics.com.
- Test.

## Ngoài scope / chờ
- Tắt GA4 trong Cloudflare Zaraz: Claude không có quyền Cloudflare → chủ bot làm.
- Không có cơ chế consent sẵn có trên web → không thêm banner.

## Proof
- Commit 033fe594. pytest: tests/test_store_site_ga4.py 3 passed; site + store 264 passed, 3 hỏng sẵn ở test_store_bot (AI Store/FatCat, không liên quan).
- Playwright cục bộ (chặn mạng): config G-YMJCXVCWQY 1 lần; bấm s.shopee.vn → marketplace_outbound_click/shopee; /tiktok/mua/100 → tiktok; t.me → không có; bộ lọc giá đổi ?gia=200 mà bản bọc replaceState (giả lập gtag) không bị gọi.
- Ghi nhận: gtag.js thật có bọc history.replaceState (thấy trong stack lần chạy đầu lỡ tải gtag.js).
- Chờ: chủ bot restart store-api; tắt GA4 trong Zaraz (Claude không có quyền Cloudflare); kiểm trên web thật.
- Live 11/12 09:45+ VN (sau restart, Playwright, chặn Shopee/TikTok, chỉ cho site + Google + Cloudflare):
  1) / → collect tid=G-YMJCXVCWQY en=page_view dl=/ → HTTP 204.
  2) bấm a.btn.main (s.shopee.vn/…) → en=marketplace_outbound_click ep.marketplace=shopee → 204 (không kèm URL mua).
  3) /tiktok bấm /tiktok/mua/1731897625963104941 (target _blank) → en=marketplace_outbound_click ep.marketplace=tiktok đã gửi (gtag gom lô, ~5–10s); server 302 → tiktok.com/t/ZSsELtVSA → 302 /view/product/1731897625963104941 (đúng món).
  Chưa xem trong GA4 Realtime/DebugView (không có quyền GA4) — chủ bot xem.
- 11/12 chủ bot báo: đã tắt GA4 trong Zaraz, tắt Enhanced measurement (history + outbound), tạo custom dimension `marketplace` (Event). GA4 Realtime đã thấy page_view; chưa thấy marketplace_outbound_click vì lượt thử 09:46–09:50 đã ra khỏi khung 30 phút.
- Thử lại 11/12 13:07 VN, mô phỏng khách thật: cho trang chuyển sang sàn, nhưng Playwright trả trang giả cho shopee.vn/tiktok.com nên không có request nào ra hai sàn.
  - Bấm Shopee (target _blank) → gửi marketplace_outbound_click/shopee sau ~5s.
  - Bấm TikTok → gửi marketplace_outbound_click/tiktok sau ~5s.
  - Log CDP: Google trả 204, sau đó gtag tự huỷ fetch keepalive. Playwright báo ERR_ABORTED nhưng hit đã tới Google.
- 11/12 chủ bot xác nhận thấy marketplace_outbound_click trong GA4 Realtime → Done, archive.

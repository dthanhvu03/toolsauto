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
(điền sau khi làm)

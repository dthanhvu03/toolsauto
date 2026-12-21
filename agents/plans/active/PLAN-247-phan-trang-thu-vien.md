# PLAN-247 — Phân trang bằng thư viện
Executor: Claude Code (chủ bot nhờ trực tiếp 21/12/2026: «dùng thư viện đi, em code tay làm gì»). Chỉ `web/`.
- Trang gu: cuộn tới đâu tải tới đó (`@tanstack/react-query` + `react-intersection-observer`), `components/GuGrid.tsx`, dữ liệu trang kế `/danh-muc/gu/mon`.
- Tết, Flash Sale, ngành hàng: thanh số trang `@ark-ui/react` (`components/Pager.tsx`). 60 món / trang để hàng cuối không hở.
- `More.tsx` bỏ IntersectionObserver tự viết. JS nén tăng: trang chủ +2 KB, ngành/Tết +8–9 KB, gu +14 KB.
- Đã nạp 21/12/2026 (chủ bot duyệt). Ảnh: `docs/research/plan-247/` (chỉ trên máy).

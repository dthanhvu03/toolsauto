# PLAN-251 — Sửa giao diện trang Ví trên web

Executor: Claude Code (chủ bot báo 21/12/2026) · Trạng thái: đã nạp web 21/12

- Nguyên nhân: `.wallet-acts{display:flex}` thêm sau đè mất lưới của hàng nút trên máy tính.
- Sửa: khối trên / dưới chung hai cột; thao tác thành danh sách; ô dán link một hàng; đơn: tên + tiền, trạng thái + ngày; số lớn không dính nhau ở 360px; nút Ví không rớt hàng ở 761–920px; chân trang sát đáy; thẻ đăng nhập gọn.
- Proof: Playwright 360 / 820 / 1280 với ví đủ dữ liệu (giả lập), không tràn ngang; ảnh `docs/research/plan-250/day-*.png` (chỉ trên máy).

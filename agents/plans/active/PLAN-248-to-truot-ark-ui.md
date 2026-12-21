# PLAN-248 — Tờ trượt bằng Ark UI
Executor: Claude Code (chủ bot duyệt hướng 21/12/2026). Chỉ `web/`.
- `Sheet.tsx` (vỏ nhẹ) + `SheetDrawer.tsx` (Ark UI Drawer) thay 3 tờ viết tay: mua có hoàn, menu Thêm, ví. `IosGuide.tsx` dùng Ark UI Dialog.
- Thư viện tải lúc trang rảnh: JS lúc mở trang chỉ +1 KB (tải thẳng thì +36 KB). Tải lỗi khi bấm mua → chuyển sang /vi kèm link món.
- Đã thử trên máy: Esc, bấm nền, nút X, vuốt xuống, kéo nhẹ không đóng, trả tiêu điểm, đăng nhập Google giả → link, ví, menu, hướng dẫn iPhone; bài thử mua có hoàn cũ đạt.
- Đã nạp 21/12/2026 (chủ bot duyệt). Ảnh: `docs/research/plan-248/` (chỉ trên máy).

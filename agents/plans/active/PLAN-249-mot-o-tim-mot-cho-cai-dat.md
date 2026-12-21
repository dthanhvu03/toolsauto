# PLAN-249 — Một ô tìm có gợi ý, một chỗ Cài đặt

Executor: Claude Code (chủ bot giao trực tiếp 21/12/2026) · Trạng thái: xong trên máy, chờ duyệt commit / nạp web

## Scope
- Trang chủ còn một ô: gõ tên món → `/tim-kiem`; dán link → `/kiem-tra`. Gợi ý từ khoá + món (ảnh, giá, tiền hoàn) từ kho web, không gọi AddLiveTag. Ark UI Combobox + TanStack Query, tải sau khi trang hiện.
- Một tờ Cài đặt: báo mã, báo đơn & tiền hoàn, gu, tài khoản, cài app. Mở từ menu, chân trang, trang Ví.
- Đường mới đặt dưới `/danh-muc/` vì Cloudflare chặn (403) đường lạ.

## Proof (bản dựng thử :3100, đăng nhập và thông báo đẩy là giả lập)
- Playwright 390 / 1280: gợi ý, phím mũi tên, Enter, bấm món, dán link, bật/tắt hai loại báo độc lập, đăng xuất: qua, không lỗi trang.
- Hồi quy mua / đăng nhập / tờ trượt / phân trang: qua.
- JS lúc hiện trang chủ 157 KB (bản đang chạy 156); sau khi rảnh 233 (189).
- Ảnh: `docs/research/plan-249/` (chỉ trên máy).

## Chưa kiểm
- Điện thoại thật; thông báo đẩy thật; tên miền thật (chờ nạp).

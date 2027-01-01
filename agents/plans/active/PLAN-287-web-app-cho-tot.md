# PLAN-287: Làm tốt web app Mộc Deal trước khi lên chợ app

- Ngày: 01/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «từ từ em, làm tốt phần web app trước đi em, với em xem lại giúp anh»)
- Trạng thái: ĐÃ LÊN WEB 01/01/2027 (chủ bot duyệt), thử lại trên web thật đạt. Còn: đăng nhập trên iPhone thật.

## Đã sửa
1. **Nút quay lại:** app vừa mở, vào món rồi bấm quay lại thì về trang chủ (`document.referrer` không đổi khi chuyển trang trong Next). Giờ về đúng trang, đúng chỗ cuộn, danh sách mở đủ số món như lúc rời đi (`lib/nav.ts`, `More.tsx`).
2. **Mất mạng ở trang mã:** tự tải lại mỗi 15 giây, hỏng một lần là khách bị đẩy sang màn «mất mạng». Giờ đứng yên tới khi có mạng; màn «mất mạng» tự mở lại.
3. **Mở lại app sau khi để nền trên 5 phút:** tự lấy giá, ví, mã mới (`Resume.tsx`).
4. **Web cập nhật lúc app đang mở:** thiếu file cũ thì tự tải lại một lần; lỗi khác hiện trang «Tải lại» tiếng Việt (`error.tsx`, `global-error.tsx`).
5. Hướng dẫn bật thông báo đúng cho app đã cài (không có thanh địa chỉ). File đệm trên máy khách giữ tối đa 150.
6. Ảnh xem trước trong bảng cài Android, `favicon.ico`, trang 404 có «Tìm món khác», sự kiện GA kèm `mo_tu=app`.
7. **Menu đáy mất ở trang Tìm món** (chủ bot báo 01/01): trang tự chọn ô tìm nên web tưởng bàn phím đang mở. Điện thoại không tự chọn ô nữa; tắt bàn phím thì menu hiện lại (`SearchBar.tsx`, `AppShell.tsx`).
8. **Trang TikTok nhẹ:** 20 món đầu nằm sẵn trong trang, kéo gần tới cuối mới tải phần còn lại qua `/api/tiktok` (`TikTokMore.tsx`). Nén 111 KB → 19 KB, 3.645 → 496 thẻ HTML. Đổi lại, Google chỉ đọc được 20 món đầu mỗi nhóm.

## Chưa làm
- Đăng nhập Google / Telegram trong app iPhone: chưa thử được, cần máy thật.
- Lên chợ app (làm sau): trang quyền riêng tư, xoá tài khoản, `assetlinks.json`, tài khoản Google Play.

## Nạp
`cd apps/web && npm run build` → restart `store-web`.

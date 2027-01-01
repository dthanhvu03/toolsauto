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
8. **Trang danh sách nhẹ:** trang chủ, TikTok, Flash Sale, Tết, ngành hàng có sẵn 20 món đầu, kéo gần tới cuối mới tải phần còn lại (`LazyGrid.tsx`, `lib/cards.ts`, `/danh-muc/mon`). Nén: trang chủ 61 → 36 KB, TikTok 111 → 19, Flash Sale 28 → 15, Tết 33 → 17, Nhà cửa 39 → 25. Trang ngành vẫn có đủ link deal cho Google; món TikTok, Tết, đánh giá cao không có trang riêng nên Google chỉ đọc 20 món đầu.
9. **AI Store:** tắt tải trước trang món (đỡ 331 KB ảnh mỗi lượt mở).
10. **Trang mã:** 15 giây chỉ hỏi dấu danh sách (`/danh-muc/ma-moi`, 45 byte), có mã mới mới tải lại; 5 phút tải lại một lần.

## Sự cố 01/01
Hai đường mới lúc đầu đặt ở `/api/…`, Cloudflare WAF trả 403 cho khách nên danh sách dừng ở 20 món (TikTok từ 15:18, trang khác vài phút). Chỉ thử ở 127.0.0.1 nên không thấy. Đã chuyển sang `/danh-muc/`. Đường mới phải đặt dưới `/danh-muc/` và thử qua tên miền thật trước khi báo xong.

## Chưa làm
- Đăng nhập Google / Telegram trong app iPhone: chưa thử được, cần máy thật.
- Lên chợ app (làm sau): trang quyền riêng tư, xoá tài khoản, `assetlinks.json`, tài khoản Google Play.

## Nạp
`cd apps/web && npm run build` → restart `store-web`.

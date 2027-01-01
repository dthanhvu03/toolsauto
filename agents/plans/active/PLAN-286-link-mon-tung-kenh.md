# PLAN-286: Bật/tắt link món từng kênh, dán link món bằng tay

- Ngày: 01/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «có em, làm cả hai phần đó luôn đi em»)
- Trạng thái: đã nạp 01/01/2027 (console, Web_Dashboard, Maintenance). Còn: thử dán một link TikTok Shop thật.

## Làm gì
1. **Kênh & key Buffer:** mỗi kênh gắn được link (Uyển Nhi, Hoa Lệ Đây, trnvp89) có nút riêng. Mặc định bật như cũ. Lưu `link: false` trong `BUFFER_CHANNEL_PREFS`. Nút chung `buffer.video_page_line` ở Cài đặt vẫn là nút tổng. Kênh Facebook tắt thì cũng không vào danh sách nhờ Muse bình luận.
2. **Kho video → Xem & sửa → Món trong video:** ô «Dán link món», nhận link sản phẩm Shopee và TikTok Shop. Thay hết món tool tự tìm; món cũ giữ trong `product_info.auto`, bấm «Dùng lại món tool tự tìm» là về.

## Quyết định
- Link dán được đổi sang link hoa hồng của chủ bot, mã theo dõi vẫn `VID<số video>`.
- Shopee: đọc tên, ảnh, giá qua AddLiveTag, không mở Shopee. Giá quá 7 ngày thì để trống, trang web ghi «Xem giá trên sàn». Hoa hồng tính theo mức chắc chắn của bot cashback.
- Hai link mà một link lỗi thì không đổi gì, báo lý do.
- Trang món ghi ra ngay sau khi lưu. Bỏ link dán mà video gốc không có món: gỡ trang, trừ khi đã có bài mang link đó.
- Tool đang tìm món cùng lúc không đè link dán.

## Kiểm chứng
- 46 test trực tiếp + 926 test liên quan qua, import-linter 4/4, tsc sạch.
- Đọc thật một món Shopee qua AddLiveTag: đúng tên, shop, ảnh, giá. Link TikTok chưa gọi RioHub thật, chỉ test bằng dữ liệu giả.
- Chụp hai màn ở máy tính và điện thoại, không lỗi trang.

## Nạp
build console → restart `Web_Dashboard`, `Maintenance` (Maintenance xếp bài và tìm món nên phải nạp cùng).

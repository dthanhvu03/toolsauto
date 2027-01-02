# PLAN-300: Khung «đọc kỹ mô tả» nổi bật trước khi mua món AI Store

- Ngày: 02/01/2027 · Người làm: Claude Code (chủ bot giao: khách không đọc lưu ý, hỏi hoài)
- Trạng thái: ĐANG CHẠY từ 02/01/2027 (chủ bot duyệt)

Trước: câu lưu ý nằm cuối thẻ món, sau mô tả bị gập; màn xác nhận và web không có.
Sau: bot để trong khung ngay trước mô tả (mô tả bị gập thì chỉ cách mở) và nhắc lại ở màn xác nhận; web có khung vàng ngay trên nút mua.
Bổ sung cùng ngày (chủ bot giao): web khung lưu ý nền đỏ, mô tả nền xanh dương nhạt. Bot không tô nền chữ được nên dùng nút đỏ «ĐỌC KỸ MÔ TẢ» trên nút mua màu xanh lá;
màn QR cũng nhắc, vì khách ví trống bấm «Mua 1» là ra thẳng QR, không qua màn xác nhận.
Món không có mô tả và món shop làm trực tiếp thì không hiện.

Proof: 1.097 bài thử AI Store đạt; thẻ dài nhất 3.693 ký tự, dưới mức 4.096 của Telegram; xem màn hình 390 và 1300 px.
Rollback: `git revert` commit này, build web, restart store-bot, store-api, store-web.

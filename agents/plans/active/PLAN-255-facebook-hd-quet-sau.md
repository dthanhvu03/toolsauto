# PLAN-255 — Tải reels Facebook bản HD, quét được video cũ hơn

Executor: Claude Code (chủ bot yêu cầu 21/12/2026) · Trạng thái: code + test, chờ commit + restart Maintenance/Web_Dashboard

- Gốc lỗi trnvp89: yt-dlp tải Facebook không đăng nhập → chỉ có bản SD 360×640; cắt viền xong < 360px → TikTok từ chối.
- `processor._facebook_session_args`: dùng cookie profile `facebook_scanner` cho cả lượt hỏi và lượt tải; hỏng thì tải lại không đăng nhập.
- `facebook_scraper`: đặt chuột vào lưới, cuộn xa hơn (trước thấy 11 reels, nay 50 trong 24 giây).
- `sources.scan_source`: độ sâu quét = số đã lấy + max_videos (trần 250), không dừng ở 50 reels đầu.
- Thử thật: 1 reel của chuyendonuhotnhathiennay tải 1080×1920, xử lý xong 1066×1896, 30 giây.
- Sau restart: thêm nguồn `facebook.com/chuyendonuhotnhathiennay/reels` → trnvp89, max_videos 15 (video chờ quá 7 ngày bị dọn).
- Test chập chờn có sẵn: `test_cached_source_survives_*` (bản 05555150 cũng lúc trượt lúc qua).

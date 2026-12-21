# PLAN-256 — Báo Telegram khi video TikTok lên view

Executor: Claude Code (chủ bot yêu cầu 21/12/2026) · Trạng thái: đã chạy thật 21/12

- `app/features/buffer/view_watch.py`: 30 phút đọc view công khai 30 video mới nhất của các kênh TikTok trong BUFFER_CHANNELS (yt-dlp, không tốn lượt Buffer).
- Báo lần đầu khi view ≥ max(500, 2 × mức thường ngày), sau đó mỗi mốc 1.000, 2.000, 5.000, 10.000… một tin. Lần đầu chạy chỉ ghi mốc.
- TikTok không công khai việc «lên đề xuất»; view vượt mức thường ngày là dấu hiệu thay thế.
- Mức thường ngày 21/12: trnvp89 272 view, twot283 96 view.
- Chưa làm: Facebook. Buffer có số «hiện» nhưng tốn lượt.

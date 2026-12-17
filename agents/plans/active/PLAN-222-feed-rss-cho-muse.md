# PLAN-222 — Feed RSS video sẵn sàng đăng cho Muse AI

- Executor: Claude Code (chủ bot yêu cầu trực tiếp 14/12: «em cứ làm link feed RSS trước đi em»)
- Status: Code xong, chờ restart Web_Dashboard + chủ bot thử dán vào Muse

## Mục tiêu
Muse AI (công cụ đăng ngoài) tự vào lấy video để đăng, không phải tải tay từng file.

## Scope
- `app/features/buffer/muse_feed.py`: chữ ký feed HMAC (`muse-feed:v1` + SECRET_KEY), lọc video, dựng RSS 2.0 (enclosure + media:content).
- `app/features/buffer/router.py`: `GET|HEAD /buffer-media/feed/<sig>.xml` (prefix đã public, không đụng `app/main.py`).
- `tests/test_buffer_muse_feed.py`: 5 test.

## Lọc video
`status='READY'`, có `ai_caption`, có file, chưa có job Buffer DONE, và CHƯA gắn page Buffer (cả `target_page(s)` của video lẫn của nguồn) — chủ bot 14/12: «video đã gắn nguồn thì không được, Muse lấy video chưa gắn nguồn». Mới nhất trước, tối đa 50.
Chỉ đọc DB. Link video trong feed là link `/buffer-media/<id>/<sig>.mp4` hiện có.

## Tên file (chủ bot 14/12: «đừng để tên file reup»)
Feed dùng link mới `/buffer-media/v/<id>/<sig>/<ten-theo-caption>-<id>.mp4`, tên tải về đọc được, không có chữ «reup». File trên đĩa giữ nguyên tên vì Buffer (bài đã hẹn) và pipeline tìm file theo mẫu `viral_<id>_*_reup.mp4`; link Buffer cũ giữ nguyên.

## Chưa làm (chờ chủ bot quyết)
- Đánh dấu video Muse đã lấy để Buffer bỏ qua (tránh đăng trùng). Hiện video có page Buffer vẫn có thể được Buffer xếp sau.

## Proof
- pytest `tests/test_buffer_muse_feed.py tests/test_buffer_media.py`: 13 passed.
- DB thật (SELECT + rollback): 50 mục, 0,33 s, 40 KB, XML parse OK; mục đầu id 2441.
- Lần 2: lọc chưa gắn page + tên đọc được. pytest 15 passed. DB thật 50 mục (vd `ky-nay-lap-lanh-nhat-dem-goi-y-2441.mp4`). Lần 1 live: feed 200 application/rss+xml sau restart.
- Live lần 2 (sau restart): feed 50 mục, 0 link chứa «reup», video 2441 → 206 video/mp4, tên tải về đúng.

## Thư mục riêng cho Muse (chủ bot 17/12: «làm thư mục riêng cho muse để vào lấy video tự động đăng»)
- `app/features/buffer/muse_folder.py` → `storage/media/muse`: liên kết cứng + `.txt` caption, tối đa 50, cùng bộ lọc feed. Maintenance đồng bộ định kỳ.
- Video biến mất khỏi thư mục = «đã lấy», ghi ở `storage/db/config/muse_folder.json`, không đưa lại ở cả thư mục lẫn feed. Cả thư mục bị xoá thì dựng lại, không tính đã lấy.
- Giới hạn: Muse đăng mà không xoá / chuyển file thì hệ thống không biết là đã đăng.
- Proof: test `tests/test_buffer_muse_folder.py` (5); chạy thật lần 1 thêm 50, lần 2 thêm 0; Windows liệt kê được thư mục.
- Chờ `pm2 restart Maintenance Web_Dashboard`.

## Link «đã đăng» (chủ bot 17/12: «làm luôn link "đã đăng" cho Muse tự báo về»)
- Mỗi mục feed có `<ta:postedUrl>` → `/buffer-media/done/<id>/<sig>` (chữ ký riêng, khác link video). GET chỉ hiện trang; bấm nút (POST) mới ghi vào sổ `muse_folder.json`, gỡ khỏi thư mục và feed ngay. Có nút «Hoàn tác».
- Web và Maintenance cùng ghi sổ nên dùng khoá file (`muse_folder.lock`).
- Muse from Meta (muse.ai) là agent điều khiển Chrome; mã extension 2.1.68 lấy file tải lên từ workspace của nó, tổng tối đa 64 MB → dùng feed, không dùng thư mục máy.
- Proof: 22 test pass. Chờ `pm2 restart Maintenance Web_Dashboard` rồi thử thật.

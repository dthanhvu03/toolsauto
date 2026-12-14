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

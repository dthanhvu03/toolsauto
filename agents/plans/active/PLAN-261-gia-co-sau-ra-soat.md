# PLAN-261 — Gia cố sau đợt rà soát toàn bộ mã nguồn

- Executor: Claude Code (chủ bot giao 22/12/2026: «oke vậy em triển khai toàn bộ cho anh», sau khi được hỏi làm thẳng hay qua Anti / Codex)
- Trạng thái: ĐANG LÀM — đợt 2 xong trong code, CHƯA nạp (chờ chủ bot restart)

## Vì sao
Rà soát 22/12 (6 lượt đọc song song, chỉ đọc) ra một danh sách lỗi có thể gây hậu quả thật. Làm theo đợt, mỗi đợt kiểm xong mới sang đợt sau.

## Các đợt
1. Đổi token bot Telegram (lộ trong lịch sử git, 8 nhánh origin) + sao lưu rời máy — CHỜ chủ bot (thu hồi token, chọn nơi chứa).
2. **Maintenance + Buffer — XONG trong code.**
3. Threads: bài riêng qua sổ chống lặp, tách lỗi trình duyệt khỏi checkpoint, gỡ kẹt `unconfirmed`.
4. Cashback + Store: sổ hoàn tiền chịu lỗi từng dòng và báo admin, quét lại lượt nạp bị sót.
5. Bảo mật: `/health`, bind 127.0.0.1, header web Next, robots, ô chỉnh ví, màn cài đặt.
6. Dọn: mã chết ở lõi `app/`, `git gc`, `reports/**/before`, 53 test cashback đỏ, CI.
7. Tách file lớn (không gấp).

## Đợt 2 — đã làm
- `app/core/shutdown.py` (mới): cờ dừng dùng chung.
- `maintenance.py`: hàm bắt SIGTERM chỉ bật cờ, bỏ `sys.exit(0)`; mọi `time.sleep` của vòng lặp đổi sang ngủ dậy được ngay; xem cờ giữa các bước nặng.
- `viral_intake/processor.py`:
  - `_begin_processing` nhận video bằng một lệnh UPDATE có điều kiện; nơi khác đã nhận thì bỏ qua.
  - PROCESSING kẹt quá 30 phút → FAILED (trước là NEW), giữ số lần thử.
  - Đang dừng tiến trình mà bước con báo lỗi → trả video về trạng thái trước, không tính một lần hỏng, không nhắn «video lỗi».
  - Cờ `force` khi cắt lại xét trạng thái trước khi nhận (trước xét sau khi đã thành PROCESSING nên luôn sai).
- Buffer (`client.py`, `adapter.py`, `queue_job.py`):
  - Lỗi không rõ Buffer đã nhận hay chưa (đứt sau khi gửi, 5xx, trả về không phải JSON) được đánh dấu riêng.
  - Job hỏng kiểu đó, và job kẹt RUNNING quá 30 phút: lần xếp sau hỏi Buffer trước (`find_created`, khớp 80 ký tự đầu của lời). Có bài rồi → nhận bài đó, không tạo lại. Chưa hỏi được → không gửi lại lúc này.
  - Hai nơi cùng tạo job cho một video + kênh: unique index chặn, giờ trả câu «đang xử lý» thay vì văng lỗi.

## Đính chính so với bản rà soát
Bảng `jobs` ĐÃ có unique index theo (video, kênh): `idx_jobs_viral_material_active` (migration `l0a7b8c9d0e1`), chỉ không khai trong model. Không cần migration mới.

## Kiểm chứng đợt 2
- `tests/test_plan261_hardening.py`: 20 test mới, đều qua.
- Test Buffer (`tests/test_buffer*.py`, `tests/test_challenger_m1*.py`): 540 qua; 15 test đỏ trùng khớp với bản chưa sửa (so bằng worktree của HEAD).
- Test processor / Maintenance (11 file): 262 qua. `test_memory_leak_prevention` 1 test đỏ có sẵn (thiếu `app.features.facebook`). `test_cached_source_survives_…` chập chờn theo bộ đệm cài đặt 3 giây — chạy riêng thì bản chưa sửa cũng đỏ 6/6.
- `tests/test_maintenance_media_filter.py` không nạp được từ trước (import `workers.maintenance` không còn).
- ruff sạch trên các file đã sửa.
- CHƯA kiểm trên máy thật: câu hỏi `find_created` gửi tới Buffer dùng đúng các trường đã có ở các câu hỏi khác trong `client.py` (`channelIds`, `status: [scheduled, sent]`, `id text dueAt status`) nhưng chưa gọi thật lần nào. Lần đầu gặp job «chưa rõ» cần xem log.

## Cần chủ bot
- Restart `Maintenance` và `Web_Dashboard` (pm2) để nạp đợt 2.

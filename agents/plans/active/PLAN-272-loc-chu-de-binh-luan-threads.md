# PLAN-272 — Lọc chủ đề trước khi @anlinh bình luận Threads

**Executor:** Claude Code (chủ bot duyệt trực tiếp 27/12/2026) · **Trạng thái:** đang chạy từ 27/12 13:46Z

## Phạm vi
- Bot không bình luận vào bài chính trị, tôn giáo, bệnh tật, tang chế, khó khăn, bạo lực / tai nạn, chuyện buồn gia đình.
- Áp cho bình luận tự soạn (`ai_comment`, `ask_permission`), cả bài mới lẫn bài đang chờ. Không đổi luồng trả lời khách.

## Cách làm
- `comment_topic.py`: cụm từ rõ nghĩa chặn ngay, còn lại hỏi AI. AI lỗi hoặc trả sai khuôn: chưa gửi.
- `runner._comment_on_post`: soát trước khi soạn; bài nhạy cảm lưu `rejected`, không soạn cả lời mời. Bài qua ghi `topic_ok:v1`.
- `worker._screen_comment_topics`: bài chờ chưa có dấu thì soát trước khi mở trình duyệt, tối đa 3 bài mỗi nhịp.

## Proof
- `tests/test_threads_comment_topic.py` 19 ca; mọi file test Threads liên quan: 0 lỗi. Ruff sạch.
- Thử chỉ-đọc trên bài thật qua Gemini: 19 bài Claude từng coi là nhạy cảm chặn 13; 13 bài thường (4 đã gửi, 9 đang chờ) cho qua cả 13. #13393 và #13376 đều bị chặn.
- 6 bài lọt: chuyện nghệ sĩ (#13178, #13885), truyện fan (#13680), giới tính (#13812), than stress + tarot (#13638), suýt va xe (#13949).
- Chưa đo được độ đúng khi Muse trả lời.

## Nạp / rollback
- `pm2 restart Threads_Growth`, rồi đặt `anlinh.comment_replies` = true. Không bật trước khi nạp: tiến trình cũ chưa có bộ lọc.
- Rollback: đặt `comment_replies` = false.

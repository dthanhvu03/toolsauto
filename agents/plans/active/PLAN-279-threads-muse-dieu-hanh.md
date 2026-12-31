# PLAN-279 — Threads_Growth do Muse điều hành

**Executor:** Claude Code (chủ bot duyệt 31/12/2026: «oke em triển khai đi e») · **Trạng thái:** đang chạy thử (`shadow`) từ 04:43Z 31/12, chờ chủ bot quyết chuyển `live`

**Lý do:** chủ bot muốn Muse tự chọn bài, từ khoá, cách nói; không chạy theo luật viết cứng.

## Bước 1 — Sửa 3 lỗi có sẵn
- **59% câu trả lời ghi «chưa xác minh»:** 38/38 câu trong khoảng đọc được (27–31/12) đều đã lên trang @anlinh_08_10. Nguyên nhân: Threads ghi bài cha bằng `reply_to_post_id` (số), code chỉ đọc khoá cũ; tìm lại thì mở trang cá nhân (chỉ có bài gốc), không mở `/replies`. Sửa: đổi mã bài ↔ số để so, tìm ở `/replies`, soát lại các câu «chưa xác minh» trong 7 ngày. Không bao giờ gửi lại.
- **Tin nhắn chờ không trả lời được:** hộp «How message requests work» che nút Accept và bị đọc nhầm thành tin của khách. Sửa: bấm OK trước, bỏ chữ trong hộp thông báo.
- **Link AI Store:** sang trang web (mua qua Zalo, PLAN-278) thay cho bot Telegram.

## Bước 2 — Muse chọn bài theo lô
Mỗi lượt gọi ~10 bài. Muse tự chọn: trả lời hay bỏ, mời gì, có link không, giọng nào. Món AI lấy từ danh mục đang bán, không khoá 3 món. Chỉ viết câu khi còn suất.

## Bước 3 — Muse chọn từ khoá, tự xem lại mỗi tối
Đọc số liệu 7 ngày, chọn từ khoá mới, rút kinh nghiệm cho hôm sau, nhắn Telegram vài dòng.

## Bước 4 — Chạy thử 1 ngày
`growth.director_mode`: `off` / `shadow` (Muse chọn, không đăng) / `live`. Chủ bot xem rồi mới chuyển `live`.

## Giữ trong code
Thao tác trình duyệt, 16 câu/ngày, lọc chủ đề nhạy cảm, kiểm giá và link trước khi gửi, không gửi lại câu đã bấm gửi.

## Proof 31/12
- 1.918 test liên quan đạt (28 test mới ở `tests/test_threads_director.py`, 5 test mới cho xác nhận câu và tin chờ).
- Muse thật, 20 bài thật trong ngày: 2 lượt gọi, 38 giây, đọc đủ 20, chọn 3; viết 3 câu đều qua kiểm. Không đăng.
- Trang tin chờ thật: trước khi bấm OK không thấy Accept, sau khi bấm thì thấy; chỉ đọc đúng tin của khách. Không bấm Accept.
- `growth.director_mode=shadow` đã ghi vào cài đặt.
- Chưa chạy thật: soát lại câu «chưa xác minh» trong worker, tin Telegram 21 giờ (có sau khi restart).

## File
`growth/director.py` (mới), `worker.py`, `browser.py`, `dm.py`, `storage.py`, `config.py`, `content.py`, `evaluator.py`, `conversation.py`, `dm_agent.py`, `notify.py`, `core/settings_catalog.py`. Bảng mới `director_picks` trong `threads_growth.sqlite`; kế hoạch từ khoá ở `storage/db/config/threads_director.json`.

## Lưu ý
- Khách AI Store từ Threads nay vào web rồi sang Zalo nên không còn đếm được bằng mã bot; xem GA theo `utm_campaign=threads_ai_*`.
- `floor_agent.py` không chạy, vẫn giữ link bot cũ.

## Sửa sau lượt chạy thử đầu (31/12, chủ bot duyệt)
Muse đọc 123 bài, chọn 11, viết 8. Ba điểm chưa đạt và cách sửa:
1. **Nói chắc điều không có căn cứ** (2/8 câu: «canh 0h, 12h, 21h», «freeship không còn tự áp»): nêu giờ không có trong bài thì code chặn; các điều khác có một lượt Muse soát riêng. Chưa soát được thì để vòng sau.
2. **Lặp câu** (4/8 hỏi ngân sách): đưa 8 câu gần nhất vào lời dặn; code chặn hỏi ngân sách lặp, trùng 3 từ mở đầu, trùng 6 từ liền nhau. Viết lại tối đa 2 lần.
3. **Không có bài AI Store:** Muse bỏ đúng, từ khoá sai. 60 ngày: cụm dài kiểu «capcut không xuất được video» 2–3% đúng chủ đề, «gemini plus» 81%, «mua capcut pro» 60%. Khi Muse chạy, 2 lượt tìm cụm dài mỗi vòng đổi sang tên món ngắn (`director.SEED_QUERIES`); luật cũ không đọc các bài này. Buổi tối Muse phải giữ ít nhất 4 từ khoá món AI, viết ngắn.
   Đo thật: 10 bài đầu của tên món đều hỏng (5–6 câu trả lời của người khác, 4–5 bài tiếng nước ngoài), nên lượt tìm này cuộn tới khi đủ 10 bài dùng được, tối đa 4 lần cuộn (`search_recent(usable=…)`). Nhật ký nay ghi lý do bỏ bài theo từng từ khoá.
   **CHƯA XONG:** vòng đo 06:38Z, «mua chatgpt plus» đọc 28 bài vẫn 0 bài dùng được (15 tiếng nước ngoài, 13 câu trả lời). Bài món AI đầu tiên Muse chọn (CapCut Pro sắp hết hạn, ai:66) đến từ «capcut pro 7 ngày». Chờ số của 5 tên món còn lại rồi mới chỉnh `SEED_QUERIES`.

Proof: 1.746 test liên quan đạt. Muse viết lại 6 bài cũ, không đăng: 6/6 qua, không còn điều bịa, hỏi ngân sách 1 lần. Restart lần cuối 06:38Z 31/12.

## Rollback
`growth.director_mode=off` về luồng cũ; bước 1 thì revert commit.

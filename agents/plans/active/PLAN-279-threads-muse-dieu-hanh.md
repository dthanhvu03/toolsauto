# PLAN-279 — Threads_Growth do Muse điều hành

**Executor:** Claude Code (chủ bot duyệt 31/12/2026: «oke em triển khai đi e») · **Trạng thái:** xong code, chờ chủ bot `pm2 restart Threads_Growth` để chạy thử 1 ngày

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

## Rollback
`growth.director_mode=off` về luồng cũ; bước 1 thì revert commit.

# PLAN-301: Dọn mã nguồn: gỡ trang quản trị cũ, tên riêng ra ngoài code, chia nhỏ file dài

- Ngày: 02/01/2027 · Người làm: Claude Code (chủ bot giao: «dọn luôn cho sạch, xử lý hết luôn»)
- Trạng thái: ĐANG CHẠY từ 02/01/2027 (chủ bot duyệt)

## Đã làm
1. Gỡ trang quản trị cũ: `apps/admin`, `static/admin`, `static/settings-ui`, toàn bộ template Jinja / HTMX, trang Buffer 3D và các route chỉ trang cũ dùng.
   Link cũ vẫn tự sang màn tương ứng ở `/console`. Nút «Chạy thử» prompt chuyển sang `POST /api/admin/ai-studio/test-run`.
   `sw.js` giờ chỉ xoá bộ nhớ đệm của trang 3D cũ rồi tự gỡ.
2. Bỏ mã affiliate của chủ bot viết sẵn trong `cashback/deals.py`: thiếu `SHOPEE_AFFILIATE_ID` thì báo lỗi, không lấy mã khác thay.
3. Mã và tên trang Facebook trong link bài đăng khai ở `CASHBACK_PAGE_CODES` (`.env`).
4. Chia file, chuyển nguyên văn từng hàm:
   - `store/bot.py` 4.076 dòng → `store/screens/`; `store/db.py` 3.186 → `store/repo/`; `store/messages.py` 3.122 → `store/texts/`.
   - `threads/growth/worker.py` 2.447 → `growth/cycle/`.
   - Nơi khác vẫn gọi qua `store.bot`, `store.db`, `store.messages`, `growth.worker`.

## Việc chỉ trang cũ có, đã gỡ theo (log trang web giữ tới 02/01: không có lệnh ghi nào đi qua trang cũ)
Nhiều Page cho một nguồn video (16 nguồn đều dùng một Page hoặc không có), sửa giờ / caption bài Facebook cũ, intro / outro theo tài khoản Facebook,
mở VNC, dọn video và nén / sao lưu DB bằng nút, xuất CSV và xoá dòng ở trang DB, nhập / xuất file từ khoá cấm (vẫn còn API).

## Kiểm
- So cây cú pháp từng hàm trước và sau khi chia: giống hệt, không thiếu, không thừa.
- Bài thử cho trang HTML cũ đã bỏ; bài kiểm việc thật chuyển sang `/api/admin`.
- 7.324 bài thử đạt (chia 12 phần), ruff và import-linter đạt, mở thử các trang chính của bản mới: đúng mã trả về.
- Bộ nhớ tạm `/dev/shm` từng đầy vì thư mục bài thử cũ: chạy pytest kèm `-o tmp_path_retention_policy=failed`.

Rollback: `git revert` commit này rồi khởi động lại các dịch vụ.

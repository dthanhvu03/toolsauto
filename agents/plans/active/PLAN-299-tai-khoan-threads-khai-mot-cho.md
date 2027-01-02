# PLAN-299: Tài khoản Threads khai ở một file, chốt an toàn theo quyền

- Ngày: 02/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «có em, làm phần Buffer trước rồi làm tiếp Threads đi em»)
- Trạng thái: ĐANG CHẠY từ 02/01/2027 (chủ bot duyệt)

Trước: tên, hồ sơ trình duyệt của hai tài khoản và 20 chốt an toàn ghi thẳng tên tài khoản trong code.
Sau: `storage/db/config/threads_growth_accounts.json` khai đủ từng tài khoản, đọc lúc khởi động; đổi tên / hồ sơ / quyền thì restart Threads_Growth và Web_Dashboard.

- `handle`, `profile`: tên Threads và thư mục trong `storage/profiles`. Thiếu, sai, hoặc trùng tài khoản khác thì bỏ dòng đó.
- `primary`: tài khoản chính, mã `?start=` không đuôi. Không đổi sau khi đã có khách.
- `social`: được viết bài và trò chuyện ngoài bán hàng. Không ai hoặc hơn một tài khoản có quyền thì không ai được.
- `floor`: tài khoản của `floor_agent`, cũng đúng một.
- Các vai cũ (`enabled`, `bots`, hạn mức, `dm`…) giữ nguyên, đọc lại mỗi vòng. Chưa khai hoặc file hỏng lúc khởi động thì không tài khoản nào chạy.

Nạp: thêm phần khai vào file thật TRƯỚC, rồi đưa code và restart Threads_Growth, Web_Dashboard. Code cũ đọc được file mới.

Proof: với file thật, code cũ và mới giống hệt (vai, mã link, địa chỉ, hồ sơ trình duyệt); bài thử Threads đạt.
Rollback: `git revert` commit này; file không cần đổi lại.

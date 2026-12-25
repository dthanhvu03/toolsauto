# PLAN-270 — Màn «🧾 Đơn của shop» trong bot AI Store

**Executor:** Claude Code (chủ bot giao trực tiếp 24/12/2026) · **Trạng thái:** đã nạp 25/12 (00:59Z)

## Phạm vi
- `/admin` → «🧾 Đơn của shop»: đơn của mọi khách, mới trước, 8 đơn mỗi trang; lọc Tất cả / Đã giao / Đang chờ / Hoàn, huỷ.
- Bấm số đơn: khách, giá, mã giảm giá, tiền hoàn, nguồn (có lấy từ kho dự trữ không), mã nguồn, vốn, lời, ghi chú. Có nút xem mọi đơn của khách đó; đơn còn việc có nút sang màn xử lý sẵn có.
- Chỉ đọc. Không hiện nội dung tài khoản đã giao. Chỉ admin mở được.

## Cách làm
- Callback `odl:<nhóm>:<trang>[:<khách>]`, `odv:<đơn>:<nhóm>:<trang>[:<khách>]`.
- `db.sold_orders / sold_order / order_counts`, `db.SoldOrder.profit`: doanh thu − hoàn − giá vốn × món đã giao − khoản chi gắn với đơn, cùng cách tính với báo cáo dòng tiền. Đơn chưa ghi vốn thì báo «chưa ghi vốn», không tính lời.
- Không thêm cột, không đổi dữ liệu.

## Proof
- `tests/test_store_shop_orders.py` 5 đạt; toàn bộ test store + bots_finance 631 đạt; ruff sạch; import-linter 4 kept.
- Bản sao DB thật (chặn mạng): mở 548 màn không lỗi, tin dài nhất 969 ký tự; tổng lời từng đơn của khách = lãi «Từ đầu» của báo cáo (186.258đ); đơn / tiền / kho giữ nguyên.

## Nạp / rollback
- `ta restart store`. Rollback: trả lại code cũ, không có dữ liệu cần dọn.

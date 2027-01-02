# PLAN-296: Tên trên nút, mô tả tiếng Việt, đơn của cùng một khách

- Ngày: 02/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «có em, sửa cả 3 chỗ đó đi em»)
- Trạng thái: ĐANG CHẠY từ 03:35Z 02/01/2027 (chủ bot duyệt)

1. `messages.short_name`: tên nút ≤ 30 ký tự, rút chữ phụ trước, luôn chừa thời hạn («API DeepSeek 100M · 30 ngày»). Trùng tên thì thêm bảo hành. Màn admin, tên đầy đủ trên thẻ và web giữ nguyên.
2. Mô tả tiếng Việt cho #61 Muse 1B, #51 Hotmail Trusted, #240 Autodesk (`repo.translate_description`). Với TP / MITA: nguồn đổi mô tả gốc thì bản dịch tự hết hiệu lực (`desc_src:<id>` giữ bản gốc). Tuno không tự cập nhật mô tả.
3. Đơn mua hộ: «Mọi đơn của khách này» tìm theo tên hoặc số điện thoại; «Khách lẻ» thì ẩn nút.
4. Sửa kèm (lỗi từ PLAN-294): bảo hành viết bằng chữ («BH 10 Ngày», «BH 5 giờ», «BH 1 năm») bị bỏ khỏi tên mà thẻ món không có dòng bảo hành.

Proof: 884 bài store đạt, ruff + import-linter đạt; 144 món đang bán không còn hai nút trùng tên.
Nạp: restart `store-bot store-api`. Rollback: trả code cũ, restart; mô tả gốc nằm ở state `desc_src:<id>`.

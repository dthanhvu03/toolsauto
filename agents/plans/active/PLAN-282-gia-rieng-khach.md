# PLAN-282 — Giá riêng cho một khách, mã giảm giá một món, chặn chuyển nguồn bán lỗ

| | |
|---|---|
| Trạng thái | ĐANG CHẠY từ 31/12/2026 |
| Duyệt | Chủ bot, 31/12/2026: «có em, làm hai phần đó rồi restart luôn đi em»; mã một món: «anh chỉ món claude 500$ thui chứ em» |
| Executor | Claude Code (chủ bot giao trực tiếp) |

## Vấn đề
- Món nhiều nguồn hiện giá của món chính (500$ Claude: TP 220.000đ), nguồn rẻ hơn là FatCat (vốn 165.620đ). Chủ bot muốn bán riêng một khách 175.000đ.
- Đơn trả 175.000đ đang chờ ví FatCat, hoặc bị FatCat từ chối, có thể tự chuyển sang TP vốn 200.000đ: lỗ.
- Mã giảm theo số tiền áp cho mọi món: mã 45k làm 119 món rẻ bán đúng giá vốn.

## Cách làm
1. `switch_source`: bỏ qua nguồn có vốn cao hơn giá khách đã trả. Hết nguồn thì đơn chờ ví / hoàn tiền như cũ.
2. Giá riêng: state `own_price:<khách>:<món>` = giá, một đơn hay đến khi tắt. Chỉ trong bot, không áp cho khoá API. Khách tự thấy giá, không cần mã.
3. Mã giảm giá có thêm `only` (id món). Mã cũ không có trường này = mọi món.
4. Giá đã hứa (giá riêng, mã một món): lấy nguồn có vốn không cao hơn giá đó kể cả khi ví nguồn thiếu (đơn chờ nạp). Các nguồn đó hết hàng thì khách thấy giá bằng vốn nguồn còn lại.

## Vào đâu
- Giá riêng: mở món → 🎁 Giá riêng cho khách, hoặc Quản lý → Khách → 🎁 Giá riêng.
- Mã một món: Khuyến mãi → 🎟 Mã giảm giá → ➕ Tạo mã → 🎯 Chỉ dùng cho một món.

## Nút nhanh cho admin (đang chạy)
Admin bấm món trong danh sách bán (chat riêng) thấy thêm giá vốn từng nguồn và nút: đổi giá, giá riêng, khuyến mãi, nguồn hàng / nhập kho, ẩn món, quản lý món (`_admin_quick`). Khách và nhóm không thấy.

## Rollback
Trả code cũ rồi restart `store-bot store-api`. Trước đó dừng các mã có `only`: code cũ không đọc được trường này.

## Kiểm thử
`tests/test_store_own_price.py` (14) và toàn bộ test AI Store.

# PLAN-292: Mời món giá trị dưới tin giao hàng

- Ngày: 02/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «có em, làm phần gợi ý món giá trị đi em»)
- Trạng thái: ĐANG CHẠY từ 02:34Z 02/01/2027 (chủ bot duyệt)

## Vì sao
30 ngày tới 02/01: món dưới 10.000đ có 64/90 đơn và 64% tiền lãi; món từ 50.000đ chỉ 10 đơn nhưng lãi mỗi đơn cao hơn. Khách đã có sẵn, thiếu đơn lớn.

## Cách làm (`apps/store/upsell.py`)
1. Giao xong món dưới 40.000đ: gắn một nút «💡 Xem thêm: tên · giá» ngay trên tin chứa hàng. Không gửi thêm tin. Bấm thì mở món ở tin mới, tin chứa hàng giữ nguyên.
2. Món được mời: 40.000–200.000đ, còn hàng, lãi từ 3.000đ, nguồn không đang hỏng. Chọn trong 6 món bán chạy nhất 60 ngày, ưu tiên món ví nguồn đủ tiền nhập; cùng một món thì lấy chỗ rẻ nhất.
3. Mỗi khách một lần / 24 giờ, mỗi lần một món khác. Không mời món khách đã mua trong 30 ngày.
4. Lỗi ở phần mời không ảnh hưởng việc giao hàng.
5. Bật / tắt: /admin → ⚙️ Cài đặt → «💡 Tắt mời món giá trị».

## Đo
Mỗi lượt mời là một state `upsell:<đơn>`. Đủ 14 ngày từ lượt đầu, bot tự gửi admin một tin: số lượt mời, số khách bấm, số đơn mua đúng món được mời trong 7 ngày và lãi, số đơn từ 50.000đ trước / sau. Không tính admin.

## Nạp
Restart `store-bot`.

## Rollback
Bấm tắt trong Cài đặt, hoặc trả code cũ và restart.

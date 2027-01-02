# PLAN-291: Món hết hàng thì nguồn khác tự lên thay

- Ngày: 02/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «hàng của nguồn này hết thì mình đẩy nguồn khác lên … hiện tại hàng muse mà các nguồn khác còn á em»)
- Trạng thái: ĐANG CHẠY từ 02:14Z 02/01/2027 (chủ bot duyệt: «cứ viết cơ chế để bot mình thông minh»). 02:19Z mở món đầu tiên: #61 Muse 1B của TP

## Vì sao cơ chế cũ (PLAN-258) không chạy với Muse
Cơ chế cũ giữ nguyên giá bán, chỉ đổi nguồn lấy hàng, và chỉ với món đã ghép. Muse 1B bán 1.500đ, nguồn còn hàng có giá vốn 3.500đ nên không ghép được. Các món Muse của TP đang ẩn từ 22/12 với lý do «đã có Muse 1B của TunoShop».

## Cách làm (`apps/store/standin.py`)
1. Sau mỗi vòng đồng bộ: món đang bán hết hàng đủ 5 phút, không còn món cùng loại nào đang bán → mở món cùng loại rẻ nhất đang ẩn ở nguồn khác, đúng tên, đúng giá, đúng bảo hành của nó.
2. Món cũ có hàng lại đủ 5 phút, hoặc món thay hết hàng → cất món thay. Khách đang chờ trả tiền món thay thì chưa cất.
3. Không mở: món admin tự bấm ẩn; món không có lãi; nguồn tắt hoặc vừa hỏng 2 đơn liên tiếp; ví nguồn không đủ nhập 1 cái; giá quá 3 lần món cũ.
4. Mỗi lần mở / cất báo admin (không kêu). Tin mở có nút «📌 Giữ bán luôn» và «🙈 Ẩn, đừng tự mở».
5. Khách mở thẻ món hết hàng (hoặc nguồn ngừng bán) thấy nút 👉 tới món cùng loại rẻ nhất đang còn. Không có món cùng loại thì mời gói gần dung lượng nhất (`fill.size_gap`, lệch tối đa 5 lần, giá tối đa 3 lần): Muse 30B → 31B; 3B, 4B → 1B. Bot không tự đổi hàng, khách tự chọn.
6. «1 Tỷ token» được hiểu là 1B.

## Nạp
Restart `store-bot store-api`. Khoảng 5–10 phút sau món thay đầu tiên mở.

## Rollback
Trả code cũ, restart; ẩn tay các món có state `standin:*`.

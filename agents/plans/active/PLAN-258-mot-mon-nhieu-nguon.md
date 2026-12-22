# PLAN-258 — Một món, nhiều nguồn: tự lấy nguồn rẻ nhất, nguồn hết thì nguồn khác lên

- Executor: Claude Code (chủ bot giao trực tiếp 22/12/2026)
- Chốt với chủ bot: giá bán giữ giá cũ; lãi tối thiểu ở nguồn dự phòng 2.000đ hoặc 5% (lấy số lớn hơn), đặt riêng
  từng món được; bot gợi ý cặp ghép, chủ bot duyệt (từng cặp hoặc cả lô).
- Trạng thái: code + test xong, chờ commit.

## Cách làm
- `products.fill_for`: món nguồn dự phòng trỏ về món chính, bị ẩn khỏi shop. Món chính giữ giá bán.
- `store_bot/fill.py`: phép tính thuần — lãi tối thiểu, nguồn nào dùng được, chọn nguồn (ví đủ → giá vốn thấp →
  nguồn có mã chống mua trùng → còn nhiều hàng), gợi ý ghép theo tên / số lượng / thời hạn (bảo hành để admin xem).
- `db.buy`: chọn nguồn trong cùng giao dịch trừ tiền; đơn ghi `product_id` = món của nguồn đã lấy (ví, sổ vốn,
  luồng mua có sẵn chạy nguyên), khách / đại lý thấy món chính (`LISTING_SQL`).
- Tồn kho khách thấy = nhiều nhất một nguồn giao được (một đơn chỉ lấy ở một nguồn).
- `switch_source`: nguồn từ chối chắc chắn (không trừ tiền) hoặc ví nguồn thiếu → chuyển đơn sang nguồn kế, khách
  không bị hoàn rồi bắt mua lại. Kết quả không rõ (timeout…) thì KHÔNG đổi nguồn, chờ admin như cũ.
- Bot: Hàng hoá → 🔁 Ghép nguồn (gợi ý, duyệt / bỏ qua / duyệt cả lô); màn món → 🔁 Nguồn dự phòng (gỡ, gắn,
  💵 lãi tối thiểu riêng).
- TP: request_id gồm cả mã món (`aistore-<đơn>-<món>`) để đơn đổi sang món TP khác không bị 409.

## Ngoài phạm vi
- Thanh toán Stars (stars.py) vẫn mua thẳng món FatCat như cũ.
- Không tự ghép món nào: mọi cặp đều qua chủ bot duyệt.

## Proof
- 22/12: `tests/test_store_fill.py` 21 passed (lãi tối thiểu, chọn nguồn rẻ, lãi mỏng không dùng, lãi riêng từng món,
  món chính hết / bị FatCat gỡ vẫn bán qua dự phòng, nguồn từ chối → nguồn khác giao không hoàn tiền, mọi nguồn từ
  chối → hoàn, nguồn tắt, bỏ qua / gỡ cặp, màn admin, khách không mua thẳng món dự phòng, gợi ý ghép trên tên thật).
- Test nguồn hàng 81 passed; test_store_* khác 293 passed; ruff sạch.
- Lỗi có sẵn, không liên quan: 3 test trong test_store_bot.py (trang web công khai, báo ví FatCat), 5 test
  test_threads_growth.py (xếp hạng tìm kiếm Threads).

## Rà soát ngoại lệ (22/12)
Đã sửa:
- Đơn chờ nạp ví nằm yên ở nguồn đã chọn dù nguồn khác đủ ví → `rescue_waiting` chuyển sang nguồn đủ ví (nguồn cũ
  không bị loại vĩnh viễn); có đơn chờ thì đọc lại ví mọi nguồn, không chỉ nguồn đang chờ.
- Dòng «⏳ giao sau ít phút» xét ví của món chính thay vì nguồn sẽ lấy → `Product.fill_supplier/fill_cost`.
- Admin bấm mở bán món dự phòng → bị chặn, nhắc gỡ khỏi món chính trước.
Đã xem, không cần sửa:
- Stars: chỉ một món cấu hình riêng và đang tắt; Stars vẫn mua thẳng FatCat.
- Ghi chú «đổi nguồn» chỉ nằm trong DB, khách không thấy.
- Tắt nguồn → món dự phòng của nguồn đó hết dùng được, món chính tự dùng nguồn còn lại.
- Thống kê «đã bán» tách theo món nguồn (đơn lấy ở dự phòng tính vào món dự phòng) — số tiền / vốn vẫn đúng.
Proof: tests/test_store_fill.py 25 passed; nguồn hàng 60 passed; test_store_bot 138 passed (3 lỗi có sẵn).

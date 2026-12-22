# PLAN-259 — Soát giá lệch trong AI Store

- Executor: Claude Code (chủ bot giao trực tiếp 22/12/2026: «phải có thuật toán để nhận biết» sau vụ Muse 1B 2.700đ
  đắt gần bằng Muse 4B 2.900đ)
- Trạng thái: code + test xong, chờ commit.

## Thuật toán (`store_bot/price_check.py`)
Chỉ xét món đang bán, còn hàng. Xếp theo dòng hàng (chữ chính trong tên) và dung lượng (số lượng 1B / 45K / 100$,
hoặc thời hạn theo ngày; hạn bảo hành không tính). Trong một dòng hàng:
- 🔴 dao: gói lớn rẻ hơn gói nhỏ.
- 🟠 trung: cùng dung lượng mà hiện nhiều dòng.
- 🟡 gan: gói lớn gấp ≥ 2 lần mà gói nhỏ đã ≥ 90% giá gói lớn.
Bot chỉ báo, không tự đổi giá. Báo admin sau lượt đồng bộ khi danh sách lỗi đổi (dấu `price_check_sig`), màn
Hàng hoá → ⚠️ Giá lệch, bấm món để sửa.

## Proof
- 22/12: tests/test_store_price_check.py 4 passed; ghép nguồn 25 passed; nguồn hàng 60 passed; test_store_* khác 293
  passed; test_store_bot 138 passed (3 lỗi có sẵn).
- Dữ liệu thật: bắt đúng Muse 2B 4.400 > 4B 2.900 (dao), Muse 1B TP 2.200 / FatCat 2.700 (trung), Muse 1B 2.700 ~
  4B 2.900 (gan), HMA 7 ngày 20.000 ~ 30 ngày 22.000 (gan).

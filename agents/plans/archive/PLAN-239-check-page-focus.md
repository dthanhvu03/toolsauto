# PLAN-239 — Trang Kiểm tra hoàn tiền: nhanh hơn, gọn chữ, đúng trọng tâm

- Executor: Claude Code (chủ bot 18/12: «bấm kiểm tra link hơi lâu, ui ux chữ nhiều quá lan man, không đúng trọng tâm»)
- Status: DONE — nạp 18/12 11:27Z (chủ bot duyệt)

## Đo
- Trang về 0,36 giây (tên miền); phần chờ là báo giá món mới: AddLiveTag 0,6–2,1 giây / món; món đã kiểm trong 30 phút ≈ tức thì.
- Món không có trong deal / Tết: trước khi báo giá còn dò ~10 trang Flash Sale lần lượt (≈0,19 giây / trang khi hết đệm).

## Đã làm
- Dò Flash Sale các trang cùng lúc. Kết quả trong `<Suspense>`: tiêu đề + ô link hiện ngay, khung chờ «Đang lấy giá…» thay vì cả trang trắng.
- cashback-web /quote trả thêm `image` (ảnh trong dữ liệu Product Data đã đọc, không gọi thêm nguồn).
- Bố cục: bỏ banner + đoạn dẫn khi có kết quả; thẻ: ảnh + tên 2 dòng + giá + sao/bán/shop một dòng → ô «Mua qua bot, được hoàn ≈…» → nhận định giá → nút «Mua có hoàn» → «Mua thẳng (không hoàn)» dạng chữ → mẹo giỏ hàng 1 dòng → «Lưu ý về tiền hoàn» bấm mở. Bỏ khối «Kiểm tra xong thì sao?»; trang trống: 3 bước ngắn.
- Chiều cao trang kết quả (390px): 1.890 → 1.049 px.

## Proof
- 23 test web (channel + search + push) đạt; test báo giá kiểm `image`. tsc sạch.
- Bản sao trỏ dữ liệu thật, chỉ món đã có trong bộ nhớ (không gọi nguồn): món ngoài danh sách, món deal, trang trống — không lỗi trang.

## Rollback
Revert commit, build store-web, restart cashback-web.

## Nạp 18/12
- Backup cashback-before-check-page-20261218T112722Z.sqlite, restart cashback-web, build + restart store-web.
- Tên miền thật: món mới 1,98 giây (trang về 0,55 giây, phần còn lại là báo giá), lần 2: 0,40 giây; có ảnh (cf.shopee.vn), ô hoàn, không còn khối «Kiểm tra xong thì sao?»; /kiem-tra 200.

## Bổ sung 18/12 (ảnh chủ bot trên iPhone)
- Bỏ ô «Tiền hoàn · Bot báo khi mở món» khi chưa có số (món góc Tết): chỉ còn 2 nút «Mua có hoàn» + «Mua thẳng (không hoàn)» cùng cỡ.
- Lưu ý giỏ hàng thành khung nổi bật (xoá món khỏi giỏ → mở link bot → thêm lại). Nạp: build + restart store-web; tên miền thật đúng.
- 18/12 (ảnh chủ bot: «khi bấm kiểm tra được cái gì»): món góc Tết chưa có số hoàn → báo giá trực tiếp (giữ ảnh / sao / nhận định; giá mới cao hơn > 2% thì bỏ nhận định). Tên miền thật: áo khoác KTNstore 199.000đ → «được hoàn ≈6.908đ».

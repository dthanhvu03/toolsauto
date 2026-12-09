# PLAN-208 — Trang chủ: lý do để người lạ dám dùng bot

Executor: Claude Code (vận hành tăng trưởng Cashbot, ADR-067). Ngày 09/12/2026.

## Vì sao
Chủ bot chuyển nhận xét về web lúc 06:52 ngày 09/12: thiếu bằng chứng thật, không rõ hoàn bao nhiêu và khi nào rút được,
không có ví dụ, không có 12.12, mục Flash ghi «02:00» khó hiểu và toàn món 1.000đ nhìn như mồi câu.

## Đối chiếu với web thật
- Đúng: 1 (không có số liệu), 2 (không ghi % hay mức rút), 3 (không có ví dụ), 4 phần 12.12 và Flash.
- Không đúng: 5. Web đã có 11 nút danh mục và sắp xếp giảm / hoàn / giá / bán chạy.
- Mã giảm giá: không đưa lên web. `voucher_posts` đang lưu chữ trong tên sản phẩm làm mã (BAMBOO, 750ML, 1500W, RAMA…),
  nên đưa lên sẽ là thông tin sai. Đây là lỗi phần đọc mã của bot (backend), cần người phụ trách bot xử lý.
- Son DAZZLE ME: 09:21 sáng 09/12 web ghi 53.000đ, hoàn ~3.538đ, khớp kho deal. Số hoàn theo hoa hồng mỗi lượt quét.

## Scope (chỉ web)
1. `store_bot/site/proof.py`: đọc DB Cashbot chỉ đọc (người dùng, link, đơn ghi nhận, tiền đã chuyển `paid_confirmed`,
   mức rút `wallet_min_withdraw_vnd`), giữ 10 phút.
2. Trang chủ: ví dụ hoàn thật (món hoàn nhiều nhất), khoảng % hoàn, «Rút từ X», dải số liệu, banner sale đôi
   (ngày = tháng, báo trước 3 ngày, đếm ngược đến 0:00).
3. Dải Flash: tiêu đề «Flash Sale đang diễn ra»; xếp theo số tiền tiết kiệm.
4. Trang TikTok: «Ví có từ X là rút».
5. (chủ bot 09/12: «số liệu quan trọng mà làm nhỏ, không có gì hết») Làm lại hero: số liệu nằm ngay dưới tiêu đề,
   3 ô số to có biểu tượng + ô «đã chuyển về tài khoản khách» nổi bật cả hàng, đếm lên khi hiện, chấm «số thật từ bot»;
   thẻ ví dụ có ảnh món và ô «Hoàn về ví». Máy tính: chữ + số bên trái, ô dán link + ví dụ trong khung bên phải.
   Thêm 4 biểu tượng Lucide (users-round, link-2, package-check, hand-coins).

6. (nhận xét lần 2, 09/12) Mục «Mã giảm Facebook · Instagram kèm link» theo đúng chữ bot đang báo (HUONGDAN, FB_VOUCHER_HINT:
   FB 24% / IG 22%, lượt 0h/9h/15h/20h, trễ 30–40 giây). Deal mặc định xếp «Hoàn nhiều nhất» (cáp 1.000đ hoàn 93đ không đứng đầu).
   Đồng hồ đếm ngược: không hỏng, kiểm Playwright trên web thật 09/12 ~11:00 VN (62:03:42 / 02:03:42); người nhận xét đọc không chạy JS.

7. (nhận xét lần 3) Danh mục máy tính xuống dòng, điện thoại mờ mép phải báo còn mục; banner «còn hơn N ngày» theo giờ thật
   (hôm trước ngày sale: «mở lúc 0:00 đêm nay»); lưới hiện 12 món + «Xem thêm N món»; bỏ món trùng tên (TopGia); mở sẵn
   2 câu FAQ phí / tiền hoàn từ đâu; nút mục mã đổi «Lấy mã: dán link ở ô đầu trang» và đưa con trỏ vào ô dán; ô
   «đã chuyển về tài khoản khách» lên đầu dải số. Kiểm web thật 09/12 (Playwright 390px): 12 món → Xem thêm 29 → 41, FAQ mở 2, nút mã focus ô dán, không lỗi JS.

## Triển khai an toàn
Template mới tên `ui/home208.html`, `ui/tiktok208.html` để web đang chạy giữ bản cũ đến khi restart store-api.
Restart 01:59Z 09/12 đã chạy bản `home208`. Bản kế tiếp (mục 6) dùng lại `home.html`/`tiktok.html`; restart lần sau xong thì xoá `home208.html`, `tiktok208.html`.

## Kết quả
- Test: `tests/test_store_site_proof.py` (5 bài); 65 test site qua.
- Bản thử trên máy (dữ liệu chép từ DB thật): điện thoại + máy tính đúng bố cục, không lỗi JS.

# PLAN-290: Đăng nhập web bằng app Telegram (mở app / quét QR)

- Ngày: 02/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «oke vậy theo hướng em đi»)
- Trạng thái: ĐANG CHẠY từ 01:33Z 02/01/2027 (chủ bot duyệt). Còn: thử bằng app Telegram thật trên iPhone / Android.

## Vì sao
Nút cũ bật cửa sổ của Telegram; khách chưa đăng nhập Telegram ở trình duyệt đó phải gõ số điện thoại, trình duyệt chặn cửa sổ thì kẹt.

## Cách làm
1. Web xin yêu cầu → hiện một số 2 chữ số và link `t.me/<bot>?start=dn_<mã>`. Điện thoại: nút «Mở Telegram». Máy tính: mã QR.
2. Bot hỏi «web đang hiện số nào», ba số để chọn + «Không phải tôi». Đúng số thì web tự vào ví; sai số hoặc từ chối thì huỷ luôn.
3. Web hỏi lại 2 giây một lần, quay lại từ Telegram thì hỏi ngay. Mã mời (PLAN-288) vẫn gắn như các cách đăng nhập khác.
4. «Cách khác» mới tải nút chính thức của Telegram (gõ số điện thoại). Zalo và Google giữ nguyên.

## An toàn
- Link / QR chỉ chứa mã để bot hỏi. Khoá đổi ra phiên nằm ở cookie httpOnly của trình duyệt đã bấm. DB (`web_tg_logins`) chỉ lưu bản băm.
- Mã sống 5 phút, mở một phiên, gắn với người mở link đầu tiên. Đồng ý rồi thì có 10 phút (tính từ lúc xin) để quay lại web.
- Chỉ app Telegram thật duyệt được; phiên web không tự duyệt. Xin mã tối đa 20 lượt / phút / IP.
- Sau khi vào, tin bot có nút «Không phải tôi, đăng xuất web» (thu hồi mọi phiên web của khách đó).

## Kiểm
1.562 bài cashback đạt, ruff, import-linter, tsc, build đạt. Trình duyệt thật với dữ liệu giả: điện thoại, máy tính (QR khớp link), tải lại trang, sai số, huỷ, đăng xuất từ bot; rộng 320 / 390 / 820 / 1280 không tràn.
Chưa thử: app Telegram thật trên iPhone / Android, và app Mộc Deal đã cài trên iPhone.

## Nạp
1. Build `apps/web`; restart `cashback-web` trước (tạo bảng), rồi `cashback-bot`, `store-web`. `cashback-zalo` dùng chung lõi, restart cùng lượt.
2. Thử qua tên miền thật: POST `/api/tai-khoan/telegram` {step: start}.

## Rollback
Trả code cũ, build, restart. Bảng `web_tg_logins` để lại không ảnh hưởng.

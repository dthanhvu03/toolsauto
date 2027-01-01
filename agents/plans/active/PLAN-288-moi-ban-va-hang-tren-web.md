# PLAN-288: «Mời bạn», «Hạng của tôi» trên web và bản nháp điều khoản V6

- Ngày: 01/01/2027 · Người làm: Claude Code (chủ bot giao trực tiếp: «có em, làm hết luôn đi em»)
- Trạng thái: ĐANG CHẠY từ 18:07Z 01/01/2027 (chủ bot duyệt). Chờ chủ bot công bố điều khoản V6 và thử link mời bằng tài khoản thật.

## Vì sao
Điều khoản V5 có mục 🤝 Mời bạn và 🏅 Hạng thành viên nhưng web không có trang nào; mời bạn chỉ chạy qua Telegram / Zalo. Từ 05/11/2026 có 6 mã mời, 0 người được mời.

## Đã làm
1. **`/vi/moi-ban`:** link mời dạng web, chép / chia sẻ, số người đã mời, thưởng đang chờ / đã vào ví, ô nhập mã cho khách mới.
2. **`/vi/hang`:** hạng hiện tại, còn thiếu bao nhiêu, điều kiện ba hạng. Không hiện tỷ lệ chia (số nội bộ).
3. **Trang đón `/vi/moi?ma=<MÃ>`:** trình duyệt nhớ mã 30 ngày (cookie `md_moi`), đăng nhập ở bất kỳ trang nào cũng gắn. Mã để ở tham số nên GA không nhận. Khách đã đăng nhập thì bấm «Nhận lời mời».
4. **Lõi:** `service.accept_invite` dùng chung bot + web; luật gắn mã vẫn ở `referral.attach` (không đổi luật, mức thưởng, sổ ví). Gắn mã lỗi không chặn đăng nhập.
5. Bot Telegram / Zalo: trang 🤝 Mời bạn thêm dòng link web.
6. Điều khoản trên web: `/hang`, `/moiban` thành link.
7. **Mẫu điều khoản V6** (`terms_content.py`): thêm cách mời qua web (nhớ 30 ngày, tính link mở sau cùng), nhắc tài khoản Google, bỏ câu giữ hạng Vàng tới 31/12/2026 đã hết hạn. Không đổi cách tính, mức thưởng, điều kiện rút.

## Thử
- Test cashback đạt; có test mới trong `tests/test_cashback_web_wallet.py`.
- Trình duyệt thật + kênh web dữ liệu giả: gắn mã lúc đăng nhập ở trang khác, nhập tay, mã sai, link của chính mình, mời chéo, khổ 320 / 390 / 820 / 1280.
- Cloudflare: GET `/vi/moi`, `/vi/moi-ban`, `/vi/hang` không bị chặn (404 của Next, chưa có trang). Sau khi lên phải thử lại qua tên miền thật, cả POST `/api/tai-khoan/vi/moi-ban`.

## Nạp
1. `cd apps/web && npm run build`; restart `cashback-web`, `store-web`.
2. Restart `cashback-bot`, `cashback-zalo` (dòng link web và nút tạo bản nháp V6).
3. Chủ bot: /admin → Điều khoản → «📝 Tạo bản nháp V6 từ mẫu» → đọc → công bố. Công bố xong khách phải đồng ý lại mới rút được tiền.

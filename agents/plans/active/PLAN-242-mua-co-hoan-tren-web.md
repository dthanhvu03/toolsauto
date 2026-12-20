# PLAN-242 — «Mua có hoàn» ngay trên web, không qua bot

- Executor: Claude Code · Chủ bot giao trực tiếp 20/12/2026: khách đã đăng nhập web thì tạo link trên web, không cần bot; chưa đăng nhập thì hiện đăng nhập Google hoặc Telegram.
- Liên quan: PLAN-234 (web), PLAN-235 (ví web)

## Làm gì
- `web/components/CashbackLink.tsx` + `CashbackSheet.tsx` (ở layout): mọi nút «Mua có hoàn» (deal, danh mục, /tet, TikTok, Flash Sale, /deal, /kiem-tra, hộp mã giảm) mở tờ trượt tại chỗ. Đã đăng nhập → POST /api/tai-khoan/bot tạo link ngay; 401 → nút Google / Telegram, đăng nhập xong tự tạo tiếp link món đó. Không có JavaScript → /vi?link=….
- `cashback_bot/web_channel.py`: thẻ lõi làm nền (link TikTok, mẫu rẻ hơn) trả thẳng về trang và ghi 'sent' (trước đây đi vào tin Telegram / mục Thông báo); thao tác bot chạy ở luồng riêng để khách khác không phải đợi.
- Sửa chữ «link bot / qua bot» ở các trang mua. Giữ bot cho AI Store, nhắc Flash Sale, hỗ trợ / khiếu nại, tra cứu.
- Không đổi luật tiền, service.py, DB.

## Proof (bản thử tách biệt: DB trống, nguồn giả, chặn mạng ngoài)
- pytest web_channel 16, tiktok 22, zalo 34, bot 45 passed; tsc, ruff sạch; next build OK.
- Playwright 390px: chưa đăng nhập → tờ đăng nhập → (Google giả) → link TikTok tại chỗ; Shopee → chọn mã FB → link có sub_id; /kiem-tra link rút gọn → link, không còn link t.me; mất phiên → đăng nhập lại; 0 lỗi trang.
- Chưa thử: nút Google / Telegram thật trong tờ, RioHub thật.

## Trạng thái: ĐÃ NẠP 20/12 03:06Z (chủ bot duyệt), commit 2c15bae7; chờ chủ bot thử đăng nhập thật
- Nạp: sao lưu DB → restart cashback-web → build + restart store-web. Quay lại: git revert + làm lại ba bước.

## Gộp còn một nút mua (chủ bot 20/12: «có hoàn trên web rồi thì hiện 2 nút là vô nghĩa»)
- Món có hoàn: chỉ «Mua có hoàn ≈X» (bấm ảnh cũng vậy ở /tet, danh mục, TikTok, Flash Sale); món không hoàn: «Mua trên Shopee / TikTok». Thay quyết định 18/12 «mua thẳng là nút chính».
- Khách không muốn đăng nhập, hoặc không tạo được link: dòng nhỏ «Mua luôn, không nhận hoàn tiền» trong tờ (link affiliate của shop).
- `BuyLink` trong `CashbackLink.tsx` dùng chung. Proof: tsc sạch, build OK; bản thử 390px: 5 trang, mỗi thẻ đúng 1 nút, trang món + thanh đáy đúng, 0 lỗi trang. Nạp 20/12 (chủ bot duyệt): build + restart store-web.

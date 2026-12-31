# PLAN-283: Link TikTok mở thẳng app

- Trạng thái: đã nạp 31/12 10:45Z, công tắc đang TẮT, chưa thử với RioHub thật · Ngày: 31/12/2026
- Executor: Claude Code (chủ bot giao thẳng, kèm thông báo RioHub có «Link mở thẳng app TikTok»)

## Vì sao
Khách bấm link TikTok bị đưa qua web rồi bị đòi đăng nhập, dễ bỏ ngang.

## Cách làm
- RioHub `POST /general-links` trả `deep_link` (snssdk…). Link này KHÔNG mang sub_id: mã khách gắn vào `o_event_id`; đơn về có `sub_id = open_api_san`, mã khách ở `trace_id`, `trace_type = GENERAL`.
- `riohub_client.parse_order` đọc `trace_id` cho đơn GENERAL. Thiếu bước này thì đơn không khớp khách nào.
- Bot tạo link như cũ, hỏi thêm deep link (chờ tối đa 8 giây mỗi tên miền), nhớ ở `bot_state` `tt_app:<sub_id>`. `link_requests.affiliate_url` vẫn là link thường. Lỗi hay thiếu quyền → khách nhận link thường.
- Khách nhận `chondogiadung.id.vn/tiktok/mua/<sub_id>` (đường `/tiktok/mo/` bị luật Cloudflare chặn 403; mã khách 8 ký tự, mã món từ 10 số nên không lẫn) (Telegram, Zalo, web, tin nhắc): điện thoại thì mở app + nút link thường, máy tính thì sang link thường.
- Công tắc: /admin → 🎵 TikTok Shop → ⚙️ Ai dùng được → 📲 Mở app (tắt · chỉ admin · mọi khách). Mặc định tắt. Không đổi schema.

## Còn lại
1. ~~Nạp~~ xong 31/12 10:45Z (store-web, cashback-bot, cashback-zalo, cashback-web); link khách qua tên miền thật trả 302 sang link thường, đúng khi công tắc tắt.
2. Bật «chỉ admin thử», chủ bot dán một link TikTok, bấm thử trong Telegram và Zalo trên điện thoại. Không ra trang mở app → kênh chưa cấp quyền: riohub.vn/tiktok-shop/connection → «Thêm kênh TikTok», bật hết quyền.
3. Đặt một đơn thử nhỏ, chờ đồng bộ (2 giờ / lượt) thấy đơn về đúng tài khoản admin RỒI MỚI bật cho mọi khách.
4. Nút «Mua trên TikTok» trên web (`/tiktok/mua/<id>`, link của shop, không gắn khách) làm sau khi bước 3 đạt.

## Proof
- `tests/test_cashback_tiktok_app.py` 11 bài; toàn bộ test cashback / web 2.745 bài đạt; `tsc` sạch; chạy thử route với dữ liệu giả 8 trường hợp.
- Nguồn: https://riohub.vn/tiktok-shop-developer (đọc 31/12/2026).

## Rollback
Công tắc về «Tắt»: link mới như cũ, trang đã gửi chuyển sang link thường. Giữ phần đọc `trace_id` để đơn đã đặt vẫn về đúng khách.

# PLAN-237 — Thông báo đẩy cho ví web

- Executor: Claude Code (chủ bot giao trực tiếp 18/12: «làm luôn phần thông báo đẩy»)
- Status: CODE XONG — chờ chủ bot duyệt nạp
- Liên quan: PLAN-235 (ví web), PLAN-236 (web như app)

## Vấn đề
Khách đăng nhập web bằng Google không có Telegram / Zalo: tin bot xếp cho họ (đơn ghi nhận, tiền vào ví, rút tiền…)
nằm chờ trong `admin_notifications` (audience customer) tới khi họ mở /vi. Khách Telegram / Zalo đã nhận trong app.

## Scope (giai đoạn 1)
- Khách Google bật «Thông báo» trên trang Ví → trình duyệt đăng ký Web Push (VAPID).
- cashback-web có luồng gửi: tin khách của khách Google có đăng ký → gửi đẩy (tiêu đề + chữ thường, bấm mở /vi).
  Tin vẫn hiện trong «Thông báo mới» ở /vi như cũ (gửi đẩy không đánh dấu đã đọc). Mỗi tin đẩy một lần
  (`web_push_sent`); chỉ tin trong 3 ngày; đăng ký hỏng (404 / 410) thì tắt.
- iPhone: chỉ nhận được khi đã cài app (iOS 16.4+) — trang Ví nói rõ, chỉ cách cài.
- Cờ `WEB_PUSH_ENABLED`; khoá VAPID trong .env (riêng tư không in). Bảng mới additive.
- Thư viện: pywebpush 2.3.0 + py-vapid 1.9.6 + http-ece 1.2.3 (hợp cryptography 46.0.5 đang dùng, cài --no-deps).

## Ngoài scope (sau)
Báo giảm giá món đã xem cho khách chưa đăng nhập; đẩy cho khách Telegram / Zalo (đã có tin trong app).

## Rollback
`WEB_PUSH_ENABLED=0` + restart cashback-web (ngừng gửi, nút bật ẩn). Bảng mới để nguyên.

## Đã làm (18/12, chưa nạp)
- `cashback_bot/web_push.py`: bảng `web_push_subscriptions` + `web_push_sent` (additive), chỉ nhận địa chỉ của máy chủ đẩy quen
  (FCM, Mozilla, Apple, Windows; https), tối đa 5 máy / khách, `PushSender.run_once` (404/410 → tắt đăng ký).
- `cashback_bot/web_channel.py`: `WebConfig.push_*` (WEB_PUSH_ENABLED / _PUBLIC_KEY / _PRIVATE_KEY / _SUBJECT, mặc định
  https://chondogiadung.id.vn), `/me.push_key` (chỉ khách Google), POST `/push/subscribe` `/push/unsubscribe`, luồng nền
  gửi mỗi 30 giây (lỗi chỉ ghi log).
- Web: `app/api/tai-khoan/thong-bao` (cùng trang + phiên), `components/PushToggle.tsx` ở /vi (bật / tắt; đã chặn →
  chỉ mở quyền; iPhone chưa cài → chỉ cài app trước), `public/sw.js` nhận `push` + `notificationclick` (mở /vi).
- requirements.txt ghim 3 thư viện (phụ thuộc aiohttp / requests / cryptography 46 đã có sẵn).

## Proof
- `tests/test_cashback_web_push.py` 5 test + `tests/test_cashback_web_channel.py` 15 test: 20 passed.
- Cả bộ tests/test_cashback*.py: 1318 passed, 55 failed — HEAD (worktree) cũng đúng 55 lỗi đó (1313 passed): lỗi có sẵn.
- pywebpush 2.3.0 thật + khoá VAPID tạo mới, chặn requests.post: mã hoá aes128gcm, header `vapid`, TTL đúng.
- Thử trọn trên bản sao (kênh web thật DB tạm :8193 chặn mạng ngoài, Next :3100, Chromium 390px): nút «Bật thông báo»
  → lưu đăng ký → xếp tin đơn → gửi (giả) `{"title":"🎉 Đơn đã ghi nhận","body":"Áo polo · hoàn 12.000đ","url":"/vi"}`
  → `sw.js` nhận đẩy qua CDP hiện thông báo đúng tiêu đề / nội dung / icon → Tắt → đăng ký bị tắt. Không lỗi trang.
- Khoá VAPID đã tạo sẵn (file riêng tư trong scratchpad, quyền 600), chưa đưa vào .env.

## Nạp (cần chủ bot duyệt)
1. `.venv/bin/pip install --no-deps pywebpush==2.3.0 py-vapid==1.9.6 http-ece==1.2.3`
2. Thêm WEB_PUSH_ENABLED=1 + 2 khoá VAPID vào .env. 3. Backup data/cashback.sqlite. 4. Restart cashback-web.
5. Build + restart store-web. 6. Kiểm /vi trên tên miền thật. Bot Telegram / Zalo không cần restart.

## Rà soát 18/12 (chủ bot nhờ rà thay đổi web)
- Lỗi: đăng xuất không tắt thông báo của máy → máy dùng chung vẫn nhận tin ví người vừa thoát. Sửa: LogoutButton tắt
  đăng ký đẩy (POST thong-bao off + unsubscribe) trước khi đăng xuất. Thử trên bản sao: sau đăng xuất `disabled_reason=user`.
- sw.js notificationclick: chỉ dùng tab đã do sw.js quản lý (focus rồi navigate, lỗi thì mở cửa sổ mới).
- /push/subscribe, /push/unsubscribe: thân JSON hỏng / không phải object → 400 (trước là 500). Test mới, 24 passed.

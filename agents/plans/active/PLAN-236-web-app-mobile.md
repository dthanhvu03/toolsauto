# PLAN-236 — Web cài như app + giao diện app trên điện thoại

- Executor: Claude Code (chủ bot giao trực tiếp 18/12, ADR-067 vận hành tăng trưởng)
- Status: DONE 18/12 (giao diện app + cài như app chạy trên tên miền thật)
- Liên quan: PLAN-234 (web Next.js), PLAN-235 (ví web)

## Yêu cầu chủ bot (18/12)
«Làm web app bằng Next.js, đa số người dùng bằng điện thoại, ưu tiên trải nghiệm UI/UX.» Chọn: cài như app (PWA) +
giao diện app. Tab đáy: «em tự chọn theo GA».

## Chọn tab đáy
GA4 không đọc được từ máy chủ (chưa có quyền Data API); sổ bot chỉ ghi nguồn «web» chung. Chọn theo luồng khách:
**Deal · Mã giảm · Kiểm tra · Ví** (bốn việc khách làm trên điện thoại); AI Store, Hoàn tiền, Tra cứu đơn, Flash,
TikTok, Tết, Vì sao tin được vào nút «Thêm» trên đầu. Xem lại khi chủ bot gửi số liệu GA (Trang và màn hình).

## Scope
1. Khung app trên điện thoại (≤760px): thanh trên gọn (logo + «Thêm»), tab đáy cố định có safe-area, trang chi tiết
   (deal / AI Store) ẩn tab đáy, giữ thanh mua, thêm nút quay lại. Máy tính giữ menu như cũ.
2. PWA: manifest (`/manifest.webmanifest`), icon (`/icon.svg`, `/apple-icon.png`, `/pwa/*`), service worker
   (`/sw.js`: chỉ đệm file tĩnh `_next/static` + trang ngoại tuyến; HTML / API luôn lấy mạng, không đệm giá),
   gợi ý cài (Android: nút cài; iPhone: hướng dẫn Chia sẻ → Thêm vào MH chính), tắt được, nhớ 30 ngày.
3. Sửa lặt vặt điện thoại thấy khi rà: ô nhập trang Mã giảm lệch icon; vùng bấm ≥44px; không phóng to khi gõ (16px).

## Ngoài scope
Không đổi nội dung / giá / API; không thêm thông báo đẩy; không đụng bot.

## Cần chủ bot
WAF «Website - Block paths outside allowlist»: thêm `/manifest.webmanifest`, `/sw.js`, `/apple-icon.png`, `/pwa/`.
Chưa thêm thì khung app + tab đáy vẫn chạy, chỉ phần «cài như app» chưa có.

## Rollback
Build lại commit trước + restart store-web. Service worker có `/sw.js` tự gỡ: đổi thành bản `self.registration.unregister()`.

## Proof (18/12, bản thử 127.0.0.1:3100, dữ liệu web thật chỉ đọc)
- Điện thoại 390px: thanh trên 56px (logo + «Thêm»), tab đáy Deal · Mã giảm · Kiểm tra · Ví đúng mục đang mở, bấm tab
  chuyển trang được; tờ «Thêm» 7 mục + cách cài theo máy; trang deal có nút quay lại, ẩn tab đáy, giữ thanh mua.
- iPhone (UA Safari): thẻ «Cài … như app / Chia sẻ → Thêm vào MH chính» hiện từ trang thứ 2, bấm × thì không hiện lại.
- Ô nhập đang gõ: tab đáy và thẻ cài ẩn. Ô nhập trang Mã giảm hết lệch icon.
- Chrome CDP `Page.getInstallabilityErrors` = [] ; manifest không lỗi; /manifest.webmanifest, /sw.js, /icon.svg,
  /apple-icon.png, /pwa/* đều 200. Không lỗi console. Máy tính 1280px: không có tab đáy / nút Thêm, menu như cũ.
- Nạp 18/12: build + restart store-web. Tên miền thật: các trang 200, tab đáy / tờ Thêm / quay lại đúng trên 390px, máy
  tính không đổi. `/manifest.webmanifest`, `/sw.js`, `/apple-icon.png`, `/pwa/*` → 403 do WAF (chờ chủ bot thêm);
  `/icon.svg` 200. Lỗi console duy nhất: tải /sw.js 403 (hết khi thêm WAF).
- Chủ bot thêm WAF 18/12. Kiểm lại tên miền thật: manifest / sw.js / apple-icon / pwa/* 200; service worker active;
  Chrome `getInstallabilityErrors` = [], manifest không lỗi; cache `cdgd-static-v1`; tắt mạng → trang «Mất kết nối»;
  /sw.js no-store (cập nhật được ngay). Không lỗi console.

## Phần 2 — dễ cài hơn (chủ bot duyệt 18/12: «làm 3 việc đó»)
1. Trong Zalo / Facebook / Instagram / Threads / TikTok (trình duyệt trong app): nút «Mở» sang Chrome (Android,
   `intent://…;package=com.android.chrome;S.browser_fallback_url`) hoặc Safari (iOS 17+, `x-safari-https://`), kèm
   `?cai=1` để sang trình duyệt là nhắc cài ngay; app chặn thì còn hướng dẫn «⋯ → Mở bằng trình duyệt».
2. Thẻ gợi ý hiện từ trang đầu sau 3,5 giây (trước: từ trang thứ 2); khung «Cài app để mở ví nhanh» trên trang Ví.
   Chrome Android vẫn tự quyết lúc nào phát sự kiện cài.
3. iPhone (Safari, Chrome iOS, iPad): «Cách cài» mở hướng dẫn 3 bước có hình + mũi tên nhấp nháy chỉ vào nút Chia sẻ
   (dưới với Safari iPhone, trên với iPad / Chrome iOS).
- GA: `app_install_click`, `app_installed`, `app_open_browser_click` (os), `app_ios_guide_open`.
- Proof (bản thử 3100): iPhone Safari → thẻ sau 4 giây «Cách cài» → hướng dẫn mở / đóng; Zalo Android → bấm «Mở» đi
  `intent://…/kiem-tra?cai=1`; Zalo iPhone → `x-safari-…/kiem-tra?cai=1`. Không lỗi trang. tsc ok.
- Nạp phần 2 18/12: build + restart store-web; tên miền thật đúng cả 3 kịch bản (iPhone «Cách cài» → hướng dẫn;
  Zalo Android → `intent://chondogiadung.id.vn/kiem-tra?cai=1`; Zalo iPhone → `x-safari-https://…?cai=1`), không lỗi.
  Chờ chủ bot thử thật trong Zalo.

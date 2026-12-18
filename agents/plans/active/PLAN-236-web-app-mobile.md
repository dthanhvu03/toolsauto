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

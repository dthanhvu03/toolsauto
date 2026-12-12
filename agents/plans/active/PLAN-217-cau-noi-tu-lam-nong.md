# PLAN-217 — Cầu nối Shopee tự làm nóng lại sau lỗi

- Executor: Claude Code (chủ bot bảo «vá đi» 12/12)
- Trạng thái: đang làm

## Vấn đề
Rút gọn link (`s.shopee.vn`) quá giờ liên tục: 10/12 20:07 → 11/12 (66 lần), lại từ 12/12 00:42 VN.
Bot chờ 6 giây rồi lùi về an_redir.

Nguyên nhân (đọc `scripts/shopee_bridge/browser.mjs`):
- Lượt bị quá giờ → `cancel()` đóng cả context trình duyệt, xoá trang portal, `ready=false`.
- Lượt sau phải mở trình duyệt + vào `affiliate.shopee.vn` + chờ ổn định 2,5–4s → hơn 6s → lại quá giờ → lại đóng context.
- Vòng lặp không tự thoát. Chỉ lúc khởi động mới có `prepare(45000)` ngoài hạn chờ của người gọi.

## Scope
- `browser.mjs`: thêm `warm(job)` = giống `prepare` nhưng chạy qua `owned()` với job của hàng đợi; xong thì `ready=true`.
- `server.mjs`: sau mỗi request (trừ /health), nếu `backend.ready === false` thì xếp một lượt `warm` vào **cùng hàng đợi** (45s), mỗi 60s tối đa một lượt, không chồng.
- Không có hẹn giờ chạy nền: không request thì không gọi Shopee.
- Test node cho cả hai.

## Ngoài scope
- Không đổi timeout 6s của bot / web.
- Không đổi luồng cookie, đăng nhập.

## Proof
- `node --test` trong scripts/shopee_bridge: 50 pass (thêm 3 test: warm xếp hàng một lần với hạn 45s và giới hạn 60s; không warm khi ready/health/backend cũ; warm sau timeout mở lại + ổn định portal, quote sau đó không phải ổn định lại).
- Chờ chủ bot restart shopee-mcp (pm2) để nạp code; sau đó xem log bot: lượt lỗi đầu có thể vẫn quá giờ, lượt kế tiếp (sau ~30s nghỉ của bot) phải OK.
- 12/12 vẫn lỗi 07:55/08:08/08:49 VN sau bản warm → thêm log bridge (commit b4b134f5): 1 dòng/lượt lỗi, chậm >2s, warm/prepare; chỉ tên bước + ms + mã lỗi. 51 test pass. Restart 08:54 VN: prepare nguội 15,0s (context 2,1s, goto 1s, networkidle hết 8s, settle 3,9s).
- Chờ lần lỗi kế tiếp để đọc dòng `op=shortlink … FAIL` / `op=warm` trong ~/.pm2/logs/shopee-mcp-error.log.

## Chẩn đoán lỗi còn lại (log 12/12 04:10–04:13Z)
- 3 lần shortlink FAIL, mỗi lần ngay sau một lượt `op=vouchers`. Dòng log: `navigate_start` → `network_idle` ~3–5 giây → `settle` → `abort` ở giây 6 (timeout bot 6 giây).
- Nguyên nhân: `getShopVouchersRaw` (gói npm cũ, `captureAll` → `getPage()`) dùng trang mở đầu tiên của context, mà `browser.mjs` cũng nhận chính trang đó làm trang portal. Mỗi lượt lấy voucher chuyển trang portal sang `shopee.vn/shop/…`, nên shortlink kế tiếp phải mở lại portal (~6–7 giây) và quá 6 giây.
- Hướng vá (chờ chủ bot duyệt): cho voucher chạy trên trang riêng, không dùng chung trang portal.
- Vá (chủ bot duyệt 12/12 «có em»): voucher shop đọc trên tab mua hàng bằng `captureShopVouchers` (buyer-read.mjs), không gọi `getShopVouchersRaw` của gói npm nữa; tab portal giữ nguyên thiết kế PLAN-177 (nhận tab có sẵn). index.mjs không nạp `actions.js` của gói nữa. `node --test` 56 pass (thêm: voucher mở đúng /shop/<id> trên tab mua, antibot → auth_required; tab portal không bị chuyển trang, link kế tiếp không phải chờ portal lại). Restart 04:34Z.

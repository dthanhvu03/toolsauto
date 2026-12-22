# PLAN-260 — Đo khách thật trên GA, nối UTM sang bot AI Store

- Executor: Claude Code (chủ bot giao 22/12/2026: «ok làm phần đo khách thật GA với UTM đi em»; quyền vận hành bot: ADR-067 / PLAN-172)
- Trạng thái: ĐANG LÀM

## Vì sao
Sáng 22/12 GA ghi 19 người, chỉ 2 phiên tương tác, toàn Direct, 11 phiên từ Mỹ, khoảng 1 giây: giống bot hơn khách.
CTV Threads gửi link có UTM; GA chỉ thấy xem trang, không biết khách có mở bot và mua không, vì trả tiền ở trong bot Telegram.

## Có sẵn (không làm lại)
- `web/lib/track.ts`: mọi sự kiện đã kèm `utm_source/medium/campaign` của phiên (nhớ trong sessionStorage).
- `web/components/Analytics.tsx`: `buy_via_bot` bắn cho mọi lần bấm link t.me / zalo.me.
- Bot: `/start buy_<id>_<nguồn>` (nguồn `[a-z0-9_]{1,32}`), ghi `src:<user>` cho khách mới (PLAN-153).

## Phạm vi
1. **Sự kiện AI Store** (web):
   - Thêm `ai_store_view_item` khi mở trang chi tiết món, một lần cho mỗi lần xem.
   - Nút Mua ngay / Hỏi shop / Xem trong bot **giữ `buy_via_bot`**, không thêm sự kiện trùng nghĩa. Bổ sung các tham số `item_id`, `item_category`, `price_vnd`, `stock_status` (in_stock / out_of_stock / ask_shop), `cta_type` (buy_now / ask_shop / view_in_bot) và `page_path`.
   - Không gửi dữ liệu cá nhân.
2. **Giữ UTM sang bot:**
   - Khi phiên có UTM, web tạo một mã phiên ngắn ngẫu nhiên (`u` + 10 ký tự).
   - Lúc khách bấm, link bot đổi thành `buy_<id>_u<mã>`, và web gửi `sendBeacon` tới `/api/site/utm` để lưu mã → utm. Bản đầu tiên giữ nguyên, không bị ghi đè.
   - Bot lưu lượt mở theo mã (`utm_open:<mã>:<user>`) và lần chạm gần nhất (`utm_last:<user>`).
   - Không đổi luồng thanh toán, không thêm cột vào bảng đơn. Đối chiếu đơn bằng `user_id` + thời gian.
3. **Báo cáo phễu:** script `scripts/ai_store_campaign_report.py` đọc DB: campaign → lượt mở bot → khách → đơn đã giao → doanh thu.
4. **GA4 admin** (chủ bot làm trên giao diện, tôi ghi từng bước):
   - GA4 tự loại bot đã biết, không có công tắc để tắt.
   - Bộ lọc traffic nội bộ: để chế độ Testing trước.
   - Không chặn theo quốc gia, không fingerprint, không captcha.
5. **Phân loại báo cáo CTV:** khả năng cao là người thật / chưa rõ / khả năng cao là bot. Định nghĩa ở mục cuối.

## Ngoài phạm vi
Luồng thanh toán, link Cashbot, bảng `orders`, chặn bot.

## Kiểm chứng
- Test bot cho mã u, lượt mở và báo cáo; test API utm.
- Web: tsc + build; trình duyệt thật bắt (chặn, không gửi đi) request GA:
  - link có UTM `ctv-ga-test-2026-12-22`: `ai_store_view_item` 1 lần, bấm Mua ngay → `buy_via_bot` 1 lần, đúng tham số, link bot mang mã u;
  - phiên Direct không có mã cũ;
  - khổ 390 và 1280.

## Đã làm (22/12)
- **Sự kiện:**
  - Mới: `ai_store_view_item`, bắn một lần cho mỗi món mở ra (`web/components/AiView.tsx`).
  - `buy_via_bot` giữ nguyên tên. Nút AI Store (`data-ai`) gửi thêm `item_id` (slug), `item_category` (nhóm), `price_vnd`, `stock_status`, `cta_type`.
  - Không tạo `ai_store_buy_click` / `ask_shop_click` / `view_in_bot_click`, vì sẽ trùng nghĩa với `buy_via_bot`. Muốn phân biệt Mua ngay / Hỏi shop / Xem trong bot thì lọc theo `cta_type`.
  - Không gửi `page_path`: gtag tự dùng tên này (thử thật, không gửi ra), và đường dẫn đã có ở `source_page`.
- **Giữ UTM sang bot:**
  - Web: `web/lib/track.ts` (`campaignCode`, `withCampaign`), route `web/app/api/nguon/route.ts`.
  - Python: `POST /nguon` trong `store_bot/api_server.py` (kiểm Origin, 30 lượt / 10 phút / IP, tối đa 512 byte).
  - DB: `save_campaign` / `record_campaign_open` trong `store_bot/db.py`.
  - Bot: `/start buy_<id>_u<mã>` trong `store_bot/bot.py`. Tin «Người dùng mới» hiện tên chiến dịch.
- **Báo cáo:** `.venv/bin/python scripts/ai_store_campaign_report.py --days 30 --window 7`.

## Phân loại khi báo cáo CTV (không xoá dữ liệu)
- **Người thật có khả năng cao:** có ít nhất một dấu hiệu mạnh:
  - vào từ UTM CTV và xem đúng món được chào;
  - phiên tương tác (trên 10 giây, hoặc từ 2 trang trở lên, hoặc có chuyển đổi);
  - cuộn trang kèm xem món, `buy_via_bot`, mở bot (có `utm_open` trong DB bot), dán link, lấy mã, hoặc bấm ra sàn.
- **Bot / crawler có khả năng cao:** nhiều dấu hiệu cùng lúc:
  - Direct, người mới, chỉ 1 lượt xem, 0–1 giây, không cuộn, không bấm;
  - nhiều phiên giống nhau từ cùng quốc gia hoặc mạng lạ so với khách Việt;
  - user-agent hoặc hành vi khớp crawler.
- **Chưa rõ:** phần còn lại. Không tính là khách, cũng không tính là bot chắc chắn.
- **Phễu CTV:** chạm → bấm link UTM → xem món (`ai_store_view_item`) → phiên tương tác → `buy_via_bot` → mở bot (`utm_open`) → đơn đã giao (báo cáo script).

## GA4: chủ bot làm trên analytics.google.com
1. **Lọc bot:** GA4 tự loại bot và spider đã biết, luôn bật, không có công tắc. Không cần làm gì.
2. **Lưu lượng nội bộ:**
   - Admin → Data streams → web → Configure tag settings → Show all → Define internal traffic → Create. Đặt tên `noi-bo`, `traffic_type = internal`, IP address equals IP mạng nhà hoặc máy test.
   - Admin → Data settings → Data filters → bộ lọc «Internal Traffic» → để **Testing**.
   - Kiểm trong Explore với dimension «Test data filter name». Đúng rồi mới chuyển **Active**.
3. **Tham số tuỳ chỉnh:** Admin → Custom definitions → Create custom dimension, phạm vi Event, cho `item_id`, `item_category`, `stock_status`, `cta_type`, `source_page`. Tạo Custom metric `price_vnd` (Standard, đơn vị tiền tệ). Chưa tạo thì báo cáo thường không thấy các tham số này.
4. **Đánh dấu key event:** `buy_via_bot` (đã có) và `ai_store_view_item` nếu muốn.
5. Không chặn theo quốc gia, không captcha.

## GA4 admin (22/12, bên làm GA4 cho chủ bot báo)
- Đã tạo 5 custom dimension: item_id, item_category, stock_status, cta_type, source_page. Metric price_vnd dạng Currency.
- Bộ lọc Internal Traffic để ở Testing, chưa Active.
- Còn: rule IP nội bộ. Chủ bot tự đưa IP mạng nhà, không ghi IP vào repo. Dùng «equals», không lọc cả dải; nhà mạng đổi IP thì cập nhật lại. Kiểm bằng «Test data filter name» rồi mới chuyển Active.

## Proof (22/12)
- `tests/test_store_utm.py` 5 passed: lưu mã giữ bản đầu và bỏ giá trị sai dạng; bot ghi lượt mở và tin admin có tên chiến dịch; API cần Origin của web, trả no-store, giới hạn lượt; báo cáo tính đơn trong khung 7 ngày; JSON có `group`.
- Các test liên quan:
  - `test_store_site*` 141 passed; `test_exp_rev_001` + campaign 23 passed;
  - tp / fill / suppliers / ctv 119 passed;
  - `test_store_bot -k "not site"` 137 passed, 1 hỏng có từ trước (`test_low_fatcat_wallet_still_sells_and_order_waits`).
- Web: `tsc --noEmit` sạch; `npm run build` OK trên bản sao worktree (cổng 3100, không đụng web thật).
- Trình duyệt Chromium. Request GA trả 204 tại chỗ, beacon và t.me bị chặn, nên không gửi gì ra Google, Python hay Telegram:
  - 390px có UTM `ctv-ga-test-2026-12-22`: page_view 1, `ai_store_view_item` 1, `buy_via_bot` 1, đủ UTM và tham số món. Link mở `start=buy_22_u<mã>`, beacon gửi đúng mã và UTM.
  - 1280px có UTM: giống hệt.
  - 390px Direct: link giữ `buy_22`, không có beacon, sự kiện không có UTM.
  - 0 lỗi trang.
- `item_category` trống trên bản thử vì store-api thật chưa restart. Đã có test JSON cho trường này.

## Nạp
- 22/12 07:23Z: chủ bot restart store-bot, store-api, store-web; web đã build. Trang thật gửi `item_category` (vd `gpt`).
- Kiểm qua Next trên máy (127.0.0.1:3000, POST /api/nguon): 200 `saved: true`, DB có `utm:utest072409` (mã test, campaign `ctv-ga-test-2026-12-22`, để lại, vô hại).
- **Chặn:** qua tên miền thật, Cloudflare WAF trả 403 cho POST `/api/nguon`; `/api/tra-cuu` và `/api/ma-giam` qua được. Luật WAF do chủ bot đặt, giống `/ma-giam` hồi PLAN-214. Chủ bot cần mở POST `/api/nguon` trong WAF. Chưa mở thì link bot vẫn mang mã, nhưng mã chưa ra tên chiến dịch, báo cáo hiện «?».

- 22/12 07:27Z: chủ bot đã mở WAF. POST qua tên miền thật trả 200 và được lưu; không có Origin thì 403.
- Chromium trên web thật (GA trả 204 tại chỗ, t.me chặn, beacon gửi thật):
  - có UTM: `ai_store_view_item` 1 và `buy_via_bot` 1, đủ UTM, `item_category=gpt`; link `buy_22_useobacijs9`; DB có `utm:useobacijs9`;
  - Direct: link `buy_22`, không có beacon.
- Còn lại: lượt mở bot (`utm_open`) chỉ có khi một người thật bấm link trong Telegram; đã có test, sẽ thấy trong script báo cáo khi CTV có khách.

### Các bước nạp (đã làm)
1. Sao lưu `data/store.sqlite`. Restart `store-bot store-api`: bot nhận mã u, API có `/nguon` và `group`.
2. `cd web && npm run build` rồi restart `store-web`.
3. Sau khi nạp: mở một link UTM thật, bấm Mua ngay, kiểm `utm:` + `utm_open:` trong DB, rồi chạy script báo cáo.

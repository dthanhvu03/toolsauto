# PLAN-234 — Làm lại web chondogiadung.id.vn bằng Next.js (SEO)

- Status: DRAFT — chờ chủ bot duyệt khung giao diện + kiến trúc
- Executor: Claude Code (giao diện, trang Next) · Codex (API JSON /api/site/* bên Python)
- Khung giao diện + sơ đồ: https://claude.ai/artifact/WLv9mHKgbtdQxTyi6twpFb (riêng tư, chỉ chủ bot xem)

## Mục tiêu
Tách hiển thị web khỏi Python (store_bot/site, ~4.000 dòng Python ghép HTML) sang Next.js để SEO tốt hơn:
trang riêng từng món (/deal/[slug], /ai-store/[slug]), /danh-muc/[nhom], metadata + JSON-LD từng trang, sitemap tự sinh.

## Kiến trúc
- `web/` (Next.js 15 App Router, TypeScript), dịch vụ systemd `store-web` cổng 3000. Cần Node 20 LTS (máy đang Node 18.19).
- Python store-api :8091 GIỮ toàn bộ dữ liệu, tiền, QR, webhook SePay, API bot; thêm endpoint JSON chỉ đọc /api/site/*.
- Next chỉ đọc JSON, không ghi. Trang danh sách ISR 60s (giống PageCache); trang chi tiết dựng khi có người ghé.
- Cloudflare Tunnel: chondogiadung.id.vn → :3000; api.chondogiadung.id.vn giữ → :8091.
- Chuyển dần: đường dẫn chưa làm thì Next rewrite về :8091. Rollback = đổi ingress về :8091, restart cloudflared.
- Giữ nguyên mọi URL cũ; ?cat=… → 301 /danh-muc/….

## Giai đoạn (đề xuất)
1. API JSON /api/site/* (Codex) + dựng khung web/ (layout, menu, màu Mộc).
2. Trang chủ, /ai-store, /ai-store/[slug] → thử trên cổng 3000, chưa trỏ tên miền.
3. /deal/[slug], /danh-muc, flash-sale, tiktok, tet, mã giảm, trang giải thích, tra cứu.
4. Đổi tunnel (cần chủ bot duyệt), theo dõi Search Console; gỡ phần ghép HTML Python cũ.

## Chờ chủ bot
- Duyệt khung giao diện / kiến trúc.
- Duyệt nâng Node 20 trên máy.

## Chủ bot chốt 18/12
- Nút chính mỗi món: MUA THẲNG trên sàn (link affiliate của shop). Bot / "Mua có hoàn" chỉ cho khách muốn hoàn tiền.
- Kiểm tra hoàn tiền ngay trên web (/kiem-tra): dán link → giá 30 ngày + tiền hoàn. Giới hạn lượt + chống spam (Cloudflare Turnstile).
- Hoàn tiền trên web (/vi): đăng nhập Telegram (Login Widget, cùng telegram_user_id → cùng ví bot) / Zalo. Link có hoàn tạo bằng sub_id riêng như link_requests hiện tại → đối soát AddLiveTag/AccessTrade không đổi.
- Quản lý: /quan-tri/hoan-tien trong trang quản trị sẵn có: web + bot chung một sổ; rút tiền chủ bot tự chuyển, đánh dấu theo lô (không tự chuyển tiền).
- Giao diện "quao" hơn: hero chữ lớn + ô dán link, thẻ kết quả mẫu, dải Flash Sale đếm ngược, nhãn "Hoàn ~" trên ảnh món.
- Lưu ý kỹ thuật: Zalo Login trả ID khác ID người theo dõi OA → khách Zalo cần bước nối tài khoản một lần.
- Khách chỉ dùng web (không Telegram/Zalo): đề xuất đăng nhập Google (miễn phí). Ví web riêng (dải mã khách riêng, bảng web_accounts additive), chỉ lưu mã Google + email. Nối với bot sau nếu muốn. Chống gian lận: 1 tài khoản ngân hàng / ví, kiểm tên chủ tài khoản (bank_account_verifications sẵn có), giữ tiền tới khi đơn hoàn tất. Chờ chủ bot chọn.

## Giai đoạn 1 — đã làm 18/12 (chủ bot duyệt «làm giai đoạn 1 luôn»)
- Python: `store_bot/site/site_api.py` + route `/api/site/home`, `/api/site/ai-store` (chỉ đọc, bộ đệm 60s chung PageCache; không lộ giá vốn/nguồn/số tồn/tổng tiền trả). Test: tests/test_store_site_api.py (3) — 27 test site qua.
- Node 22.24.0 cài riêng /opt/node22 (sha256 khớp); Node 18 hệ thống giữ nguyên.
- `web/`: Next 16.5.3 + React 19.3.1; layout (menu cũ, tab mua hàng, chân trang), bảng màu Mộc, trang chủ (hero ô dán link, số liệu thật, lưới 65 deal lọc nhóm, nút Mua trên Shopee / Mua có hoàn, 3 bước, AI Store), JSON-LD ItemList.
- Proof: build OK; chạy thử 127.0.0.1:3000 với API tạm chỉ đọc :8191 (bản code mới, không migrate, không Telegram): 65 thẻ, lọc «Nhà cửa» = 10; ảnh chụp máy tính + điện thoại đã soát (sửa «~» thành «≈», menu điện thoại cuộn ngang).
- 3 test store_bot lỗi CÓ SẴN ở HEAD 17a39e35 (landing «/» trên host api + fatcat) — không do giai đoạn 1; cần xem riêng.
- deploy/store/store-web.service soạn sẵn, CHƯA cài.
- 18/12 04:42Z (chủ bot duyệt): backup data/backups/store-before-site-api-20261218T044200Z.sqlite (integrity ok, 58 món / 68 đơn khớp); restart store-api → /api/site/home 64 deal, /api/site/ai-store 34 món; 8 trang web cũ 200, log sạch. Cài + enable store-web (127.0.0.1:3000, Node 22) → active, 64 thẻ. API tạm :8191 đã tắt. Tunnel CHƯA đổi.
- Rollback store-web: systemctl disable --now store-web.
- /kiem-tra (form ô dán link) chưa có → giai đoạn 3.

## Giai đoạn 2 — đã làm 18/12 (chủ bot duyệt «làm giai đoạn 2 luôn»)
- `web/app/ai-store/page.tsx`: đầu trang navy + chip nhóm (#nhom-<key> giữ như trang Python), thẻ món theo nhóm, «Mua thế nào?», JSON-LD ItemList (món mua được).
- `web/app/ai-store/[slug]/page.tsx`: trang riêng từng món `/ai-store/<ten>-<id>` (34 trang dựng sẵn, làm mới 60s): H1, giá, tình trạng, bảo hành, mô tả đầy đủ, các bước mua, món khác cùng nhóm, thanh mua cố định trên điện thoại; metadata riêng + canonical + JSON-LD Product/Offer (InStock / LimitedAvailability / OutOfStock) + BreadcrumbList. Sai tên / chỉ số id → 308 về địa chỉ đúng; món ẩn / không có → 404.
- `components/AiCard.tsx` dùng chung (trang chủ + danh mục + trang món); menu điện thoại tự cuộn tới mục đang mở.
- Proof: build OK (34 trang ●); chạy thử bản sao ở 127.0.0.1:3100 với API thật :8091: /, /ai-store, trang món 200; /ai-store/ten-sai-34 và /ai-store/34 → 308; khong-co-99999 → 404; ảnh chụp máy tính + điện thoại đã soát (rút «Hỏi shop còn hàng» → «Hỏi shop»). Bản thử đã tắt, đã xoá.
- 18/12 (chủ bot duyệt): build lại + restart store-web → active; :3000 /, /ai-store, trang món 200, /ai-store/16 → 308, món không có → 404, 64 thẻ deal, log sạch. Web thật vẫn Python (200).

## Giai đoạn 3a — đã làm 18/12 (chủ bot duyệt «làm giai đoạn 3 luôn»; chia 3a / 3b / 3c)
- Python (chỉ đọc): `/api/site/deal/{item_id}` (deal còn trong danh sách + đánh giá / mã shop / mẫu giống CÓ SẴN trong đệm, món cùng nhóm; hết → 404), `/api/site/info` (trạng thái đơn, số liệu chi trả, liên hệ, link bot). `/api/site/home` thêm `slug` cho nhóm và xếp hàng đọc nền mã shop / đánh giá / mẫu giống như trang chủ Python (giữ đệm ấm khi đổi tên miền, không tăng lượt gọi). Test: tests/test_store_site_api.py (5); 135 test tests/test_store_site_*.py qua.
- Next: `/danh-muc/[nhom]` (10 nhóm, chip là link thật thay lọc bằng JS), `/deal/[ten]-[id]` (dựng khi có người ghé, 60s; Product + AggregateRating khi ≥5 đánh giá + Breadcrumb; sai tên → 308; hết deal → 404 «Deal này đã hết»), `/hoan-tien`, `/tin-cay`, `/tra-cuu` (noindex; POST qua `/api/tra-cuu` → Python /tra-cuu bằng node:http để giữ Host + Origin + cf-connecting-ip; Origin lạ → 403), `sitemap.xml` (116 địa chỉ), `robots.txt`. Thẻ deal: tên + ảnh dẫn tới trang deal.
- Proof (bản sao :3100 + API tạm chỉ đọc :8191, đã tắt + xoá): mọi trang 200, nhóm/deal không có 404, /deal/x-<id> 308, tra cứu mã sai → 404 «Không thấy mã», Origin lạ 403; ảnh chụp deal (máy tính + điện thoại), tin cậy đã soát; sửa giờ «11:41 18/12», cỡ tiêu đề deal.
- CHỜ chủ bot: backup + restart store-api (2 API mới) rồi build lại + restart store-web.
- Còn: 3b (flash-sale, tiktok, tet, ma-giam-gia), 3c (/kiem-tra).

## Giai đoạn 3b — đã nạp 18/12 05:27Z (chủ bot duyệt «sao lưu restart rồi làm tiếp 3c»)
- Python (chỉ đọc): `/api/site/flash?slot&offset&limit` (không lộ giá / % / số lượng AddLiveTag; nút nhắc chỉ khi khung sắp mở), `/api/site/tiktok`, `/api/site/tet`; `info.offers` thêm `fb` / `ig`. Test `tests/test_store_site_api.py` 7 bài.
- Next: `/flash-sale` (chip khung giờ, đồng hồ đếm, 48 món/trang `?trang=`), `/tiktok` (lọc `?cat=`), `/tet` (đếm ngày, lịch sale, nhóm đồ Tết, 48 món/trang; `/tet/mac-gi` vẫn ở Python → luật đường dẫn tunnel giai đoạn 4), `/ma-giam-gia` (VoucherBox → `/api/ma-giam` chuyển nguyên về Python, kiểm Origin). `/tiktok/mua/<id>` chuyển về Python, giữ 302. Thêm tab «Sắm Tết».
- Lỗi phát hiện khi thử: Next 16 giữ trang đệm ISR ở `.next/server/route-cache` qua lần build → trang cũ trỏ tới CSS đã xoá (mất giao diện). Sửa: script build xoá `route-cache`; `store-web.service` thêm `ExecStartPre` xoá thư mục này (cần cài lại tệp service khi nạp).
- Proof (bản sao trên cổng 3100 + API thử 8191 chỉ đọc, đã tắt + xoá): `/flash-sale` 200 (866 món, 48 thẻ, trang 2, khung sắp mở có nút nhắc); `/tiktok` 224 món, lọc nhóm `dep` 16; `/tet` 584 món (Đinh Mùi, còn 50 ngày), lọc + trang 2 đều 200; `/ma-giam-gia` 200, bấm khi chưa dán link → «Dán link món Shopee vào ô phía trên trước nha»; `/api/ma-giam` Origin lạ → 403; `/tiktok/mua/<id>` → 302 shop.tiktok.com. tsc ok; `tests/test_store_site*.py` 137 passed. Ảnh chụp desktop + điện thoại đã xem, sửa chip vỡ dòng trên điện thoại.
- Nạp: backup `data/backups/store-before-site-api-3b-20261218T052700Z.sqlite` (integrity ok, 58 món / 68 đơn khớp DB thật) → restart store-api (API flash/tiktok/tet/info/home 200, 5 trang site Python thật 200, log không lỗi) → cài lại `store-web.service` + daemon-reload → build → restart store-web: 7 trang + sitemap 200, CSS mỗi trang 200.

## Giai đoạn 3c — /kiem-tra đã nạp 18/12 06:08Z (chủ bot duyệt «có em»; build + restart store-web, không đụng Python)
- Dán link (ô trang chủ cũng gửi về đây, đổi `type=url` → `text` vì khách hay dán cả câu chia sẻ). `lib/check.ts` đọc link như app.js; mã mở bot chép theo `cashback_bot/start_links.py` (`w_` / `tt_` / `l_`).
- Món có trong kho web đã quét (deal hôm nay, góc Tết, TikTok): hiện ảnh, giá, giá thường, «Bạn được hoàn khoảng ≈X» (chỉ deal / TikTok có số), «Giá này đã tốt chưa?», nút «Mua có hoàn qua bot», mẹo xoá giỏ, «Mua thẳng» (link affiliate shop), câu không cam kết. Món ngoài kho / link rút gọn: nút «Xem tiền hoàn trong bot» mở đúng món. Không gọi thêm nguồn ngoài nào. Trang có `?link=` → noindex.
- CHƯA làm (cần chủ bot quyết): báo giá + tiền hoàn trực tiếp trên web cho món ngoài kho = mỗi lượt kiểm tra gọi cầu nối Shopee / AddLiveTag + lịch sử giá (như bot đang làm cho khách Telegram), cần giới hạn lượt + Turnstile. Đăng nhập + link riêng trên web thuộc giai đoạn ví.
- Proof (bản sao 3100 nối store-api thật, chỉ GET; đã tắt + xoá): deal → ≈32.124đ, «Rẻ hơn giá thường 11%»; món Tết (câu chia sẻ kèm link /product/) → «Bot báo khi mở món»; TikTok → ≈1.468đ; món lạ → `?start=w_1_2`; `s.shopee.vn/AbC123x` → `l_s_AbC123x`; `vt.tiktok.com` → `l_vt_…`; lazada → «Link chưa đúng». Gửi từ ô trang chủ chuyển đúng sang kết quả. Ảnh máy tính + điện thoại đã xem. tsc ok.
- Nạp 06:08Z: build + restart store-web; /, /kiem-tra, /kiem-tra?link=… (→ start=w_1_2), /flash-sale, /tet, /ma-giam-gia 200 + CSS 200; /deal/x-1 404 đúng; sitemap có /kiem-tra; log store-web không lỗi.

## Giai đoạn 4 — chuẩn bị 18/12 (chủ bot «làm tiếp giai đoạn 4 đi»), CHƯA chuyển
- Python trên tên miền web chỉ còn cần: `/tet/mac-gi` (trang + POST `/ma-giam` của nó), `/danh-gia/<shop>/<item>`, `/huong-dan` (chuyển sang api). `www` → Python (301 về tên miền chính), `api.` giữ nguyên (SePay / API bán hàng). Ngoài ra mọi đường dẫn khác trên tên miền web Python vốn trả 404 → không mất gì.
- Cấu hình tunnel mới soạn ở scratchpad: thêm luật `path: ^/(tet/mac-gi/?|danh-gia/[0-9]+/[0-9]+|huong-dan|ma-giam)$` → 8091, còn lại → 3000. `cloudflared ingress validate` OK; `ingress rule` từng đường dẫn đúng đích.
- Web thêm trước khi chuyển: GA4 (cùng ID, cùng sự kiện marketplace_outbound_click / link_paste / check_click / buy_via_bot / voucher_get; page_view khi chuyển trang), ID trong `storage/db/config/store-web.env` (build đọc tệp này); `/?cat=<mã>` → 308 `/danh-muc/<mã>` → 308 `/danh-muc/<slug>`. Thử trên bản sao 3100 (đã tắt, xoá): GA có ở /, /flash-sale, /vi, trang deal; dataLayer `config` lúc vào + `page_view` khi bấm menu; /?cat=nha → /danh-muc/nha-cua; /flash-sale/ → /flash-sale.
- Quay lại: chép bản sao lưu config cloudflared về /etc/cloudflared/config.yml + restart cloudflared.
- 18/12 08:27:08Z đã chuyển tunnel (sao lưu `/etc/cloudflared/config.yml.before-next-20261218T082708Z`; store-web build có GA trước đó). Kiểm trên tên miền thật: /, /flash-sale, /tiktok, /tet, /ma-giam-gia, /ai-store, /hoan-tien, /tin-cay, /tra-cuu, sitemap, robots 200; /tet/mac-gi về Python; /huong-dan 302 api; www 301; api health 200; /?cat=nha 308.
  NHƯNG Cloudflare WAF (luật chỉ cho phép danh sách đường dẫn, PLAN-223) trả 403 cho `/_next/static/*` (CSS/JS), `/deal/*`, `/danh-muc/*`, `/ai-store/<món>`, `/kiem-tra`, `/vi`, `/dang-nhap*`, `/icon.svg`, POST `/api/tra-cuu|ma-giam|tai-khoan/*` → web mất giao diện.
  → QUAY LẠI 08:28:07Z (chép bản sao lưu, restart cloudflared; Python 200 lại). Web mới ra ngoài ~1 phút.
- CHỜ chủ bot: thêm vào luật cho phép của WAF (tên miền chondogiadung.id.vn): bắt đầu bằng `/_next/`, `/deal/`, `/danh-muc/`, `/ai-store/`, `/dang-nhap`, `/api/tai-khoan/`; đúng `/kiem-tra`, `/vi`, `/icon.svg`, `/api/tra-cuu`, `/api/ma-giam` (GET + POST). Xong thì chuyển lại (cấu hình mới: `deploy/store/cloudflared-next.example.yml`, giữ dòng credentials-file của tệp đang chạy).
- 18/12 08:52:37Z: CHUYỂN LẠI sau khi chủ bot mở WAF (kiểm trước: các đường dẫn mới 403 → 404 Python). Sao lưu `/etc/cloudflared/config.yml.before-next-20261218T085227Z`.
  Kiểm trên tên miền thật: CSS / JS / font `/_next/static` 200; /, deal, /danh-muc/nha-cua, /ai-store + trang món, /flash-sale, /tiktok, /tet, /ma-giam-gia, /kiem-tra (+ ?link), /vi, /dang-nhap(/zalo), /hoan-tien, /tin-cay, /tra-cuu, sitemap, robots 200; /tet/mac-gi (Python) 200; /huong-dan 302 api; /?cat=nha 308; api health 200. Trình duyệt: thẻ deal 70 / danh mục 10 / AI Store 34 / Flash 48 / Tết 48, giao diện đủ; ô dán trang chủ → /kiem-tra có nút bot; API /api/tra-cuu 404 (mã sai), /api/ma-giam 400 JSON (link sai), /api/tai-khoan/google 401 (token sai), /api/tai-khoan/bot 401 (chưa đăng nhập); nút Google hiện; widget Telegram «Log in with Telegram» (domain hợp lệ). Log store-web / cloudflared không lỗi.
  Ghi chú: www/tet, www/hoan-tien 403 do WAF (luật www, không đổi trong lần này; www/ và www/flash-sale 301). /icon.svg 404 (web mới không dùng).
- Còn: theo dõi Search Console + GA vài ngày; sau đó gỡ phần dựng HTML Python cũ (trừ /tet/mac-gi, /danh-gia, /ma-giam).
- 18/12: /kiem-tra tra thêm món đang Flash Sale (khung hiện tại, tối đa ~1.000 món, dữ liệu đã quét): hiện giá Flash (nếu có), «≈X% giá trị đơn», nút bot w_<shop>_<item>. Thử bản sao 3100: link Baking Soda Caster (chủ bot dán) → 17.821đ / 32.500đ, ≈5%; món thứ 700 của Flash cũng thấy. Đã nạp 18/12 (build + restart store-web; link trên tên miền thật ra ≈5%).

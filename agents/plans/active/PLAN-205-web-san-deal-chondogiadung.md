# PLAN-205 — Web săn deal tại chondogiadung.id.vn

- Executor: Claude Code. Chủ bot yêu cầu trực tiếp 08/12/2026: «biến nó thành web app săn sale, săn deal giá rẻ, data lấy từ AddLiveTag».
- Chủ bot đã chốt (08/12):
  1. Chạy trên máy này, qua Cloudflare tunnel sẵn có (`chondogiadung.id.vn` → `127.0.0.1:8091`, store-api).
  2. Trang chủ là web deal. Trang giới thiệu AI Store dời sang `/ai-store`.
  3. Mỗi món có hai nút: «Mua ngay» (link affiliate có sẵn) và «Mua có hoàn tiền» (mở Cashbot).
- Status: Đợt 1–3 **live** (chủ bot restart 08/12). **Đợt 4 nhắc giờ Flash Sale code xong, đã test. Chờ chủ bot `systemctl restart store-api cashback-bot cashback-zalo`.**

---

## 0. Hiện trạng đã kiểm (08/12, chỉ đọc)

| Thứ | Thực tế |
|---|---|
| Tên miền | `/etc/cloudflared/config.yml`: `chondogiadung.id.vn`, `www.` → `127.0.0.1:8091` (store-api.service). Không có hosting nào khác. |
| Trang chủ hiện tại | `store_bot/api_server.py` middleware `_public_site` → `landing_html()` (`store_bot/site/landing.html`). |
| Dữ liệu deal | Cashbot đã quét AddLiveTag mỗi giờ từ 7:00 đến 21:00 (`cashback_bot/deals.py`, PLAN-100): Market Search, lịch sử giá 30 ngày, product-data. «Hời thật» nghĩa là giá ≤ thấp nhất 30 ngày, rẻ hơn giá thường ngày ≥ 10%, đánh giá ≥ 4,5 và bán ≥ 100 món trong 30 ngày. |
| Kho deal | `data/cashback.sqlite` → `bot_state.deals_pool`. Lúc kiểm có 97 món / 10 danh mục, lượt quét gần nhất xong lúc 10:00 VN. Mỗi món có: `name, price, usual, lowest_30d, cashback, rating, sold_30d, cat, first, seen, url` (link rút gọn `s.shopee.vn`). Admin có thể bỏ món qua `deals_removed`. |
| Thiếu | Kho **không có ảnh**. Cashbot **chưa** nhận link mở thẳng một món (`/start` chỉ ghi mã nguồn `[a-z0-9_]{1,32}`). |

**Hướng làm:** web chỉ **đọc** kho deal Cashbot đã quét (SQLite `mode=ro`), không tự gọi AddLiveTag. Vì vậy AddLiveTag không bị gọi thêm lần nào, và web cùng bot luôn hiện cùng một danh sách món.

---

## 1. Đợt 1 (plan này)

### 1.1 Đường dẫn trên `chondogiadung.id.vn` / `www.`
| Đường dẫn | Nội dung |
|---|---|
| `/` | Trang săn deal (HTML do server dựng) |
| `/ai-store` | Trang giới thiệu cũ (`landing.html`) giữ nguyên chữ |
| `/huong-dan` | Như cũ (302 sang `api.` …/huong-dan) |
| Còn lại | 404 như cũ. Không mở `/api/*` trên tên miền công khai. |

### 1.2 Trang deal
- Đầu trang: tên trang, câu ngắn giải thích «deal rẻ thật» là gì (dựa trên lịch sử giá 30 ngày, không dựa vào % giảm shop tự ghi), giờ cập nhật «Cập nhật lúc HH:MM».
- Thanh danh mục: Tất cả và 10 danh mục của Cashbot (`?cat=<key>`, dùng được cả khi không có JS).
- Sắp xếp: Rẻ hơn thường ngày nhiều nhất (mặc định) / Giá thấp nhất / Hoàn nhiều nhất. Có ô tìm theo tên, lọc ngay trên trang bằng JS nhỏ.
- Thẻ món: tên (bỏ nhãn kiểu `[MUA 2 TẶNG 1]`), giá hôm nay, giá thường ngày gạch ngang, «rẻ hơn thường ngày X%», nhãn «Thấp nhất 30 ngày», ⭐ đánh giá, số đã bán trong 30 ngày, «Hoàn ~Xđ qua bot».
- Hai nút:
  - **Mua ngay** → `deal.url` (link affiliate rút gọn). Món chưa có `url` thì dùng `https://shopee.vn/product/<shop>/<item>`.
  - **Mua có hoàn ~Xđ** → `https://t.me/<cashbot>?start=web`. Kèm nút nhỏ «Chép link món» và một dòng hướng dẫn: mở bot, dán link.
  - Phải ghi rõ trên trang: chỉ mua qua bot mới được hoàn. Nút «Mua ngay» không có hoàn.
- Món được hiện: thấy lại trong 12 giờ gần nhất (giống `FEED_FRESH` của 🔥 Deal hôm nay), không nằm trong `deals_removed`, danh mục hợp lệ.
- Trống thì hiện «Đợt deal mới lên lúc 7:00 sáng» kèm link Cashbot.
- Giao diện: ưu tiên điện thoại, nhẹ, không thư viện ngoài, không tracker. Có title, meta description và Open Graph để chia sẻ link lên Facebook / Zalo.
- Đọc kho có cache 60 giây trong bộ nhớ. Không đọc được DB thì vẫn trả trang, hiện thông báo trống (không 500).

### 1.3 File dự kiến sửa
| File | Việc |
|---|---|
| `store_bot/site/deals.py` (mới) | Đọc kho read-only, lọc, sắp xếp, cache |
| `store_bot/site/deals.html` (mới) | Khung trang, CSS, JS lọc |
| `store_bot/site/__init__.py` | `deals_html(settings)` |
| `store_bot/api_server.py` | Middleware: `/` → deal, `/ai-store` → landing |
| `store_bot/config.py` | `STORE_DEALS_DB_PATH` (mặc định `./data/cashback.sqlite`) |
| `tests/test_store_bot.py` | Sửa test trang chủ, thêm test trang deal / `/ai-store` / DB hỏng / món bị bỏ / món cũ |

Nhãn 10 danh mục: chép vào `store_bot/site/deals.py`. Lý do: import `cashback_bot.deals` kéo theo cấu hình và requests của Cashbot. Thêm một test so khớp key với `cashback_bot.deals.CATEGORIES`.

### 1.4 Luật
- Không gọi AddLiveTag hay Shopee từ web. Không ghi vào `cashback.sqlite`.
- Không đổi hành vi Cashbot. Không đổi API đại lý trên `api.chondogiadung.id.vn`.
- Không lộ: khóa API, mã mời nội bộ, đường webhook, số tài khoản.
- Test không gọi mạng.
- **Chủ bot tự restart** `store-api` sau khi duyệt bản thử: `systemctl restart store-api`.

### 1.5 Nghiệm thu
- `pytest tests/test_store_bot.py` qua.
- Chạy thử trên cổng phụ (không đụng 8091 đang chạy). Chụp màn hình bản điện thoại và bản máy tính, ghi proof vào đây.
- Sau khi chủ bot restart: `curl -H 'Host: chondogiadung.id.vn' 127.0.0.1:8091/` ra trang deal, `/ai-store` ra trang cũ.

---

## 2. Đợt 2 (cần chủ bot duyệt riêng, có đụng backend Cashbot)
1. **Ảnh sản phẩm.** `deals.build` lưu thêm trường ảnh lấy từ kết quả Market Search, nếu AddLiveTag có trả. Trước khi làm phải xem một payload mẫu sẵn có. Kho tự đầy ảnh sau một vòng quét.
2. **Link Cashbot mở thẳng món.** `?start=dl_<shop>_<item>`: bot tạo link hoàn cho đúng món đó, giống nút `u:dl:` hiện có. Phải mở rộng `start_source` và thêm xử lý trong `service.py`.
3. Trang riêng từng món (`/deal/<item>`) có biểu đồ giá 30 ngày, để chia sẻ.
4. Đếm lượt bấm từng nút để biết web mang về bao nhiêu khách cho bot.

---

## 3. Proof (Đợt 1, 08/12)
- Chủ bot duyệt «ok làm luôn đợt 1».
- File: `store_bot/site/deals.py` (mới), `store_bot/site/deals.html` (mới), `store_bot/site/__init__.py` (thêm `deals_html`; `_page` điền chỗ trống một lượt nên tên món có `__X__` không bị thay nhầm), `store_bot/api_server.py` (`/` → deal, `/ai-store` → landing, tham số `deals=`), `store_bot/config.py` (`STORE_DEALS_DB_PATH`, `STORE_SITE_NAME`, mặc định «Chợ Đồ Gia Dụng»), `tests/test_store_bot.py`, `tests/test_store_site_deals.py` (mới, 8 test).
- `pytest tests/test_store_site_deals.py tests/test_store_bot.py`: 146 passed, 3 failed. Cả 3 lỗi **đã đỏ sẵn ở HEAD** (đã chạy lại ở worktree HEAD: cùng 3 lỗi). Lỗi 1: `test_public_site_is_landing_and_hides_api` kiểm chữ «Không nạp ví» và cấm «%», landing hiện không còn chữ đó và có `%` trong CSS. Lỗi 2: `test_public_site_reads_hosts_and_bots_from_settings` kiểm `/api/buy` trên trang guide. Lỗi 3: `test_low_fatcat_wallet_still_sells_and_order_waits`. Phần assert mới cho trang deal nằm trước dòng lỗi và qua.
- Chạy thử ở cổng 8093 (store DB tạm, kho deal thật đọc `mode=ro`): `/` 200, 67 KB, **41 deal** (thấy lại trong 12 giờ), «Cập nhật 10:00 08/12». `/ai-store` 200.
- Playwright giả lập iPhone 13: bề rộng trang 390 = màn hình (không tràn ngang). Tìm «sac» còn 4 món. Bấm Làm đẹp còn 7 món, URL thành `?cat=dep`. Sắp theo giá: 23.980 → 42.790 → 74.000 → 115.000. Đã chụp ảnh bản điện thoại và bản máy tính 1366px (lọc Điện tử).
- 8091 đang chạy **chưa** nạp code mới. Chủ bot tự restart.

## 4. Đợt 2 (08/12): chủ bot «làm tiếp đợt 2 … hợp mệnh … user reach … có ảnh»
**Cashbot (backend, chủ bot yêu cầu trực tiếp)**
- `cashback_bot/deals.py`: `Deal` thêm `image` và `shop`. `pick()` lấy `imageUrl` / `shopName` từ Market Search; `_image()` chỉ nhận https CDN Shopee. Payload mẫu đã kiểm bằng 1 lần gọi market.php (2 món): có `imageUrl` dạng `https://cf.shopee.vn/file/<id>`. Kho sẽ đầy ảnh sau các lượt quét kế tiếp; món cũ hiện biểu tượng danh mục thay ảnh.
- `cashback_bot/service.py`: `/start w_<shop>_<item>` → `handle_text(link sản phẩm)`, cùng đường với nút `u:dl:` (giữ `update_id` để chống trùng). `start_source` ghi nguồn `web`.
- Test: `test_start_tu_web_mo_thang_mon`, `test_anh_deal_chi_nhan_cdn_shopee`.
- Hồi quy: `tests/test_cashback_*.py` đỏ 56 test cả ở bản có lẫn bản không có sửa đổi của em (so trên bản chép, đã gỡ đúng 2 chỗ sửa). Hai bản chỉ lệch hai test. Một là test mới (bản gốc không có tính năng nên đỏ). Hai là test đo thời gian `slow_headers`, chạy riêng qua 3/3 lần, tức lỗi chập chờn. 55 test đỏ còn lại thuộc code đang sửa dở ngoài phiên này.

**Web**
- Màu hợp mệnh chủ bot (sinh 08/10/2003 dương lịch = Quý Mùi, Dương Liễu Mộc, mệnh Mộc):
  - Màu chính: xanh lá (bản mệnh) và navy / xanh dương (Thủy sinh Mộc).
  - Nền: xanh bạc hà, không dùng trắng hay xám (Kim khắc Mộc). Bỏ cam đỏ (Hỏa làm hao Mộc).
  - Chế độ tối: đen xanh.
- Thẻ món:
  - Ảnh vuông dùng bản `_tn`, lazy-load, ảnh lỗi thì hiện biểu tượng danh mục.
  - Nút chính «Mua có hoàn ~X» mở Cashbot đúng món; nút phụ «Mua ngay» (affiliate).
  - Hiện «Rẻ hơn thường ngày X đ» và tên shop.
  - Nút «Chia sẻ cho bạn bè»: Web Share trên điện thoại, máy tính thì chép link `#d<item>`. Mở link đó sẽ làm nổi món và cuộn tới.
- Lưới 2 cột trên điện thoại, 3/4/5 cột trên màn lớn. Thêm sắp xếp «Bán chạy nhất».
- Thanh dưới cố định trên điện thoại «🔔 Nhận deal» (Cashbot `?start=web`), thêm nút đăng ký trong hero.
- `og:image` lấy ảnh món đầu để link chia sẻ có hình. Thêm JSON-LD ItemList (20 món) cho Google; dấu `<` được mã hoá.
- Test: `tests/test_store_site_deals.py` 10 passed (ảnh lạ bị chặn, JSON-LD hợp lệ và không bị chèn script, deep link).
- Chạy thử 8093 với Playwright iPhone 13: trang không tràn ngang. Nút hoàn trỏ `t.me/zt_shopee_bot?start=w_1048223751_55871157870`. Sắp «bán chạy» ra 15487 → 7145 → 5323. Mở link `#d<item>` thì món được làm nổi. Đã chụp bản sáng, bản tối và bản máy tính.

## 5. Đợt 3 (chờ duyệt): mô hình addlivetag.com/deal.html
- Mô hình mẫu:
  - Flash Sale xu 1K / 9K / 29K theo khung giờ.
  - Lọc theo % giảm, số lượng, % đã bán, shop. Sắp ngẫu nhiên, giảm sâu, giá, khung giờ, đã bán.
  - Tab Yêu thích và Đã ẩn (lưu trên máy).
  - Hướng dẫn 6 bước săn deal 1K.
  - Link mua dạng `shope.ee/an_redir?origin_link=…&affiliate_id=…&sub_id=…`.
- Nguồn dữ liệu: `https://addlivetag.com/api/data_dealxk.php`. Đây là API nội bộ của trang web (JS bị làm rối), **không có** trong tài liệu `data.addlivetag.com`. Chưa gọi thử. Cần chủ bot duyệt dùng nguồn này.

## 6. Đợt 3 (08/12): chủ bot «làm luôn đợt 3 flash sale»
- Chủ bot duyệt dùng nguồn `addlivetag.com/api/data_dealxk.php`. Đã gọi 1 lần để xem cấu trúc (lưu ở scratchpad, preview dùng lại file đó):
  - 6.000 món, khoảng 3,6 MB, cập nhật khoảng mỗi giờ. 8 khung mỗi ngày (0h, 2h, 9h, 12h, 15h, 17h, 19h, 21h), mỗi khung khoảng 700–850 món.
  - Trường dữ liệu: `itemid, shopid, title, img, price, original_price, percent, amount, sale_time`.
  - Giá là **giá Flash Sale trước khi trừ xu**: không món nào ≤1.000đ, có 31 món ≤9K và 357 món ≤29K. Vì vậy trang không ghi «1K».
- `store_bot/site/flash.py`:
  - `FlashSource`: lần đầu tải và chờ; sau đó tải lại mỗi 20 phút trong luồng nền. Tải lỗi thì giữ dữ liệu cũ. Banner trang chủ không chờ lần tải đầu.
  - `build_feed`: bỏ khung đã kết thúc, bỏ món trùng. Mỗi khung giữ 400 món giảm sâu nhất cộng mọi món ≤29K.
  - Link mua: `s.shopee.vn/an_redir` + `SHOPEE_AFFILIATE_ID` (có thể đổi bằng `STORE_AFFILIATE_ID`) + sub_id `WEBFLASH` để tách đơn đến từ trang này.
- `/flash-sale`:
  - Hero ghi khung đang chọn, kèm đếm ngược tới lúc hết khung hoặc lúc mở bán.
  - Chọn khung giờ (`?slot=`). Bộ lọc: Dưới 9K, Dưới 29K, Giảm từ 50%, Giảm từ 90%, ❤ Yêu thích (localStorage). Ô tìm kiếm.
  - Sắp xếp: giảm sâu, giá tăng, giá giảm, sắp hết, ngẫu nhiên. Mỗi lần hiện 40 món, có nút «Xem thêm».
  - Thẻ món: ảnh, % giảm, SL, «Mua ngay» (affiliate), «Hoàn qua bot» (`?start=w_`).
  - Mục mẹo săn có lưu ý xoá giỏ rồi thêm lại bằng nút trên trang.
- Trang chủ: thêm banner «⚡ Flash Sale khung … · N món · còn/bắt đầu sau hh:mm:ss» và link «⚡ Flash Sale» trên menu.
- CSS chung tách ra `store_bot/site/site.css` (`__BASE_CSS__`) cho cả hai trang.
- Nguồn Flash Sale chỉ được tạo trong `main()` của store-api: app dựng trong test không gọi mạng.
- Test:
  - `tests/test_store_site_flash.py` 9 + `tests/test_store_site_deals.py` 10: 19 passed.
  - `tests/test_store_bot.py`: chỉ còn 3 lỗi có sẵn từ HEAD (§3).
- Chạy thử 8093 với dữ liệu thật (file đã tải), Playwright iPhone 13:
  - Trang không tràn ngang; 418 thẻ, mỗi lần hiện 40.
  - Hero «Flash Sale khung 09:00 đang diễn ra · Còn 00:39:07».
  - Lọc ≤29K ra 44 món (40 + Xem thêm 4). Yêu thích ra 1. Sắp theo giá: 8.800 → 9.000.
  - Link mua là an_redir đúng affiliate và sub_id.
  - Banner trang chủ đếm ngược đúng.
  - Trang khoảng 750 KB HTML; Cloudflare tự nén HTML khi gửi đi.
- Chưa làm: nhắc giờ mở bán qua bot (cần sửa backend Cashbot). Trang `/flash-sale` chưa có JSON-LD.

## 7. Đợt 4 (08/12): chủ bot «làm tiếp bot nhắc giờ flash sale»
- Đợt 3 live: `/flash-sale` trên trang thật có 419 thẻ, «Flash Sale khung 09:00 đang diễn ra».
- `cashback_bot/flash_remind.py` (mới):
  - Nhận `/start f_<giờ>_<shop>_<item>`. Giờ phải tròn và nằm trong 48 giờ tới. Mỗi khách tối đa 10 lịch, không thêm lịch trùng.
  - Lịch lưu ở `bot_state.flash_reminders` (JSON), không thêm bảng.
  - `tick`: trước giờ mở 5 phút, gom thành 1 tin / khách / khung. Mỗi món có nút `u:dl:` lấy link hoàn. Tin có lưu ý xoá giỏ → mở lại bằng link bot → thêm giỏ.
  - Gửi qua hàng đợi (category `flash`, event `FLASH_REMIND`), khách chặn bot thì không gửi. Bot tắt quá giờ mở 10 phút thì bỏ, không gửi muộn.
  - Tên món đọc từ `link_requests`, không gọi API.
  - Nút `u:fr:x:<giờ>:<item>` chỉ huỷ lịch của chính khách bấm.
- `cashback_bot/service.py`: xử lý `/start f_` → hẹn nhắc + thẻ link của món + nút 🔕 huỷ; nguồn ghi `web`. Định tuyến nút `u:fr:x:`.
- `cashback_bot/poller.py`: thêm `("flash_remind", flash_remind.tick)` vào vòng định kỳ.
- Web: khung **sắp mở** có nút «🔔 Nhắc tôi»; khung đang diễn ra thì không có. Hero ghi «bấm 🔔 để bot nhắc trước 5 phút». Bước 1 của mục mẹo săn đổi theo.
- Test:
  - `tests/test_cashback_flash_remind.py` 7 passed. Site flash + deals: 20 passed.
  - Toàn bộ `tests/test_cashback_*.py`: còn 55 lỗi, đúng bằng số lỗi có sẵn trước khi sửa; không lỗi nào liên quan flash hay deal.
- Chạy thử 8093 với dữ liệu thật, khung 12:00 sắp mở: hero «Bắt đầu sau 00:20:22 · bấm 🔔 …», 418 nút nhắc, link mẫu `t.me/zt_shopee_bot?start=f_1796706000_1508430629_27131413726`, trang không tràn ngang.
- Chưa làm: lệnh xem danh sách lịch nhắc của mình (hiện chỉ huỷ được từ tin hẹn). Zalo không có link `/start` nên chưa hẹn được.

## 8. Mượt UI/UX (08/12): chủ bot «ui ux chưa mượt, trải nghiệm chưa tốt»
- Đo trên trang thật (Playwright, Pixel 5, CPU chậm 4×), trước khi sửa:
  - Thanh dính chiếm 32% màn hình ở trang chủ và 41% ở flash.
  - Trang flash có 6.932 nút DOM và 425 ảnh. Lúc tải có long task tới 275 ms. Bấm lọc mất 122 ms, «Xem thêm» mất 232 ms.
  - Nút bấm nhỏ: lọc 33 px, ❤ 34 px, «Hoàn qua bot» cao 18 px.
  - Badge giảm sai, ví dụ «-100%» hay «-6%», vì trường `percent` của nguồn không phải % giảm.
- Sửa:
  - `flash.py`: tự tính % giảm từ giá gốc và giá flash.
  - `site.css`: header không dính nữa. Bộ lọc dính sát mép trên, cuộn xuống thì trượt đi, cuộn lên thì hiện lại; thanh «Nhận deal» cũng vậy. Chỉ dùng transform nên không xô bố cục.
  - `site.css`: nút bấm tối thiểu 40 px, có phản hồi `:active`. Hiệu ứng hover chỉ bật trên máy có chuột. Ảnh hiện mờ dần. `.deal` dùng `content-visibility:auto`.
  - `site.css`: hero và banner flash gọn hơn trên điện thoại.
  - `site.js` (mới, dùng chung, chèn qua `__BASE_JS__`): đổi sáng/tối, ẩn/hiện khi cuộn (rAF, passive), nút ✕ tắt thanh dưới 3 ngày (`localStorage.bar-off`), đếm ngược, ảnh fade. Bỏ phần JS trùng ở hai template.
  - Flash: server chỉ dựng 40 thẻ đầu. Cả khung nằm trong `<script type="application/json" id="flash-data">` (escape `<`). Lọc, sắp xếp và tìm kiếm dựng lại thẻ từ JSON; tìm có debounce 150 ms. «Xem thêm» chỉ thêm 40 thẻ mới.
  - 4 ảnh đầu `loading=eager fetchpriority=high`. Tim ♥ đổi màu theo bảng màu.
- Đo lại trên bản chạy thử 8093 với dữ liệu thật:
  - Flash: DOM 772 nút, 40 ảnh. Bấm lọc 59–68 ms, «Xem thêm» 102–125 ms. Không còn long task do script; long task 200 ms lúc tải trang chủ có cả khi tắt JS, đó là lúc parse HTML trên CPU chậm 4×.
  - Thẻ đầu: trang chủ từ 449 px lên 381 px, flash từ 401 px lên 367 px. CLS 0, LCP 1,1–1,3 s.
  - Cuộn xuống thì bộ lọc và thanh dưới ẩn, cuộn lên thì hiện. ✕ tắt thanh dưới và vẫn tắt sau khi tải lại. Lọc «Giảm từ 50%» cho thẻ nhỏ nhất -51%. Lọc ❤ ra đúng 1 thẻ. Console không có lỗi.
- Test: site flash, site deals và flash_remind: 29 passed. Có thêm test JSON khung và % giảm tự tính.

## 9. Số liệu, kiểu app và TikTok Shop (08/12): chủ bot «số liệu có đúng không», «UI còn nhựa, chưa webapp», «RioHub ổn thì làm luôn 2 sàn»
- **Đối chiếu số liệu:**
  - Trang chủ: 48/48 thẻ khớp `deals_pool` (giá, giá thường, % rẻ hơn, tiền hoàn, lượt bán, danh mục, nhãn thấp nhất 30 ngày).
  - Flash: nguồn `data_dealxk` lúc 11:14 còn sạch (5.997/6.000 món có `percent` đúng bằng % giảm tính từ giá). Từ khoảng 12:35, mỗi lần trả về, giá, `percent` và `amount` của từng món bị nhân cùng một hệ số ngẫu nhiên; `updated_at` không đổi. Có thể đây là biện pháp chống lấy dữ liệu, nên không giải ngược.
  - product-data và history của AddLiveTag chỉ có giá thường (`flashSale: false` kể cả món đang trong khung); Market Search không có trường flash. RioHub là TikTok, Affipad chỉ ký link.
  - Chủ bot chọn: hiện y như deal.html của AddLiveTag, ghi «Giá tham khảo».
- **Flash:**
  - `percent` lấy thẳng từ nguồn (làm tròn); ngoài khoảng 1–99 thì không hiện badge.
  - Thẻ có nhãn «Giá tham khảo». Hero và lưu ý ghi rõ giá chốt là giá trong giỏ lúc mở bán.
  - Khung sắp mở: «🔔 Nhắc tôi» là nút chính, «Xem trước» là nút phụ. Khung đang diễn ra: «Mua ngay» và «Hoàn qua bot».
- **Kiểu app:**
  - `site.css` viết lại: nền mint, thẻ phẳng có bóng mảnh thay viền dày, nút tông nhạt, chữ nhẹ hơn, hero tông sáng.
  - Thanh tab dưới cố định trên điện thoại: Shopee · Flash Sale · TikTok · Hoàn tiền. Menu trên ở máy tính có đánh dấu trang đang mở.
  - Chuyển trang mượt (`@view-transition`).
  - Khung dùng chung dựng bằng `_shell()`: bộ biểu tượng, header và tab bar điền vào `__ICONS__`, `__HEADER__`, `__TABBAR__`.
  - Bỏ thanh «Nhận deal» và nút ✕.
- **TikTok Shop** (`/tiktok`, `store_bot/site/tiktok.py`):
  - Nguồn: RioHub `GET /products/search` (thử thật 08/12: 20 món / từ khoá, có giá sàn / trần, lượt bán, điểm đánh giá, tồn kho; không có giá gốc nên không nói «rẻ hơn»).
  - Quét 10 danh mục × 3 từ khoá của Cashbot: 30 lượt gọi, khoảng 80 giây. Quét trong luồng nền, 6 giờ một lần.
  - Lọc món bán từ 50, đánh giá từ 4,5, còn hàng, ảnh từ CDN TikTok. Mỗi danh mục giữ 16 món: lần quét thật ra 160 món.
  - Tệp đệm `storage/db/config/site_tiktok_feed.json` để khởi động lại không trống.
  - Nút «Mua có hoàn» mở `t.me/zt_shopee_bot?start=tt_<id>`. `cashback_bot/service.py` `web_deal_url` đổi thành link TikTok để bot tạo link riêng như khi khách tự dán (Cashbot đang `tiktok_mode=all`).
- **Đo** (bản chạy thử 8093, dữ liệu thật, Pixel 5, CPU chậm 4×):
  - Trang chủ: thẻ đầu ở 365 px, CLS 0.
  - Flash: DOM 875 nút; bấm lọc 69 ms, «Xem thêm» 123 ms.
  - Cuộn trang chủ không có long task (có hay không có blur đều vậy).
  - Console không lỗi trên cả 4 trang.
- **Test:** site, tiktok và flash_remind: 36 passed (`tests/test_store_site_tiktok.py` mới 7). `test_cashback_bot` passed hết. `test_store_bot` chỉ còn 3 lỗi cũ.

## 10. Ẩn giá Flash (08/12): chủ bot so món «Dây Đuôi Chồn Trang Trí Noel»: web -77%, AddLiveTag -58%
- Đối chiếu món 23760124356 qua 4 lần lấy:
  - 11:14 (bản sạch): 49.140đ / 117.000đ, -58%, SL 580. Đúng như chủ bot thấy trên AddLiveTag.
  - Sau đó máy chủ mình nhận -84,1% / -97,44% / -39,44%, với SL 841 / 974 / 394: cùng một hệ số nhân mỗi lần.
  - Gửi kèm `X-API-Key` của chủ bot vẫn bị xáo: chỉ 38/6.000 dòng có % khớp với giá.
  - Người xem trên trình duyệt thấy số đúng, chỉ máy chủ mình bị xáo. Không vượt chặn; chủ bot không cần soạn tin gửi AddLiveTag.
- Chủ bot chọn **ẩn giá**:
  - Thẻ Flash bỏ giá, giá gốc, badge % và SL; thay bằng dòng «Giá Flash xem trên Shopee».
  - JSON gửi trình duyệt không còn giá / % / SL.
  - Bỏ lọc giá / %. Còn ♥ (nằm cạnh ô tìm) và sắp xếp Gợi ý / Ngẫu nhiên / Tên A–Z.
  - Nút giữ nguyên: đang diễn ra «Mua ngay» + «Hoàn qua bot»; sắp mở «🔔 Nhắc tôi» + «Xem trước».
- Kiểm: thẻ không còn chuỗi giá, badge % hay SL. «Xem thêm» lên 80 thẻ, lọc ♥ ra 1 thẻ, console không lỗi. Test 36 passed.

## 11. Hiện tiền hoàn trên thẻ Flash và TikTok (08/12): chủ bot «ok làm mục 1 đi em»
- **Cùng chính sách với Cashbot:**
  - `cashback_bot/web_policy.py`: poller Cashbot ghi chính sách hạng thấp nhất vào `bot_state['web_cashback_policy']` (chỉ ghi khi đổi hoặc sau 1 giờ).
  - Web chỉ đọc giá trị này (`store_bot/site/cashback.py` `PolicySource`, đệm 5 phút) và tính bằng chính `cashback_for` của Cashbot.
  - Chính sách thật hiện tại: v1.2, chia 60%, phí 0,98%, giữ thuế 10%.
- **Flash: hiện % trên giá trị đơn, làm tròn xuống.**
  - Hoa hồng lấy từ AddLiveTag product-data (`sure_commission`). Số này tính theo giá thường, không phải giá Flash, nên web hiện «Hoàn ~X%» thay vì số đồng.
  - Tra 40 món đầu mỗi khung, nghỉ 1,5 giây giữa các lượt, chạy luồng nền.
  - Đệm ở `storage/db/config/site_flash_commission.json` trong 24 giờ. Món không tìm thấy thì 6 giờ sau thử lại.
  - Thử thật 40 lượt mất khoảng 40 giây, tìm thấy 39 món, hoàn 1–9%.
  - Thẻ đang diễn ra:
    - Nhãn xanh «Hoàn ~X%».
    - Nút chính «Mua có hoàn ~X%» (mở bot); nút phụ «Mua ngay».
    - Sắp xếp «Hoàn nhiều nhất» (mặc định).
- **TikTok: hiện số đồng.**
  - Hoa hồng = giá thấp × tỉ lệ RioHub (như báo giá TikTok của Cashbot).
  - Nhãn «Hoàn ~1.575đ», nút ngắn «Mua có hoàn», thêm sắp xếp «Hoàn nhiều nhất».
- **Chưa có chính sách** (Cashbot chưa restart): thẻ không hiện số, nút giữ như cũ.
- **Kiểm:**
  - Bản chạy thử 8093 dùng bản sao DB và hoa hồng thật: Flash hiện ~9 / 7 / 7 / 6%, TikTok hiện ~1.575 / 5.343 / 3.151đ. Console không lỗi.
  - `tests/test_store_site_cashback.py` mới 5 test.
  - Chạy cả bộ: 224 passed. 3 lỗi `test_store_bot` là lỗi cũ.

## 12. Soát lại giá deal trang chủ + thử ChoCode (08/12): chủ bot «deal shopee cũng sai giá», «ok làm cả 2 đi em»
- **Giá trang chủ:**
  - Lịch sử giá AddLiveTag không bị xáo: gọi 2 lần ra cùng số. Lỗi là giá cũ, vì web lấy giá lúc quét và shop kéo giá lên lại trong ngày.
  - Soát trên kho thật lúc 08/12: 10/48 món đã lên giá (ví dụ «Đệm ngồi xe đẩy» 274.648đ → 329.648đ, «Downy 1L» 71.000đ → 101.000đ).
- **Sửa** (`store_bot/site/deals.py`, `PriceCheck`):
  - Mỗi 15 phút lấy giá mới nhất của mọi món đang hiện từ lịch sử giá AddLiveTag (ban đầu mỗi giờ; chủ bot hỏi «mỗi giờ thì lâu k em» nên rút còn 15 phút). Nguồn ghi lại giá khoảng mỗi giờ, nên giá mới lên web chậm nhất khoảng 1 giờ 15 phút. Lô 50 món một lượt, 48 món mất 0,6 giây.
  - Không còn rẻ hơn thường ngày 10% (ngưỡng `MIN_DROP` của Cashbot) hoặc hết suất Flash: ẩn.
  - Giảm thêm: hiện giá mới, tiền hoàn đổi theo cùng tỉ lệ.
  - Lỗi mạng: giữ lần soát trước, giờ sau thử lại.
  - Chỉ áp cho web. Tin 🔥 Deal của Cashbot vẫn đọc giá lúc quét.
- **ChoCode** (`https://shopee-api.chocode.com.vn`, header `X-API-Key`, key `CHOCODE_API_KEY` trong `.env`). Gọi thử 5 lượt bằng gói miễn phí:
  - `get_flash_sale_sessions`: được, ra đúng 5 khung 8/12 (12–15h … 21–24h) kèm `promotionid`.
  - `get_flash_sale_items`: 3 lần đều 429, `Shopee anti-abuse throttle (HTTP 418)`. Chưa có dữ liệu món Flash.
  - `get_product_info_batch` (2 món): được.
    - `price_vnd` = giá đang bán (Đệm 329.648đ, khớp AddLiveTag); `original_price` = giá gạch.
    - `price` / `price_display` = giá sau voucher sàn `MAUREFT12NEW100` −100k (229.648đ). Voucher này có thể chỉ dành cho khách mới, nên nếu dùng thì hiện `price_vnd`.
  - Kết luận: giá món lẻ dùng được. Món Flash chưa lấy được, chưa đủ cơ sở để mua gói.
- **Test:** `tests/test_store_site_deals.py` thêm 2 test. Site: 36 passed.

## 13. Soát giá deal bằng giá Shopee qua ChoCode (08/12): chủ bot gửi ảnh rèm «vẫn sai giá»
- **Món rèm 7545794832:**
  - Web: 22.000đ, «thường» 63.000đ.
  - AddLiveTag Flash: 154.350đ, giá gốc 245.000đ.
  - ChoCode (giá Shopee): đang bán 149.999đ, khoảng 49.999–245.000đ (đáy đã trừ voucher sàn).
  - Lịch sử giá AddLiveTag ghi 63.000đ suốt 30 ngày, hôm nay 22.000đ: sai thang. Soát bằng chính nguồn này (§12) không bắt được loại lỗi này.
- **So cả 48 món với ChoCode (1 lượt gọi lô): 21 món lệch.**
  - Nhóm 1, shop kéo giá lên: Đệm, Downy, Áo BYJANE…
  - Nhóm 2, AddLiveTag sai thang: rèm, rèm dán tường 33k → 99k, Reedle Shot 62,7k → 275,9k, quả tạ YAKO 40,9k → 96,5k, Vitamin B5 124k → 200,5k.
- **Sửa** (`store_bot/site/chocode.py` mới, `PriceCheck.from_keys`):
  - Có `CHOCODE_API_KEY` thì soát bằng `get_product_info_batch`, lô 50 món một lượt.
  - Giá lấy `price_vnd`. Không lấy `price`, vì trường đó đã trừ voucher sàn −100k.
  - Hết hàng (`is_sold_out` hay `stock` 0) thì ẩn. Áp cùng luật như §12: còn rẻ hơn thường ngày 10% thì hiện giá mới, không thì ẩn.
  - Lịch gọi: mỗi 2 giờ, và gọi ngay khi kho có món mới (cách lượt trước ít nhất 5 phút). Ước khoảng 810 lượt / tháng, vừa gói miễn phí 1.000.
  - ChoCode lỗi, hết lượt hay bị Shopee chặn: soát bằng AddLiveTag. Không có khoá ChoCode: AddLiveTag mỗi 15 phút như §12.
- **Thử trên dữ liệu thật** (offline, dùng phản hồi lượt gọi trên):
  - 48 món: giữ nguyên 22, đổi giá 7, ẩn 19.
  - Ví dụ đổi giá: Hatomugi 115k → 75k (-49%).
  - Ẩn: rèm, Reedle Shot, YAKO…
- **ChoCode đã gọi 7 lượt trong ngày 08/12.**
- **Test:** `tests/test_store_site_deals.py` thêm 4 test (đọc giá không voucher, lỗi 429, quay về AddLiveTag, gọi lại khi có món mới). Site và store: 178 passed. 3 lỗi `test_store_bot` là lỗi cũ.

## 14. Tăng món Tết + Góc sắm Tết `/tet` (10/12): chủ bot «làm tăng món Tết đi em, có thể làm 1 không gian để trưng bày tết không cần món giảm giá»

- **Tăng món deal Tết** (`cashback_bot/deals.py`): 3 danh mục Tết lên 16 từ khoá, mỗi lượt quét một nửa (`category_keywords`, giờ chẵn 8 đầu, giờ lẻ 8 sau; danh mục quanh năm giữ 5 / phần còn lại). Lượt bán tối thiểu cho danh mục Tết 30 (`SEASONAL_MIN_SOLD`, quanh năm vẫn 100). Mức rẻ hơn thường ngày vẫn ≥ 10%: deal vẫn phải rẻ thật. Thêm mỗi lượt: +9 lượt Market Search (3 danh mục × 3 từ khoá), ≤270 món lịch sử giá; product-data vẫn tối đa 10 món / danh mục.
- **Kho trưng bày** `bot_state.deals_tet_showcase`: gom từ chính dữ liệu lượt quét (không gọi thêm API): món Tết đánh giá ≥ 4,5, bán ≥ 30 / 30 ngày, còn hàng, có ảnh CDN Shopee, **giá nào cũng được**. Ghi từ khoá tìm ra món (`kw`) làm «góc». Giữ 26 giờ, tối đa 60 món / danh mục, bán chạy trước. Món admin bỏ (`deals_removed`) web không hiện.
- **Trang `/tet`** (`store_bot/site/ui/tet.html`, `tet_html`): đếm ngược tới Tết, chip 3 danh mục, hàng «góc» theo từ khoá khi đã chọn danh mục (`?goc=`), lọc ngân sách (`?gia=`), tìm, sắp xếp (bán chạy / đang rẻ / giá / đánh giá), JSON-LD 20 món, 20 món đầu + «Xem thêm». Thẻ: nhãn −X% khi rẻ hơn thường ngày ≥ 5%, «Đang cao hơn X%» khi đội giá ≥ 10%, không giấu. Nút chính vào Cashbot (`w_<shop>_<item>`), dòng phụ mua thẳng `an_redir` sub_id `WEBSAMTT`. Ngoài mùa trang hiện lời hẹn, mục «Sắm Tết» trên thanh điều hướng chỉ có trong mùa; lịch sale trang chủ có nút «Góc sắm Tết».
- Proof: commit `4ac319c2`; 8 test mới trong `tests/test_cashback_tet_deals.py`; 67 test deal / site đạt; ảnh chụp /tet điện thoại + máy tính bằng dữ liệu giả, chặn mạng.
- Chờ chủ bot: `systemctl restart cashback-bot cashback-zalo` (lượt quét mới gom kho trưng bày) và `systemctl restart store-api` (trang /tet). Sau restart, lượt quét đầu tiên mới có món; trước đó /tet hiện «Bot đang gom đồ Tết».
- **Live 10/12 14:00 VN** (sau restart 06:59Z): lượt quét xong, kho trưng bày 180 món (60/60/60), /tet trả 200, không lỗi log. 10 món đang rẻ ≥5%, 4 món đang đội giá ≥10%. Phát hiện: món bán quanh năm chiếm chỗ (nước lau sàn 28, quần âu nam 30, chân váy dài 22) trong khi hộp quà 7, giỏ quà 2, mứt 1, áo dài nam 1. Sửa `865d1ab0`: mỗi danh mục chia 60 chỗ lần lượt theo góc; /tet mặc định «Nổi bật» xen kẽ góc. Chờ restart lần 2.
- **10/12 chủ bot «get hết đồ nữ và đồ nam, công cụ dụng cụ tết»** (`4b0bd6b5`): danh mục theo mùa mới `tetdc` «🧹 Dụng cụ Tết» 16 từ khoá (nồi luộc / khuôn gói bánh chưng, lá dong, lau dọn, thang, đèn led, chậu cây…; nước lau sàn, bình xịt chuyển từ «Sắm Tết», thay bằng hoa mai giả, dây treo trang trí). Trong mùa Tết món của «Thời trang nữ / nam» quanh năm cũng lên góc Đồ Tết nữ / nam (`SHELF_FROM`, không gọi thêm API). Kho trưng bày tối đa 150 món / danh mục, chia đều theo góc. Thêm mỗi lượt: +8 Market Search, ≤240 món lịch sử giá. /tet qua Cloudflare nén brotli (482KB → 57KB). Chờ restart lần 3.
- **Lượt 15:00 VN (10/12), lượt đầu sau restart lần 3:** kho trưng bày 513 món (tetnu 150, tetnam 150, tetdc 118, tet 95), 33 món đang rẻ ≥5%; deal Tết 4 / 1 / 3 / 1 (tet / tetnu / tetnam / tetdc). Còn 28 món «nước lau sàn» cũ trong «Sắm Tết» (lượt 14:00, hết hạn sau 26 giờ). Áo dài nam ít món đạt chuẩn (1).

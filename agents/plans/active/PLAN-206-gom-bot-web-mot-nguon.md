# PLAN-206 — Gom chỗ rời rạc giữa Cashbot và web chondogiadung (một nguồn, dễ bảo trì)

- **Executor:** Claude Code (chủ bot giao trực tiếp 08/12: «ok làm cả 5 mục đi em»; vận hành bot theo ADR-067)
- **Trạng thái:** Xong 5/5 mục (08/12), chờ chủ bot restart
- **Nguồn:** rà soát sau PLAN-205 §13. Chủ bot hỏi «chỗ nào đang bị rời rạc cả bot và web … sau này maintain cho dễ».

## Phạm vi (5 mục, mỗi mục một commit có test)
1. **Giá deal một nguồn.**
   - Cashbot soát giá Shopee hiện tại (ChoCode, lỗi thì lịch sử giá AddLiveTag) cho các món còn hiện trong kho deal, ở mỗi lượt quét.
   - Kết quả ghi thẳng vào `deals_pool`: món lên giá hay hết hàng thì bỏ, món giảm thêm thì lấy giá mới.
   - Web bỏ bộ soát riêng (PLAN-205 §12–13), chỉ đọc kho.
   - Mục này đổi hành vi bot: tin 🔥 Deal không gửi món sai giá nữa.
2. **Mã link mở bot (`w_`, `tt_`, `f_`, `web`).** Một file `cashback_bot/start_links.py` vừa ghép vừa đọc mã. Web, `service.py`, `flash_remind.py` và JS trang Flash cùng dùng.
3. **Đọc kho deal một luật.** Một hàm trong `cashback_bot/deals.py` lo lọc (còn mới, admin chưa bỏ, danh mục hợp lệ) và xếp thứ tự (`upsell.deal_rank`, theo cờ admin). Bot và web cùng gọi.
4. **Bỏ hằng số chép tay.** Web import thẳng từ bot: danh mục deal (giữ nhãn ngắn của web), mẫu bỏ nhãn shop `PROMO_TAG`, địa chỉ product-data, khung 12 giờ.
5. **Tìm sản phẩm TikTok.** `RioHubSearch` chuyển vào `cashback_bot/riohub_client.py`, web import.

## Ngoài phạm vi
- Định dạng tiền khác nhau giữa web («22.000đ») và tin bot («22k»): cố ý, giữ nguyên.
- Thay đổi chưa commit của phiên khác trong `cashback_bot/deals.py`, `cashback_bot/service.py`, `tests/test_cashback_deals.py`: không đụng, chỉ commit hunk của plan này.

## Kiểm
- Test bot + web liên quan chạy hết mỗi mục.
- Mục 1 chạy thử với kho thật (bản sao DB, không ghi DB thật).

## Kết quả
1. **`93eb4af` Giá deal một nguồn.**
   - `cashback_bot/chocode.py` (chuyển từ web).
   - `deals.verify_prices` và `deals.recheck` chạy trong `scan` sau `merge`, trước khi lưu kho.
   - Bản ghi lượt quét có thêm `checked` (nguồn soát, số món soát / có giá / bỏ / đổi giá).
   - Cấu hình bot thêm `chocode_api_key` (`CHOCODE_API_KEY`).
   - Web bỏ `PriceCheck`; `store_bot/config.chocode_api_key` gỡ.
   - Chạy thử trên kho thật bằng phản hồi ChoCode đã lưu (không gọi thêm): soát 48 món, bỏ 19, đổi giá 7, kho 100 → 81. Rèm 7545794832 bị bỏ.
   - Lượt gọi ChoCode: 1 lượt mỗi lần quét (lô ≤ 50 món), 15 lần mỗi ngày, khoảng 450 lượt / tháng. Kho trên 50 món đang hiện thì 2 lượt.
   - Ban đêm (sau lượt 21:00 tới 7:00) không soát lại.
2. **`e5c6a68` Mã link mở bot.**
   - `cashback_bot/start_links.py` ghép và đọc `web` / `w_` / `tt_` / `f_`.
   - `service.web_deal_url`, `flash_remind.START` và web Python đều dùng file này.
   - JS trang Flash nhận mẫu `links.deal` / `links.remind` từ server thay vì tự ghép.
   - Test chạy hai chiều. Kiểm bằng trình duyệt ngầm: link trên trang chủ, Flash (khung đang diễn ra và sắp mở) và TikTok đúng mã, console không lỗi.
3. **`62f3beb` Đọc kho một luật.**
   - `deals.visible`: lọc (còn mới, chưa bị bỏ, danh mục hợp lệ, giá đọc được) và xếp theo `upsell.deal_rank`, có theo cờ admin.
   - `current_deals` và web `read_feed` cùng gọi. Web đổi thứ tự từ «% giảm» sang «tổng tiết kiệm» như bot.
4. **`7ccd1e8` Bỏ hằng số chép tay.**
   - Web lấy từ bot: danh mục (giữ 2 nhãn ngắn `SHORT_LABELS`), `PROMO_TAG`, `shopee_image` (đổi tên từ `deals._image`, thêm chặn dấu `"`), `FEED_FRESH`, địa chỉ product-data.
5. **`a926a2a` Tìm sản phẩm TikTok.**
   - `RioHubClient.search_products`. Web `RioHubSearch` chỉ còn duyệt từ khoá, dùng chung máy chủ dự phòng và chờ khi bị giới hạn của bot.
- **Cách commit:** chỉ phần của plan này. `service.py`, `deals.py`, `test_cashback_deals.py` đang có thay đổi chưa commit của phiên khác, nên áp cùng chỗ sửa lên bản trong index (`git update-index --cacheinfo`). Mỗi mục chạy test trên worktree sạch ở HEAD.
- **Test cả bộ bot + store trên HEAD sạch:** 1570 passed, 9 failed. Bản trước PLAN-206 (`ed2d158`) cũng hỏng đúng 9 test đó (ví chủ bot, đối soát, nhắc sale, CSV, 3 test `test_store_bot`): không có lỗi mới.
- **Restart:** `systemctl restart cashback-bot cashback-zalo store-api` (mục 1–3 và 5 có sửa `cashback_bot`).

## Bổ sung (08/12): soát giá 15 phút, cả ngày đêm; «giá tham khảo» (`1e0f291`)
- **Chủ bot:**
  - «phải theo shopee chứ lúc người ta có giá mới rồi mà mình vẫn giá cũ».
  - Chọn «kết hợp cả 2 … nền tảng api».
  - «hiển thị giá tham khảo, và đổi theo giá shopee».
- **`deals.price_check`** chạy từ `tick` mỗi 15 phút ngoài giờ quét, kể cả 21:00–7:00:
  - AddLiveTag (không tốn lượt) tìm món vừa đổi giá so với lần soát trước.
  - Có món đổi (cách lượt ChoCode trước ≥ 30 phút), hoặc quá 2 giờ chưa soát ChoCode: soát cả kho bằng ChoCode.
  - Hạn mức 30 lượt ChoCode / ngày, tính cả lượt quét (`bot_state.deals_price_check`): khoảng 900 lượt / tháng, trong gói miễn phí.
  - Giá AddLiveTag không ghi đè giá đã soát bằng ChoCode, vì một số món AddLiveTag ghi sai thang. Không có khoá ChoCode thì mới lấy giá AddLiveTag.
  - Lượt soát giữ cùng khoá `_running` với lượt quét, nên không ghi kho chồng nhau.
- **Món đã soát** có `checked` và `checked_by`. Giá luôn đổi theo Shopee; món không còn rẻ hơn thường ngày 10% hoặc hết hàng thì bỏ.
- **Hiển thị:**
  - Tin deal và 🔥 Deal hôm nay: «Giá tham khảo lúc HH:MM, Shopee có thể đổi khi bạn mở».
  - Web: thẻ có nhãn «Giá tham khảo HH:MM»; đầu trang «Giá tham khảo · soát HH:MM dd/mm»; dòng lưu ý ghi soát khoảng 15 phút / lần.
- **Test:** thêm 4 test (gọi ChoCode chỉ khi AddLiveTag thấy đổi, mốc 2 giờ và hạn mức ngày, không có ChoCode, nhãn web). Bản sạch: 120 passed.
- **Restart:** `systemctl restart cashback-bot cashback-zalo store-api`.
- **Đổi nhịp (08/12, sau ảnh bảng điều khiển ChoCode của chủ bot: khoá có 10.000 lượt, đã dùng 5):**
  - Soát thẳng ChoCode mỗi 15 phút, cả ngày đêm (`LIVE_EVERY` = `LIVE_GAP` = 15 phút).
  - Chặn trên 120 lượt / ngày. Ước dùng 111 lượt / ngày, khoảng 3.300 / tháng.
  - AddLiveTag vẫn đọc mỗi lượt (không tốn lượt), làm nguồn dự phòng khi ChoCode lỗi hay hết hạn mức.
  - Giá trên kho lệch Shopee tối đa khoảng 15 phút.
  - Chưa rõ 10.000 lượt là theo tháng hay dùng một lần. Nếu dùng một lần thì đủ khoảng 3 tháng.
- **Flash 10 phút + giờ cập nhật + tự tải lại tab cũ (`6a04966`):** chủ bot đồng ý 2 đề xuất sau ảnh trang AddLiveTag «Đã tải dữ liệu mới nhất».
- **Thêm deal (`a629c12`), chủ bot «sao deal ít vậy» → chọn A + B:**
  - Mỗi danh mục giữ 10 món / lượt quét (trước 5).
  - Bỏ điều kiện «thấp nhất 30 ngày», chỉ cần rẻ hơn thường ngày từ 10%. «Thấp nhất 30 ngày» chỉ còn là nhãn.
  - Sửa chữ web / tin bot không còn hứa «thấp nhất 30 ngày».
  - Trước khi đổi: 29 món đang hiện (2–5 / danh mục).
- **Sự cố 08/12 khoảng 16:00: `/flash-sale` lỗi 500.**
  - Mẫu `flash.html` đọc từ đĩa mỗi lượt đã có `__UPDATED__`, nhưng mã Python store-api (chạy từ 15:27) chưa điền.
  - Gỡ ngay: bỏ tạm `__UPDATED__` khỏi `flash.html` ở thư mục làm việc (không commit), cả 3 trang 200 trở lại.
  - Sửa gốc `0ad98c4`: chỗ trống chưa điền thì để rỗng và ghi log, không trả 500.
  - Sau khi chủ bot restart store-api: `git checkout -- store_bot/site/flash.html` để lấy lại giờ cập nhật.
- **Nút «Mua ngay» thẻ TikTok (`53b2af3`), chủ bot: «có link aff tiktok mà em»:**
  - Thẻ TikTok thêm nút phụ «Mua ngay» → `/tiktok/mua/<id>` → 302 sang link affiliate RioHub, sub_id `WEBTIKTOK` (hoa hồng chủ bot, khách không được hoàn). Nút chính «Mua có hoàn» qua Cashbot giữ nguyên, giống thẻ Shopee.
  - Link tạo khi khách bấm, nhớ 7 ngày ở `storage/db/config/site_tiktok_links.json`. Id không có trong danh sách → 404. RioHub lỗi → trang sản phẩm TikTok thường.
  - Kèm sửa: thẻ TikTok mất nhãn hoàn vì tệp đệm cũ chưa có hoa hồng → tệp đệm thiếu hoa hồng coi là cũ, quét lại ngay khi mở trang.
  - Test: 6 test mới; bản sạch 47 passed (test_store_site_*). 3 lỗi cũ ở test_store_bot.py không đổi.
  - Restart: `systemctl restart store-api`.
- **Giá Flash thật qua ChoCode (`681e54c`), chủ bot chọn mức A (08/12):**
  - Thử 2 lượt (chủ bot duyệt): `get_product_info_batch` 5 món khung 15–17h → 3/5 món mang đúng mã khung (`promotion_type` 302, `promotion_id` = mã khung), giá `price_vnd` là giá Flash. `get_flash_sale_items` vẫn bị chặn (418 anti-abuse) → danh sách món vẫn từ AddLiveTag.
  - Mức A: khung đang diễn ra tra 1 lần khi có người mở trang Flash lần đầu trong khung, 50 món / lượt (705 món = 15 lượt, ~75 lượt / ngày). Lỗi giữa chừng giữ phần đã có, thử lại sau 10 phút, tối đa 3 lần / khung; chặn trên 1.000 món (20 lượt) / khung.
  - Thẻ hiện giá, giá gạch Shopee, «Giá lúc HH:MM»; hết suất ghi «Hết suất lúc HH:MM» và xuống cuối. Khung sắp mở vẫn ẩn giá. Tệp đệm `storage/db/config/site_flash_prices.json`.
  - Test: 6 test mới; bản sạch 217 passed (3 lỗi cũ test_store_bot.py không đổi).
  - Restart: `systemctl restart store-api` (cashback_bot/chocode.py chỉ tách hàm, bot không cần restart).

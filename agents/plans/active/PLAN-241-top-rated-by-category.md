# PLAN-241 — Món đánh giá cao theo mọi ngành hàng trên web

Status: DONE (nạp 19/12) · Executor: Claude Code · Duyệt: chủ bot 19/12 («anh muốn hiển thị tất cả sản phẩm shopee có lượt đánh giá
cao lên web, các ngành hàng luôn» → «ok em làm đi»)

## Bối cảnh
- Lượt quét deal mỗi giờ 7:00–21:00 (`cashback_bot/deals.py`) đã đọc ~30 món / từ khoá × 10 từ khoá × 10 ngành (AddLiveTag
  Market Search, có số sao + bán 30 ngày) nhưng chỉ giữ món đang giảm thật (≤10 / ngành) → web có 50 món, Mẹ & Bé, Thú cưng trống.
- Mùa Tết đã có cơ chế trưng bày không cần giảm giá (`showcase` / `deals_tet_showcase`, trang /tet).
- Nguồn không có số lượt đánh giá (chỉ sao + bán 30 ngày); ChoCode có nhưng hạn mức nhỏ → không dùng hàng loạt.

## Scope
1. Bot (`cashback_bot/deals.py`): kho mới `deals_top_rated` từ chính dữ liệu lượt quét, KHÔNG gọi thêm API.
   Món ngành quanh năm: ≥4,8★, bán ≥100 / 30 ngày, còn hàng, có ảnh, đúng từ khoá; giữ 26 giờ; ≤150 / ngành, chia đều theo góc.
   `showcase` / `merge_showcase` nhận tham số mức lọc, giữ nguyên hành vi Tết.
2. store-api: `read_feed` đọc kho mới (`DealFeed.top`); `GET /api/site/top?cat=` (một ngành) + tóm tắt ngành cho trang chủ;
   `home_json.categories` gồm cả ngành chỉ có món đánh giá cao (trang /danh-muc của Mẹ & Bé, Thú cưng không còn 404).
   Nút mua thẳng sub_id riêng `WEBTOPRT`.
3. Web: /danh-muc/<nhom> = «Đang giảm giá» (nếu có) + «Đánh giá cao» (lọc theo góc, 48 món / trang, lưu ý mua qua bot);
   trang chủ thêm hàng «Đánh giá cao theo ngành hàng»; thẻ dùng chung với /tet (`components/ShelfCard.tsx`).

Ngoài scope: số lượt đánh giá, thêm từ khoá, hiện tiền hoàn sẵn trên thẻ (khách bấm Mua có hoàn tiền / Kiểm tra).

## Rollback
Web: revert commit + build store-web. store-api: revert + restart. Bot: kho mới chỉ thêm một khoá `bot_state`, bỏ qua được;
revert + chủ bot restart 2 bot.

## Đã làm (19/12, chưa nạp)
- Bot: `TOP_KEY`, `TOP_MIN_RATING` 4.8, `TOP_MIN_SOLD` = MIN_SOLD, `TOP_PER_CAT` 150, `TOP_KEEP` = SHOWCASE_KEEP;
  `build(top=…)` gom món ngành quanh năm qua `showcase(..., min_rating, min_sold)`; `scan` lưu bằng
  `merge_showcase(..., per_cat, keep_for)` (mặc định đọc lúc chạy, giữ hành vi Tết).
- store-api: `_shelf_item` dùng chung, `_top`, `DealFeed.top`; `home_json.categories` thêm `top`, `top_thumb`;
  `top_category` + `top_json`; `GET /api/site/top?cat=` (ngành lạ / theo mùa → 404 trước bộ đệm); sub_id `WEBTOPRT`.
- Web: `components/ShelfCard.tsx` (tách từ /tet), `components/BuyNotes.tsx` (quy tắc bot), /danh-muc/<nhom> có khu
  «Đánh giá cao» (#danh-gia-cao, lọc góc ?goc=, 48 món / trang ?trang=), trang chủ «Đánh giá cao theo ngành hàng»
  (đặt trên Deal hôm nay vì danh sách deal tự tải thêm), chip trang chủ chỉ đếm deal, chip trang ngành đếm cả món đánh giá cao.

## Proof
- pytest: store_site* + store_bot + cashback_deal* + tet_deals + cashback_web*: 368 passed, 3 failed như HEAD
  (test_public_site_is_landing_and_hides_api, test_public_site_reads_hosts_and_bots_from_settings,
  test_low_fatcat_wallet_still_sells_and_order_waits). Test mới: build gom món ngành quanh năm (bỏ 4,7★, bán ít),
  mức giữ riêng, API trang ngành (ngành chưa có deal vẫn có trang; lọc sao / lượt bán / cũ / lạc từ khoá / admin bỏ; 404).
- Bản sao :3100 + store-api giả :8191 (app thật, DB tạm dựng từ món thật, chặn mọi kết nối ra ngoài): Thời trang nữ
  126 món, 25 góc, lọc góc OK, 3 trang; trang chủ 8 ô ngành; 390px + 1280px không tràn, không lỗi trang; /danh-muc/khong-co 404;
  sitemap tự có trang ngành mới.

## Nạp 19/12 (chủ bot duyệt)
- Backup: data/backups/store-before-plan241-202612190544.sqlite, cashback-before-plan241-202612190544.sqlite.
- Restart store-api (/api/site/top 200, ngành lạ 404), build + restart store-web; chủ bot restart cashback-bot + cashback-zalo 05:46Z.
- Lấy bù một lần (scratchpad backfill_top.py: chỉ Market Search + lịch sử giá, không product-data, không gửi tin):
  2.917 món đọc → 1.426 món đạt (nữ 150, nam 150, làm đẹp 150, mẹ & bé 146, nhà cửa 150, điện tử 150, thể thao 150,
  bách hoá 150, thú cưng 100, đồ chơi 128 sau giới hạn 150/ngành).
- Tên miền thật: trang chủ 10 ô ngành; /danh-muc/me-be, /danh-muc/thu-cung (trước không có) 200, 48 thẻ / trang,
  lọc góc, khung lưu ý mua; 390px không tràn, không lỗi trang.

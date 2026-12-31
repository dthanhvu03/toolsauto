# PLAN-278 — Web: AI Store mua qua Zalo, bỏ bot Telegram

**Executor:** Claude Code (chủ bot giao trực tiếp 31/12/2026) · **Trạng thái:** đã nạp store-web 31/12

- **Lý do:** chủ bot chốt khách AI Store không nhắn Telegram nữa. Khu deal / hoàn tiền vẫn dùng @zt_shopee_bot như cũ.
- **Nút:** `components/ZaloBuy.tsx`. Còn hàng và «Hỏi shop» → «Nhắn Zalo mua»; hết hàng → «Hỏi Zalo khi có hàng». Là thẻ `<a>` mở `SHOP_ZALO_URL` (`lib/site.ts`); bấm thì chép câu có tên món ngay trong lượt bấm (`lib/copy.ts`), hiện thông báo; chép hỏng thì hiện nguyên câu, vẫn mở Zalo.
- **GA:** `buy_via_zalo`, `zalo_stock_inquiry` kèm `item_id`, `item_name`, `item_category`, `price`; `source_page` + UTM do `track` thêm. AI Store không còn gửi `buy_via_bot` (bot hoàn tiền vẫn gửi). `ai_store_view_item`: `cta_type` món hết hàng đổi `view_in_bot` → `ask_restock`.
- **Bỏ:** mã nguồn phiên gắn vào link bot (`withCampaign`, PLAN-260) vì link Zalo không mang tham số. Đường `/api/nguon` giữ lại cho tab cũ đang mở.
- **Chữ:** bỏ «nhận ngay», «trong bot», «số dư ví» ở /ai-store, trang món, trang chủ, mô tả Google.
- **Sửa kèm:** thẻ món «Hỏi shop» vỡ khung trên máy tính (kiểu `.ask` trùng trang Tra cứu) → `.panel.ask`.
- **Không đổi:** API Python vẫn trả `bot_url` (web không đọc nữa); trang Python cũ /ai-store khách không vào được (www chuyển 301 về web mới).
- **Proof (bản build riêng, cổng 3100, GA chặn tại chỗ):** tsc sạch, build đạt; bấm thử máy tính + điện thoại + chặn clipboard: đúng link, đúng câu, đúng sự kiện, không lỗi JS; 137 trang 200, 0 link @aipass_shop_bot, 0 nút sai, 0 chỗ in số điện thoại (rà trước khi sửa hai lỗi kiểu dáng); 6 cỡ màn hình 360–1920 không nút nào tràn.
- **Proof trên web thật 31/12:** 137 trang 200, 0 link bot cũ, 0 nút sai; bấm thử máy tính + điện thoại đúng link, câu chép, sự kiện.
- **Đổi số Zalo:** `SHOP_ZALO_URL` ở `apps/web/lib/site.ts`, build lại, restart store-web.
- **Chưa thử được:** Zalo trên điện thoại thật, quyền người lạ tìm qua số. Máy tính chưa đăng nhập Zalo thì link đòi đăng nhập trước.
- **Rollback:** revert commit, build lại, restart store-web.

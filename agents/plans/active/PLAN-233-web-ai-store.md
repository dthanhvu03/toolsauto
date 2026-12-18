# PLAN-233 — Tái cấu trúc web giai đoạn 3: AI Store lên web + TikTok theo AccessTrade

- Executor: Claude Code (chủ bot yêu cầu trực tiếp 18/12/2026)
- Tiếp PLAN-218 / 219 / 224. Trạng thái: chủ bot duyệt 18/12, đang làm.

## Hiện trạng
- Menu: Săn deal · Mã giảm giá · Hoàn tiền · Tra cứu đơn. Tab phụ: Deal hôm nay · Flash Sale · TikTok (+ Sắm Tết).
- AI Store chỉ có link ở chân trang; `/ai-store` là trang giới thiệu bot, cố ý không hiện giá (quyết định cũ).

## Làm
1. **Menu 5 mục** (máy tính + thanh dưới điện thoại): Săn deal · Mã giảm giá · Hoàn tiền · **AI Store** · Tra cứu đơn. Trên điện thoại 5 ô vừa một hàng.
2. **/ai-store = danh mục món**, đọc thẳng DB store (chỉ đọc, đúng danh sách khách đang thấy trong bot):
   nhóm như trong bot (ChatGPT, Claude, Gemini, Muse AI, Facebook…), mỗi món: tên, giá lẻ, bảo hành, «còn hàng / hết hàng / hỏi shop», mô tả gập.
   Nút **«Mua trong bot»** → `t.me/aipass_shop_bot?start=buy_<món>` (bot đã có sẵn). Món shop làm trực tiếp → nút «Hỏi shop còn hàng» mở bot.
   Thanh toán vẫn trong bot (ví / QR), web không nhận tiền. Không hiện giá vốn, nguồn, giá CTV, số tồn chính xác.
   Phần giới thiệu bot cũ chuyển xuống cuối trang.
3. **Trang chủ:** thêm khối «AI Store» 4–6 món nổi bật (còn hàng), link sang /ai-store.
4. **/tiktok:** sau PLAN-232 B5, món lấy từ AccessTrade, nút mua có link tiếp thị.
5. SEO: /ai-store vào sitemap (đã có), thêm dữ liệu cấu trúc Product/Offer cho món còn hàng.

## Không đổi
Đường dẫn cũ, luồng hoàn tiền, ô dán link, nút «Lấy mã giảm», giá bán trong bot.

## File dự kiến
`store_bot/site/__init__.py` (MENU, khối trang chủ), `store_bot/site/ai_store.py` mới, `ui/ai_store.html` mới, `ui/app.css`, `api_server.py` (route /ai-store), test site. Restart: store-api.

## Quyết định chủ bot (18/12)
- Q3: **hiện giá lẻ** (bỏ quyết định cũ «không giá»); không hiện giá vốn, nguồn, giá CTV.
- Q4: món hết hàng **vẫn hiện**, nhãn «Hết hàng», xếp cuối nhóm.

## Proof (18/12)
- Làm: mục 1 (menu 5 mục, chân trang giữ 3 nhóm), mục 2 (/ai-store = danh mục món, `store_bot/site/ai_store.py`, CSS `.ai-*` trong app.css), mục 5 (JSON-LD ItemList/Product/Offer cho món mua được). Chưa làm: mục 3 (khối AI Store trên trang chủ), mục 4 (chờ PLAN-232).
- `tests/test_store_site_ai_store.py` 2 test mới; sửa test menu / ui / deals theo menu 5 mục. `tests/test_store_site*.py` 130 đạt.
- Dựng trên bản sao DB store thật (chặn mạng): 34 món, 20 còn hàng, 12 hết, 2 hỏi shop. 390px + 1280px không tràn ngang, không lỗi JS.
- LIVE 03:44Z 18/12 (Claude restart store-api, chủ bot đồng ý; backup `data/backups/store-before-aistore-web-20261218T034448Z.sqlite`). 8 trang web 200; chondogiadung.id.vn/ai-store hiện món thật.

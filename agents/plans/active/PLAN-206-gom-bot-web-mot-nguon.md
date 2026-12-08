# PLAN-206 — Gom chỗ rời rạc giữa Cashbot và web chondogiadung (một nguồn, dễ bảo trì)

- **Executor:** Claude Code (chủ bot giao trực tiếp 08/12: «ok làm cả 5 mục đi em»; vận hành bot theo ADR-067)
- **Trạng thái:** Đang làm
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
(ghi khi xong từng mục)

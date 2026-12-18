# PLAN-225 — Đối soát TikTok, thuế TikTok, thẻ báo giá

| | |
|---|---|
| Trạng thái | Code xong 2026-12-16, chờ restart + kiểm thật |
| Duyệt | Chủ bot, 2026-12-16: «đồng ý, em làm cả 3 việc … tìm hiểu rồi làm, đừng sáng tạo cái mới» |
| Executor | Claude Code (chủ bot giao trực tiếp) |

## Vấn đề
Đơn TikTok RioHub báo đã trả nằm mãi ở «holding»: bộ đối soát chỉ khớp đơn Shopee và trigger DB cấm khoản TikTok vào ví.

## Cách làm (dùng lại bộ PLAN-075 / PLAN-101)
1. **Đối soát:** `tiktok_payout.py` gom đơn đã trả theo ngày trả (giờ VN) thành kỳ `tiktok-YYYYMMDD`, nhập bằng định dạng có sẵn. Xác nhận bằng `shopee_payout.confirm_bank` (Telegram hoặc lô trên web). Trigger `financial_lock_platform_*` cho phép thêm `tiktok`; trigger v2 vẫn đòi đơn nằm trong kỳ khớp. Ô gõ số chỉ có ở kỳ TikTok (mục 4); Shopee vẫn là nút «⚠️ Số khác».
2. **Thuế:** hoa hồng ghi sổ = số RioHub trả + thuế TikTok đã trừ (`isr`, `iva`, `pit`), như Shopee ghi trước thuế. `recalc_tax` sửa 2 đơn cũ, không nhắn khách.
3. **Thẻ báo giá:** «có thể thấp hơn», trang lưu ý nói rõ ước tính; khách mua món khác thì tin báo đơn không so giá hai món.
4. **Phí dịch vụ (bổ sung 17/12):** kỳ mới tự trừ 1,54% trên số sau thuế (`FEE_BPS`), suy từ 2 kỳ chủ bot báo: 4.416 → 68đ, 2.316 → 36đ. Hoàn khách không đổi. Lệch thì nút «✍️ Nhập số khác» (`set_received`), gõ số thực nhận. LIVE 08:06Z 17/12. Backup `data/backups/cashback-before-ttinput-20261217T080641Z.sqlite`.
5. **Tên sàn (17/12):** màn / tin của riêng đơn, kỳ TikTok không còn ghi «Shopee» (chứng từ, đối chiếu, chi tiết đơn, ví khách, tra link, tin báo khách, web); màn chung đổi tên «Kỳ thanh toán». Test `test_man_rieng_cua_don_tiktok_khong_ghi_shopee`. LIVE 08:43Z 17/12 (hai bot + Web_Dashboard, chủ bot đồng ý). Backup `data/backups/cashback-before-ttlabel-20261217T084244Z.sqlite`.

## Tỷ lệ báo giá: đã tra RioHub 2026-12-16 (chủ bot duyệt, 1 lượt đọc, 12 món)
- Giả thuyết «báo cao vì gộp thưởng / shop ads» **không đúng**: cả 12 món `observed_commission` có thưởng = 0, ads = 0.
- `observed_commission` là tỷ lệ của đơn gần nhất nên đổi theo thời gian: sách dán lúc tạo link 21%, nay 6%; pin UGREEN 7% → 3,5%; nguồn di động 10% → 5%; miếng dán sẹo 8% → 4%. 5 món đã có đơn nay trùng đơn thật vì RioHub lấy từ chính đơn của mình.
- 4/12 món có tỷ lệ công bố (`commission.rate`) gấp đôi tỷ lệ đơn gần nhất; 2 món ăn vặt ngược lại (2% so với 5%); 6 món bằng nhau.
- Không lưu được hai tỷ lệ lúc tạo link nên chưa chứng minh được công thức nào sát hơn. Giữ công thức theo spec, thẻ ghi «có thể thấp hơn».

## Rollback
Trả code cũ rồi restart. Kỳ TikTok đã xác nhận thì đảo kỳ (`SettlementEngine.reverse`), khoản quay về «holding». Backup: `data/backups/cashback-manual-20261216T021616Z.sqlite`.

# PLAN-280 — Tách sàn TikTok khỏi Shopee

| | |
|---|---|
| Trạng thái | LIVE 06:08Z 31/12/2026 (chủ bot đồng ý) |
| Duyệt | Chủ bot, 31/12/2026: «tiktok hiện tại mình chưa làm sâu nên nó lộn với shopee hoài, viết lại sàn tiktok giúp anh» |
| Executor | Claude Code (chủ bot giao trực tiếp) |

## Lẫn ở đâu (đọc code + dữ liệu thật 31/12)
1. **Lẫn số:** 📊 Thống kê → khối Shopee cộng cả tiền đơn TikTok ở phần khách / anh (`stats._bot_split` không lọc sàn).
2. **Sai tên:** «Đơn mới … Shopee báo» ở 🧾 Đơn & hoa hồng, kể cả khi đơn mới nhất là TikTok.
3. **Lẫn danh sách:** Duyệt hoa hồng, Kỳ thanh toán (Telegram + web) trộn hai sàn.
4. **Không tách tiền:** lãi, chờ trả chỉ có một số cho cả hai sàn.
5. **TikTok thiếu màn:** 🎵 TikTok Shop không có đơn, không có tiền, không cảnh báo đơn chờ lâu (Theo dõi đơn chỉ xét Shopee).
6. **Gốc:** tên sàn đổi bằng thay chữ ở nhiều chỗ, mỗi chỗ một cách nhận sàn.

## Cách làm
1. `platforms.py`: một nơi duy nhất cho tên sàn, icon, cách nhận sàn từ mã đơn / mã kỳ.
2. Hàm tiền nhận `platform`; khối Shopee chỉ tính Shopee.
3. Telegram: màn Shopee chỉ có Shopee; 🎵 TikTok Shop thành khu riêng: tiền, đơn, kỳ, đồng bộ, chế độ, đơn chờ lâu.
4. Web /console: chọn sàn ở Hoa hồng từng đơn, Đối soát, Doanh thu.

## Giữ nguyên
Ví khách, công thức hoàn, bộ đối soát, tên bảng DB (`shopee_conversions` có cột `platform`). Không sửa dữ liệu, không đổi DB.

## Rollback
Trả code cũ rồi restart. Không có migration.

## Proof (31/12)
- 2.066 test liên quan đạt (564 + 777 + 725); test mới `tests/test_cashback_platforms.py`.
- Bản sao dữ liệu thật: khối Shopee 557.085đ → 542.235đ (lệch 14.850đ = 4 đơn TikTok); tổng, thực nhận 163.706đ, quỹ 293.197đ giữ nguyên.
- Web 3 trang × 1360 / 390px: không tràn ngang, không lỗi JS.

## Đưa lên
1. `cd apps/console && PATH=/opt/node22/bin:$PATH npm run build` (ghi thẳng `static/console`, chỉ chạy cùng lúc restart Web_Dashboard).
2. `systemctl restart cashback-bot cashback-zalo` và `pm2 restart Web_Dashboard`.

## Chưa làm
- Phần tạo link TikTok còn nằm trong `service.py`; chạy đúng, chưa tách file.
- Tăng trưởng, phễu khách, nhóm hàng vẫn tính chung hai sàn.

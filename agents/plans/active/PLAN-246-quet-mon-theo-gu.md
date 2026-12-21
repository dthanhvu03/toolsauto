# PLAN-246 — Bot quét món riêng cho từng gu
Executor: Claude Code (chủ bot duyệt trực tiếp 21/12/2026: «muốn sản phẩm lên, user có sự lựa chọn»).
- Lý do gu ít món: bot chưa từng tìm theo gu; mỗi ngành giữ tối đa 150 món; lọc 4,8★ / bán 100.
- `cashback_bot/gu_scan.py`: 15 gu, mỗi giờ 3 gu luân phiên, mỗi lần nửa số từ khoá; 4,5★, bán ≥30 / 30 ngày; giữ 150 món / ngành / gu trong 26 giờ (`bot_state.deals_gu`).
- Chạy sau lượt quét deal, lỗi không ảnh hưởng deal. Không gửi tin khách. Loại đồ trẻ em, đồ lót, đồ ngủ, đồ bầu.
- `GET /api/site/gu?gu=` (store-api) → kho web `web/lib/search.ts` (trang gu + ô tìm kiếm).
- Nạp: cashback-bot (chủ bot restart), store-api, store-web.

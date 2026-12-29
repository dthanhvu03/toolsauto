# PLAN-277 — Web: nút mua Shopee / TikTok gửi mã món về GA

**Executor:** Claude Code (chủ bot giao trực tiếp 29/12/2026) · **Trạng thái:** đã nạp store-web 29/12

- **Lý do:** GA chỉ biết khách bấm «Mua có hoàn» ở sàn nào, không biết món nào.
- **Sửa:** `cashback_open`, `cashback_link_create`, `marketplace_outbound_click` kèm `item_id` (tên không dấu + mã món), `price_vnd`, `cta_type`. Dùng lại đúng các thứ nguyên GA đã tạo ở PLAN-260, không phải tạo thêm.
- **`cta_type`:** `cashback_button`, `cashback_image`, `cashback_bar` (thanh mua sát đáy), `cashback_link` (bấm link vừa tạo), `direct_button`, `direct_image`, `direct_skip` («Mua luôn, không nhận hoàn tiền»).
- **Không gửi:** link món; món khách tự dán ở `/kiem-tra` mà không có trong kho web; món khi khách đăng nhập xong được đưa sang `/vi`.
- **Đọc báo cáo:** lượt muốn mua = `cashback_open` + `marketplace_outbound_click` có `destination_type = product` và `cta_type` khác `direct_skip`. `direct_skip` và `cashback_link` là bước sau của cùng một lượt, cộng vào là đếm hai lần.
- **Proof:** tsc sạch, build đạt; bấm thử 8 loại trang, 100% nút mua có mã món, không gói nào chứa link; gói GA bị chặn tại chỗ nên không làm bẩn số liệu.
- **Rollback:** revert commit, build lại, restart store-web.

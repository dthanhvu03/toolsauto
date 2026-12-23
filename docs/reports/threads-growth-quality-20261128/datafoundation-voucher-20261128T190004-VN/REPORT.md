# Data Foundation — nguồn link Shopee và voucher MXH

Observed: 2026-11-28T19:00:04.275608+07:00. Scope: source inventory and owner requirement recording only. No production DB write, provider API call, browser operation, public send, process operation, commit or push. Root inspection used source only; the independent reviewer also reported a read-only SQLite inventory. That observation is not voucher redemption proof.

## Yêu cầu chủ bot

Bổ sung vào Data Foundation khả năng tạo link Shopee gắn voucher MXH (chủ bot nêu mức 22%) để nhánh Threads có đủ thông tin sản phẩm, link và điều kiện ưu đãi. Đây là yêu cầu cần Anti chốt scope/location/acceptance; không tự giao code, tạo schema hay mở pha 2–5 của PLAN-200.

## Nguồn đã đối chiếu trực tiếp

- `cashback_bot/affipad.py:30–56,81–141`: nhận diện marker Meta, đọc kênh fb/ig, chọn preset và gọi `sign_tracking_only`. Marker chỉ là kiểm tra hình dạng URL; không phải xác thực chữ ký hoặc quyền dùng voucher.
- `cashback_bot/service.py:969–1002`: tạo affiliate URL, rút gọn qua bridge/fallback rồi ký Meta nếu có AffiPad; ký thất bại quay về affiliate `an_redir` thông thường. Nhánh này thuộc luồng khách hiện có, không được gọi lại bằng cách giả danh khách để lấy link cho Threads.
- `cashback_bot/voucher.py:66–74,219–237` và `cashback_bot/db.py:776–794`: relay `voucher_posts` có code/name/discount/max_discount/min_spend/used_percent/url/status/created_at/updated_at. `status=live` là trạng thái tin nguồn, chưa chứng minh điều kiện checkout hiện tại của từng khách/sản phẩm.
- `app/features/threads/growth/content.py`: nguồn deal đã có là `load_deals()`/`bot_state.deals_pool`; link deal cache không tự có Meta voucher hoặc attribution Threads.
- `agents/plans/active/PLAN-174-affipad-fb-voucher.md`: lịch sử thử/owner-confirm 17/11/2026, không phải proof voucher 22% vẫn hoạt động ngày 28/11.
- `agents/plans/active/PLAN-104-cashback-voucher-relay.md:85`: mô tả Instagram 22% là dữ liệu lịch sử. Không lấy ngày hết hạn xa trong bản ghi này làm cam kết chiến dịch còn lượt/đang áp dụng.
- Inventory filename và nội dung source/docs/agents chưa thấy module/file canonical tên Data Foundation. Không dùng nhầm `docs/GENZ_VOICE_FOUNDATION_V1.json` hoặc membership foundation. Anti cần xác định điểm tích hợp trước code.

## Các nhóm dữ liệu cần có — yêu cầu, chưa phải migration được duyệt

1. **Sản phẩm:** khóa shop/item, URL chuẩn và tham chiếu catalog; bằng chứng/độ mới của thông tin sản phẩm và giá.
2. **Link:** link affiliate thường và link Meta là hai biến thể riêng; provider, thời điểm tạo, kênh tracking fb/ig, kênh phân phối Threads, tham chiếu campaign do hệ thống quản lý. Không tái dùng sub-ID hay link cá nhân của khách. Giữ nguyên affiliate/sub-ID đã được kiểm chứng; tạo signed link sau khi hoàn tất tracking.
3. **Voucher:** loại social-media, mã nếu nguồn thực sự trả mã, tỷ lệ/mức giảm, giảm tối đa, đơn tối thiểu, phạm vi sản phẩm/shop/tài khoản/thiết bị/kênh, thời gian hiệu lực và tình trạng hết lượt khi có nguồn. Thiếu dữ liệu để unknown/null; không hardcode 22%, hạn mức hay lịch nạp mã. Tách voucher MXH, voucher shop, giảm giá sản phẩm và cashback; không tự cộng dồn hoặc suy giá sau mã.
4. **Bằng chứng:** nguồn, observed_at/verified_at, expires_at nếu có thật, và mức xác minh riêng cho tạo link / chữ ký / điều kiện voucher. Tạo link thành công không nâng voucher thành applicable. URL có marker Meta không nâng chữ ký thành verified. Kênh fb/ig trong URL không chứng minh hợp lệ khi phân phối trên Threads.
5. **Dùng trong nội dung:** chỉ nhắc con số ưu đãi khi có bằng chứng phù hợp, còn mới và đủ điều kiện liên quan. Nếu link ký lỗi thì ghi rõ affiliate thường và bỏ lời hứa voucher. Nếu voucher không rõ/hết lượt thì không tự động quảng bá 22% hay suy giá thanh toán. Giữ nguyên hàng rào exact-link/single-sender/quota/quiet-hours/unknown-send của Threads.

## Đối chiếu tài liệu nhà cung cấp công khai

Source checked read-only: https://docs.affipad.com/api (API Reference, trackingOnly).

Tài liệu mô tả tracking-only không resolve sản phẩm, không tạo/kiểm chứng affiliate của đầu vào; mỗi request thành công vẫn tiêu quota. `subId`/`subIds` bị bỏ qua trong tracking-only, nên phải gắn attribution trước bước ký. Tài liệu cũng cảnh báo redirect của shortlink có thể làm mất query; vì vậy POC cũ short→ký chưa đủ để coi toàn bộ hành trình voucher/attribution trên Threads đã được verify. Không gọi API authenticated hoặc tạo link mới ở lượt này.

Không tìm được nguồn Shopee chính thức xác nhận ưu đãi MXH 22% đang áp dụng cho sản phẩm/tài khoản cụ thể ngày hôm nay. Không dùng kết quả aggregator làm xác nhận live. Raw signed URL/payload/token không đưa vào nhật ký; nơi lưu signed link và retention cần được scope rõ.

## Bước tiếp theo cần Anti chốt

Xác định Data Foundation canonical và phạm vi backend/source files, schema/DTO tối thiểu, quy tắc freshness và proof cần có trước khi cho worker dùng link. Thử offline bằng fake HTTP/DB tạm: ký thành công nhưng voucher chưa rõ; ký fail; hết hạn/hết lượt; mức giảm hoặc trần thay đổi; đúng affiliate/campaign; không sửa query sau ký; không lẫn tracking-channel với distribution-channel. Bất kỳ live link-generation/verification/rollout nào là bước riêng theo giới hạn hiện hành.

Status: requirement and source evidence recorded; integration NOT implemented; live 22% eligibility NOT verified. PLAN/TASK In Progress and Anti Gate unchanged.

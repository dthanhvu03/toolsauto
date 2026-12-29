# PLAN-276 — Web: mọi Product JSON-LD đều có ảnh

**Executor:** Claude Code (chủ bot giao trực tiếp 29/12/2026) · **Trạng thái:** đã nạp store-web 29/12

- **Lỗi:** Search Console báo thiếu `image` ở `/ai-store/…-252`. Thật ra cả 135 trang món AI Store đều thiếu, vì nguồn hàng không cho ảnh.
- **Sửa:** mọi Product đi qua `apps/web/lib/product-ld.ts`; không có ảnh https tuyệt đối thì không xuất Product. Món AI Store có ảnh riêng `/ai-store/<món>/anh` (1200×1200: tên, nhóm, bảo hành; không có giá, không logo hãng), dùng cả ở trang món và ảnh chia sẻ.
- **Cảnh báo phụ:** thêm `description` cho mọi Product. `brand` chỉ khai khi tên món mở đầu bằng tên sản phẩm của hãng; bỏ «Mộc Deal» và tên shop Shopee khỏi `brand`, chuyển sang `seller`.
- **Không khai:** `gtin` (không có mã), `shippingDetails`, `hasMerchantReturnPolicy` (web chưa công bố chính sách nào).
- **Trang Python cũ** (không còn mở ra ngoài): áp cùng quy tắc, có hiệu lực ở lần restart store-api kế tiếp.
- **Proof (tên miền thật):** 199 trang đều 200; 210 Product (135 món AI, 45 deal, 30 ở trang chủ), 0 thiếu ảnh; tải thử 180 ảnh đều được. tsc sạch, build đạt, 146 test web Python đạt.
- **Rollback:** revert commit, build lại, restart store-web.

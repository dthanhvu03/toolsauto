# PLAN-252 — «Phối với món này» trên trang Kiểm tra

Executor: Claude Code (chủ bot duyệt kế hoạch 21/12/2026) · Trạng thái: đã nạp web 21/12

## Kiến trúc
- `web/app/kiem-tra` → `Outfits` (Suspense, không chặn giá / hoàn) → kênh web `POST /outfit` → `cashback_bot/phoi_do.py`. Đổi bộ: `/danh-muc/phoi-do` chỉ nhận mã món + lượt.
- AI (Gemini trực tiếp, bản lite, tối đa 150 ảnh / ngày) chỉ đọc ảnh món khách dán, nhớ ở bảng `web_outfit_tags`. Ghép bộ bằng luật (loại, nam / nữ, màu, gu, độ trang trọng, giá) từ kho sẵn có. AI hỏng → đọc nhãn từ tên.
- Không lưu bộ đã ghép (kho đổi mỗi giờ, ghép lại mất vài mili giây): chỉ một bảng, không phải hai như lúc trình bày.
- `gu_scan`: thêm nhóm quét «giay-tui» (12 từ khoá, chia nửa mỗi lượt), không hiện thành gu.
- Tắt: `WEB_OUTFIT=0` trong `.env`.

## Proof
- AI đọc 10 / 10 ảnh thật, 3–7 giây. Ảnh bộ ghép: `docs/research/plan-252/` (chỉ trên máy).
- Web thử 390 / 1280 với kho thật, AI giả lập: giá sau 0,7 giây, bộ sau 5,6 giây; đổi bộ, tờ mua, GA qua.

## Còn lại
- Khởi động lại `cashback-web` (bộ phối) và `cashback-bot` (quét giày / túi). Kho hiện có ít giày.
- 9Router đang trả 403, Xingchi báo lỗi xác thực: phần đọc ảnh dùng thẳng Gemini nên không dính.

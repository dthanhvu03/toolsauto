# PLAN-212 — «Tết này mặc gì?»: outfit Pinterest + món Shopee hợp người mua

- Executor: Claude Code. Chủ bot yêu cầu trực tiếp 10/12/2026:
  - «làm cái chức năng tết nay mặc gì, đưa ra thông số bản thân, để lựa chọn cho phù hợp, kết với AI»
  - «trên pinterest có nhiều outfit nên kết hợp với nó để đưa ra lựa chọn cho khách hàng»
  - «ok làm cách 1 RSS trước đi em»
- Liên quan: PLAN-205 (web chondogiadung, trang `/tet`), ADR-067 (Claude vận hành tăng trưởng 2 bot).
- Status: **Code xong (`58f6099d`).** Chờ chủ bot gửi link các bảng Pinterest + restart `cashback-bot cashback-zalo` và `store-api`.

## 1. Luồng

```
Bảng Pinterest chủ bot tự lưu ──RSS (mỗi 6 giờ)──► Cashbot: cashback_bot/outfits.py
   │  pin mới: tải ảnh i.pinimg.com vào file tạm → AI đọc ảnh (9Router, AIUseCases.describe_image) → xoá file
   │  AI trả JSON: các món trong bộ (loại, tên, từ khoá tìm), màu, phong cách, dịp, dáng người hợp
   │  mỗi món: tìm trong kho trưng bày Tết trước, thiếu thì AddLiveTag Market Search + lịch sử giá (không gọi Shopee)
   ▼
bot_state.tet_outfits (cashback.sqlite) ──đọc mode=ro──► store-api: trang /tet/mac-gi
   khách chọn: nam/nữ, chiều cao, cân nặng, dáng người, dịp, phong cách, ngân sách, năm sinh (màu hợp mệnh)
   JS trên máy khách: tính size (bảng cố định), mệnh và màu hợp, chấm điểm + lọc outfit. Không gửi số đo lên server.
```

## 2. Quyết định
| Việc | Chọn | Lý do |
|---|---|---|
| Lấy pin | RSS bảng công khai `https://www.pinterest.com/<tài-khoản>/<bảng>.rss` | Chủ bot chọn; không cần ứng dụng / mã truy cập. RSS trả ~25 pin mới nhất, pin đã đọc được lưu lại. API v5 làm sau. |
| Danh sách bảng | `storage/db/config/tet_outfits.json` | Quy tắc runtime config. Mỗi bảng: `rss`, `gender` (nu / nam), `label`. |
| Hiện ảnh | `<img src="https://i.pinimg.com/…">` + link «Xem trên Pinterest» về pin gốc | CSP trang chỉ cho script trong trang, không nạp được `pinit.js`. |
| AI | Chỉ đọc ảnh pin một lần (tối đa 10 pin mới / lượt). Khách không gọi AI | Không tốn AI theo lượt khách; trang không chờ AI. |
| Size, mệnh | Bảng cố định trong JS | AI hay sai số đo; ra kết quả ổn định. |
| Tìm món | Kho `deals_tet_showcase` trước, rồi AddLiveTag Market Search (≤20 món / từ khoá) | Nguồn đã được duyệt; không gọi Shopee / cầu nối 9224. |

## 3. File
| File | Việc |
|---|---|
| `app/core/ai/use_cases.py` | `AIUseCases.describe_image(prompt, image_path)`: trả chữ thô của mô hình đọc ảnh |
| `cashback_bot/outfits.py` (mới) | Đọc cấu hình, RSS, AI tách món, tìm món, `tick` |
| `cashback_bot/poller.py` | Thêm `("tet_outfits", …)` vào vòng định kỳ |
| `store_bot/site/outfits.py` (mới) | Đọc kho outfit read-only |
| `store_bot/site/__init__.py`, `ui/outfits.html` (mới), `ui/app.css` | Trang `/tet/mac-gi`, nút vào từ `/tet` |
| `store_bot/api_server.py` | Đường dẫn `/tet/mac-gi` |
| `tests/test_tet_outfits.py` (mới) | RSS, JSON AI, tìm món, tick, trang |

## 4. Proof
- Commit `58f6099d`. 12 test mới `tests/test_tet_outfits.py` (RSS, JSON AI, xoá ảnh tạm, khớp món, khoá lượt quét deal, tick, đọc kho, trang, đường dẫn); 46 test Tết / site đạt trên bản commit.
- Ảnh chụp `/tet/mac-gi` điện thoại + máy tính bằng dữ liệu giả, chặn mạng: nhập 158 cm / 50 kg / 1995 / nữ / chúc Tết → «Size gợi ý M · Mệnh Hỏa», 3 bộ hợp, có câu «Hợp bạn: …».
- Chưa chạy thật: chưa có bảng Pinterest, chưa thử AI đọc ảnh thật (sẽ thử ở lượt đầu sau khi có bảng).

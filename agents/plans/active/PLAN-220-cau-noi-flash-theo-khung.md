# PLAN-220 — Cầu nối đọc Flash Sale theo mã khung giờ (promotionId)

| Thông tin | Nội dung |
|---|---|
| Trạng thái | Đang thử |
| Người làm | Claude Code (chủ bot duyệt 12/12: «em thử làm theo đề xuất mình thử đi») |
| Liên quan | store_bot/site/flash_bridge.py (PLAN-205), PLAN-217 |

## Vì sao
Cầu nối chỉ mở `shopee.vn/flash_sale` mặc định nên chỉ thấy khung đang diễn ra. Link khung giờ có `promotionId`
(ví dụ chủ bot gửi: `shopee.vn/flash_sale?promotionId=531876553502990`) mở đúng khung đó, kể cả khung sắp mở.

## Cách làm (không đụng chữ ký)
Vẫn như cũ: Chrome đã đăng nhập mở trang, mã Shopee tự ký và gọi API, cầu nối chỉ đọc phản hồi `flash_sale/*`.
- `GET /api/flash_sale?promotion_id=<số>`: chỉ nhận chữ số (positiveId), sai thì 400 và không mở trình duyệt.
- Kết quả thêm `promotion_id` và `matched` (số món mang đúng mã khung) để biết trang có mở đúng khung không.
- Không thêm lượt gọi tự động. Web chưa dùng tham số này (bước sau, nếu lượt thử đạt).

## Scope
`scripts/shopee_bridge/{server,browser,buyer-read}.mjs` + test. Restart shopee-mcp, mở thử link chủ bot gửi đúng 1 lần.

## Proof
- `node --test`: 53 pass (thêm 2 test: chuyển đúng mã khung / từ chối mã sai; mở đúng URL khung và đếm món đúng khung).
- Restart shopee-mcp 04:26Z (pm2), health `implementation: toolsauto`.
- Lượt thử 1 lần 04:27Z `promotion_id=531876553502990`, 21 giây: đọc được danh sách khung (mã này là khung 10:00–12:00 ngày 12/12; các khung sau 12:00, 12:30, 13:00, 13:30 có mã riêng), rồi trang bị chuyển sang `/verify/captcha` trước khi tải món → 0 món. Không thử lại.
- Lỗi phát hiện: cầu nối báo «ok, 0 món» khi bị captcha giữa chừng → web (flash_bridge.py) không nghỉ COOLDOWN. Đã sửa: báo `captcha` (503) khi trang cuối là /verify và không có món; test thêm; `node --test` 54 pass; restart lại 04:28Z.
- Chưa kết luận được promotionId có mở đúng khung hay không (captcha chặn trước khi tới món). Thử lại sau khi hết captcha, cần chủ bot cho phép.
- 04:50Z chủ bot yêu cầu: dừng shopee-mcp, mở hồ sơ Chrome ở cửa sổ thường (open_affiliate_login.mjs, vào thẳng link khung) để chủ bot giải captcha; trang mở không bị chuyển captcha. 04:53Z bật lại shopee-mcp.
- Lượt thử thứ 2 (chủ bot cho phép) 04:54Z: 503 `captcha` sau 21,7 giây (bản sửa báo đúng). Không thử thêm.
- Bối cảnh từ log web: đọc Flash tự động (không promotionId) cũng chập chờn: 10–12/12 có lượt 12–29 món, nhiều lượt timeout; 12/12 02:08Z và 02:36Z «0 món» (nhiều khả năng là captcha bị báo nhầm thành ok, nay đã sửa). Captcha không do tham số promotionId gây ra.
- Kết luận hiện tại: chưa kiểm được promotionId có trả đúng món của khung không. Tham số giữ trong code, web chưa dùng.
- Lượt thử thứ 3 sau khi chủ bot kéo captcha lần nữa (04:59Z): 200 trong 6,7 giây, 13 món, `matched` 13/13 mang đúng mã 531876553502990 (khung 10:00–12:00). Ví dụ: TRESemmé combo 377.000đ (gốc 462.000đ, còn 59/126), khăn LOTUSTOWEL 59.000đ (gốc 120.000đ). → promotionId mở đúng khung. Bước sau (chưa làm): web đọc trước khung sắp mở bằng mã trong `sessions`.
- Captcha cho người kéo tay (chủ bot «em với anh thử», chủ bot vẫn kéo tay; cầu nối không phân tích/không tự giải): gặp captcha thì chụp `C:\Users\Admin\.shopee-mcp\captcha-latest.png`, giữ cửa sổ hiện và **giữ tab captcha mở** (trước đây phần xử lý lỗi đóng tab ngay). `node --test` 58 pass. Restart 05:31Z; lượt thử 05:32Z: 503 captcha, có ảnh (trang «Xác nhận để tiếp tục», kéo thanh trượt).
- Sau vá voucher (8505dcd1): 05:06–05:14Z 15 shortlink OK 0,1–0,4 giây, không còn lỗi 6 giây. 05:22Z có 1 lỗi HTTPError 0,0 giây không có dòng log cầu nối (lỗi trả ngay trước khi chạy job, nhiều khả năng link khách dán sai).

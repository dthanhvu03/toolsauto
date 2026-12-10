# Store: đường tới đơn bán có lãi đầu tiên và mốc 30.000đ

Ngày kiểm chứng: 26/11/2026, Asia/Saigon. PLAN-194/TASK-081.
Trạng thái: gói quyết định đã chuẩn bị; chưa đổi checkout, giá, tiền hoặc quyền chạy. Không phải PLAN triển khai mới, chưa phê duyệt mở bán. Giờ thử 09:30:55–10:30:55 đã đóng và được giữ nguyên.

## Quyết định đề xuất
Tập trung xác minh và mở đường bán cho đúng một SKU thay vì tiếp tục coi hoạt động đọc feed/comment là kết quả kinh doanh. Ứng viên đầu tiên là CapCut Pro Cá Nhân 6 Tháng (BHF), product21 trong catalog hiện có. Đây là ứng viên thẩm định, chưa phải lời chào bán hay xác nhận giấy phép.

Không xin lại quyền vận hành đại lý: PLAN-097 bước2 đã ghi chủ bot là đại lý FatCat và cho bán các món mở cho khóa. Cần lưu bằng chứng điều kiện nguồn/chuyển giao/bảo hành của đúng SKU; không tự kết luận toàn bộ catalog bất hợp pháp khi chưa có bằng chứng.

## Dữ kiện mới, không phải doanh thu dự báo
Snapshot chỉ đọc 10:49:39VN, cache sync10:49:25VN:

| Khoản | VND / số lượng |
| --- | ---: |
| Giá bán đang lưu | 234.000 |
| Cost đang lưu | 217.778 |
| Spread cache mỗi món | 16.222 |
| Tồn nhà cung cấp đang lưu | 8 |
| Ví FatCat cache | 92.309 |
| Hàng sẵn trong kho nội bộ, toàn Store | 0 |

Hai món: sales468.000 − cost435.556 = spread32.444. Muốn contribution thực còn30.000, tổng phí/hoàn/nghĩa vụ/chi phí trực tiếp chỉ được tối đa2.444. Chưa có bằng chứng phần chi phí này đạt mức đó. Ba món cho spread48.666 trước các khoản trên, không phải dự báo có3khách hoặc được phép mua.

Thiếu125.469 so với giá vốn cache một món; nếu prefund hai món thì thiếu343.247. Đây là phép tính thanh khoản, KHÔNG là yêu cầu nạp hoặc ngân sách được duyệt. Không coi ví92.309 là trần doanh thu cả ngày. Tiền khách vào ngân hàng/ví Store không tự nạp FatCat; không giả định vòng vốn tự động hoặc khả năng dùng Stars như tiền VND ngay lập tức.

Snapshot nhu cầu10:48:29VN:158khách nonadmin,1khách mới hôm nay,6khách hoạt động hôm nay,49khách hoạt động7ngày;0purchase-intent QR hôm nay,0yêu cầu hỗ trợ24h,0đơn pending. Hoạt động không đồng nghĩa nhu cầu mua hoặc quyền broadcast. Không có khách đang trả tiền/chờ hỗ trợ được ghi nhận để chốt ngay. Không chạy nudge.py cũ hoặc lặp lịch sale20:30VN.

## Ba đầu ra phải hoàn tất trước lời chào bán Store
1. Hồ sơ đúng SKU: hình thức giao/quyền sử dụng, chủ tài khoản, thời hạn thực, phạm vi bảo hành/hoàn và điều kiện nguồn. Dùng bằng chứng có ngày và nguồn, không biến tên BHF thành lời hứa bảo hành rộng hơn.
2. Thanh toán đúng luồng và giao được: Stars checkout cho hàng số trong Telegram; chặn nhận tiền khi không có khả năng giao. Chốt kinh tế Stars/chi phí chuyển đổi và thanh khoản thực trước đề nghị vốn hoặc giá. Không gửi khách ra ngoài để né quy tắc.
3. Chứng từ từng đơn: paid_at, delivered_at, payment charge, actual vendor charge/refund, phí, nghĩa vụ khách và nguồn attribution. Contribution dùng giá trị tiền được chứng minh; không lấy chi phí cache hoặc số dư Stars thay tiền VND đã xác minh.

## Gói triển khai cần PLAN/duyệt scope riêng, chưa thực thi
- Scope tối thiểu: một SKU đã xác minh, sau cờ mặc định tắt. Thêm invoice XTR, nhận/kiểm tra pre_checkout_query, xử lý successful_payment có chống trùng, lưu chứng từ và nối một lần sang fulfillment. Không coi pre_checkout được duyệt là đã thanh toán.
- Kiểm tra giao: đủ tồn/vốn/khả năng giao trước nhận thanh toán; ghi bền trạng thái trước gọi vendor; timeout giữ unknown, không mua/giao lại mù. Dùng request_id bền của luồng hiện có.
- Refund: lưu charge để có thể xử lý hoàn đúng phương thức. Viết/test đường xử lý trong môi trường cô lập; không tự gọi hoàn tiền thật. Không cộng/trừ lại ví khách cũ để giả lập thanh toán Stars.
- Tách dữ liệu Stars khỏi số dư VND, không sửa nghĩa ledger hiện có hoặc dùng một loại tiền cho hai đơn vị. Chọn schema/migration qua review kiến trúc/PLAN trước code; sao lưu và test bản sao DB trước mọi thay đổi cấu trúc.
- Tệp dự kiến cần review khi lập PLAN: store_bot/telegram_api.py, store_bot/bot.py, store_bot/db.py, luồng fulfill liên quan và tests cô lập. Customer-flow cần phối hợp Claude theoADR067; không coi đây là sửa bug nhỏ <=3file.
- Test phải gồm: sai SKU/giá/currency/payload bị chặn; hết khả năng giao trước trả tiền bị chặn; pre_checkout không gây giao; lặp successful_payment không trừ/giao hai lần; timeout giữ unknown; actual cost thiếu giữ contribution null; phân biệt phí/hoàn; bảo toàn ví và đơn VND cũ. Test không mua hàng/thanh toán thật.
- Production chỉ sau review/owner rollout, không tự restart. Mở đúng SKU khi từng gate có evidence. Không nới quota marketing để bù mục tiêu.

## Sau khi đường bán sẵn sàng
Tự tìm một nhu cầu đang mở phù hợp đúng SKU trong ngữ cảnh vừa đọc; đọc hết thread và phản hồi, minh bạch quan hệ vận hành, chỉ dùng link/offer được helper cho phép. Thay đổi allowlist Store link/copy phải có phạm vi và test riêng trước claim; hiện helper chỉ cho Cashbot URL nên không lách bằng comment không link để chào bán Store.

Ưu tiên xử lý câu hỏi/ý định do khách tự gửi vào bot khi xuất hiện. Nhắc lại khách chỉ sau xét opt-in, cap tuần và duyệt nội dung; không chạy broadcast để tạo số. Mỗi đơn ghi ba mốc: paid → delivered → contribution có chứng từ. Thời gian tới30k là kết quả cần đo, không hứa thêm một giờ khi các gate chưa đóng.

## Một quyết định cần chủ bot chốt
Duyệt mở phạm vi xử lý checkout Stars + chứng từ giao dịch cho một SKU đã xác minh, bằng PLAN triển khai riêng và phối hợp đúng owner luồng khách. Quyết định này KHÔNG duyệt nạp tiền, mua hàng, đổi giá, sửa ví hay restart; chỉ trình quyết định tiền sau khi sản phẩm/fees/nguồn/giao đã thành gói có số cụ thể.

## Evidence
- store-recovery-capacity-20261126.json: SQLite mode=ro/query_only, BEGIN→ROLLBACK, primary observed03:49:39Z; không vendor HTTP, DB mutations0.
- store-demand-triage-20261126T034829Z.json: aggregate sanitized, không xuất ID khách hoặc nhắn khách.
- Independent Codex read-only review10:47VN (03:47Z) agrees on candidate math, owner reseller authorization and missing checkout/receipt evidence.
- PLAN-097: owner reseller authorization. store_bot/telegram_api.py get_updates: message/callback only. store_bot/bot.py show_confirm/pay_by_qr: QR/wallet path. store_bot/api_server.py SePay: wallet credit, then existing order path. store_bot/upstream.py: products/balance/buy, no automatic funding method. Source read only.
- Telegram official documentation checked26/11/2026: https://core.telegram.org/bots/payments-stars and https://core.telegram.org/bots/api#sendinvoice. Requires XTR for digital sales in bots; invoice/pre_checkout/successful_payment/charge retention and refund method documented. No fixed VND reward or settlement timing assumed.

Không đổi policy/schedule/Store-saleshold, không lập lại giờ mục tiêu đã hết. Đây là đầu ra phục vụ quyết định tiếp theo, không phải đã bán được hàng.

# PLAN-202 — Nút Xem review trên thẻ link Shopee

| Thông tin | Nội dung |
|---|---|
| Mã kế hoạch | PLAN-202 |
| Trạng thái | Draft. Chờ anh duyệt rồi mới sửa code bot. |
| Người yêu cầu | Anh, 30/11/2026. Làm cho bot trước. Kênh review là việc sau, không nằm trong plan này. |
| Người thực hiện | Cursor, sau khi anh duyệt. |
| Liên quan | `scripts/shopee_bridge` đã có `GET /api/product_detail` và `GET /api/product_reviews`. PLAN-103 nút theo dõi giá. PLAN-105 mã shop. PLAN-177 cầu nối affiliate. |

## Đọc nhanh

Khách dán link Shopee và nhận thẻ tiền hoàn như hiện tại. Khi cờ review bật, thẻ Shopee còn ba nút: **Mua trên Shopee**, **Xem review**, **Mã giảm giá Shop**. Bấm review thì bot gửi một tin mới. Thẻ mua không bị xóa.

Hai khách bấm cùng một sản phẩm chỉ làm Shopee bị đọc một lần. Khách thứ hai dùng bản đã lưu hoặc đứng chờ đúng lượt đang đọc. Hai sản phẩm khác nhau đi lần lượt trên một browser. Không mở browser thứ hai.

Cờ `review_card_enabled` mặc định tắt. Tắt thì thẻ giữ nguyên bốn nút hiện tại.

## 1. Mục tiêu

1. Khách hiểu sản phẩm đang được khen và chê ở điểm nào, trong đúng mẫu đã xem.
2. Cùng `shop_id` + `item_id` thì chỉ một lượt đọc Shopee tại một thời điểm.
3. Tạo link mua không xếp sau một đống review đang chờ.
4. Không đọc được review thì nói lý do. Không bịa điểm khen, không chép tên người review.

## 2. Ngoài phạm vi

- Zalo, TikTok, tự đăng video, dàn ý video, lời thoại, bài viết kênh.
- Cart, like, follow, search, flash sale.
- Đổi cookie, đổi `PRODUCT_QUOTE_PRIMARY`, tắt hẳn module theo dõi giá.
- Kéo hết mọi review của sản phẩm có hàng trăm đánh giá.
- Mở hai Cloak trên cùng profile.

## 3. Thẻ link

Chỗ ghép nút đang nằm ở `cashback_bot/service.py` khi tạo thẻ và khi gửi lại thẻ cũ. Nút mua là URL trên `BotReply`. Nút giá là `watchlist.card_row`. Nút lưu ý nằm trong `messages._render_card` khi có tiền hoàn. Nút mã shop là `shop_voucher.card_row`.

Khi `review_card_enabled` khác `1`: không đổi thứ tự nút, không đổi callback cũ.

Khi cờ bằng `1` và thẻ là Shopee có `shop_id` cùng `item_id`:

- Giữ **Mua trên Shopee**.
- Không gắn **Báo khi giảm giá** và không gắn **Lưu ý trước khi mua** trên thẻ đó.
- Thêm **Xem review**, `callback_data` dạng `u:rv:{shop_id}:{item_id}`. Chỉ số, dài dưới 64 ký tự.
- Giữ **Mã giảm giá Shop** nếu cờ mã shop đang bật.

`/theodoi`, job báo giá của món đã theo dõi, và trang lưu ý trong **Hướng dẫn** vẫn còn. Hai nút chỉ biến mất trên thẻ Shopee lúc cờ review bật.

Bấm review trả tin mới. `service._handle_callback` để thẻ cũ đứng yên, cùng kiểu với lưu ý và mã shop.

TikTok không có nút review.

## 4. Một sản phẩm, một lượt đọc

Khóa là `shop_id` và `item_id`.

1. Bấm nút. Bot trả lời callback ngay: “Đang xem đánh giá”. Việc này xảy ra trước khi gọi bridge, để nút Telegram không xoay đến khi hết hạn.
2. Có bản `ok` còn hạn: gửi tin đã lưu. Không gọi bridge.
3. Đang có lượt đọc cùng khóa trong process bot: khách thứ hai chờ lượt đó, rồi nhận cùng nội dung. Không gọi bridge thêm.
4. Không có bản lưu và không có lượt đang chạy: một lệnh gọi `GET /api/product_reviews`.
5. Ghi kết quả rồi gửi. Khách đang chờ cùng khóa nhận cùng tin.

Hạn dùng: bản `ok` 6 giờ. Bản `captcha` hoặc lỗi đọc 15 phút. Hai mốc này là chọn để đỡ mở lại trang, chưa phải số đo tối ưu. Bảng cache ghi `fetched_at` để sau này đổi mốc mà không đổi dữ liệu cũ.

Bảng mới `product_review_cache` trong DB bot, tạo bằng `migrate()`:

- `shop_id`, `item_id`, khóa chính kép
- `status`: `ok`, `captcha`, `unavailable`
- `fetched_at`
- `report_json`: bản đã lọc, không có tên người review, không có URL ảnh, không có cookie
- `sample_count`

Bridge và affiliate cookie không nằm trong bảng này.

Một process Cashbot là giả định của bản đầu. Hai process cùng miss cache vẫn có thể đọc trùng một lần. Chưa thấy cần khóa DB ở bản này. Nếu lúc làm phát hiện hai poller, dừng và thêm khóa trước khi bật cờ.

## 5. Mẫu bản đầu

Một request, không lật nhiều trang:

- `filter=with_comments`, `page=1`, `timeout_ms` trong khoảng bridge đang cho phép, trần 20 giây ở phía bot.
- Response đã có histogram 1 đến 5 sao, tổng, số có chữ, số có ảnh hoặc video, và tối đa 6 review có chữ.

Tin gửi khách:

- Tên sản phẩm lấy từ thẻ link đã tạo, không lấy tên người review.
- Sao và tổng đánh giá đúng field trả về. Không gộp số 29 trên khối sản phẩm với số 79 của histogram thành một số.
- “Đã xem n review có chữ trong mẫu này.” Không viết như thể đã xem toàn bộ.
- Ý lặp lại chỉ khi cùng một ý xuất hiện từ 2 review trở lên, kèm số lần trong 6 review đó. Một review là trường hợp đơn lẻ.
- Phân loại chỉ được nêu khi review đó ghi biến thể.
- Câu: phân tích từ đánh giá người mua, không phải trải nghiệm tự dùng.
- Không có chữ: vẫn hiện histogram và nói mẫu này không có bình luận.
- `captcha`, timeout, `auth_required`: “Chưa xem được đánh giá lúc này.” Không có đoạn khen chê.

Chưa gọi lọc 1 sao, 2 sao, 3 sao, 4 sao ở bản này. Đó là bước sau, chỉ khi cache hết hạn.

## 6. Hàng đợi và captcha

`BrowserQueue` đang chạy một việc một lúc. Review dùng cùng browser với quote và short link.

Bản này không mở tab song song và không thêm browser. Hai món khác nhau: món đến trước đọc xong rồi đến món sau.

Giới hạn thêm ở bot, trước khi gọi bridge:

- Một khách, một review đang chạy.
- Quá một lần bấm review mỗi 20 giây cho cùng một khách. Lần bấm thừa nhận tin “Bạn vừa xem, chờ một chút”.
- Tối đa một review đang chờ bridge. Bridge đang bận thì nói đang bận, không xếp hàng dài phía sau link mua.

Bước sau, chưa làm trong đợt code đầu: hàng đợi bridge có hai mức, link mua và short link đi trước review còn đang chờ. Review đã bắt đầu mở trang thì chạy nốt. Chỉ làm bước này trước khi bật cờ nếu smoke cho thấy một lần review làm quote chờ quá 20 giây.

Captcha: ghi cache lỗi 15 phút, không kéo puzzle, không mở browser khác. Cửa sổ Cloak để bridge tự xử lý như route review hiện tại.

## 7. Việc cần code

1. `cashback_bot/product_review.py`: gọi bridge, cache, singleflight, ghép tin, escape HTML.
2. `cashback_bot/db.py`: bảng `product_review_cache` trong `migrate()`.
3. `cashback_bot/service.py`: gắn nút khi cờ bật, callback `u:rv:`, trả lời callback trước, gửi tin sau, không sửa thẻ mua.
4. `cashback_bot/messages.py`: nhãn nút nếu cần một chỗ dùng chung. Không đổi nội dung trang lưu ý.
5. `tests/test_cashback_product_review.py`.
6. Không sửa package npm, không sửa route quote, không restart Cashbot trong lúc viết test.

Cờ đọc từ `bot_state.review_card_enabled`. Thiếu key hoặc khác `1` là tắt.

## 8. Kiểm tra

Dùng DB `:memory:` hoặc file test. Bridge là hàm giả, không mở Cloak.

- Cờ tắt: thẻ vẫn có nút giá và nút lưu ý như test hiện tại.
- Cờ bật, có shop và item: có `u:rv:`, không có `u:pw:a:`, không có `u:tip`, vẫn có nút mua và nút mã shop.
- TikTok hoặc thiếu item: không có nút review.
- `callback_data` ngắn hơn 64 ký tự.
- Cache còn hạn: số lần gọi bridge bằng 0.
- Hai người chờ cùng khóa: số lần gọi bridge bằng 1, hai tin cùng nội dung.
- Payload captcha: tin không có câu khen, cache trạng thái `captcha`.
- Review có chữ HTML: tin gửi đi đã escape.
- Một ý xuất hiện một lần không bị ghi là “nhiều người”.

Lệnh dự kiến: `python -m pytest tests/test_cashback_product_review.py tests/test_cashback_plan060.py tests/test_cashback_shop_voucher.py -q`

Smoke sau khi test máy xanh và anh bảo bật: một link Shopee thật, bấm review một lần, rồi bấm lại và xác nhận log bridge không có lần mở trang thứ hai trong hạn cache. Không bật cờ trước smoke.

## 9. Rủi ro

| Rủi ro | Loại | Xác suất | Tác động | Phòng | Phát hiện | Khắc phục |
|---|---|---|---|---|---|---|
| Review chiếm bridge, quote phải chờ | Vận hành | Trung bình | Trung bình, chậm nút mua | Một review tại một thời điểm, timeout 20 giây, cờ mặc định tắt | Log thời gian quote trong lúc bấm review | Tắt cờ. Bước sau cho quote đi trước |
| Captcha trên profile dùng chung | Kỹ thuật | Trung bình | Nghiêm trọng nếu làm quote hỏng theo | Cache, không mở trang lần hai, không browser thứ hai | Response `captcha` | Cache lỗi 15 phút, tắt cờ |
| Hai process cùng đọc một món | Kỹ thuật | Thấp | Nhẹ, thêm một lần mở trang | Giả định một poller. Nếu có hai process thì dừng | Hai dòng bridge cùng shop/item sát nhau | Thêm khóa DB trước khi bật |
| Khách hết đường bấm theo dõi giá trên thẻ | Con người | Cao khi cờ bật | Nhẹ, `/theodoi` vẫn còn | Chỉ ẩn nút khi cờ review bật | Thẻ thật trên Telegram | Tắt cờ là nút cũ trở lại |

Rollback: đặt `review_card_enabled` về `0`, restart bot nếu process đã giữ cờ trong RAM. Không xóa bảng cache. Không đụng cookie.

## 10. Xong khi

- Test mục 8 xanh.
- Cờ vẫn tắt trên DB đang chạy.
- Một smoke do anh cho phép: đúng sản phẩm, đúng số đã xem, bấm lần hai không mở Shopee thêm, quote sau đó vẫn có tên và giá.
- Chưa có smoke thì không ghi là đã xong với khách.

## Review

Chưa duyệt. Anh xác nhận plan này thì em mới sửa code.

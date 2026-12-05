# PLAN-202 — Review Shopee thành bài Threads

| Thông tin | Nội dung |
|---|---|
| Mã kế hoạch | PLAN-202 |
| Trạng thái | Anh duyệt 02/12/2026. Code so cặp đã có, cờ tắt, chưa có mã sản phẩm, chưa đăng bài. |
| Người yêu cầu | Anh. Bản 30/11 là nút Xem review trên thẻ link. Bản này bỏ nút đó. |
| Người thực hiện | Cursor, sau khi anh xác nhận bản này. |
| Liên quan | `GET /api/product_reviews` và `GET /api/product_detail` trên `scripts/shopee_bridge`. Bài riêng Threads đang có 3 suất/ngày. Data Foundation: không nhắc mức giảm khi chưa có bằng chứng. |

## Đọc nhanh

Không thêm nút trên thẻ Cashbot. Khách dán link vẫn nhận thẻ mua như hiện tại.

Review Shopee chỉ dùng làm nguồn cho bài riêng trên Threads, tài khoản `@us28qt`. Một suất so hai shop cùng một loại món, ví dụ polo SSIXMEN với polo POLOMANOR. Thiếu một trong hai shop thì lấy shop đồng hạng cùng loại đã có trong danh sách, không lấy shop lệch hẳn. Không thêm suất, không đổi giờ, không bật tài khoản khác.

## 1. Mục tiêu

1. Một bài so hai shop cùng loại món. Mỗi bên chỉ nói điều người mua khen hoặc chê khi bridge của bên đó trả về.
2. Thẻ link Telegram không đổi nút.
3. Đọc review không chặn khách đang tạo link mua.
4. Không đọc được review thì bỏ suất đó. Không bịa nhận xét, không chép tên người review.

## 2. Ngoài phạm vi

- Nút Xem review, callback `u:rv:`, tin review trong Telegram hoặc Zalo.
- Thêm suất đăng, đổi `11:45` / `17:30` / `20:15`, đổi quota reply, bật `@anlinh`, đổi giờ nghỉ.
- Kéo hết review, lật nhiều trang, lọc từng mức sao.
- Cart, like, follow, search, flash sale.
- Video, lời thoại, kênh review riêng.
- Mở browser thứ hai. Quote, short link và review vẫn dùng một hàng đợi bridge.
- Ghi mức giảm, giá sau mã, hoặc 22% vào bài. Data Foundation chưa có bằng chứng ưu đãi cho từng món.

## 3. Cặp shop

Một bài là một cặp, không phải một món. Cặp ghi sẵn: loại món, hai shop, và `shop_id` + `item_id` của từng bên. Ví dụ loại polo: SSIXMEN và POLOMANOR. Hai tên này là ví dụ anh đưa, chưa có trong code.

Cùng loại nghĩa là cùng nhóm món, polo với polo. Không ghép polo với giày. Đồng hạng cận chỉ là shop khác trong cùng danh sách của loại đó, khi một bên không đọc được review. Không tự tìm shop lạ trên Shopee và không tự suy hạng từ giá.

Một suất cần cả hai bên có chữ trong mẫu review và cặp chưa dùng cho một bài Threads. Một bên captcha hoặc không có chữ thì đổi sang shop đồng hạng trong danh sách. Không còn shop thay thì suất đó giữ bài editorial. Không đăng bài một shop.

Không lấy link cá nhân của khách. Bài không gắn link nếu chưa có link affiliate của shop cho đúng món.

## 4. Một shop, một lượt đọc

Khóa vẫn là `shop_id` và `item_id`. Một bài đọc hai khóa, lần lượt, không mở hai browser.

1. Có bản `ok` còn hạn: dùng bản đó, không gọi bridge.
2. Đang có lượt đọc cùng khóa: chờ lượt đó.
3. Chưa có: một lệnh `GET /api/product_detail` và một lệnh `GET /api/product_reviews?filter=with_comments&page=1`.
4. Xong bên thứ nhất mới đọc bên thứ hai.
5. Việc này chạy ngoài lúc khách đang chờ thẻ mua. Bridge bận với quote hoặc short link thì hoãn cả cặp, không xếp phía trước link mua.

Hạn dùng: bản `ok` 6 giờ. Bản `captcha` hoặc lỗi đọc 15 phút. Bảng `product_review_cache` trong DB bot, tạo bằng `migrate()`:

- `shop_id`, `item_id`, khóa chính kép
- `status`: `ok`, `captcha`, `unavailable`
- `fetched_at`
- `report_json`: bản đã lọc, không tên người review, không URL ảnh, không cookie
- `sample_count`

Bridge trả tối đa 6 review. Trường dùng được: `summary.rating_total`, `summary.stars` từ 1 đến 5, `summary.with_comments`, và mỗi review có `star`, `variant`, `comment`. Bỏ `author`.

## 5. Bài đăng

Một bài chữ trên `@us28qt`, đúng một suất trong 3 suất/ngày đang có. Bài đặt hai shop cạnh nhau, cùng loại món.

- Tên từng món lấy từ `product_detail` của đúng shop đó.
- Sao và tổng đánh giá của từng shop đúng field `summary` của shop đó. Không cộng hai shop thành một số.
- Mỗi bên ghi “trong 6 review có chữ của mẫu này.” Không viết như thể đã xem toàn bộ shop.
- Một ý của một shop chỉ được nêu là hay gặp khi ít nhất 2 review trong mẫu của shop đó nói cùng ý.
- Không kết luận shop nào thắng nếu hai mẫu không cùng một điểm để so. Không bịa form, vải, giá, hay độ bền khi review không nói.
- Chỉ nêu phân loại khi review của bên đó ghi biến thể.
- Câu công khai: đây là tóm tắt đánh giá người mua của hai shop, không phải shop đã dùng.
- Không tên người review, không ảnh review, không cookie.
- Không giá sau mã, không phần trăm voucher.

Cờ `review_threads_enabled` trong `bot_state`. Thiếu key hoặc khác `1` thì bài riêng giữ nguyên editorial hiện tại.

## 6. Việc cần code

1. `cashback_bot/product_review.py`: gọi bridge, cache, ghép ý từ tối đa 6 comment mỗi shop, rồi ghép một bài so cặp.
2. `cashback_bot/db.py`: bảng `product_review_cache` trong `migrate()`.
3. Danh sách cặp shop theo loại món, và chỗ chọn bài riêng của `@us28qt`: nếu cờ bật và cặp đủ hai bên, suất đó dùng bài so sánh thay một idea editorial. Không thêm bài thứ tư.
4. `tests/test_cashback_product_review.py`.
5. Không sửa nút thẻ link. Không sửa route quote. Không restart bot trong lúc viết test.

## 7. Kiểm tra

DB test là `:memory:` hoặc file test. Bridge là hàm giả, không mở Cloak, không đăng Threads thật.

- Cờ tắt: thẻ link và bài editorial không đổi.
- Cờ bật mà cặp không đủ hai shop: vẫn bài editorial.
- Cờ bật, đủ hai shop và cả hai có review chữ: một bài nêu tên hai shop, không có tên người review, không có phần trăm giảm, không tuyên bố shop thắng khi mẫu không so được.
- Một bên lỗi và còn shop đồng hạng trong danh sách: bài dùng shop thay. Hết shop thay thì không có bài review.
- Cache còn hạn: số lần gọi bridge bằng 0.
- Hai lần xin cùng món: một lần gọi bridge.
- Captcha: không có bài review.
- Một ý xuất hiện một lần không thành “nhiều người”.
- Suất đăng trong ngày vẫn không quá 3.

Lệnh dự kiến: `python -m pytest tests/test_cashback_product_review.py tests/test_threads_editorial.py -q`

Smoke chỉ sau khi anh bảo: một cặp thật, một bài lên `@us28qt`, log bridge không mở trang lần hai trong hạn cache, và một khách tạo link trong lúc đó vẫn nhận được tên cùng giá.

## 8. Rủi ro

| Rủi ro | Loại | Xác suất | Tác động | Phòng | Phát hiện | Khắc phục |
|---|---|---|---|---|---|---|
| Review chiếm bridge, khách chờ thẻ mua | Vận hành | Trung bình | Trung bình | Review không xếp trước quote và short link | Log thời gian quote | Tắt cờ |
| Captcha trên profile dùng chung | Kỹ thuật | Trung bình | Nghiêm trọng nếu làm quote hỏng | Không mở lần hai, không browser thứ hai | Response `captcha` | Cache lỗi 15 phút, tắt cờ |
| Bài nói quá số review đã xem | Khách hàng | Trung bình | Trung bình, mất tin | Mỗi shop 6 review, ý lặp cần 2 lần trong mẫu của shop đó | Đọc bài trước khi bật cờ | Tắt cờ, không đăng tiếp |
| Ghép hai shop khác loại hoặc tự phong shop thắng | Khách hàng | Trung bình | Trung bình | Chỉ cặp trong danh sách cùng loại; không kết luận thắng khi thiếu điểm chung | Bài polo đứng cạnh món khác loại | Tắt cờ, gỡ bài |
| Tái dùng link của một khách | Dữ liệu | Thấp | Nghiêm trọng | Không gắn sub-ID khách; thiếu link shop thì bài không có link | Bài có query của khách | Gỡ bài, tắt cờ |

Rollback: đặt `review_threads_enabled` về `0`. Suất sau trở lại editorial. Không xóa cache. Không đụng cookie. Bài đã đăng không tự xóa.

## 9. Xong khi

- Test mục 7 xanh.
- Cờ vẫn tắt trên DB đang chạy.
- Anh cho smoke một bài thật và một lần tạo link không bị review chặn.
- Chưa có smoke thì không ghi là đã đăng cho khách.

## Review

Anh duyệt bản so hai shop ngày 02/12/2026. Đã có `cashback_bot/product_review.py`, bảng `product_review_cache`, và chỗ chọn bài riêng chỉ chạy khi cờ `review_threads_enabled` bằng `1`. Cờ đang tắt. Danh sách shop còn trống vì chưa có `shop_id` và `item_id`. Chưa restart bot, chưa đăng Threads.

# Audit giọng reply Threads — 01/12/2026

Hoàn tất lúc 2026-12-01T11:35:55.351752+07:00. Giọng hiện tại thiếu nhất quán: có câu đùa ngắn, có đoạn tư vấn rất tròn trịa; một số công thức và dấu cười lặp thường xuyên. Logic tạo reply chưa đưa lịch sử trả lời của account vào lần viết mới và chưa kiểm tra chất giọng sau khi viết.

## Mẫu kiểm tra

Đọc 5 reply canonical đã đăng và 50 nháp gần nhất (29 approved, 21 draft), tạo từ 19:07 ngày 30/11 đến 11:22 ngày 01/12, giờ VN. Không gộp bài gốc, legacy hoặc lượt chưa rõ kết quả.

- Không có cặp trùng nguyên văn trong 55 câu.
- 27/55 câu dùng `=)))`; riêng nhóm nháp là 25/50.
- Nhóm nháp có độ dài trung vị 24 đơn vị cách nhau bằng khoảng trắng; 6/50 dài hơn 40, dài nhất 93. Đếm này chỉ để so độ dài, không phải điểm Gen Z.

| Ngữ cảnh | Reply thật và nhận xét |
|---|---|
| Dịch vụ video AI/slide — draft | “Có thêm vài mẫu video với slide thì mọi người dễ hình dung phong cách hơn á.” |
| Vay tín chấp — approved | “Có thêm lãi suất, kỳ hạn với bảng minh họa tổng tiền phải trả thì dễ cân nhắc hơn.” Khác chủ đề nhưng cùng khung “Có thêm… thì… dễ… hơn”. |
| Hỏi học tiếng Anh — posted | 86 đơn vị, 4 câu: kiểm tra trình độ → tập tình huống → học thử → so học phí → phân biệt chứng chỉ. Đúng chủ đề nhưng giống một đoạn tư vấn tổng hợp. |
| Hỏi 30 tuổi học marketing — approved | 93 đơn vị, 5 câu: trấn an → khóa nền tảng → dự án nhỏ → cân bằng cấp/thời gian/chi phí → xem đề cương. Vai tư vấn và nhịp triển khai gần ví dụ tiếng Anh. |
| Quà sáng đi làm — approved | “Một phần quà sáng, hai phần động lực đi làm =)))”. Trong nháp còn có “Nạp bún riêu trước, nạp việc sau =)))”: cùng đồ ăn → công việc → dấu cười. |

Một phản chứng cần giữ: reply tự đăng lúc 11:09 là “Lương tính bằng củ, nghị lực tính bằng tấn 🥲”, bám chi tiết đi 10 km/lương 5 củ, ngắn và khẩu ngữ. Kết luận là giọng chưa ổn định, không phải mọi câu đều thiếu chất giọng trẻ.

## Thiếu sót đã xác nhận bằng code

1. **Không biết account vừa nói gì ở các bài khác.** Worker chỉ truyền bài gốc và tối đa 6 lượt cùng nhánh. Memory lấy từ DB ở bước này chỉ dùng cờ từ chối tiếp thị. Model không thấy các công thức và dấu cười account vừa sử dụng. Bằng chứng: `worker.py:847–864,1186–1199`; `conversation.py:53–80,261–270,298–302`.

2. **Không kiểm tra lặp câu giữa các bài cho reply.** Dedupe khóa theo action/bài cha và native identity, không so text. Đường bài gốc có HISTORY và `near_duplicate`; đường reply không dùng ở bước tạo hoặc trước gửi. Bằng chứng: `social_storage.py:163–169,193–199`; `worker.py:1048,1095–1107,1194–1199`; đối chiếu `editorial.py:46–49,129–148`. Kiểm tra độ giống ký tự cũng chưa đủ bắt công thức giống nhau nhưng dùng từ khác.

3. **Bộ nạp giọng bỏ các hướng dẫn và ví dụ cụ thể.** Loader lấy owner instruction, rules, choice_rules, principles và rubric; bỏ `available_shapes`, `avoid_examples`, `default_strategy`, `observed_examples`. Kiểm tra prompt thật 5.051 ký tự: có owner instruction và đủ rules; không có hình thức reply “Bám một chi tiết…”, hướng xưng hô mặc định hoặc ví dụ đầu. Bằng chứng: `voice.py:88–126`; Foundation `413–438,794–822`. Vì vậy không được nói Foundation hoàn toàn chưa nối.

4. **Rubric mới là lời nhắc, chưa là bước kiểm chất giọng.** Một lần model vừa chọn hành động vừa viết 2–500 ký tự; sau đó hệ thống kiểm schema, lời bán, chủ đề và căn cứ. Revalidation kiểm hash/version/catalog/policy, không chấm độ tự nhiên hoặc bắt nhịp tư vấn lặp. Bằng chứng: `conversation.py:282–315,318–346`. Kiểm lại 5 receipt thật tiêu biểu: 5/5 vẫn đạt, 0 kết nối mạng. Điều này chứng minh cổng hiện tại không loại các câu đang bị chê về giọng; không đồng nghĩa nội dung của chúng sai.

5. **Chưa có bộ ví dụ được chủ bot chấm đạt.** Foundation `769–770` còn `owner_ratings=null`, `owner_approved_examples=[]`. Feedback hiện tại là nhận xét tổng thể; không tự điền thành điểm từng mẫu. Không thấy guard bắt viết trang trọng hoặc cấm slang. Chưa có bằng chứng để đổ nguyên nhân cho provider/model/temperature.

## Hướng sửa và hàng chờ

Cần cho mỗi lần viết xem một lượng reply gần đây có giới hạn; chọn một chi tiết hoặc góc đáp phù hợp; kiểm cả lặp câu và lặp cách chốt; dùng ví dụ cụ thể để giữ giọng theo ngữ cảnh. Không lấy việc thêm `á`, emoji hay `=)))` làm thước đo Gen Z.

Hiện có 31 opener approved và 74 draft. Publisher lấy 20 approved cũ nhất; text giữ từ lúc tạo, không viết lại khi đến lượt gửi. Ví dụ reply gửi lúc 11:09 đã được viết từ 21:58 tối trước. Chỉ sửa prompt sẽ không tự đổi hàng đã duyệt. Khi triển khai cần có cách review hoặc giữ lại draft theo phiên bản, không xóa bằng chứng gửi hay duyệt lại hàng loạt.

Scope sửa hẹp có thể bắt đầu ở `worker.py`, `conversation.py`, `tests/test_threads_growth.py` cho lịch sử reply và kiểm lặp, đồng thời giữ các cổng ngữ cảnh/quyền/fact/fence/proof. Nếu sửa luôn `voice.py` và test tương ứng, cần Antigravity/owner chốt rõ phạm vi vượt 3 file. Đây là đề xuất sau audit; chưa sửa code. Cần review batch mẫu trước/sau, vì unit test không chứng minh giọng tự nhiên hoặc tăng tương tác.

## Diễn biến runtime riêng

Worker PID 807168 vẫn online. Sau reply tự xác nhận lúc 11:09, có lượt mới `opener:us28qt:DgXqruQElVS` gửi lúc 11:16:56 VN và hiện `unconfirmed_observation`. Đây là diễn biến mới cần chẩn đoán riêng. Giữ chặn gửi tiếp; audit không gửi lại, đối chiếu, đổi trạng thái hoặc restart.

## Bằng chứng

Các file cùng thư mục: `canonical-replies-snapshot.json`, `canonical-style-audit-summary.json`, `pure-logic-verification.json`, `source-evidence.txt`, `audit-final-state.json`.

Chỉ đọc SQLite bằng mode=ro/query_only; không gọi model/browser, không thay source/config/quyền/process/dữ liệu sản xuất. 7 hash source/Foundation/roles khớp trước và sau. Không thêm test mới cho bước audit. PLAN-201/TASK-086 vẫn In Progress.

Execution Done. Cần Claude Code verify + handoff. Audit hoàn tất; chưa sửa chất giọng.

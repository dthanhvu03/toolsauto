# Morning shift — bốn agent theo PLAN-199

File thực thi: morning_shift.py; protocol nghiệp vụ: morning_analysis.py; bốn role và handoff: morning_agents.py. Bản PLAN-198 đã được owner áp dụng vào ca lúc 11:59 VN ngày 27/11/2026 theo current-status. Bản PLAN-199 mô tả tại đây mới triển khai trên đĩa và verify cô lập, không tự restart hoặc coi tiến trình hiện hành đã nạp nó.

Ca chạy tối đa 4 tiếng rồi thoát. Hai profile xen kẽ, mỗi vòng một profile. `@us28qt` là Shopee. `@anlinh_08_10` là Store. Không mở hai profile cùng lúc.

Số comment và số link không phải mục tiêu. Bộ đếm `shopee_sent` / `store_sent` chỉ ghi lần đã xác minh và kéo giãn nhịp nghỉ sau lần đó. Một lượt không gửi vẫn được ghi nếu có bài bị loại hoặc có hướng tìm tiếp.

## Bốn agent, một runtime

| Agent | Đầu vào / nhiệm vụ | Đầu ra có kiểm tra |
|---|---|---|
| Coordinator | Scope lane/account/ca cố định, mẻ bài, tóm tắt gần đây và budget | process/rest + lý do; code giao thứ tự Filter → Classifier → Action |
| Filter | Nguyên văn có giới hạn và khả năng phục vụ | Mỗi ID: keep boolean, trích dẫn, lý do giữ/loại |
| Classifier | Chỉ bài được giữ, có mapping về ID gốc | Facts-only: label/need/evidence/state/missing/can_help/product/reason và next_query |
| Action | Facts bất biến + support_facts/policy | Chọn tối đa một ID, action/reply/support/reason; được cấp capability gọi guarded executor |

Bốn agent có prompt/context/output riêng và cùng route hiện có. Một runtime/state writer quản lý tuần tự browser/profile; không tạo bốn process, scheduler hoặc tài khoản mới. Coordinator quản giao thức/job/ngân sách, model chỉ chọn process/rest trong scope đã cấp; không được tự đổi lane, lịch, quyền hoặc deadline.

Filter không được loại nhu cầu phù hợp chỉ vì policy gửi đang chặn; lý do giữ/loại lưu riêng, không biến reject thành nhãn khac/nhu cầu đã xác nhận. ID của các bài giữ được remap liên tiếp và lưu original_ids. Classifier chưa quyết định hành động: adapter thêm bo_qua/reply rỗng chỉ để validator kiểm facts, chưa ghi thành quyết định bỏ qua. Action không được sửa nhãn, need, evidence, state, missing, can_help hoặc product; code ghép riêng trường hành động và chạy validator hiện có lần nữa.

Chỉ kết quả cuối hợp lệ được học/tạo draft. Coordinator không được nghỉ hay loại cả mẻ; bài luôn sang Filter, Classifier và Action để các agent đó tự đánh giá. Filter loại hết có analysis_status=not_run, outcome filtered_out; không phải valid_skip hay bằng chứng không có nhu cầu. Lỗi bất kỳ role dừng pipeline với diagnostic đã redact.

## Dữ kiện, quyết định, giới hạn

Dữ kiện code đưa model: lane, tên món deal còn hạn/tên gói Store mà ví đang trả được, policy theo từng hành động, nguyên văn từng bài (tối đa 800 ký tự trước dấu báo còn nữa), bài cha và phản hồi liên quan khi đã đọc được, thời điểm nếu có, trạng thái ngữ cảnh, món code đã khớp, dấu hiệu đã giải quyết và `support_facts`. State riêng giữ nghiên cứu, bài đóng, replied, intent/unknown và hạn ca; model không sửa các chốt đó.

Đầu ra cuối vẫn là schema posts/choose/next_query qua strict validator của morning_analysis.py. Mỗi record có id/label/need/evidence/state/missing/can_help/action/reason_code/reason/product/reply, support cần cho ho_tro. Classifier và Action cung cấp các phần riêng, code mới hợp nhất; không còn một prompt model tự làm cả lọc, phân loại và soạn hành động. choose=0 giữ nguyên nhãn từng bài. Bộ đếm nguồn phân loại chỉ gồm bài qua Filter; số giữ/loại và nguồn ID gốc lưu riêng trong agent_workflow.

Code giữ: tài khoản, `claim` PLAN-194, hạn mức, khoảng cách, `unknown`, deadline, tín hiệu dừng, tuổi nháp, khớp món, và link. Model không sửa các giới hạn này. Không có điểm tự tin.

`bo_qua` lưu lý do và nghiên cứu. `doc_them` lưu việc đọc tiếp rồi đánh giá lại ở lượt sau của lane. `hoi_ro`/`ho_tro` có thể tạo nháp không link; `de_nghi` có thể tạo nháp kèm link bot. Nháp chỉ xuất hiện khi parser, ngữ cảnh, khả năng đáp ứng và policy cùng cho phép; nháp chưa phải đã gửi.

`hoi_ro` dùng hợp đồng câu hỏi hữu hạn do code quản lý theo dữ kiện thiếu. Câu trả lời phải khớp câu hỏi của trường đó; không nhận lời chào hàng, câu hỏi khác chủ đề hoặc mệnh đề thêm. Dữ kiện thiếu ngoài danh sách hỗ trợ bị từ chối, không chèn nguyên văn tùy ý vào câu công khai. `ho_tro` phải trích nguyên một dòng trong `support_facts`, và câu trả lời chỉ được là dòng đó. Dữ kiện Shopee hiện chỉ là có thể gửi link sản phẩm vào Cashbot để kiểm tra thông tin hoàn tiền, dựa trên `cashback_bot/messages.py:HOME`; không hứa tiền đã quyết toán.

Policy hiện chỉ có sổ chung cho `@us28qt`. Store `de_nghi` bị `store_sales_hold`; hỏi/hỗ trợ Store bị `store_account_guard_unavailable`. Việc có handler không cấp quyền gửi mới.

## Tìm kiếm

Trước khi tìm mới, runner kiểm tra handoff chưa hoàn tất của đúng lane/account. Snapshot hợp lệ được tiếp tục nguyên bản, không đọc browser hoặc tăng query_history lần nữa. Snapshot hỏng/không cùng ca thì báo analysis_error, không chuyển âm thầm sang tìm mới. Khi không có việc đang dở, danh sách câu có sẵn chỉ là khởi đầu; mỗi lượt chọn đúng một truy vấn:

- Ưu tiên `next_query` chưa dùng từ ba quan sát hợp lệ schema v2 gần nhất của đúng lane.
- Truy vấn model phải có lý do và `evidence_ids` gắn bài chưa giải quyết, `can_help=true`, thuộc khả năng/món code đã xác nhận; phải có từ chủ đề trùng nhu cầu/bằng chứng/tên món. Không URL, câu lệnh hay ký tự điều khiển; dài 3–100 ký tự, tối đa 14 từ.
- Không có hướng hợp lệ chưa trùng thì dùng câu khởi đầu chưa tìm, ghi đúng lý do: chưa có phân tích hợp lệ, lịch sử legacy/lỗi, hoặc đã đánh giá nhưng chưa có truy vấn hữu ích mới.
- Hết câu tìm thì lướt newsfeed, không bịa truy vấn từ bốn từ đầu bài. Bài newsfeed đã đọc không quét lại trong ca. Dòng nghiên cứu schema 1 không tính là đã tìm.

Lý do chỉ dựa quan sát đã kiểm tra. Không kết luận thị trường. `research` giữ 40 dòng mới nhất; `query_history` giữ 128 truy vấn mỗi lane. Mỗi quan sát có record từng bài, nguồn feed/truy vấn, trạng thái phân tích, kết quả hành động và chốt chặn. `buyer_posts` chỉ đếm nhãn hoi_mua + open + can_help + thuộc phạm vi; không dùng len(posts). Bài đã giải quyết được code nhận diện không thể bị model biến thành open/unclear hợp lệ. Bài tâm sự/ngoài phạm vi không tạo open_need chỉ nhờ một token. Feed có số liệu riêng, không gán người bán trên feed cho keyword.

`load_state()` gắn schema_version=1 cho research cũ chưa có version; chỉ v2 + analysis_status=valid được học. Bài hỏi rõ/hỗ trợ/đọc thêm chưa được chọn vẫn có thể được đánh giá lại. Giữ nguyên các hàng rào replied/closed/intent/unknown; `closed` không bị cắt theo research.

Newsfeed đọc tối đa 8 bài/2 lần cuộn; một truy vấn tìm tối đa 4 bài/1 lần cuộn. Mỗi query tối đa 2 bài và feed tối đa 2 trong danh sách trước Filter; trần tổng 6. Pipeline thành công dùng tối đa 4 HTTP requests, mỗi role đúng một attempt, không retry ReadTimeout ngầm. Request không gửi max_output_tokens, nên không có trần token đầu ra do code đặt. Nghỉ/lọc hết/lỗi thì dừng sớm. Bộ đếm attempt và token cap được persist trước request; đây là ngân sách cấp, không khẳng định token thực tế đã dùng. Callback HTTP pipeline tắt retry; helper ask_xingchi legacy ngoài pipeline vẫn giữ một ReadTimeout retry cho compatibility.

Mỗi run có deadline min(thời điểm tạo +180giây, ends_at). Code kiểm tra trước request và sau response, cấp timeout kết nối/đọc theo phần còn lại; quá hạn không chạy stage tiếp hay tạo hành động. Timeout đọc HTTP là khoảng chờ dữ liệu, không phải cơ chế hủy cứng theo tổng wall-clock khi server gửi nhỏ giọt; không cam kết mọi request chắc chắn kết thúc trong180giây. Deadline/stop trước submit vẫn do guarded executor kiểm tra riêng.

## Ngữ cảnh

Model nhận nguyên văn có dấu. Bản bỏ dấu chỉ dùng khi code so khớp.

Bài có văn bản nhưng thiếu bài cha hoặc dưới 15 ký tự vẫn có thể được model đề nghị doc_them; chưa đủ context_ready thì không gửi công khai. Việc đọc tiếp có TTL 15 phút, cùng ca, đúng URL. Code đọc payload trang đích, tối đa 40 bài liên quan để tìm quan hệ, giữ tối đa 3 phản hồi (mỗi phản hồi 300 ký tự) và phần bài cha. Không suy đoán nội dung ảnh/video; thiếu khả năng hoặc đổi đích thì blocked_capability.

Mỗi tổ hợp lane + URL + hash nội dung được đọc thêm tối đa một lần; bộ nhớ giới hạn 256 khóa. Pending được lấy ra và ghi state trước I/O để restart không lặp đọc vô hạn. Lượt context không tìm kiếm mới; đánh giá lại một lần. Nếu model tiếp tục doc_them thì context_budget_exhausted. Nội dung mới đổi hash mới có ngân sách mới trong giới hạn lưu. Bài có chữ «đã mua», «mua rồi», «đặt rồi» hoặc «xong rồi» không được chào.

Luồng thật chỉ dùng strict JSON parser; read_batch/read_decision cũ giữ cho compatibility, không fallback khi phân tích lỗi. Phân biệt valid, empty_output, invalid_json, invalid_schema, invalid_evidence, truncated_output, timeout, request_error. Lỗi không thành valid_skip và không sinh học đã xác nhận. choose=0 hợp lệ mới là valid_skip.

Request diagnostics follow-up2026-11-28: lỗi `RouteError` được lưu thêm category transport/http/response/route đã allowlist, tên transport cố định, HTTP status hợp lệ và request ID giới hạn128ký tự an toàn. Không lưu exception message, response body, URL, prompt hay credential. Không thêm retry hoặc đổi pipeline/public action. Record cũ chỉ có `request_error` không đủ để kết luận nguyên nhân mạng/provider. Build hiện tại có340combined tests/0socket attempts; proof tại runtime-fix-20261128/request-diagnostics-20261128T0450Z.

Diagnostic lưu trạng thái, độ dài, kiểu output, tối đa 8 lỗi (120 ký tự/lỗi), mẫu tối đa 240 ký tự đã lọc header/token/secret/URL. Không lưu raw reply chưa lọc. Không phục hồi được nguyên nhân 13 bo_qua cũ vì raw reply lịch sử không được lưu.

Mọi record, kể cả bo_qua, cần evidence ít nhất 8 ký tự trích nguyên văn đúng content đã đưa vào cho id đó, cùng nhu cầu/chủ đề và lý do cụ thể. de_nghi cần hoi_mua + open + can_help + missing trống; sản phẩm do code đối chiếu, không chỉ model tự nói khớp. Hành động công khai không được dành cho marketing/resolved. hoi_ro cần dữ kiện thiếu được hỗ trợ; ho_tro phải đủ dữ kiện. Phân biệt đủ đầu vào model (`model_input_count`), đã đánh giá (`analyzed_count`) và được thực hiện (`outcome`/`blocked`).

## Khớp món

Một token chung không đủ với deal. Cụm ít nhất hai từ đầu của tên món phải nằm liền nhau trong bài. Từ trong bài mà thuộc tên món khác thì món đang xét bị loại. Nhiều món còn lại thì không chọn.

Thời hạn đọc được một cặp số + đơn vị (`7 ngày`, `30 ngày`, `6 tháng`, `1 năm`, kể cả `7d`). Bài nêu thời hạn mà không đọc ra đúng một cặp thì kết quả là chưa rõ và không chọn. Không biến thời hạn chưa đọc được thành «không yêu cầu». Lợi nhuận không tham gia.

Khớp món cho de_nghi Store: bài chỉ kêu hỗ trợ, chưa có chữ mua / nâng cấp / gia hạn / đặt mua, thì không chọn gói để chào. Một từ tên dài ít nhất 5 ký tự đúng từ đầu của tên gói là đủ để xét tiếp, rồi thời hạn phải trùng. «CapCut một năm» không chọn gói 7 ngày. «Điện thoại Samsung» không chọn «TV Samsung» và không chọn ốp iPhone.

Link trên `@us28qt` chỉ là `https://t.me/zt_shopee_bot?start=p30k_cb_20261125`. Không dán URL Shopee. Bài có nêu món thì chỉ được gắn link bot khi còn đúng một deal khớp, và câu không được chứa URL khác. Link bot không phải URL của món. Bài không nêu món thì được gắn link bot. Store chỉ gắn `https://t.me/aipass_shop_bot?start=threads_ai_auto_anlinh` khi còn đúng một gói khớp.

Parser từ chối câu công khai có URL (http(s), www hoặc tên miền trần). compose còn xóa URL như một lớp bảo vệ trước khi chỉ chèn link bot do code quản lý; không dùng bước xóa để cứu một record công khai sai schema. Câu phải kết thúc bằng `.`, `?`, `!` hoặc `…`. Unicode hợp lệ được giữ.

## Handoff và phục hồi

agent_runs là namespace mới cạnh state cũ; không thay replied/closed/ready/intent/unknown/deadline hay ledger PLAN-194. Job gắn schema_version/run_id/lane/account/shift/end/snapshot hash; từng role có input hash, payload hash, parent handoff và timestamps. Lưu output đã validate, không lưu raw lỗi chưa lọc. raw_content/bài cha/context giữ cho source binding; prompt dùng content đã giới hạn, không nhân đôi nguyên văn dài.

Sau mỗi stage ghi checkpoint. Crash khi attempt còn inflight thì lần tiếp tục chốt lỗi, không gọi model lại cho attempt đó. Crash sau kết quả cuối nhưng trước khi áp dụng vào state có thể nhận lại cùng complete job mà không tốn bốn request mới. Sau khi học valid_skip, xếp pending_context hoặc ghi blocked_policy/cannot_help, runner lưu receipt handled cùng thay đổi state; kết quả đó không được replay mãi và không chặn việc đọc thêm.

Draft mới có workflow_version, agent_run_id và agent_handoff ràng buộc target, facts, text, action, scope và thời hạn. Chỉ Action nhận callback tới executor gửi cũ. Trước mở browser/claim phải kiểm lại chuỗi handoff và draft hash; mất/sửa marker không được hạ xuống legacy nếu còn job sở hữu draft. Draft PLAN198 thật sự có trước vẫn dùng đầy đủ executor/guard cũ.

Action ghi executing trước executor; nếu restart còn executing/intent/unknown thì giữ unknown, không gửi lại. posted_verified/closed/unknown là receipt đã tiêu thụ; replay không được gọi executor/claim thêm. blocked_policy trước submit có thể giữ draft để kiểm tra lại trong hạn. Handoff draft tối đa90phút hoặc ends_at, nhưng không nới điều kiện context freshness/spacing/quota của PLAN194.

## Gửi

Nháp tối đa 90 phút và `shift_started_at` phải đúng `started_at` của ca hiện tại. Nháp ca trước, quá hạn, hoặc món không còn khớp thì đóng `stale_draft` và không gửi.

Trước khi mở trình duyệt, lane Shopee còn đọc `continuous.status()`. Không được phép, hoặc không đọc được, thì không mở. Đây chỉ là bước chặn sớm.

Ngay trước cú bấm, code kiểm tra lại hết ca và tín hiệu dừng. Hết hạn hoặc đã dừng thì chưa bấm, đóng `not_submitted`. Lane Shopee sau đó gọi `continuous.claim`. Claim từ chối vì còn `unknown` thì giữ `unknown` và không bấm. Claim từ chối vì hạn mức, khoảng cách hoặc ngữ cảnh cũ hơn mức policy (hiện 900 giây) thì giữ nháp, không bấm. Claim cho phép thì mới ghi `intent` rồi mới bấm. Lane Store không ghi sổ `us28qt`.

Handle phải đọc trên trang: `@us28qt` hoặc `@anlinh_08_10`. Tên thư mục profile và handle cache không đủ. URL trang phải còn đúng bài đích kể cả khi ô soạn vẫn còn.

Sau claim/intent, lỗi, timeout, `reply` trả `None`, hoặc đóng trình duyệt thất bại đều thành `unknown`. `None` không phải đã gửi. Restart thấy `intent` thì chuyển thành `unknown`. `unknown` không tự gửi lại. `closed` không cắt ở 40 dòng.

`posted_verified` chỉ khi cùng lúc có: tác giả đúng handle, `parent_source` là `reply_relation`, `parent_code` lấy từ quan hệ reply trong payload chứ không gán từ URL trang đang mở, cả câu đã soạn nằm trong nội dung bắt được, và đúng link nằm trong nội dung đó. Với hoi_ro/ho_tro phải là câu không link, không xuất hiện URL. Lane Shopee còn phải `record` vào sổ PLAN-194. `record` thất bại thì giữ `unknown`, không gửi lại. Khi đó mới tăng bộ đếm và xóa nháp.

State ghi qua file tạm rồi đổi tên. File JSON hỏng làm ca thoát, không đổi thành state trắng, không gửi. File chưa có thì được tạo ca mới.

## Giờ và tín hiệu

Giấc ngủ không dài hơn phần còn lại của ca. Hết giờ thì không bắt đầu gửi. SIGINT/SIGTERM làm vòng ngủ dừng trong khoảng một giây. Tín hiệu tới sau `intent` thì kết quả giữ `unknown`.

## PLAN-194

Lane Shopee dùng cùng `claim` / `record` với luồng kia, nên một lần gửi thành công tiêu thụ hạn mức và khoảng cách đang có. Lịch Codex, policy và trần không đổi trong đợt này. Hai luồng không còn chỉ đọc status: `claim` khóa sổ trước khi bấm. Lane Store là tài khoản khác, không đi qua sổ này. `floor_agent.match_offer` không đổi và ca sáng không gọi hàm đó.

## Điều kiện áp dụng và giới hạn bằng chứng

Không tự thay tiến trình đang chạy. Trước khi chủ bot cho phép áp dụng: lưu bản sao state và ledger hiện hành; kiểm tra ready/intent/unknown, deadline và profile lock, giữ nguyên lịch sử/chốt. Ca còn hạn phải giữ ends_at; chạy main khi ca cũ đã hết sẽ khởi tạo cửa sổ 4 giờ mới, nên không tự chạy để "thử" hoặc gia hạn. Rollback chỉ source theo baseline, không chép state/ledger cũ đè dữ liệu mới.

Hai chốt chưa có proof tích hợp thật vẫn giữ: Store chưa có quyền/chốt account phù hợp; continuous.runtime yêu cầu profile_unlocked trong khi browser mở tại before_submit. Không nới guard để vượt. Cần giải quyết trong phạm vi được duyệt riêng và canary được chủ bot cho phép trước khi khẳng định gửi thật hoạt động.

Proof PLAN199, ví dụ bốn role và trace nằm trong multi-agent-20261127/. Proof PLAN198 lịch sử vẫn giữ ở closed-loop-20261127/. Đây là model/browser/claim/record giả, state tạm và socket bị chặn; không chứng minh model thật phân loại đúng hoặc browser/claim thật hoạt động. Việc áp dụng PLAN199 cần yêu cầu riêng của owner, backup state/ledger và kiểm tra unknown/deadline/profile trước restart; không tự mở ca mới.

## Việc không làm

Không xác nhận tiền, không nạp ví, không đổi giá, không bật quảng cáo trả phí, không tuyên bố thêm khách hay thêm doanh thu.

## Verified acquisition follow-up — 2026-11-27 17:35 VN

- Exactly three source/test files changed relative to the owner-approved input baseline: morning_shift.py, morning_agents.py, test_morning_shift.py. Existing WIP preserved.
- Selection order: validated observed model query > unchanged unused seed > bounded catalog bootstrap > existing newsfeed fallback. Catalog bootstrap is not evidence of customer demand and does not invent evidence_ids.
- Catalog handling: at most24 supplied names,500raw chars/name; Unicode/whitespace normalization; URL/control/command-like/generic-only rejection; whole-word product prefix at most80chars/10words; three finite suffixes; final query at most100chars/14words. Query history and duplicates use the same normalized key. No extra model call or state namespace.
- Action schema now explicitly lists existing tuong_tac. This changes guidance only, not action permissions.
- Actual final combined suite: **328 passed in8.22s; SOCKET_ATTEMPTS=0**, exit0 (baseline301;27newparameterizedcases). Ruff, AST and scoped whitespace pass.74existing Morning functions unchanged; shared parser/browser/PLAN194/policy hashes unchanged. Incremental diff and hashes retained.
- Before/after synthetic examples: exhausted seeds returned[] before; now Micro Boya BY-V/CapCut Pro receive catalog queries, three variants each without replay; invalid command-like name rejected. These are fixtures, not actual inventory research or buyer demand.
- Independent review found one raw '&' rejection gap, repaired with regression; final read-back found no remaining actionable finding. This is not Anti/Claude sign-off.
- Proof: experiments/first-30k-20261125/catalog-acquisition-20261127/{verification.json,suite-output.txt,baseline.json,scoped-source.diff,examples.json,REVIEW.md,*-runner.txt}. Commands below reproduce verification; model/browser/public actions are fake or absent.
- No live application, restart/new shift, real model/browser/vendor/public action, policy/account/provider/schedule/product/price/wallet/customer DB change, commit/push/archive. Existing guards and token WIP unchanged.
- Next: Claude Code verify + handoff; owner-authorized runtime application remains separate, with existing ready/intent/unknown/deadline/profile/Store gates retained. Software is Verified, not task Done/archive or business-goal completion.

Actual commands from /home/vu/toolsauto (WSL):

    PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/catalog-acquisition-20261127/suite-runner.txt
    PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/catalog-acquisition-20261127/lint-runner.txt
    PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B - < experiments/first-30k-20261125/catalog-acquisition-20261127/examples-runner.txt

Actual suite output:

    328 passed in 8.22s
    SOCKET_ATTEMPTS=0

Actual Ruff/AST output:

    All checks passed!
    AST_PARSE=PASS
    UNCHANGED_MORNING_FUNCTIONS=74
    ONLY_ACTION_CLASS_PROMPT_CHANGED=PASS
    SHARED_GUARD_HASHES_UNCHANGED=PASS
    SCOPED_WHITESPACE=PASS

**Execution Done. Cần Claude Code verify + handoff.**

## Runtime application — 2026-11-27 18:07:22 VN

Owner explicitly requested loading the code into the running shift. The old shift had already ended17:47:53VN27Nov2026 and no Morning process remained. The existing main was started once and opened its standard four-hour window.

- Live PID192253; correct venv Python -B morning_shift.py; process start identity verified.
- New shift **18:04:00–22:04:00 on27November2026 Asia/Saigon**.
- Before launch: ready=null, no pending context or unsafe active/complete/bound/blocked/executing/unknown Morning jobs, no profile owner/lock, shared own_posts unknown count0.
- Verified source hashes matched the328-test build before/after launch. All three old replied records and217closed records remained; counters3/0 unchanged at first-pass readback. Nothing was reset to force progress.
- Byte backups of Morning state, PLAN194 continuous state and policy were read back; growth SQLite backup quick_check=ok. Backup/application artifacts in experiments/first-30k-20261125/catalog-acquisition-20261127/apply-20261127T110359Z.
- Actual runtime log11:04:00Z: catalog query 'Tai nghe Bluetooth Lenovo LE302 với chất lượng âm thanh mua ở đâu'. Coordinator completed. Thus the new catalog-selection path and live model dispatch were exercised.
- **First-pass limitation:** Filter request timed out at18:05:27VN with zero text; job terminal_error. Classifier/Action were not called, ready stayed null and log states 'lỗi khi đọc bài, chưa gửi'. Store logged 'đang giữ, không gọi model', then runtime rested two minutes. This is not a successful four-role pass or a new posting/customer/order.
- Independent read-only verification confirmed PID/window/history/query/Coordinator completion/Filter timeout/no-send.
- Existing Store hold, quota/claim/unknown/deadline/profile guards remain; no source/policy/provider/account/schedule/product/price/wallet/customer DB changes, guard bypass, commit/push/archive. No old-state restoration.
- Software application is complete. Provider timeout and known submit/profile guard integration remain operational limitations; no complete pipeline/live posting/business proof claimed.

Actual launch used subprocess.Popen([venv/bin/python,'-B',morning_shift.py],cwd=/home/vu/toolsauto,start_new_session=True,stdin=DEVNULL,stdout=runtime.stdout.log,stderr=STDOUT), PYTHONDONTWRITEBYTECODE=1. Source/state readbacks and exact fresh log lines are retained in launch.json, startup-verification.json, progress-verification.json and application-result.json.

**Execution Done. Cần Claude Code verify + handoff.** Runtime loaded; first full pass/business outcome pending.

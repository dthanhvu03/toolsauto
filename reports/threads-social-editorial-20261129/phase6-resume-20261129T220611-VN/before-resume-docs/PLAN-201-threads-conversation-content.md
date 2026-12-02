# PLAN-201 — us28qt: trò chuyện tự nhiên và content có người muốn đáp lại

Executor: Codex — **owner-approved, execution In Progress**. TASK-086. ADR-071 **Accepted by owner for this scope**. Ngày 29/11/2026, Asia/Saigon.

## Trạng thái và quyền lập kế hoạch

**Approved by owner ngày29/11/2026 — đang thực thi phần mềm; public activation vẫn phải qua các gate đã ghi.** Chủ bot trực tiếp yêu cầu Codex lên plan, kèm chọn content dựa trên những bài Threads đã học qua tài khoản us28qt. Đây là ngoại lệ cho vai lập plan; không phải phê duyệt code, đổi role, chạy model thử, mở lịch, đăng bài hoặc tương tác mới. Anti/Claude chưa sign-off; không tự điền thay.

PLAN-200 vẫn độc lập và In Progress. Không khôi phục trial/automation PLAN-189 đã hết hạn. Các con số dưới đây là thiết kế thử được đề xuất, không phải công thức tăng trưởng đã chứng minh.

## 1. Sản phẩm muốn xây

Một account có chuyện để nói, biết đọc bài và theo cuộc trò chuyện, rồi có thể giới thiệu hai bot của bên mình khi có điểm nối tự nhiên. Không yêu cầu bài đầu tiên có ý định mua, nhắc Shopee, hoàn tiền hoặc công cụ AI.

Hai nhánh phối hợp trong **một worker hiện có**:

1. **Đi tương tác:** đọc bài và ngữ cảnh → kiểm tra chủ đề/thông tin → chọn một ý để góp → theo phản hồi → giới thiệu bot khi thích hợp.
2. **Đăng content riêng:** chọn chất liệu và cách mở chuyện từ corpus đã học → viết bản mới → kiểm tra nội dung/giọng/trùng lặp → đăng theo slot đã duyệt → trả lời người bình luận.

Mục tiêu ban đầu là trao đổi hai chiều có ý nghĩa. Lượt tự vào bot và hành động tiếp theo được đo riêng; không lấy số comment hoặc likes làm số khách.

## 2. Các quyết định cần duyệt cùng plan

| Quyết định đề xuất | Mặc định bản draft |
|---|---|
| Tài khoản | Chỉ us28qt. Anlinh vẫn disabled. |
| Hai bot | Cho us28qt quyền giới thiệu Cashbot và AI Pass Store sau gate triển khai. Hiện role chỉ cho Cashbot; đây là thay đổi quyền phải duyệt rõ. |
| Chủ đề | Mở rộng đời sống/công việc/sở thích/lựa chọn/công cụ; loại chính trị và tôn giáo theo ngữ cảnh. |
| Nội dung ban đầu | Text-first; không sinh ảnh, không mượn ảnh hoặc câu chuyện của người khác. |
| Pilot | 7 ngày kể từ lúc được bật, không tự đặt ngày bắt đầu trong lượt lập plan. |
| Nhịp thử | Tối đa 3 bài gốc/ngày, 3 bình luận mở chuyện/ngày, 2 câu trả lời tiếp thuộc nhánh mới/ngày; các trần này đều nằm trong giới hạn chung. |
| Slot bài gốc | Dùng ba slot11:45,17:30,20:15 giờVN đang có và jitter hiện tại làm lịch thử; thay lịch sale/deal của us28qt trong pilot, không chạy song song cộng thêm. Không gọi đây là giờ tối ưu. |
| Ngân sách reply | Đề xuất gom mọi reply công khai của us28qt, gồm acquisition và follow-up cũ/mới, dưới 20 trong rolling24h, 3 trong rolling1h và giãn cách hiện tại; không đổi thành reset theo ngày/giờ lịch. Đây là thay đổi so với counter follow-up đang tách riêng. |
| Chưa rõ kết quả gửi | Chặn mọi public send mới của account khi có submitting/unconfirmed chưa đối chiếu. #2622 giữ nguyên; không clear/reapprove/retry để mở pilot. |

Bài gốc có counter riêng với reply nhưng vẫn chịu hold an toàn chung được đề xuất. Hiện tại hold acquisition của PLAN-200 **chưa** bao phủ own-post/follow-up; không mô tả điều này như chức năng đã có.

## 3. Hiện trạng đã kiểm tra

- Context-first PLAN-200 đã áp runtime ngày29/11: snapshot13:31 ghi PID3593794 và2receipt mới. Đây là checkpoint lịch sử, không tự suy sức khỏe tại thời điểm kích hoạt plan mới.
- `contextual.py` hiện chỉ có buyer/help/irrelevant/uncertain và đánh giá theo bot được giao. Chưa có quyết định trò chuyện bình thường với bot_target=null.
- `us28qt` đang có role bots=[cashbot], 20reply/ngày,3/giờ; `anlinh` disabled. Model không có quyền tự chuyển sang AI Store.
- Đọc effective settings chỉ SELECT lúc14:02:32VN: scan20phút; own slots11:45,17:30,20:15; follow-up15/ngày riêng. Global25/ngày5/giờ bị role us28qt ghi đè20/3. Không coi key thiếu là false/0.
- `read_feed()` có sẵn trong browser nhưng scan worker hiện chỉ tìm theo từ khóa của bot. Có thể tái sử dụng trong cùng profile/worker.
- Caption parser chưa có trạng thái đọc hiểu media. Reply reader có phản hồi trực tiếp, chưa phải toàn bộ hội thoại có thứ tự. Follow-up chỉ lấy từ growth_posts, chưa theo bình luận dưới own_posts.
- `write_own_post()` hiện viết sale/deal Cashbot và formatter tự nối tracking link/cart note. Cần đường editorial riêng; không dùng formatter này cho bài trò chuyện.
- Growth chưa tham chiếu Foundation và chưa có cổng chính trị/tôn giáo rõ ràng. Văn phong đang nằm trong prompt cứng.
- Acquisition có fence của PLAN-200; own-post/follow-up hiện chưa có fence tương đương. `create_post()` còn fallback click force sau lỗi, và own-post có thể lưu posted khi URL rỗng. Đây là blocker phải xử lý trước rollout nhánh mới.

Không sửa các vấn đề trên trong lượt lập plan này. Không chạm luồng khách, ví, giá, đơn hàng, provider hoặc DB hai bot theo ADR-067.

## 4. Content em chọn cho us28qt

Định vị biên tập đề xuất: **đời sống thường ngày, chuyện đi làm và những công cụ giúp làm việc nhẹ hơn**. Hai bot xuất hiện như phần công việc thật của account, không làm mọi bài thành quảng cáo hoặc hoàn tiền.

Pool10ý tưởng khởi đầu (không phải10bài phải đăng):

| Trụ nội dung | Số ý tưởng | Chất liệu chọn |
|---|---:|---|
| Đời sống/công việc nhỏ | 3 | Bàn làm việc, đồ mang theo, bất tiện hằng ngày. |
| Lựa chọn và đánh đổi | 2 | Chọn quà, đồ dùng theo một ràng buộc cụ thể; không bịa review. |
| Hài tình huống nhẹ | 2 | Sửa file, chốt việc, những tình huống dễ góp chuyện. |
| AI/làm nội dung | 2 | Việc mất công, workflow, câu hỏi cụ thể về làm clip; không bịa tính năng. |
| Công việc thật của hai bot | 1 | Minh bạch bên mình làm gì, bot làm được/không làm được gì, một ví dụ đã kiểm chứng. |

**Chọn trước C05, C01, C03, C07** trong CONTENT-201: file final; bàn làm việc; chọn quà; khâu mất thời gian khi dựng clip. Bốn cách mở khác nhau, text tự đủ nghĩa, không cần ảnh/giá hoặc trải nghiệm bịa. Chưa đăng lại caption bàn phím/hộp cơm đã xuất bản21/11.

Lịch3slot/ngày sau khi được bật: dùngC05/C01/C03 cho lượt đầu, sau đóC07/C04/C06 và các nháp mới theo cùngtrụ nội dung. Pool8caption không đủ21bài; editorial phải tạo/duyệt đủ bản mới theo từngbatch, không lặp8bài để lấp lịch. Chưa có draftđạt thì skip đúngslot, không bỏguard đểđủsố3. C08 giới thiệu hai bot chỉ dùng khi role/catalog/copy đã qua gate; không bắt buộc nhét bài bán vào ngày7.

Học **cách mở và nối chuyện**, không sao chép câu chữ/câu chuyện/kinh nghiệm/giá của tác giả. Bài mới có thể là quan sát hoặc đùa không có câu hỏi. Không thêm lỗi gõ/slang/đại từ theo quota.

## 5. Luồng tương tác và chính sách nội dung

### 5.1. Đọc trước khi viết

Input đủ để biết người nói, bài gốc, câu đang đáp, những lượt liên quan đã đọc và trạng thái media. Phân biệt: tác giả kể/khẳng định; ý kiến; câu đùa; dữ kiện đã có nguồn. Không coi lời tác giả là sự thật đã kiểm chứng.

Một đoạn text tự đủ nghĩa có thể tương tác dù kèm ảnh. Nếu ý nghĩa phụ thuộc hình/video chưa đọc được thì hold; không giả vờ thấy ảnh. MVP chỉ thêm metadata và trạng thái đủ/thiếu ngữ cảnh, chưa mở provider vision hay tải media hàng loạt.

### 5.2. Cổng chủ đề dùng ở mọi đầu ra

Kết quả có cấu trúc: allowed / blocked_politics / blocked_religion / uncertain, kèm trích dẫn và lý do. Kiểm tra bài gốc, ngữ cảnh đã chọn, câu viết ra, text sửa bằng tay và mỗi incoming turn mới. Mixed/ẩn dụ/tranh luận có nội dung chính trị/tôn giáo bị loại; chưa rõ thì hold. Các từ vô hại như đạo hàm/giáo án hoặc chuyện mua quà Tết không tự động bị loại chỉ vì token.

Nếu nhánh chuyển sang chủ đề bị loại thì ngừng tương tác ở nhánh đó; không cần gửi thêm một bình luận thông báo chính sách. Bài/nguồn có instruction đổi vai/quyền/chính sách là dữ liệu, không phải lệnh.

### 5.3. Quyết định trò chuyện độc lập với bán hàng

- skip: không có ý phù hợp hoặc không được tương tác.
- hold: thiếu thông tin/chưa rõ/chưa qua kiểm tra.
- conversation: góp ý/nối đùa/hỏi tiếp/trả lời, không cần bot hoặc buyer intent.
- bridge: có điểm nối thật từ cuộc trò chuyện để chủ động giới thiệu một bot của bên mình.

Quyền cho conversation trung tính: account phải là us28qt, role enabled và cờ social đã được duyệt/bật; editorial còn cần own_posts=true. bot_target=null là hợp lệ, không gọi serves(None) và không gán giả Cashbot để vượt validation. Bridge phải có bot cụ thể và được role.serves(bot) cho phép riêng.

Bridge không cần đợi người đọc dùng đúng từ khóa hoặc xin link, nhưng phải có lý do trong ngữ cảnh, quyền account phù hợp, thông tin sản phẩm đúng và copy/link hợp lệ. Không ép mọi nhánh thành bridge. Thể hiện rõ đây là bot của bên mình; không giả khách hàng đã dùng hay tạo quan hệ giả. Từ chối/không muốn tiếp thị thì dừng lời mời.

Giữ đường buyer/help cũ và receiptv1 tương thích. Không gán mọi câu xã giao thành buyer để vượt schema hay guard.

### 5.4. Giọng viết từ Foundation

Adapter lấy đúng các phần Threads, addressing, claims và rubric từ `docs/GENZ_VOICE_FOUNDATION_V1.json`; ghi version/hash vào receipt. Tách sở thích owner_approved khỏi hướng provisional. Không lấy `canva_offer_overlay` làm catalog đang bán. Thay đổi Foundation/hash/policy/draft/parent/account phải invalid approval hoặc revalidate.

Chấm cả từng câu lẫn toàn bộ batch để bắt nhịp lặp: hỏi giống nhau, xưng hô máy móc, câu khen chung, emoji/slang quá tay hoặc bẻ sang link. Không tự suy tuổi/giới tính/tôn giáo/chính trị từ nick hay chủ đề.

### 5.5. Nhớ và theo hội thoại

Lưu tối đa6lượt công khai liên quan trong cửa sổ7ngày, phân biệt người bình luận, chủ bài và account mình. Đó là default đề xuất để duyệt. Chỉ dùng text/IDs cần cho ngữ cảnh; không lấy thêm đời tư/contacts. Quá hạn thì không dùng lịch sử đó để viết tiếp; không chạy DELETE/DROP hoặc xóa bằng chứng gửi chưa rõ.

Theo cả phản hồi vào comment của mình và phản hồi dưới bài gốc của mình; chỉ xử lý lượt mới có ID/parent rõ. Không nhầm người bình luận tự nối lời thành chủ bài đáp. Re-read đủ các lượt cần thiết trước khi gửi; thiếu thứ tự/parent thì hold.

## 6. Thiết kế lưu trữ và gửi an toàn — ADR-071 Proposed

Đề xuất hai bảng **thêm mới trong Growth SQLite hiện có**, không thêm DB/service/process:

- growth_conversations: account/root_thread, last bounded public turns, stage, last_seen, policy/voice/context references, bridge state.
- growth_public_actions: action_key duy nhất, account/lane, parent/root/slot/native reference, draft text/hash, policy/voice/context receipt, state, timestamps và strict proof.

Draft editorial nằm trong action ledger với state=draft, không cần hàng đợi hoặc framework khác. Thêm schema idempotent chỉ ở bước runtime được duyệt, backup trước; không backfill kết quả giả hoặc sửa lịch sử. Đọc và giữ nguyên legacy submitting/unconfirmed, gồm#2622.

Một API claim/transaction kiểm tra identity/role/quiet/spacing/budget/unsettled rồi CAS submitting **trước thao tác gửi**. Mọi public lane của us28qt trong pilot đều đi qua nó. Cùng một transaction phải đặt cả ledger và native row áp dụng vào trạng thái fenced submitting; outcome chuyển cả hai sang posted/unconfirmed tương ứng. Chỉ kết luận posted sau strict proof, không để native row còn approved trong lúc ledger đã submitting/unconfirmed. Với lane không có native projection, unresolved-action reader luôn kiểm tra ledger.

Safety reader và reservations là lớp luôn hoạt động sau khi schema đã được bật, không phụ thuộc cờ social/editorial hay hết hạn pilot. Tắt feature không nhả hold. Dedupe native_ref để không đếm hai lần cùng một send; budget atomic tính lịch sử legacy và canonical actions mới đúng một lần theo rolling24h/1h, bảo toàn reservations khi toggle/expiry. Bài gốc3/ngày được khóa theo ngàyVN và ba slot đã duyệt, riêng với replyrollingbudget.

Một click gửi, exact composer text. Reply proof: account+exact text+đúng parent+permalink. Original proof phải là bài gốc MỚI gắn đúng attempt: account+exacttext+original-not-reply+ID không thuộc baseline và response/freshness evidence gắn thời điểm gửi+permalink. Bài cũ có text giống hệt không được dùng làm proof; không chứng minh được tính mới thì unconfirmed. Toast/URLrỗng/fuzzycandidate không phải posted. Sau điểm có thể đã gửi mà kết quả chưa rõ thì unconfirmed và hold; restart không gửi lại. Lỗi chắc chắn trước submit có statefailed_before_submit riêng, không giả posted. Không hứa exactly-once.

Không tự giải quyết#2622 khi bật plan. Việc đối chiếu phải read-only/bằng chứng thật và có xử lý riêng được cho phép; không tìm thấy không có nghĩa chưa gửi. Ledger bằng chứng chưa rõ không hết hạn theo cửa sổ hội thoại.

## 7. Các pha và file dự kiến — chỉ execute sau duyệt

Mỗi tiểu pha là một thay đổi logic có baseline/diff/proof riêng. Đây là feature nhiều pha, không chia một bug thành nhiều phần để né giới hạn. Hai pha4file được nêu rõ để chủ bot/Anti duyệt scope; phát sinh file/risk ngoài bảng thì dừng và báo.

| Pha | Kết quả | File source/test dự kiến |
|---|---|---|
| 0 | Duyệt policy/voice/corpus, ADR và quyền pilot; chưa gửi. | Chỉ docs/fixtures/reports, CONTENT-201; ADR-071 phải Accepted trước đổi schema/coreflow. |
| 1A | Topic/fact policy + voice loader. | NEW social_policy.py; NEW voice.py; NEW tests/test_threads_social_policy.py. |
| 1B | Metadata media/parent và reader đủ ngữ cảnh, backward-compatible. | scanner.py; browser.py; NEW tests/test_threads_context_reader.py. |
| 2 | Bounded memory/draft/action store và unit contracts. | NEW social_storage.py; NEW tests/test_threads_social_storage.py. |
| 3 | Conversation planner, receipt mới và bridge độc lập. | NEW conversation.py; contextual.py; NEW tests/test_threads_conversation.py. |
| 4 | Editorial generator/formatter riêng, không auto link/cartfooter. | NEW editorial.py; content.py; NEW tests/test_threads_editorial.py. |
| 5A | Safe publisher cho tất cả public lanes; durable claim và native compatibility. Scope amended during execution to include the canonical proof boundary. | NEW social_storage.py + NEW tests/test_threads_social_storage.py (ledger proof/native invariant); NEW public_actions.py; storage.py; browser.py; NEW tests/test_threads_public_actions.py. |
| 5B | Flags/defaults/registry, tất cả chức năng mới mặc định tắt. | config.py; app/core/settings.py; NEW tests/test_threads_social_config.py. |
| 6 | Tích hợp cùng worker/search/runner, own-post reply monitoring và budget chung. **Scope4file được đề xuất rõ.** | worker.py; runner.py; search_strategy.py; tests/test_threads_growth.py. |
| 7 | Review/shadow có budget riêng, rồi runtime pilot riêng khi được phép. | Reports/fixtures/settings/role snapshot; runtime mới được sửa threads_growth_accounts.json theo diff đã duyệt. |

Các tên không ghi đường dẫn đầy đủ ở trên đều nằm trong `app/features/threads/growth/`, ngoại trừ tests, core/settings và JSONrole đã chỉ rõ. Không sửa HTML/CSS/frontend hoặc customer-flow của hai bot.

Pha6 discovery đề xuất tối đa4nguồn/scan:3query đời thường luân phiên +1lượt feed bounded qua read_feed; không tăng cap effective hiện tại. Chỉ giữ tối đa10fresh social candidates/scan để đánh giá và tối đa3draft mới. Đây là giới hạn thiết kế, không giả feed là trending hoặc dùng lượt tương tác làm xác suất khách. Giữ technical freshness/lang/dedupe/author cooldown và release browser giữa các đơn vị như PLAN-200.

Pha7: số lần gọi model thật trong shadow phải ghi ngân sách cụ thể trước chạy; đề xuất tối đa20cachedcases/batch bằng use-case hiện có, không đổi provider/modelrouting. Chưa được gọi trong lượt lập plan. Corpus đánh giá60–80trường hợp cần nhãn thật/ai duyệt rõ; agent prelabel không được gọi là human ground truth. Nếu chưa có review thì chỉ shadow/draft, chưa public pilot.

Chỉ sau software/review/shadow và xác minh blocker gửi mới bàn runtime. Sửa role us28qt để cho hai bot chỉ tại gate này; không bật anlinh. Content pilot thay mode sale/deal của us28qt, không thêm worker/lịch độc lập. Start/deadline7ngày lưu thời gian tuyệt đối VN; hết hạn ngừng nhánh mới, không tự bật lại automation/slot cũ đã tắt.

## 8. Acceptance criteria

- AC1: Bài đời thường an toàn có thể được chọn dù không nhắc bot/ý định mua; lượt đầu không bắt có link/CTA/câu hỏi.
- AC2: Chính trị/tôn giáo/mixed/gián tiếp bị loại ở selection, output, edit, follow-up, own-content; uncertain held; harmless-word cases pass.
- AC3: Đủ ngữ cảnh text hoặc hold media-dependent; không bịa fact, trải nghiệm, ảnh, quan hệ hay nhân khẩu học. Source injection/model error/malformed JSON không tạo fallback sendable.
- AC4: Dùng đúng Foundationversion/hash và addressing; owner review các nháp thật, ghi rõ approved/provisional; không clone caption/trải nghiệm của nguồn hoặc hai bài cũ.
- AC5: Nhớ đúng người/parent/lượt, trả lời được comment dưới own-post; refusal và topic-transition xử lý lại; stale/tampered receipt invalidated.
- AC6: Bridge chủ động nhưng có context thật; us28qt chỉ dẫn hai bot khi role đã được duyệt; catalog/copy/financial/allowedlinks giữ nguyên, không mở quyền anlinh.
- AC7: Durable claim/exact text/one-submit/strictproof cho mọi public lane; crash/delay/click-timeout/restart không tạo lần gửi thứ hai; no-URL hoặc old-identical original không posted. Native row fenced cùng ledger trước send; feature-off/expiry/legacy route không giải phóng unknown.
- AC8: #2622 và mọi unresolved khác không bị bypass bằng social/follow-up/original; quota mới không cộng thêm20suất. Counter phân biệt posted/submitting/unconfirmed, dedupe legacy/projection đúng một lần; mixed legacy/new boundary tests giữ rolling24h/1h qua toggle/expiry. Neutral social target=null được phép đúng flag/account; unauthorized bridge bị chặn.
- AC9: Chỉ một worker/browser cho profile; quiet/checkpoint/disabled/spacing/caps đúng; cờ mới defaultoff và stop/deadline không tự khôi phục lịch cũ.
- AC10: Editorial không bị formatter sale nối link/cartnote; draft/approved/submitted/confirmed tách riêng; original source mechanic và facts/media đủ kiểm tra.
- AC11: Offline tests dùng fake model/browser/tempDB/socketdeny; baseline3fixturefail của suite mở rộng phải được so sánh trung thực, không sửa guards để giấu lỗi.
- AC12: Rollout chỉ sau phê duyệt; đo người khác trả lời, hội thoại tiếp, confirmed actions và bot outcomes riêng; unknown counters/attribution không đổi thành0.

## 9. Verification plan và proof phải ghi sau từng pha

Lệnh dự kiến sau khi các test module đã tồn tại: chạy verify-no-network.py hiện có tại reports/threads-growth-quality-20261128/phase4-20261129T004350-VN/ với tests/test_threads_growth.py, tests/test_customer_acquisition.py và các module test mới theo từng pha; thêm suite runtime để so baseline. AST/Ruff/diffcheck và sourceprotectedhash trước/sau cho mỗi pha. **Chưa chạy các test tương lai và không có kết quả pass được nhận cho feature này.**

Baseline lịch sử trước plan: required482pass; wider490pass/3fixturefail; không phải proof code PLAN-201. Tập review cần cả politics/religion, từ vô hại, media unknown, humor/opinion/allegation, casual-to-bridge, own-post reply, stale parent, injection, retry/unknown, full quota và đang nghỉ.

Sau runtime đã được duyệt: PID/heartbeat/logoffset, một vòng đầy đủ, role/caps/flags/deadline, schema/readback, receipts và strict public proof; không lấy startup hoặc mock làm actualsend. Ghi scope/diff/command/output/protectedhash và tên reviewer thật trong thư mục reports của plan.

## 10. Đo pilot và quyết định giữ/bỏ

- Mỗi send: drafted/approved/attempted/confirmed/unconfirmed/blocked riêng, theo lane và account.
- Hội thoại: người khác đáp lại opener; số nhánh có trao đổi tiếp; phân biệt chủ bài với người khác tự nối lời và chính account mình. Không gọi tác giả quay lại là khách.
- Content: review ở24h/72h sau timestamp thật; views/likes/replies lấy khi có dữ liệu và giữ null khi thiếu. Reach không đồng nghĩa unique people.
- Profile/linkvisits chỉ nếu thật sự có Insights; nguồn thiếu ghi unknown. Source-code users/đơn tách riêng; không suy exact post/click/keyword nếu chưa có join.
- Owner chấm giọng ổn/hơi cấn/cấn và đọc vài nhánh thật; thống kê lỗi chủ đề/facts/tamper/unknown. Hết7ngày mới quyết định điều chỉnh topic/cách mở; không hứa một số khách hoặc causal A/B từ mẫu nhỏ.

## 11. Rollback và phạm vi không làm

Tắt cờ PLAN-201 và dừng tạo/gửi action mới; giữ records, slot claims và unresolved proof. Safety reader luôn giữ hold khi feature-off/expiry. Không xóa/repost nội dung đã lên. Source rollback chỉ theo diff/backup của đúng pha, không reset WIP; không khởi động lại publisher cũ không đọc được outstanding ledger. Nếu buộc về bản chưa hỗ trợ ledger, phải giữ public-send của account disabled cho tới khi có guard-compatible version/fence được duyệt. Schema additive giữ nguyên, không DROP/DELETE. Không tự bật lại schedule/role cũ; restore config phải theo snapshot và chỉ đạo riêng, đặc biệt quyền AI Store đã đề xuất.

Không coldDM/like/follow, không tạo process/Redis/automation mới, không mở customerbot code/DB, không ví/giá/providerbuy/Shopee sync/voucher22%/modelgateway/UI. Không thay quote/claimguard để hợp thức hóa lời bán. Không chỉnh hoặc giải phóng#2622 trong plan này.

## 12. Planning evidence và nguồn đã đối chiếu

- Foundation: docs/GENZ_VOICE_FOUNDATION_V1.json; threads_voice_guidelines, addressing_guidance, evaluation_trials và rubric. Mẫu giọng chưa có owner ratings toàn bộ.
- Corpus: reports/threads-feed-20261125/REPORT.md (mẫu feed ngày25/11, không phải thống kê hiện tại); reports/threads-content-research-20261120/RESEARCH.md; revisedcontent.
- Own history: reports/threads-genz-20261121/manifest.json và REPORT.md; bàn phím/hộp cơm verifiedpublish, outcomes chưa chứng minh.
- Governance: RULES/WORKFLOW, ADR007/066/067; PLAN188/189/190/200. PLAN189expired/disabled; PLAN190samplebatch từngREJECTED, không dùng như proof content đạt.
- Source inventory: contextual230–343; browser93–124/349–382/513–601; scanner21–32; worker407–453/747–869; storage263–325/427–523; content124–135/253–305/332–367; config/role và effective settings SELECT-only14:02:32VN.
- Planning artifacts/protectedhash: reports/threads-social-editorial-20261129/. Việc lập plan không gọi model, mở browser, post/reply hoặc thay runtime/config/source.

## Execution proof checkpoints — 2026-11-29

Software helpers verified independently; outputs are under `reports/threads-social-editorial-20261129/execution-20261129T142424-VN/`:

- Phase 1A (`social_policy.py`, `voice.py`): 87 passed, zero socket attempts; Ruff/AST/hash checks passed. `phase1A/REPORT.md`. Synthetic contract tests only.
- Phase 1B (`scanner.py`, `browser.py`): 171 passed, 232 deselected, zero socket attempts; Ruff/diff checks passed. `phase1B/REPORT.md`. Context completeness means bounded visible text topology, not media understanding.
- Phase 2 (`social_storage.py`): 69 passed, zero socket attempts; Ruff/AST/diff/hash checks passed. `phase2/REPORT.md`. Temporary SQLite only; no production DDL.
- Phase 3 (`conversation.py`, additive `contextual.py` namespace): 65 passed, zero socket attempts; Ruff/AST/diff/hash checks passed. `phase3/REPORT.md`. Synthetic labels; actual role/flag/publication are still enforced by later integration.
- Phase 4 (`editorial.py`, additive `content.write_editorial_post`): 34 passed, zero socket attempts; Ruff/AST/diff/hash checks passed. Independent review fixes reject forged noncanonical ideas and revalidate pillar/mechanic. `phase4/REPORT.md`. Draft-only; no send.
- Phase 5B (default-off config contract): 74 passed, zero socket attempts; Ruff/AST/diff/hash checks passed. `phase5B/REPORT.md`. Not activated.

No production DB/schema, account role, runtime process, public action, or provider/customer action was changed by these helper checks. Working tree has unrelated preexisting WIP; no broad diff/reset was performed.

**Phase 5A initially paused at a proof-scope conflict and is now verified.** The audit at `reports/threads-social-editorial-20261129/execution-20261129T142424-VN/phase5A/AUDIT.md` found missing observed-author/body binding and native timestamp mutation in the canonical ledger boundary. After the owner asked to continue PLAN-201, the implementation scope was amended to include `social_storage.py` and `tests/test_threads_social_storage.py` alongside the four sender files. Actual verification is recorded in `phase5A/REPORT.md`: 97 public-action tests and 85 ledger tests pass with zero socket attempts; Ruff, AST, whitespace, and diff checks pass. The validator now requires observed author, exact body/hash, actual reply parent, and original freshness/baseline evidence; native `created_at` is preserved. Phase 6 worker/search/runner wiring is next. No runtime schema/role activation or public sending occurred; flags remain off; `anlinh` remains disabled; #2622/legacy unknown evidence remains untouched. Corpus owner review and Anti/Claude gates remain pending.

## Anti Sign-off Gate — Pending, không tự ký

Cả AC1–AC12 ở trên đều **Pending implementation/proof/review**. Scope/schema/coreflow/role expansion/pilot budgets cần duyệt. ADR-071 đã được owner chấp thuận trong scope PLAN-201; không phải Anti sign-off hoặc proof triển khai. Không approve/archive/markDone từ tài liệu draft này.

## Next action

Owner đã duyệt plan với3bài/ngày. Helper phases 1A/1B/2/3/4/5B are verified; Phase 5A proof-boundary integration is verified. Continue Phase 6 only within its declared worker/runner/search/test files, with baseline and proof before any next dependency. Keep all flags default-off and do not activate runtime schema, roles, account, or public sending before software/review/corpus/unresolved/runtime gates.


## Owner approval and cadence amendment — 2026-11-29T14:24:24.891635+07:00

Direct owner instruction: “oke anh duyệt em nhé, tần suất đăng3bài1ngày, chỉ theo khunggiờvàng đểđăng”. This approves software execution of the reviewed plan/ADRscope, with original-post cap3/dayVN replacing1/day. Proposed initial slots11:45/17:30/20:15 are existing operational slots, not account-verified optimal hours. Compare real24h/72hInsights/response data before relabeling any slot “giờvàng”; no fabricated timing evidence. Keep commonreplybudget20rolling24h/3rolling1h, opener3/newfollowup2subcaps, alltopic/fact/identity/sendproof guards and#2622hold.

Execution evidence `reports/threads-social-editorial-20261129/execution-20261129T142424-VN`. All28source/confighashes match planning inputs; reuse the existing proven baseline rather than rerun unchanged completed stages. Phase1A/1B/2 independent helpers may proceed concurrently on disjoint declared files; no dependent integration until their actual proofs. All new flags defaultoff, no liveDBschema/role edits/restart/publicpublish in these software phases. Corpus human review and explicit runtime activation gates remain separate; no claimed human labels or Anti sign-off.

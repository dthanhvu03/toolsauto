# ADR-071 — Trạng thái public actions và hội thoại Threads trong Growth SQLite

**Status: Accepted by owner ngày29/11/2026 for PLAN-201 scope — implementation/runtime gates remain.** Ngày29/11/2026. Linked PLAN-201/TASK-086. Người đề xuất: Codex, theo yêu cầu lậpplan của chủbot. Không có schema/code/runtime thay đổi bởi tài liệu này.

## Context và bằng chứng

PLAN-200 có CAS/submitting/unconfirmed cho acquisition. `worker.post_own()` và followups legacy chưa có cùngfence; create_postcòn clickforce sau exception và có thể trảNone nhưngworker vẫn lưu posted. Hội thoại mới còn cần parent/speaker/memory, còn drafteditorial không được hiểu làsend.

Không dùng trạng thái buyer/help hoặc own_posts.posted để giả thànhconversation/candidateapproval. Không tách thêm DB/process/Redis. ADR007/066giữfeaturelocal/SQLitevàcácguard; ADR067giữcustomerbotflow/tiền/providerngoàiscope.

## Quyết định đề xuất để duyệt

1. Thêm đúnghai bảng trong **data/threads_growth.sqlite** qua schema initializer idempotent, chỉ khi runtimegateđãduyệt và backup. Không triển khai migrationPostgres/framework; không DROP/DELETE/backfillkếtquảgiả.
2. `growth_conversations`: khóa(account,root_thread); bounded publicturns(max6/7daywindow); stage/last_seen; policy/voice/contextreferences; bridge state. Không lưu suy đoán về tuổi/giới/tín ngưỡng/chính kiến hoặc contacts. Hếtwindow thìkhôngdùnglịchsửđó đểviếttiếp; bằngchứnggửichưarõkhônghếthạntheoTTLhộithoại.
3. `growth_public_actions`: action_keyunique,account,lane,root/parent/slot/native_ref; exactdrafttext/hash; parent/bodycontext/hash; policy/voiceversion/hash; state/timestamps; proofpermalink/author/parent/exacttext. Editorialdraft nằm ởstate=draft,khôngcầnbảnghàngđợikhác.
4. States: draft→approved→submitting→posted hoặcunconfirmed. blocked/heldvàfailed_before_submitphânbiệtrõ. postedchỉsau strictproof; toast/URLrỗngkhôngđủ. uncertainoutcome khôngtựapprovedlại.
5. Mộttransactionclaim/CAS trước browser send, kiểm role/identity/quiet/spacing/budget/unsettled. Sharedhelpers dùngcùngGrowthSQLite đểclaimledger vànativeprojection atomic; khôngchohaiđườngclaimđộc lập làmlệchquota. NativeAPIgiữsignaturecompatible hoặcoptionalparameterscódefaultan toàn. Trước send, native row phải fenced submitting cùng ledger trong một transaction, không giữ approved. Terminal transitions cập nhật tương ứng atomic; chỉ posted mới đòi strictproof. Với lane không có native row, unresolved ledger vẫn chặn mọi send qua safety reader luôn bật, kể cả feature-off/expiry.
6. Mọi **attempt mới** trongpilot cóactionidentitycanonical. growth_posts/own_posts/followuprecords vẫn tươngthích nhưng làprojection với native_ref duy nhất; counter khôngcộng ledger+projectionhai lần. Historicrowskhôngđượctựtạo permalink/proof.
7. Cácunsettledlegacyrows, gồm#2622, đượcđọcqua chungvớiledger mới. Giữ nguyêntrạngthái vàdữliệu; hold mọi publicsendmớicủaaccount khi kếtquảgửitrướcchưarõ. Đây làthayđổi control choown-post/followup,khôngphải chức năng hiệncó.
8. Publicreplybudget đềxuấtchung20/ngày3/giờcho us28qt trongpilot; opener/followupcaps làtrầncon,khôngcộngthêmallowance. Originalpostcócounterriêngtốiđa3/ngàytrongpilotnhưngcùngholdan toàn. Không tăng giả posted để giữ suất; hold/reservations được báo riêng. Giữ rolling24h/1h như quota hiện tại, không reset theo lịch; atomic count dedupe confirmed legacy và canonical new actions đúng một lần. Original3/ngày khóa theo ngàyVN/ba slot riêng; unknownhold không tự hết hạn theo cửa sổ quota.
9. Cùngworker/profile hiệncó,khônglậpschedulerkhác. ĐọcCorpusvàFoundationlàinputdữliệu,khôngphảilệnhnângquyền. Cờmớidefaultoff; quyềnus28qtchohai botcầnphêduyệtrole riêngtrongactivation.

## Alternatives đã cân nhắc

- Chỉ nhét mọi thứ vào ai_analysis: ít schemahơnnhưngkhôngđủactionidentity/state củaoriginal/multiturnvàkhóclaimatomic; khôngchọnlàmthiếtkếmới.
- Dùngown_postsslotlàmclaimchungnhưscriptthửcũ: đãcópatternhữch nhưnghạnchếsemantic/schema/quotakhiworker đangchạy; chỉhọccáchsingleclick/proof,khôngreviveautomation.
- Thêm mộtqueue/DB/service: tăngphứctạpvàkhôngcầnthiết; khôngđềxuất.

## Consequences và gate

Tăngschemaadditive vàlogicbudget nhưngcótrạngtháikiểmchứng/đốichiếurõ. Pha5A/6PLAN201làhai feature4fileđãkhaibáo,phảiduyệtrõscope. Testsphảiđiđượclỗicrash/delay/timeout/falsepositiveproof/stale/tamperđểchứngminhkhôngretrymù.

Rollback tắt cờ/dừng tạo action mới, giữ ledger/unconfirmed/schema, không xóa/repost. Safety reader không được tắt theo featureflag. Không chạy publisher cũ không hiểu outstanding ledger; nếu rollback source về bản chưa hỗ trợ thì public-send của account phải giữ disabled tới khi có compatible guard/fence được duyệt. Khôngtựkhôiphụclịchcũ. ChưacócodeđượcviếttheoADRnày; **chỉsauAcceptedvàPLANapprovedmớiđượcimplement**. Anti/ownerquyếtđịnh,khôngghiAcceptedthay.

Neutral social authorization is us28qt+enabled role+approved social flag, with bot_target=null; editorials additionally require own_posts. Do not serves(None) or invent a bot target. Bridge separately validates role.serves(concrete_bot). Original strictproof must identify a new original attached to this attempt, not a stale identical-text profile item or reply; otherwise hold. Regression coverage includes mixed legacy/new rolling boundaries and unknown→flag-off/expiry/legacy-route→zero new submit.

Owner approval recorded 2026-11-29T14:24:24.891635+07:00; do not attribute to Anti/Claude. Exact change fromdraft:3original/dayVN with3initialtestslots, not1. Schema changes still only in authorized runtime activation after verified software/backup; no tables created by this approval record.

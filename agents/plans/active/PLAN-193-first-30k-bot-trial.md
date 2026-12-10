# PLAN-193 — Thử doanh thu hai bot, mục tiêu 30.000đ lợi nhuận mới

Executor: Codex. TASK-080. Ngày 25/11/2026 VN.
Status: Stored profile verified/auth health refreshed; one Cashbot original posted and verified. Business target pending.

## Chỉ đạo và startup
Chủ bot yêu cầu trực tiếp dựa hai bot có sẵn triển khai chiến lược kiếm 30k lợi nhuận. Hiểu là 30.000 VND mới cho đợt đầu, không tự suy thành mỗi ngày hay cam kết thời hạn. Dùng ngoại lệ owner-directed lập PLAN đã ghi trong PLAN-178/179 và các lượt 180–189; không tự nhận chữ ký Anti/Claude. Đã đọc current-status, inventory active, đầy đủ PLAN-172/179/185/189, WORKFLOW, RULES, ADR-063/066/067 trước execution. WIP có sẵn giữ nguyên.

## Phạm vi và thứ tự
1. Audit chỉ đọc hai DB/runtime: catalog, giá vốn, tồn, vốn nhập, tiền đã nhận, chi phí và nguồn khách; loại admin/test khi có cấu hình. Ba reviewer Codex chỉ đọc, không gửi/mua/sync.
2. Lưu baseline và campaign manifest trong experiments/first-30k-20261125/. Phân biệt lịch sử, dự báo chênh lệch, contribution và lợi nhuận thực mới. Không tính tiền khách nạp ví là doanh thu; không tính hoa hồng chờ là tiền đã nhận. Mục tiêu chỉ đạt khi thực nhận sau vốn/hoàn/referral/phí/chi phí phân bổ đã xác minh >=30k; chi phí thiếu thì net=null.
3. Một original Cashbot trên tài khoản chủ bot @us28qt, nguồn mới p30k_cb_20261125. Kiểm runtime/account/role/quota/quiet/spacing/duplicate, claim bền một own_posts row đúng PLAN-193 trước một submit CUA. Đọc lại tác giả/permalink/full text rồi mới posted. Unknown không retry. Không dùng nguyên preflight/claim PLAN-188 vốn hardcode no_urls/ref cũ.
4. Store: chuẩn bị phép tính và phương án, giữ paid campaign khi vốn/giao hàng/thanh toán chưa giải quyết. Không tự nạp FatCat, mua hàng, tăng giá, đổi QR/Stars/luồng khách. Không quảng cáo số dư gateway là tiền chính hãng Anthropic; không chọn OTP/student eligibility làm lối kiếm tiền.
5. Không gửi thêm nhắc sale: đã có lịch được duyệt 26/11 20:30 VN. Không cold DM/broadcast, spam reply/like/follow, không dùng Canva invite chưa chốt điều kiện. Không phục hồi worker/automation PLAN-185/189. Không sửa code sản phẩm, HTML/CSS, schema, tài chính hay restart.
6. Đọc lại publication/tracking/runtime và ghi proof, current-status, PLAN-172. Không claim đã có lợi nhuận khi mới đăng; không ngầm hứa giám sát nền sau turn. Không commit/push/archive.

## Baseline đã kiểm
- Store 19:44–19:45 VN: active/open, FatCat cache116.809đ; tối đa theoretical gross spread9.680đ với stock/prices hiện có, chưa trừ chi phí. CapCut30D hết hàng. Canva1.100đ/cost980đ chỉ120đ/món, cache1. Không gọi vendor hay sync.
- Store lịch sử recorded net11.080đ all-time,22.120đ rolling7d,0đ hôm nay; không tính vào mục tiêu mới. Một số cost có thể fallback catalog, chưa có durable provenance flag.
- Cashbot 19:46VN: phần chủ28.815đ từ87.108đ receipt−58.293đ customer obligations của4kỳ MATCHED, trước operating cost và gồm4.510đ ngoài bot. Không tính tiền cũ này. ops_cost_monthly_vnd=1.000.000; chưa chốt phân bổ cho riêng đợt nên không hứa net.
- Cashbot61 accounts/38ever link;7d0new,4returning users/8links. ZT channel3members; không gọi members là khách.
- Telegram official developer documentation: https://core.telegram.org/bots/payments-stars requires Stars for digital goods/services sold inside bots; current Store QR flow is a verified policy mismatch to resolve separately, not route around.

## Đo và dừng
Source first-touch chỉ nhận khách mới, không đo click trước Start hoặc gán lại người cũ, không chứng minh nhân quả. Lưu từng tầng mới→tạo link→đơn hợp lệ→hoa hồng được trả→nghĩa vụ/phí→contribution→net sau chi phí. Nếu source không còn mới, quota/login/checkpoint/unknown fail thì không submit. Không tự tăng nhịp hoặc ngân sách để bù kết quả. Thu nhập Cashbot có độ trễ đối soát; không cam kết 48h.

## Execution Notes / Verification Proof
Audit outputs and exact commands are recorded in the campaign report. Fresh preflight/publication/readback pending.

## Review / mục tiêu
Technical/publication handoff pending; business target NOT achieved. Chỉ dùng “Execution Done. Cần Claude Code verify + handoff.” cho execution có proof, không đồng nghĩa earned30k.


## Kết quả kiểm cuối — 25/11/2026 19:53 VN
- Fresh preflight15 checks:14pass, account_active=false. PostgreSQL read-only: threads_growth.login_status=INVALID; is_active=false là isolation có chủ đích, không phải lỗi. Phiên IAB @us28qt có đăng nhập nhưng là phiên khác; không suy account bị ban/checkpoint và không sửa cứng trạng thái hay dùng phiên khác để bỏ gate.
- Không claim slot/không submit. publication.json: status=not_attempted_preflight_blocked,attempt_count=0,post_url=null,campaign_marketing_rows=0,source_customers=0,source_created_links=0,new_realized_net_vnd=null.
- verification.json:12checks true,errors=[]; PM2/business bot PIDs/state unchanged,growth=false,haiagentsstopped;captionSHA256matches. No automation/customer/vendor action. Source là16ký tự, match regex hiện có.
- Inline command path: WSL project venv Python stdin; imported read-only helper functions from experiments/threads-genz-20261121/publish_two_posts.py but did NOT call its publisher/preflight/claim. SQLite mode=ro/query_only; Postgres SET TRANSACTION READ ONLY. Stored baseline.json/preflight.json/account-status.json/publication.json/verification.json are fresh readbacks.
- Independent Codex reviewer confirmed the profile gate; reviewer identity is not Anti/Claude. Code source/tests unchanged; no product feature test claimed.
- **Next action:** verify/login the configured posting profile legitimately before a new guarded launch; scope Store payment correction and owner funding decision separately. No campaign is live and no background monitoring scheduled.

**Execution Done. Cần Claude Code verify + handoff.** This covers audit/preparation/guard verification only. Publication held and30k business target remain pending; do not mark Done/archive.


## Owner follow-up — inspect profiles from source,25/11/2026
Owner explicitly requested checking saved profiles in source after the INVALID report. Scope: resolve source/config/DB paths for both configured accounts, metadata/locks, then at most one existing-repo adapter session validation per unlocked saved profile, with no post/reply/DM/inbox or credential export. Close contexts finally; stop on login/challenge. No source changes, worker resume, or forced ACTIVE based solely on directory existence. Preserve original preflight evidence; append actual validation separately.

Profile validation refinement: first instagram_5 open reached home without login/challenge; legacy a[aria-label=Profile] lookup was empty, so identity remained ambiguous and nothing posted. Authorize one bounded follow-up owner-profile DOM validation (Edit profile + live own navigation, no blind submit) to distinguish selector drift from expired auth. If strong live identity succeeds, reconcile only auth health via existing session.mark(True), leaving isolation/roles/growth=false/workers untouched. Anlinh gets one read-only validation; no roles switched.

Actual stored instagram_5 owner-only EditProfile + expected profile URL + no challenge and visually reviewed ownercomposer/Insights proved auth alive. Navlookup failed as selector limitation, not auth failure; first ambiguous evidence retained. Independent Codex reviewer concurred. Existing session.mark(True) refreshed actual health, preserved is_activefalse/roles/stopped workers/growthfalse; after-read ACTIVE,errorcleared. Fresh preflight-after-profile-validation.json has no blockers. Original owner-authorized one-off Cashbot publication can proceed under original CUA/one-attempt/readback scope; no blanket worker resume.


## Profile recheck and actual publication — 25/11/2026 20:17 VN
- Owner corrected the profile assumption. Source/config/DB all point to existing stored profiles: us28qt→storage/profiles/instagram_5; anlinh→storage/profiles/threads_anlinh. Both Default/Cookies files present, paths match, unlocked. Cookie/token values were never exported.
- The old us28qt INVALID record was from24/11 15:33:15VN, not a fresh profile check. Existing GrowthBrowser opened the actual saved profile; no login/challenge, expected/@us28qt with visible owner-only EditProfile. Screenshot reviewed shows own composer and Insights. Anlinh also exposed owner EditProfile on expected profile, no challenge; its role remains disabled.
- Initial nav lookup failed due selector limitation and was conservatively marked ambiguous; these original probes are preserved. Owner-only controls plus expected profile and screenshot are sufficient identity proof; independent Codex reviewer agreed. No cached handle alone was accepted.
- Reconciled actual us28qt auth health with existing session.mark(True) in isolated SessionLocal; fresh DB read ACTIVE,errorcleared,is_activefalse preserved. No role/settings/bot restart or broad automation change. Fresh preflight15/15pass.
- Original bounded Cashbot trial then executed using CUA as planned: one durable own_posts unknown fence referencing PLAN-193 before exactly one Post click. Verified author, full normalized caption and decoded exact destination after permalink reload. No retry/repost. URL: https://www.threads.com/@us28qt/post/DgKnOdxmJRP
- Initial post-reload reads were incomplete while loading, followed by successful semantic author/link and scoped DOM text readbacks. No second submit. own_posts row now posted, exact caption SHA256 e2119684b356728bbd6f4e59fd19727aad9ba9f2ee97be882e4279c1baefc596.
- Fresh verification20:17:33VN:12checks true,errors=[];PM2/businessbots unchanged,growthfalse,bothlegacyagentsstopped,profilesunlocked. Source p30k_cb_20261125 has0customers/0createdlinks at this early check; realized net=null,30k target pending. No future monitoring or ongoing acquisition agent was started.
- Original pre-launch results preserved in publication-before-profile-recheck.json and verification-before-profile-recheck.json; current publication/verification describe actual live result. Source file changes: none; auth health and one marketing log row only.

**Execution Done. Cần Claude Code verify + handoff.** Profile recovery/one-off launch verified. Business profit target remains pending; no Done/archive.

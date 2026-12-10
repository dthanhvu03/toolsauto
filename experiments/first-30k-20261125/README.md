# Hai bot — đợt đầu mục tiêu 30.000đ lợi nhuận mới

PLAN-193 / TASK-080. Owner command25/11/2026. Status: saved profile authenticated; one Cashbot original posted and verified; money target pending.

## Quyết định triển khai
Cashbot: một bài original owned @us28qt, nguồn p30k_cb_20261125; lấy nhu cầu mua Shopee thật làm điểm vào, ghi rõ tiếp thị liên kết/điều kiện hoàn. Không quà Canva, quảng cáo trả tiền hay DM người lạ. Không bật lại agent cũ.

Store: không chọn món1.100đ làm máy tạo30k và không đẩy món hết hàng/thiếu vốn. Chưa mở paid campaign do giới hạn vốn và Telegram digital-goods checkout. Không chuyển khách ra ngoài để lách Stars. Cần task riêng về checkout và quyết định vốn của chủ bot; lượt này không sửa sản phẩm/giá/tiền.

## Audit thực tế
25/11/2026 19:44–19:46VN. WSL project venv, SQLite connections mode=ro + PRAGMA query_only=ON + BEGIN. Excluded configured admin/test; no identities exported. systemctl is-active store-bot store-api -> active/active.

Store cache116.809đ; exact bounded stock/price arithmetic max gross9.680đ, cost116.620đ (example product16×2,26×4,9×1). Demand/rights/fees not established. CapCut30Dstock0. Canva1.100−980=120đ and stock1. Customer bank QR receipt does not automatically replenish FatCat (db.py561–605;bot.py1084–1095).

Historical Store: all-time20delivered orders/17buyers, sales791.200−cost731.120−recordedexpenses49.000=recordednet11.080đ. Rolling7d sales260.300−cost238.180=22.120đ, zero recorded expenses, not proof of all costs. Today0delivered. No part belongs to new target. Cost provenance may include catalog fallback.

Cashbot snapshot:4MATCHED periods, bank87.108−customerobligations58.293=owner28.815đ before operating costs, including4.510đ non-bot commission. One unmatched period bank amount remainsNULL. ops_cost_monthly_vnd=1.000.000; existing rule approximately33.333đ/day, allocation to this campaign not decided, true net remainsunknown. Historical owner money is baseline, not earnings from this trial.

Cashbot61accounts,38ever createdlink. Last7d0new;4returning users/8links. Store last7d7new/3view/0QR/0orders. Existing reminder screening32technical candidates after admin/recent7d exclusions is not32buyers and nothing sent. LINK_NUDGE/START_NUDGE0. Existing approved BlackFriday eve reminder26/11 20:30VN kept unchanged. ZT private channel3members, no join-attribution;0source customers/links. Cashbot historical purchase→complete median3.7d(n21),complete→settlement-item7.9d(n13), not bank time or guarantee.

## Ba hướng và điều kiện giữ/bỏ
1. **Cashbot nhu cầu sẵn có:** launch one honest post; retain only if actual source starts/link use, then valid orders and settled owner contribution emerge. Lack of starts is a signal to revise offer/distribution, not increase spam. No fixed conversion forecast without observed rates.
2. **Store ít đơn hơn nhưng đủ biên:** example existing GPT30D167.000−155.820=11.180đ/unit,3units=33.540đ gross with catalogstock3; procurement467.460đ, wallet short350.651đ before costs. This is a held arithmetic scenario, not net30k or approved purchase/resale. Affordability/stock/rights/payment need recheck first.
3. **Khách đã dùng và mua chéo:** existing after-sale Store→Cashbot flow already present. Keep it; don't duplicate notices. Historical store_xsell2new/0links does not demonstrate conversion. Review opt-in/week cap if a future reminder is chosen; do not run old nudge.py unchanged.

## Public-source check affecting execution
Telegram official developer documentation https://core.telegram.org/bots/payments-stars states digital goods/services inside bots require Telegram Stars and disallows other in-app payment methods. Store's current QR flow therefore needs separate resolution; no workaround launched. Verified25/11/2026. Telegram deep-link source payload supports letters/digits/underscore/hyphen; existing Cashbot regex accepts our16-character source and only first-touch new users. No need to change runtime source mapping; dashboard may group it as other, exact-source SQL remains available.

## Proof commands / limitations
Audit agents ran project venv via wsl.exe -d Ubuntu --cd /home/vu/toolsauto -- /home/vu/toolsauto/venv/bin/python -; read-only functions growth_funnel.report, money_flow.snapshot, insights.ops_cost_monthly, engagement.recipients/nudge_candidates/start_nudge_candidates. Existing measure_trial.py loaded via runpy without main; only measure() invoked. Live Telegram channel check only getChat/getChatMemberCount. No vendorGET/buy/sync, messages, QR, money mutation, restart or export of customer identities. Exact fresh campaign preflight and verification will be stored alongside this report.

Target:30.000đ new realized net. Forecastgross, customerwallet topups, historicalnet, followercount, viewcount and pendingcommission never satisfy it. Current outcome: not achieved; netunknown until costs/settlement are attributable. No automatic future monitoring is created.


## Kết quả kiểm cuối — 25/11/2026 19:53 VN
- Fresh preflight15 checks:14pass, account_active=false. PostgreSQL read-only: threads_growth.login_status=INVALID; is_active=false là isolation có chủ đích, không phải lỗi. Phiên IAB @us28qt có đăng nhập nhưng là phiên khác; không suy account bị ban/checkpoint và không sửa cứng trạng thái hay dùng phiên khác để bỏ gate.
- Không claim slot/không submit. publication.json: status=not_attempted_preflight_blocked,attempt_count=0,post_url=null,campaign_marketing_rows=0,source_customers=0,source_created_links=0,new_realized_net_vnd=null.
- verification.json:12checks true,errors=[]; PM2/business bot PIDs/state unchanged,growth=false,haiagentsstopped;captionSHA256matches. No automation/customer/vendor action. Source là16ký tự, match regex hiện có.
- Inline command path: WSL project venv Python stdin; imported read-only helper functions from experiments/threads-genz-20261121/publish_two_posts.py but did NOT call its publisher/preflight/claim. SQLite mode=ro/query_only; Postgres SET TRANSACTION READ ONLY. Stored baseline.json/preflight.json/account-status.json/publication.json/verification.json are fresh readbacks.
- Independent Codex reviewer confirmed the profile gate; reviewer identity is not Anti/Claude. Code source/tests unchanged; no product feature test claimed.
- **Next action:** verify/login the configured posting profile legitimately before a new guarded launch; scope Store payment correction and owner funding decision separately. No campaign is live and no background monitoring scheduled.

**Execution Done. Cần Claude Code verify + handoff.** This covers audit/preparation/guard verification only. Publication held and30k business target remain pending; do not mark Done/archive.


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

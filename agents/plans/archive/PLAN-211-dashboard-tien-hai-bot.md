# PLAN-211 — Dashboard tiền hai bot trên web toolsauto

- Yêu cầu: chủ bot 10/12/2026, «dashboard cho 2 bot hiện tại lên web toolsauto (không phải chondogiadung)… admin tiền hoa hồng, ví các thứ dưới admin còn đơn giản quá… linh hoạt hơn».
- Việc chủ bot cần: chỉnh hoa hồng, ví khách, báo cáo tiền, AI Store, giao dịch ra vào, duyệt hoa hồng hàng loạt, xem và chuyển khoản trên web, «còn nhiều nữa».
- Chủ bot chốt:
  1. Đợt 1 **chỉ xem**. Đợt 2 mới có thao tác tiền.
  2. Thao tác tiền trên web phải **xác nhận qua Telegram**: web chỉ tạo yêu cầu, bot gửi admin tin «Duyệt / Huỷ», bấm Duyệt mới thực hiện.
- Executor:
  - Đợt 1: Claude Code (giao diện và API chỉ đọc).
  - Đợt 2: cần chủ bot duyệt riêng từng nhóm, vì có ghi vào DB bot. Đề xuất giao Anti/Codex làm phần ghi, Claude Code làm giao diện.

## 0. Hiện trạng (10/12, chỉ đọc)

| Thứ | Thực tế |
|---|---|
| Web toolsauto | pm2 `Web_Dashboard`, `manage.py serve`, cổng 8000, chỉ trong mạng nội bộ (Cloudflare tunnel chỉ ra chondogiadung). Đăng nhập bằng cookie (middleware `app/main.py`). SPA React ở `frontend/` build ra `app/static/admin`. |
| Đã có | `/cashback` (Jinja, chỉ đọc: khách, dòng tiền, tra mã; PLAN-089/091). «Khách các bot» `/app/go/bot-users` (PLAN-168). |
| Admin Cashbot | Telegram, `cashback_bot/admin/handlers/` khoảng 6.200 dòng: ví, rút, chính sách, đối soát, quyết toán, giữ quỹ, hạng… |
| Admin AI Store | Telegram `/admin` trong `store_bot/bot.py`: sản phẩm, key, nạp SePay. |
| DB Cashbot | `data/cashback.sqlite`, chạy WAL. Tiền nằm ở `cashback_entries` (ví theo từng đơn), `cashback_payouts` + `payout_events` + `payout_allocations` (rút tiền), `settlement_*` (đối soát kỳ Shopee), `share_policies` / `reserve_policies` / `member_ranks` (tỉ lệ chia). |
| DB AI Store | `data/store.sqlite`: `users, orders, order_items, topups, ledger, capital, expenses, products, stock_items`, Stars… |

**Khoá sẵn trong DB Cashbot (trigger), đợt 2 phải đi qua code bot, không ghi thẳng:**
- Rút tiền đi theo máy trạng thái: `requested → under_review → approved_for_payment → processing → sent_unconfirmed → paid_confirmed`. Muốn `paid_confirmed` phải có chứng từ ngân hàng (`evidence_ref` từ 4 ký tự trở lên).
- Mỗi khách chỉ có 1 yêu cầu rút đang mở.
- Tiền chỉ được `available` khi kỳ đối soát Shopee đã `MATCHED` và đã có quyết định thuế.
- Tiền hoàn của một đơn không được vượt hoa hồng của đơn đó.
- `share_policies` và `payout_allocations` chỉ được thêm, không sửa, không xoá.

## 1. Đợt 1: chỉ xem (Claude Code)

Nhóm menu mới **«Hai bot»** trên SPA (`/app/go/bots/...`). Các trang:

| Trang | Nội dung |
|---|---|
| Tổng quan tiền | Cashbot: hoa hồng ghi nhận, đã chia khách, phần giữ lại, đang nợ khách (chờ + có thể rút), đã trả. AI Store: doanh thu, vốn FatCat, chi phí, lãi. Chọn kỳ (7 / 30 ngày / tháng này / tháng trước), biểu đồ theo ngày, so với kỳ trước. |
| Giao dịch ra vào | Một dòng thời gian chung cho cả hai bot. Tiền vào: Shopee trả kỳ, nạp SePay, đơn AI Store. Tiền ra: trả khách rút, vốn FatCat, chi phí. Lọc theo bot / loại / ngày. |
| Ví khách | Danh sách khách có tiền (chờ, có thể rút, đã rút), tìm, sắp xếp. Chi tiết khách: từng đơn, hoa hồng, phần chia, trạng thái, yêu cầu rút. Số tài khoản chỉ hiện 4 số cuối. |
| Rút tiền | Hàng đợi theo trạng thái, tuổi yêu cầu, tổng tiền mỗi trạng thái. |
| Hoa hồng | Tỉ lệ chia đang áp dụng và lịch sử, mức hạng, giữ quỹ. Bảng «khách nhận bao nhiêu trên 100k hoa hồng» theo từng hạng. |
| AI Store | Đơn, nạp, sản phẩm (giá bán, giá vốn, tồn, lãi mỗi món), vốn FatCat. |

**Kỹ thuật:**
- API mới ở `app/features/bots_finance/` (prefix `/bots/api`). Chỉ mở DB `mode=ro`, dùng lại `cashback_bot.insights` và các hàm đọc có sẵn, không tính lại công thức tiền ở chỗ khác.
- Giao diện ở `frontend/src/features/bots-finance/`. Màu theo bảng sẵn có của dashboard.
- Không xuất file. Không hiện số tài khoản đầy đủ, khoá API, cookie.
- Test API trên DB tạm, không gọi mạng.
- Sau khi xong: chủ bot `pm2 restart Web_Dashboard`.

## 2. Đợt 2: thao tác (chủ bot duyệt từng nhóm)

**Cách làm chung:**
- Web ghi một «yêu cầu» vào hàng chờ (bảng mới hoặc `admin_drafts`).
- Bot Cashbot / AI Store đọc hàng chờ, gửi admin tin Telegram «Duyệt / Huỷ» kèm tóm tắt số tiền.
- Bấm Duyệt thì **chính hàm admin Telegram đang chạy** thực hiện. Trigger trong DB vẫn chặn như cũ, và có ghi nhật ký ai làm gì.
- **Chủ bot chốt 10/12: bấm Telegram từng cái mất thời gian.** Nên xác nhận theo lô và theo mức rủi ro:
  - Việc không đụng tiền (đánh dấu «đã kiểm tra» đơn cảnh báo, ghi chú): làm thẳng trên web, chọn nhiều đơn một lần, có ghi nhật ký. Không qua Telegram.
  - Việc đụng tiền (duyệt rút, đổi tỉ lệ, cộng trừ ví): web gom cả lô thành **một** tin Telegram, bấm Duyệt một lần cho cả lô (kèm số món, tổng tiền).

| Nhóm | Việc |
|---|---|
| Rút tiền / chuyển khoản | Duyệt nhiều yêu cầu một lúc. Hiện mã VietQR (ngân hàng, số tiền, nội dung) để chủ bot quét bằng app ngân hàng. Nhập mã giao dịch để đánh dấu «đã chuyển». Web **không tự chuyển tiền** (chưa có API ngân hàng). |
| Hoa hồng | Đổi tỉ lệ chia, giữ quỹ, mức hạng. Có xem trước «khách nhận bao nhiêu», áp từ link mới (như luồng Telegram). |
| Duyệt hoa hồng hàng loạt | Web có danh sách «Gian lận / cần kiểm tra», «Chờ xác minh», «Hoa hồng thay đổi» (giống màn 🧾 Duyệt hoa hồng của Telegram). Tick nhiều đơn → «Đã kiểm tra» một lần (`mark_conversion_reviewed`, không đổi tiền). Tiền vào ví vẫn do kỳ đối soát MATCHED quyết định. 10/12 có 4 đơn cần kiểm tra, 4 đơn đã xem chờ Shopee, 6 đơn chờ xác minh. |
| Ví | Cộng / trừ thủ công có lý do. Cần thiết kế vì `cashback_entries` gắn theo đơn. |
| AI Store | Sửa giá bán, bật / tắt món. |

## 3. Nghiệm thu đợt 1
- `pytest` test API mới qua. Build SPA không lỗi.
- Chụp màn hình từng trang (máy tính và điện thoại), so số tổng với màn `/admin` Telegram và trang `/cashback`.
- Ghi proof vào đây, cập nhật `current-status.md`.

## 4. Proof đợt 1 (10/12/2026)
- Trang `/app/go/bots-finance` có 6 tab: Tổng quan, Giao dịch ra vào, Ví khách, Rút tiền, Hoa hồng, AI Store. API `/bots/api/*` nằm sau cookie đăng nhập (không có trong danh sách đường dẫn công khai).
- `tests/test_bots_finance_api.py` 3 test pass. Nhóm test admin, chính sách, insights của Cashbot không thêm lỗi so với bản gốc (12 lỗi đều có sẵn).
- `cashback_bot/admin/panel.py`: tách `stored_rates(conn)` ra thành hàm cấp module để web đọc cùng hàm với bot. Hành vi giữ nguyên.
- Chụp 6 tab và bản điện thoại trên server tạm cổng 8019 (chỉ router mới và SPA). Số khớp nhau: «Trong ví» ở tab Ví khách = «Trong ví, rút được» ở tab Tổng quan = 63.813đ.
- Build SPA vào `app/static/admin` nhưng không commit bản build, vì thư mục này đang có bản build dở của phiên khác. Trang chỉ hiện sau khi chủ bot `pm2 restart Web_Dashboard`.

## 5. Đợt 2: tiến độ (chủ bot 10/12: «mọi thao tác hiện tại ở tele đưa lên web»)

Thứ tự làm (mỗi nhóm dùng lại hàm admin Telegram, ghi cùng `admin_change_audit`):

| # | Nhóm (menu Telegram) | Đụng tiền? | Xác nhận | Trạng thái |
|---|---|---|---|---|
| 1 | 🧾 Duyệt hoa hồng: đánh dấu đã kiểm tra | Không | Làm thẳng trên web | **Xong** 9d6098e1 |
| 2 | 👛 Ví khách → yêu cầu rút: duyệt, VietQR, nhập mã giao dịch, đã nhận | Có | Một tin Telegram cho cả lô | **Xong** bebfdcf8 (chờ restart bot) |
| 3 | 💰 % hoàn, 🎖️ Hạng (tỷ lệ + điều kiện lên hạng) | Có | Một tin Telegram | **Xong** 8c8270f3 (chờ restart bot) |
| 3b | 🧾 Dự phòng thuế & phí + huỷ lịch đã hẹn | Có | Một tin Telegram | **Xong** a3551114 (chờ restart bot) |
| 4 | 💳 Kỳ thanh toán Shopee (đối soát, quyết toán) | Có | Tiền về + đóng điều chỉnh qua một tin Telegram; đối soát lại, đã xem làm thẳng | **Xong** (chờ restart bot) |
| 5 | AI Store: giá bán, bật / tắt món, nạp tay, hoàn tiền | Có (nạp, hoàn) | Giá, bật/tắt làm thẳng; nạp, hoàn qua Telegram | **Xong** (chờ restart store-bot) |
| 6 | Hỗ trợ (ticket), thông báo, deal, nhắc sale | Không | Làm thẳng trên web | **Xong** (chờ restart Web_Dashboard) |

Proof nhóm 1: `tests/test_bots_finance_api.py` 4 pass (lô 4 id → ghi 2, bỏ qua đơn gian lận, không đổi hoa hồng, 2 dòng nhật ký `via: web`).
Bấm thử trên bản sao DB thật (server tạm cổng 8019, đã xoá bản sao): ghi 1 đơn, nhật ký đúng. Ảnh máy tính, điện thoại, ngăn chi tiết.

Proof nhóm 2 (10/12): `cashback_bot/admin/handlers/web_batch.py` (bảng `web_admin_requests`, nút `c:wr:ok|no:<id>:<nonce>`, hạn 30 phút),
`app/features/bots_finance/payout_batch.py`, `tests/test_web_batch.py` 5 pass:
- thiếu mã GD hoặc tài khoản chưa xác nhận thì không tạo lô;
- một lần bấm ghi đã trả và nhắn khách; khách bấm bị từ chối; sai nonce hoặc bấm lần hai không làm gì;
- Huỷ không đổi gì; từ chối trả tiền về ví và khách thấy lý do;
- món đổi version sau khi tạo lô bị bỏ qua; lô quá hạn không chạy;
- web chỉ tạo lô, không ghi tiền; số tài khoản đầy đủ chỉ ở `/transfer`.
5 test lỗi ở payout_lifecycle, payout_safety, wallet và backup vẫn lỗi khi gỡ thay đổi `routes.py`: lỗi có sẵn từ phần sửa dở của phiên khác.
Chụp trên DB giả (đã xoá): mã QR, nhập mã GD, gửi lô, lô chờ duyệt; bấm Duyệt thì trang hiện «Đã xong» và lịch sử «Đã nhận».

Proof nhóm 3 (10/12): lô `policy` trong `web_batch.py`. Bấm Duyệt thì bot tạo bản nháp `share_drafts` / `admin_drafts`, rồi gọi
`PolicyAdmin._share_action` / `_confirm` và `MembershipAdmin._save`. `stored_rates` chuyển sang `admin/common.py` (panel import lại).
`tests/test_web_batch.py` có 4 test mới, tổng 13 pass:
- một lần bấm áp đủ 3 thay đổi, có nhật ký;
- chặn sai thứ tự hạng, số lẻ, quá 70%, điều kiện Vàng < Bạc, lô không đổi gì;
- tỷ lệ «từ 0 giờ mai» không đổi tỷ lệ hôm nay;
- API xem trước và tạo lô.
19 test lỗi ở pricing_policy, reserve, share, wallet và backup vẫn lỗi y hệt khi gỡ 4 file cashback của thay đổi này: lỗi có sẵn.

Proof nhóm 3b (10/12): lô `policy` có thêm `reserve` (loại tài khoản, phí, thuế, ngay / 0 giờ mai → `_reserve_action`) và `cancel`
(lịch tỷ lệ chia / dự phòng chưa tới mốc → `_policy_cancel`). `tests/test_web_batch.py`: 10 pass, cùng `test_bots_finance_api.py` là 14.
Test mới kiểm chặn >50%, chặn thiếu loại tài khoản, áp ngay, hẹn mai rồi huỷ qua lô, chặn huỷ mốc đã hiệu lực,
nhật ký có `reserve_apply` và `reserve_cancel`. Đã chụp trên DB giả (đã xoá).

Proof nhóm 4 (10/12): lô `settlement` trong `web_batch.py`: `bank` → `shopee_payout.confirm_bank` (số phải bằng `expected_payout`
lúc tạo lô và lúc bấm), `adjust` → `SettlementEngine.resolve_adjustment`. Web đọc qua `app/features/bots_finance/settlement.py`
(kỳ từ `money_flow.snapshot`, chi tiết từ `evaluate` không ghi, nhãn lấy từ màn Telegram). Làm thẳng: `POST /settlement/{id}/reconcile`,
`POST /settlement/evidence/{id}/seen` (nhật ký `admin:<id>:web`). Tab «Kỳ thanh toán».
`tests/test_web_batch.py` 12 pass (thêm: một lần bấm ghi tiền về + đóng điều chỉnh, chặn số đã đổi / đã xác nhận / đã đóng; API đọc,
đối soát lại, đã xem, tạo lô không ghi tiền); cùng shopee_payout, settlement, admin: 123 pass.
Đọc thử trên DB thật (chỉ đọc) 6 kỳ; đối soát lại chạy trên bản sao (đã xoá). Chụp trên DB giả (đã xoá): tick, gửi lô, ngăn chi tiết, điện thoại.

Proof nhóm 5 (10/12): cả 33 món là hàng FatCat nên «sửa giá» = mức tăng giá (chung / riêng từng món) như 💲 Tăng giá bán,
qua `Fulfiller(repo, None).preview / set_markup` (không gọi FatCat). Làm thẳng: mức tăng, bật/tắt món. Đụng tiền: lô
`store_bot/web_batch.py` (bảng `web_admin_requests` trong store.sqlite). Luồng nền bot gửi một tin `a:wr:ok|no:<id>:<nonce>`;
bấm Duyệt thì chạy `confirm_topup` + `on_topup_credited`, `cancel_topup` + `close_topup_notice`, `adjust_balance` + nhắn khách.
Người làm ghi `admin:<id>:web`. Web: `app/features/bots_finance/store_admin.py`, endpoint `/bots/api/store/*`.
`tests/test_store_web_batch.py` 3 pass: một lần bấm cộng nạp + hoàn ví và nhắn khách; khách / sai nonce / bấm lần hai không làm gì;
Huỷ và hết hạn không đổi gì; mã đã xác nhận trên Telegram thì lô bỏ qua; API mức tăng, xem trước không ghi, bật/tắt, tìm khách, tạo lô.
3 test lỗi trong `test_store_bot.py` (trang public, ví FatCat thấp) vẫn lỗi khi gỡ thay đổi `bot.py`: lỗi có sẵn.
Đọc DB thật chỉ đọc: mức chung +5%, 33 món (13 đang bán), xem trước +10% đổi 11 món. Chụp trên DB giả (đã xoá).

Proof nhóm 6 (10/12): `app/features/bots_finance/engage.py`, tab «Hỗ trợ» và «Nhắc & deal». Mỗi nút gọi đúng lớp Telegram
(`DealsAdmin.route`, `EngagementAdmin.route`, `AnnounceAdmin._send`) hoặc `support.transition` / `admin_reply` +
`SupportAdmin._tell_customer`; 📊 Lịch sử ghi như `_log_setting`, thêm `via: web`. Báo mã chỉ có bật/tắt và «gửi mọi khách»;
gắn kênh vẫn làm trên Telegram (cần bot thấy kênh). `tests/test_bots_engage.py` 4 pass: ticket đổi trạng thái (cần lý do khi
kết luận), trả lời khách (escape HTML), công tắc + bỏ/lấy lại món có nhật ký `via: web`, duyệt / bỏ qua / huỷ duyệt lượt nhắc sale
và chặn lượt đã gửi, tin giới thiệu mỗi khách một lần. Bộ test Cashbot announce / engagement / terms_support / deals: 56 pass ở
HEAD (worktree sạch); trong thư mục làm việc có 7 lỗi do phần sửa dở chưa commit của phiên khác ở `cashback_bot/`.
Đọc DB thật (bản sao, đã xoá): 0 ticket, 4 lượt nhắc sale 25/12 · 1.1 · 15/1 · 25/1 chờ duyệt, 53 món hời. Ảnh trên DB giả (đã xoá).
Sự cố: script dựng DB giả gọi helper `_link` ngoài pytest nên gửi một yêu cầu rút gọn link giả tới cầu nối shopee-mcp 9224
(timeout 6 giây, không tạo link). Đã thêm chặn kết nối ra ngoài cho server xem trước và ghi nhớ để lần sau chặn trước.

- 11/12: chủ bot cho archive → Done.

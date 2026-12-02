# PLAN-195: vận hành thử checkout Stars cho một SKU

## Trạng thái bản triển khai
Code và test nằm trong PLAN195/TASK082/ADR069. Chủ bot cho phép Codex thực hiện, tự kiểm chứng và handoff, không chờ Anti/Claude cho scope này. Mặc định tắt. Chưa chỉnh `.env`, giá VND/XTR, vốn, ví khách, schema production hoặc restart. Chưa có giao dịch Stars thật hoặc lợi nhuận được chứng minh từ feature.

Đây là pilot cho một SKU, mỗi invoice một sản phẩm. Những món khác vẫn theo luồng VND hiện có; không gọi đây là chứng nhận toàn Store đã chuyển Stars. Campaign chào bán Store và allowlist link hiện vẫn held; không tự bật marketing sau khi tests xanh.

## Các gate trước bật thật
- Đúng sản phẩm/nguồn/chuyển giao/thời hạn/bảo hành/hoàn có bằng chứng. Quyền vận hành đại lý FatCat đã được ghi trong PLAN097; không cần xin lại quyền đó.
- Chủ bot chốt giá nguyên Stars và kinh tế tiền thực nhận/chi phí. Không suy giá Stars từ một tỷ giá hoặc mức thưởng giả định, không sửa giá VND hiện có.
- Vốn nhà cung cấp đủ giao và đã kiểm tra; tiền khách trong ví Store hoặc Stars không tự thành vốn FatCat. Không tự nạp, mua thử hoặc chuyển tiền.
- Đối soát toàn bộ QR intent và đơn pending VND của SKU. Pending QR hoặc paid QR chưa có canonical order của mọi món lấy từ FatCat sẽ chặn Stars precheckout, không tự bỏ nghĩa vụ theo tuổi. QR cũ đã được trả đúng intent được grandfather qua luồng cũ, không trừ ví hai lần.
- Backup DB riêng tư trước bất kỳ migration/restart. Test migration trên bản sao không thay cho backup tại thời điểm rollout.
- **Cả store-api và store-bot phải chạy cùng bản guard mới trước khi bật Stars.** Process API cũ có thể vẫn giữ class cũ và không biết reservation Stars. Không chỉ cập nhật file trên đĩa rồi bật một process.

## Cấu hình
Không có giá mặc định và không có cờ xác nhận nguồn được tự đánh dấu.

```text
STORE_STARS_ENABLED=false
# Chỉ điền sau khi đã chốt:
# STORE_STARS_PRODUCT_ID=<một ID đã xác minh>
# STORE_STARS_PRICE_XTR=<số nguyên Stars đã duyệt>
# STORE_STARS_TERMS_REF=<tham chiếu nguồn/điều kiện đã xác minh, tối đa180ký tự>
```

Bật mà thiếu product/price/terms hoặc giá trị sai sẽ ConfigError. Không dán token/API key hoặc nội dung hàng vào tài liệu, log, chat hay báo cáo. TERMS_REF là tham chiếu phục vụ kiểm chứng, không phải tự động chứng minh quyền phân phối.

Sau khi riêng việc rollout/restart được chủ bot duyệt: backup, áp migration additive, cập nhật cả hai service khi flag vẫn false; xác minh cùng version/guards; rồi bật đúng cấu hình một SKU và restart có kiểm soát. Lệnh restart chỉ là thao tác chủ bot thực hiện theo quyết định riêng, không do task này chạy. Một canary thanh toán/giao/đối soát thật là cổng còn thiếu sau tests, không được tự mua bằng tiền thật để tạo proof.

## Luồng và các trạng thái
- Invoice: `sendInvoice`, currencyXTR, provider_tokenrỗng, đúngmộtpricesitem, payload ASCII ngẫu nhiên, start_parameterkhôngrỗng. Ghi sending trước HTTP; timeout/failure để unknown, không gửi lại mù.
- Precheckout: buyer/payload/currency/amount/terms/SKU/cost/stock/cachetime/giờmởcửa và nghĩa vụ VND cũ được kiểm trong transaction ngắn. DBbusytimeout1giây; Telegramanswertimeout5giây, không gọi vendor trong precheckout. Approval chưa phải payment.
- Một approval chưa giải quyết giữ vendor exposure độc quyền của pilot. Mọi upstream VND buy/releasewaiting và việc tạo QR mua hàng mới đều tôn trọng hold; tạo QR và giữ chỗ Stars dùng cùng transaction guard nên không thể cùng được chấp nhận. Sync rawbalance không xóa hold. Đơn VND pending có trước chặn approval Stars. Đây là giới hạn concurrency có chủ ý, cần pilot nhỏ.
- Payment: `stars_charges` ghi durable trước executor; cùng charge là replay. Charge thứ hai hoặc payload/amount/buyer lạ là liability/quarantine, không mất receipt và không tạo đơn thứ hai. Flag tắt không bỏ qua receipt đã phát sinh. Polling không ack vượt financial update nếu persistence thất bại.
- Fulfillment: một requestid được giữ cố định. Timeout/202/429/5xx dùng lại cùng key; không chuyển sang requestid mới. Paid/unknown phục hồi nền; processing lease90giây cho phép khôi phục cùng process sau lỗi DB. Không gọi repo.buy/legacyVNDrefund cho Stars.
- Vendor delivery khác customer delivery. Hàng được lưu kín trong Stars checkout; customer send ghi fence/attempt/messageid riêng. Send hoặc lưu receipt bị timeout → unknown, không tự gửi lại. Khách gõ `/stars` và bấm đúng đơn của mình để yêu cầu xem/gửi lại rõ ràng, không mua lại. Item dài gửi file riêng, không ghi vào report.
- Refund: vendor reject chắc chắn chuyển refund_required. Không tự gọi hoàn tiền thật từ UI hoặc background. Entry `refund_authorized(charge_id, authorization_ref)` chỉ dành operator với phê duyệt cụ thể. Fencesending ghi trước HTTP; chỉ True/refunded_payment mới confirmed. Unknown không auto retry. Refund khi vendor đang xử lý không làm mất cost/item/order evidence trả về sau; không giao hàng mới cho checkout đã refunded.

## Khôi phục có chứng từ, không sửa SQL bằng tay
Các method dưới thuộc `StarsLedger(repo)`; gọi trong môi trường operator được phép, dùng đúng payload nội bộ, không xuất ID khách/nội dung hàng. API chỉ lưu metadata/evidence, không là quyền tự hoàn/nạp tiền.

1. Approval bị bỏ dở: sau ít nhất30phút, đối chiếu giao dịch Telegram thực tế. Chỉ khi xác minh chưa trả mới gọi `release_verified_unpaid(payload, proof_ref)`. Hết thời gian một mình không đủ bằng chứng. Receipt đến muộn vẫn được journal/quarantine để đối soát/hoàn, không tự mua bằng vốn đã giải phóng.
2. Vendor fulfilled thiếu giá thực: lấy chứng từ charge/refund thật rồi gọi `record_verified_vendor_cost(payload, charged_vnd, refunded_vnd, proof_ref)`. Không nhập cost catalog thay chứng từ. Sau đó cần GETbalance mới bắt đầu sau kết quả vendor; method không tự mở hold bằng một snapshot cũ.
3. Refund đang sending/unknown: đối chiếu charge/Telegram transaction trước quyết định mới; không gọi lại để thử. Startup và stale-fence recovery ghi unknown, không đoán confirmed.
4. Customer delivery unknown: không tự resend. Khách có thể tự mở `/stars`; dùng proof attempt/messageid khi điều tra. Luôn giữ payload/charge/customer binding.

## Tiền và chứng từ
Stars nằm trong6bảng mới: checkouts, charges, precheckouts, delivery_attempts, vnd_evidence, operator_reviews. Không dùng orders.total/refunded VND, không cộng Stars vào wallet VND. Dashboard/orders VND cũ không được coi là tổng giao dịch Stars; đọc ledger Stars riêng cho proof.

`paid_at` lấy từ message.date, `received_at` là lúc commit; thiếu thời điểm thanh toán không đủ contribution. Vendoractualcharge/refund/source/completedtime và customerdeliveryreceipt lưu riêng. Auto-capital dừng khi exposure/cost Stars chưa rõ; khi có cost thật và snapshot GET đủ mới, trừ cost đúng một lần trước giải hold. GET cũ đến muộn không ghi đè số dư mới hay tạo vốn ảo.

Contribution dùng `StarsLedger.contribution(payload)`. Chỉ có số khi deliveryconfirmed, paidtimestamp, actualvendorcost và bộ chứng từ VND đầy đủ. `add_vnd_evidence(...)` là evidence append-only với proof_refunique:

```text
net_settled_proceeds_vnd
- actual_vendor_cost_vnd
- additional_fees_vnd
- outstanding_liability_vnd
- direct_cost_vnd
```

Net settled proceeds đã gồm khoản phí/hoàn bị khấu trừ trong settlement. Chỉ nhập additionalfees chưa nằm trong số net; không trừ lại phí/hoàn. Mỗi0phải được xác minh, không dùng0cho dữ liệu thiếu. Tiền nạp, lịch sử, Stars chưa quy đổi/đối soát, spread cache và lượt xem không thành lợi nhuận. Source checkout là first-touch đã lưu nếu có, không chứng minh quan hệ nhân quả hay gán lại khách cũ. Chi phí cố định/lãi ròng vẫn đo riêng.

## Tắt / rollback
Tắt flag chặn invoice/precheckout mới nhưng tiếp tục nhận và phục hồi payment/vendor/delivery/refund liabilities cũ. SKU đã từng được quote Stars được giữ currency boundary: không tự xuất lại QR/VND khi bỏ cấu hình hoặc đổi SKU; màn hình tạm đóng và `/stars` vẫn hoạt động. Không xóa table/history/unknown, không downgrade sang binary bỏ qua receipts còn tồn. Không giải hold hoặc tuyên đã hoàn bằng click/timeout.

## Proof trong repo
- reports/store-stars-20261126/verification.json và store-suite-output.txt: lệnh, output, exitcodes, network guard.
- reports/store-stars-20261126/migration-copy-proof.json: backup riêng tư, migrationcopy2lần, legacyhashes/stats/integrity/FK; không xuất dữ liệu khách.
- PLAN195/TASK082/ADR069: scope, quyền owner, proof từng bước và trạng thái rollout.
- Nguồn Telegram đã kiểm26/11/2026: https://core.telegram.org/bots/payments-stars và https://core.telegram.org/bots/api#sendinvoice (XTR/invoice/precheckout/successfulpayment/refund).

Tests xanh chỉ chứng minh phần mềm trong phạm vi test. Không phải đã có khoản thanh toán thật, quyền nguồn hàng hoàn tất, đủ vốn, cấu hình giá được duyệt hoặc30k mới.

## Preactivation follow-up — 26/11/2026
Official checklist rechecked26/11: https://core.telegram.org/bots/payments-stars requires /paysupport and accessible terms with buyer agreement before purchase. /paysupport now reaches the existing merchant contact route even when new Stars invoices are disabled. This route does not execute a refund.

Clicking the Stars product payment button now displays the configured terms reference, exact SKU/price and merchant-support notice. The buyer must explicitly click agreement before invoice creation. A one-use buyer-bound token expires after15minutes and binds SKU/upstream/name/referenceprice/XTRprice/terms hash; stale/changed/tampered/cross-buyer/group callbacks cannot create an invoice. The snapshot is checked again before invoice send. Agreement hash/time/amount are stored privately against the checkout payload in existing state; no schema change.

TERMS_REF must point to accessible, verified, stable-version terms covering the exact product, delivery, ownership, warranty and refund policy. A nonempty string or buyer click does not verify supplier rights or approve terms. Do not activate against a placeholder or mutable unversioned policy.

Fresh combined follow-up verification is in recovery-verification-20261126.json and recovery-suite-output-20261126.txt:271passed (214Store-related including70Stars, plus57heartbeat guards), zero live connection attempts under connect/connect_ex block, Ruff/AST/scoped diff pass. These supersede the original source hashes only for modified files; historical proof remains intact.

Review ACTIVATION-PACKET-20261126.md and activation-readiness-20261126.json before requesting a concrete rollout decision. Feature, quote, funding and production remain unchanged; no real canary or new profit is claimed.

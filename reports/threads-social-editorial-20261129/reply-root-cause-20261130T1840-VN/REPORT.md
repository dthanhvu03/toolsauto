# PLAN-201 — Nguyên nhân gốc rễ reply bị giữ

Kết luận lúc 2026-11-30T19:03:04.284859+07:00: đã xác nhận ba điểm chặn bằng source, tái hiện có kiểm soát, đọc trang thật và log tự nhiên của worker. Chưa sửa logic gửi reply.

## 1. Nháp hết hạn ngữ cảnh trong lúc chờ AI

Worker đọc snapshot, đóng browser, rồi gọi tuần tự source-policy → planner → output-policy. Sau khi AI xong, hệ thống dùng lại snapshot ban đầu để tự duyệt. `_social_context_hold_reason` chỉ chấp nhận tuổi snapshot ≤60 giây; không có bước đọc lại sau AI. Nếu quá hạn, action đã lưu nhưng còn draft; nháp tồn tại không được tự duyệt lại theo cơ chế chống quét backlog.

**Proof chạy thật:** lúc 2026-11-30T19:00:00.220963+07:00, worker tự ghi `stage=autoapprove reason=context_observation_stale snapshot_age_ms=80184`. Context đã 80.184 giây; số draft tăng52→53, không có submit. Proof `live-gate-observation.json`.

**Causal reproduction:** cùng một draft thật và cùng các điều kiện còn lại, snapshot0/59/60s được duyệt;61/90/180s bị giữ. `helper-pure/approval-snapshot-age-reproducer.json`. Điều này không chứng minh mọi draft cũ có cùng tuổi: observed_at/timing lịch sử không được lưu đủ để đối chiếu từng bản.

**Hướng sửa:** đọc lại ngữ cảnh sau khi AI viết xong; chỉ duyệt nếu nội dung/tác giả/parent/media liên quan vẫn khớp bản đã đánh giá. Giữ nguyên ngưỡng60s và mọi gate hiện hành; không tự duyệt hàng loạt nháp cũ.

## 2. Hai bản đã duyệt bị giữ vì fingerprint của toàn bộ bản đọc thay đổi

Hai approved action hiện có đều đọc lại thành complete; root text và toàn bộ material dùng cho model khớp receipt. Tuy vậy `_social_receipt_valid` đòi `snapshot.context_hash == receipt.reader_hash`; cả hai đều không khớp. Worker tự ghi hai lần `stage=publish_receipt reason=reader_snapshot_changed`, với snapshot chỉ17ms và1ms tuổi. Đây không phải lỗi quá60s.

**Proof trang thật:** `live-readonly-reply-preflight-attempt2.json`; toàn bộ hai approved row giữ nguyên, profile đóng/unlocked, không composer/claim/gửi. Thử nhạy cảm chỉ trên bản sao trong RAM: cập nhật reader_hash theo snapshot vừa đọc thì validator ban đầu PASS, không persist hay approve bản sao.

Fingerprint hiện tính cả cấu trúc/raw media metadata. Tái hiện chỉ đổi expiry/signature của URL ảnh đã làm reader_hash đổi dù text/author/parent và model material giữ nguyên. Đây là proof cơ chế nhạy với metadata, chưa phải proof trường CDN cụ thể đã đổi trên hai bài thật vì raw snapshot ban đầu không được lưu. Các bộ đếm likes/replies/followers bị reader chuẩn hóa về0; không gán chúng làm nguyên nhân thực.

**Hướng sửa:** fingerprint ổn định cho các dữ kiện có ý nghĩa, giữ khóa nội dung, tác giả, root/parent, speaker/order và media có liên quan; xử lý riêng metadata tạm thời. Không bỏ kiểm tra hash một cách tổng quát.

## 3. Preflight reply đi qua đường đọc JSON chưa được sửa

`GrowthBrowser.read_thread_context` đã lọc JSON nền trước giới hạn16 payload. Nhưng `GrowthWorker._visible_social_context` ở lần kiểm tra ngay trước gửi lại đưa toàn bộ captured+embedded JSON vào parser, bỏ qua bộ lọc này.

**Proof hai trang thật:** mỗi trang có22 captured payload; initial read complete nhưng chính `_visible_social_context` trả `held/context_budget_payloads`, worker reason `reader_context_budget_payloads`. Trên bản sao RAM đã gắn reader_hash hiện tại, validator ban đầu PASS nhưng preflight vẫn FAIL. Không có send trong phép thử. `live-readonly-reply-preflight-attempt2.json`.

**Exact method reproduction:**24 payload thô chỉ có1 liên quan; đường initial filter complete, method preflight thật trả budget hold. `helper-hash/replyhash-result.json`.

**Hướng sửa:** dùng chung relevance screening ở initial read và preflight, giữ mọi potential conflict và giới hạn hiện có; không tăng cap16 để che lỗi.

## Phạm vi thực hiện và kiểm thử

Chỉ thêm chẩn đoán trong worker.py và3 regression test tương ứng trong tests/test_threads_growth.py. Bản thân receipt validator,60s guard và toàn bộ policy/identity/quota/fence/proof/backlog protection giữ nguyên.60 worker functions không đổi; preflight boolean/gate fields giữ nguyên. Log chỉ có stage, reason cố định và tuổi snapshot có giới hạn; không ghi text/URL/actionID/handle/hash. Independent Codex review không thấy blocker; không phải Anti/Claude sign-off.

- Regression trước patch:3FAILED vì chưa có log chẩn đoán.
- Sau patch:3focusedPASS; fullgrowth393PASS và1 lỗi fixture cũ test_checkpoint_safeguards_1411 vẫn kỳ vọng role Cashbot-only trong khi owner đã duyệt cả hai bot; zero socket attempts.
- AST/Ruff/scoped diffPASS. Evidence `diagnostics/REPORT.md`, `verification.json` và test outputs.

## Runtime và giới hạn

Đã dừng riêng Threads_Growth ở fresh waiting/no browser/no canonical-or-legacy-unsettled lúc18:51:03VN; oldPID246423 gone. Phép mở browser đối chiếu đầu tiên đóng sớm, không đổi DB/profile unlocked; lần2 thành công. Sau khi đóng profile, restart bản diagnostic exit0 lúc18:55:31VN, PID267658 online. Các lượt ghi gate ở trên là hoạt động tự nhiên của worker sau restart, không ép đăng hoặc duyệt.

Final checks: 11/11PASS. Source release/config/roles/limits/#2622 và các PM2 process khác khớp snapshot; heartbeat khớp PID, errornull; stderr mới rỗng; canonical/legacyunsettled0. Chi tiết `runtime-final.json`. Action counts hiện tại: `[{"lane": "opener", "state": "approved", "n": 2}, {"lane": "opener", "state": "draft", "n": 53}, {"lane": "original", "state": "posted", "n": 2}]`.

Đây là milestone tìm nguyên nhân, chưa phải sửa xong nhánh reply. Không public diagnostic send, không bulk approval/retry, không thay provider/customerbot/financial flow, commit/push/archive hoặc tự ký gate. Không suy draft hoặc original post thành khách mới. PLAN-201/TASK-086 giữ In Progress; business repair, pilot/review/outcomes còn chờ.

**Execution Done. Cần Claude Code verify + handoff.** Root-cause diagnosis and diagnostic runtime proof only.

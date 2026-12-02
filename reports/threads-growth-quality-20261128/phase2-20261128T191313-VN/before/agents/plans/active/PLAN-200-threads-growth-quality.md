# PLAN-200 — Chất lượng hội thoại Threads Growth

Executor: Codex. TASK-085. Date: 2026-11-28 Asia/Saigon. Status: In Progress. Pha 1 software-verified; runtime đã xác nhận mở lại profile giữa từ khóa và hết vòng. Tác vụ đến hạn xen kẽ chưa trực tiếp quan sát. Pha 2–5 chưa execute; Anti Sign-off chưa duyệt.

Audit: `reports/threads-growth-quality-20261128/AUDIT.md`.

## Bối cảnh đã đọc

Đã đọc `agents/handoffs/current-status.md`, PLAN active liên quan (158, 159, 163, 167, 171, 179, 185), ADR-066 và ADR-067, git status và lịch sử `app/features/threads/growth`. Worker đang chạy. Morning shift đã dừng. Không có PLAN nào đã làm sáu hướng dưới đây.

Đường dẫn thật:

- `app/features/threads/growth/worker.py`
- `app/features/threads/growth/runner.py`
- `app/features/threads/growth/acquisition.py`
- `app/features/threads/growth/browser.py`
- `app/features/threads/growth/storage.py`
- `app/features/threads/growth/search_strategy.py`
- `app/features/threads/growth/config.py`
- `app/features/threads/growth/conversions.py`
- `app/features/threads/growth/dm_agent.py`
- `storage/db/config/threads_growth_accounts.json`
- `data/threads_growth.sqlite`
- `logs/app.log`

## Quyết định của plan này

- Giữ một worker, một browser mỗi profile tại một thời điểm. Không thêm process, Redis hay hàng đợi mới.
- Pha 1 được giao ngay. Các pha sau chỉ bắt đầu khi pha trước đã có proof trong file này và Anti không bảo dừng.
- Không đổi số 20/ngày, 3/giờ, không bật `@anlinh`, không đổi `00:30-06:30`.
- Không sửa tỷ lệ link 85% trong các pha được giao lúc này.
- Cột mới, nếu tới pha 4, chỉ thêm bằng `_EXTRA_COLUMNS` sẵn có. Không tạo framework migration.
- Working tree bẩn. Không revert, không commit, không push trừ khi chủ bot yêu cầu riêng.

## Phạm vi hoãn

| Hạng mục | Lý do hoãn |
|---|---|
| Chia 16 suất tìm khách và 4 suất follow-up | Hai bộ đếm đang tách. Follow-up không bị reply mới lấy mất suất. Chưa có ca follow-up bị đói quota. |
| Đổi thứ tự `approved_queue` theo nhu cầu mua | `min_reach` đang 0. Chưa có số liệu thử nghiệm. Hàng approved lúc audit bằng 0. |
| Thử hỏi thêm trước khi gắn link | A/B hiện là hai mã `?start=`, không phải thử link. Chưa có reach theo kiểu reply. |
| Suy ra click hoặc đơn theo từ khóa | `conversions` chỉ có mã `/start`. Không gắn từ khóa. |
| Tách worker | Log 28/11 vẫn mở profile giữa hai vòng quét. Nghẽn là tick đồng bộ, không phải thiếu process. |
| Sửa gateway chat completions | Fallback vẫn viết được reply. Nằm ngoài growth. |

## Pha 1 — Nhả browser giữa các từ khóa

Mục tiêu: trong một vòng quét, tác vụ inbox, hàng chờ hoặc follow-up đã đến hạn chạy trước từ khóa tiếp theo. Cùng profile không có hai browser.

File: `app/features/threads/growth/worker.py`, `tests/test_threads_growth.py`.

Một thay đổi logic: `scan` không giữ browser suốt danh sách từ khóa. Sau mỗi từ khóa, đóng browser, gọi phần đến hạn của `dm_inbox`, `post_queue` và `followups` nếu đủ interval, rồi mới mở browser cho từ khóa sau. AI `ingest` vẫn chạy khi browser đã đóng. Nếu một trong ba tác vụ đang mở browser thì không mở browser quét.

Acceptance:

- Test giả lập 6 từ khóa. Sau từ khóa 2, DM đến hạn được gọi trước từ khóa 3.
- Bộ đếm browser không vượt 1.
- Account disabled và quiet hours không mở browser quét.
- Hết quota reply thì `post_queue` không gửi, vòng quét vẫn qua từ khóa sau.
- Test hiện có của growth vẫn pass. Không cần mạng.

Kiểm chứng:

```
venv/bin/python -m pytest tests/test_threads_growth.py -q -p no:cacheprovider --tb=short
```

Proof để trong mục Verification Proof của pha 1: số test pass và tên test mới. Runtime: sau khi chủ bot cho tải lại process, một đoạn `logs/app.log` có mở profile xen giữa hai dòng `growth.search` của cùng một vòng. Chưa tải lại thì ghi rõ software-only, không ghi runtime pass.

Rollback: revert đúng hai file của pha. Worker cũ quay lại giữ browser suốt vòng quét. Không đụng DB.

Dừng và báo Anti nếu phải sửa file thứ ba, nếu phải đổi `browser.py`, hoặc nếu test cũ đòi đổi hành vi ngoài pha này.

### Execution Notes

- 2026-11-28 14:19:57 VN — Codex chỉ thực thi pha 1 trong lượt giao này. Đã đọc đầy đủ PLAN-200/TASK-085, audit, RULES/WORKFLOW và ADR-066/067 trước khi sửa.
- Giữ bản WIP đầu vào của hai file; backup byte/readback và git diff nền tại `reports/threads-growth-quality-20261128/phase1-20261128T071316Z/before/` và `git-source-wip-before.diff`. Không revert, commit hoặc push.
- `scan` mở/đóng context browser riêng cho từng từ khóa. Hook `after_keyword` chỉ chạy sau khi context đã đóng; `_between_keywords` gọi DM, hàng chờ và follow-up của đúng account/profile/role.
- Dùng nguyên DM_EVERY/FOLLOWUP_EVERY và quota gate của `post_queue`; không thêm timer, bộ đếm hoặc process. AI ingest vẫn một batch sau scan, khi browser đã đóng.
- Giữ đường dừng browser chết, hai lỗi tìm liên tiếp và checkpoint. Không refresh cấu hình giữa tick hoặc thay đổi semantics force-scan.
- Rà soát độc lập không có blocker; `reports/threads-growth-quality-20261128/phase1-20261128T071316Z/REVIEW.md`. Đối chiếu AST xác nhận 30 hàm worker ngoài scan/_tick và 130 hàm test/helper cũ giữ nguyên.
- Tại checkpoint 14:19:57 VN chưa reload/restart. Cập nhật runtime: chủ bot đã cho tải lại lúc 14:23 VN; đã đối chiếu log mở profile giữa các từ khóa và vòng kết thúc 14:26:06 VN. Chưa trực tiếp quan sát tác vụ đến hạn chạy giữa từ khóa; thời gian khách thực sự chờ và overhead chưa được đo.
- Pha 2–5 chưa thực hiện. Không đổi trạng thái gửi, DB/schema, quota, vai tài khoản, giờ nghỉ, link, câu chữ, Morning shift hoặc gateway.

**Execution Done. Cần Claude Code verify + handoff.** Phần mềm pha 1 và dấu hiệu runtime mở profile xen kẽ đã có proof; tác vụ đến hạn xen kẽ chưa trực tiếp quan sát. Anti Sign-off vẫn chờ, không mark toàn PLAN/TASK Done.

### Verification Proof

Bằng chứng: `reports/threads-growth-quality-20261128/phase1-20261128T071316Z/`.

Nền trước sửa (lệnh pytest của PLAN):

```text
105 passed in 12.62s
BASELINE_EXIT=0
```

Lệnh acceptance đã chạy sau sửa:

```text
venv/bin/python -m pytest tests/test_threads_growth.py -q -p no:cacheprovider --tb=short
118 passed in 12.49s
REQUIRED_PYTEST_EXIT=0
```

Kiểm tra cùng bộ test có chặn kết nối socket:

```text
PYTHONPATH=. venv/bin/python reports/threads-growth-quality-20261128/phase1-20261128T071316Z/verify-no-network.py
118 passed in 6.40s
SOCKET_CONNECT_ATTEMPTS=0
VERIFY_EXIT=0
AST_PARSE=PASS FILES=2
GIT_DIFF_CHECK_EXIT=0
```

13 trường hợp mới qua 7 test functions, gồm các bộ tham số:

- `test_worker_scan_services_due_dm_after_keyword_two`: 6 từ khóa; DM sau từ khóa 2 trước từ khóa 3; interval giữ đúng; peak browser = 1; ingest khi active = 0.
- `test_worker_scan_services_due_followup_between_keywords`: follow-up đến hạn sau từ khóa 4, trước từ khóa 5.
- `test_worker_scan_services_queue_and_keeps_searching` (2): có quota thì đăng approved mới trước từ khóa tiếp; hết quota giờ giữ approved và vẫn quét đủ 6.
- `test_worker_scan_gaps_respect_tick_gates` (4): disabled, role disabled, quiet hours, profile unavailable đều không mở browser.
- `test_worker_scan_gap_checkpoint_stops_and_disables_account`: đóng browser, dừng sau từ khóa 2, tắt đúng account; không tắt toàn growth.
- `test_worker_scan_gaps_preserve_search_error_policy` (3): một lỗi tiếp tục, hai lỗi liền dừng, lỗi cách nhau được reset.
- `test_worker_scan_gap_followup_ai_error_closes_browser_and_continues`: AI lỗi không ghi answered, không đánh dấu đã kiểm, không rò browser và vẫn quét tiếp.

Runtime reload 2026-11-28 14:23 VN, chủ bot yêu cầu restart. `pm2 restart Threads_Growth --update-env` xong, process online PID 2528734, restart count 3. PID cũ 2469579 đã thay. Không đổi quota, vai tài khoản, giờ nghỉ.

`logs/app.log` cùng một vòng sau `Threads_Growth worker started` lúc 07:23:25Z. Mỗi từ khóa có một lần mở profile mới xen giữa hai dòng `growth.search`. Bản trước 13:30 VN mở profile một lần rồi tìm sáu từ khóa liên tiếp.

```text
07:24:06Z growth.search 'đồ tết mua ở đâu' → 16 bài
07:24:15Z Opening persistent context profile instagram_5
07:24:29Z growth.search 'mua ở đâu rẻ' → 18 bài
07:24:35Z Opening persistent context profile instagram_5
07:24:49Z growth.search 'xin mã freeship' → 17 bài
```

Handle vẫn `@us28qt`. Chưa thấy dòng lỗi checkpoint. Vòng này chưa kết thúc lúc ghi proof, nên chưa có `vòng xong`. Pha 2 chưa bắt đầu.

Output đầy đủ: `baseline-pytest.txt`, `pytest-required-command.txt`, `pytest-no-network.txt`, `git-diff-check.txt`, `verification.json`; diff riêng pha 1: `phase1-source.diff`.

### Runtime readback — 2026-11-28 14:28:05 VN

Đã đối chiếu trực tiếp `logs/app.log`, không chỉ dựa trên thông báo restart. Bằng chứng đánh số dòng log: `reports/threads-growth-quality-20261128/phase1-20261128T071316Z/runtime-20261128T0723Z.log`; bản đọc process và counters: `runtime-20261128T0723Z.json` trong cùng thư mục.

- Process PID 2528734 có mặt và command line khớp script growth khi đọc; source trên đĩa khớp hash bản đã test/review. Không restart hoặc gửi bài bằng tay trong lượt kiểm tra này.
- Vòng bắt đầu 2026-11-28 07:23:25Z (**14:23:25 VN**). Có lần mở profile `instagram_5` giữa mỗi cặp trong 6 từ khóa; handle được đọc là `@us28qt`.
- Log mới hơn lát cắt 14:25 đã có `vòng xong` lúc **07:26:06Z / 14:26:06 VN**, dòng 2610: `scanned=60`, `ingested=0`, `posted=0`, `failed=0`, `errors=[]`, `dm_checks=1`, `followup_checks=0`.
- Không có checkpoint trong đoạn log của vòng được đối chiếu. Không suy ra trạng thái tương lai hoặc thời gian khách chờ.

**Runtime: đã xác nhận reload, mở lại profile giữa các từ khóa và hoàn tất vòng.** Đây là dấu hiệu runtime cụ thể mà pha 1 yêu cầu. **Chưa trực tiếp quan sát DM/hàng chờ/follow-up đến hạn chạy giữa hai từ khóa**, chưa đo số browser đồng thời ở runtime hoặc độ trễ cùng một tin nhắn. `followup_checks=0` không tự chứng minh chưa đến hạn; cũng có thể không có target để mở. Không chờ hoặc tạo tương tác giả để lấy proof. Pha 2–5 vẫn chưa bắt đầu; Anti/Claude review chưa thay thế bằng kết luận của lượt đọc log này.

## Pha 2 — Không gửi lại khi chưa có bằng chứng

Mục tiêu: sau lúc chuẩn bị bấm gửi, restart không chọn lại bài đó như một bài `approved` mới.

File: `app/features/threads/growth/storage.py`, `app/features/threads/growth/worker.py`, `tests/test_threads_growth.py`.

Một thay đổi logic:

- Ngay trong `before_submit` của `browser.reply`, đặt status `submitting`. Lỗi trước hook này giữ `approved`.
- `approved_queue` không trả `submitting`.
- `posted` chỉ khi có permalink hoặc bài của đúng account đã thấy trên payload.
- Lỗi sau hook để `submitting`, không `mark_failed` và không gửi lại trong cùng lần gọi.
- Đầu `post_queue`, với hàng `submitting` của account đó: mở browser một lần, tìm bằng chứng bằng hàm đọc đã có. Thấy thì `posted`. Không thấy thì chuyển `unconfirmed`, ghi `error_message`, không gửi lại.
- Không hứa exactly-once. Bài đã lên Threads nhưng không tìm thấy sẽ nằm `unconfirmed` cho người xem, không tự bấm lần hai.

Acceptance:

- Crash giả sau `before_submit` rồi gọi lại `post_queue`: không có lần `reply` thứ hai khi bằng chứng trống. Status cuối là `unconfirmed`.
- Có permalink giả: status `posted`, một lần gửi.
- Lỗi trước `before_submit`: còn `approved`.
- Restart không đụng hàng `failed` cũ.
- AI lỗi ở ingest không đổi trạng thái gửi.

Kiểm chứng: cùng lệnh pytest pha 1, kèm test tên `submitting` hoặc `unconfirmed`. Đọc DB production chỉ bằng `mode=ro` nếu cần đếm hàng cũ. Không UPDATE DB thật trong test. Test dùng SQLite `:memory:` hoặc file tạm.

Rollback: hai status mới không còn được ghi. Hàng `submitting` hoặc `unconfirmed` đã lỡ tạo thì để nguyên, không DELETE. Worker cũ sẽ bỏ qua vì chúng không phải `approved`.

Dừng nếu cần sửa `browser.py` hoặc `runner.py` ngoài ba file, hoặc nếu đường đọc bằng chứng chưa có sẵn và phải viết crawler mới.

### Execution Notes

Chưa chạy.

### Verification Proof

Chưa có.

## Pha 3 — Giữ câu reply không bịa sản phẩm tài chính

Chỉ bắt đầu sau proof pha 2.

Mục tiêu: reply Cashbot gọi tên thẻ hoặc ngân hàng cụ thể không được đăng. Ca đã lưu: `#2595`, bài hỏi thẻ tín dụng, reply ghi VIB Online Plus 2in1 và VPBank StepUp.

File: `app/features/threads/growth/acquisition.py`, `tests/test_threads_growth.py` hoặc `tests/test_acquisition_agent.py`, và nếu hàng approved sẽ bị giữ mãi thì thêm một nhánh trong `worker.py` để chuyển bài fail-copy này sang `rejected` với lý do cố định. Nếu nhánh đó làm pha này vượt 3 file, dừng và báo Anti trước khi sửa file thứ ba. Không chia thành hai commit để né giới hạn.

Acceptance:

- Reply Cashbot có tên ngân hàng hoặc cụm «thẻ tín dụng» kèm tên thương mại thì `qualify_reply` không eligible.
- Reply chỉ có link `t.me/zt_shopee_bot?start=threads_cb_` vẫn eligible khi bài gốc là nhu cầu mua Shopee.
- Bài xin link vẫn được phép có đúng link mã nguồn.
- Không đụng AI Store.

Rollback: bỏ rule trong `qualify_reply`. Hàng đã `rejected` bởi lý do này không tự duyệt lại.

Dừng nếu muốn đọc kho deal để lập allowlist mà đường đọc chưa tồn tại.

### Execution Notes

Chưa chạy.

### Verification Proof

Chưa có.

## Pha 4 — Đếm theo từ khóa, chưa gắn đơn

Chỉ bắt đầu sau proof pha 1. Có thể song song với pha 3 nếu Anti nói rõ. Mặc định làm tuần tự.

Mục tiêu: một vòng log được số bài tìm thấy, số bài qua lọc, số ingested, số posted theo từng từ khóa. Hàng lưu DB ghi từ khóa đã dùng.

File tối đa: `storage.py`, `runner.py`, `worker.py`, `tests/test_threads_growth.py`. Đây là một thay đổi đo lường, đã liệt kê đủ bốn file. File thứ năm thì dừng.

Cách làm:

- Thêm cột `keyword` qua `_EXTRA_COLUMNS`.
- `save_post` nhận keyword từ `ScannedPost.keyword`.
- Cuối vòng, log thêm bộ đếm theo từ khóa. Chuyển dòng `vòng xong` xuống sau `conversions.report()` để `customers` không còn `None` chỉ vì thứ tự log.
- Không thêm mã `?start=` mới. Không đếm một người hai lần. Đơn và click theo từ khóa ghi là chưa biết.
- Script đọc tổng hợp, nếu viết, chỉ SELECT. Đặt trong `reports/threads-growth-quality-20261128/`. Không sửa trang web.

Acceptance:

- Bài ingest mới có keyword đúng từ khóa tìm.
- Bài cũ để keyword rỗng, không backfill bịa.
- Hai bài cùng thread không thành hai khách.
- Test không mở SQLite production.

Quan sát 14 ngày sau khi pha này lên runtime mới là tín hiệu đầu, không phải kết luận thống kê. Giữ hay bỏ từ khóa là việc của người đọc báo cáo sau đó.

Rollback: worker không ghi cột. Cột để nguyên. Không DROP.

### Execution Notes

Chưa chạy.

### Verification Proof

Chưa có.

## Pha 5 — Thử nghiệm link, chưa giao

Không execute trong PLAN này cho đến khi pha 4 có ít nhất một báo cáo đọc được và chủ bot chọn một yếu tố.

Nếu được mở sau này, chỉ một yếu tố: với bài không xin link, hoặc luôn kèm link như hiện tại, hoặc hỏi một chi tiết rồi mới giới thiệu. Bài xin link giữ link. Không đổi đồng thời A/B `threads_cb_save` / `threads_cb_tier`. Tắt bằng một cờ settings, mặc định giữ hành vi `random.random() >= 0.15`.

## Anti Sign-off Gate

Chưa review execute. Không điền pass.

| # | Criterion | Proof | Pass |
|---|---|---|---|
| 1 | Inbox hoặc follow-up đến hạn chạy giữa các từ khóa, một browser | Chưa | |
| 2 | Không gửi lại khi chưa có bằng chứng | Chưa | |
| 3 | Không tăng quota, không bật anlinh, không thêm worker | Chưa | |

Verdict: chưa duyệt.

## Việc Codex làm ngay

Bắt đầu Pha 1. Đọc audit và pha 1. Không làm pha 2 cho đến khi Verification Proof pha 1 được điền bằng output thật.

## Bổ sung do chủ bot giao trực tiếp — log dễ đọc (2026-11-28 14:54:26 VN)

Chủ bot đã đồng ý mẫu log tiếng Việt và yêu cầu Codex sửa trực tiếp. Đây là thay đổi hiển thị log riêng, không mở pha 2–5 và không đổi các acceptance/Anti gate hiện có.

- Executor: Codex. Source/test scope: `app/features/threads/growth/worker.py`, `tests/test_threads_growth.py`.
- INFO: tiến độ tìm từ khóa, kiểm tra hộp tin/người hỏi lại, tổng kết dễ đọc. DEBUG: khối report đầy đủ và các dòng mở browser kỹ thuật. Bộ lọc chỉ gắn trong process Growth, không sửa adapter/session dùng chung.
- Giữ nguyên flow, điều kiện/timer, quota, status, SQL, `CycleReport.as_dict`, `acted`, vị trí conversions/report và payload Telegram. Không suy ra “không có bài phù hợp” từ ingested0 hoặc “không có người hỏi” từ followup_checks0. Đếm DM đã gửi theo sent=True.
- Kiểm chứng: pytest growth không mạng; log capture INFO/DEBUG; bảo toàn đường xử lý bằng AST; bảo toàn hash file dùng chung. Preview phải sinh từ code thật bằng dữ liệu giả, không ghi vào log production.
- Không restart/stop worker, không commit/push. Runtime hiển thị mới chờ reload theo quy trình hiện có.
- Proof và backup: `reports/threads-growth-quality-20261128/readable-logs-20261128T075426Z/`.

### Execution Notes — log dễ đọc

- 2026-11-28 15:02:33 VN: hoàn tất thay đổi hiển thị trong đúng `worker.py` và `tests/test_threads_growth.py`; giữ nguyên WIP và pha 1.
- INFO có tiếng Việt cho bắt đầu, tiến độ từ khóa, đánh giá nội dung, đọc hộp thư, người hỏi lại và tổng kết. DEBUG giữ report đầy đủ và chi tiết mở browser/từng bài; bộ lọc chỉ đăng ký khi main của Growth chạy.
- Không hạ WARNING/ERROR/CRITICAL. Không sửa adapter/session/runner/browser hoặc log filter dùng chung; hash 6 file được bảo vệ giữ nguyên.
- Tổng kết dùng “lượt bài”, “nhận bài để xử lý trả lời”; không suy ngược thành không có bài phù hợp hoặc không có người hỏi. DM đã gửi đếm theo sent=True; DM failed hiện lỗi gửi/cần chủ shop xử lý dù report.failed/errors bằng0.
- Rà soát độc lập phát hiện ca chỉ lỗi DM bị thông báo sạch lỗi; đã sửa formatter và thêm test cô lập, review lại không còn blocker. Không thay bộ đếm nghiệp vụ để chữa log.
- Đối chiếu AST của33hàm cũ sau khi bỏ lời gọi logging và biến handle chỉ phục vụ log: không đổi logic.138hàm test/helper trước thay đổi giữ nguyên. `as_dict`, `acted`, thứ tự conversions/report, interval/quota/status/SQL/Telegram payload không đổi.
- Không reload/restart/stop process, không tạo tương tác thực, không commit/push. Bản log mới **software-verified; chưa có runtime proof sau reload**. Pha2–5 chưa bắt đầu; Anti Sign-off chưa tự điền.

### Verification Proof — log dễ đọc

Command thực tế:

```text
PYTHONPATH=. venv/bin/python reports/threads-growth-quality-20261128/readable-logs-20261128T075426Z/verify-no-network.py
PYTEST_ARGS=tests/test_threads_growth.py -q -p no:cacheprovider --tb=short
132 passed in 8.62s
SOCKET_CONNECT_ATTEMPTS=0
VERIFY_EXIT=0
BUSINESS_AST_UNCHANGED=PASS FUNCTIONS=33
EXISTING_TEST_FUNCTIONS_UNCHANGED=PASS FUNCTIONS=138
SHARED_SOURCE_HASHES_UNCHANGED=PASS FILES=6
AST_PARSE_AND_DIFF_CHECK=PASS
HANDLER_ROUTING=PASS
```

14case mới so với118case pha1, qua8test functions (có parametrization):

- `test_cycle_log_text_uses_neutral_counts_and_preserves_payload`
- `test_cycle_log_text_counts_only_sent_dms_and_shows_attention`
- `test_cycle_log_text_failed_dm_needs_attention_without_other_errors`
- `test_worker_failed_dm_log_counts_owner_attention`
- `test_worker_readable_info_and_raw_report_debug`
- `test_growth_detail_filter_keeps_details_at_debug` (5case)
- `test_growth_detail_filter_preserves_errors` (3case)
- `test_growth_detail_filter_preserves_other_info_and_setup_is_idempotent`

Proof: `reports/threads-growth-quality-20261128/readable-logs-20261128T075426Z/pytest-no-network-final.txt`, `handler-routing-proof.txt`, `verification.json`, `logging-only.diff`, `REVIEW.md`. `PREVIEW.txt` sinh từ template/method thật với dữ liệu giả, **không phải log runtime** và không ghi vào app.log production.

**Execution Done. Cần Claude Code verify + handoff.** Phạm vi riêng: thay đổi hiển thị log; runtime log mới chờ lần reload được chủ bot giao. Không mở pha2 hoặc mark toàn task Done.

### Owner-authorized readable-log restart — PID 2573560

- Chủ bot trực tiếp yêu cầu restart sau proof software của log. Lệnh đã chạy: `pm2 restart Threads_Growth`, exit0. Không dùng restart all hoặc cập nhật environment.
- PID2528734 → **2573560**, PM2 online, restart count3→4; đọc lại lúc **2026-11-28T15:32:53.015285+07:00**. Metadata PID/status/restart/uptime của các process khác giữ nguyên qua đối chiếu trước/sau.
- Log thật `logs/app.log` **2026-11-28 08:31:53Z / 15:31:53 VN**: “Threads: bot tìm khách đã bắt đầu hoạt động.” và “Threads — @us28qt: đang kiểm tra hộp tin nhắn và tin nhắn chờ.”
- **08:32:18Z / 15:32:18 VN**: “Threads — @us28qt: đã kiểm tra hộp tin; gửi 0 tin nhắn; 0 lượt cần chủ shop xử lý.” Đây là log runtime mới, không phải PREVIEW giả.
- PM2 stdout sau marker mới không có3nhóm chi tiết browser đã hạ DEBUG (Opening persistent context / launch_persistent / cached authenticated handle). Chúng vẫn được giữ ở file DEBUG theo kiểm chứng phần mềm.
- **Runtime log mới đã được áp dụng và xác nhận ở khởi động/đọc hộp tin.** Chưa dùng lát cắt này để khẳng định tổng kết cả vòng hoặc tác vụ đến hạn xen giữa từ khóa. Ghi chú “chưa reload” trước đây là trạng thái tại checkpoint software, được cập nhật bởi lần áp dụng này.
- Proof lệnh/state/log: `reports/threads-growth-quality-20261128/readable-logs-20261128T075426Z/restart-20261128T153049-VN/restart-command.txt`, `before.json`, `after-immediate.json`, `runtime-verification.json`, `app-readable-info.log`, `pm2-readable-info.log`.
- Không sửa source, không chạy tương tác bằng tay, không commit/push; pha2–5 chưa bắt đầu, Anti Sign-off không đổi.

## Bổ sung do chủ bot trực tiếp giao UI/UX — Nhật ký theo bộ phận (2026-11-28 15:56:43 VN)

Chủ bot yêu cầu “em làm ui ux luôn đi em”, cho Codex thực hiện giao diện Nhật ký trong lượt này, thay giới hạn vai UX trước đó ở đúng phạm vi này. Không mở pha2–5 hoặc thay worker.

- Source scope:3file hiện có trong frontend/src/features/logs: api/logsApi.ts, hooks/useLogsController.ts, pages/LogsPage.tsx. Build assets tương ứng và proof/docs được cập nhật. Không sửa template Classic, backend, worker hoặc API contract.
- Thêm màn Hoạt động theo Threads/Video/Bảo trì/AI/Tất cả, nhớ bộ phận/chế độ trong localStorage; giữ sự kiện domain cũ ở mục riêng.
- Dùng GET /app/logs/tail hiện có, proc/kind whitelist, category=all để không giấu ERROR. Đọc độc lập các nguồn; lỗi một nguồn không xóa dữ liệu nguồn khác. Không đọc app.log chung hoặc giả nguồn/account.
- Dễ thấy cảnh báo/lỗi trong các dòng đã tải; tìm trong dữ liệu đã tải, cập nhật/tạm dừng và chi tiết. Không coi mọi stderr là lỗi nghiệp vụ, không suy bot stopped từ file rỗng/thiếu, không gán giờ tải trang cho sự kiện thiếu timestamp.
- Verify: TypeScript/build, kiểm thử parser/transport với fixture, desktop/mobile browser QA và source-separation/persistence/error/empty states. Visual QA dùng fixture rõ ràng; xác minh build đang được phục vụ riêng.
- Không restart process/đổi quota/DB/schema/schedule; không commit/push. Build giữ assets cũ (--emptyOutDir false) và có backup byte-readback để tránh làm hỏng tab đang mở.
- Proof/backup: `reports/threads-growth-quality-20261128/logs-ui-20261128T085643Z/`.

### UI Execution Notes

- 2026-11-28 16:28:59 VN: tiếp tục từ chat “Đáp lại lời chào” bị giới hạn lượt; đọc current-status, đầy đủ PLAN-200/TASK-085, RULES/WORKFLOW và quyết định liên quan trước khi xác nhận kết quả. Yêu cầu trực tiếp “em làm ui ux luôn đi em” là ngoại lệ UI đã ghi ở mục này.
- Hoàn tất đúng3frontend files đã giao. Hoạt động tách Threads kéo khách / Video / Bảo trì / Cổng AI / Tất cả; nhớ bộ phận/chế độ/cập nhật. Có tìm trong dữ liệu tải, Cần chú ý, chi tiết nguồn, tạm dừng và làm mới. Domain events và Classic giữ riêng.
- Chỉ GET endpoint tail hiện có, category=all; mỗi nhóm có query key riêng và signal hủy. Không lẫn dữ liệu nhóm cũ khi nhóm mới đang tải. Nguồn hỏng được báo riêng, dữ liệu nguồn đọc được vẫn hiện; ERROR/WARNING không bị lọc thành chi tiết kỹ thuật.
- Không tạo timestamp, không coi stderr không nhãn là lỗi nghiệp vụ, log trống/thiếu không bị coi là process đã dừng. Thứ tự liên nguồn thiếu timestamp vẫn được mô tả là chưa xác định.
- Review độc lập không có blocker; đối chiếu backup/baseline và scope git chỉ có3source files cộng build assets tương ứng. Đã xem ảnh desktop/mobile và các trạng thái lỗi/rỗng. Review độc lập chạy lại20API cases đạt; không dùng DB/runtime browser.
- Build trước đó đã phục vụ; phiên khôi phục đọc lại index/JS/CSS qua localhost8000: HTTP200, bytes/hash khớp file build và index đã browser-QA. Assets tên hash cũ còn nguyên. Không cần restart web/worker.
-8hash worker/test/shared modules khớp bản trước UI. Không sửa backend, config, quota, DB, account, schedule hoặc business logic; không tạo tương tác khách, không commit/push.

### UI Verification Proof

Lệnh và output thực tế phiên khôi phục:

```text
node reports/threads-growth-quality-20261128/logs-ui-20261128T085643Z/verify-api.cjs
API_TESTS_PASSED=20; UNMOCKED_FETCH_ATTEMPTS=0
exit=0

cd frontend
node node_modules/typescript/bin/tsc --noEmit
(no diagnostic output)
exit=0

venv/bin/python reports/threads-growth-quality-20261128/logs-ui-20261128T085643Z/qa-fixture.py
desktop_overview_attention_technical_search=PASS
group_memory_pending_isolation=PASS
pause_manual_refresh_memory=PASS
partial_source_failure=PASS
empty_sources=PASS
missing_sources=PASS
all_source_failure=PASS
domain_events_preserved=PASS
mobile_layout_and_group_switch=PASS
VISUAL_QA=9/9; SOURCE_UNCHANGED=True
exit=0

git diff --check -- frontend/src/features/logs/api/logsApi.ts frontend/src/features/logs/hooks/useLogsController.ts frontend/src/features/logs/pages/LogsPage.tsx
(no diagnostic output)
exit=0

LIVE_STATIC_ASSETS_MATCH_BUILD=PASS FILES=3
READONLY_LOG_SOURCES=PASS COUNT=18
MISSING_LOG_FILES=0
OLD_HASHED_ASSETS_PRESERVED=PASS
WORKER_AND_SHARED_HASHES_UNCHANGED=PASS FILES=8
PRODUCTION_PROCESS_OPERATIONS=0; DATABASE_OPERATIONS=0; CUSTOMER_ACTIONS=0
```

- `build.txt` từ phiên trước: build exit0, built in8.10s. Chưa cần build lại vì source không đổi và bytes được phục vụ đã đối chiếu với artifact đã QA. Cảnh báo chunk >500kB không làm build fail.
- Browser fixture9ca tại desktop1440/mobile390; không tràn ngang, không request lạ, không page errors. Console503 ở2ca lỗi nguồn là fixture cố ý. Các ảnh `desktop-overview.png`, `desktop-attention.png`, `mobile-overview.png`, `mobile-video.png`, `partial-source-error.png`, `all-sources-failed.png`, `empty.png` là dữ liệu mẫu, không phải log runtime.
- Proof: `reports/threads-growth-quality-20261128/logs-ui-20261128T085643Z/resume-terminal-proof.txt`, `qa-results.json`, `api-tests.txt`, `resume-served-verification.json`, `resume-source-hashes.json`, `resume-verification.json`, `ui-source-final.diff`, `REVIEW.md`, `REPORT.md`.
- Giới hạn: browser QA không dùng phiên đăng nhập thật; static HTTP và đọc PM2 service thật được kiểm riêng. Chưa nghiệm thu trên điện thoại thật. Bộ đếm chỉ cho các dòng đã tải (tối đa200dòng/nguồn), không suy ra sức khỏe bot hiện tại từ log lịch sử.

**Execution Done. Cần Claude Code verify + handoff.** Phạm vi riêng: UI Nhật ký theo bộ phận. Toàn PLAN/TASK vẫn In Progress; pha2–5 chưa mở, Anti Sign-off không tự điền; không archive.


## UI refinement do chủ bot yêu cầu — 2026-11-28 16:53:49 VN

Chủ bot nhận xét UI/UX Nhật ký chưa đủ chuyên nghiệp và yêu cầu tiếp tục cải thiện theo ủy quyền UI đang có. Executor: Codex. Bắt đầu từ bước rà soát bố cục và mật độ thông tin, không mở pha2–5.

- Scope source: `frontend/src/features/logs/pages/LogsPage.tsx`, `frontend/src/features/logs/hooks/useLogsController.ts`. API/parser/backend/worker giữ nguyên. Build assets, fixtures/proof và docs tương ứng được cập nhật.
- Một khung theo dõi gọn: điều hướng bộ phận bên trái desktop / cuộn ngang mobile; toolbar tìm/lọc/cập nhật, dòng log thẳng hàng, nhãn mức độ, chi tiết gốc mở theo dòng. Giảm khối trùng lặp và khoảng trống để log xuất hiện sớm hơn.
- Giữ chính xác nguồn, query cancellation, lỗi từng nguồn, timestamps và domain events. Bộ đếm chỉ cho log đã tải; không biến log lịch sử thành trạng thái hiện tại của worker.
- Kiểm tra: TypeScript/build,20API cases hiện có, browser fixture desktop1440/tablet768/mobile390+320, bộ lọc/tìm/nhớ nhóm/pause/partial-error/empty/all-failed/domain, vị trí dòng đầu và overflow. Review độc lập, static bytes served match. Không authenticated runtime claim từ fixture.
- Backup/readback: `reports/threads-growth-quality-20261128/logs-polish-20261128T165349-VN/before/`. Rollback theo đúng2file và manifest/index/assets build liên quan từ backup; không reset WIP. Không xóa assets cũ, restart process, DB/config/quota/schedule/customer actions, commit/push.

### Refinement Execution Notes

- 2026-11-28 17:26:48 VN: hoàn tất trong đúng2source files đã giao. Thay layout nhiều thẻ rời bằng một khung log: chọn bộ phận bên trái desktop/cuộn ngang mobile, tìm kiếm và bộ lọc gọn, cập nhật/tạm dừng ở góc khung, dòng thẳng cột và nhãn mức độ nhỏ.
- Bỏ banner lớn dựa trên lỗi lịch sử; cảnh báo/lỗi chỉ đánh dấu trên dòng và số lượng trong dữ liệu tải. Alerts riêng dành cho lỗi tải/nguồn. Bộ đếm không là trạng thái sức khỏe bot.
- Mở dòng bằng chuột/bàn phím để xem toàn văn và nguồn gốc; có sao chép dòng gốc, xác nhận thành công và thông báo nếu clipboard từ chối. Khi nhóm có nhiều process, hiện cột nguồn. Không tự tạo timestamp.
- Giới hạn100dòng render/lượt, nút xem thêm100; giữ toàn bộ tập đã tải để tìm/lọc. Controller chỉ thêm clearSearch; API/parser/transport và domain-events component giữ nguyên theo byte/hash hoặc đối chiếu nguyên văn.
- Review độc lập phát hiện timestamp dài tràn cột; đã thêm min-w-0/overflow-wrap:anywhere, build lại và17/17fixture cases pass. Reviewer xem lại ảnh timestamp cuối, source/diff và xác nhận không còn blocker. Kiểm thêm1024pxVideo/Tất cả và150dòng show-more/search/reset:2/2pass.
- Bản build kiểm riêng trong preview-assets; chỉ sau khi QA đạt mới copy đúng manifest assets và index sang static. Đọc HTTP localhost8000: index/JS/CSS200và byte khớp preview đã QA. Giữ nguyên mọi assets cũ có tên hash; không restart web/worker.
- Không sửa worker/backend/API/parser/config/quota/account/schedule/DB, không customer action/commit/push. Các pha2–5 và Anti Sign-off giữ nguyên.

### Refinement Verification Proof

Lệnh/output thực tế (đường dẫn tương đối từ repo):

```text
cd frontend
node node_modules/typescript/bin/tsc --noEmit
EXIT=0
node node_modules/vite/bin/vite.js build --outDir /home/vu/toolsauto/reports/threads-growth-quality-20261128/logs-polish-20261128T165349-VN/preview-assets --emptyOutDir false
built in 8.43s
EXIT=0

node reports/threads-growth-quality-20261128/logs-ui-20261128T085643Z/verify-api.cjs
API_TESTS_PASSED=20; UNMOCKED_FETCH_ATTEMPTS=0
EXIT=0

venv/bin/python reports/threads-growth-quality-20261128/logs-polish-20261128T165349-VN/qa-polish.py
VISUAL_QA=17/17; SOURCE_UNCHANGED=True
EXIT=0

venv/bin/python reports/threads-growth-quality-20261128/logs-polish-20261128T165349-VN/qa-extra.py
EXTRA_QA=2/2

PROMOTED_REVIEWED_PREVIEW=PASS
SERVED_HTTP200_AND_EXACT_BYTES=PASS FILES=3
OLD_HASHED_ASSETS_PRESERVED=PASS
PROTECTED_API_AND_BACKEND_HASHES=PASS FILES=6
DOMAIN_EVENTS_COMPONENT_UNCHANGED=PASS
DIFF_CHECK_EXIT=0
PRODUCTION_PROCESS_OPERATIONS=0; DATABASE_OPERATIONS=0; CUSTOMER_ACTIONS=0
```

-17ca chính: hoạt động/attention/technical/tìm; pending isolation/nhớ nhóm; pause/manual refresh; partial failure; empty; missing; all failed; domain events; responsive320/390/768/1440; bàn phím/disclosure/clipboard success+failure/source badges; cache giữ khi refresh lỗi; long text320/1440; timestamp containment. Không request lạ hoặc page errors.503console ở ca lỗi nguồn là cố ý trong fixture.
- Dòng đầu ở405.5pxdesktop1440;490.5pxmobile320;471pxmobile390;490.5pxtablet768. Thay cho khoảng630pxdesktop/950pxmobile bản cũ theo review ảnh. Không tràn ngang. Nút xem thêm/search150dòng và1024pxmulti-source được review/test riêng.
- Proof: `reports/threads-growth-quality-20261128/logs-polish-20261128T165349-VN/typescript-final.txt`, `build-final.txt`, `api-tests.txt`, `qa-terminal-final.txt`, `qa-polish-results.json`, `qa-extra-results.json`, `qa-extra-terminal.txt`, `deployment-verification.json`, `source-refinement.diff`, `verification.json`, `REVIEW.md`, `REPORT.md`, screenshots. Kết quả17/17cuối thay các ảnh/kết quả failed trung gian; missing-file attempt của extra QA đã sửa và2/2cuối thay thế.
- Giới hạn: UI browser dùng fixtures local, không phiên đăng nhập thật hoặc điện thoại thật. Static HTTP và hashes là kiểm trực tiếp artifact đang phục vụ, không tuyên bố end-to-end authenticated. Chunk>500kB là cảnh báo build có sẵn, build vẫn exit0.

**Execution Done. Cần Claude Code verify + handoff.** Riêng refinement UI Nhật ký. Toàn PLAN/TASK vẫn In Progress; không mở pha2–5, tự điền Anti Sign-off hoặc archive.


### Owner-requested runtime check — 2026-11-28 17:32:17 VN

- Read-only observation:PM2onlinePID2632916,restarts5,started16:48:25VN;heartbeatfresh/PIDmatch. Tiến từwaiting17:29:42sangworking17:30:49VN. Log/SQLite/statusđối chiếu, không restart hoặc publicaction.
- Hai vòng sau16:48:60searchoccurrences/cycle,34reviewed/34blocked,ingested0/posted0/failed0/errors[]/quota_note rỗng. Không kết luận treo hoặc nguyên nhân riêng từng bài từ counters. Scan20phút,DM10phút;quiet00:30–06:30VN.
- DBmode=ro:2postedngàyVN(13:33:46,15:33:01);rolling24h2/h1=0so với20/3cap;approved0,31pendingcũ06–18/11. Không tái kiểm permalinkpublic. Inboxfinalreadbackhoànthành17:31:17VNgửi0sauattempt17:30:49;không suy0tinmới hoặc28khách chờ từDMcounters.
- HistoricalAI16:16HTTP400chat_completions_disabledcófallback, không gán cho2vòng34blockedtrướcAI. StderrKeyboardInterruptcũmtime16:48:23, không gọi là crashmới. Proof `reports/threads-growth-quality-20261128/runtime-check-20261128T173114-VN/REPORT.md`, `runtime-snapshot.json`, `final-readback.json`.
- Không thay phaseacceptance/AntiGate/config/source/quota/DB; pha2–5chưaexecute. Đây là checkpointquan sát, không markDone.


## Yêu cầu chủ bot — Data Foundation có link/voucher MXH (2026-11-28 19:00:04 VN)

- Chủ bot yêu cầu bổ sung khả năng tạo link Shopee kèm voucher MXH, nêu ví dụ 22%, vào Data Foundation của hướng chia sẻ link. Đây là requirement intake + evidence, **chờ Anti chốt scope**, không tự assign/approve migration hoặc mở pha2–5.
- Nguồn đã có: `cashback_bot/affipad.py`/`service._build_affiliate_url()` cho link Meta FB/IG, `voucher.py`/`voucher_posts` cho tin/điều kiện mã, và `content.load_deals()` cho sản phẩm. Không gọi luồng khách để giả tạo link Threads; không tái dùng sub-ID cá nhân.
- Yêu cầu dữ liệu: tách sản phẩm, link affiliate/Meta, điều kiện voucher và bằng chứng/độ mới; ghi kênh tracking fb/ig riêng kênh phân phối Threads. Con số22%, cap/min-spend/hết lượt/expiry chỉ từ nguồn xác minh phù hợp; unknown giữ unknown. Ký thành công/marker Meta không chứng minh voucher áp dụng hoặc chữ ký hợp lệ. Không suy giá sau mã/cộng dồn cashback.
- API docs chính thức cảnh báo tracking-only không resolve/kiểm chứng affiliate, bỏ qua subIds, vẫn tốn quota và short redirect có thể mất query; cần gate attribution/full-journey verification trước tích hợp. Không tạo link/provider call/claim voucher hoặc gửi thật trong lượt này.
- Chưa tìm thấy điểm triển khai canonical Data Foundation trong inventory; không tạo schema/module mới khi chưa scope. Chi tiết source + yêu cầu + giới hạn: `reports/threads-growth-quality-20261128/datafoundation-voucher-20261128T190004-VN/REPORT.md`.
- Proof: docs đọc lại khớp, byte cũ PLAN/handoff giữ nguyên,10source hashes không đổi trong `verification.json`. Không sửa source, ghi DB, đổi config/process/UI/commit/push; reviewer có kiểm tra SQLite chỉ đọc. Live22% và tích hợp runtime chưa được verify.

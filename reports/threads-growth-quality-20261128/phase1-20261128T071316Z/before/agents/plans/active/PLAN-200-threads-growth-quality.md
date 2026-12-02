# PLAN-200 — Chất lượng hội thoại Threads Growth

Executor: Codex. TASK-085. Date: 2026-11-28 Asia/Saigon. Status: Planned. Chưa execute.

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

Chưa chạy.

### Verification Proof

Chưa có.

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

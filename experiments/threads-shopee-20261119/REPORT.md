# PLAN-180 — Bài thử Threads + link Shopee đã xuất bản

## Kết quả thật
URL: https://www.threads.com/@us28qt/post/Df7lHTTnRXl

Tài khoản @us28qt, một original339ký tự, đúng một lần gọi create_post. Attempt bắt đầu **00:06:10VN20/11/2026**, đọc lại permalink và hoàn tất lúc **00:07:49VN**. Đây là mốc bắt đầu attempt, không khẳng định giây bấmPost chính xác. Liveidentity khớp; đọc payload/DOM sau xuất bản khớp nội dung và đủ2link. own_posts có đúng1dòng slotthreads-shopee-180-p1/statusposted/URL trên. Không gửi reply/DM/broadcast trong lượt thử.

## Nội dung và nguồn hàng
Chọn một món dưới200k, gợi người đọc chọn áo basic hoặc chân váy xếp ly, nhắc xem size/ảnh đánh giá đúng phân loại. Có nhãn“Link tiếp thị liên kết”, giá tham khảo có thể đổi; không nói đã mua/dùng, không hứa chất lượng/tồn kho/hoàn tiền. Nội dung nguyên văn ở CONTENT.md và manifest.json.

| Món | Giá đã kiểm | Nguồn cập nhật | Mã riêng | Link |
|---|---|---|---|---|
| JUSTDUN Z12 dài tay |49.500đ|ProductData/db23:02:02VN19/11|TH180A02|https://s.shopee.vn/9KjkH8yoPR|
| Chân váy NgọcBích9678 |192.580đ|ProductData/api23:56:07VN19/11|TH180A01|https://s.shopee.vn/4fxuiZ8fjm|

Hai món chưa có trong own_posts3ngày gần nhất tại inventory. Chọn2thay vì3vì ứng viên thứ3đã đăng gần đây. Hai boundedProductData calls hợp lệ, đúngshop/item, giá dưới200k, elapsed0,550s/0,390s. Bridge hiện có tạo2link với subidriêng trong3,104s/2,214s; không đổiPRIMARY/native, gọi sync hoặc đổi session. Không dùng AUTOSALE/customerlink. Ảnh sản phẩm và tồn kho không có dữ liệu nên không dựng ảnh sản phẩm hay claim tồn; bài text/link. Không tự click redirect kiểm mua, không tạo link_requests/khách/đơn giả.

## Proof vận hành và kiểm thử
```
PYTHONPATH=. venv/bin/python experiments/threads-shopee-20261119/trial_runtime.py
preflight: blocked=[], combined_public_last_hour=0, combined_public_last_day=7

PYTHONPATH=. venv/bin/python -u experiments/threads-shopee-20261119/trial_runtime.py --publish
status=posted; create_post_called=true; verified_live_handle=us28qt
permalink_content_and_links_verified=true; worker_restored=true

venv/bin/python -m pytest -q tests/test_threads_shopee_trial.py tests/test_threads_shopee_measurement.py
21 passed in 2.40s
Ruff: All checks passed!
py_compile: exit0
git diff --check: exit0
```
Một preflight trước đó gặp worker đang làm việc nên blockedworker_idle, không claim hoặc gọi publish; sau khi workerwaiting mới chạy thật. Script có durableunknownfence, chặn mọi attempt đã có, kiểm lại role/giờ nghỉ ngay trước create_post và dùngverifyreadonly cho kết quả chưa rõ. Test dùng browser/PM2 giả và SQLite tạm; có fence, unknownkhôngrepost, identity, KeyboardInterrupt, quietboundary, quota gộp cả original/reply, SQLmissingdata/readonly.

Trong phiên xuất bản chỉ stop/start Threads_Growth để không tranh profile. PID3184112→3563054, online/unstable0 sau khôi phục; restartcounter27giữ nguyên. PM2 app khác giữ đúng PID/trạng thái/counter so ngay trước phiên. store-bot3966961/cashback-bot1456507/cashback-zalo1456511 active, PID/starttime không đổi. Hash.env và roles trước/sau khớp. Profile kiểm cuốiunlocked; lúc worker vừa phục hồi có thể bị worker giữ bình thường. Không commit/push, sửa core hay WIPPLAN-177.

Review độc lập trên artifact:12kiểm chéo PASS, không blocker. Reviewer không mở browser xác minh riêng; prooflive là lần đọc lại permalink trong phiên xuất bản. Reviewer phát hiện câu“outfit dưới200k”mơ hồ đã sửa thành“chọn một món”trước đăng, và quietgate cuối đã sửa/test trước action.

## Đo kết quả và theo dõi
Đo bằng `PYTHONPATH=. venv/bin/python experiments/threads-shopee-20261119/measure_trial.py`, chỉ đọcSQLite, không gọi sync. Hai mãcampaign chưa từng dùng, không trùng link khách; conversionkhôngkhớpkhách vẫn được hệ thống lưu, không tạo cashback cá nhân.

00:14:16VN20/11 là baseline trước bài:0bản ghi click/đơn đã import cho hai mã, nhưng import window kết thúc trước lúc đăng nên không kết luận kết quả sau đăng. Giữ baseline để đối chiếu; không đồng bộ thủ công.

Post-attempt snapshot trong `measurement.json`, observed `2026-11-20T04:04:50.603147Z`: lần import thành công `2026-11-20T01:46:10Z`–`01:46:13Z`, window `2026-10-21T01:46:11Z`–`2026-11-20T01:46:11Z`; `successful_import_completed_after_attempt=true` và `successful_import_window_covers_attempt=true`. Với cả `TH180A02` và `TH180A01`, snapshot có0 imported click records,0 conversion rows,0 reported orders và0 recorded net commission. Điều này chỉ nói snapshot không có record được import cho hai mã; không chứng minh không có lượt bấm thực. Impressions, cash received và khách Cashbot quy nguồn vẫn `null`/unavailable. Không gọi sync thủ công hoặc tuyên bố uplift.

Clicks là bản ghi, không phải người; linkpreview/tựclick có thể ảnh hưởng. Tách conversionrows/distinctorders và trạng thái validation/settlement; commissionquoted/recorded/pending không là tiền đã nhận/lợi nhuận. Impressions, cashreceived và Cashbotcustomeruse quy cho bài hiệnunavailable. Không cộng campaign này vào PLAN1795hội thoại/2kháchdùng nếu thiếu bằng chứng độc lập.

Heartbeat từng được cập nhật read-only để theo dõi mã campaign. PLAN-185 sau đó dừng lịch tăng trưởng; không khôi phục lịch. Lần đo mới nhất có trong repo là snapshot `2026-11-20T04:04:50Z`; hiện không có bằng chứng nhập dữ liệu mới hơn. Không gọi sync, không thêm automation/sender, không sửa queue hoặc restart.

**Execution Done. Cần Claude Code verify + handoff.** Lượt thử kỹ thuật đã có bài thật; hiệu quả khách/đơn/hoa hồng còn chờ dữ liệu và Anti/Claude reviewpending, không Done/archive mục tiêu tăng trưởng.


### Follow-up measurement recorded 2026-11-25
- Ran `PYTHONPATH=. venv/bin/python experiments/threads-shopee-20261119/measure_trial.py` at 2026-11-25T02:16:49.083982Z. It used source DB mode `ro`, `sync_requested=false`, and read the latest successful natural import completed 2026-11-25T02:07:18Z. Its import window (`2026-10-26T02:07:15Z`–`2026-11-25T02:07:15Z`) covers the publication attempt.
- Both sub IDs show zero imported click, conversion, order, and net-commission records in this snapshot. This describes imported records only; it does not prove zero real clicks. Impressions, cash received, and Cashbot attribution remain unavailable. No manual sync or production change was made.
- Re-run at 2026-11-25T03:11:53.006438Z: last successful natural import still completed 2026-11-25T02:07:18Z; its window covers the publication attempt. Both IDs still have zero imported click, conversion, order, and net-commission records. Source was SQLite mode=ro, sync_requested=false; impressions, received cash, and customer attribution remain unavailable.

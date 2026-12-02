# Audit Threads Growth — 2026-11-28 13:51 VN

Chỉ đọc code, cấu hình và log. Không sửa worker, không đổi quota, không bật `@anlinh`.

## Trạng thái trước khi đề xuất

- PM2 `Threads_Growth` online từ 06:29:55Z (13:29 VN), PID 2469579 lúc bật. `growth.enabled=true`. Morning shift không còn process.
- Nhánh git: `cursor/store-fatcat-actual-cost`. Working tree đang bẩn, gồm cả `app/features/threads/growth/{worker,runner,acquisition,browser,config,content,evaluator}.py` và nhiều file ngoài growth. PLAN-200 không được revert phần WIP đó.
- PLAN liên quan còn active, không thay thế: PLAN-158/159 (reply, bài riêng, follow-up, đo kênh), PLAN-163 (AI đọc bài), PLAN-167 (hai tài khoản), PLAN-171 (DM), PLAN-179 (chiến lược), PLAN-185 (đã từng dừng worker; chủ bot bật lại 13:30 VN). ADR-066 giữ một worker Playwright. ADR-067: Claude vận hành câu chữ hai bot; PLAN này không sửa ví, giá, hay nhắn khách ngoài Threads.
- Số PLAN kế tiếp là 200. Số TASK kế tiếp là 085. Không reuse số archive.

## Đã xác nhận

### Runtime hôm nay

`logs/app.log`:

- 06:29:55Z worker started. 06:30:03Z profile `instagram_5` xác thực `@us28qt`.
- Vòng 1: sáu từ khóa 06:30:38Z–06:31:58Z (80 giây). Ingest `#2595` lúc 06:33:03Z. Reply lúc 06:33:46Z. Vòng xong 06:34:50Z. Cả tick khoảng 5 phút.
- Giữa hai vòng có mở profile lúc 06:40:37Z và 06:50:54Z. Worker không ngủ suốt 20 phút.
- Vòng 2: sáu từ khóa 06:51:41Z–06:52:55Z. Vòng xong 06:53:33Z, `followup_checks=0`, `dm_checks=1`.
- Không có mốc giờ tin nhắn hay câu hỏi lại của người dùng. Độ trễ dưới đây là lúc hệ thống mở profile, không phải lúc khách gửi.

Khe vòng 1 không mở profile từ 06:30:03Z đến 06:40:37Z, khoảng 10 phút 34 giây. Trong khe đó inbox và follow-up không được đọc.

### Cấu hình đang chạy

Đọc bằng `load_worker_config()` và `load_account_roles()` lúc lập plan:

| Mục | Giá trị đọc được | Ghi chú so với mô tả đầu vào |
|---|---|---|
| `growth.enabled` | true | Khớp |
| `scan_interval_min` | 20 | Mô tả nói mặc định 60. Mặc định code là 60, runtime là 20 |
| `quiet_hours` | `00:30-06:30` | Khớp, `Asia/Ho_Chi_Minh` qua `content.ICT` |
| `max_searches_per_scan` | 10 | Trần hiệu lực là 6 vì `search_strategy.MAX_SEARCHES` |
| `min_reach` | 0 | Không loại bài mới vì reach |
| `auto_post_min_relevance` | 50 | Mặc định code 40 |
| Quota @us28qt | 20/ngày, 3/giờ, DM bật, bài riêng bật | Khớp file vai |
| @anlinh | enabled false | Khớp |
| `own_post_times` | `11:45, 17:30, 20:15` | Không chỉ hai khung mặc định |
| Follow-up | bật, tối đa 15/ngày, nhìn lại 48 giờ | Quota riêng |

Hai vòng đều tìm đúng 6 từ khóa. Trần 6 được xác nhận cả bằng code và log.

### Thứ tự một tick

`worker.py` `GrowthWorker._tick` 745–784:

1. Tài khoản `role.enabled` và `status.ready` và profile không khóa.
2. `dm_inbox` nếu vai có DM.
3. `post_queue`.
4. Nếu đến hạn quét: `scan` rồi `ingest`.
5. `rewrite_fallbacks`.
6. `post_queue` lần hai.
7. `post_own` nếu vai có bài riêng và phục vụ Cashbot.
8. `followups`.
9. `dm_inbox` lần hai. `DM_EVERY` 10 phút chặn lần lặp trong cùng tick.

`run_forever` ngủ `TICK_SEC + random(0, 15)` với `TICK_SEC = 60` chỉ sau khi cả tick xong (`worker.py` 70, 799–808). Nhịp 60 giây không chen vào giữa quét hay AI.

`scan` giữ một browser cho hết danh sách từ khóa (`worker.py` 298–323). `ingest` chạy AI sau khi browser quét đã đóng (`worker.py` 344–377). Trong lúc AI, profile rảnh nhưng vòng vẫn không đọc inbox.

### Khóa profile

`session.profile_locked` 61–70 đọc `SingletonLock` của Chromium. `_profile_path` kiểm tra một lần lúc đầu tick (`worker.py` 245–254). Trong một process, browser mở bằng `with`, tuần tự. Không có khóa ứng dụng nào khác. Hai process cùng profile vẫn có thể cùng vượt qua kiểm tra trước khi Chrome tạo lock. Hiện chỉ một process PM2.

### Hàng chờ và trạng thái

`storage.STATUSES` 28: `pending`, `approved`, `rejected`, `posted`, `failed`. Không có trạng thái đang gửi.

`approved_queue` 260–274 sắp theo `relevance_score/10`, rồi `reach`, rồi `id`. Không sắp theo nhu cầu mua. Nhu cầu mua chỉ ảnh hưởng thứ tự gọi AI trong `_race_queue` (`worker.py` 326–342): người hỏi mua trước, comment dạo tối đa 4 bài và chỉ khi lane là `engagement`.

Cashbot không vào lane `engagement`. `qualify_opportunity` trả `no_shopping_need` khi không có nhu cầu mua (`acquisition.py` 277–283). Lane `help_first` và `engagement` nằm ở nhánh AI Store.

DB `data/threads_growth.sqlite` lúc audit, chỉ đọc: rejected 2033, posted 509, pending 31, failed 19, approved 0. Posted 24 giờ: 1, account `us28qt`. Posted không có `reply_url`: 3 bài, đều ngày 06/11. Không có cột `keyword`.

### Quota

`posting_quota` (`runner.py` 212–244) đếm `growth_posts.status='posted'` trong 1 giờ và 24 giờ theo `posted_at` UTC (`storage.py` 489–496). Có thêm giãn cách `min_delay_sec`. Hạn mức tài khoản 20/3 ghi đè hạn mức chung 25/5 khi worker truyền `max_per_day/hour`.

Follow-up đếm bảng `followups` status `answered`, trần `followup_max_per_day` (`worker.py` 589). Không gọi `posting_quota`.

DM trần riêng trong `dm_agent.py` 344–346: 15/ngày, 4/giờ, 6/cuộc/ngày.

Ba đường không dùng chung một bộ đếm. Follow-up và DM vẫn gửi được khi reply tìm khách đã hết suất giờ. Ngược lại, reply tìm khách không ăn suất follow-up.

Giờ và ngày là cửa sổ trượt 1 giờ / 24 giờ theo UTC, không phải reset lúc 00:00 VN. Quiet hours mới là giờ VN.

`mark_posted` ghi sau khi `browser.reply` trả về. Gửi lỗi `mark_failed` không đếm quota. Restart giữa lúc đã bấm gửi và chưa `mark_posted` để nguyên `approved`, vòng sau gửi lại. Đó là đường trùng. Failed không nằm trong `approved_queue` nên không tự gửi lại.

### Gửi chưa chắc

`browser.reply` 747–823:

- Lỗi trước khi ô soạn sạch hoặc trước khi thấy bài của mình: `RuntimeError`. Worker gọi `mark_failed`.
- Ô sạch hoặc thấy payload mà không bắt được permalink: trả `None`. Worker vẫn `mark_posted` với `reply_url` rỗng.
- Không có bước đọc lại permalink sau restart.
- `before_submit` tồn tại nhưng worker không dùng để đánh dấu đang gửi.

Failed gần nhất trong DB là lỗi chắc trước khi đăng (nút, bài ẩn, timeout click). Không có hàng `submitting`. Chưa có log hôm nay của ca gửi đứt giữa chừng.

Watchdog 40 phút gọi `os._exit(3)` (`worker.py` 81–86). PM2 tự chạy lại. Hàng `approved` chưa ghi nhận sẽ được gửi lại.

Checkpoint: `ThreadsSessionInvalidError` tắt riêng tài khoản, ghi login INVALID, báo Telegram (`worker.py` 256–268, 785–788).

### Link

`runner.py` 123–131: bài có câu xin link thì `include_link=True`. Bài Cashbot khác: `random.random() >= 0.15`, tức khoảng 85% có link. Đây là xác suất trong code, không phải kết quả đã đo. A/B hiện tại là hai mã `threads_cb_save` và `threads_cb_tier` (`config.py` 67–68), không phải thử có link hay hỏi thêm.

### Đo lường đang có và đang thiếu

Có: status bài, bot, variant, account, relevance, reach, like, reply, permalink, follow-up, DM, mã `?start=` theo kênh trong `conversions.report`.

Không có: từ khóa trên hàng `growth_posts`. Bài bị lọc trước `save_post` không được lưu. `vòng xong` log `customers: None` vì log nằm trước `conversions.report()` (`worker.py` 789–796), không phải vì hàm đo trả về rỗng.

Reply `#2595` đã đối chiếu nội dung bài và câu đã đăng. Bài hỏi thẻ tín dụng cho Shopee, TikTok, vé máy bay. Reply gọi tên thẻ VIB Online Plus 2in1 và VPBank StepUp rồi gắn link Cashbot. Hai tên thẻ không đến từ kho deal Cashbot trong đường ghi này. Đó là một ca chất lượng đã lưu, chưa phải tỷ lệ toàn bộ.

`customers` theo từ khóa, click trước `/start`, và đơn theo reply: chưa có. Không suy ra đơn từ việc đăng thành công.

## Giả thuyết chưa đủ để sửa

- Quét và AI thường mất 10–20 phút. Comment ở `worker.py` 80 và 762 nói vậy vì watchdog từng bị cắt. Hai vòng hôm nay dài khoảng 5 phút và khoảng 2 phút phần tìm. Chưa đo một vòng AI dài trong ca này.
- Reach cao làm tăng khách. `min_reach` đang 0. Chưa có thử nghiệm bỏ hay nâng ngưỡng.
- 85% link là tốt hoặc làm giảm reach. Chưa có số reach thật theo kiểu reply.
- Follow-up đang bị reply mới chiếm suất. Bộ đếm đang tách. Chưa thấy follow-up bị từ chối vì hết quota reply.
- Tách worker mới là cần. Một process vẫn mở profile được giữa hai vòng. Việc cần làm là nhả browser giữa các phần của cùng một tick.

## Chưa có dữ liệu

- Giờ khách gửi tin và giờ hệ thống trả lời, cho cùng một cuộc.
- Giờ người hỏi lại trên Threads và giờ follow-up.
- Click hoặc đơn gắn với từ khóa hay với `#2595`.
- Số lần gửi đã lên Threads nhưng DB còn `approved` hoặc bị `failed` oan, trong ca 28/11.

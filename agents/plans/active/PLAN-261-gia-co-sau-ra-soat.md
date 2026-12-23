# PLAN-261 — Gia cố sau đợt rà soát toàn bộ mã nguồn

- Executor: Claude Code (chủ bot giao 22/12/2026: «oke vậy em triển khai toàn bộ cho anh», sau khi được hỏi làm thẳng hay qua Anti / Codex)
- Trạng thái: ĐANG LÀM — đợt 2 + 3A đã nạp (chủ bot restart pm2 22/12, ba tiến trình lên sạch); đợt 4A đã nạp (restart systemd 22/12); đợt 4B đã nạp (restart systemd 10:03Z 22/12); gỡ kẹt `unconfirmed` đã nạp; đợt 3B đã nạp; đợt 4 đã nạp; đợt 5 xong trong code, CHƯA nạp

## Vì sao
Rà soát 22/12 (6 lượt đọc song song, chỉ đọc) ra một danh sách lỗi có thể gây hậu quả thật. Làm theo đợt, mỗi đợt kiểm xong mới sang đợt sau.

## Các đợt
1. Đổi token bot Telegram (lộ trong lịch sử git, 8 nhánh origin) + sao lưu rời máy — CHỜ chủ bot (thu hồi token, chọn nơi chứa).
2. **Maintenance + Buffer — XONG trong code.**
3. Threads: bài riêng qua sổ chống lặp, tách lỗi trình duyệt khỏi checkpoint, gỡ kẹt `unconfirmed`.
4. Cashback + Store: sổ hoàn tiền chịu lỗi từng dòng và báo admin, quét lại lượt nạp bị sót.
5. Bảo mật: `/health`, bind 127.0.0.1, header web Next, robots, ô chỉnh ví, màn cài đặt.
6. Dọn: mã chết ở lõi `app/`, `git gc`, `reports/**/before`, 53 test cashback đỏ, CI.
7. Tách file lớn (không gấp). **Làm phần an toàn 23/12.**

## Đợt 2 — đã làm
- `app/core/shutdown.py` (mới): cờ dừng dùng chung.
- `maintenance.py`: hàm bắt SIGTERM chỉ bật cờ, bỏ `sys.exit(0)`; mọi `time.sleep` của vòng lặp đổi sang ngủ dậy được ngay; xem cờ giữa các bước nặng.
- `viral_intake/processor.py`:
  - `_begin_processing` nhận video bằng một lệnh UPDATE có điều kiện; nơi khác đã nhận thì bỏ qua.
  - PROCESSING kẹt quá 30 phút → FAILED (trước là NEW), giữ số lần thử.
  - Đang dừng tiến trình mà bước con báo lỗi → trả video về trạng thái trước, không tính một lần hỏng, không nhắn «video lỗi».
  - Cờ `force` khi cắt lại xét trạng thái trước khi nhận (trước xét sau khi đã thành PROCESSING nên luôn sai).
- Buffer (`client.py`, `adapter.py`, `queue_job.py`):
  - Lỗi không rõ Buffer đã nhận hay chưa (đứt sau khi gửi, 5xx, trả về không phải JSON) được đánh dấu riêng.
  - Job hỏng kiểu đó, và job kẹt RUNNING quá 30 phút: lần xếp sau hỏi Buffer trước (`find_created`, khớp 80 ký tự đầu của lời). Có bài rồi → nhận bài đó, không tạo lại. Chưa hỏi được → không gửi lại lúc này.
  - Hai nơi cùng tạo job cho một video + kênh: unique index chặn, giờ trả câu «đang xử lý» thay vì văng lỗi.

## Đính chính so với bản rà soát
Bảng `jobs` ĐÃ có unique index theo (video, kênh): `idx_jobs_viral_material_active` (migration `l0a7b8c9d0e1`), chỉ không khai trong model. Không cần migration mới.

## Kiểm chứng đợt 2
- `tests/test_plan261_hardening.py`: 20 test mới, đều qua.
- Test Buffer (`tests/test_buffer*.py`, `tests/test_challenger_m1*.py`): 540 qua; 15 test đỏ trùng khớp với bản chưa sửa (so bằng worktree của HEAD).
- Test processor / Maintenance (11 file): 262 qua. `test_memory_leak_prevention` 1 test đỏ có sẵn (thiếu `app.features.facebook`). `test_cached_source_survives_…` chập chờn theo bộ đệm cài đặt 3 giây — chạy riêng thì bản chưa sửa cũng đỏ 6/6.
- `tests/test_maintenance_media_filter.py` không nạp được từ trước (import `workers.maintenance` không còn).
- ruff sạch trên các file đã sửa.
- CHƯA kiểm trên máy thật: câu hỏi `find_created` gửi tới Buffer dùng đúng các trường đã có ở các câu hỏi khác trong `client.py` (`channelIds`, `status: [scheduled, sent]`, `id text dueAt status`) nhưng chưa gọi thật lần nào. Lần đầu gặp job «chưa rõ» cần xem log.

## Đợt 3 phần A — đã làm (Threads)
- `browser.py`: lớp lỗi mới `ThreadsBrowserUnavailableError` (kế thừa lỗi phiên) khi Chromium không mở được / trang chủ không tải được. Thêm `on_submit`, gọi ngay trước cú bấm Đăng của `create_post`.
- `worker.py`:
  - Vòng chính bắt lỗi «không mở được trình duyệt» trước lỗi phiên: KHÔNG tắt tài khoản, vòng sau thử lại, tài khoản vừa lỗi xếp sau cùng; 5 vòng liền thì báo Telegram một lần.
  - Bài riêng (đường cũ): ghi `clicked` ngay trước cú bấm; bấm xong mà không xác nhận được → `unverified`, khoá khung giờ, không viết bài khác thay. Threads báo lỗi đăng rõ ràng, hoặc lỗi trước cú bấm → `failed` như cũ, được thử lại.
- `storage.py`: `own_post_slot_done` tính cả `clicked` / `unverified`.
- Cố ý không dùng tên `submitting` / `unconfirmed` cho bài riêng: hai tên đó khiến sổ gửi công khai chặn mọi lượt gửi của tài khoản vô thời hạn, và có test giữ quy tắc đó (`test_legacy_unknown_blocks_every_lane_without_mutating_row`).

Kiểm chứng: 6 test mới ở cuối `tests/test_threads_growth.py`. `tests/test_threads*.py`: 1154 qua; 8 test đỏ trùng khớp với HEAD (so bằng worktree).

## Đợt 3 phần B — đã làm (22/12)
- ĐÃ LÀM 22/12 (chủ bot chốt: tự hết hạn sau 30 phút) — dòng trả lời cũ `unconfirmed` / `unknown` không nằm trong sổ chỉ giữ tài khoản 30 phút (`PUBLIC_HOLD_LIMIT`), cả đường sổ (@us28qt, `SocialStorage.unsettled`) lẫn đường cũ (@anlinh_08_10, `GrowthStorage.unsettled_replies` / `begin_submission`). Mốc tính: cột mới `growth_posts.hold_at` (ghi lúc bấm gửi), dòng cũ chưa có thì lấy `created_at`. Dòng không bị ghi lại và không bao giờ gửi lại; `submitting` vẫn giữ tới khi lượt sau đối chiếu; khung giờ bài riêng vẫn khoá như cũ. Thực tế lúc sửa (đọc DB chỉ-đọc): @anlinh_08_10 bị 1 dòng từ 13/12 chặn, @us28qt 7 dòng từ 4–9/12. Test giữ quy tắc cũ (3 test, 12 ca) đã đổi theo quy tắc mới; `tests/test_threads*.py` 1154 qua / 8 đỏ, cùng 8 tên với HEAD. ĐÃ NẠP (chủ bot restart pm2 22/12).
- Trả lời người hỏi lại (đường cũ, `worker.py` `followups`): ghi dòng `sending` NGAY TRƯỚC cú bấm (qua `before_submit` của `browser.reply`), bấm xong chốt `answered` / `failed` (`GrowthStorage.finish_followup`). Tiến trình chết sau cú bấm → vòng sau thấy dòng đã có, không trả lời lần hai. Dòng `sending` không tính vào hạn mức ngày (chỉ `answered`).
- Lỗi theo từng tài khoản (`worker.py` `_tick`): mỗi bước của một tài khoản chạy qua `step()`; lỗi trình duyệt / checkpoint / lỗi thường chỉ loại tài khoản đó khỏi phần còn lại của vòng, tài khoản kia vẫn chạy. Trước đây lỗi thường ở @us28qt bỏ luôn vòng của @anlinh_08_10; checkpoint ở A cũng dừng B. Lỗi thường ghi `logger.exception` + `report.errors`.
- DM (`dm_agent.handle_inbox(events=…)`, `worker.dm_inbox`): sự kiện ghi vào danh sách của worker ngay khi có; lượt đọc hộp tin hỏng giữa chừng vẫn báo Telegram các cuộc cần chủ shop đã thấy (cuộc đã đánh dấu trong DB nên vòng sau không báo lại).
- Kiểm chứng: 4 test mới ở cuối `tests/test_threads_growth.py`; 3 test đỏ trên mã HEAD, xanh trên mã mới (test `failed` là test giữ hành vi). `tests/test_threads*.py`: 1158 qua / 8 đỏ, cùng 8 tên với trước. CHƯA nạp — cần `pm2 restart Threads_Growth`.

## Đợt 4 phần A — đã làm (cashback + store)
**Cashback — sổ hoàn tiền chịu lỗi từng đơn, có báo admin**
- `wallet.py` `refresh`: mỗi đơn một SAVEPOINT. Đơn lỗi (trigger chặn, dữ liệu lạ) bị bỏ riêng, ghi vào `refresh_failures`; các đơn khác vẫn cập nhật. Lỗi cả DB (`OperationalError`: khoá, hỏng) vẫn dừng cả lượt và không ghi dở. Mở `BEGIN` trước savepoint đầu để cả lượt vẫn là một giao dịch.
- `service.py` `refresh_wallet`: có đơn bị bỏ, hoặc cả lượt hỏng → `notify_wallet_refresh_failed`. Trước đây hai chỗ gọi trong `poller.py` chỉ ghi log.
- `admin_notify.py`: tin «Cập nhật sổ hoàn tiền gặp lỗi», khoá theo ngày + bộ đơn nên không nhắc lại mỗi giờ.

**Store — mã nạp đã cộng tiền mà bước sau bị dừng giữa chừng**
- `db.py`: cột mới `topups.followed_up_at` (tự thêm lúc khởi động như các cột khác; mã cũ được điền một lần đúng lúc thêm cột). `mark_topup_followed` (nhận việc nguyên tử), `unfollowed_topups`.
- `bot.py`: `on_topup_credited` ghi dấu khi chạy xong, kể cả khi gửi tin cho khách lỗi. Luồng nền gọi `finish_lost_topups`: mã cộng tiền 3–30 phút trước mà chưa có dấu → chạy lại bước báo khách + tự mua (theo `topup:<id>`, đã có đơn thì không mua lần hai); 30 phút–24 giờ → chỉ báo admin, không tự mua.

Kiểm chứng:
- `tests/test_plan261_cashback.py` 5 test, `tests/test_plan261_store.py` 9 test, đều qua.
- `tests/test_cashback*.py`: 55 đỏ / 1389 qua, đúng cùng 55 test với HEAD (so tên từng test bằng worktree).
- `tests/test_store*.py`: 3 đỏ, đúng cùng 3 test với HEAD.

## Đợt 4 phần B — đã làm (22/12), CHƯA nạp
Cashback:
- `wallet.py` `_claw_partial`: dòng thu hồi ghi phần hoa hồng giảm THÊM ở lần đó (trước ghi mức giảm tính từ đơn gốc, nên 100 → 80 → 60 thành −20 rồi −40). Tiền của khách không đổi; chỉ phần thưởng người mời (`referral.py` cộng dòng gốc + các dòng thu hồi) hết bị trừ quá tay. Dòng thu hồi cũ trong DB không sửa lại.
- `settlement.py` `import_document(replaces=…)`: đơn có trong bản sao kê cũ mà bản mới bỏ thì xét lại ngay → về `NOT_VERIFIED` (trước giữ `SETTLED`).
- `web_channel.py`: `/auth/google`, `/auth/telegram`, `/auth/link`, `/bot` chạy ở luồng riêng (không còn chặn vòng lặp sự kiện khi gọi Google / SQLite); thân JSON hỏng trả 400.
- `service.py` `handle_text(admin_ok=…)`: kênh web gọi với `admin_ok=False`, `/admin` và lệnh admin không chạy qua phiên web.
- `db.py` `upsert_user`: đăng nhập web không gửi username không còn xoá username Telegram đã lưu.

Store:
- `db.py` `find_topup_in_text`: dò mã nạp chồng nhau (nội dung «NAPNAPAB12CD…» vẫn ra đúng mã).
- `api_server.py`: số tiền SePay không đọc được → báo admin, trả 200 (trước 500 và SePay gửi lại mãi).
- `bot.py` `retry_pending`: đơn vừa mở mà nguồn lại báo thiếu ví thì không nhắn lại khách mỗi 10 giây.

Kiểm chứng: `tests/test_plan261_cashback.py` 10 qua, `tests/test_plan261_store.py` 14 qua; test thu hồi, thay sao kê, chống nhắn lặp đều đỏ khi tắt bản sửa. `tests/test_cashback*.py` 55 đỏ / 1399 qua, `tests/test_store*.py` 3 đỏ / 547 qua — cùng tên test đỏ với trước đợt.

Hai mục cuối của đợt 4 (22/12):
- Cashback — tin báo ví cùng giao dịch với sổ: `wallet.refresh(..., on_transition)` gọi trong savepoint của từng đơn; `service.refresh_wallet` xếp tin khách (`WALLET_ENTRY`) và tin admin (`WALLET_CLAWBACK`) qua `enqueue_admin_event(conn=…)`. Trước đây tin xếp hàng sau khi sổ commit: dừng giữa hai bước thì khách không bao giờ được báo. Tin không xếp được → riêng đơn đó lùi lại, lượt sau làm lại (ghi vào `refresh_failures` và báo admin như lỗi đơn).
- Store — Stars: đơn `approved` (qua precheckout) mà không có tiền tự nhả sau 24 giờ (`UNPAID_AUTO_RELEASE`, theo mốc Telegram giữ update chưa giao 24 giờ) → `expired_unpaid`, ghi `stars_operator_reviews` kind `auto_expired_unpaid`, báo admin một lần. Trước đây chỉ nhả được bằng `release_verified_unpaid` mà không có nút / lệnh nào gọi, nên vốn FatCat bị giữ và mọi đơn FatCat khác báo «shop đang bận». Tiền về muộn vẫn ghi `quarantined` và báo admin, không tự mua. Đơn `unknown` (đã gọi FatCat, chưa rõ kết quả) vẫn giữ như cũ. Lúc sửa Stars đang TẮT trên hệ thật và chưa có đơn Stars nào.
- Kiểm chứng: `test_plan261_cashback.py` 12 qua (2 test mới đỏ trên mã HEAD), `test_plan261_store.py` 17 qua (3 test mới). `tests/test_cashback*.py` 55 đỏ / 1401 qua, `tests/test_store*.py` 3 đỏ / 550 qua — cùng tên test đỏ với trước.

## Đợt 5 — đã làm (22/12), CHƯA nạp
- `/health*` (`app/main.py`): `/health/json`, `/health/ui` cần phiên (trước công khai: lộ tên tài khoản, trạng thái đăng nhập, số job, RAM/đĩa). `/health` chưa đăng nhập chỉ nhận `{"status":"ok"}` và không chạy truy vấn (scripts/ta.sh vẫn đo được); đã đăng nhập vẫn ra trang sức khoẻ. Báo «worker chết» vẫn chỉ chạy khi có người mở `/health/json` (chưa dời vào vòng Maintenance — để đợt sau).
- Bind 127.0.0.1: `manage.py serve` mặc định `127.0.0.1` (đổi bằng `DASHBOARD_HOST`), `9Router_Gateway` `HOSTNAME` mặc định `127.0.0.1` (đổi bằng `ROUTER_HOSTNAME`), `xe_tet` chưa đặt `XE_TET_TOKEN` thì nghe `127.0.0.1`. Đã kiểm trước khi đổi: tunnel Cloudflare gọi `127.0.0.1:8000`; WSL chế độ NAT có `localhostForwarding=true` nên Windows vẫn vào bằng localhost; `netsh portproxy` chỉ có 9223, không ai trong LAN trỏ vào 8000 / 20128.
- Web Next (`web/next.config.ts`): `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, HSTS 180 ngày, CSP chỉ gồm `frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action` (chưa khoá `script-src`: cần thử trên trình duyệt với đăng nhập Google / Telegram và GA). Trước khi sửa web thật không trả header nào (đã curl).
- Robots: chặn `/kiem-tra?` và `/tim-kiem?`; link `/kiem-tra?link=` trong `FoundItem` / `OutfitList` có `rel="nofollow"`.
- Ô chỉnh ví admin (`frontend/src/shared/lib/money.ts` `parseVnd`): «20,5k» = 20.500 (trước 205.000); có đơn vị k / tr / m thì cho một dấu thập phân; không đơn vị thì «.» «,» chỉ là dấu nghìn đúng nhóm 3 số; còn lại = 0 → form báo thiếu số tiền. Đã build lại `app/static/admin`.
- Màn cài đặt (`dashboard_service.bulk_save_settings`): ô đang ghi đè chỉ so với giá trị ghi đè; không còn tự xoá ghi đè mỗi lần bấm Lưu («mặc định» đọc từ config đã bị ghi đè thay vào nên luôn bằng nhau). Về mặc định chỉ bằng nút Đặt lại riêng.
- Kiểm chứng: 2 test mới (`tests/test_security_guards.py`, `tests/test_plan261_hardening.py`) đỏ trên mã HEAD, xanh trên mã mới; 13 file test dashboard / cài đặt / sức khoẻ / đăng nhập: 120 qua. `parseVnd`: 17 ca đúng. Web: `tsc` sạch, build bản sao ở scratchpad chạy cổng 3100 — đủ header trên `/`, `/vi`, `/kiem-tra`, `/ma-giam-gia`, robots mới, link có `nofollow`; đã tắt bản thử. Admin: `tsc` + `vite build` sạch.
- Cần nạp: `pm2 restart Web_Dashboard` (sức khoẻ, cài đặt, admin) và `pm2 restart ecosystem.config.js --only Web_Dashboard,9Router_Gateway --update-env` để 9Router đọc HOSTNAME mới; web Next: `cd web && npm run build && systemctl restart store-web`.

## Đợt 6 — dọn (22/12)
- Bỏ theo dõi 208 file (vẫn nằm trên đĩa) + `.gitignore`: bản sao `before` trong `reports/`, ảnh chụp trạng thái `experiments/**/*state.json`, `reports/customer-agents/status.json` (worker ghi mỗi vòng → cây git hết bẩn thường trực). Commit `8c9ba9f8`.
- `git gc` (mặc định, không `--prune=now`): .git 2,4 GB → 2,3 GB. Còn khoảng 1,3 GB đồ không còn ref nào, gồm cả 14 commit lạc tháng 3–5/2026 (stash / WIP cũ đã drop). Xoá hẳn bằng `git gc --prune=now` là KHÔNG lấy lại được → chờ chủ bot đồng ý. Viết lại lịch sử (bỏ `storage/` mp4…) vẫn là việc riêng, cần force-push.
- Mã chết: xoá `app/core/config_service.py` (1.031 dòng; router đã gỡ từ PLAN-108, không ai import; chứa `shell=True` + `fuser -k`, MCP Inspector `0.0.0.0`, `add_platform` ghi file `.py` theo dữ liệu request) và `tests/test_overview_warnings.py` (chỉ thử hàm trong file đó). GIỮ `mcp_server.py`, `app/adapters/dispatcher.py`, `app/adapters/generic/*`, `locator.py`, `workflow_registry.py`: Cursor của chủ bot vẫn chạy MCP `n8n-lite-debug` (`.cursor/mcp.json`). Các hàm `QueueService.claim_next_job`, `JobService.mark_done/mark_failed_or_retry`, `AccountService.start_login/confirm_login` nằm giữa module lõi còn chạy → để đợt 7.
- CI: `.github/workflows/ci.yml` (mọi nhánh + PR): ruff, import-linter, `pytest tests/`, `pytest xe_tet/tests`, test cầu nối Shopee (`node --test`), `tsc` web, `tsc + vite build` admin. `deploy.yml` bỏ `--ignore` file test không còn. `ruff.toml` bỏ quét `reports/`, `experiments/`; sửa lỗi ruff có sẵn trong 20 file test (import thừa, biến không dùng, `noqa: F811` cho fixture). `.importlinter`: khoá hiện trạng 5 cạnh import vi phạm mới (key_registry → buffer; buffer → viral_intake) kèm lý do — vi phạm MỚI làm CI đỏ. Chưa push nên CI chưa chạy lần nào.
- Test cashback đỏ: nguyên nhân chính là thẻ link hai bước (từ 17–18/12: báo giá → bấm mã FB/IG → mới có link) mà test cũ chờ link ngay. Hai agent con sửa test (không đụng mã chạy thật). Qua đó lộ 4 lỗi thật:
  1. ĐÃ SỬA — bấm mã tính lại mức hoàn theo GIỜ BẤM (`service._channel_click` gọi `_resolve_for(user_id, moment)`): chính sách chia đổi giữa lúc báo và lúc bấm thì link mua dùng mức mới, khác số khách đã thấy. Nay phiên chọn mã lưu `quoted_at`, bấm thì tính theo mốc đó.
  2. ĐÃ SỬA — link mua không chép phần chia hoa hồng (`seller_commission_vnd`, `shopee_commission_vnd`, `commission_rate_bps`, `is_xtra`) từ dòng báo giá → tin báo admin mất dòng «Hoa hồng x%», «từ shop», «từ Shopee Xtra».
  3. ĐÃ SỬA (chủ bot duyệt 22/12) — thẻ hai bước làm rơi dòng hạng thành viên («🏅 Hạng 🥇 Vàng: số hoàn đã gồm …» / «🏅 Lên 🥇 Vàng…», PLAN-154): chỉ TikTok còn. Nay dòng hạng nằm ở tin 1 (dưới số hoàn), lưu cùng phiên `ch:{id}` nên gửi lại thẻ vẫn hiện.
  4. ĐÃ SỬA (chủ bot duyệt 23/12) — đưa lại vào tin 1 của thẻ hai bước; trước đây — thẻ hai bước không còn: «· có thể cao hơn», nhắc «MÓN ĐÃ CÓ TRONG GIỎ: XOÁ KHỎI GIỎ TRƯỚC» (chủ bot yêu cầu 03/11), nút 🛡️ lưu ý (có dòng «Món giá cao»). `_render_card` còn đủ nhưng link Shopee không đi qua nữa. 3 test giữ các ý này đang đỏ có chủ ý.

## Đợt 7 — tách file, vá tầng (23/12)
- `app/core/key_registry.py` → `app/features/buffer/key_registry.py` (chỉ Buffer dùng; file dữ liệu `storage/db/config/key_registry.json` giữ nguyên). Bỏ 2 cạnh core → buffer khỏi `.importlinter`. Commit `5fa0019b`.
- `app/core/settings.py` 2.401 → 455 dòng: bảng `SETTINGS` + `SettingSpec` sang `app/core/settings_catalog.py` (chỉ dữ liệu). Mọi chỗ vẫn import từ `app.core.settings`. Đã so với HEAD: 189 key, mọi trường + giá trị mặc định khớp.
- `cashback_bot/db.py` 2.118 → 1.356 dòng: chuỗi `SCHEMA` sang `cashback_bot/schema.py`, giống hệt từng ký tự.
- GIỮ, có lý do:
  - `QueueService.claim_next_job`, `JobService.mark_done / mark_failed_or_retry`, `AccountService.start_login / confirm_login`: CHƯA gỡ. ĐÍNH CHÍNH 23/12: ghi «tính năng đang nghỉ» là SAI — luồng đăng Facebook trực tiếp đã gỡ có chủ ý ở PLAN-166 đợt 4 (ac5efedf). Các hàm này chỉ còn test gọi → mã chết thật. ĐÃ GỠ 23/12 (chủ bot duyệt): −318 dòng ở `account.py` / `queue/queue.py` / `queue/job.py` (+ 4 import thừa); bỏ `test_queue_claim_race.py`, `test_queue_claims_all_job_types.py` và 9 test lẻ chỉ thử các hàm này. Giữ `claim_draft_job`, `recover_crashed_jobs`, `update_heartbeat` (ai_generator còn dùng), `app/scripts/login_browser.py` (Threads dùng), `is_logged_in` / `get_login_url` (nhập cookie dùng).
  - 3 cạnh buffer → viral_intake: Buffer đăng video viral_intake làm ra; thêm 4 file Buffer khác cũng import viral_intake. Tách hẳn = vẽ lại ranh giới hai tính năng, rủi ro hơn lợi.
  - `store_bot/db.py` (class `StoreRepository` 1.500 dòng), `store_bot/bot.py`, `cashback_bot/messages.py` (test đọc nguyên văn file), Threads `worker.py`, `xe_tet` engine: tách phải chia class / đổi chỗ test canh chữ → để khi có việc sửa đúng vùng đó.
- CI lượt đầu (run 51223162737, sau push 23/12): node + ruff + import-linter qua; pytest thoát mã 2 vì 12 file test import module đã gỡ (`workers/`, `app.features.facebook` — PLAN-166, `app.services`, `app.database`, `scripts.scrape_insights` đã lưu trữ…). Đã xoá 12 file: không file nào chạy được (sửa đường import xong vẫn đỏ hết vì API đã viết lại); 2 trong số đó là script thủ công ghi DB thật / gửi Telegram thật lúc import (`test_insert.py`, `test_video_notify.py`).
- CI lượt 2 (aea63aef) vẫn thoát mã 2: `tests/test_db.py` là script đọc Postgres lúc import, máy CI không có Postgres → xoá.
- Tách DB cho test (chủ bot duyệt 23/12): `tests/conftest.py` bức tường 5 — `DATABASE_URL` luôn là SQLite tạm (gán cứng, đè cả shell / .env), tạo bảng đầu phiên, dừng nếu engine không phải SQLite, xoá file cuối phiên. Trước đó test dùng thẳng `SessionLocal` là đọc / ghi Postgres PRODUCTION. Chạy trên máy sạch giống CI: 6.502 qua / 113 đỏ (trước 124), danh sách đã biết còn 93 tên test.
- Test đỏ có sẵn (ở HEAD cũng đỏ, không do đợt 7): 7 test `test_buffer_cluster.py` + 21 test `test_buffer_cluster_fuzz_probes.py` đọc sổ khoá / kênh Buffer thật; fuzz gọi ra mạng và bị conftest chặn → 500.

- Sửa danh sách test đỏ đã biết (23/12, commit 4a0b733b): 97 → 30 tên. Conftest thêm: khoá Buffer rỗng (test cần khoá tự đặt khoá giả, `tests/buffer_fakes.py`); `STORAGE_DIR` ra thư mục tạm (bức tường 6); mạng bị chặn ném `BlockedNetworkError` (con của `ConnectionRefusedError`, code bắt lỗi mạng xử lý được); khoá chính `BigInteger` dịch thành `INTEGER` trên SQLite; logger `app.*` bật lại propagate trong từng test (import worker đặt `propagate = False` làm `caplog` mất log tuỳ thứ tự). Khoá Buffer thật ghi cứng trong 3 file test đã thay bằng khoá giả; chủ bot không cần đổi khoá. Test đổi theo hành vi hiện tại (mỗi lượt tìm mở trình duyệt riêng, bảng tin bài đông, ngưỡng bình luận 80 điểm, bằng chứng gửi reply, kiểm đúng tài khoản, reply_style, chỉ Instagram mượn cookie, /ai-store là danh mục, www → tên miền gốc, không báo ví FatCat thiếu theo chủ bot 30/11) — không sửa code app.
- Lỗi code thật lộ ra (chưa sửa, ngoài phạm vi test): `app/core/observability/metrics_checker.py` `_scrape_views` import `app.features.facebook.pages.reels` đã gỡ ở PLAN-166 → mọi lần đọc lượt xem trả 0. Test `test_metrics_checker_scrape_views_cleanup_no_unbound_local` giữ trong danh sách.

## Cần chủ bot
- Restart `cashback-bot` + `cashback-zalo` + `cashback-web`, và `store-bot` + `store-api` để nạp đợt 4B (đợt 4A đã nạp, cột `topups.followed_up_at` đã có).

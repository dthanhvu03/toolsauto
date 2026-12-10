# Runtime application — 2026-11-28 09:13 VN

Owner requested: “chạy code mới đi em”. The verified PLAN-199 fix was loaded into one existing Morning runtime. This starts the standard four-hour shift; it does not reset the history, quota, policy, or ledger.

## Preflight and backup

- No Morning process was running before launch. The prior shift ended at 2026-11-27 22:04 VN.
- State held one Shopee `draft` from that expired shift, action `tuong_tac`, last outcome `blocked_policy`, blocked by `claim_error`. It linked to exactly one unconsumed agent run in `blocked` status. There were no `intent`/`unknown` phases or pending context.
- PLAN-194 status was `ready`, `public_action_allowed=true`; profile unlocked, account and role active, old agents stopped, quota and spacing checks passed. Store paid promotion remained disabled (`false`).
- Current source hashes matched the 334-test software verification before launch.
- Morning state, PLAN-194 continuous state, and policy file copies matched SHA-256. `threads_growth.sqlite` was copied using SQLite backup API; `PRAGMA quick_check` returned `ok` across six tables.
- Backup and preflight manifest: `backup-verification.json`.

## Launch

Launcher command from `/home/vu/toolsauto`:

```sh
PYTHONDONTWRITEBYTECODE=1 venv/bin/python -B experiments/first-30k-20261125/runtime-fix-20261128/apply-20261128T020749Z/launch-runtime.py
```

Actual output:

```text
SOURCE_HASHES=PASS
MORNING_PROCESSES_BEFORE_LAUNCH=0
STATE=expired_shift_with_one_stale_draft; unknown=0; intent=0; pending_context=0
PLAN194=ready; public_action_allowed=true; profile_unlocked=true
STORE_PAID_PROMOTION_ENABLED=false
BACKUPS=PASS state+continuous+policy+threads_growth.sqlite
LAUNCHED_PID=1589760
SHIFT_WINDOW_HOURS=4
```

PID `1589760` runs `/home/vu/toolsauto/venv/bin/python -B /home/vu/toolsauto/experiments/first-30k-20261125/morning_shift.py`. The new window is **2026-11-28 09:13:17–13:13:17 Asia/Saigon**. Source hashes and all preflight values are recorded in `launch.json`.

## First progress

Actual log lines from `logs/morning-shift.log`:

```text
2026-11-28 02:13:17,021 đóng nháp ca cũ trước khi mở ca mới
2026-11-28 02:13:17,065 Ca bắt đầu. Dừng lúc 13:13
2026-11-28 02:13:17,115 Shopee — tìm «Áo Thun Nữ Tay Bồng Viền Chun Nhún Ngực Nhẹ có nên mua»
2026-11-28 02:13:46,468 Shopee — bước 1 — nhận bài và chuyển cho bộ lọc
2026-11-28 02:14:10,815 Shopee — bước 2 — bỏ bài không liên quan
2026-11-28 02:14:49,922 Shopee — bộ lọc bỏ hết bài, chưa tương tác
2026-11-28 02:14:49,953 Store — đang giữ, không gọi model
2026-11-28 02:14:49,953 Nghỉ 3 phút rồi tìm tiếp
```

Readback at 09:15 VN confirmed PID `1589760` alive, `ready=none`, the old draft consumed with one `stale_draft` receipt, `replied=3`, and `closed=219` (previously 218). No new public reply was confirmed in this pass. Store stayed held. The process remains active for the authorized shift; customer, order, and revenue outcomes remain unverified.

**Runtime loaded. First pass filtered out; no new reply or business result verified.**

## Second pass — 2026-11-28 09:19 VN

Actual log lines:

```text
2026-11-28 02:17:22,385 Shopee — tìm «Áo Thun Nữ Tay Bồng Viền Chun Nhún Ngực Nhẹ xin review»
2026-11-28 02:17:49,607 Shopee — bước 1 — nhận bài và chuyển cho bộ lọc
2026-11-28 02:18:06,529 Shopee — bước 2 — bỏ bài không liên quan
2026-11-28 02:18:27,376 Shopee — bước 3 — xem ai đang cần mua
2026-11-28 02:19:00,702 shopee diagnostic={'status': 'invalid_schema', 'text_length': 700, 'output_type': 'str', 'errors': ['duplicate_or_foreign_post_id'], ...}
2026-11-28 02:19:00,741 Shopee — lỗi khi đọc bài, chưa gửi
2026-11-28 02:19:00,776 Store — đang giữ, không gọi model
2026-11-28 02:19:00,776 Nghỉ 2 phút rồi tìm tiếp
```

State readback: latest run is `terminal_error` after three calls (`coordinator`, `filter`, `classifier`); Action was not called. Replies remain3, closed remains219, and no ready draft remains. PID1589760 was still alive at09:19VN. This pass did not create a public reply or verify customer, order, or revenue outcomes.

## Third pass — 2026-11-28 09:22 VN

Actual log lines:

```text
2026-11-28 02:21:03,240 Shopee — tìm «Senbenbao Tai Nghe Bluetooth 5.3 Không Dây TWS Pro4 Kèm mua ở đâu»
2026-11-28 02:21:31,193 Shopee — bước 1 — nhận bài và chuyển cho bộ lọc
2026-11-28 02:21:44,031 Shopee — bước 2 — bỏ bài không liên quan
2026-11-28 02:22:00,788 Shopee — bước 3 — xem ai đang cần mua
2026-11-28 02:22:23,970 shopee diagnostic={'status': 'invalid_schema', 'text_length': 427, 'output_type': 'str', 'errors': ['duplicate_or_foreign_post_id'], ...}
2026-11-28 02:22:24,001 Shopee — lỗi khi đọc bài, chưa gửi
2026-11-28 02:22:24,034 Store — đang giữ, không gọi model
2026-11-28 02:22:24,034 Nghỉ 2 phút rồi tìm tiếp
```

State readback confirms this run is `terminal_error` after Coordinator, Filter, and Classifier; Action did not run. At09:22VN PID1589760 remained alive; `replied=3`, `closed=219`, and `ready=none`. No new public reply, customer, order, or revenue is verified.

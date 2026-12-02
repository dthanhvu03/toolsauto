# PLAN-201 runtime log check — 2026-11-30 08:17 VN

Read-only observation since the 07:10:28 VN checkpoint. No source, DB, role, config, process, or public-action changes.

## Runtime facts

- PM2 `Threads_Growth`: online, PID 3915557, 8 restarts. At 08:17:09 VN the worker heartbeat matched PID 3915557, phase `working`, `error_type=null`; the heartbeat was current. The 08:16:38 VN snapshot was `waiting` with no error. No new PM2 stderr/traceback appeared during the observation window.
- Three completed cycles after the prior checkpoint: 07:19:47, 07:41:38, and 08:03:43 VN. They scanned 15, 18, and 13 search/feed items. Each counted 10 social candidates, 0 drafts, 0 verified social sends, 10 held occurrences, and `errors=[]`. Total: 46 scanned items, 30 candidate occurrences, 30 held occurrences, 0 drafts, 0 confirmed social sends. Counts are occurrences, not unique posts.
- The next cycle had no completion summary by 08:17:09 VN.
- Read-only Growth SQLite query: `growth_public_actions` empty; `growth_conversations` has two rows, both `stage=hold`; their latest `last_seen` remained 2026-11-29 23:58:24 UTC (2026-11-30 06:58:24 VN). No new conversation row or action was recorded in the completed cycles.
- Feature flags/pilot were not changed in this check. Existing pilot settings remain as previously recorded in PLAN-201.

## Actual cycle log lines

```text
2026-11-30 00:19:47 [INFO] threads_growth: Threads: xong lượt xử lý — nhận 15 lượt bài để lọc; nhận 0 bài để xử lý trả lời; đăng 0 câu trả lời mới | hộp tin: kiểm tra 1 lượt, gửi 0 tin | hỏi lại: kiểm tra 0 trả lời cũ, trả lời thêm 0 lượt | bài riêng: đăng 0 bài | social: 10 bài đọc, 0 bản nháp, 0 lượt đã xác minh, 10 lượt đang giữ | chưa ghi nhận lỗi trong lượt này.
2026-11-30 00:41:38 [INFO] threads_growth: Threads: xong lượt xử lý — nhận 18 lượt bài để lọc; nhận 0 bài để xử lý trả lời; đăng 0 câu trả lời mới | hộp tin: kiểm tra 1 lượt, gửi 0 tin | hỏi lại: kiểm tra 0 trả lời cũ, trả lời thêm 0 lượt | bài riêng: đăng 0 bài | social: 10 bài đọc, 0 bản nháp, 0 lượt đã xác minh, 10 lượt đang giữ | chưa ghi nhận lỗi trong lượt này.
2026-11-30 01:03:43 [INFO] threads_growth: Threads: xong lượt xử lý — nhận 13 lượt bài để lọc; nhận 0 bài để xử lý trả lời; đăng 0 câu trả lời mới | hộp tin: kiểm tra 1 lượt, gửi 0 tin | hỏi lại: kiểm tra 0 trả lời cũ, trả lời thêm 0 lượt | bài riêng: đăng 0 bài | social: 10 bài đọc, 0 bản nháp, 0 lượt đã xác minh, 10 lượt đang giữ | chưa ghi nhận lỗi trong lượt này.
```

## Diagnosis and boundary

The cycle-level summary records totals, not per-item hold reasons. Code inspection found several distinct safe hold paths, including incomplete/re-read context at `app/features/threads/growth/worker.py:1248-1253`, context/material validation at `1047-1050`, planner/policy result handling at `1057-1069`, and further follow-up/publisher checks. Some branches log an error; others only increment `social_held`. `growth_conversations` stores stage and bounded turns but no planner decision reason (`app/features/threads/growth/social_storage.py:143-148,482-512`). Thus the two saved `hold` rows and the 30 cycle holds do not establish one root cause. Early context reread/material checks are plausible candidates, but this is not confirmed.

Do not weaken context, policy, identity, role, quota, or send-proof gates based on aggregate counts. Resolving the missing diagnosis requires a narrow instrumentation scope and a regression check; this is beyond the completed Phase 6 files and Phase 7's read-only measurement. Escalate to Antigravity to add a bounded, privacy-conscious reason category at the relevant worker hold sites (without persisting raw post text or changing decisions), then inspect a fresh cycle before deciding whether a separate behavior fix is warranted.

## Evidence sources

- `/home/vu/toolsauto/logs/app.log.2026-11-29` and `/home/vu/toolsauto/logs/app.log`, read for cycle summaries from 2026-11-30 00:10:28 UTC onward.
- `/home/vu/toolsauto/reports/customer-agents/status.json`; PM2 metadata for `Threads_Growth`; `/root/.pm2/logs/Threads-Growth-error.log` metadata.
- `/home/vu/toolsauto/data/threads_growth.sqlite`, queried read-only with SQLite `PRAGMA query_only=ON`.
- Source line references above are a read-only code inventory. No browser session or provider call was made.


## Follow-up observation — 2026-11-30 08:29 VN

One additional cycle completed at 08:25:11 VN: 13 scanned items, 10 social candidate occurrences, 0 drafts, 0 verified social sends, 10 held occurrences, `errors=[]`. Since the 07:10 checkpoint, four completed cycles yielded 59 scanned items, 40 candidate occurrences, 40 held occurrences, 0 drafts, and 0 confirmed social sends. PM2 remained online at PID3915557/restarts8; heartbeat at 08:27:49 VN matched PID and had `error_type=null`. SQLite still had zero public actions and two `hold` conversations. No original-post slot is due before 11:45 VN. The per-item hold reason remains unresolved; no runtime/config/source/public-action change was made.


## Configuration readback — 2026-11-30 08:31 VN

Read-only config/role check: worker, social, editorial, and own-post flags were `true`; pilot was active through 2026-12-06 23:49:02 VN. `us28qt` role was enabled for Cashbot and AI Pass Store, with own-post permission; role reply caps remained 20/day and 3/hour. Original-post slots were 11:45, 17:30, and 20:15 VN. At the check time 08:31 VN, the first slot had not arrived.


## Root-cause investigation — 2026-11-30 09:27 VN

This is a deeper, read-only diagnosis; it corrects the earlier tentative ordering of causes.

### Primary live choke point

Seven cycles after the 07:10:28 VN checkpoint completed at 07:19:47, 07:41:38, 08:03:43, 08:25:11, 08:44:35, 09:06:29, and 09:26:57 VN. Together they scanned 99 items and counted 70 social candidate occurrences; all 70 were held, with 0 drafts, 0 confirmed sends, and `errors=[]` in every cycle. At 09:27 VN the process remained PID3915557/online, with a fresh `waiting` heartbeat and no error. SQLite still contained only the same two `growth_conversations` rows last updated at 06:58:24 and 06:38:48 VN; the public-action ledger remained empty.

The ordering in code localizes the primary blocker: `scan_social` counts a candidate before re-reading its post/context (`worker.py:1234-1253`). A failed reread, missing target, or changed caption is held before `_save_social_draft`. `_save_social_draft` also holds before invoking the planner if `_social_context` fails (`worker.py:1045-1057`). The planner result— including a policy `hold` or `skip`—is persisted via `save_conversation` before the worker decides not to create an action (`worker.py:1057-1069`). Therefore, unchanged conversation rows across all seven cycles strongly indicate that these newer candidates stop at the reread/context-material gate before the planner. The exact guard (reader status/target/text mismatch, age/completeness/identity/speaker check, or another context validation) cannot be distinguished because the worker discards the reader's reason and only increments `social_held`.

### Confirmed secondary media defect

There is a deterministic downstream mismatch: `_post_context_fields` leaves media presence `None` when metadata has no recognized signal (`browser.py:150-175`), and aggregate context is `None` unless every selected post explicitly has media state (`browser.py:533-541`). `_social_context` then maps any value other than explicit `False` to `media_required=True`, `media_state='unknown'`, and empty media text (`worker.py:810-815`). The policy accepts required media only when state is `understood` and text is supplied (`social_policy.py:161-167`). This contradicts the accepted text-sufficient contract, and prevents a text-sufficient candidate with attached or unknown media from passing even if it reaches policy. The Phase6 integration test fixture always sets `media_type=19` (`tests/test_threads_growth.py:3660-3664`), so it does not exercise this pipeline boundary; policy-only tests show unknown media can be accepted when it is optional (`tests/test_threads_social_policy.py:155-159`).

Offline reproduction, no provider/network/browser: the actual worker mapper produced `{'media_presence': None, 'media_state': 'unknown', 'media_required': True, 'media_text': ''}`; an otherwise allowed, text-sufficient synthetic policy assessment returned `None`. The same assessment with unknown media optional returned `True`. This confirms the secondary bug, but it does not explain the unchanged conversation rows or prove that the 70 live candidates had unknown media.

### Conclusion and next step

The pilot did not prove that 70 posts lacked suitable content. The primary operational cause is a context-validation choke before content assessment; the exact failing context condition was not recorded. A separate confirmed media gate can also suppress otherwise text-sufficient content downstream. Do not loosen gates or modify runtime based on aggregate counts. A narrowly scoped change to persist bounded hold-reason categories at `scan_social` and `_social_context`, with regression coverage (including media metadata absent and caption-only sufficient), is needed to confirm the exact live branch before changing behavior. This diagnostic work is beyond the completed Phase6 execution and current Phase7 observation scope; request Antigravity to assign/amend it. No source, test, configuration, DB, process, browser, provider, or public-action changes were made.

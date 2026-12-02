# Read-only Threads Growth runtime readback

Observed at 2026-11-29T13:13:23.872261+07:00.

## Actual safe terminal output

```json
{
  "process": {
    "name": "Threads_Growth",
    "pid": 3269070,
    "status": "online",
    "restarts": 6,
    "started_at_vn": "2026-11-29T07:50:14.702000+07:00"
  },
  "heartbeat": {
    "heartbeat_at": "2026-11-29T06:12:43.501946+00:00",
    "worker_started_at": "2026-11-29T00:50:17.763639+00:00",
    "worker_pid": 3269070,
    "phase": "waiting",
    "error_type": null,
    "stale_after_seconds": 180,
    "age_seconds": 40.4,
    "at_vn": "2026-11-29T13:12:43.501946+07:00",
    "pid_matches_pm2": true
  },
  "stderr": {
    "bytes": 128826,
    "mtime_vn": "2026-11-29T07:50:11.231115+07:00",
    "tail_exception_markers": [
      "KeyboardInterrupt",
      "KeyboardInterrupt"
    ]
  },
  "since_vn": "2026-11-29T07:50:17+07:00",
  "completed_cycles": 17,
  "completed_scan_cycles": 16,
  "cycle_parse_errors": 0,
  "aggregate_all_cycles": {
    "scanned": 960,
    "opportunities_reviewed": 430,
    "opportunities_blocked": 424,
    "ingested": 1,
    "auto": 1,
    "pending": 0,
    "posted": 0,
    "failed": 0,
    "error_count": 0,
    "own_post_count": 1,
    "followup_action_count": 0,
    "dm_action_count": 0,
    "dm_sent_count": 0
  },
  "customers_measurement_counts": {
    "unqueried": 16,
    "queried": 1
  },
  "quota_note_counts": {
    "": 9,
    "@us28qt: chờ xác minh lần gửi trước": 8
  },
  "growth_db": {
    "opened_mode": "ro",
    "query_only": 1,
    "status_counts": {
      "failed": 19,
      "pending": 32,
      "posted": 513,
      "rejected": 2053,
      "unconfirmed": 1
    },
    "total_posts": 2618,
    "keyword_known_unknown": [
      6,
      2612
    ],
    "contextual_receipt_count": 0,
    "unresolved_rows": [
      {
        "id": 2622,
        "status": "unconfirmed",
        "target_bot": "cashbot",
        "account": "us28qt",
        "created_at": "2026-11-29T04:03:40.985340+00:00",
        "posted_at": null
      }
    ]
  }
}
```

## Latest scan cycles

| Completed VN | Scanned occurrences | Reviewed | Blocked | Ingested | Posted confirmed | Failed | Errors | Hold |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| 2026-11-29T12:25:28+07:00 | 60 | 26 | 26 | 0 | 0 | 0 | 0 | @us28qt: chờ xác minh lần gửi trước |
| 2026-11-29T12:47:59+07:00 | 60 | 31 | 31 | 0 | 0 | 0 | 0 | @us28qt: chờ xác minh lần gửi trước |
| 2026-11-29T13:06:26+07:00 | 60 | 29 | 29 | 0 | 0 | 0 | 0 | @us28qt: chờ xác minh lần gửi trước |

## Read methods / commands

- WSL Ubuntu, `/home/vu/toolsauto`; Python standard library only.
- `subprocess.run(["bash", "-lc", "pm2 jlist"], capture_output=True, text=True, check=True)`; raw output was parsed in memory and only selected process metadata was projected. No environment/secrets saved.
- JSON read of `reports/customer-agents/status.json`, projecting heartbeat/start/PID/phase/error type/stale threshold.
- `Path.stat()` for Growth stderr; only final exception markers retained. Existing restart-boundary KeyboardInterrupt markers remain historical.
- Stream-read `logs/app.log`; parse only `growth: vòng xong` records with `ast.literal_eval`, interpret log timestamps as UTC, convert to VN UTC+07:00. Project counters only.
- `sqlite3.connect("file:/home/vu/toolsauto/data/threads_growth.sqlite?mode=ro", uri=True)`, then `PRAGMA query_only=ON`.
- Schema inspection: `SELECT name FROM sqlite_master WHERE type='table'`; `PRAGMA table_info(growth_posts)`.
- Aggregate queries: `SELECT status,COUNT(*) FROM growth_posts GROUP BY status`; `SELECT COUNT(*) FROM growth_posts`; nullable keyword counts; `SELECT COUNT(*) FROM growth_posts WHERE instr(COALESCE(ai_analysis,''),'[threads_context_')>0`.
- Unresolved metadata only: `SELECT id,status,target_bot,account,created_at,posted_at FROM growth_posts WHERE status IN ('submitting','unconfirmed') ORDER BY id`. No author/body/contact/customer identifiers projected.

## Interpretation and limits

- The existing worker PID started before the context-first source changes. Zero persisted context receipts is consistent with the feature remaining unapplied; no reload occurred during this audit.
- Same-account acquisition hold is now visible in actual cycle quota notes, and one corresponding `unconfirmed` row is present. This is evidence of conservative holding, not evidence that the underlying reply did or did not appear publicly. Do not clear/reapprove/retry the row without independent proof and authorization.
- `posted=0` means no newly confirmed acquisition reply in these reports. It does not prove that the unconfirmed attempt never appeared.
- One own-post action appears in the 12:36:22 VN cycle, separate from acquisition reply counters. Its permalink was not independently re-opened in this audit.
- Search totals count occurrences, not unique posts or people. The 424 early blocks are from the worker already running before semantic changes.
- Sixteen `customers=null` fields are unqueried reports, not zero customers. No customer/order DB was opened for this readback; no fresh conversion outcome is claimed.
- Snapshot is finite as of the recorded timestamp. No runtime browser-overlap or due-service interleaving claim is inferred from counters alone.
- No process restart/stop, source/config change, production DB mutation, model/provider/browser/customer/public action, commit or push was performed.

Evidence: `runtime-snapshot.json` (sanitized; full counter-only cycle list retained).

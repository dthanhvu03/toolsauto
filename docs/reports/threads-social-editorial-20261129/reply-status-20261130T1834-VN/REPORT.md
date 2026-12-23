# PLAN-201 reply status

Checkpoint 2026-11-30T18:37:58.290580+07:00.

Actual query output:

```json
{
  "observed_at_vn": "2026-11-30T18:37:58.290580+07:00",
  "today_reply_action_counts": [
    {
      "lane": "opener",
      "state": "approved",
      "n": 2
    },
    {
      "lane": "opener",
      "state": "draft",
      "n": 50
    }
  ],
  "legacy_replies_posted_today": 0,
  "followup_records_created_today": 0,
  "unsettled_actions": 0,
  "exact_reply_hold_reason": "not captured by current creation/receipt/preflight branches",
  "method": "SQLite mode=ro, source/log inspection; no browser/send/restart/source/config/production DB mutation"
}
```

Reply scans use20min cadence, quiet00:30-06:30VN. us28qt quota20/rolling24h,3/rolling1h; new social openers3/rolling24h, continuations2/rolling24h are subcaps. No guaranteed number of replies or acquired customers.

Current source: worker.py1060-1089 autoapproves only newly inserted records; a failed gate leaves draft with no persisted reason, and existing backlog is not reapproved. Publisher979-981 and1024-1027 silently increments held on fresh-context/receipt/preflight failures. Pure saved-receipt helper audit51/51PASS at18:34VN does not establish live context validity. Exact current blocker therefore remains unproven. Recent retained logs contain media_metadata_unavailable/planner_hold/policy holds and provider errors, but do not bind these to every draft or the two approved records.

Pilot currently chooses scan_social instead of the old keyword acquisition scan forus28qt; no new growth_posts or followups were created today at the query checkpoint. Original-post success is separate from reply success. Customer attribution remains unmeasured, not0.

Next: bounded creation-approval and publication-gate reason diagnostics under a narrow explicit source assignment; preserve policy/currentcontext/identity/quotas/fence/proof, no bulk approval/retry. This audit implements no code fix. PLAN-201/TASK-086remainInProgress;Anti/Claude gate pending.

**Execution Done. Cần Claude Code verify + handoff.** Read-only reply-status audit only.

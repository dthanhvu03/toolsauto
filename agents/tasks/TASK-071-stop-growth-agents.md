# TASK-071 — Stop the growth agents

Executor: Codex. Related plan: PLAN-185. Status: execution verified; new strategy awaits owner selection.

## Objective

Stop the previously authorized growth agents and their scheduled heartbeat, disable automatic growth through the existing setting, and preserve business data, research, source, and history.

## Acceptance criteria

- Threads_Growth and CapCut_Agent_Supervisor stop with PID 0 and remain stopped in the saved PM2 registry.
- `growth.enabled` reads `False` through the existing settings API.
- The old heartbeat is deleted; no worker or child agent remains running.
- No business rows, research, source, queue, public posts, replies, DMs, or likes are changed by the stop operation.
- Record proof and hand off; do not restart agents without a new owner instruction.

## Verification proof

- Initial stop, 2026-11-20: `pm2 stop` for the two named processes and `pm2 save` succeeded; both were stopped/PID 0 in the saved dump; `growth.enabled=False`; worker script scan empty; 8/8 runtime checks passed. Details: `reports/customer-agents/stop-20261120.json` and `reports/customer-agents/STOP-20261120.md`.
- Follow-up, 2026-11-25: Threads_Growth had restarted (PID 1045046) and the setting had drifted to `True`; it was stopped again and the setting reset to `False`. Fresh `pm2 list --no-color` showed Threads_Growth stopped/PID 0/restarts 2 and CapCut_Agent_Supervisor stopped/PID 0/restarts 0. Parsed `/root/.pm2/dump.pm2` showed both stopped/PID 0 and zero Threads_Floor entries. `ecosystem.config.js` contains zero Threads_Floor references. Project-venv readback: `growth.enabled: False`.
- The stopped, unplanned Threads_Floor launch entry was removed from saved PM2 state and `ecosystem.config.js` under the owner’s later repo-clean instruction. Its source, tests, SQLite rows, and logs remain preserved. Logs contain 32 distinct successful-reply permalinks without per-line timestamps; the DB has 16 posted rows and 16 distinct URLs dated 2026-11-24 10:02:15Z–17:17:13Z. These records do not reconcile; do not infer that either covers all actions.
- No agent was restarted. The status JSON remains a previous runtime snapshot; the latest stopped state is in the stop report and PLAN-185.

**Execution Done. Cần Claude Code verify + handoff.** Do not restart the agents before a new owner instruction.

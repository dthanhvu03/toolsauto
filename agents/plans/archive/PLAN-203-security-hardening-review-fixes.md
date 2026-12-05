# PLAN-203 — Security / leak / governance fixes from the 2026-12-05 review

- Executor: Claude Code
- Authorization: direct owner request 2026-12-05 ("vá hết toàn bộ lỗi đang có mà em audit ra ở trên"), after the read-only review recorded in `agents/handoffs/current-status.md` (Session 2026-12-05).
- Status: Done (2026-12-05, restart verified)

## Scope (done in this session)

| # | Finding | Change |
|---|---|---|
| 1 | `/api/buffer*`, `/buffer-cluster` public on 0.0.0.0:8000 | `app/main.py`: removed from public prefixes (session required; `/buffer-media/` stays public, signed URLs) |
| 2 | `/syspanel/screenshot` served any file in repo (.env) | `system_panel/service.py`: only image files under LOGS/DEBUG_STEPS/DATA dirs |
| 3 | SQL console read-only bypass (CTE DELETE, SELECT INTO, pg_read_file) | `db_admin/sql_validator.py` walks the AST; `database_service.py` SELECT path rolls back |
| 4 | Login brute force | `platform/auth/router.py`: 5 failures / 15 min per IP → 429 |
| 5 | SSRF in settings connection test | `settings_api/router.py`: http(s) + public IP only |
| 6 | Reflected HTML in pm2 action | `system_panel/service.py`: `html.escape` |
| 7 | Store bot frozen by one failing payment update | `store_bot/bot.py`: 5 tries → park in `bot_state` `dead_update:<id>` + admin alert |
| 8 | SePay transfer without id → "sepay:None" dedupe drops money silently | `store_bot/api_server.py`: no auto-credit, admin alert |
| 9 | Telegram token could reach logs | `cashback_bot/sale_relay.py`: `error_brief` (existing redactor) |
| 10 | No backup for store / threads_growth DBs | `scripts/backup_bot_dbs.py` + PM2 `Bot_DB_Backup` 03:15 daily, keep 14 |
| 11 | SQLite snapshots in reports/ not ignored | `.gitignore` `*.sqlite*` |
| 12 | Tests hit real APIs | `tests/conftest.py` socket guard (loopback only), `live` marker + `RUN_LIVE_TESTS=1` |
| 13 | Deploy `git reset --hard`; bots not in CI paths | `.github/workflows/deploy.yml`: clean-tree check + `merge --ff-only`; bot dirs in paths |

## Out of scope — need a separate owner decision

- Rewrite git history (gemini_cookies.json + Chrome profile in 427ea22, old mp4s): force-push, irreversible.
- Google account "sign out all sessions" for the leaked cookies: owner action.
- God-file splits, `shared/` package for app↔bots imports, config consolidation, SQLite migrations: large refactors, no behaviour gain, not during the PLAN-201 pilot.
- pm2-logrotate install, `max_memory_restart` for remaining apps, installing `cashback-offsite.timer`.
- Session revocation (stateless 7-day token), cookie `Secure` flag (dashboard is used over plain http on Tailscale/LAN).

## Runtime

- Web_Dashboard / store bot / cashback bot NOT restarted — owner restarts them (memory: cashback-restart-by-user, store-bot-fatcat-source).
- Bot_DB_Backup started once (first backups `data/backups/{store,threads_growth}/…20261205T092305Z.sqlite`, integrity ok); `pm2 save` done.

## Proof

See "Verification" section appended at the end of the session.

## Verification (2026-12-05)

- New tests: `tests/test_security_hardening_203.py` 19 pass (buffer 401, login 429/reset, screenshot 403 for .env/config/cookies/DB, SSRF refusals, escaped name); `test_sql_validator.py` +9 (CTE DELETE/UPDATE/INSERT → moderate, SELECT INTO → dangerous, pg_read_file/pg_ls_dir/pg_terminate_backend/set_config rejected); `test_store_bot.py` +2 (SePay without id never credited, failing payment update parked after 5 tries → next customer served, offset 502, admin alerted).
- Buffer route tests log in via `tests/auth_helpers.login`; forged-cookie test now expects 401.
- Per-file full run (259 files, 120 s cap) with socket guard: 0 tests tripped the guard. Every remaining failing file was rerun on a HEAD worktree (with the same guard) — identical counts (pre-existing: cashback date-based, zt_blackfriday expired invites, workflow_registry module gone, buffer_cluster 7, fuzz_probes 21 (500s on null body), m1_2 4). 12 files fail at collection on HEAD too (missing `workers`, `app.services`). `test_studio_*` exceed 120 s from real ffmpeg on a loaded machine; `test_studio_links` 10/10 pass alone.
- `test_process_control` 11 pass after adding Bot_DB_Backup to `PM2_SAFE_NAMES`/log map/APP_INFO.
- ruff clean on changed lines (2 pre-existing F401 in test_challenger_m2_1_adversarial.py untouched); ecosystem.config.js loads; deploy.yml parses.
- First backups: `data/backups/store/store-20261205T092305Z.sqlite`, `data/backups/threads_growth/threads_growth-20261205T092305Z.sqlite` (integrity ok, 0600, dir 0700).

## Needs owner action to take effect

- Restart Web_Dashboard (auth, SQL, screenshot, SSRF fixes), store bot + store API (dead-letter, SePay), cashback bot (log redaction).

## Restart verified (2026-12-05 11:14 UTC)

Owner restarted Web_Dashboard (pm2) and store-bot, store-api, cashback-bot, cashback-zalo (systemd); all online/active, no error lines since restart. Threads_Growth untouched (uptime unchanged). Live checks on 127.0.0.1:8000: unauthenticated `/api/buffer/cluster-status`, `/api/buffer/dispatch-feed`, `/syspanel/screenshot?path=.env` → 401; `/buffer-cluster` html → 307 to /login; `/health` 200. With an admin session: screenshot `.env` and `gemini_cookies.json` → 403, `/api/buffer/dispatch-feed` → 200.

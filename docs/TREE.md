# Project tree (onboarding)

ToolsAuto tổ chức theo **ADR-007**: `core` (infra) · `features` (nghiệp vụ) · `platform` (shell HTTP) · `adapters` (contracts + dispatcher dùng chung).

## `app/` ở mức cao

```
app/
├── main.py                 # FastAPI app + cookie auth middleware
├── config.py / constants.py
├── core/                   # Shared infra — KHÔNG import features/
│   ├── database/           # ORM, session
│   ├── queue/              # claim job, cleanup, tracer
│   ├── ai/                 # Gemini / caption pipeline
│   ├── notifier/           # Telegram notify (generic)
│   ├── observability/      # logs, health, audit
│   ├── db_admin/           # SQL explorer + ACL
│   ├── compliance/         # keyword / rewrite engine
│   └── *.py                # settings, account, orchestrator, strategic, …
├── features/               # Mỗi feature tự chứa router / service / workers
│   ├── buffer/             # đăng video qua Buffer (Maintenance)
│   ├── viral_intake/       # quét video viral, phụ đề, AI caption
│   ├── threads/            # Threads Growth (worker riêng) + DM agent
│   ├── studio/             # Studio dựng video, lồng tiếng VieNeu
│   ├── system_panel/       # Prompt AI, Maintenance worker
│   ├── maintenance/        # dọn file, dung lượng
│   ├── telegram_bot/       # bot thông báo của ToolsAuto
│   ├── bot_users/ cashback_insights/ psych_kb/   # số liệu bot, kiến thức tâm lý khách
│   ├── affiliates/         # còn dính chuỗi đăng trực tiếp cũ (PLAN-166 sẽ gỡ)
├── platform/               # Auth, dashboard shell, health
├── adapters/               # contracts, common/*, dispatcher, generic
├── static/console/         # bản dựng của apps/console (trang quản trị /console)
├── static/ schemas/ utils/
```

**Đã xóa:** `app/services/` (legacy shim ADR-005). Import thẳng `app.core.*` / `app.features.*` / `app.platform.*`.

## Convention trong `features/<name>/`

```
__init__.py
README.md          # bắt đầu đọc ở đây
router.py          # HTTP (nếu có)
adapter.py         # Playwright platform (nếu có)
service/ hoặc *.py # business — flat OK nếu feature nhỏ
workers/           # PM2 entry
```

## “Muốn hiểu X thì mở đâu?”

| Mục tiêu | Bắt đầu |
|----------|---------|
| Threads Growth | `features/threads/README.md` → `growth/worker.py` |
| Đăng Buffer | `features/buffer/` → `features/system_panel/workers/maintenance.py` |
| Claim / cooldown job | `core/queue/queue.py` |
| AI caption | `core/ai/` + `features/viral_intake/workers/ai_generator.py` |
| Login dashboard | `platform/auth/` + middleware trong `main.py` |
| Màn hình quản trị | `apps/console/src/pages/`, API ở `platform/admin_api/` |
| Health / cookie sync | `platform/health/` |
| Route map | `main.py` (include_router) |

## Import rules (tóm tắt ADR-007)

1. `features/X` → được import `core/*`
2. `features/X` → **không** import `features/Y`
3. `core/*` → **không** import `features/*` hoặc `platform/*`
4. `platform/*` → được import `core/*`

Contract file: [`.importlinter`](../.importlinter).

## Root repo (giữ cố ý)

| File | Lý do |
|------|--------|
| `manage.py` | CLI / alembic helpers; pm2 `Web_Dashboard`, `DB_Backup` chạy qua nó |
| `mcp_server.py` | MCP Inspector (path cố định) |
| `ecosystem.config.js` | PM2 process list |
| `scripts/shopee_bridge/run_shopee_mcp.sh` | pm2 `shopee-mcp` (cầu nối Shopee 9224) |
| `start.sh` / `stop.sh` / `start.ps1` | Ops; `start.sh` được workflow deploy gọi |
| `CLAUDE.md` / `ANTIGRAVITY.md` | hướng dẫn cho agent (công cụ đọc ở gốc) |
| cấu hình công cụ | `pytest.ini`, `ruff.toml`, `.importlinter`, `alembic.ini`, `package.json`, `tailwind/postcss.config.js` |

Đã dời (PLAN-210): `PROJECT.md`, `TEST_INFRA.md`, `TEST_READY.md` → `docs/`; `start_tmux.sh`, `stop_tmux.sh`, `setup_pm2.sh`, `smoke.sh` → `scripts/legacy/`; `docker-compose.yml` → `deploy/`.

Bản đồ các dự án (Cashbot, AI Store, ToolsAuto, Xe Tết, cầu nối Shopee): [README.md](../README.md).

Scratch one-off scripts thuộc `scratch/` hoặc `scripts/archive/` — không để ở root.

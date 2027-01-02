# Feature: system_panel

Lời dặn AI (Prompt AI) và worker bảo trì. Màn «Máy chủ» gọi `platform/admin_api`.

| Entry | Path |
|-------|------|
| Logic | `ai_studio_service.py` |
| Workers (PM2) | `workers/maintenance.py`, `workers/ai_reporter.py` |

Depends on: `toolsauto.core.*`.

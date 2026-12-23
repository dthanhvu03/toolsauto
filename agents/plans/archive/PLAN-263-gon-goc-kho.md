# PLAN-263 — Gọn gốc kho (tài liệu, dữ liệu chạy, môi trường Python)

| | |
|---|---|
| Giao | Chủ bot, 23/12/2026: «cây thư mục anh không ưng, rối quá» → duyệt cả 3 mức |
| Executor | Claude Code |
| Trạng thái | DONE 23/12 — mức 1, 2, 3 đã chuyển hệ; `.venv/`, worktree và nhánh `refactor/storage-layout` đã gỡ |

## Đích

```
apps/  tests/  scripts/  deploy/  docs/  agents/  experiments/  storage/
+ README, CLAUDE.md, ANTIGRAVITY.md, manage.py, .env, pytest.ini, ruff.toml, requirements.txt, ecosystem.config.js, alembic(+.ini)
```

## Mức 1 — không restart, không đụng dữ liệu (DONE 23/12)

- `design/toolsauto-cave` → `docs/design/toolsauto-cave` (.gitignore theo); `specs/` → `docs/specs/` (spec-kit: `SPECS_DIR` trong `.specify/scripts/bash/create-new-feature.sh`).
- File lạc ở gốc: `gemini_cookies.json` (trùng từng byte với `storage/db/config/gemini_cookies.json`) xoá; `test_fb_post.py` → `scripts/archive/manual_fb_post.py`; `__pycache__/` xoá.
- Build CSS: bỏ `package.json`, `package-lock.json`, `tailwind.config.js`, `postcss.config.js`, `node_modules/` ở gốc. Cấu hình → `apps/toolsauto/tailwind.config.js`; lệnh `cd apps/admin && npm run build:css` (tailwind 3.4.19 của apps/admin; bản build giống hệt bản tailwind 3.4.17 ở gốc, chỉ khác dòng ghi phiên bản). `app.css` đang commit KHÔNG build lại.
- `start.sh`, `stop.sh`, `start.ps1` → `scripts/` (tự `cd` về gốc kho); `deploy.yml`, nút «pm2 start» ở system panel, test theo.
- `.vscode/settings.json`: ẩn cache, `node_modules`, `venv`, `.venv` khỏi cây.
- Proof: `tests/test_overlap_cleanup.py`, `test_repo_paths.py`, `test_hardware_resource_optimization.py` 76 qua; ruff sạch; lint-imports 4 kept.

## Mức 2 — dữ liệu chạy vào `storage/` (nhánh `refactor/storage-layout`, chuyển hệ bằng `deploy/cutover_plan263.sh`)

- `data/` → `storage/data/` và `logs/` → `storage/logs/`: dời NGUYÊN thư mục (đổi tên, cùng ổ đĩa). Không trộn vào `storage/db/` vì ở đó có sẵn `cashback.sqlite` / `cashback.db` cũ, rỗng (0 byte) — trộn dễ đè nhầm.
- Mặc định trong code (`./data/…` → `./storage/data/…`), `LOGS_DIR`, unit systemd, logrotate, `ta.sh`, `backup_bot_dbs.py`; `.env` (`CASHBACK_DB_PATH`, `DB_PATH`) và crontab `ai_reporter` do script chuyển hệ sửa.
- `reports/` → `docs/reports/`; trạng thái worker Threads đang ghi (`customer-agents/status.json`, thư mục `strategy/`) → `storage/db/config/customer-agents/`.
- `content/` (chỉ còn `profiles/facebook_3`, `facebook_4`, code không dùng ở chế độ `STORAGE_LAYOUT_MODE=storage`) → `storage/archive_legacy/content-root-<ngày>/`.
- `run_shopee_mcp.sh` → `scripts/shopee_bridge/`. `mcp_server.py` GIỮ ở gốc: `.cursor/mcp.json` của chủ bot trỏ thẳng tới file này.
- Không sửa biên bản cũ (agents/, docs/cashback/, bằng chứng trong experiments/).
- Bảo vệ: `tests/test_repo_paths.py::test_runtime_data_paths_live_under_storage` (code còn trỏ `data/…`, `logs/…` ở gốc thì đỏ); script chuyển hệ kiểm sau khi bật: `data/`, `logs/` có bị tạo lại ở gốc không.
- Đã soát: dịch vụ dọn dẹp (`storage_cleanup_service`) chỉ đụng `media/`, `profiles/`, `db/*.png`, `db/backups/*.sql` và vài thư mục con của log — không quét `storage/data`.

## Mức 3 — một môi trường Python (`venv/`)

- `venv/` và `.venv/` cùng Python 3.12.3; `.venv/` chỉ hơn `pywebpush`, `py-vapid`, `http_ece` (đã cài vào `venv/` 23/12, đúng phiên bản, pip không đổi gói nào khác) và `opentelemetry-api` (không code nào dùng). 8 gói lệch bản nhỏ (pytest, psycopg2-binary, annotated-types…).
- Unit Cashbot / AI Store đổi `.venv/bin/python` → `venv/bin/python` — cài cùng lượt chuyển hệ mức 2.
- `.venv/` giữ nguyên cho rollback; xoá sau khi chủ bot xác nhận.
- Proof: bộ test bot chạy bằng `venv/` 2197 qua / 2 đỏ không do môi trường (1 test đo thời gian khi máy chạy 2 bộ test song song — chạy riêng qua; 1 test ghi cứng `cashback_bot/backup.py` sót từ PLAN-262 — đã sửa).

## Chuyển hệ (23/12 10:27–10:30Z)

- CI nhánh `refactor/storage-layout` xanh (run 27, 364d1a60). Test cục bộ: app 4419, bot 2199, Xe Tết 280 qua; ruff sạch; lint-imports 4 kept.
- Sau chuyển: 5 unit bot + store-web active, NRestarts=0, tiến trình bot là `venv/bin/python -m cashback|store…`; pm2 Maintenance / Web_Dashboard / Threads_Growth / shopee-mcp online; /health 200, web :3000 200.
- Log mới ở `storage/logs/` (cashback_bot, cashback_zalo, cashback_web, store_bot, store_api, app): 0 dòng lỗi từ 10:28Z. Cashbot ghi `start db=./storage/data/cashback.sqlite`. `storage/db/config/customer-agents/status.json` được worker ghi lại lúc 10:31Z.
- `data/`, `logs/`, `content/`, `reports/` không còn và không bị tạo lại ở gốc kho.
- Rollback: `storage/db/config/cutover-plan263-20261223-102734/rollback.sh`.
- Dọn sau chuyển hệ (chủ bot duyệt): xoá `.venv/` (1,4 GB; không tiến trình, unit, crontab, pm2 nào còn dùng), gỡ worktree `/home/vu/toolsauto-storage`, xoá nhánh `refactor/storage-layout` ở máy và GitHub. 6 unit vẫn active sau khi xoá.

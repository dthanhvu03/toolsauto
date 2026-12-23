# PLAN-263 — Gọn gốc kho (tài liệu, dữ liệu chạy, môi trường Python)

| | |
|---|---|
| Giao | Chủ bot, 23/12/2026: «cây thư mục anh không ưng, rối quá» → duyệt cả 3 mức |
| Executor | Claude Code |
| Trạng thái | Mức 1 DONE · Mức 2 đang làm · Mức 3 chưa |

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

## Mức 2 — cần dừng dịch vụ (nhánh `refactor/storage-layout`)

- `data/`, `content/`, `logs/`, `reports/` → trong `storage/` / `docs/` (chi tiết ghi khi làm).
- `mcp_server.py`, `run_shopee_mcp.sh` rời gốc.
- Script chuyển hệ có sao lưu + rollback như PLAN-262.

## Mức 3 — gộp `venv/` + `.venv/`

- Làm sau mức 2, script chuyển hệ riêng.

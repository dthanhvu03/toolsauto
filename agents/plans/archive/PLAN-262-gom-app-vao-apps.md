# PLAN-262 — Gom các app vào `apps/`, đổi tên package ngắn

- Executor: Claude Code (chủ bot giao trực tiếp 23/12: «anh muốn làm mức 3 luôn», chọn «đổi tên ngắn», «làm ngay khi xong»)
- Nhánh: `refactor/apps-layout` (worktree `/home/vu/toolsauto-apps`) — hệ thật chạy từ `/home/vu/toolsauto`, không đụng tới cho tới lúc chuyển.
- Status: In Progress

## Bảng tên

| cũ | mới | package Python |
|---|---|---|
| `app/` | `apps/toolsauto/` | `toolsauto` |
| `cashback_bot/` | `apps/cashback/` | `cashback` |
| `store_bot/` | `apps/store/` | `store` |
| `xe_tet/` | `apps/xe_tet/` | `xe_tet` |
| `web/` | `apps/web/` | Node (Next.js) |
| `frontend/` | `apps/admin/` | Node (Vite) |
| `chrome_extension/` | `apps/chrome_extension/` | — |

`apps/` vào đường dẫn tìm module (pytest `pythonpath`, `PYTHONPATH` trong systemd / pm2, `sys.path` trong script chạy theo đường dẫn).

## Bất biến (không được đổi)

- Dữ liệu ở gốc kho giữ nguyên: `storage/`, `logs/`, `content/`, `data/`, `.env`, `storage/db/config/`. Tên file DB / file trạng thái KHÔNG đổi (kể cả tên có chữ `cashback_bot`).
- Mọi đường dẫn tính theo `__file__` tới gốc kho phải vẫn ra gốc kho — test `tests/test_repo_paths.py` khoá.
- Không đổi hành vi. Không sửa logic.

## Các bước

1. `git mv` thư mục theo bảng.
2. Đổi import và chuỗi tên module (`"app.features…"` trong patch / uvicorn / logger) bằng script có danh sách submodule, không thay chữ `app` tuỳ tiện (FastAPI `app.get`…).
3. Sửa chỗ tính gốc kho theo `__file__` (+1 cấp).
4. Cấu hình: pytest.ini, ruff.toml, .importlinter, alembic, manage.py, mcp_server.py, ecosystem.config.js, deploy/*.service, CI, package.json / tailwind / vite / next.
5. Verify: toàn bộ test 2 venv, ruff, lint-imports, build web + admin, khởi động thử từng dịch vụ trong worktree (không token thật, không mạng).
6. Chuyển: dừng dịch vụ → checkout nhánh ở `/home/vu/toolsauto` → cài unit systemd mới + `pm2 delete/start` theo ecosystem mới → chủ bot restart → kiểm log.

## File không theo git phải chuyển tay lúc chuyển hệ

`git checkout` không mang theo các file này (đọc ở hệ thật 23/12):

| cũ | mới |
|---|---|
| `app/static/icons/*.png` (4 file) | `apps/toolsauto/static/icons/` |
| `web/.next/`, `web/node_modules/`, `web/next-env.d.ts`, `web/tsconfig.tsbuildinfo` | `apps/web/` |
| `frontend/node_modules/` | `apps/admin/` |
| `xe_tet/overlay/dist/`, `xe_tet/overlay/node_modules/`, `xe_tet/tools/osrm_cache.json.gz` | `apps/xe_tet/…` |

Sau khi chuyển, thư mục cũ chỉ còn `__pycache__` → xoá.

## Rollback

`git checkout cursor/store-fatcat-actual-cost` + unit systemd cũ (sao lưu trong `deploy/backup-units-<ngày>/` lúc chuyển) + `pm2 start` lại ecosystem cũ.

## Proof

(ghi khi làm)

### Soát import động sau đổi tên (agent, 23/12)
- `platform_configs.adapter_class` trong DB thật còn `app.features.*` → `workflow_registry._module_path` đổi tiền tố lúc nạp (không sửa DB); 3 migration P037 trả về nguyên bản.
- PYTHONPATH tiến trình con thêm `apps/`: `local_supervisor._spawn`, `account._run_scraper`, `manage._env`, `start.sh`, lệnh dự phòng `cashback/ops_watch` (cả `-m cashback`).
- `build_icons.py` → `apps/admin/node_modules`; `ai_generator.py` chèn `apps/` vào sys.path.
- Test: 5 test cashback đọc file nguồn trỏ `apps/cashback`; studio worker test PYTHONPATH; conftest bật propagate cho logger `toolsauto*`.

### Kết quả test cục bộ (23/12, worktree)
- venv (trừ file bot): 4404 qua; 9 đỏ của lượt đầu đã sửa và chạy lại xanh (34 + 75 qua).
- .venv (cashback/store/bot): 2194 qua. Xe Tết: 280 qua. ruff sạch; lint-imports 4 kept.

### Chuyển hệ (23/12 08:36Z, chủ bot chạy script)
- CI run 51285933708 (67e33397) xanh: 6611 qua.
- Sau chuyển: 6 unit systemd active, NRestarts=0; pm2 Maintenance/Web_Dashboard/Threads_Growth/shopee-mcp online, sao lưu DB chạy OK; /health 200, web :3000 200; crontab đúng đường dẫn mới; log không có ModuleNotFoundError; không thư mục cũ nào còn ở gốc kho.
- Trạng thái: DONE.

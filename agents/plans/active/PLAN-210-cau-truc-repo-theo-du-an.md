# PLAN-210 — Sắp lại repo theo dự án đang chạy

- Executor: Claude Code · Duyệt: chủ bot (10/12: «ok làm 1, 2, 4 đi em»).
- Phạm vi: chỉ tài liệu, báo cáo, code thử nghiệm đã dừng và file lẻ ở gốc repo. Không dời gói đang chạy
  (`cashback_bot/`, `store_bot/`, `app/`, `xe_tet/`): systemd, pm2, import và WIP chưa commit của phiên khác đều trỏ vào vị trí hiện tại.
- Việc 3 (gỡ `app/features` cũ) thuộc PLAN-166, executor backend.

## Việc 1 — `reports/`
`reports/` trộn bốn loại; mỗi loại về đúng chỗ:

| Loại | Trước | Sau |
|---|---|---|
| Tài liệu thiết kế / nghiên cứu Cashbot (44 file `CASHBACK_*`, `AFFIPAD_*`, `SHOPEE_META_*`) | `reports/` | `docs/cashback/` |
| Nghiên cứu nội dung Threads mà `docs/GENZ_VOICE_FOUNDATION_V1.json` dẫn tới | `reports/threads-{content-research,feed,voice-check}-*` | `docs/research/` |
| Code thử nghiệm đã dừng, còn test (first-30k, threads-conversation, threads-genz, threads-shopee, zt-blackfriday, plan177, capcut, ui175) | `reports/<tên>` | `experiments/<tên>` (dời nguyên thư mục; `plan177` → `plan177-shopee-native-quote`) |
| Bằng chứng cũ không ai dùng (ai-caption-audit/repair, customer-agents-20261119, zt-channel-growth, zt-threads-content, branch-audit, unfinished-plans) | `reports/` | gỡ khỏi git |
| Trạng thái Threads Growth đang ghi | `reports/customer-agents/` | GIỮ (code ghi vào đây) |
| Báo cáo ≤ 2 tuần (store-stars, threads-growth-quality, threads-social-editorial) | `reports/` | GIỮ |

Đường dẫn cũ được sửa ở code, test, tài liệu, PLAN/TASK. Không sửa bản chụp `before/`, `baseline/` và báo cáo còn ở `reports/` (bằng chứng giữ nguyên lúc chụp).
Lấy lại bằng chứng đã gỡ: `git checkout <commit này>^ -- reports/<tên>`.

## Việc 2 — gốc repo
- `PROJECT.md`, `TEST_INFRA.md`, `TEST_READY.md` → `docs/` (sửa 3 chú thích trỏ tới).
- `start_tmux.sh`, `stop_tmux.sh`, `setup_pm2.sh`, `smoke.sh` (không ai gọi; `smoke.sh` còn import module đã xoá) → `scripts/legacy/`; ba script đầu đổi `cd` về gốc repo.
- `docker-compose.yml` → `deploy/` (Postgres thật chạy bằng systemd; sửa chú thích `.env.example`).
- Giữ ở gốc: `start.sh` (workflow deploy gọi), `stop.sh`, `start.ps1`, `run_shopee_mcp.sh` (pm2), `manage.py`, `mcp_server.py`, cấu hình công cụ, `CLAUDE.md`, `ANTIGRAVITY.md`.
- Ngoài git: xoá 3 thư mục rỗng `app/features/{facebook,insights,story}` (chỉ còn thư mục con rỗng).

## Việc 4 — bản đồ
- `README.md` viết lại: 5 dự án, chạy bằng gì, cổng, lệnh `ta`, thư mục, hai venv.
- Mới: `cashback_bot/README.md`, `store_bot/README.md`, `experiments/README.md`, `reports/README.md`.
- `docs/TREE.md`: danh sách `app/features` đúng thực tế, bảng file gốc repo.

## Proof (10/12)
- 474 file dời bằng `git mv` (giữ lịch sử).
- Test của code thử nghiệm (10 file) + `test_threads_growth -k keyword`: trước 23 hỏng sẵn, sau đúng 23 hỏng đó; 317 passed như trước. `quote.test.mjs` 5/5.
- `import app.main`, `cashback_bot.service`, `store_bot.site`, `store_bot.api_server` OK; test store/cashback mẫu 20 passed.
- `git grep` đường dẫn cũ (trừ bằng chứng) → 0.

## Còn lại
- `experiments/shopee_conversion_v2/` (ngoài git, 200 KB SQLite của thử nghiệm đã xoá code ở PLAN-165): lệnh xoá bị chặn quyền, chờ chủ bot.

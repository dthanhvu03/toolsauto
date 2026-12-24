# ToolsAuto

Một repo, sáu dự án đang chạy. Bảng dưới là bản đồ: dự án nào nằm ở đâu, chạy bằng gì, khởi động lại thế nào.

Lệnh quản lý chung: **`ta`** (`scripts/ta.sh`). Gõ `ta` để xem trạng thái mọi thứ, `ta restart <nhóm>` để khởi động lại, `ta help` để xem đủ.

## Các dự án đang chạy

| Dự án | Code | Chạy bằng | Cổng / địa chỉ | Khởi động lại |
|---|---|---|---|---|
| **Cashbot**: bot hoàn tiền Shopee/TikTok trên Telegram và Zalo | `apps/cashback/` | systemd `cashback-bot`, `cashback-zalo` (`venv`) | — | `ta restart cashback` |
| **AI Store**: bot bán tài khoản AI và web deal chondogiadung.id.vn | `apps/store/` (web: `apps/store/site/`, Next.js: `apps/web/`) | systemd `store-bot`, `store-api` (`venv`) | 8091, ra ngoài qua Cloudflare tunnel | `ta restart store` |
| **ToolsAuto**: đăng Buffer, quét video viral, Threads Growth, Studio, trang quản trị | `apps/toolsauto/` + `apps/admin/` (React admin) | pm2 `Web_Dashboard`, `Maintenance`, `Threads_Growth`, `Studio_*`, `VieNeu_TTS` (`venv`) | 8000 (web), 8790 (giọng đọc) | `ta restart web` · `maint` · `threads` · `studio` |
| **Xe Tết**: game livestream TikTok | `apps/xe_tet/` | chạy tay (`venv-xetet`) | 8810 (thật), 8811 (thử) | xem `apps/xe_tet/README.md` |
| **TunoShop Sniper**: app Windows canh kho, mua nhanh ở tunoshop.site | `apps/tuno_sniper/` (file `.exe` ngoài git) | mở tay | — | `apps/tuno_sniper/run.sh` |
| **Cầu nối Shopee**: rút link `s.shopee.vn`, mã shop, giá Flash | `scripts/shopee_bridge/` (pm2 gọi `run_shopee_mcp.sh` trong đó) | pm2 `shopee-mcp` (Chrome trên Windows) | 9224 | `ta restart shopee` |

Dịch vụ dùng chung:

| Dịch vụ | Ở đâu | Ghi chú |
|---|---|---|
| 9Router (cổng AI) | `/opt/9router`, pm2 `9Router_Gateway` | 20128; cấu hình chuỗi AI: `storage/db/config/9router_config.json` |
| Postgres | systemd `postgresql@16-main` | DB của ToolsAuto (`DATABASE_URL`); Cashbot/Store dùng SQLite trong `storage/data/` |
| Sao lưu | pm2 `DB_Backup` (03:00), `Bot_DB_Backup` (03:15) | Postgres và SQLite của bot → `storage/data/backups/` |
| Cloudflare tunnel, Tailscale | systemd `cloudflared`, `tailscaled` | tunnel đưa web deal ra internet |

Một môi trường Python cho cả kho: `venv/` (PLAN-263 gộp `.venv/` cũ của Cashbot / AI Store vào). Xe Tết và VieNeu có môi trường riêng ngoài kho (`/home/vu/venv-xetet`, `/home/vu/venv-vieneu`).

## Thư mục

| Thư mục | Chứa gì |
|---|---|
| `apps/` | code các dự án (bảng trên); package Python `toolsauto`, `cashback`, `store`, `xe_tet` — chạy với `PYTHONPATH=apps` (PLAN-262) |
| `scripts/` | công cụ vận hành (`ta.sh`, `start.sh` / `stop.sh` / `start.ps1`, sao lưu, cầu nối Shopee); `scripts/archive/` là script cũ còn được gọi; `scripts/legacy/` là script khởi động kiểu cũ (tmux, setup pm2) giữ để tham khảo |
| `tests/` | pytest cho mọi dự án (`pytest tests/test_cashback_*.py`, `tests/test_store_*.py`…) |
| `deploy/` | file systemd của Cashbot và AI Store, `docker-compose.yml` cũ cho Postgres |
| `alembic/` | migration Postgres của ToolsAuto |
| `agents/` | quy trình làm việc: PLAN, TASK, ADR, handoff (`agents/handoffs/current-status.md`) |
| `docs/` | tài liệu. `docs/cashback/`: thiết kế, điều khoản, nghiên cứu của Cashbot. `docs/research/`: nghiên cứu nội dung Threads. `docs/COMMANDS.md`: sổ tay lệnh. `docs/design/`: bản thiết kế giao diện. `docs/specs/`: đặc tả spec-kit. `docs/reports/`: báo cáo và bằng chứng các đợt làm |
| `experiments/` | code các đợt thử nghiệm đã dừng (agent kéo khách, thử kênh), còn test chạy kèm. Xem `experiments/README.md` |
| `storage/` (ngoài git) | toàn bộ dữ liệu chạy (PLAN-263): `storage/data/` SQLite của Cashbot, AI Store, Threads Growth và các bản sao lưu; `storage/logs/` log; `storage/media/`, `storage/profiles/`; cấu hình chạy `storage/db/config/` |

Cấu hình chạy (JSON, state) luôn để trong `storage/db/config/`, không để ở gốc repo: deploy `git reset --hard` sẽ xoá file lạ ở gốc.

Gốc repo không có `package.json`: CSS của giao diện HTMX build bằng `cd apps/admin && npm run build:css` (cấu hình ở `apps/toolsauto/tailwind.config.js`); soi MCP bằng `npx @modelcontextprotocol/inspector venv/bin/python mcp_server.py` (PLAN-263).

## Đọc tiếp

1. Sổ tay lệnh: [docs/COMMANDS.md](docs/COMMANDS.md)
2. Cấu trúc bên trong `apps/toolsauto/`: [docs/TREE.md](docs/TREE.md)
3. Ranh giới module: [agents/decisions/ADR-007-module-boundary.md](agents/decisions/ADR-007-module-boundary.md)
4. Từng dự án: `apps/cashback/README.md`, `apps/store/README.md`, `apps/xe_tet/README.md`, `apps/toolsauto/features/<tên>/README.md`
5. Cấu hình: [docs/CONFIG.md](docs/CONFIG.md)

## Chạy test

```bash
venv/bin/python -m pytest tests/test_cashback_*.py -q    # Cashbot
venv/bin/python -m pytest tests/test_store_*.py -q       # AI Store + web deal
venv/bin/python -m pytest tests/test_threads_*.py -q      # Threads Growth
```

Test Buffer (`tests/test_buffer_*.py`) gọi API Buffer thật: chỉ chạy khi có guard chặn mạng trong `tests/conftest.py`.

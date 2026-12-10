# PLAN-209 — Dọn rác đợt 2: code không còn ai gọi + rác ngoài git

- Executor: Claude Code · Duyệt: chủ bot (10/12: «đọc repo và dọn dẹp những gì đang bị thừa và rác», chọn cả 4 nhóm).
- Nguyên tắc (như PLAN-165): chỉ xoá thứ đã kiểm không còn import / tiến trình / lệnh nào gọi; phần trong git khôi phục bằng `git revert`.

## Khảo sát (10/12)
| Mục | Còn ai dùng | Quyết định |
|---|---|---|
| 5 file `run_*challenger*` / `run_adversarial_suite.py` ở gốc (kiểm thử phụ đề 20/10) | không | **xoá** |
| `scripts/benchmark_resources.py` (file rỗng) | không | **xoá** |
| `app/utils/human_behavior.py`, `app/core/boost_outcomes.py` | không (tên không xuất hiện ở file nào khác) | **xoá** |
| 32 file `scripts/archive/` (migration SQLite cũ, script kiểm tra FB một lần) | không | **xoá** |
| 8 file `scripts/archive/` còn lại (scrape_insights, scrape_pages, fix_garbage_pages…) | Maintenance / manage.py / panel gọi | GIỮ |
| `cashback_bot/admin_*.py` (20 shim) | 11 còn được nhắc; Cashbot có WIP chưa commit của phiên khác | GIỮ — đợt sau |
| `store_bot/site/ui/build_icons.py`, `scripts/seed_fb_compliance_keywords.py`, `graph_api_spike.py`, `query_jobs.py` | công cụ tay / runbook nhắc | GIỮ |
| `data/backups/cashback-*.sqlite` (59 bản) | `CASHBACK_BACKUP_KEEP=60` — bot cố ý giữ 60 bản | GIỮ |
| `storage/media/studio` (845 MB), `storage/media/xe_tet` (491 MB) | 13 bản ghi `studio_assets`; nhạc anh tải lên + cache giọng đọc | GIỮ (không phải rác) |

## Proof (10/12)
- Ngoài git: xoá file rỗng `dừng` ở gốc, `git worktree prune` (worktree tạm scratchpad), mọi `__pycache__` / `.pytest_cache` (~50 MB, tự sinh lại), 1 file `.mp3.tmp` rỗng trong `storage/media/xe_tet/voice`.
- Trong git: `git rm` 40 file (danh sách ở commit). Kiểm lại từng tên bằng `git grep -w` (trừ .md / reports) → 0 chỗ gọi.

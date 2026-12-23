# Archived one-off scripts

These were moved from `scripts/` root to keep the repo tidy. Prefer:

- **`python manage.py`** — DB migrations, worker status, viral scan/process/clean, `pages scrape`, `insights scrape`, `serve`
- **`PYTHONPATH=<project root>`** — if you run a script here directly:  
  `cd <repo> && PYTHONPATH=. python scripts/archive/<name>.py`

Legacy DB one-off migrations (`database_migration_*.py`, `012_*.py`, …) are kept for history; **new** schema changes use Alembic (`python manage.py db revision -m "..."`).

## `manual_fb_*.py` (chuyển từ `tests/`, PLAN-261)

Script thủ công của luồng đăng Facebook (đã gỡ ở PLAN-166). Chúng mở Chrome THẬT bằng hồ sơ
`content/profiles/facebook_4` và vào facebook.com; `manual_fb_switch_and_post.py` / `manual_fb_direct_publish.py`
đính video và đăng bài nếu hồ sơ đang đăng nhập. Bức tường chặn mạng của `tests/conftest.py` chỉ chặn tiến trình
Python, không chặn trình duyệt — nên không để chúng trong `tests/`.

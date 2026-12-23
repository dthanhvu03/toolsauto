"""Daily backup of the store and Threads Growth SQLite databases (cashback has its own: apps/cashback/backup.py).

Uses the SQLite backup API, so it is safe while the bots are writing (WAL). Each copy is written to a temp file,
checked with `PRAGMA integrity_check`, then renamed into place with mode 0600. Keeps the newest KEEP copies per DB.

    venv/bin/python scripts/backup_bot_dbs.py            # all DBs that exist
    venv/bin/python scripts/backup_bot_dbs.py --keep 14
"""

from __future__ import annotations

import argparse
import logging
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST_ROOT = ROOT / "storage" / "data" / "backups"

# name -> (env var overriding the path, default path)
DATABASES = {
    "store": ("STORE_DB_PATH", "storage/data/store.sqlite"),
    "threads_growth": ("THREADS_GROWTH_DB_PATH", "storage/data/threads_growth.sqlite"),
}
MIN_KEEP = 3

logger = logging.getLogger("backup_bot_dbs")


def _source_path(env_name: str, default: str) -> Path:
    path = Path(os.environ.get(env_name) or default)
    return path if path.is_absolute() else ROOT / path


def _name_pattern(name: str) -> re.Pattern[str]:
    return re.compile(rf"^{re.escape(name)}-\d{{8}}T\d{{6}}Z\.sqlite$")


def backup_one(name: str, source: Path, dest_dir: Path, keep: int, now: datetime) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(dest_dir, 0o700)
    final = dest_dir / f"{name}-{now.strftime('%Y%m%dT%H%M%SZ')}.sqlite"
    tmp = final.with_suffix(".sqlite.tmp")
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)
    try:
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
            dst.execute("PRAGMA journal_mode = DELETE")  # one standalone file, no -wal/-shm beside it
            result = dst.execute("PRAGMA integrity_check").fetchone()
            if not result or result[0] != "ok":
                raise RuntimeError(f"integrity_check failed: {result}")
        finally:
            dst.close()
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    finally:
        src.close()
    os.chmod(tmp, 0o600)
    tmp.replace(final)
    _prune(dest_dir, name, keep, final)
    return final


def _prune(dest_dir: Path, name: str, keep: int, newest: Path) -> None:
    pattern = _name_pattern(name)
    files = sorted(p for p in dest_dir.iterdir() if p.is_file() and pattern.fullmatch(p.name))
    for old in files[: max(0, len(files) - max(MIN_KEEP, keep))]:
        if old != newest:
            old.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--keep", type=int, default=14)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [DBBackup] %(levelname)s %(message)s")
    now = datetime.now(timezone.utc)
    failed = 0
    for name, (env_name, default) in DATABASES.items():
        source = _source_path(env_name, default)
        if not source.is_file():
            logger.warning("%s: không có file %s — bỏ qua", name, source)
            continue
        try:
            path = backup_one(name, source, DEST_ROOT / name, args.keep, now)
            logger.info("%s: ok %s (%s KB)", name, path.name, path.stat().st_size // 1024)
        except Exception as exc:
            failed += 1
            logger.error("%s: backup lỗi %s: %s", name, type(exc).__name__, exc)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

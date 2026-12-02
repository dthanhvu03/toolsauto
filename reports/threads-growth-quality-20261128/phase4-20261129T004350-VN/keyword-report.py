#!/usr/bin/env python3
"""Read-only snapshot of stored Threads Growth post counts; never conversion attribution."""

import argparse
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def summarize(db_path):
    path = Path(db_path).expanduser().resolve(strict=True)
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=10)
    try:
        connection.execute("PRAGMA query_only=ON")
        columns = {row[0] for row in connection.execute("SELECT name FROM pragma_table_info('growth_posts')")}
        if "status" not in columns:
            raise ValueError("growth_posts table with a status column is required")
        have_keyword = "keyword" in columns
        expression = "COALESCE(keyword, '')" if have_keyword else "''"
        rows = connection.execute(
            f"SELECT {expression} AS source_keyword, status, COUNT(*) "
            "FROM growth_posts GROUP BY source_keyword, status ORDER BY source_keyword, status"
        ).fetchall()
        return {
            "observed_at_vn": datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).isoformat(),
            "database_path": str(path),
            "read_only": connection.execute("PRAGMA query_only").fetchone()[0] == 1,
            "keyword_column_present": have_keyword,
            "unit": "stored_growth_posts",
            "scope": "whole_table_snapshot",
            "total_posts": sum(row[2] for row in rows),
            "rows": [{"keyword": row[0], "status": row[1], "posts": row[2]} for row in rows],
            "attribution": {"customers_by_keyword": None, "clicks_by_keyword": None, "orders_by_keyword": None},
            "note": "Counts are stored posts, not customers, clicks or orders. Empty keyword means unknown; no historical backfill.",
        }
    finally:
        connection.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="Explicit existing SQLite database path; opened mode=ro/query_only")
    args = parser.parse_args()
    try:
        result = summarize(args.db)
    except (OSError, sqlite3.Error, ValueError) as exc:
        parser.exit(2, f"Read-only keyword report failed: {type(exc).__name__}: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

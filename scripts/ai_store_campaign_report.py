"""PLAN-260: phễu AI Store theo chiến dịch web (UTM) — chỉ đọc DB bot, không gọi mạng.

    venv/bin/python scripts/ai_store_campaign_report.py [--days 30] [--window 7] [--db storage/data/store.sqlite]

Mỗi chiến dịch: số mã phiên web đã bấm sang bot, khách mở bot, khách có đơn đã giao trong `--window` ngày sau lần mở
đầu, số đơn, doanh thu. Đơn tính cho chiến dịch khách mở GẦN NHẤT trước đơn đó (một đơn chỉ tính một lần).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone

FIELDS = ("utm_source", "utm_medium", "utm_campaign")


def _when(raw: str) -> datetime:
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def report(conn: sqlite3.Connection, days: int = 30, window: int = 7, now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    names: dict[str, tuple[str, ...]] = {}
    for key, value in conn.execute("SELECT key, value FROM state WHERE key >= 'utm:' AND key < 'utm;'"):
        data = json.loads(value)
        names[key[4:]] = tuple(data.get(f, "") for f in FIELDS)
    opens: list[tuple[datetime, int, str, tuple[str, ...]]] = []
    for key, value in conn.execute("SELECT key, value FROM state WHERE key >= 'utm_open:' AND key < 'utm_open;'"):
        _, code, user = key.split(":")
        at = _when(json.loads(value)["at"])
        if at >= since:
            opens.append((at, int(user), code, names.get(code, ("?", "", code))))
    rows: dict[tuple[str, ...], dict] = defaultdict(lambda: {"codes": set(), "users": set(), "buyers": set(),
                                                             "orders": 0, "revenue": 0})
    by_user: dict[int, list[tuple[datetime, tuple[str, ...]]]] = defaultdict(list)
    for at, user, code, name in opens:
        rows[name]["users"].add(user)
        rows[name]["codes"].add(code)
        by_user[user].append((at, name))
    if by_user:
        marks = ",".join("?" * len(by_user))
        for user, created, total in conn.execute(
                f"SELECT user_id, created_at, total FROM orders WHERE status = 'done' AND user_id IN ({marks})",
                tuple(by_user)):
            at = _when(created)
            touches = [t for t in by_user[user] if t[0] <= at <= t[0] + timedelta(days=window)]
            if touches:
                name = max(touches)[1]
                rows[name]["buyers"].add(user)
                rows[name]["orders"] += 1
                rows[name]["revenue"] += int(total)
    out = [{"source": n[0], "medium": n[1], "campaign": n[2], "web_sessions": len(r["codes"]), "bot_opens": len(r["users"]),
            "buyers": len(r["buyers"]), "orders": r["orders"], "revenue": r["revenue"]} for n, r in rows.items()]
    return sorted(out, key=lambda r: (-r["revenue"], -r["bot_opens"], r["campaign"]))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", default="storage/data/store.sqlite")
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--window", type=int, default=7)
    args = parser.parse_args()
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True, timeout=5)
    try:
        rows = report(conn, args.days, args.window)
    finally:
        conn.close()
    if not rows:
        print(f"Chưa có lượt mở bot nào từ link web có UTM trong {args.days} ngày.")
        return
    print(f"{'nguồn / kênh / chiến dịch':<52}{'phiên':>6}{'mở bot':>8}{'người mua':>10}{'đơn':>5}{'doanh thu':>12}")
    for r in rows:
        name = " / ".join(x for x in (r["source"], r["medium"], r["campaign"]) if x)[:50]
        print(f"{name:<52}{r['web_sessions']:>6}{r['bot_opens']:>8}{r['buyers']:>10}{r['orders']:>5}{r['revenue']:>12,}")


if __name__ == "__main__":
    main()

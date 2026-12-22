"""PLAN-260: mã nguồn web (UTM) đi theo link bot AI Store → lượt mở bot → đơn, đọc bằng báo cáo phễu."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from scripts.ai_store_campaign_report import report
from store_bot.api_server import create_app
from store_bot.db import StoreRepository
from store_bot.site.site_api import ai_store_json
from tests.test_store_bot import ADMIN, BUYER, _private, bot, product, repo  # noqa: F401
from tests.test_store_site_ui import _settings

CODE = "uabc123xyz9"
UTM = {"utm_source": "threads", "utm_medium": "reply", "utm_campaign": "ctv-ga-test-2026-12-22"}
SITE = "chondogiadung.id.vn"


def test_save_campaign_keeps_first_and_rejects_bad_input(repo):  # noqa: F811
    assert repo.save_campaign(CODE, {**UTM, "utm_content": "bo qua", "phone": "0901234567"})
    assert not repo.save_campaign(CODE, {"utm_source": "khac"})  # bản đầu giữ nguyên
    saved = repo.campaign(CODE)
    assert {k: saved[k] for k in UTM} == UTM and set(saved) == {*UTM, "at"}
    assert not repo.save_campaign("ctv", UTM) and not repo.save_campaign("uABC123XYZ9", UTM)
    assert not repo.save_campaign("u" + "b" * 10, {"utm_source": "co dau cach"})
    assert not repo.save_campaign("u" + "c" * 10, {"utm_campaign": "thieu-source"})


def test_bot_link_with_code_records_open_and_names_campaign(bot, repo, product):  # noqa: F811
    store, telegram = bot
    repo.save_campaign(CODE, UTM)
    newbie = 900_101
    store.handle_update(_private(newbie, f"/start buy_{product}_{CODE}"))
    store.handle_update(_private(newbie, f"/start buy_{product}_{CODE}"))  # mở lại: một lượt
    store.handle_update(_private(BUYER, f"/start buy_{product}_{CODE}"))  # khách cũ vẫn tính lượt mở
    opens = repo.states_with_prefix(f"utm_open:{CODE}:")
    assert set(opens) == {f"utm_open:{CODE}:{newbie}", f"utm_open:{CODE}:{BUYER}"}
    assert f'"product": {product}' in repo.get_state(f"utm_last:{newbie}")
    assert repo.get_state(f"src:{newbie}") == CODE
    notes = [html for html in telegram.texts_to(ADMIN) if "Người dùng mới" in html]
    assert len(notes) == 1 and "threads / reply / ctv-ga-test-2026-12-22" in notes[0]
    # link không có mã vẫn như cũ
    store.handle_update(_private(newbie + 1, f"/start buy_{product}"))
    assert repo.get_state(f"src:{newbie + 1}") == "kenh" and not repo.states_with_prefix("utm_last:900102")


def test_campaign_endpoint_needs_own_site_and_limits_rate(tmp_path):
    store = StoreRepository(str(tmp_path / "store.sqlite"))
    store.migrate()
    client = TestClient(create_app(_settings(), store, telegram=None), base_url=f"https://{SITE}")
    body = {"code": CODE, **UTM}
    assert client.post("/nguon", json=body).status_code == 403
    headers = {"origin": f"https://{SITE}"}
    first = client.post("/nguon", json=body, headers=headers)
    assert first.status_code == 200 and first.json() == {"ok": True, "saved": True}
    assert first.headers["cache-control"] == "no-store"
    assert client.post("/nguon", json=["x"], headers=headers).status_code == 400
    assert client.post("/nguon", content=b"{" + b" " * 600 + b"}", headers=headers).status_code == 400
    codes = [client.post("/nguon", json=body, headers=headers).status_code for _ in range(30)]
    assert codes[-1] == 429 and store.campaign(CODE)["utm_campaign"] == UTM["utm_campaign"]


def test_report_counts_opens_and_orders_in_window(tmp_path):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE state(key TEXT PRIMARY KEY, value TEXT)")
    conn.execute("CREATE TABLE orders(user_id INTEGER, created_at TEXT, total INTEGER, status TEXT)")
    now = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)
    iso = lambda d: (now - timedelta(days=d)).isoformat()  # noqa: E731
    conn.execute("INSERT INTO state VALUES ('utm:uaaaaaaaaaa', ?)", ('{"utm_source":"threads","utm_medium":"reply",'
                                                                   '"utm_campaign":"a"}',))
    conn.execute("INSERT INTO state VALUES ('utm:ubbbbbbbbbb', ?)", ('{"utm_source":"threads","utm_medium":"reply",'
                                                                   '"utm_campaign":"a"}',))
    for code, user, d in (("uaaaaaaaaaa", 1, 3), ("ubbbbbbbbbb", 2, 2), ("uaaaaaaaaaa", 3, 40)):
        conn.execute("INSERT INTO state VALUES (?, ?)", (f"utm_open:{code}:{user}", f'{{"at":"{iso(d)}"}}'))
    conn.executemany("INSERT INTO orders VALUES (?, ?, ?, ?)", [
        (1, iso(2), 50_000, "done"),    # trong 7 ngày sau lần mở → tính
        (1, iso(4), 9_000, "done"),     # trước lần mở → không tính
        (2, iso(1), 20_000, "failed"),  # đơn lỗi → không tính
        (4, iso(1), 70_000, "done"),    # khách không qua link web
    ])
    rows = report(conn, days=30, window=7, now=now)
    assert rows == [{"source": "threads", "medium": "reply", "campaign": "a", "web_sessions": 2, "bot_opens": 2,
                     "buyers": 1, "orders": 1, "revenue": 50_000}]


def test_ai_store_json_names_each_item_group(repo, product):  # noqa: F811
    """Web gửi GA `item_category` bằng nhóm của món (PLAN-260)."""
    data = ai_store_json(_settings(), repo.list_products())
    items = [(g["key"], i["group"]) for g in data["groups"] for i in g["items"]]
    assert items and all(key == group for key, group in items)

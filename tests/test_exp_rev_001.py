"""PLAN-223 (EXP-REV-001): mã giảm một nguồn, nguồn khách, tra cứu đơn, trang thông tin, API số liệu."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from cashback_bot import attribution, metrics, offers, order_lookup, start_links
from cashback_bot.db import TrackingRepository
from cashback_bot.service import start_source, web_deal_url
from store_bot.api_server import create_app
from store_bot.db import StoreRepository
from store_bot.site import apply_offers
from tests.test_store_site_ui import _settings

NOW = "2026-12-10T03:00:00Z"
TOKEN = "t" * 40
SITE = "chondogiadung.id.vn"


@pytest.fixture
def db(tmp_path):
    repo = TrackingRepository(str(tmp_path / "cashback.sqlite"))
    repo.migrate()
    with repo.connect() as conn:
        attribution.ensure_schema(conn)
        order_lookup.ensure_schema(conn)
    for uid in (1, 2):
        repo.upsert_user(uid, f"bimat{uid}")
    return repo


def _link(conn, link_id, uid, sub="AbCd1234"):
    conn.execute("INSERT INTO link_requests (id, telegram_user_id, sub_id, original_url, product_name, link_status, created_at) "
                 "VALUES (?, ?, ?, 'x', 'Nồi cơm', 'created', ?)", (link_id, uid, sub, NOW))


def _order(conn, link_id, uid, cid="c1", status="COMPLETED", validation="PENDING", entry="pending"):
    conn.execute("INSERT INTO shopee_conversions (conversion_id, order_sn, order_status, validation_status, matched_link_id, "
                 "telegram_user_id, purchase_time, net_commission_vnd, created_at, updated_at) "
                 "VALUES (?, 'SN1', ?, ?, ?, ?, ?, 5000, ?, ?)", (cid, status, validation, link_id, uid, NOW, NOW, NOW))
    conn.execute("INSERT INTO cashback_entries (conversion_id, telegram_user_id, link_id, commission_vnd, cashback_vnd, status, "
                 "created_at, updated_at) VALUES (?, ?, ?, 5000, 3000, ?, ?, ?)", (cid, uid, link_id, entry, NOW, NOW))


def _client(tmp_path, db, **extra):
    settings = replace(_settings(), deals_db_path=str(db.path), **extra)
    repo = StoreRepository(str(tmp_path / "store.sqlite"))
    repo.migrate()
    return TestClient(create_app(settings, repo, telegram=None),
                      base_url=f"https://{SITE}", follow_redirects=False)


# --- Mã giảm ---------------------------------------------------------------------------------------

def test_offers_fall_back_on_bad_config(tmp_path):
    path = tmp_path / "offers.json"
    assert offers.load(path) == offers.DEFAULTS
    path.write_text(json.dumps({"fb": {"percent": 20, "cap_vnd": 200_000}, "ig": {"percent": "22"}}))
    found = offers.load(path)
    assert found["fb"].percent == 20 and found["fb"].cap_text == "tối đa 200.000đ" and found["ig"] == offers.DEFAULTS["ig"]


def test_every_page_shows_the_configured_offer(tmp_path, db, monkeypatch):
    monkeypatch.setitem(offers.CURRENT, "fb", offers.Offer("fb", "Facebook", 31))
    assert apply_offers('<b data-offer="fb">24%</b>') == '<b data-offer="fb">31%</b>'
    client = _client(tmp_path, db)
    for path in ("/", "/ma-giam-gia", "/tiktok"):
        page = client.get(path).text
        assert 'data-offer="fb">31%<' in page and 'data-offer="fb">24%' not in page


# --- Nguồn khách -----------------------------------------------------------------------------------

def test_start_code_carries_source_and_still_opens_the_product():
    text, token = attribution.split_start("/start w_12_345__tod_c12")
    assert token == "tod_c12" and web_deal_url(text) == "https://shopee.vn/product/12/345"
    assert attribution.split_start("/start l_v_ab-C1__al")[0] == "/start l_v_ab-C1"
    for same in ("/start w_12_345", "/start ref_ABC", "xin chào", "/start __tod", "/start web__Tệ"):
        assert attribution.split_start(same) == (same, None)
    assert start_source("/start tod_c12") == "tod_c12" and start_source("/start hotro") == "web"
    longest = f"w_{'9' * 12}_{'9' * 15}__snt40_{'c' * 16}"
    assert len(longest) <= attribution.MAX_START


def test_first_touch_never_changes_and_links_copy_both(db):
    with db.connect() as conn:
        attribution.record(conn, 1, "tod_a", NOW)
        _link(conn, 1, 1)
        attribution.record(conn, 1, "al_b", NOW)
        _link(conn, 2, 1, "AbCd1235")
        _link(conn, 3, 2, "AbCd1236")  # khách không rõ nguồn: không có dòng, không lỗi
        assert [tuple(r) for r in conn.execute("SELECT link_id, first_code, last_code FROM link_attribution")] == [
            (1, "tod_a", "tod_a"), (2, "tod_a", "al_b")]
        attribution.ensure_schema(conn)  # chạy lại không đổi gì
        conn.execute(attribution.DISABLE_SQL)
        _link(conn, 4, 1, "AbCd1237")
        assert conn.execute("SELECT COUNT(*) FROM link_attribution").fetchone()[0] == 2
    assert attribution.describe("tod_a") == ("Tin Ở Đây", "a")
    assert attribution.describe("canva") == ("canva", "") and attribution.describe(None) == ("unattributed", "")


def test_existing_source_becomes_first_touch(db):
    db.set_state("src:2", "threads_cb_tier")
    with db.connect() as conn:
        attribution.ensure_schema(conn)
        assert conn.execute("SELECT first_code FROM user_attribution WHERE telegram_user_id = 2").fetchone()[0] == "threads_cb_tier"


# --- Tra cứu ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("order,validation,entry,key", [
    ("PENDING", "PENDING", "pending", "recorded"), ("COMPLETED", "PENDING", "holding", "waiting"),
    ("COMPLETED", "APPROVED", "holding", "approved"),
    ("CANCEL", "REJECTED", "cancelled", "cancelled"), ("COMPLETED", "FRAUD", "cancelled", "lost")])
def test_lookup_statuses(db, order, validation, entry, key):
    with db.connect() as conn:
        _link(conn, 1, 1)
        code = order_lookup.code_for(conn, 1, 1, NOW)
        assert order_lookup.lookup(conn, code)[0].status.key == "created"
        conn.execute("INSERT INTO shopee_clicks VALUES ('k', 'AbCd1234', ?, NULL, ?)", (NOW, NOW))
        assert order_lookup.lookup(conn, order_lookup.pretty(code).lower())[0].status.key == "clicked"
        _order(conn, 1, 1, status=order, validation=validation, entry=entry)
        assert order_lookup.lookup(conn, code)[0].status.key == key


def test_wallet_and_withdrawn_rows():
    # Sổ ví có khoá chứng từ nên không chèn tay dòng «available» vào DB; kiểm thẳng hàm đọc dòng.
    row = ("COMPLETED", "PENDING", "SETTLED", NOW, None, "available", 3000, NOW, None)
    assert order_lookup._order("x", row).status.key == "wallet"
    paid = order_lookup._order("x", (*row[:-1], "2026-12-11T00:00:00Z"))
    assert paid.status.key == "withdrawn" and paid.updated_at == "2026-12-11T00:00:00Z" and paid.cashback_vnd == 3000


def test_lookup_code_only_for_the_owner(db):
    with db.connect() as conn:
        _link(conn, 1, 1)
        assert order_lookup.code_for(conn, 2, 1, NOW) is None
        code = order_lookup.code_for(conn, 1, 1, NOW)
        assert code == order_lookup.code_for(conn, 1, 1, NOW)
        assert order_lookup.lookup(conn, "AbCd1234") == order_lookup.lookup(conn, "SN1") == []
        assert order_lookup.recent(conn, 2, NOW) == []


def test_lookup_endpoint_hides_identity_and_limits_rate(tmp_path, db):
    with db.connect() as conn:
        _link(conn, 1, 1)
        _order(conn, 1, 1)
        code = order_lookup.code_for(conn, 1, 1, NOW)
    client, headers = _client(tmp_path, db), {"origin": f"https://{SITE}"}
    assert client.post("/tra-cuu", json={"code": code}).status_code == 403
    found = client.post("/tra-cuu", json={"code": code}, headers=headers)
    assert found.status_code == 200 and found.headers["cache-control"] == "no-store"
    assert found.json()["orders"][0]["key"] == "waiting" and "start=hotro" in found.json()["support"]
    for secret in ("bimat1", "SN1", "AbCd1234", "c1"):
        assert secret not in found.text
    assert client.post("/tra-cuu", json=["x"], headers=headers).status_code == 400
    codes = [client.post("/tra-cuu", json={"code": "A" * 12}, headers=headers).status_code for _ in range(10)]
    assert codes[0] == 404 and codes[-1] == 429


# --- Trang và link sâu -----------------------------------------------------------------------------

def test_deep_links_open_and_have_one_address(tmp_path, db):
    client = _client(tmp_path, db)
    for path in ("/ma-giam-gia", "/hoan-tien", "/tin-cay", "/tra-cuu", "/flash-sale", "/tiktok", "/tet", "/ai-store"):
        page = client.get(path)
        assert page.status_code == 200, path
        moved = client.get(path + "/?utm_source=tod")
        assert moved.status_code == 301 and moved.headers["location"] == path + "?utm_source=tod"
        if path != "/ai-store":
            assert f'<link rel="canonical" href="https://{SITE}{path}">' in page.text and 'href="/ma-giam-gia"' in page.text
    www = client.get("/ma-giam-gia?x=1", headers={"host": f"www.{SITE}"})
    assert www.status_code == 301 and www.headers["location"] == f"https://{SITE}/ma-giam-gia?x=1"
    assert f"https://{SITE}/hoan-tien</loc>" in client.get("/sitemap.xml").text
    assert "sitemap.xml" in client.get("/robots.txt").text


def test_pages_warn_and_do_not_promise(tmp_path, db):
    client = _client(tmp_path, db)
    assert "Đơn này không được hoàn tiền" in client.get("/ma-giam-gia").text
    assert "không phải cam kết" in client.get("/hoan-tien").text
    trust = client.get("/tin-cay").text
    assert "Chưa đọc được số liệu chi trả" in trust and "Đơn vị vận hành" not in trust
    shown = _client(tmp_path, db, site_operator="<b>Cửa hàng</b>").get("/tin-cay").text
    assert "Đơn vị vận hành" in shown and "<b>Cửa hàng</b></b>" not in shown


def test_trust_page_shows_customers_not_the_paid_total(tmp_path, db, monkeypatch):
    from store_bot import api_server
    from store_bot.site.proof import Trust
    paid = Trust(2, 2, datetime(2026, 12, 5, tzinfo=timezone.utc), 300, 420)
    monkeypatch.setattr(api_server, "read_trust", lambda path: paid)
    facts = _client(tmp_path, db).get("/tin-cay").text.split("Số liệu chi trả")[1].split("Tiền hoàn từ đâu")[0]
    assert "Đã chuyển tiền hoàn cho <b>2</b> khách, qua 2 lần rút" in facts
    assert "đ</b>" not in facts


# --- API số liệu -----------------------------------------------------------------------------------

def test_metrics_rows_follow_the_link_source(db):
    with db.connect() as conn:
        attribution.record(conn, 1, "tod_a", NOW)
        _link(conn, 1, 1)
        _order(conn, 1, 1)
        _link(conn, 2, 2, "AbCd1235")
        _order(conn, 2, 2, "c2", "CANCEL", "REJECTED", "cancelled")
    data = metrics.report(db.path, 30, datetime(2026, 12, 15, tzinfo=timezone.utc), shown={"users": 9, "links": 2, "orders": 1, "paid_users": 0})
    orders = {(r["source"], r["campaign"], r["status"]): r["orders"] for r in data["rows"] if r["orders"]}
    assert orders == {("Tin Ở Đây", "a", "waiting"): 1, ("unattributed", "", "cancelled"): 1}
    assert data["totals"]["links"] == 2 and data["totals"]["orders"] == 1
    assert data["public_mismatch"] == {"users": {"web": 9, "source": 2}}
    assert "bimat" not in json.dumps(data) and metrics.to_csv(data).startswith("day,platform,source")


def test_metrics_api_needs_its_key(tmp_path, db):
    host = {"host": "api.example"}
    assert _client(tmp_path, db).get("/api/v1/metrics", headers=host).status_code == 404
    client = _client(tmp_path, db, metrics_token=TOKEN)
    assert client.get("/api/v1/metrics", headers=host).status_code == 401
    good = {**host, "authorization": f"Bearer {TOKEN}"}
    assert client.get("/api/v1/metrics", headers=good).json()["totals"]["users"] == 2
    assert client.get("/api/v1/metrics?format=csv", headers=good).headers["content-type"].startswith("text/csv")
    assert client.get("/api/v1/metrics", headers={"authorization": f"Bearer {TOKEN}"}).status_code == 404  # không mở trên web


def test_browser_templates_announce_source_support():
    assert start_links.templates("https://t.me/b")["src"] == len(attribution.SEP) == 2

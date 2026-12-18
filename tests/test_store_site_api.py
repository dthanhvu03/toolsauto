"""PLAN-234 giai đoạn 1: JSON chỉ đọc cho web Next.js. Không lộ giá vốn, nguồn hàng, số tồn, tổng tiền đã trả."""

from fastapi.testclient import TestClient

from store_bot.site.site_api import slugify
from tests.test_store_site_ai_store import _client as _store_client
from tests.test_store_site_deals import _client, _db, _raw


def test_slugify_vietnamese():
    assert slugify("Nồi chiên không dầu Đa năng 5L!") == "noi-chien-khong-dau-da-nang-5l"
    assert slugify("!!!") == "mon"
    assert len(slugify("a " * 100)) <= 80


def test_home_json_deals_links_and_proof(tmp_path):
    pool = {"1": _raw(1, price=50_000, usual=100_000), "2": _raw(2, cashback=9_000), "3": _raw(3, cashback=99_000_000)}
    client = _client(tmp_path, _db(tmp_path, pool))
    data = client.get("/api/site/home").json()
    deals = data["deals"]
    assert [d["id"] for d in deals] == [3, 2, 1], "hoàn nhiều nhất trước như trang chủ"
    first = deals[1]
    assert first["buy_url"] == "https://s.shopee.vn/3LSzJjIEFB", "mua thẳng = link affiliate rút gọn của shop"
    assert "start=" in first["cashback_url"] or first["cashback_url"] == ""
    assert first["slug"].endswith("-2") and first["drop"] > 0
    assert next(d for d in deals if d["id"] == 3)["cashback"] == 0, "hoàn lớn hơn giá thì không hiện"
    assert data["categories"] and data["categories"][0]["count"] >= 1
    assert "paid_amount" not in str(data) and "total_paid" not in str(data)


def test_ai_store_json_hides_cost_and_stock(tmp_path):
    client, repo = _store_client(tmp_path)
    gpt = repo.add_product("Chat GPT Plus <28D> BHF", 184_000, "Tài khoản cấp sẵn")
    repo.add_stock(gpt, ["a|b", "c|d"])
    page = repo.add_product("Page Facebook bật kiếm tiền", 1_600_000)
    repo.update_product(page, contact_only=True, shop_cost=1_000_000)
    hidden = repo.add_product("Món đang ẩn", 9_000)
    repo.update_product(hidden, active=False)
    data = TestClient(client.app).get("/api/site/ai-store").json()
    items = {i["id"]: i for g in data["groups"] for i in g["items"]}
    assert items[gpt]["state"] == "in" and items[gpt]["price"] == 184_000
    assert items[gpt]["bot_url"] == f"https://t.me/aipass_shop_bot?start=buy_{gpt}"
    assert items[page]["state"] == "ask" and hidden not in items
    text = str(data)
    assert "1000000" not in text and "shop_cost" not in text and "stock" not in text and "supplier" not in text


def test_deal_json_found_related_and_missing(tmp_path):
    pool = {"1": _raw(1), "2": _raw(2, cashback=9_000), "3": _raw(3, cat="dep")}
    client = _client(tmp_path, _db(tmp_path, pool))
    data = client.get("/api/site/deal/2").json()
    assert data["deal"]["id"] == 2 and data["category"]["key"] == "nha" and data["category"]["slug"]
    assert [d["id"] for d in data["related"]] == [1], "chỉ món cùng nhóm, không lặp lại chính món"
    assert data["review"] is None and data["voucher"] is None, "chưa có trong đệm thì không bịa"
    assert client.get("/api/site/deal/999").status_code == 404


def test_info_json_has_statuses_and_no_secrets(tmp_path):
    client = _client(tmp_path, _db(tmp_path, {}))
    data = client.get("/api/site/info").json()
    assert data["statuses"] and data["wait"] and data["not_promise"] and data["min_withdraw"] > 0
    assert "sepay-secret" not in str(data)
    home = client.get("/api/site/home").json()
    assert all("slug" in c for c in home["categories"])


def test_flash_json_hides_addlivetag_numbers_and_pages(tmp_path):
    from tests.test_store_site_flash import NOW, ROWS, SOON, _client as _flash_client
    from store_bot.site.flash import FlashSource

    client = _flash_client(tmp_path, FlashSource(lambda: ROWS, now=lambda: NOW, background=False))
    data = client.get("/api/site/flash").json()
    assert data["slot"]["live"] and data["total"] >= 2 and data["slots"]
    first = data["items"][0]
    assert first["quote"] is None and "price" not in first and "percent" not in first, "không lộ giá AddLiveTag"
    assert "WEBFLASH" in first["buy_url"] or "shopee.vn" in first["buy_url"]
    assert first["remind_url"] == "", "khung đang diễn ra không có nút nhắc"
    soon = client.get(f"/api/site/flash?slot={SOON}").json()
    assert soon["slot"]["live"] is False and soon["items"][0]["remind_url"].startswith("https://t.me/")
    assert len(client.get("/api/site/flash?limit=1").json()["items"]) == 1


def test_tiktok_and_tet_json_empty_sources(tmp_path):
    client = _client(tmp_path, _db(tmp_path, {}))
    tiktok = client.get("/api/site/tiktok").json()
    assert tiktok["items"] == [] and tiktok["categories"] == []
    tet = client.get("/api/site/tet").json()
    assert "items" in tet and isinstance(tet["categories"], list)

"""PLAN-233: /ai-store hiện món AI Store đọc từ DB bot: giá lẻ, còn / hết hàng, nút mua trong bot. Không lộ vốn, nguồn."""

from fastapi.testclient import TestClient

from store.api_server import create_app
from store.config import Settings
from store.db import StoreRepository
from tests.test_store_site_deals import HOST


def _client(tmp_path):
    repo = StoreRepository(str(tmp_path / "store.sqlite"))
    repo.migrate()
    settings = Settings(bot_token="t", admin_ids=frozenset({1}), api_public_url="https://api.example.com",
                        bot_username="aipass_shop_bot", deals_db_path=str(tmp_path / "none.sqlite"))
    return TestClient(create_app(settings, repo, telegram=None)), repo


def test_catalog_shows_price_stock_and_bot_link(tmp_path):
    client, repo = _client(tmp_path)
    gpt = repo.add_product("Chat GPT Plus <28D> BHF", 184_000, "Tài khoản cấp sẵn\nĐổi pass ngay")
    repo.add_stock(gpt, ["a|b", "c|d"])
    repo.add_product("Link Gemini Pro 18 tháng", 21_000)
    page = repo.add_product("Page Facebook bật kiếm tiền", 1_600_000)
    repo.update_product(page, contact_only=True, shop_cost=1_000_000)
    hidden = repo.add_product("Món đang ẩn", 9_000)
    repo.update_product(hidden, active=False)
    html = client.get("/ai-store", headers=HOST).text
    assert "Chat GPT Plus &lt;28D&gt; BHF" in html and "184.000đ" in html and "Còn hàng" in html
    assert "Hết hàng" in html and "Hỏi shop còn hàng" in html and "1.600.000đ" in html
    assert f"https://t.me/aipass_shop_bot?start=buy_{gpt}" in html and f"start=buy_{page}" in html
    assert "Món đang ẩn" not in html and "1.000.000đ" not in html, "không lộ món ẩn, giá gốc"
    assert 'id="nhom-gpt"' in html and 'id="nhom-facebook"' in html
    assert html.index('id="nhom-gpt"') < html.index('id="nhom-gemini"'), "nhóm theo thứ tự trong bot"
    schema = html.split("application/ld+json", 1)[1].split("</script>", 1)[0]
    assert "Chat GPT Plus" in schema and "Link Gemini" not in schema
    assert '"Product"' not in schema, "trang này không có ảnh món: không khai Product (PLAN-276)"
    assert 'href="/ai-store" aria-current="page"' in html


def test_empty_shop_and_script_in_name_are_safe(tmp_path):
    client, repo = _client(tmp_path)
    assert "Shop đang cập nhật món" in client.get("/ai-store", headers=HOST).text
    repo.add_product("</script><script>alert(1)</script>", 5_000)
    html = TestClient(client.app).get("/ai-store", headers=HOST).text
    assert "<script>alert(1)" not in html

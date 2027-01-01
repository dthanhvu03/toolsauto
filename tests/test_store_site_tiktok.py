"""PLAN-205 §9: trang TikTok Shop (RioHub) và khung app dùng chung. Không gọi mạng: hàm tìm được tiêm."""

from __future__ import annotations

import json

from unittest import mock

from fastapi.testclient import TestClient

from cashback.deals import CATEGORIES as KEYWORDS
from cashback.riohub_client import RioHubError
from cashback.service import start_source, web_deal_url
from store.api_server import create_app
from store.config import Settings, load_settings
from store.db import StoreRepository
from store.site import tiktok_html
from store.site.tiktok import (KEYWORDS_PER_CAT, LINK_TTL, SUB_ID, RioHubSearch, TikTokFeed, TikTokLinks,
                                    TikTokSource, pick)

HOST = {"Host": "chondogiadung.id.vn"}
IMG = "https://p16-oec-sg.ibyteimg.com/tos-alisg-i/abc~tplv-resize-jpeg:800:800.jpeg?x=1"


def _product(pid: str, sold: int = 500, score: str = "4.8", stock: int | None = 10, **extra) -> dict:
    row = {"id": pid, "title": f"[HOT] Nồi chiên {pid}", "main_image_url": IMG,
           "price": {"floor_price": "89999", "ceiling_price": "120000", "currency": "VND"},
           "market_performance": {"historical_sold_quantity": sold}, "review": {"count": 69, "overall_score": score},
           "shop": {"name": "Shop A", "rating": "4.3"}, "commission": {"amount": "9000", "rate": 1000}}
    if stock is not None:
        row["stock"] = {"quantity": stock}
    row.update(extra)
    return row


FOUND = {"nha": [_product("1001", sold=900), _product("1002", sold=10), _product("1003", score="4.1"),
                 _product("1004", stock=0), _product("1005", main_image_url="https://evil.example/x.jpg"),
                 _product("abc"), _product("1006", sold=2000, stock=None)],
         "be": [_product("1001", sold=900), _product("2001", sold=300, title="<b>Bỉm</b>")]}


def _settings(**extra) -> Settings:
    return Settings(bot_token="t", admin_ids=frozenset({1}), deals_db_path="/nonexistent.sqlite", **extra)


def test_pick_keeps_best_sellers_with_good_reviews_in_stock():
    items = pick(FOUND)
    assert [i.product_id for i in items] == ["1006", "1001", "2001"], "bán chạy trước, trùng món bỏ"
    first = items[1]
    assert first.cat == "nha" and first.name == "Nồi chiên 1001" and first.price == 89_999 and first.ceiling == 120_000


def test_tiktok_page_invites_cashbot_and_escapes_names():
    feed = TikTokFeed(pick(FOUND), 1_796_706_000.0)
    page = tiktok_html(_settings(), feed, "be")
    assert 'class="btn main via-bot" href="https://t.me/zt_shopee_bot?start=tt_2001"' in page and "<span>Mua ngay, không hoàn</span>" in page
    assert "<b>Bỉm</b>" not in page and "&lt;b&gt;Bỉm&lt;/b&gt;" in page
    assert page.count(" hidden>") >= 2, "chip «Mẹ & Bé»: món danh mục khác ẩn"
    assert "<small>từ </small>89.999đ" in page and "Đã bán 2.000" in page
    assert 'class="tabbar"' in page and 'href="/tiktok" aria-current="page"' in page


def test_tiktok_route_and_cache_file(tmp_path):
    cache = tmp_path / "tiktok.json"
    source = TikTokSource(lambda: FOUND, cache_path=cache, clock=lambda: 1_796_706_000.0, background=False)
    repo = StoreRepository(str(tmp_path / "store.sqlite"))
    repo.migrate()
    client = TestClient(create_app(_settings(), repo, telegram=None, tiktok=source))
    page = client.get("/tiktok?cat=lạ", headers=HOST)
    assert page.status_code == 200 and "start=tt_1006" in page.text and "x-frame-options" in page.headers
    # Khởi động lại (không có hàm tìm) vẫn đọc được tệp đệm.
    again = TikTokSource(None, cache_path=cache)
    assert [i.product_id for i in again.feed().items] == ["1006", "1001", "2001"]


def test_tiktok_scan_error_keeps_old_list(tmp_path):
    moment = [1_796_706_000.0]
    calls = []

    def search():
        calls.append(1)
        if len(calls) > 1:
            raise ValueError("bad json")
        return FOUND

    source = TikTokSource(search, cache_path=None, clock=lambda: moment[0], background=False)
    assert len(source.feed().items) == 3
    moment[0] += 7 * 3600
    assert len(source.feed().items) == 3 and len(calls) == 2


def test_tiktok_page_without_source_says_updating(tmp_path):
    repo = StoreRepository(str(tmp_path / "store.sqlite"))
    repo.migrate()
    page = TestClient(create_app(_settings(), repo, telegram=None)).get("/tiktok", headers=HOST)
    assert page.status_code == 200 and "Đang cập nhật danh sách" in page.text and 'id="nothing">' in page.text


def test_cashbot_opens_tiktok_product_from_web():
    assert web_deal_url("/start tt_1736898435618276842") == "https://shop.tiktok.com/view/product/1736898435618276842"
    assert start_source("/start tt_1736898435618276842") == "web"
    assert web_deal_url("/start tt_12") is None


def test_settings_read_riohub_key():
    base = {"STORE_BOT_TOKEN": "t", "STORE_ADMIN_IDS": "1"}
    s = load_settings(environ={**base, "RIOHUB_API_KEY": " k ", "RIOHUB_CREATOR_USERNAME": "me"})
    assert (s.riohub_api_key, s.riohub_creator) == ("k", "me")


def test_search_goes_through_bot_riohub_client():
    """PLAN-206 mục 5: web tìm sản phẩm qua RioHubClient của bot (đổi máy chủ dự phòng, chờ khi bị giới hạn)."""
    calls = []

    def fake_request(method, url, headers=None, params=None, json=None, timeout=None):
        calls.append((method, url, params))
        return mock.Mock(status_code=200, json=lambda: {"products": [{"id": "1"}, "lạ"]})

    with mock.patch("cashback.riohub_client.requests.request", side_effect=fake_request):
        found = RioHubSearch("key", "creator", sleep=lambda _s: None)()
    assert set(found) == set(KEYWORDS) and found["nu"] == [{"id": "1"}] * KEYWORDS_PER_CAT
    method, url, params = calls[0]
    assert method == "GET" and url.endswith("/partner/tiktok/affiliate/products/search")
    assert params == {"creator_username": "creator", "keyword": KEYWORDS["nu"][1][0]}


def test_riohub_error_keeps_previous_feed():
    source = TikTokSource(lambda: (_ for _ in ()).throw(RioHubError("rate_limited")), cache_path=None, background=False)
    assert source.feed().items == ()


AFF = "https://vt.tokopedia.com/t/ZSaff1/"


def test_card_has_buy_now_through_our_redirect():
    page = tiktok_html(_settings(), TikTokFeed(pick(FOUND), 1_796_706_000.0), "")
    assert 'class="direct" href="/tiktok/mua/1006"' in page and "Mua thẳng, không hoàn" not in page
    assert 'data-bot data-link="https://shop.tiktok.com/view/product/1006"' in page, "chọn Zalo: chép link món"
    assert 'rel="nofollow sponsored noopener"' in page


def test_card_rating_opens_sheet_from_saved_score_and_count():
    """Thẻ TikTok mở cùng bảng đánh giá (PLAN-213); RioHub chỉ có điểm + tổng số, ruột dựng sẵn, không gọi máy chủ."""
    item = pick(FOUND)[0]
    page = tiktok_html(_settings(), TikTokFeed((item,), 1_796_706_000.0), "")
    score = f"{item.score:.1f}".replace(".", ",")
    assert '<button class="rv-open" type="button" aria-haspopup="dialog">' in page and f"<b>{score}</b>" in page
    pre = page[page.index('<template class="rv-pre">'):]
    pre = pre[:pre.index("</template>")]
    assert f'<p class="rv-big">{score}' in pre and "Xem tất cả đánh giá trên TikTok" in pre
    assert f'href="/tiktok/mua/{item.product_id}"' in pre


def test_links_cached_until_ttl_and_survive_restart(tmp_path):
    cache = tmp_path / "links.json"
    moment = [1_796_706_000.0]
    made = []

    def create(pid):
        made.append(pid)
        return AFF + str(len(made))

    links = TikTokLinks(create, cache_path=cache, clock=lambda: moment[0])
    assert links.get("1006") == AFF + "1" and links.get("1006") == AFF + "1" and made == ["1006"]
    assert json.loads(cache.read_text())["1006"][0] == AFF + "1"
    again = TikTokLinks(create, cache_path=cache, clock=lambda: moment[0])
    assert again.get("1006") == AFF + "1" and made == ["1006"], "restart không tạo lại"
    moment[0] += LINK_TTL + 1
    assert again.get("1006") == AFF + "2"


def test_links_fall_back_to_plain_product_page():
    def broken(pid):
        raise RioHubError("upstream")

    plain = "https://shop.tiktok.com/view/product/1006"
    assert TikTokLinks(broken, cache_path=None).get("1006") == plain
    assert TikTokLinks(lambda pid: "javascript:alert(1)", cache_path=None).get("1006") == plain
    assert TikTokLinks(None, cache_path=None).get("1006") == plain


def test_from_keys_uses_web_sub_id():
    with mock.patch("store.site.tiktok.RioHubClient") as client:
        client.return_value.create_link.return_value = AFF
        assert TikTokLinks.from_keys("k", "c", cache_path=None).get("1006") == AFF
    client.return_value.create_link.assert_called_with("1006", SUB_ID)
    assert SUB_ID == "WEBTIKTOK"


def test_buy_route_redirects_listed_and_pasted_products(tmp_path):
    source = TikTokSource(lambda: FOUND, cache_path=None, clock=lambda: 1_796_706_000.0, background=False)
    links = TikTokLinks(lambda pid: AFF + pid, cache_path=None)
    repo = StoreRepository(str(tmp_path / "store.sqlite"))
    repo.migrate()
    client = TestClient(create_app(_settings(), repo, telegram=None, tiktok=source, buy_links=links))
    hit = client.get("/tiktok/mua/1006", headers=HOST, follow_redirects=False)
    assert hit.status_code == 302 and hit.headers["location"] == AFF + "1006"
    assert hit.headers["cache-control"] == "no-store"
    assert client.get("/tiktok/mua/9999999", headers=HOST, follow_redirects=False).status_code == 404
    pasted = client.get("/tiktok/mua/1732000000000000001", headers=HOST, follow_redirects=False)
    assert pasted.status_code == 302 and pasted.headers["location"] == AFF + "1732000000000000001", "món khách tự dán"


def test_unlisted_links_have_a_daily_limit_and_old_ones_are_dropped(tmp_path, monkeypatch):
    monkeypatch.setattr("store.site.tiktok.UNLISTED_PER_DAY", 2)
    moment, cache = [1_796_706_000.0], tmp_path / "links.json"
    links = TikTokLinks(lambda pid: AFF + pid, cache_path=cache, clock=lambda: moment[0])
    assert [links.get(p, False).startswith(AFF) for p in ("1000000001", "1000000002", "1000000003")] == [True, True, False]
    assert links.get("1000000001", False).startswith(AFF) and links.get("1006").startswith(AFF), "link đã có và món đang bày không tính"
    moment[0] += LINK_TTL + 1
    assert links.get("1000000003", False).startswith(AFF) and list(json.loads(cache.read_text())) == ["1000000003"]


def test_cache_without_commission_is_rescanned(tmp_path):
    cache = tmp_path / "tiktok.json"
    TikTokSource(lambda: FOUND, cache_path=cache, clock=lambda: 1_796_706_000.0, background=False).feed()
    data = json.loads(cache.read_text())
    for row in data["items"]:
        row.pop("commission", None)
    cache.write_text(json.dumps(data))
    calls = []
    source = TikTokSource(lambda: calls.append(1) or FOUND, cache_path=cache, clock=lambda: 1_796_706_100.0,
                          background=False)
    source.feed()
    assert calls == [1], "tệp đệm cũ thiếu hoa hồng phải quét lại ngay"

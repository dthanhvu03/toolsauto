"""PLAN-238: ô tìm kiếm web — AddLiveTag Market Search + giá hôm nay (nguồn giả, không gọi mạng)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from cashback_bot.price_watch import PriceStats
from cashback_bot.web_channel import WebConfig, WebStore, create_app
from tests.test_cashback_bot import NOW, FakeClient, payload, service
from tests.test_cashback_web_channel import BOT_TOKEN, SECRET, _google

H = {"x-web-secret": SECRET, "x-client-ip": "1.2.3.4"}
IMG = "https://down-vn.img.susercontent.com/file/abc"


class FakeMarket:
    def __init__(self):
        self.calls = []

    def top(self, keyword, limit=30):
        self.calls.append(keyword)
        return [{"itemId": 11, "shopId": 1, "productName": "Nồi chiên không dầu 5L", "rating": 4.8, "sold30d": 900,
                 "imageUrl": IMG, "shopName": "Shop A"},
                {"itemId": 12, "shopId": 2, "productName": "Nồi chiên ít bán", "rating": 4.9, "sold30d": 3, "imageUrl": IMG},
                {"itemId": 13, "shopId": 3, "productName": "Nồi chiên hết hàng", "rating": 4.9, "sold30d": 500, "imageUrl": IMG}]


class FakeHistory:
    def stats(self, ids, days=30):
        return {11: PriceStats(990_000, 1_290_000, 950_000, False, True, "2026-12-18"),
                12: PriceStats(500_000, 500_000, 500_000, False, True, "2026-12-18"),
                13: PriceStats(700_000, 700_000, 700_000, False, False, "2026-12-18")}


def _app(tmp_path, enabled=True):
    bot = service(tmp_path, FakeClient(payload()), customer_access_enabled=True)
    bot.price_history = FakeHistory()
    store = WebStore(bot.repo)
    store.migrate()
    market = FakeMarket()
    config = WebConfig(True, SECRET, "c", BOT_TOKEN, search_enabled=enabled, search_per_ip_hour=3)
    return market, TestClient(create_app(config, store, bot, bot.wallet, google_verify=_google, clock=lambda: NOW,
                                         market=market))


def test_tim_ra_mon_ban_chay_con_hang_va_nho_ket_qua(tmp_path):
    market, client = _app(tmp_path)
    res = client.post("/search", json={"q": "  Nồi   CHIÊN "}, headers=H).json()
    assert [i["item_id"] for i in res["items"]] == [11], "bỏ món ít bán, hết hàng"
    assert res["items"][0] == {"item_id": 11, "shop_id": 1, "name": "Nồi chiên không dầu 5L", "price": 990_000,
                               "usual": 1_290_000, "rating": 4.8, "sold_30d": 900, "image": IMG, "shop": "Shop A"}
    client.post("/search", json={"q": "nồi chiên"}, headers=H)
    assert market.calls == ["nồi chiên"], "cùng từ khoá: dùng kết quả đã nhớ"


def test_dan_link_thi_sang_kiem_tra_va_gioi_han_luot(tmp_path):
    market, client = _app(tmp_path)
    assert client.post("/search", json={"q": "https://shopee.vn/product/1/11"}, headers=H).json() == {"link": True, "items": []}
    assert client.post("/search", json={"q": "a"}, headers=H).status_code == 400
    for q in ("ao", "quan", "giay"):
        assert client.post("/search", json={"q": q}, headers=H).status_code == 200
    assert client.post("/search", json={"q": "mu"}, headers=H).status_code == 429, "hết lượt / IP / giờ"
    assert market.calls == ["ao", "quan", "giay"]
    assert client.post("/search", json={"q": "ao"}, headers={"x-web-secret": "sai"}).status_code == 403


def test_tat_co_thi_dong(tmp_path):
    market, client = _app(tmp_path, enabled=False)
    assert client.post("/search", json={"q": "nồi chiên"}, headers=H).status_code == 503 and market.calls == []

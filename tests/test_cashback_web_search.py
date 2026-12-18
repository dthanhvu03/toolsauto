"""PLAN-238: ô tìm kiếm web — AddLiveTag Market Search + giá hôm nay (nguồn giả, không gọi mạng)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from cashback_bot.accesstrade_client import AccessTradeError, parse_tiktok
from cashback_bot.price_watch import PriceStats, PriceWatchError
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
    assert client.post("/search", json={"q": "https://shopee.vn/product/1/11"}, headers=H).json() == {"link": True, "items": [],
                                                                                                    "tiktok": []}
    assert client.post("/search", json={"q": "a"}, headers=H).status_code == 400
    for q in ("ao", "quan", "giay"):
        assert client.post("/search", json={"q": q}, headers=H).status_code == 200
    assert client.post("/search", json={"q": "mu"}, headers=H).status_code == 429, "hết lượt / IP / giờ"
    assert market.calls == ["ao", "quan", "giay"]
    assert client.post("/search", json={"q": "ao"}, headers={"x-web-secret": "sai"}).status_code == 403


def test_tat_co_thi_dong(tmp_path):
    market, client = _app(tmp_path, enabled=False)
    assert client.post("/search", json={"q": "nồi chiên"}, headers=H).status_code == 503 and market.calls == []


class GapHistory:
    """Lịch sử giá chập chờn: chỉ trả một món, hoặc lỗi hẳn."""

    def __init__(self, fail=False):
        self.fail = fail

    def stats(self, ids, days=30):
        if self.fail:
            raise PriceWatchError("http_429")
        return {11: PriceStats(990_000, 1_290_000, 950_000, False, True, "2026-12-18")}


class ManyMarket(FakeMarket):
    def top(self, keyword, limit=30):
        self.calls.append(keyword)
        return [{"itemId": 100 + n, "shopId": 9, "productName": f"Áo polo {n}", "rating": 4.8, "sold30d": 500 - n,
                 "imageUrl": IMG, "price": 300_000, "priceMin": 250_000} for n in range(8)] + [
                {"itemId": 11, "shopId": 1, "productName": "Áo polo có lịch sử", "rating": 4.8, "sold30d": 900, "imageUrl": IMG}]


def _app_with(tmp_path, history, market):
    bot = service(tmp_path, FakeClient(payload()), customer_access_enabled=True)
    bot.price_history = history
    store = WebStore(bot.repo)
    store.migrate()
    config = WebConfig(True, SECRET, "c", BOT_TOKEN, search_enabled=True)
    return TestClient(create_app(config, store, bot, bot.wallet, google_verify=_google, clock=lambda: NOW, market=market))


def test_thieu_lich_su_gia_van_ra_mon_bang_gia_tim_kiem(tmp_path):
    client = _app_with(tmp_path, GapHistory(), ManyMarket())
    items = client.post("/search", json={"q": "polo"}, headers=H).json()["items"]
    assert len(items) == 9, "món thiếu lịch sử giá không bị bỏ"
    assert items[0]["item_id"] == 11 and items[0]["price"] == 990_000, "có lịch sử: giá hôm nay"
    assert items[1]["price"] == 250_000 and items[1]["usual"] == 0, "không lịch sử: giá thấp nhất trong kết quả tìm"


def test_lich_su_gia_loi_van_ra_mon(tmp_path):
    client = _app_with(tmp_path, GapHistory(fail=True), ManyMarket())
    res = client.post("/search", json={"q": "polo"}, headers=H)
    assert res.status_code == 200 and len(res.json()["items"]) == 8, "chỉ bỏ món không có giá nào"


def test_ket_qua_it_chi_nho_ngan(tmp_path):
    market = FakeMarket()
    client = _app_with(tmp_path, FakeHistory(), market)
    client.post("/search", json={"q": "noi chien"}, headers=H)
    client.post("/search", json={"q": "noi chien"}, headers=H)
    assert market.calls == ["noi chien"], "trong 10 phút vẫn dùng lại"


def _tt(pid, sold=500, stock=True, image="https://p16-oec-sg.ibyteimg.com/x.jpg"):
    return {"id": pid, "title": f"Áo polo TikTok {pid}", "sales_price": {"minimum_amount": "81000", "maximum_amount": "99000"},
            "original_price": {"minimum_amount": "120000"}, "units_sold": str(sold), "rating_star": 4.8,
            "has_inventory": stock, "shop": {"name": "Shop T"}, "main_image_url": image,
            "detail_link": f"https://shop.tiktok.com/view/product/{pid}?region=VN"}


class FakeTikTok:
    def __init__(self, fail=False):
        self.fail, self.calls = fail, []

    def tiktok_search(self, keyword, limit=20):
        self.calls.append(keyword)
        if self.fail:
            raise AccessTradeError("http_500")
        rows = [_tt("1729655448565222189"), _tt("1729655448565222190", sold=3), _tt("1729655448565222191", stock=False),
                _tt("1729655448565222192", image="https://evil.com/x.jpg")]
        return [r for r in map(parse_tiktok, rows) if r]


def _tt_app(tmp_path, tiktok, market=None):
    bot = service(tmp_path, FakeClient(payload()), customer_access_enabled=True)
    bot.price_history = FakeHistory()
    store = WebStore(bot.repo)
    store.migrate()
    config = WebConfig(True, SECRET, "c", BOT_TOKEN, search_enabled=True)
    return TestClient(create_app(config, store, bot, bot.wallet, google_verify=_google, clock=lambda: NOW,
                                 market=market or FakeMarket(), tiktok=tiktok))


def test_parse_tiktok_chi_nhan_link_anh_tiktok():
    row = parse_tiktok(_tt("1729655448565222189"))
    assert row == {"id": "1729655448565222189", "name": "Áo polo TikTok 1729655448565222189", "price": 81000,
                   "usual": 120000, "sold": 500, "rating": 4.8, "shop": "Shop T",
                   "image": "https://p16-oec-sg.ibyteimg.com/x.jpg",
                   "link": "https://www.tiktok.com/view/product/1729655448565222189", "in_stock": True}
    assert parse_tiktok(_tt("1729655448565222192", image="https://evil.com/x.jpg"))["image"] == ""
    assert parse_tiktok({**_tt("17"), "detail_link": "https://evil.com/product/17"}) is None


def test_tim_kiem_them_mon_tiktok_ban_chay_con_hang(tmp_path):
    client = _tt_app(tmp_path, FakeTikTok())
    res = client.post("/search", json={"q": "polo"}, headers=H).json()
    assert [i["item_id"] for i in res["items"]] == [11]
    assert [r["id"] for r in res["tiktok"]] == ["1729655448565222189"], "bỏ món ít bán, hết hàng, ảnh lạ"


def test_tiktok_loi_van_tra_shopee_va_shopee_loi_van_tra_tiktok(tmp_path):
    res = _tt_app(tmp_path, FakeTikTok(fail=True)).post("/search", json={"q": "polo"}, headers=H)
    assert res.status_code == 200 and res.json()["tiktok"] == [] and len(res.json()["items"]) == 1

    class Down(FakeMarket):
        def top(self, keyword, limit=30):
            raise RuntimeError("down")
    res = _tt_app(tmp_path / "b", FakeTikTok(), Down()).post("/search", json={"q": "polo"}, headers=H)
    assert res.status_code == 200 and res.json()["items"] == [] and len(res.json()["tiktok"]) == 1


class FakeRio:
    def __init__(self, products=None, fail=False):
        self.products, self.fail, self.calls = products, fail, 0

    def get_products(self, ids):
        self.calls += 1
        if self.fail:
            raise RuntimeError("down")
        return (self.products if self.products is not None else [
            {"id": ids[0], "title": "Áo polo TikTok", "commission": {"rate": 500},
             "sales_price": {"minimum_amount": "300000", "maximum_amount": "350000"},
             "main_image_url": "https://p16-oec-sg.ibyteimg.com/a.jpg"}], [])


def _rio_app(tmp_path, rio, mode="all", quote=True):
    bot = service(tmp_path, FakeClient(payload()), customer_access_enabled=True)
    bot.riohub = rio
    bot.repo.set_state("tiktok_mode", mode)
    store = WebStore(bot.repo)
    store.migrate()
    config = WebConfig(True, SECRET, "c", BOT_TOKEN, quote_enabled=quote)
    return TestClient(create_app(config, store, bot, bot.wallet, google_verify=_google, clock=lambda: NOW,
                                 market=FakeMarket()))


def test_bao_gia_tiktok_cung_cach_tinh_bot(tmp_path):
    rio = FakeRio()
    client = _rio_app(tmp_path, rio)
    body = client.post("/quote-tiktok", json={"id": "1732000000000000001"}, headers=H).json()
    assert body["name"] == "Áo polo TikTok" and body["price"] == 300000 and body["image"].startswith("https://")
    assert 0 < body["cashback"] < 15000, "giá thấp × 5% hoa hồng, theo chính sách bot"
    client.post("/quote-tiktok", json={"id": "1732000000000000001"}, headers=H)
    assert rio.calls == 1, "nhớ 30 phút"
    assert client.post("/quote-tiktok", json={"id": "abc"}, headers=H).status_code == 400


def test_bao_gia_tiktok_dong_hoac_loi(tmp_path):
    assert _rio_app(tmp_path, FakeRio(), mode="admin").post("/quote-tiktok", json={"id": "1732000000000000001"},
                                                            headers=H).status_code == 503, "TikTok chưa mở cho khách"
    assert _rio_app(tmp_path / "b", FakeRio(fail=True)).post("/quote-tiktok", json={"id": "1732000000000000001"},
                                                              headers=H).status_code == 502
    assert _rio_app(tmp_path / "c", FakeRio(products=[])).post("/quote-tiktok", json={"id": "1732000000000000001"},
                                                                headers=H).status_code == 404

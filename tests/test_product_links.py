"""Link hoa hồng cho món trong video: đọc giỏ hàng TikTok, chọn món Shopee cùng mẫu, hẹn thử lại."""
from __future__ import annotations

import json
import time

import pytest
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from cashback.riohub_client import ProductLink, RioHubError
from toolsauto.core.database.models import Base, ViralMaterial
from toolsauto.features.viral_intake import product_links as links
from toolsauto.features.viral_intake import tiktok_basket as basket

TITLE = "[HÀNG MỚI] Áo khoác dạ cúc bấm cổ cao"


def page(anchors):
    state = {"__DEFAULT_SCOPE__": {"webapp.video-detail": {"itemInfo": {"itemStruct": {"anchors": anchors}}}}}
    return f'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">{json.dumps(state)}</script>'


def anchor(pid, **more):
    return {"extra": json.dumps([{"type": 33, "extra": json.dumps({"product_id": pid, "title": TITLE, **more})}])}


def row(shop, item, name, **more):
    return {"shopId": shop, "itemId": item, "productName": name, "price": 1000, "commissionRate": 0.17,
            "imageUrl": f"https://cf.shopee.vn/file/{item}", **more}


class Market:
    def __init__(self, rows):
        self.rows, self.asked = rows, []

    def top(self, keyword, limit):
        self.asked.append(keyword)
        return self.rows


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'p.sqlite'}")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        yield session
    engine.dispose()


@pytest.fixture
def keys(monkeypatch):
    for name in ("RIOHUB_API_KEY", "RIOHUB_CREATOR_USERNAME", "ADDLIVETAG_API_KEY"):
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("SHOPEE_AFFILIATE_ID", "17300000000")


@pytest.fixture
def pictures(monkeypatch):
    monkeypatch.setattr(links, "_download", lambda url: Image.new("RGB", (40, 40), "navy"))


def answer(monkeypatch, text):
    monkeypatch.setattr(links.AIUseCases, "describe_image", staticmethod(lambda *a, **k: (text, {"fail_reason": "x"})))


def test_basket_reads_nested_product_and_drops_repeats():
    got = basket.parse_basket(page([anchor("17", img=["tos/a", "tos/b"]), anchor("17"), {"extra": "hỏng"}, {}]))
    assert [p["product_id"] for p in got] == ["17"]
    assert got[0]["title"] == TITLE and got[0]["images"][0].startswith("https://p16-oec-sg.ibyteimg.com/tos/a~")


def test_video_without_basket_is_not_an_error_but_a_strange_page_is():
    assert basket.parse_basket(page([])) == []
    with pytest.raises(basket.BasketError):
        basket.parse_basket("<html>kiểm tra bot</html>")
    with pytest.raises(basket.BasketError):
        basket.parse_basket('<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">{"__DEFAULT_SCOPE__":{}}</script>')


def test_codes_are_brand_codes_not_sizes():
    assert links.codes("Quần jean Rustico qj2402 97% 100KG 2027 280GSM") == {"QJ2402"}


def test_same_brand_code_wins_without_asking_ai(monkeypatch):
    answer(monkeypatch, None)
    market = Market([row(1, 2, "Quần jean Rustico QJ2503"), row(3, 4, "Rustico QJ2402 xanh")])
    found, how = links.find_shopee("Quần Jean Nam The Rustico QJ2402", [], market)
    assert (found["itemId"], how, market.asked[0]) == (4, "ma", "QJ2402")


def test_same_code_on_an_unrelated_product_is_not_a_match(monkeypatch):
    answer(monkeypatch, None)
    market = Market([row(1, 2, "Túi bóng khí chống xóc hàng hoá (BK001)")])
    with pytest.raises(links.LinkError):  # không ảnh để so thì thử lại sau, không nhận bừa
        links.find_shopee("Quần Kaki TORANO Basic Cạp Chun Form Slimfit Trẻ Trung BK001", [], market)


@pytest.mark.parametrize("text, item", [
    ('Đây: {"so": 1, "chac": 95}', 4),
    ('{"so": 1, "chac": 70}', None),
    ('{"so": 0, "chac": 99}', None),
    ('{"so": 9, "chac": 99}', None),
])
def test_photo_match_needs_a_sure_answer(monkeypatch, pictures, text, item):
    answer(monkeypatch, text)
    # Món trùng tên hơn đứng số 1 khi ảnh giống nhau.
    market = Market([row(1, 2, "Váy hoa"), row(3, 4, "Áo khoác dạ cúc bấm cổ cao")])
    found = links.find_shopee(TITLE, ["https://a"], market)
    assert (found[0]["itemId"] if found else None) == item


def test_ai_down_is_retried_and_tiktok_link_is_not_made_twice(db, monkeypatch, keys, pictures):
    made = []

    class RioHub:
        def __init__(self, *_a):
            pass

        def create_product_link(self, product, sub_id):
            made.append((product, sub_id))
            return ProductLink("https://vt.tiktok.com/x", product, {"commission": {"rate": 1000}}, None)

    monkeypatch.setattr(links, "RioHubClient", RioHub)
    monkeypatch.setattr(links, "MarketSearchClient", lambda _k: Market([row(3, 4, "Áo khoác dạ")]))
    monkeypatch.setattr(links, "fetch_basket", lambda _u: [{"product_id": "17", "title": TITLE, "images": ["https://a"]}])
    db.add_all([
        ViralMaterial(id=7, url="https://t/7", platform="tiktok", status="READY"),
        ViralMaterial(id=8, url="https://t/8", platform="tiktok", status="FAILED"),
        ViralMaterial(id=9, url="https://t/9", platform="facebook", status="READY"),
    ])
    db.commit()

    answer(monkeypatch, None)
    assert links.link_next(db) == 7
    mat = db.get(ViralMaterial, 7)
    assert mat.product_info_dict["state"] == "retry" and mat.product_info_dict["tiktok"]["link"]
    assert mat.product_next_at > time.time() and links.link_next(db) is None

    mat.product_next_at = 1
    db.commit()
    answer(monkeypatch, '{"so": 1, "chac": 95}')
    assert links.link_next(db) == 7
    info = mat.product_info_dict
    assert (info["state"], info["shopee"]["how"], info["shopee"]["rate_bps"], mat.product_next_at) == ("ok", "anh", 1700, 0)
    assert "sub_id=VID00007" in info["shopee"]["link"] and made == [("17", "VID00007")]
    assert links.link_next(db) is None


def test_page_error_stops_after_enough_tries(db, monkeypatch, keys):
    def broken(_url):
        raise basket.BasketError("video riêng tư")

    monkeypatch.setattr(links, "fetch_basket", broken)
    db.add(ViralMaterial(id=7, url="https://t/7", platform="tiktok", status="READY"))
    db.commit()
    mat = db.get(ViralMaterial, 7)
    for _ in range(links.MAX_TRIES):
        links.update_material(db, mat)
    assert (mat.product_info_dict["state"], mat.product_info_dict["error"], mat.product_next_at) == ("failed", "video riêng tư", 0)


def test_product_without_commission_keeps_the_item_but_no_link(monkeypatch, keys):
    class RioHub:
        def create_product_link(self, *_a):
            raise RioHubError("not_promotable", 422)

    part = links._tiktok_part({"product_id": "17", "title": TITLE, "images": ["https://a"]}, "VID00007", RioHub())
    assert part["link"] == "" and part["error"] and part["title"] == TITLE


def test_nothing_runs_without_keys_or_when_switched_off(db, monkeypatch, keys):
    db.add(ViralMaterial(id=7, url="https://t/7", platform="tiktok", status="READY"))
    db.commit()
    monkeypatch.setattr(links.runtime_settings, "get_bool", lambda *a, **k: False)
    assert links.link_next(db) is None
    monkeypatch.setattr(links.runtime_settings, "get_bool", lambda *a, **k: True)
    monkeypatch.delenv("RIOHUB_API_KEY")
    assert links.link_next(db) is None
    assert db.get(ViralMaterial, 7).product_next_at is None

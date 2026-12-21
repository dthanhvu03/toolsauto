"""PLAN-252: «Phối với món này». Không gọi mạng: AI là hàm giả."""
from datetime import datetime, timedelta, timezone

import pytest

from cashback_bot import deals, phoi_do as p
from cashback_bot.db import TrackingRepository

NOW = datetime(2026, 12, 21, 12, tzinfo=timezone.utc)
IMG = "https://cf.shopee.vn/file/a"
SHELF = [(1, "nu", "Quần jean ống rộng nữ"), (2, "nu", "Giày cao gót nữ dự tiệc"), (3, "nu", "Giày sneaker nữ trắng"), (4, "nu", "Túi xách nữ đeo vai"),
         (5, "nu", "Áo khoác cardigan nữ"), (6, "nu", "Chân váy xếp ly nữ"), (7, "nam", "Quần tây nam"), (8, "nam", "Giày tây nam da bò"),
         (9, "nam", "Áo hoodie nam"), (10, "nu", "Vợt cầu lông Kumpoo chính hãng tặng kèm túi đựng"), (11, "nu", "Áo thun nữ trơn"),
         (12, "nu", "Áo lót nữ ren"), (13, "nu", "Áo thun bé gái")]


def row(item_id, cat, name, price=200_000):
    return {"item_id": item_id, "shop_id": 9, "name": name, "price": price, "cat": cat, "image": IMG, "sold_30d": 100, "rating": 4.8, "usual": 0}


@pytest.fixture
def repo(tmp_path):
    r = TrackingRepository(str(tmp_path / "a.sqlite"))
    r.migrate()
    deals._save(r, deals.GU_KEY, {"basic": {str(i): row(i, c, n) for i, c, n in SHELF}})
    return r


def stylist(repo, answer='{"wear": true, "kind": "ao", "gender": "nu", "colors": ["đen"], "styles": ["basic"]}'):
    calls = []

    def read(name, url):
        calls.append(name)
        if isinstance(answer, Exception):
            raise answer
        return answer
    s = p.Stylist(repo, read)
    s.migrate()
    return s, calls


@pytest.mark.parametrize("name,kind", [
    ("Chân váy xếp ly", "vay"), ("Đầm dạ hội phối áo choàng", "dam"), ("Áo dài cách tân", "ao_dai"), ("Set áo và chân váy", "bo"),
    ("Áo khoác dạ nữ", "ao_khoac"), ("Áo ren nữ mặc với quần jean", "ao"), ("Vợt cầu lông tặng túi", ""), ("Áo lót ren", ""),
    ("Quần tất nữ", ""), ("Áo thun bé trai", ""), ("Tai nghe bluetooth", ""), ("Balo in tên số", ""), ("Giày búp bê nữ", "giay")])
def test_kind(name, kind):
    assert p.kind_of(name) == kind


def test_labels():
    assert p.colors_of("Áo thun trắng đen xám hồng") == () and p.colors_of("Quần xanh navy") == ("xanh navy",)
    assert p.color_score(("đỏ",), ("xanh lá",)) < 0 < p.color_score(("đỏ",), ("đen",))
    assert p.style_score(("di-tiec",), ("street",)) < 0 < p.style_score(("basic",), ("basic",))
    assert p.parse_tag("xin lỗi") is None and p.parse_tag('{"wear": false}') is False
    tag = p.parse_tag('```json\n{"wear": true, "kind": "ao", "gender": "ca_hai", "colors": ["nâu nhạt", "lạ"], "styles": ["basic", "x"]}\n```')
    assert tag == p.Tag("ao", "", ("nâu",), ("basic",))


def test_stock_drops_non_wear(repo):
    ids = {r["item_id"] for r, _ in p.stock(repo)}
    assert not ids & {10, 12, 13} and {1, 2, 3, 4, 11} <= ids


def test_sets_match_gender_tone_and_have_no_repeat(repo):
    stock = p.stock(repo)
    sets = p.compose(row(99, "nu", "Áo"), p.Tag("ao", "nu", ("đen",), ("basic",)), stock)
    ids = [m["item_id"] for s in sets for m in s]
    assert sets and len(ids) == len(set(ids)) and not set(ids) & {7, 8, 9}
    assert all({m["kind"] for m in s} & {"quan", "vay"} for s in sets)
    party = p.compose(row(98, "nu", "Đầm"), p.Tag("dam", "nu", ("đỏ",), (), "sang"), stock)
    assert 3 not in [m["item_id"] for s in party for m in s]
    assert p.compose(row(97, "nu", "x"), p.Tag("phu_kien", "nu", (), ()), stock) == []


def test_photo_read_once_then_remembered(repo):
    s, calls = stylist(repo)
    item = {"item_id": 99, "name": "Áo thun nữ", "price": 100_000, "image": IMG}
    assert s.learn("s99", item, NOW).colors == ("đen",) and s.learn("s99", item, NOW + timedelta(days=30)).kind == "ao"
    assert len(calls) == 1 and s.known("s99")[2] == "ai"
    assert s.learn("s5", {**item, "name": "Tai nghe"}, NOW) is None and len(calls) == 1  # không phải đồ mặc: không tốn lượt AI


def test_ai_down_uses_name_and_retries_later(repo):
    s, calls = stylist(repo, RuntimeError("x"))
    item = {"item_id": 99, "name": "Áo thun nữ đen", "price": 100_000, "image": IMG}
    assert s.learn("s99", item, NOW).colors == ("đen",) and s.known("s99")[2] == "name"
    s.learn("s99", item, NOW + timedelta(hours=1))
    assert len(calls) == 1
    s.learn("s99", item, NOW + timedelta(hours=7))
    assert len(calls) == 2


def test_not_wearable_is_remembered_and_day_cap(repo, monkeypatch):
    s, calls = stylist(repo, '{"wear": false}')
    item = {"item_id": 99, "name": "Áo thun nữ", "price": 1, "image": IMG}
    assert s.learn("s99", item, NOW) is None and s.learn("s99", item, NOW) is None and len(calls) == 1
    monkeypatch.setattr(p, "AI_PER_DAY", 1)
    assert s.learn("s98", {**item, "item_id": 98}, NOW).kind == "ao" and len(calls) == 1


@pytest.mark.parametrize("url,ok", [(IMG, True), ("https://down-vn.img.susercontent.com/file/a", True), ("http://cf.shopee.vn/a", False),
                                    ("https://evil.com/?.shopee.vn", False), ("https://127.0.0.1/a", False), ("https://notshopee.vn/a", False)])
def test_image_hosts(url, ok):
    assert p.image_ok(url) is ok

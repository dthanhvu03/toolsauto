"""«Mẫu giống, giá thấp hơn» trên thẻ deal (ChoCode tìm theo ảnh). Không gọi mạng."""

from __future__ import annotations

from store_bot.site import deals_html
from store_bot.site.cheaper import COOLDOWN, REFRESH, RETRY, Alt, Cheaper, Want, pick, same_amount, same_kind
from store_bot.site.deals import DealFeed
from tests.test_store_site_proof import NOW, _deal
from tests.test_store_site_ui import _settings

T = NOW.timestamp()
NAME = "Túi Xách Nữ Đeo Chéo Ô Trám Nắp Gập HAPAS"


def _row(item: int, shop: int, name: str, price: int, star: float = 4.8, ratings: int = 100, sold: int = 500,
         stock: int = 5) -> dict:
    return {"item_basic": {"itemid": item, "shopid": shop, "name": name, "image": "10e9e0d95de105028a84efb0ceeaa186",
                           "price": price * 100_000, "stock": stock, "item_status": "normal", "historical_sold": sold,
                           "item_rating": {"rating_star": star, "rating_count": [ratings, 0, 0, 0, 0, ratings]}}}


# Dạng thật lượt thử 09/12 (túi HAPAS 497K), rút gọn.
ROWS = [_row(1, 11, "MIẾNG DÁN KHÓA TÚI CNK ( Mẫu 07)", 35_000, 4.7, 2, 12),  # phụ kiện, quá rẻ
        _row(2, 12, "Túi xách giá rẻ", 55_000, 5, 1, 1),  # ít bán
        _row(3, 13, "Túi xách nữ đeo chéo phong cách thời trang sang trọng Sanbox", 160_000, 4.72, 167, 855),
        _row(4, 13, "Túi xách nữ đẹp quai đeo chéo xinh xắn Sanbox", 170_000, 4.77, 150, 740),  # cùng shop, đắt hơn
        _row(5, 14, "Túi xách đeo chéo nữ ô trám dây xích nắp gập", 210_000, 4.8, 40, 300),
        _row(6, 15, "Ví nữ mini khoá kim loại", 150_000, 4.9, 500, 5000),  # chỉ chung chữ chung chung
        _row(7, 16, "Túi đeo chéo ô trám nắp gập", 260_000, 4.4, 300, 900),  # sao thấp
        _row(8, 17, "Túi đeo chéo ô trám nắp gập", 450_000, 4.9, 300, 900),  # không rẻ hơn đủ
        _row(9, 18, "Túi đeo chéo ô trám nắp gập", 200_000, 4.9, 300, 900, stock=0)]  # hết hàng


def test_pick_keeps_trustworthy_similar_cheaper_items():
    alts = pick(ROWS, 99, 100, NAME, 497_001)
    assert [a.item_id for a in alts] == [3, 5]
    assert alts[0].price == 160_000 and alts[0].thumb.endswith("10e9e0d95de105028a84efb0ceeaa186_tn")


def test_same_amount_and_no_gifts():
    combo = "Combo 2 Nước Giặt Xả MaxKleen Hương Nước Hoa Cao Cấp"
    assert not same_amount(combo, "Túi Nước Giặt Xả Maxkleen 3.6kg/ 3.8kg (MỚI)")
    assert same_amount(combo, "Combo 2 túi nước giặt xả Maxkleen 3kg")
    assert not same_amount("Thức Ăn Cho Chó MRVET D1 Gói 1.4KG", "Hạt cho chó Mrvet gói 1kg")
    assert same_amount("Thức Ăn Cho Mèo MRVET T4 Gói 1KG", "Hạt Cho Mèo Mrvet T3 Toàn Diện 1KG")
    assert same_amount("Giá Đỡ Điện Thoại Ô Tô UHERO", "Giá đỡ điện thoại trên ô tô FIVELIGHT")
    rows = [_row(1, 11, "[GIFT] Túi viên Giặt xả MaxKleen", 120_000), _row(2, 12, "Combo 2 túi nước giặt xả MaxKleen", 200_000)]
    assert [a.item_id for a in pick(rows, 99, 100, combo, 282_000)] == [2]


def test_same_kind_uses_leading_words():
    holder = "Giá đỡ điện thoại Deli hình Butter Bear Điều Chỉnh Dễ Dàng Xinh Xắn Bám Chắc"
    assert not same_kind(holder, "[🔥GIẢM SỐC🔥] Dập Ghim Mini Deli Bear Dễ Thương")
    assert same_kind(holder, "Giá đỡ điện thoại để bàn gấp gọn")
    assert same_kind("Hộp đựng sữa bột Omma chống ẩm 3 ngăn", "Hộp đựng sữa bột mini đi du lịch")
    assert not same_kind("Vòng cổ thú cưng dệt kim sống động", "Vòng tay mèo đen mắt long lanh")
    towel = "Khăn Tắm Mềm Như Mây Cực Đại 140x70cm Siêu Thấm"
    assert not same_amount(towel, "Khăn Mặt Cotton Cao Cấp Lavemo 30x50cm")
    assert same_amount(towel, "Khăn Tắm Hàn Quốc Cao Cấp SIEGIS 70*140cm")
    assert not same_amount("Áo Polo Nam SMART CLASSIC", "[DEAL 2 ÁO TẶNG NÓN] Áo POLO Nam Tay Ngắn")
    assert same_kind(NAME, "[Phiên bản khoá mới] Túi xách Nữ Đeo chéo")


class Fetch:
    def __init__(self, error: str | None = None):
        self.calls: list[str] = []
        self.error = error

    def __call__(self, image: str) -> list[dict]:
        self.calls.append(image)
        if self.error:
            raise RuntimeError(self.error)
        return ROWS


def _want(item: int = 100, price: int = 497_001) -> Want:
    return Want(99, item, NAME, price, f"https://down-vn.img.susercontent.com/file/x{item}")


def test_reads_spaced_cached_and_rests_on_block(tmp_path):
    clock, sleeps, fetch = [T], [], Fetch()
    source = Cheaper(fetch, cache_path=tmp_path / "c.json", clock=lambda: clock[0], sleep=sleeps.append, background=False)
    source.want([_want(100), _want(101), _want(100)])
    assert len(fetch.calls) == 2 and len(sleeps) == 1 and 20 <= sleeps[0] <= 40
    source.want([_want(100)])
    assert len(fetch.calls) == 2
    again = Cheaper(None, cache_path=tmp_path / "c.json", background=False)
    assert [a.item_id for a in again.get(100, 497_001)] == [3, 5]
    assert [a.item_id for a in again.get(100, 240_000)] == [3]  # deal giảm thêm: món 210K không còn rẻ hơn đủ
    assert again.get(999, 497_001) is None, "chưa so được: thẻ không nói gì (khác với đã so mà không có món)"
    source.want([_want(100, 300_000)])  # giảm hơn 20%: đọc lại sau RETRY, chưa phải REFRESH
    assert len(fetch.calls) == 2
    clock[0] += RETRY + 1
    source.want([_want(100, 300_000), _want(101)])
    assert len(fetch.calls) == 3
    clock[0] += REFRESH
    blocked = Cheaper(Fetch("429 Too Many Requests"), cache_path=None, clock=lambda: clock[0], sleep=lambda s: None,
                      background=False)
    blocked.want([_want(100), _want(101)])
    assert len(blocked._fetch.calls) == 1
    clock[0] += COOLDOWN + 1
    blocked.want([_want(101)])
    assert len(blocked._fetch.calls) == 2


def test_card_shows_collapsed_alternatives_with_affiliate_links():
    deal = _deal(1, 497_001, 14_599, "Túi <b>HAPAS</b>")
    alts = [Alt(3, 13, "Túi Sanbox <i>x</i>", "10e9e0d95de105028a84efb0ceeaa186", 160_000, 4.72, 855)]
    page = deals_html(_settings(), DealFeed((deal,), NOW), now=NOW, cheaper_of=lambda d: alts)
    assert 'Mẫu giống từ <b>~160K</b>' in page and '<details class="alt">' in page
    assert page.index('class="cta"') < page.index('class="alt"'), "so mẫu giống nằm dưới nút mua, không chen giữa thẻ"
    checked = deals_html(_settings(), DealFeed((deal,), NOW), now=NOW, cheaper_of=lambda d: [])
    assert "Chưa thấy mẫu rẻ hơn" in checked, "đã so mà không có món rẻ hơn: nói thẳng cho khách yên tâm"
    alt = page.split('<details class="alt">', 1)[1]
    assert "an_redir?origin_link=https%3A%2F%2Fshopee.vn%2Fproduct%2F13%2F3" in alt and "start=w_13_3" not in alt
    assert "Túi Sanbox &lt;i&gt;x&lt;/i&gt;" in page and "~160.000đ" in page
    assert "Bán 855" in page and '<details class="alt"' not in deals_html(_settings(), DealFeed((deal,), NOW), now=NOW)

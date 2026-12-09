"""«Người mua nói gì» trên thẻ deal: đánh giá thật Shopee qua ChoCode, cầu nối shopee-mcp dự phòng. Không gọi mạng."""

from __future__ import annotations

from store_bot.site import deals_html
from store_bot.site.buyer_reviews import (COOLDOWN, REFRESH, BuyerReviews, Review, Source, _snippet, build, pick)
from store_bot.site.deals import DealFeed
from tests.test_store_site_proof import NOW, _deal
from tests.test_store_site_ui import _settings

T = NOW.timestamp()
# Dạng chuẩn hoá từ ChoCode get_item_ratings (lượt thử 09/12, túi 8612813290).
RAW = {"stars": [72, 40, 128, 483, 18514],
       "rows": [{"star": 5, "comment": "Túi form đẹp, da mềm, mình rất thích nhấn mấy ô trám vì nó mềm và có độ đàn hồi "
                                       "nhẹ. Màu sắc nhã nhặn, nhiều ngăn nhỏ bên trong, đường may đẹp", "likes": 3,
                 "author": "s*****h"},
                {"star": 5, "comment": "túi đẹp, shop giao nhanh, đóng gói cẩn thận, sẽ ủng hộ dài dàiiii", "likes": 0},
                {"star": 2, "comment": "Da hơi cứng, giao chậm hơn dự kiến, không như mô tả lắm", "likes": 9},
                {"star": 5, "comment": "Liên hệ zalo 0912 345 678 để mua giá sỉ nha mọi người ơi", "likes": 20}],
       "tags": [["Màu Sắc Đẹp", 2033], ["Thiết Kế Đẹp", 3038], ["Giá Hợp Lý", 1168]]}


def test_snippet_keeps_words_verbatim_and_skips_junk():
    assert _snippet("Giao nhanh, đóng gói kỹ, dùng rất thích") == "Giao nhanh, đóng gói kỹ, dùng rất thích"
    long = "Túi form đẹp, da mềm, cầm rất thích tay. " + "Màu sắc nhã nhặn, nhiều ngăn nhỏ bên trong, đường may đẹp, không chỉ thừa " * 2
    assert _snippet(long) == "Túi form đẹp, da mềm, cầm rất thích tay."  # cắt ở cuối câu
    assert _snippet("Chất lượng sản phẩm:tốt\nĐúng với mô tả:đúng\n\nRobot thông minh , dọn dẹp sạch sẽ , chạy êm") \
        == "Robot thông minh , dọn dẹp sạch sẽ , chạy êm"  # bỏ dòng mẫu Shopee điền sẵn
    assert _snippet("Tay cầm:tay cam vua van , cam chac , de thao tac khi tap\nChống trơn:lop nhua giup chong tron\nOke") == ""
    assert _snippet("Đánh giá sau 1 tháng: lau sạch, hút khỏe, pin trâu") == "Đánh giá sau 1 tháng: lau sạch, hút khỏe, pin trâu"
    assert _snippet("ok") == ""  # quá ngắn
    assert _snippet("hàng đẹp lắm ddddddddd ddddddd lấy xu nha mọi người") == ""  # chữ độn
    assert _snippet("xem thêm ở https://shopee.vn/abc rẻ hơn nhiều nha") == ""


def test_build_rate_quote_and_tags():
    review = build(RAW)
    assert review.total == 19237 and review.happy == 98
    assert review.quote == "Túi form đẹp, da mềm, mình rất thích nhấn mấy ô trám vì nó mềm và có độ đàn hồi nhẹ."
    assert review.quote_star == 5 and review.author == "s*****h"  # 2★ và câu có số điện thoại không được chọn
    assert review.tags == (("Thiết Kế Đẹp", 3038), ("Màu Sắc Đẹp", 2033))
    assert pick([{"star": 3, "comment": "Cũng được, đóng gói ổn, giao hơi chậm một chút"}]) == ("", 0, "")
    assert build({"stars": [0, 0, 0, 0, 0]}) is None


class Fetch:
    def __init__(self, error: str | None = None):
        self.calls: list[int] = []
        self.error = error

    def __call__(self, shop_id: int, item_id: int) -> dict:
        self.calls.append(item_id)
        if self.error:
            raise RuntimeError(self.error)
        return RAW


def test_reads_each_item_once_spaced_and_cached(tmp_path):
    clock, sleeps, fetch = [T], [], Fetch()
    source = BuyerReviews([Source("chocode", fetch, (20, 40))], cache_path=tmp_path / "r.json",
                          clock=lambda: clock[0], sleep=sleeps.append, background=False)
    source.want([(1, 10), (1, 11), (1, 10)])
    assert fetch.calls == [10, 11] and len(sleeps) == 1 and 20 <= sleeps[0] <= 40
    source.want([(1, 10)])
    assert fetch.calls == [10, 11]  # chưa tới hạn đọc lại
    again = BuyerReviews([], cache_path=tmp_path / "r.json", background=False)
    assert again.get(10).happy == 98 and again.get(10).tags[0] == ("Thiết Kế Đẹp", 3038)
    clock[0] += REFRESH + 1
    source.want([(1, 10)])
    assert fetch.calls == [10, 11, 10]


def test_falls_back_to_bridge_and_rests_blocked_source():
    clock, chocode, bridge = [T], Fetch("429 too many requests"), Fetch()
    source = BuyerReviews([Source("chocode", chocode, (20, 40)), Source("bridge", bridge, (90, 180))], cache_path=None,
                          clock=lambda: clock[0], sleep=lambda s: None, background=False)
    source.want([(1, 10), (1, 11)])
    assert chocode.calls == [10] and bridge.calls == [10, 11]  # ChoCode nghỉ, cầu nối đọc tiếp
    assert source.get(11).happy == 98
    blocked = BuyerReviews([Source("bridge", Fetch("auth_required"), (90, 180))], cache_path=None,
                           clock=lambda: clock[0], sleep=lambda s: None, background=False)
    blocked.want([(1, 10), (1, 11)])
    assert blocked._sources[0].fetch.calls == [10]  # dừng ngay
    clock[0] += COOLDOWN + 1
    blocked.want([(1, 11)])
    assert blocked._sources[0].fetch.calls == [10, 11]


def test_card_shows_what_buyers_say_escaped():
    deal = _deal(1, 299_000, 14_599, "Túi da")
    quoted = Review((0, 0, 1, 9, 90), "Da mềm <b>đẹp</b>, đóng gói kỹ", 5, "s*****h")
    page = deals_html(_settings(), DealFeed((deal,), NOW), now=NOW, review_of=lambda d: quoted)
    assert "(100)</span> · Bán" in page, "số đánh giá gộp vào dòng sao, không lặp khối % riêng"
    assert "<q>Da mềm &lt;b&gt;đẹp&lt;/b&gt;, đóng gói kỹ</q><figcaption>s*****h · đã mua, 5 sao</figcaption>" in page
    assert '<span class="said-who" aria-hidden="true">S</span>' in page
    tags = Review((0, 0, 0, 2, 8), tags=(("Giao Hàng Nhanh", 2116),))
    assert "Khen nhiều: Giao Hàng Nhanh (2.116)" in deals_html(_settings(), DealFeed((deal,), NOW), now=NOW,
                                                               review_of=lambda d: tags)
    few = Review((0, 0, 0, 1, 2), "Đẹp lắm, giao nhanh, rất đáng tiền")
    assert 'class="said' not in deals_html(_settings(), DealFeed((deal,), NOW), now=NOW, review_of=lambda d: few)


def test_quote_from_old_filter_is_read_again(tmp_path):
    path = tmp_path / "r.json"
    path.write_text('{"rest": {}, "items": {"10": [%f, true, [[0, 0, 0, 5, 95], "Tay cầm:tay cam vua van , cam chac Oke", 4, "m", []]],'
                    ' "11": [%f, true, [[0, 0, 0, 5, 95], "Đóng gói kỹ, giao nhanh, dùng rất thích", 5, "a", []]]}}' % (T, T),
                    encoding="utf-8")
    fetch = Fetch()
    source = BuyerReviews([Source("chocode", fetch, (20, 40))], cache_path=path, clock=lambda: T, sleep=lambda s: None,
                          background=False)
    source.want([(1, 10), (1, 11)])
    assert fetch.calls == [10] and source.get(10).quote.startswith("Túi form đẹp")

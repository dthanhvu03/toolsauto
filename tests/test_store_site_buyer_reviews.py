"""«Người mua nói gì» trên thẻ deal: đánh giá thật Shopee qua ChoCode, cầu nối shopee-mcp dự phòng. Không gọi mạng."""

from __future__ import annotations

from store_bot.site import deals_html, flash_html, review_fragment
from store_bot.site.buyer_reviews import (COOLDOWN, ON_DEMAND_GAP, REFRESH, RETRY, BuyerReviews, Review, Source,
                                          _snippet, build, pick)
from store_bot.site.deals import DealFeed
from store_bot.site.flash import FlashFeed, FlashItem, FlashSlot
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
    long = "Túi form đẹp, da mềm, cầm rất thích tay. " + "Màu sắc nhã nhặn, nhiều ngăn nhỏ bên trong, đường may đẹp, không chỉ thừa " * 4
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
    assert review.quote == RAW["rows"][0]["comment"]  # bảng đủ chỗ: giữ nguyên câu tới QUOTE_MAX ký tự
    assert review.quote_star == 5 and review.author == "s*****h"  # 2★ và câu có số điện thoại không được chọn
    assert review.tags == (("Thiết Kế Đẹp", 3038), ("Màu Sắc Đẹp", 2033), ("Giá Hợp Lý", 1168))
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


def test_card_rating_opens_sheet_and_escapes():
    """PLAN-213 phương án A: dòng sao là nút mở bảng; đánh giá đã có trong đệm dựng sẵn trong <template>, không hiện."""
    deal = _deal(1, 299_000, 14_599, "Túi da")
    quoted = Review((0, 0, 1, 9, 90), "Da mềm <b>đẹp</b>, đóng gói kỹ", 5, "s*****h")
    page = deals_html(_settings(), DealFeed((deal,), NOW), now=NOW, review_of=lambda d: quoted)
    assert 'class="rv-open" type="button" data-rv="/danh-gia/' in page and "<span>100 đánh giá</span>" in page
    pre = page[page.index('<template class="rv-pre">'):]
    pre = pre[:pre.index("</template>")]
    assert '<p class="rv-big">99%</p>' in pre and "100 đánh giá" in pre
    assert "<q>Da mềm &lt;b&gt;đẹp&lt;/b&gt;, đóng gói kỹ</q><figcaption>s*****h · đã mua, 5 sao</figcaption>" in pre
    assert "<q>" not in page.replace(pre, ""), "lời người mua chỉ nằm trong bảng"
    tags = Review((0, 0, 0, 2, 8), tags=(("Giao Hàng Nhanh", 2116),))
    assert "<span>Giao Hàng Nhanh · 2.116</span>" in deals_html(_settings(), DealFeed((deal,), NOW), now=NOW,
                                                                review_of=lambda d: tags)
    few = deals_html(_settings(), DealFeed((deal,), NOW), now=NOW, review_of=lambda d: Review((0, 0, 0, 1, 2)))
    assert "đánh giá, còn ít để kết luận" in few
    unread = deals_html(_settings(), DealFeed((deal,), NOW), now=NOW)
    assert "<span>Xem đánh giá</span>" in unread and '<template class="rv-pre">' not in unread  # app.js đọc khi bấm


def test_lookup_on_click_reads_once_with_daily_cap(tmp_path, monkeypatch):
    monkeypatch.setattr("store_bot.site.buyer_reviews.ON_DEMAND_DAILY", 2)
    clock, sleeps, chocode, bridge = [T], [], Fetch(), Fetch()
    source = BuyerReviews([Source("bridge", bridge, (90, 180)), Source("chocode", chocode, (20, 40))],
                          cache_path=tmp_path / "r.json", clock=lambda: clock[0], sleep=sleeps.append,
                          background=False)
    ok, review = source.lookup(1, 10)
    assert ok and review.happy == 98 and len(review.quotes) == 2 and chocode.calls == [10] and not bridge.calls
    assert source.lookup(1, 10) == (True, review) and chocode.calls == [10]  # đã có trong đệm
    assert source.lookup(1, 11)[0] and sleeps == [ON_DEMAND_GAP]  # hai lần bấm sát nhau: chờ đủ khoảng cách
    assert source.lookup(1, 12) == (False, None) and chocode.calls == [10, 11]  # hết lượt trong ngày
    clock[0] += 24 * 3600
    assert source.lookup(1, 12)[0] and chocode.calls == [10, 11, 12]  # sang ngày mới
    again = BuyerReviews([], cache_path=tmp_path / "r.json", background=False)
    assert again.get(10).quotes == review.quotes  # 3 câu lưu vào đệm


def test_lookup_rests_blocked_source():
    clock, chocode = [T], Fetch("429 too many requests")
    source = BuyerReviews([Source("chocode", chocode, (20, 40))], cache_path=None, clock=lambda: clock[0],
                          sleep=lambda s: None, background=False)
    assert source.lookup(1, 10) == (False, None)
    clock[0] += 60
    assert source.lookup(1, 11) == (False, None) and chocode.calls == [10]  # nguồn đang nghỉ, không gọi
    clock[0] += RETRY
    assert source.lookup(1, 11) == (False, None) and chocode.calls == [10, 11]  # hết nghỉ thì đọc lại
    assert BuyerReviews([], cache_path=None, background=False).lookup(1, 10) == (False, None)


def test_fragment_and_box_on_every_shopee_card():
    review = Review((1, 0, 0, 3, 16), quotes=(("Vải mát, mặc Tết rất xinh", 5, "a"), ("Đúng mô tả, giao nhanh", 4, "")))
    body = review_fragment(review, "https://s.shopee.vn/x")
    assert "★" not in body  # quy ước web: biểu tượng sao, không ký tự
    assert '<p class="rv-big">95%</p>' in body and body.count("<figure") == 2 and "Người mua · đã mua, 4 sao" in body
    assert '<b style="width:100%"></b></i><small>16</small>' in body and 'href="https://s.shopee.vn/x"' in body
    assert "Chưa tải được đánh giá" in review_fragment(None, "https://s.shopee.vn/x")
    assert "chưa có đánh giá nào" in review_fragment(Review((0, 0, 0, 0, 0)), "https://s.shopee.vn/x")
    settings = _settings()
    item = FlashItem(5, 6, "Nồi chiên", "", 0, 0, 0, 0, int(T))
    assert 'class="rv-open" type="button" data-rv="/danh-gia/6/5"' in flash_html(settings, FlashFeed((FlashSlot(int(T), int(T) + 3600, (item,)),), NOW),
                                                    now=NOW)
def test_quote_from_old_filter_is_read_again(tmp_path):
    path = tmp_path / "r.json"
    path.write_text('{"fmt": 2, "rest": {}, "items": {"10": [%f, true, [[0, 0, 0, 5, 95], "Tay cầm:tay cam vua van , cam chac Oke", 4, "m", []]],'
                    ' "11": [%f, true, [[0, 0, 0, 5, 95], "Đóng gói kỹ, giao nhanh, dùng rất thích", 5, "a", []]]}}' % (T, T),
                    encoding="utf-8")
    fetch = Fetch()
    source = BuyerReviews([Source("chocode", fetch, (20, 40))], cache_path=path, clock=lambda: T, sleep=lambda s: None,
                          background=False)
    source.want([(1, 10), (1, 11)])
    assert fetch.calls == [10] and source.get(10).quote.startswith("Túi form đẹp")
    # Đệm ghi trước FMT (6 đánh giá / lượt, 3 câu): đọc lại hết ngay, không chờ REFRESH (chủ bot: xem nhiều câu hơn).
    path.write_text(path.read_text(encoding="utf-8").replace('"fmt": 2, ', ""), encoding="utf-8")
    fetch = Fetch()
    BuyerReviews([Source("chocode", fetch, (20, 40))], cache_path=path, clock=lambda: T, sleep=lambda s: None,
                 background=False).want([(1, 10), (1, 11)])
    assert fetch.calls == [10, 11]

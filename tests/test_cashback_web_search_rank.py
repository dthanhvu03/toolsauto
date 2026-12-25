"""Ô tìm món trên web: chính món đang tìm đứng trước, đồ đi kèm xuống dưới (không bỏ)."""

from cashback.web_channel import search_market, side_item


def test_do_di_kem():
    for name in ("Nồi Chiên Không Dầu Gaabor 2L", "[Hoả tốc] Nồi chiên hơi nước", "Gaabor Nồi chiên 5L", "Combo 2 nồi chiên"):
        assert not side_item("nồi chiên", name), name
    for name in ("Khay Giấy Bạc Lót Nồi Chiên", "Giấy lót nồi chiên", "Khoai lang mật dùng cho nồi chiên", "Chảo chống dính"):
        assert side_item("nồi chiên", name), name
    assert not side_item("noi chien", "Nồi chiên 5L"), "gõ không dấu vẫn nhận"
    assert not side_item("ốp lưng", "Ốp lưng iPhone 15"), "tìm đúng món đi kèm thì món đó là chính"


def test_mon_chinh_len_dau_roi_moi_den_luot_ban():
    def row(n, name, sold):
        return {"itemId": n, "shopId": 1, "productName": name, "sold30d": sold, "rating": 4.9, "priceMin": 1000 * n,
                "imageUrl": "https://down-vn.img.susercontent.com/file/abc"}

    class Market:
        def top(self, q, limit):
            return [row(1, "Khay lót nồi chiên", 9000), row(2, "Nồi chiên 5L", 100), row(3, "Nồi chiên 2L", 500)]

    class History:
        def stats(self, ids, days):
            return {}

    assert [i["item_id"] for i in search_market("nồi chiên", Market(), History())] == [3, 2, 1]

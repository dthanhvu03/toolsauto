"""🔎 Mẫu giống rẻ hơn trên thẻ món Shopee của Cashbot (cùng luật lọc với web, cashback_bot/similar.py)."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from cashback_bot import similar
from tests.test_cashback_bot import FakeClient, payload, service

USER = 111
LINK = "https://shopee.vn/product/9/8"
NOW = datetime(2026, 10, 21, 8, 8, tzinfo=timezone.utc)  # giá mẫu (product-data) còn mới
IMAGE = "https://down-vn.img.susercontent.com/file/abc123def456"


def _raw(item: int, shop: int, name: str, price: int, star: float = 4.9, ratings: int = 500, sold: int = 900) -> dict:
    return {"item_basic": {"itemid": item, "shopid": shop, "name": name, "image": "vn-11134207-abcdefgh",
                           "price": price * 100_000, "stock": 10, "item_status": "normal", "historical_sold": sold,
                           "item_rating": {"rating_star": star, "rating_count": [ratings]}}}


class FakeChoCode:
    def __init__(self, rows=None, error: str | None = None):
        self.rows, self.error, self.asked = rows or [], error, []

    def __call__(self, image_url: str) -> list[dict]:
        self.asked.append(image_url)
        if self.error:
            raise RuntimeError(self.error)
        return self.rows


class Clock:
    def __init__(self):
        self.now = 1_800_000_000.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def _bot(tmp_path, chocode: FakeChoCode, clock: Clock | None = None):
    client = FakeClient(payload(imageUrl=IMAGE))
    bot = service(tmp_path, client)
    clock = clock or Clock()
    bot.similar = similar.Finder(chocode, cache_path=tmp_path / "bot_similar.json", site_path=tmp_path / "site.json",
                                 clock=clock, sleep=clock.sleep)
    bot.tiktok_runner = lambda job: job()
    return bot, client


def _buttons(reply) -> list[str]:
    return [data for row in reply.inline_keyboard or () for _label, data in row]


def _press(bot, data: str, user: int = USER):
    update = {"callback_query": {"id": "q1", "from": {"id": user}, "data": data,
                                 "message": {"message_id": 5, "chat": {"id": user, "type": "private"}}}}
    return bot.handle_update(update)[1]


def _sent(bot) -> list:
    with bot.repo.connect() as conn:
        return conn.execute("SELECT * FROM admin_notifications WHERE event_type = 'SIMILAR_READY' ORDER BY id").fetchall()


def test_the_mon_co_nut_tim_mau_re_hon_va_ket_qua_loc_dung(tmp_path):
    rows = [_raw(1, 101, "Áo Polo Nam cổ bẻ basic", 120_000),
            _raw(2, 102, "Miếng dán logo áo", 30_000),               # khác loại, quá rẻ
            _raw(3, 103, "Áo Polo Nam thể thao", 150_000, sold=20),  # bán ít
            _raw(4, 101, "Áo Polo Nam cùng shop rẻ hơn", 110_000),   # cùng shop 101: giữ món rẻ nhất
            _raw(5, 104, "DEAL 2 ÁO Polo Nam", 180_000)]             # combo 2 áo
    chocode = FakeChoCode(rows)
    bot, client = _bot(tmp_path, chocode)
    card = bot.handle_text(USER, "u", LINK, update_id=1, now=NOW)
    [button] = [d for d in _buttons(card) if d.startswith(similar.CALLBACK)]
    calls = client.calls

    toast = _press(bot, button)
    assert toast.text == "" and toast.toast == similar.WORKING and toast.edit_message_id is None, "thẻ món ở lại"
    assert chocode.asked == [IMAGE] and client.calls == calls + 1, "ảnh lấy từ product-data, một lượt ChoCode"
    [row] = _sent(bot)
    assert "Áo Polo Nam cùng shop rẻ hơn" in row["message_html"] and "~110.000đ" in row["message_html"]
    for junk in ("Miếng dán", "thể thao", "DEAL 2"):
        assert junk not in row["message_html"]
    keyboard = json.loads(row["reply_markup_json"])["inline_keyboard"]
    assert [b["callback_data"] for r in keyboard for b in r] == ["u:dl:101:4"], "bấm món = bot tạo link như tự dán"

    assert _press(bot, button).toast == similar.TOO_SOON, "mỗi khách cách 1 phút"


def test_bam_lai_dung_ket_qua_da_luu_va_khach_khac_khong_bam_duoc(tmp_path):
    chocode = FakeChoCode([_raw(1, 101, "Áo Polo Nam basic", 120_000)])
    clock = Clock()
    bot, _client = _bot(tmp_path, chocode, clock)
    button = [d for d in _buttons(bot.handle_text(USER, "u", LINK, update_id=1, now=NOW)) if d.startswith(similar.CALLBACK)][0]
    _press(bot, button)
    clock.now += 120
    _press(bot, button)
    assert len(chocode.asked) == 1 and len(_sent(bot)) == 2, "trong 3 ngày dùng kết quả đã lưu"
    assert similar.link_item(bot.repo, 222, button.removeprefix(similar.CALLBACK)) is None


def test_chocode_bao_chan_thi_nghi_va_bao_khach_thu_lai(tmp_path):
    chocode = FakeChoCode(error="429 Too Many Requests")
    clock = Clock()
    bot, _client = _bot(tmp_path, chocode, clock)
    button = [d for d in _buttons(bot.handle_text(USER, "u", LINK, update_id=1, now=NOW)) if d.startswith(similar.CALLBACK)][0]
    _press(bot, button)
    [row] = _sent(bot)
    assert "chưa tìm được" in row["message_html"]
    clock.now += 120
    assert _press(bot, button).toast == similar.BUSY and len(chocode.asked) == 1, "bị chặn → nghỉ 6 giờ"


def test_dung_tep_dem_web_khong_goi_chocode_va_khong_co_khoa_thi_khong_hien_nut(tmp_path):
    chocode = FakeChoCode()
    clock = Clock()
    bot, _client = _bot(tmp_path, chocode, clock)
    similar.save_items(tmp_path / "site.json", 0, {8: (clock.now, True, 250_000, [
        similar.Alt(7, 107, "Áo Polo Nam cotton", "x", 150_000, 4.8, 3000)])})
    button = [d for d in _buttons(bot.handle_text(USER, "u", LINK, update_id=1, now=NOW)) if d.startswith(similar.CALLBACK)][0]
    _press(bot, button)
    assert chocode.asked == [] and "Áo Polo Nam cotton" in _sent(bot)[0]["message_html"]

    plain = service(tmp_path / "b", FakeClient(payload()))
    assert plain.similar is None
    assert not any(d.startswith(similar.CALLBACK) for d in _buttons(plain.handle_text(USER, "u", LINK, update_id=1, now=NOW)))


def test_khong_co_mon_nao_thi_noi_ro(tmp_path):
    bot, _client = _bot(tmp_path, FakeChoCode([_raw(2, 102, "Miếng dán logo áo", 30_000)]))
    button = [d for d in _buttons(bot.handle_text(USER, "u", LINK, update_id=1, now=NOW)) if d.startswith(similar.CALLBACK)][0]
    _press(bot, button)
    [row] = _sent(bot)
    assert "Chưa thấy mẫu nào giống" in row["message_html"] and row["reply_markup_json"] is None

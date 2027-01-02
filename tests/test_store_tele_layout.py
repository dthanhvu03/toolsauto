"""Bố cục bot AI Store sắp lại 25/12/2026: một menu một tên gọi, thẻ món bấm một nút ra QR, món hết hàng để riêng,
admin có nhóm Khuyến mãi / Cài đặt và ô tìm món."""

from __future__ import annotations

import pytest

from store import messages as msg
from store.screens.common import main_menu
from tests.test_store_bot import ADMIN, BUYER, _click, _private, bot, repo  # noqa: F401


def _last(telegram):
    return telegram.edits[-1][2], [b for row in telegram.edits[-1][3]["inline_keyboard"] for b in row]


@pytest.mark.parametrize("raw, nice", [
    ("100$ API Claude 30D (FW)", "100$ API Claude 30 ngày"), ("MUSE AI 1B TOKENS ( BH 6H )", "Muse AI 1B tokens"),
    ("Proton VPN 14-28D (FW)", "Proton VPN 14-28 ngày"), ("NordVPN (7 Days)", "NordVPN 7 ngày"),
    ("10M Credit API Claude 1 Tháng - BHF", "10M Credit API Claude 1 tháng"), ("Grok 1M(W1D)", "Grok 1 tháng"),
    ("Gmail - BH Login", "Gmail - BH Login"), ("BHF", "BHF"),
])
def test_ten_mon_de_doc_va_khong_mat_bao_hanh(raw, nice):
    assert msg.nice_name(raw) == nice
    if nice != raw and any(code in raw for code in ("(", "BHF")) and "Days" not in raw:
        assert msg.warranty(raw), "bỏ mã khỏi tên thì thẻ món phải còn dòng bảo hành"


def test_menu_mot_ten_goi_va_ban_phim_cu_van_chay(bot):  # noqa: F811
    store, telegram = bot
    texts = [b["text"] for row in main_menu(True)["keyboard"] for b in row]
    assert texts == [msg.MENU_SHOP, msg.MENU_ORDERS, msg.MENU_ACCOUNT, msg.MENU_SUPPORT, msg.MENU_ADMIN]
    for old, expected in (("👤 Hồ sơ", "Ví & tài khoản"), ("🎁 Ví", "Ví & tài khoản"), ("📦 Đơn hàng của tôi", "đơn"),
                          ("🛒 Mua sản phẩm", "🛒")):
        store.handle_update(_private(BUYER, old))
        assert expected in telegram.texts_to(BUYER)[-1]


def test_the_mon_bam_mot_nut_ra_qr(bot, repo):  # noqa: F811
    store, telegram = bot
    pid = repo.add_product("Capcut Pro 1M (FW)", 39_000, "Mô tả " * 200)
    repo.add_stock(pid, ["a", "b", "c"])
    store.handle_update(_click(BUYER, f"p:{pid}"))
    text, buttons = _last(telegram)
    assert text.index("39.000đ") < text.index("Mô tả") and "<blockquote expandable>" in text
    assert buttons[0] == {"text": msg.READ_BUTTON, "callback_data": "rd", "style": "danger"}
    assert buttons[1] == {"text": "📱 Mua 1 · quét QR 39.000đ", "callback_data": f"bq:{pid}:1", "style": "success"}
    awaiting = repo.get_state(f"await:{BUYER}")
    store.handle_update(_click(BUYER, "rd"))
    assert repo.get_state(f"await:{BUYER}") == awaiting, "bấm nút nhắc không được làm mất bước đang gõ số lượng"
    store.handle_update(_click(BUYER, f"bq:{pid}:1"))
    topup = repo.latest_pending_topup(BUYER)
    assert (topup.amount, topup.intent_product_id) == (39_000, pid) and repo.list_orders(BUYER) == []
    assert repo.get_state(f"step:confirm:{BUYER}")  # phễu vẫn đếm dù bỏ qua màn xác nhận
    repo.cancel_topup(topup.id, "user")
    repo.adjust_balance(BUYER, 39_000, "test", "admin")
    store.handle_update(_click(BUYER, f"p:{pid}"))  # đủ ví: bấm là trừ tiền nên phải qua màn xác nhận
    assert _last(telegram)[1][1]["callback_data"] == f"q:{pid}:1"


def test_mon_het_hang_de_rieng(bot, repo):  # noqa: F811
    store, telegram = bot
    con, het = repo.add_product("ChatGPT Plus", 50_000), repo.add_product("ChatGPT Go", 10_000)
    repo.add_stock(con, ["x"])
    for i in range(8):
        repo.add_stock(repo.add_product(f"NordVPN {i}", 5_000), ["x"])
    store.handle_update(_click(BUYER, "cat:gpt"))
    data = [b["callback_data"] for b in _last(telegram)[1]]
    assert f"p:{con}" in data and f"p:{het}" not in data and "cat:gpt:o" in data
    store.handle_update(_click(BUYER, "cat:gpt:o"))
    data = [b["callback_data"] for b in _last(telegram)[1]]
    assert f"p:{het}" in data and f"p:{con}" not in data and "cat:gpt" in data


def test_ten_bi_cat_thi_ghi_du_trong_tin(bot, repo):  # noqa: F811
    name = "Hotmail Trusted (Graph API) | Live 3-6T"
    store, telegram = bot
    repo.add_stock(repo.add_product(name, 500), ["x"])
    store.handle_update(_click(BUYER, "cat:mail"))
    text, buttons = _last(telegram)
    assert name in text and "Hotmail Trusted | Live 3-6T · 500đ · còn 1" in buttons[0]["text"]


def test_admin_nhom_moi_va_tim_mon(bot, repo):  # noqa: F811
    store, telegram = bot
    pid = repo.add_product("Tài khoản Đồ hoạ Canva 30D", 5_000)
    repo.add_product("NordVPN", 5_000)
    for data, expected in (("adm", {"akm", "aset", "agp", "agf", "agc", "odl:a:0"}), ("akm", {"kma", "cpn", "a:nt", "abt"}),
                           ("aset", {"ahr", "aic", "ak"}), ("agp", {"apf", "afg", "apc"})):
        store.handle_update(_click(ADMIN, data, "boss"))
        assert expected <= {b["callback_data"] for b in _last(telegram)[1]}, data
    store.handle_update(_click(ADMIN, "apf", "boss"))
    for typed in ("do hoa canva", f"#{pid}"):  # không dấu, hoặc số món; gõ tiếp được không phải bấm lại
        store.handle_update(_private(ADMIN, typed, "boss"))
        rows = [m for c, _, m in telegram.sent if c == ADMIN][-1]["inline_keyboard"]
        assert [b["callback_data"] for row in rows for b in row] == [f"a:p:{pid}", "agp"]
    for data in ("akm", "aset", "apf"):
        before = len(telegram.edits)
        store.handle_update(_click(BUYER, data))
        assert len(telegram.edits) == before, "khách không mở được màn admin"

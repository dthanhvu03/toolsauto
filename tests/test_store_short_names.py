"""PLAN-296: tên trên nút chừa lại thời hạn gói, bảo hành viết bằng chữ không bị mất, bản dịch mô tả hết hạn khi nguồn đổi."""

from __future__ import annotations

import pytest

from store import messages as msg
from store.suppliers import TP
from tests.test_store_bot import ADMIN, _click, repo  # noqa: F401
from tests.test_store_for_customer import _buy, _mark, shop  # noqa: F401



@pytest.mark.parametrize("raw, short", [
    ("100M Credit API DeepSeek 30 Ngày - BHF", "API DeepSeek 100M · 30 ngày"),
    ("10M Credit API Claude 1 Tháng - BHF", "API Claude 10M · 1 tháng"),  # cùng họ thì viết cùng kiểu dù tên đã vừa
    ("100$ API Claude 30D (FW)", "100$ API Claude 30 ngày"),
    ("𝐕𝐈𝐏 𝟭. API MUSE - Tạo 250 video 10s - 30D BH 15D", "API Muse 250 video 10s 30 ngày"),
    ("Higgsfield 3 video Genjutsu (Có 1080p) hạn 1 tháng BH 48h", "Higgsfield Genjutsu ×3 1 tháng"),
    ("GPT Business Admin 5 Slot 30D (BH1D)", "GPT Business Admin… 30 ngày"),
    ("Hotmail Trusted (Graph API) | Live 3-6T", "Hotmail Trusted | Live 3-6T"),
    ("MUSE AI 1B TOKEN (NW)", "Muse AI 1B token"),
])
def test_button_name_keeps_what_tells_packages_apart(raw, short):
    assert msg.short_name(raw) == short and len(short) <= msg.BUTTON_NAME_MAX


def test_same_short_name_gets_the_warranty_to_tell_apart(repo):  # noqa: F811
    for name in ("Higgsfield  SEEDANCE 2.6 - 4 VIDEO 30s-1080P - 1 Ngày BH 6H", "Higgsfield SEEDANCE 2.6 - 4 VIDEO 30s - 1 Ngày (BH 5 giờ)"):
        repo.add_stock(repo.add_product(name, 18_000), ["x"])
    products = repo.list_products()
    tags = msg.twin_tags(products)
    assert {msg.product_button(p, tag=tags[p.id]).split(" · ")[0][-8:] for p in products} == {"BH 6 giờ", "BH 5 giờ"}


@pytest.mark.parametrize("raw, promise", [
    ("CapCut Pro Cá Nhân 10-14 Ngày - BH 10 Ngày", "10 ngày"), ("Higgsfield 4 VIDEO 30s - 1 Ngày (BH 5 giờ)", "5 giờ sau khi nhận"),
    ("Autodesk App All 3 Năm BH 1 Năm", "1 năm"), ("Key Windows 10/11 Pro Vĩnh viễn BH 7 ngày", "7 ngày"),
])
def test_warranty_cut_from_the_name_is_still_on_the_card(raw, promise):
    assert "BH" not in msg.nice_name(raw) and "()" not in msg.nice_name(raw)
    assert msg.warranty(raw) == promise


def _row(text):
    return [{"ref": "r1", "name": "Muse 1B", "description": text, "price_vnd": 3_500, "stock": 5}]


def test_translation_lasts_until_the_source_changes(repo):  # noqa: F811
    def sync(text):
        repo.sync_upstream(_row(text), lambda cost, _: cost + 1_000, TP, refresh_description=True)
        return repo.list_products(include_inactive=True)[0]

    product = sync("Mail site: a.com")
    repo.translate_description(product.id, "Trang lấy mã: a.com")
    assert sync("Mail site: a.com").description == "Trang lấy mã: a.com"
    assert sync("").description == "Trang lấy mã: a.com"  # nguồn lỡ trả rỗng: giữ
    assert sync("Mail site: b.com").description == "Mail site: b.com"
    assert sync("Mail site: c.com").description == "Mail site: c.com"
    repo.update_product(product.id, description="Shop tự viết")  # admin tự viết thì nguồn không bao giờ đè
    assert sync("Mail site: d.com").description == "Shop tự viết"


def test_admin_edit_after_translation_is_never_replaced(repo):  # noqa: F811
    repo.sync_upstream(_row("gốc"), lambda cost, _: cost + 1_000, TP, refresh_description=True)
    pid = repo.list_products(include_inactive=True)[0].id
    repo.translate_description(pid, "dịch")
    repo.update_product(pid, description="Shop tự viết")
    repo.sync_upstream(_row("gốc mới"), lambda cost, _: cost + 1_000, TP, refresh_description=True)
    assert repo.get_product(pid).description == "Shop tự viết"


def test_orders_of_one_customer_only(shop):  # noqa: F811
    bot, telegram, pid = shop
    first, other, second, mine = (_buy(bot, pid, nonce=f"n{i}") for i in range(4))
    _mark(bot, first, "Lan 0909 123 456")
    _mark(bot, other, "Lan Anh 0911 222 333")
    _mark(bot, second, "chị lan +84 909.123.456")
    bot.handle_update(_click(ADMIN, f"odv:{first.id}:a:0"))
    assert f"frc:{first.id}:l" in str(telegram.edits[-1]) and f"odl:a:0:{ADMIN}" not in str(telegram.edits[-1])
    bot.handle_update(_click(ADMIN, f"frc:{first.id}:l"))
    shown = str(telegram.sent[-1])
    assert "2 đơn" in shown and all(f"odv:{o.id}:" in shown for o in (first, second))
    assert not any(f"odv:{o.id}:" in shown for o in (other, mine))
    bot.handle_update(_click(ADMIN, f"frc:{mine.id}:s"))  # không ghi tên thì không có «khách này»
    bot.handle_update(_click(ADMIN, f"odv:{mine.id}:a:0"))
    assert "Mọi đơn của khách này" not in str(telegram.edits[-1])

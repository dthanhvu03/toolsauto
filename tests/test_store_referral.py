"""Link trang dịch vụ trong mô tả món nguồn được đổi thành link giới thiệu của shop (PLAN-302)."""
import pytest

from store import referral
from store.db import StoreRepository
from store.suppliers import MITA

LINKS = referral.parse("https://wibi.pro/?ref=ABC123, rác, http://khong-https.com/?ref=1, https://thieu-ma.com/")
REF = "https://wibi.pro/?ref=ABC123"


@pytest.mark.parametrize(("text", "expected"), [
    ("🌐 Dùng tại: https://wibi.pro", f"🌐 Dùng tại: {REF}"),
    ("Vào http://www.wibi.pro/ rồi nhập code.", f"Vào {REF} rồi nhập code."),
    ("Mở https://WIBI.PRO.", f"Mở {REF}."),
    ("🎬 WIBI.PRO – Tạo video", "🎬 WIBI – Tạo video"),
    (f"Đã có mã: {REF}", f"Đã có mã: {REF}"),
    ("API: https://wibi.pro/docs", "API: https://wibi.pro/docs"),
    ("Đội ngũ Vibi.pro, hỏi a@wibi.pro", "Đội ngũ Vibi.pro, hỏi a@wibi.pro"),
])
def test_doi_link(text, expected):
    assert referral.apply(text, LINKS) == expected
    assert referral.apply(expected, LINKS) == expected, "gắn lại lần nữa không đổi gì"


def test_chi_nhan_link_https_co_ma():
    assert LINKS == {"wibi.pro": REF}
    assert referral.parse("") == {} and referral.apply("https://wibi.pro", {}) == "https://wibi.pro"


def test_dong_bo_nguon_gan_ma_ca_mon_moi_lan_mon_cu(tmp_path):
    path = str(tmp_path / "store.sqlite")
    row = {"id": "m1", "ref": "m1", "name": "Muse 100 video", "price_vnd": 10_000, "stock": 5,
           "description": "Dùng tại: https://wibi.pro"}
    sync = {"price_fn": lambda cost, _id: cost + 1_000, "supplier": MITA, "refresh_description": True}
    plain = StoreRepository(path)
    plain.migrate()
    plain.sync_upstream([row], **sync)
    with_ref = StoreRepository(path, LINKS)
    with_ref.sync_upstream([row, {**row, "id": "m2", "ref": "m2"}], **sync)
    found = [p.description for p in with_ref.list_products(include_inactive=True)]
    assert found == [f"Dùng tại: {REF}"] * 2

"""Mã giảm FB/IG lấy ngay trên web (PLAN-214): link không hoàn tiền, chống spam nhiều lớp. Không gọi mạng."""

from __future__ import annotations

import json
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from store_bot.api_server import create_app
from store_bot.config import Settings
from store_bot.db import StoreRepository
from store_bot.site import deals_html
from store_bot.site import meta_links as ml
from store_bot.site.deals import DealFeed
from store_bot.site.meta_links import MetaLinks
from tests.test_store_site_proof import NOW
from tests.test_store_site_ui import _settings

LINK = "https://shopee.vn/Ao-thun-i.111.222"
T0 = 1_796_900_000.0  # 10/12/2026 ~ 17h giờ VN


class Clock:
    def __init__(self, now: float = T0):
        self.now = now

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def _signer(calls: list, ok: bool = True):
    def sign(url: str, preset: str) -> str | None:
        calls.append((url, preset))
        return f"https://s.shopee.vn/an_redir?x=1&fb_content_id={len(calls)}" if ok else None
    return sign


def _links(tmp_path=None, ok=True, resolve=None, clock=None):
    calls: list = []
    clock = clock or Clock()
    links = MetaLinks(_signer(calls, ok), "17312340000", resolve=resolve,
                      cache_path=(tmp_path / "meta.json") if tmp_path else None, clock=clock, sleep=clock.sleep)
    return links, calls, clock


def test_off_without_affipad_or_affiliate():
    assert MetaLinks(None, "17312340000", cache_path=None).make("1.1.1.1", LINK, "fb").status == "off"
    assert MetaLinks(lambda u, p: u, "", cache_path=None).make("1.1.1.1", LINK, "fb").status == "off"


def test_signs_owner_link_without_customer_and_reuses_it(tmp_path):
    links, calls, _ = _links(tmp_path)
    first = links.make("1.1.1.1", f"xem nè {LINK}?sp_atk=abc", "fb")
    assert first.status == "ok" and first.voucher and (first.shop_id, first.item_id) == (111, 222)
    plain, preset = calls[0]
    query = parse_qs(urlparse(plain).query)
    assert preset == "fb_reels" and query["sub_id"] == ["WEBMAGIA"] and query["affiliate_id"] == ["17312340000"]
    assert query["origin_link"] == ["https://shopee.vn/product/111/222"]
    # người khác hỏi cùng món, cùng kênh trong ngày: không ký thêm (spam cùng món không tốn lượt)
    assert links.make("2.2.2.2", LINK, "fb").url == first.url and len(calls) == 1
    assert links.make("2.2.2.2", LINK, "ig").status == "ok" and calls[-1][1] == "ig_reels"
    saved = json.loads((tmp_path / "meta.json").read_text())
    assert saved["count"] == 2 and len(saved["links"]) == 2
    again, more, _ = _links(tmp_path)  # restart: đọc lại tệp, không ký lại, vẫn đếm tiếp
    assert again.make("3.3.3.3", LINK, "fb").url == first.url and not more


def test_rejects_non_shopee_and_bad_channel():
    links, calls, _ = _links()
    assert links.make("1.1.1.1", "https://evil.example/i.1.2", "fb").status == "bad_link"
    assert links.make("1.1.1.1", "chào shop", "fb").status == "bad_link"
    assert links.make("1.1.1.1", LINK, "tiktok").status == "bad_link"
    assert not calls


def test_per_ip_new_link_limit_and_window():
    links, calls, clock = _links()
    for i in range(ml.NEW[0]):
        assert links.make("9.9.9.9", f"https://shopee.vn/x-i.1.{i + 1}", "fb").status == "ok"
    assert links.make("9.9.9.9", "https://shopee.vn/x-i.1.99", "fb").status == "limit"
    assert links.make("8.8.8.8", "https://shopee.vn/x-i.1.99", "fb").status == "ok"  # IP khác vẫn được
    assert links.make("9.9.9.9", "https://shopee.vn/x-i.1.1", "fb").status == "ok"  # món đã có link: không tính lượt mới
    clock.now += ml.NEW[1] + 1
    assert links.make("9.9.9.9", "https://shopee.vn/x-i.1.98", "fb").status == "ok"
    assert len(calls) == ml.NEW[0] + 2


def test_per_ip_ask_limit_counts_cached_hits_too():
    links, _, _ = _links()
    results = [links.make("7.7.7.7", LINK, "fb").status for _ in range(ml.ASK[0] + 1)]
    assert results[:-1] == ["ok"] * ml.ASK[0] and results[-1] == "limit"


def test_daily_cap_then_new_day(monkeypatch, tmp_path):
    monkeypatch.setattr(ml, "DAILY_CAP", 3)
    links, calls, clock = _links(tmp_path)
    for i in range(3):
        assert links.make(f"5.5.5.{i}", f"https://shopee.vn/x-i.2.{i + 1}", "fb").status == "ok"
    assert links.make("5.5.5.9", "https://shopee.vn/x-i.2.50", "fb").status == "full"
    assert links.make("5.5.5.9", "https://shopee.vn/x-i.2.1", "fb").status == "ok"  # link đã có vẫn trả
    assert _links(tmp_path, clock=Clock(clock.now))[0].make("6.6.6.6", "https://shopee.vn/x-i.2.51", "fb").status == "full"
    clock.now += 86400  # sang ngày mới giờ VN: đếm lại, link cũ bỏ
    assert links.make("5.5.5.9", "https://shopee.vn/x-i.2.50", "fb").status == "ok" and len(calls) == 4


def test_signing_is_serialized_with_gap():
    links, _, clock = _links()
    start = clock.now
    links.make("1.0.0.1", "https://shopee.vn/x-i.3.1", "fb")
    links.make("1.0.0.2", "https://shopee.vn/x-i.3.2", "fb")
    assert clock.now - start >= ml.GAP


def test_unsigned_falls_back_to_plain_link_and_is_not_cached():
    links, calls, _ = _links(ok=False)
    result = links.make("1.1.1.1", LINK, "fb")
    assert result.status == "ok" and not result.voucher and "sub_id=WEBMAGIA" in result.url
    links.make("1.1.1.2", LINK, "fb")
    assert len(calls) == 2  # thử ký lại lần sau, nhưng vẫn tính vào trần ngày


def test_short_link_resolved_once_and_counts_as_new():
    seen = []

    def resolve(url):
        seen.append(url)
        return (44, 55)
    links, calls, _ = _links(resolve=resolve)
    assert links.make("1.1.1.1", "https://s.shopee.vn/AbCd123", "ig").item_id == 55
    assert links.make("1.1.1.2", "https://s.shopee.vn/AbCd123", "ig").status == "ok"
    assert seen == ["https://s.shopee.vn/AbCd123"] and len(calls) == 1
    assert MetaLinks(lambda u, p: u, "1", cache_path=None).make("1.1.1.1", "https://s.shopee.vn/Zz", "fb").status == "bad_link"


def _client(tmp_path, links):
    repo = StoreRepository(str(tmp_path / "store.sqlite"))
    repo.migrate()
    settings = Settings(bot_token="t", admin_ids=frozenset({1}), api_public_url="https://api.example.com",
                        deals_db_path=str(tmp_path / "none.sqlite"), sepay_webhook_key="sepay-secret")
    host = sorted(settings.site_hosts)[0]
    return TestClient(create_app(settings, repo, telegram=None, meta=links)), host


def test_shortens_through_bridge_before_signing_and_falls_back():
    """Chủ bot 10/12: web ra link s.shopee.vn như bot; cầu nối lỗi / không có link thì ký an_redir."""
    calls: list = []
    asked: list = []
    clock = Clock()

    def shorten(url, sub_id):
        asked.append((url, sub_id))
        return "https://s.shopee.vn/AbC123" if len(asked) == 1 else None

    links = MetaLinks(_signer(calls, True), "17312340000", cache_path=None, clock=clock, sleep=clock.sleep,
                      shorten=shorten)
    assert links.make("1.1.1.1", LINK, "fb").voucher
    assert asked[0] == ("https://shopee.vn/product/111/222", "WEBMAGIA") and calls[0][0] == "https://s.shopee.vn/AbC123"
    assert links.make("1.1.1.1", LINK, "ig").voucher and "an_redir" in calls[1][0]  # cầu nối không trả link

    def broken(url, sub_id):
        raise OSError("bridge down")

    links = MetaLinks(_signer(calls, True), "17312340000", cache_path=None, clock=clock, sleep=clock.sleep,
                      shorten=broken)
    assert links.make("2.2.2.2", LINK, "fb").voucher and "an_redir" in calls[-1][0]

def test_route_returns_link_and_bot_upsell(tmp_path):
    links, _, _ = _links()
    client, host = _client(tmp_path, links)
    head = {"host": host, "origin": f"https://{host}", "content-type": "application/json"}
    ok = client.post("/ma-giam", headers=head, content=json.dumps({"link": LINK, "kenh": "fb", "hp": ""}))
    data = ok.json()
    assert ok.status_code == 200 and data["ok"] and data["voucher"] and data["url"].startswith("https://")
    assert data["bot"] == "https://t.me/zt_shopee_bot?start=w_111_222" and ok.headers["cache-control"] == "no-store"
    bad = client.post("/ma-giam", headers=head, content=json.dumps({"link": "abc", "kenh": "fb"}))
    assert bad.status_code == 400 and bad.json()["code"] == "bad_link" and "url" not in bad.json()
    assert bad.json()["bot"] == "https://t.me/zt_shopee_bot?start=web"


def test_route_guards(tmp_path):
    links, calls, _ = _links()
    client, host = _client(tmp_path, links)
    body = json.dumps({"link": LINK, "kenh": "fb"})
    json_head = {"host": host, "content-type": "application/json"}
    assert client.get("/ma-giam", headers={"host": host}).status_code == 405
    assert client.post("/ma-giam", headers={**json_head, "origin": "https://evil.example"}, content=body).status_code == 403
    assert client.post("/ma-giam", headers=json_head, content=body).status_code == 403  # không có Origin
    head = {**json_head, "origin": f"https://{host}"}
    assert client.post("/ma-giam", headers={**head, "content-type": "text/plain"}, content=body).status_code == 415
    assert client.post("/ma-giam", headers=head, content="x" * 3000).status_code == 413
    assert client.post("/ma-giam", headers=head, content="{").status_code == 400
    trap = json.dumps({"link": LINK, "kenh": "fb", "hp": "bot điền"})
    assert client.post("/ma-giam", headers=head, content=trap).status_code == 400
    assert not calls


def test_home_has_form_and_no_cashback_note():
    page = deals_html(_settings(), DealFeed((), NOW), now=NOW)
    assert page.count('type="url"') == 1, "chỉ một ô dán link"
    assert page.index('id="link"') < page.index('data-kenh="fb"') < page.index('class="mg-notes"')  # nút mã + lưu ý dưới ô
    assert 'data-kenh="ig"' in page and 'class="vouch"' not in page  # bỏ khối mã giảm riêng
    # ô dán lên trước số liệu bot; lịch sale Tết xuống sau lưới deal
    assert page.index('id="link"') < page.index('class="hero proof-band"')  # PLAN-218: số liệu dưới hero
    assert "không hoàn tiền" in page and "xoá đi rồi mở lại bằng link" in page
    assert 'id="mg-hp"' in page and 'tabindex="-1"' in page


def test_tet_and_flash_pages_have_their_own_voucher_box():
    from store_bot.site import flash_html, tet_html
    from store_bot.site.flash import EMPTY

    for page in (tet_html(_settings(), DealFeed((), NOW), now=NOW), flash_html(_settings(), EMPTY, now=NOW)):
        assert page.count('id="mg"') == 1 and 'class="mg-link"' in page and 'class="pastebtn mg-pastebtn"' in page
        assert 'data-kenh="fb"' in page and 'data-kenh="ig"' in page and "không hoàn tiền" in page
        assert "Mua qua bot" in page.split('class="mg-notes"')[1]  # nhắc đường có hoàn tiền


def test_floating_voucher_button_on_every_page():
    """PLAN-215: mọi trang có nút nổi; trang chưa có ô lấy mã thì có bảng chứa đúng một ô."""
    from store_bot.site import flash_html, outfits_html, tet_html, tiktok_html
    from store_bot.site.flash import EMPTY
    from tests.test_store_site_ui import TIKTOK

    inline = {"home": deals_html(_settings(), DealFeed((), NOW), now=NOW),
              "tet": tet_html(_settings(), DealFeed((), NOW), now=NOW), "flash": flash_html(_settings(), EMPTY, now=NOW)}
    sheet = {"tiktok": tiktok_html(_settings(), TIKTOK), "outfits": outfits_html(_settings(), (), now=NOW)}
    for name, page in {**inline, **sheet}.items():
        assert page.count('id="mg-fab"') == 1, name
        assert page.count('id="mg"') == 1 and page.count('id="mg-out"') == 1, name  # id ô không bị trùng
        assert "__MG_" not in page, name
    for name, page in inline.items():
        assert 'id="mg-sheet"' not in page, name
    for name, page in sheet.items():
        body = page.split('id="mg-sheet"')[1]
        assert 'data-kenh="fb"' in body and 'class="mg-link"' in body and "không hoàn tiền" in body, name

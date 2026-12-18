"""Mã giảm giá shop trên thẻ deal, đọc qua cầu nối shopee-mcp (chủ bot duyệt 09/12). Không gọi mạng."""

from __future__ import annotations

from store_bot.site import deals_html
from store_bot.site.deals import DealFeed
from store_bot.site.shop_vouchers import COOLDOWN, REFRESH, ShopVoucher, ShopVouchers, best, parse
from tests.test_store_site_proof import NOW, _deal
from tests.test_store_site_ui import _settings

T = NOW.timestamp()
# Dạng thật lượt thử 09/12 (shop HAPAS), tiền nhân 100.000.
ROWS = [{"code": "HAPADCDT5", "discount_percentage": 0, "discount_value": 15000000000, "discount_cap": 0,
         "min_spend": 70000000000, "end_time": int(T) + 3600, "percentage_used": 21},
        {"code": "HAPASHPM4", "discount_percentage": 10, "discount_value": 0, "discount_cap": 7000000000,
         "min_spend": 30000000000, "end_time": int(T) + 86400, "percentage_used": 10},
        {"code": "SLVCS955", "discount_percentage": 10, "discount_value": 0, "discount_cap": 7000000000,
         "min_spend": 0, "end_time": int(T) + 86400, "percentage_used": 99},
        {"code": "<b>x</b>", "discount_percentage": 50, "end_time": int(T) + 86400}]


def test_parse_and_pick_usable_voucher():
    found = parse(ROWS)
    assert [v.code for v in found] == ["HAPADCDT5", "HAPASHPM4", "SLVCS955"]  # mã lạ bị bỏ
    assert found[0].value == 150_000 and found[1].cap == 70_000 and found[1].min_spend == 300_000
    assert best(found, 497_001, T).code == "HAPASHPM4"  # chưa đủ 700K; SLVCS955 đã dùng 99%
    assert best(found, 800_000, T).code == "HAPADCDT5"  # −150K hơn −70K
    assert best(found, 100_000, T) is None
    assert best(found, 800_000, T + 7200).code == "HAPASHPM4"  # mã −150K hết hạn


class Fetch:
    def __init__(self, error: str | None = None):
        self.calls: list[int] = []
        self.error = error

    def __call__(self, shop_id: int) -> list[dict]:
        self.calls.append(shop_id)
        if self.error:
            raise RuntimeError(self.error)
        return ROWS


def test_reads_each_shop_once_spaced_and_cached(tmp_path):
    clock, sleeps, fetch = [T], [], Fetch()
    source = ShopVouchers(fetch, cache_path=tmp_path / "v.json", clock=lambda: clock[0], sleep=sleeps.append,
                          background=False)
    source.want([1, 2, 1])
    assert fetch.calls == [1, 2] and len(sleeps) == 1 and 60 <= sleeps[0] <= 120
    source.want([1, 2])
    assert fetch.calls == [1, 2]  # chưa tới hạn đọc lại
    again = ShopVouchers(Fetch(), cache_path=tmp_path / "v.json", clock=lambda: clock[0], background=False)
    assert again.best_for(1, 497_001).code == "HAPASHPM4"
    clock[0] += REFRESH + 1
    source.want([1])
    assert fetch.calls == [1, 2, 1]


def test_block_signal_stops_and_rests(tmp_path):
    clock, fetch = [T], Fetch("auth_required")
    source = ShopVouchers(fetch, cache_path=None, clock=lambda: clock[0], sleep=lambda s: None, background=False)
    source.want([1, 2, 3])
    assert fetch.calls == [1]  # dừng ngay ở shop đầu
    source.want([2, 3])
    assert fetch.calls == [1]
    clock[0] += COOLDOWN + 1
    source.want([2])
    assert fetch.calls == [1, 2]


def test_card_shows_voucher_and_copy_button():
    deal = _deal(1, 497_001, 14_599, "Túi HAPAS")
    voucher = ShopVoucher("HAPASHPM4", 10, 0, 70_000, 300_000, int(T) + 86400, 10)
    page = deals_html(_settings(), DealFeed((deal,), NOW), now=NOW, voucher_of=lambda d: voucher)
    assert "Mã shop <b>−49,7K</b>" in page and 'title="Mã shop −10% tối đa 70K, đơn từ 300K.' in page
    assert 'data-code="HAPASHPM4"' in page
    assert 'class="vc"' not in deals_html(_settings(), DealFeed((deal,), NOW), now=NOW)


def test_ask_puts_pasted_shop_first_and_reports_status(tmp_path):
    clock, fetch = [T], Fetch()
    source = ShopVouchers(fetch, cache_path=None, clock=lambda: clock[0], sleep=lambda s: None, background=False)
    assert source.status(9) == "pending"
    source._busy = True  # đang đọc lô deal: hàng đợi giữ lại, khách dán link chen lên đầu
    source.want([1, 2, 3])
    source.ask(9)
    assert source._queue == [9, 1, 2, 3]
    source._busy = False
    source.ask(9)
    assert fetch.calls == [9, 1, 2, 3] and source.status(9) == "ok"
    assert ShopVouchers(None, cache_path=None).status(9) == "off"
    blocked = ShopVouchers(Fetch("captcha"), cache_path=None, clock=lambda: clock[0], sleep=lambda s: None, background=False)
    blocked.ask(5)
    assert blocked.status(6) == "rest" and blocked._queue == []


def test_site_api_shop_vouchers_sorted_by_saving(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from store_bot.api_server import create_app
    from store_bot.db import StoreRepository
    import store_bot.api_server as api
    repo = StoreRepository(str(tmp_path / "store.sqlite"))
    repo.migrate()
    source = ShopVouchers(Fetch(), cache_path=None, clock=lambda: T, sleep=lambda s: None, background=False)
    client = TestClient(create_app(_settings(), repo, telegram=None, shop_vouchers=source))
    monkeypatch.setattr(api.time, "time", lambda: T)  # mốc giờ của mã mẫu
    body = client.get("/api/site/shop-vouchers", params={"shop": 7, "price": 800_000}).json()
    assert body["status"] == "ok"
    assert [(v["code"], v["saving"]) for v in body["vouchers"]][:2] == [("HAPADCDT5", 150_000), ("HAPASHPM4", 70_000)]
    assert client.get("/api/site/shop-vouchers", params={"shop": 0}).json()["status"] == "bad"

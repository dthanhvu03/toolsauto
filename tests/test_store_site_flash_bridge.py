"""Giá Flash qua cầu nối shopee-mcp (chủ bot duyệt 09/12): một lượt mỗi khung, lệch giờ, nghỉ khi bị chặn. Không gọi mạng."""

from __future__ import annotations

from datetime import datetime, timezone

from store_bot.config import load_settings
from store_bot.site.flash import build_feed
from store_bot.site.flash_bridge import COOLDOWN, BridgeFlash, BridgeFlashError, delay_for, prices_for
from tests.test_store_site_flash_prices import LIVE, T, _row

FEED = build_feed([_row(1, LIVE), _row(2, LIVE)], datetime.fromtimestamp(T, timezone.utc))
PROMO = "531478455341635"


def _flash(start: int = LIVE) -> dict:
    # Dạng thật lượt thử 09/12 (rút gọn): giá nhân 100.000.
    return {"sessions": [{"promotionid": PROMO, "start": start, "end": start + 10_800},
                         {"promotionid": "999", "start": start + 10_800, "end": start + 21_600}],
            "items": [{"item_id": "1", "shop_id": "77", "price": "12400000000", "price_before": "25000000000",
                       "stock": "193", "promotionid": PROMO},
                      {"item_id": "2", "shop_id": "77", "price": "924400000", "price_before": "3100000000",
                       "stock": "0", "promotionid": PROMO},
                      {"item_id": "5", "shop_id": "77", "price": "100000000", "price_before": None, "stock": "3",
                       "promotionid": "999"}]}


class Fetch:
    def __init__(self, error: str | None = None):
        self.calls, self.error = 0, error

    def __call__(self) -> dict:
        self.calls += 1
        if self.error:
            raise BridgeFlashError(self.error)
        return _flash()


def test_prices_only_for_live_session():
    found = prices_for(_flash(), LIVE, 1.0)
    assert set(found) == {1, 2}
    assert found[1].price == 124_000 and found[1].strike == 250_000 and found[1].in_stock
    assert found[2].price == 9_244 and not found[2].in_stock
    assert prices_for(_flash(), LIVE + 1, 1.0) == {}  # không thấy phiên đúng giờ: không đoán


def test_once_per_slot_after_jitter(tmp_path):
    clock = [LIVE + delay_for(LIVE) - 1]
    fetch = Fetch()
    bridge = BridgeFlash(fetch, cache_path=tmp_path / "b.json", clock=lambda: clock[0], background=False)
    bridge.want(FEED)
    assert fetch.calls == 0  # chưa qua độ lệch
    clock[0] += 2
    bridge.want(FEED)
    bridge.want(FEED)
    assert fetch.calls == 1 and bridge.get(1, LIVE).price == 124_000 and bridge.get(1, LIVE + 1) is None
    again = BridgeFlash(Fetch(), cache_path=tmp_path / "b.json", clock=lambda: clock[0], background=False)
    again.want(FEED)
    assert again.get(1, LIVE).price == 124_000  # restart: giữ giá, không mở lại trang


def test_jitter_between_two_and_nine_minutes():
    assert all(120 <= delay_for(LIVE + n * 3600) < 540 for n in range(50))


def test_block_signal_rests_for_hours(tmp_path):
    clock = [LIVE + 600]
    fetch = Fetch("auth_required")
    bridge = BridgeFlash(fetch, cache_path=None, clock=lambda: clock[0], background=False)
    bridge.want(FEED)
    assert fetch.calls == 1 and bridge.get(1, LIVE) is None
    later = build_feed([_row(1, LIVE + 10_800)], datetime.fromtimestamp(LIVE + 10_800, timezone.utc))
    clock[0] = LIVE + 10_800 + 600
    bridge.want(later)
    assert fetch.calls == 1  # khung sau vẫn đang nghỉ
    clock[0] = LIVE + 600 + COOLDOWN + 1
    late = build_feed([_row(1, clock[0] - 600)], datetime.fromtimestamp(clock[0], timezone.utc))
    bridge.want(late)
    assert fetch.calls == 2


def test_ordinary_error_waits_for_next_slot_only(tmp_path):
    clock = [LIVE + 600]
    fetch = Fetch("timeout")
    bridge = BridgeFlash(fetch, cache_path=None, clock=lambda: clock[0], background=False)
    bridge.want(FEED)
    bridge.want(FEED)
    assert fetch.calls == 1
    nxt = LIVE + 10_800
    clock[0] = nxt + 600
    bridge.want(build_feed([_row(1, nxt)], datetime.fromtimestamp(clock[0], timezone.utc)))
    assert fetch.calls == 2


def test_settings_bridge_url():
    assert load_settings({"STORE_BOT_TOKEN": "t", "STORE_ADMIN_IDS": "1"}).flash_bridge_url == "http://192.168.112.1:9224"
    assert load_settings({"STORE_BOT_TOKEN": "t", "STORE_ADMIN_IDS": "1", "STORE_FLASH_BRIDGE_URL": "off"}).flash_bridge_url == ""

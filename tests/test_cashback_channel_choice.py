"""Tin chọn mã FB/IG: ký khi bấm, một chữ ký mỗi kênh mỗi ngày, nút cũ và nút của người khác không tạo link."""

import json
from datetime import datetime, timedelta, timezone

from cashback_bot.affipad import is_meta_signed
from cashback_bot.messages import CHOICE_EXPIRED
from tests.test_cashback_bot import NOW, FakeClient, choose, payload, service


def _bot(tmp_path, pad):
    bot = service(
        tmp_path, FakeClient(payload()), affipad_fb_voucher_enabled=True,
        affipad_api_key="k", affipad_tool_id="t", affipad_tracking_preset="fb_reels",
    )
    bot.affipad = pad
    return bot


class Pad:
    def __init__(self, signed=True):
        self.calls = []
        self.signed = signed

    def sign_tracking_only(self, url, *, preset="fb_reels"):
        self.calls.append(preset)
        if not self.signed:
            return None
        channel = "ig" if preset == "ig_reels" else "fb"
        return url + f"&fb_content_id=x&encrypted_payload=y&sm_sig_id=z&channel_type={channel}"


def test_hai_kenh_moi_kenh_mot_chu_ky(tmp_path, monkeypatch):
    monkeypatch.setattr("cashback_bot.service.shorten_shopee_url", lambda *a, **k: None)
    pad = Pad()
    bot = _bot(tmp_path, pad)
    reply = bot.handle_text(111, "buyer", "https://shopee.vn/product/9/8", update_id=1, now=NOW)
    fb = choose(bot, reply, channel="fb", update_id=2)
    ig = choose(bot, reply, channel="ig", update_id=3)
    again = choose(bot, reply, channel="fb", update_id=4)
    assert pad.calls == ["fb_reels", "ig_reels"]
    assert again.button_url == fb.button_url
    assert is_meta_signed(fb.button_url) and is_meta_signed(ig.button_url)
    assert "14.000đ" not in fb.text and "14.000đ" not in ig.text
    with bot.repo.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM link_requests WHERE link_status='created'").fetchone()[0] == 2


def test_ky_that_bai_van_co_link_va_khong_ky_lai_trong_ngay(tmp_path, monkeypatch):
    monkeypatch.setattr("cashback_bot.service.shorten_shopee_url", lambda *a, **k: None)
    pad = Pad(signed=False)
    bot = _bot(tmp_path, pad)
    reply = bot.handle_text(111, "buyer", "https://shopee.vn/product/9/8", update_id=1, now=NOW)
    first = choose(bot, reply, update_id=2)
    second = choose(bot, reply, update_id=3)
    assert first.button_url and first.button_url.startswith("https://")
    assert "Chưa gắn được mã" in first.text
    assert second.button_url == first.button_url
    assert pad.calls == ["fb_reels"]


def test_nut_cua_nguoi_khac_va_nut_cu_khong_tao_link(tmp_path, monkeypatch):
    monkeypatch.setattr("cashback_bot.service.shorten_shopee_url", lambda *a, **k: None)
    pad = Pad()
    bot = service(
        tmp_path, FakeClient(payload()), affipad_fb_voucher_enabled=True,
        affipad_api_key="k", affipad_tool_id="t",
        allowed_telegram_ids=frozenset({111, 222}),
    )
    bot.affipad = pad
    reply = bot.handle_text(111, "buyer", "https://shopee.vn/product/9/8", update_id=1, now=NOW)
    stolen = choose(bot, reply, user=222, update_id=2)
    assert stolen.text == "" and not stolen.button_url and pad.calls == []
    choice_id = reply.inline_keyboard[0][0][1].rsplit(":", 1)[-1]
    payload_choice = json.loads(bot.repo.get_state(f"ch:{choice_id}"))
    payload_choice["created_at"] = (datetime.now(timezone.utc) - timedelta(minutes=31)).strftime("%Y-%m-%dT%H:%M:%SZ")
    bot.repo.set_state(f"ch:{choice_id}", json.dumps(payload_choice))
    expired = choose(bot, reply, update_id=3)
    assert expired.text == CHOICE_EXPIRED and not expired.button_url and pad.calls == []

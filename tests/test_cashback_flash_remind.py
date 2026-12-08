"""PLAN-205 Đợt 4: nhắc giờ Flash Sale từ nút 🔔 trên chondogiadung.id.vn/flash-sale."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from cashback_bot import flash_remind
from tests.test_cashback_bot import NOW, FakeClient, payload, service

SLOT = int((NOW + timedelta(hours=2)).replace(minute=0, second=0).timestamp())  # giờ tròn sắp tới


def _bot(tmp_path):
    return service(tmp_path, FakeClient(payload()))


def _rows(bot):
    return json.loads(bot.repo.get_state(flash_remind.KEY) or "[]")


def _queued(bot):
    with bot.repo.connect() as conn:
        return conn.execute("SELECT chat_id, message_html, reply_markup_json, category FROM admin_notifications "
                            "WHERE event_type = ?", (flash_remind.EVENT_TYPE,)).fetchall()


def test_parse_start():
    assert flash_remind.parse_start(f"/start f_{SLOT}_9_8") == (SLOT, 9, 8)
    assert flash_remind.parse_start("/start f_123_9_8") is None
    assert flash_remind.parse_start(f"/start f_{SLOT}_9_x") is None
    assert flash_remind.parse_start(f"hello f_{SLOT}_9_8") is None


def test_start_hen_nhac_tra_the_link_va_nut_huy(tmp_path):
    bot = _bot(tmp_path)
    reply = bot.handle_text(111, "a", f"/start f_{SLOT}_9_8", update_id=1, now=NOW)
    assert "Đã hẹn nhắc Flash Sale" in reply.text and "Áo Polo Nam" in reply.text
    assert reply.inline_keyboard[-1] == (("🔕 Huỷ nhắc món này", f"u:fr:x:{SLOT}:8"),)
    assert _rows(bot) == [{"u": 111, "s": SLOT, "shop": 9, "item": 8}]
    assert bot.repo.get_state("src:111") == "web"
    again = bot.handle_text(111, "a", f"/start f_{SLOT}_9_8", update_id=2, now=NOW)
    assert "đã hẹn nhắc món này" in again.text and len(_rows(bot)) == 1


def test_khung_da_mo_hoac_sai_thi_khong_hen(tmp_path):
    bot = _bot(tmp_path)
    past = int((NOW - timedelta(hours=1)).replace(minute=0, second=0).timestamp())
    far = SLOT + 3 * 24 * 3600
    for update_id, slot in enumerate((past, far, SLOT + 60), start=1):
        reply = bot.handle_text(111, "a", f"/start f_{slot}_9_8", update_id=update_id, now=NOW)
        assert "không hẹn nhắc" in reply.text and "Áo Polo Nam" in reply.text
    assert _rows(bot) == []


def test_gioi_han_lich_moi_khach(tmp_path):
    bot = _bot(tmp_path)
    for item in range(1, flash_remind.MAX_PENDING + 1):
        flash_remind.add(bot.repo, 111, SLOT, 9, item, NOW)
    text = flash_remind.add(bot.repo, 111, SLOT, 9, 99, NOW)
    assert "đủ giới hạn" in text and len(_rows(bot)) == flash_remind.MAX_PENDING
    assert "Đã hẹn" in flash_remind.add(bot.repo, 222, SLOT, 9, 99, NOW), "giới hạn tính riêng từng khách"


def test_toi_gio_gom_mot_tin_co_luu_y_va_khong_gui_lap(tmp_path):
    bot = _bot(tmp_path)
    bot.handle_text(111, "a", f"/start f_{SLOT}_9_8", update_id=1, now=NOW)
    flash_remind.add(bot.repo, 111, SLOT, 9, 7, NOW)
    start = datetime.fromtimestamp(SLOT, timezone.utc)
    assert flash_remind.tick(bot.repo, start - timedelta(minutes=6)) == 0 and _queued(bot) == []
    assert flash_remind.tick(bot.repo, start - timedelta(minutes=4)) == 1
    assert flash_remind.tick(bot.repo, start - timedelta(minutes=3)) == 0
    (chat, text, markup, category), = _queued(bot)
    assert chat == 111 and category == "flash"
    assert "Còn 5 phút nữa Flash Sale" in text and "1. Áo Polo Nam" in text and "2. Món bạn đã chọn" in text
    assert "xoá khỏi giỏ" in text and "thêm giỏ" in text
    buttons = [b["callback_data"] for row in json.loads(markup)["inline_keyboard"] for b in row]
    assert buttons == ["u:dl:9:8", "u:dl:9:7"] and _rows(bot) == []


def test_bot_tat_qua_gio_thi_bo_khong_gui_muon(tmp_path):
    bot = _bot(tmp_path)
    flash_remind.add(bot.repo, 111, SLOT, 9, 8, NOW)
    late = datetime.fromtimestamp(SLOT, timezone.utc) + timedelta(minutes=11)
    assert flash_remind.tick(bot.repo, late) == 0 and _queued(bot) == [] and _rows(bot) == []


def test_huy_nhac(tmp_path):
    bot = _bot(tmp_path)
    flash_remind.add(bot.repo, 111, SLOT, 9, 8, NOW)
    flash_remind.add(bot.repo, 222, SLOT, 9, 8, NOW)
    mine = bot._customer_callback(111, f"u:fr:x:{SLOT}:8", "private", 111, "q1")
    assert mine.toast == "Đã huỷ nhắc món này."
    assert _rows(bot) == [{"u": 222, "s": SLOT, "shop": 9, "item": 8}], "chỉ huỷ lịch của chính khách bấm"
    again = bot._customer_callback(111, f"u:fr:x:{SLOT}:8", "private", 111, "q2")
    assert again.toast == "Lịch này đã không còn."

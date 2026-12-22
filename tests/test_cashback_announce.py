"""Tin giới thiệu: chủ bot bấm gửi trong /admin, mỗi khách một lần."""

from __future__ import annotations

from cashback_bot.messages import DEALS_ANNOUNCE, WALLET_ANNOUNCE, WATCH_ANNOUNCE
from cashback_bot.zalo_render import render
from cashback_bot.messages import BotReply, WATCH_ANNOUNCE_KEYBOARD
from tests.test_cashback_bot import NOW, choose
from tests.test_cashback_wallet import ADMIN, USER, _bot, _callback, _link

OTHER = 222


def _announces(bot):
    with bot.repo.connect() as conn:
        return conn.execute("SELECT chat_id, message_html, reply_markup_json FROM admin_notifications "
                            "WHERE event_type = 'ANNOUNCE' ORDER BY chat_id").fetchall()


def test_xem_truoc_roi_bam_gui_moi_khach_mot_lan(tmp_path):
    bot = _bot(tmp_path, allowed_telegram_ids=frozenset({USER, OTHER}))
    _link(bot)
    assert "c:an:home" in [d for row in _callback(bot, ADMIN, "c:eg:home").inline_keyboard for _l, d in row]
    home = _callback(bot, ADMIN, "c:an:home")
    assert "đã gửi 0 · còn 1 khách chưa nhận" in home.text
    preview = _callback(bot, ADMIN, "c:an:v:deals-v1")
    assert "Sẽ gửi: <b>1 khách</b> chưa nhận (1 Telegram, 0 Zalo)" in preview.text and DEALS_ANNOUNCE in preview.text
    assert _announces(bot) == [], "xem trước chưa gửi gì"
    done = _callback(bot, ADMIN, "c:an:ok:deals-v1")
    assert "Đã đưa 1 tin vào hàng đợi" in done.text
    ((chat, html, markup),) = _announces(bot)
    assert chat == USER and html == DEALS_ANNOUNCE and "u:dc:home" in markup
    again = _callback(bot, ADMIN, "c:an:ok:deals-v1")
    assert "Mọi khách đã nhận" in again.text and len(_announces(bot)) == 1, "bấm lại không gửi trùng"
    card = bot.handle_text(OTHER, "other", "https://shopee.vn/product/9/8", update_id=2, now=NOW)
    choose(bot, card, user=OTHER, update_id=92002)  # link mua tạo khi bấm mã (từ 18/12)
    _callback(bot, ADMIN, "c:an:ok:deals-v1")
    assert [a[0] for a in _announces(bot)] == [USER, OTHER], "khách mới thì gửi thêm cho khách mới"
    history = _callback(bot, ADMIN, "c:menu:hist").text
    assert "gửi 1 khách mới (tổng 1)" in history and "gửi 1 khách mới (tổng 2)" in history


def test_tin_gioi_thieu_vi_xem_truoc_khong_hua_rut(tmp_path):
    bot = _bot(tmp_path)
    _link(bot)
    preview = _callback(bot, ADMIN, "c:an:v:wallet-v1")
    assert WALLET_ANNOUNCE in preview.text and "Ví hoàn tiền xem trước" in preview.text
    lowered = WALLET_ANNOUNCE.lower()
    assert "rút tiền chưa mở" in lowered and "cam kết" not in lowered and "chắc chắn" not in lowered
    _callback(bot, ADMIN, "c:an:ok:wallet-v1")
    ((chat, html, markup),) = _announces(bot)
    assert chat == USER and html == WALLET_ANNOUNCE and "u:p:wallet" in markup and "u:p:rules" in markup
    assert "Chưa mở rút tiền" in _callback(bot, USER, "u:p:wallet").text


def test_tin_gioi_thieu_theo_doi_gia_nut_mo_dung_man(tmp_path):
    bot = _bot(tmp_path)
    _link(bot)
    preview = _callback(bot, ADMIN, "c:an:v:watch-v1")
    assert WATCH_ANNOUNCE in preview.text and "Theo dõi giá" in preview.text
    assert "sắp có" in WATCH_ANNOUNCE and "ShopeeFood" in WATCH_ANNOUNCE, "Food chưa hoàn: chỉ báo sắp có"
    _callback(bot, ADMIN, "c:an:ok:watch-v1")
    ((chat, html, markup),) = _announces(bot)
    assert chat == USER and html == WATCH_ANNOUNCE and "u:dh" in markup and "u:pw:l" in markup
    assert "Món đang theo dõi giá" in _callback(bot, USER, "u:pw:l").text
    messages, choices = render(BotReply(WATCH_ANNOUNCE, inline_keyboard=WATCH_ANNOUNCE_KEYBOARD))
    text = "\n".join(m.text for m in messages)
    assert choices == ("u:dh", "u:pw:l") and "Gõ deal" in text and "theodoi" in text and "/theodoi" not in text



def test_tin_moi_ban_gui_moi_khach_da_tao_link(tmp_path):
    from cashback_bot.admin.handlers.announce import ANNOUNCEMENTS, recipients
    from tests.test_cashback_bot import NOW, FakeClient, choose, payload, service

    bot = service(tmp_path, FakeClient(payload()), customer_access_enabled=True, membership_enabled=True)
    for user, update in ((111, 1), (222, 2)):
        card = bot.handle_text(user, "u", "https://shopee.vn/product/9/8", update_id=update, now=NOW)
        choose(bot, card, user=user, update_id=93000 + update)  # link mua tạo khi bấm mã (từ 18/12)
    with bot.repo.connect() as conn:
        assert sorted(recipients(conn, NOW, "invite-v1")) == [111, 222]
    text = ANNOUNCEMENTS["invite-v1"][1]
    assert "10% hoa hồng" in text and "6 tháng" in text and "hạng" not in text.lower()


def test_tin_ru_thu_mot_mon_chi_gui_khach_chua_tao_link(tmp_path):
    """12/11: khách đã vào bot (quá 1 giờ) mà chưa tạo link nào; khách đã tạo link không nhận."""
    from datetime import datetime, timedelta, timezone

    from cashback_bot.messages import START_ANNOUNCE

    real = datetime.now(timezone.utc)  # _callback bấm theo giờ thật

    bot = _bot(tmp_path, allowed_telegram_ids=frozenset({USER, OTHER}))
    _link(bot)  # USER đã tạo link
    with bot.repo.connect() as conn:
        for uid, at in ((OTHER, real - timedelta(hours=5)), (333, real - timedelta(minutes=10))):
            conn.execute("INSERT OR REPLACE INTO telegram_users (telegram_user_id, username, created_at, last_seen_at)"
                         " VALUES (?, NULL, ?, ?)", (uid, at.strftime("%Y-%m-%dT%H:%M:%SZ"), at.strftime("%Y-%m-%dT%H:%M:%SZ")))
    preview = _callback(bot, ADMIN, "c:an:v:start-v1")
    assert "Sẽ gửi: <b>1 khách</b>" in preview.text, "chỉ OTHER: USER đã có link, 333 vừa vào"
    _callback(bot, ADMIN, "c:an:ok:start-v1")
    ((chat, html, markup),) = _announces(bot)
    assert chat == OTHER and html == START_ANNOUNCE and "u:p:guide" in markup
    assert "xoá khỏi giỏ" in START_ANNOUNCE and "link của bot" in START_ANNOUNCE, "tin bán hàng có lưu ý mua"


def test_tin_gioi_thieu_web_gui_moi_khach_nut_mo_web(tmp_path):
    """19/12 «khách zalo chưa biết gì về web»: mọi khách vào bot quá 1 giờ (Telegram + Zalo), nút link mở web."""
    import json
    from datetime import datetime, timedelta, timezone

    from cashback_bot.messages import WEB_ANNOUNCE, WEB_URL

    real = datetime.now(timezone.utc)
    bot = _bot(tmp_path, allowed_telegram_ids=frozenset({USER, OTHER}))
    _link(bot)  # USER đã tạo link
    with bot.repo.connect() as conn:
        for uid, at in ((OTHER, real - timedelta(hours=5)), (-7, real - timedelta(days=2)), (333, real - timedelta(minutes=10))):
            conn.execute("INSERT OR REPLACE INTO telegram_users (telegram_user_id, username, created_at, last_seen_at)"
                         " VALUES (?, NULL, ?, ?)", (uid, at.strftime("%Y-%m-%dT%H:%M:%SZ"), at.strftime("%Y-%m-%dT%H:%M:%SZ")))
        conn.execute("UPDATE telegram_users SET created_at = ? WHERE telegram_user_id = ?",
                     ((real - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ"), USER))
    preview = _callback(bot, ADMIN, "c:an:v:web-v1")
    assert "Sẽ gửi: <b>3 khách</b> chưa nhận (2 Telegram, 1 Zalo)" in preview.text, "333 vừa vào chưa nhận"
    _callback(bot, ADMIN, "c:an:ok:web-v1")
    sent = _announces(bot)
    assert [s[0] for s in sent] == [-7, USER, OTHER] and all(s[1] == WEB_ANNOUNCE for s in sent)
    assert json.loads(sent[0][2]) == {"inline_keyboard": [[{"text": "🌐 Mở web Mộc Deal", "url": WEB_URL}]]}
    assert "xoá đi, mở lại bằng link của bot" in WEB_ANNOUNCE and "chondogiadung.id.vn" in WEB_ANNOUNCE
    lowered = WEB_ANNOUNCE.lower()
    assert "cam kết" not in lowered and "ngày" not in lowered, "không hứa ngày trả"
    messages, _menu = render(BotReply(WEB_ANNOUNCE, button_url=WEB_URL, button_label="🌐 Mở web Mộc Deal"))
    text = "\n".join(m.text for m in messages)
    assert "gõ web" in text and "/thongbao" not in text and "<b>" not in text

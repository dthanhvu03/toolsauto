"""Món shop làm trực tiếp: khách hỏi còn hàng, shop xác nhận rồi mới có nút mua và mới trả tiền được."""

import pytest

from store.bot import ASK_GAP_SEC, ASK_OK_SEC
from tests.test_store_bot import ADMIN, BUYER, RESELLER, _click, bot, repo  # noqa: F401


@pytest.fixture
def claude(repo):  # noqa: F811
    pid = repo.add_product("Claude Pro chính chủ", 360_000)
    repo.update_product(pid, contact_only=True)
    repo.adjust_balance(BUYER, 800_000, "test", "admin")
    return pid


def _buttons(telegram):
    return [b.get("callback_data") for row in telegram.edits[-1][3]["inline_keyboard"] for b in row]


def _age(repo, pid, seconds):  # noqa: F811
    key = f"ask:{pid}:{BUYER}"
    at, _, state = repo.get_state(key).partition(":")
    repo.set_state(key, f"{float(at) - seconds}:{state}")


def test_ask_confirm_then_buy_once(bot, repo, claude):  # noqa: F811
    store, telegram = bot
    store.handle_update(_click(BUYER, f"p:{claude}"))
    assert f"ask:{claude}" in _buttons(telegram) and f"q:{claude}:1" not in _buttons(telegram)
    for _ in range(2):  # bấm hai lần chỉ báo shop một lần
        store.handle_update(_click(BUYER, f"ask:{claude}"))
    asks = [t for t in telegram.texts_to(ADMIN) if "Khách hỏi còn hàng" in t]
    assert len(asks) == 1 and "đang chờ xác nhận" in telegram.edits[-1][2] and f"ask:{claude}" not in _buttons(telegram)
    store.handle_update(_click(BUYER, f"a:hy:{claude}:{BUYER}"))  # khách không tự xác nhận được
    assert store.asked(claude, BUYER) == "wait"
    for _ in range(2):
        store.handle_update(_click(ADMIN, f"a:hy:{claude}:{BUYER}", "boss"))
    assert sum("Shop xác nhận còn hàng" in t for t in telegram.texts_to(BUYER)) == 1
    store.handle_update(_click(BUYER, f"q:{claude}:1"))
    store.handle_update(_click(BUYER, next(b for b in _buttons(telegram) if b.startswith("bc:"))))
    assert len(repo.list_orders(BUYER)) == 1
    store.handle_update(_click(BUYER, f"bc:{claude}:1:moi"))  # lần mua sau phải hỏi lại
    assert len(repo.list_orders(BUYER)) == 1 and repo.get_user(BUYER).balance == 440_000
    answered = len(telegram.texts_to(BUYER))
    store.handle_update(_click(ADMIN, f"a:hy:{claude}:{BUYER}", "boss"))  # nút cũ sau khi khách đã mua
    assert len(telegram.texts_to(BUYER)) == answered and store.asked(claude, BUYER) is None


@pytest.mark.parametrize("state", [None, "wait", "no"])
def test_every_payment_path_is_closed_until_confirmed(bot, repo, claude, state):  # noqa: F811
    store, telegram = bot
    if state:
        store.handle_update(_click(BUYER, f"ask:{claude}"))
    if state == "no":
        store.handle_update(_click(ADMIN, f"a:hn:{claude}:{BUYER}", "boss"))
        assert "đang hết hàng" in telegram.texts_to(BUYER)[-1]
    store.handle_update(_click(BUYER, f"bc:{claude}:1:abc"))
    store.handle_update(_click(BUYER, f"q:{claude}:1"))
    assert not any(b.startswith("bc:") for b in _buttons(telegram))
    repo.adjust_balance(BUYER, -800_000, "test", "admin")
    store.handle_update(_click(BUYER, f"bq:{claude}:1"))
    assert repo.list_orders(BUYER) == [] and repo.latest_pending_topup(BUYER) is None


def test_admin_changes_mind_and_expiry(bot, repo, claude):  # noqa: F811
    store, _ = bot
    store.handle_update(_click(BUYER, f"ask:{claude}"))
    _age(repo, claude, ASK_GAP_SEC + 1)
    assert store.asked(claude, BUYER) is None  # shop quên trả lời: khách hỏi lại được
    store.handle_update(_click(ADMIN, f"a:hy:{claude}:{BUYER}", "boss"))  # shop trả lời muộn vẫn tính
    assert store.asked(claude, BUYER) == "ok" and store.asked(claude, RESELLER) is None
    store.handle_update(_click(ADMIN, f"a:hn:{claude}:{BUYER}", "boss"))
    assert store.asked(claude, BUYER) == "no"
    store.handle_update(_click(ADMIN, f"a:hy:{claude}:{BUYER}", "boss"))
    _age(repo, claude, ASK_OK_SEC + 1)
    assert store.asked(claude, BUYER) is None


def test_paid_qr_still_becomes_order_after_confirmation_expires(bot, repo, claude):  # noqa: F811
    store, _ = bot
    repo.adjust_balance(BUYER, -800_000, "test", "admin")
    store.handle_update(_click(BUYER, f"ask:{claude}"))
    store.handle_update(_click(ADMIN, f"a:hy:{claude}:{BUYER}", "boss"))
    store.handle_update(_click(BUYER, f"bq:{claude}:1"))
    _age(repo, claude, ASK_OK_SEC + 1)
    store.handle_update(_click(ADMIN, f"a:tc:{repo.latest_pending_topup(BUYER).id}", "boss"))
    assert repo.list_orders(BUYER)[0].status == "shop"


def test_confirmed_stock_offers_chat_with_admin(bot, repo, claude):  # noqa: F811
    store, telegram = bot
    store.handle_update(_click(BUYER, f"ask:{claude}"))
    store.handle_update(_click(BUYER, f"p:{claude}"))
    assert not any("url" in b for row in telegram.edits[-1][3]["inline_keyboard"] for b in row)  # chưa xác nhận: chưa có
    store.handle_update(_click(ADMIN, f"a:hy:{claude}:{BUYER}", "boss"))
    assert "Nhắn admin để trao đổi" in telegram.texts_to(BUYER)[-1]
    store.handle_update(_click(BUYER, f"p:{claude}"))
    text, rows = telegram.edits[-1][2], telegram.edits[-1][3]["inline_keyboard"]
    url = rows[0][0]["url"]
    assert "Nhắn admin để trao đổi" in text and url.startswith("https://t.me/boss?text=") and "Claude" in url
    assert f"q:{claude}:1" in _buttons(telegram)

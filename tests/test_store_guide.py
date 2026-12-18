"""Nút «Cách đăng nhập» dưới tin giao hàng: lấy nguyên mô tả món, chỉ chủ đơn xem được."""

import json

import pytest

from store_bot import messages as msg
from store_bot.bot import StoreBot
from store_bot.telegram_api import TelegramApi
from tests.test_store_bot import BUYER, RESELLER, FakeTelegram, _click, _settings, repo  # noqa: F401


def _deliver(repo, description, content="mail|pass"):  # noqa: F811
    telegram = FakeTelegram()
    bot = StoreBot(_settings(), repo, telegram, "b")
    pid = repo.add_product("Muse <AI>", 5_000, description)
    repo.add_stock(pid, [content])
    repo.adjust_balance(BUYER, 5_000, "t", "admin")
    bot.handle_update(_click(BUYER, f"bc:{pid}:1:n"))
    return bot, telegram, repo.list_orders(BUYER, 1)[0]


def test_button_opens_guide_for_owner_only(repo):  # noqa: F811
    bot, telegram, order = _deliver(repo, "CÁCH ĐĂNG NHẬP\n1. Mở <muse> & nhập EMAIL")
    goods = next(s for s in telegram.sent if "mail|pass" in s[1])
    assert goods[2]["inline_keyboard"][0][0] == {"text": "📖 Cách đăng nhập", "callback_data": f"hd:{order.id}"}
    bot.handle_update(_click(RESELLER, f"hd:{order.id}"))
    assert not any("CÁCH ĐĂNG NHẬP" in t for t in telegram.texts_to(RESELLER))
    bot.handle_update(_click(BUYER, f"hd:{order.id}"))
    assert "Mở &lt;muse&gt; &amp; nhập EMAIL" in telegram.texts_to(BUYER)[-1]
    assert not any("mail|pass" in e[2] for e in telegram.edits)  # tin chứa hàng không bị sửa đè


@pytest.mark.parametrize("text, label", [("Định dạng: mail | link", "📖 Cách sử dụng"), ("", None), ("Hàng đẹp", None)])
def test_label_follows_description(repo, text, label):  # noqa: F811
    _, telegram, _ = _deliver(repo, text)
    goods = next(s for s in telegram.sent if "mail|pass" in s[1])
    assert (goods[2]["inline_keyboard"][0][0]["text"] if goods[2] else None) == label


def test_long_goods_file_carries_button(monkeypatch):
    sent = {}
    api = TelegramApi("t")
    monkeypatch.setattr(api, "_call", lambda method, **kw: sent.update(kw) or {"message_id": 1})
    assert api.send_document(1, "a.txt", b"x", "c", {"inline_keyboard": []})
    assert json.loads(sent["data"]["reply_markup"]) == {"inline_keyboard": []}


def test_guide_fits_telegram(repo):  # noqa: F811
    bot, _, order = _deliver(repo, "đăng nhập " * 900)
    assert len(msg.order_guide(order, repo.get_product(order.product_id))) < 4_096

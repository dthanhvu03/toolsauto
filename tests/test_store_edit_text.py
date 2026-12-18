"""Sửa tên / mô tả món trong bot: hiện nội dung đang có, sửa được vài chữ, không làm mất phần còn lại."""

import time

import pytest

from store_bot import messages as msg
from store_bot.bot import StoreBot
from tests.test_store_bot import ADMIN, BUYER, FakeTelegram, _click, _private, _settings, repo  # noqa: F401

NAME, DESC = "Hotmail <Graph> | Live 3-6T", "Định dạng: mail|pass\n\nBước 1: mở <web>\nBảo hành 6H"


@pytest.fixture
def shop(repo):  # noqa: F811
    telegram = FakeTelegram()
    return StoreBot(_settings(), repo, telegram, "b"), telegram, repo, repo.add_product(NAME, 5_000, DESC)


def _edit(shop, action, text):
    bot, telegram, repo, pid = shop  # noqa: F811
    bot.handle_update(_click(ADMIN, f"a:{action}:{pid}"))
    bot.handle_update(_private(ADMIN, text))
    return repo.get_product(pid), telegram.texts_to(ADMIN)[-1]


def test_screen_shows_current_value(shop):
    bot, telegram, _, pid = shop
    bot.handle_update(_click(ADMIN, f"a:ed:{pid}"))
    assert f"<pre>{msg.esc(DESC)}</pre>" in telegram.edits[-1][2]
    bot.handle_update(_click(ADMIN, f"a:en:{pid}"))
    assert f"<pre>{msg.esc(NAME)}</pre>" in telegram.edits[-1][2]


def test_partial_edit_keeps_the_rest(shop):
    product, reply = _edit(shop, "ed", "6H => 24H\nmở <web> => mở app")
    assert product.description == DESC.replace("6H", "24H").replace("mở <web>", "mở app")
    assert product.name == NAME and "24H" in reply


def test_name_with_pipe_keeps_description(shop):
    product, _ = _edit(shop, "en", "Hotmail mới | Live 12T")
    assert (product.name, product.description) == ("Hotmail mới | Live 12T", DESC)


def test_missing_old_text_changes_nothing_and_keeps_waiting(shop):
    product, reply = _edit(shop, "ed", "6H => 24H\nkhông có => x")
    assert product.description == DESC and "Không thấy «không có»" in reply
    bot, _, repo, pid = shop  # noqa: F811
    bot.handle_update(_private(ADMIN, "6H => 24H"))
    assert "24H" in repo.get_product(pid).description


def test_full_replace_clear_and_limits(shop):
    assert _edit(shop, "ed", "Dòng 1\nmail|pass")[0].description == "Dòng 1\nmail|pass"
    product, reply = _edit(shop, "ed", "x" * 3_001)
    assert product.description == "Dòng 1\nmail|pass" and "dài quá" in reply
    assert _edit(shop, "ed", "-")[0].description == ""
    assert _edit(shop, "en", f"{NAME} =>")[0].name == NAME


def test_customer_cannot_edit(shop):
    bot, _, repo, pid = shop  # noqa: F811
    bot.handle_update(_click(BUYER, f"a:ed:{pid}"))
    bot.handle_update(_private(BUYER, "hack"))
    assert repo.get_product(pid).description == DESC


def test_contact_note_per_product(shop):
    bot, telegram, repo, pid = shop  # noqa: F811
    repo.update_product(pid, contact_only=True)
    bot.handle_update(_click(ADMIN, f"a:p:{pid}"))
    assert "Thanh toán trước" in telegram.edits[-1][2] and f"a:ew:{pid}" in str(telegram.edits[-1][3])
    product, _ = _edit(shop, "ew", "Thanh toán trước => Trả tiền trước")  # sửa thẳng trên câu mặc định
    assert "Trả tiền trước, bot gửi mã đơn" in product.contact_note and product.description == DESC
    _edit(shop, "ew", "Nhắn Zalo <shop> trước khi trả")
    repo.set_state(f"ask:{pid}:{BUYER}", f"{time.time()}:ok")
    for data in (f"p:{pid}", f"q:{pid}:1"):
        bot.handle_update(_click(BUYER, data))
        assert "Nhắn Zalo &lt;shop&gt; trước khi trả" in telegram.edits[-1][2]
        assert "Thanh toán trước" not in telegram.edits[-1][2]
    _edit(shop, "ew", "-")
    bot.handle_update(_click(BUYER, f"p:{pid}"))
    assert msg.CONTACT_NOTE in telegram.edits[-1][2]

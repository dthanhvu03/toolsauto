"""PLAN-267: hàng dự trữ của món nguồn ngoài — nhập từ thư mục, giao trước khi gọi nguồn, không làm lệch ví nguồn."""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta, timezone

import pytest

from store import reserve
from store.bot import StoreBot
from store.config import DEFAULT_RESERVE_DIR, load_settings
from store.db import Product, StoreError
from store.fulfill import Fulfiller
from store.suppliers import TUNO, Supplier
from tests.test_store_bot import ADMIN, BUYER, FakeFatCat, FakeTelegram, InlineExecutor, _click, _settings, repo  # noqa: F401
from tests.test_store_suppliers import FakeTuno

ROWS = [{"ref": "MUSE-4B", "name": "MUSE AI 4B TOKENS (BH 6H)", "description": "hd", "price_vnd": 900, "stock": 0},
        {"ref": "6", "name": "MUSE AI 1B TOKENS ( BH 6H )", "description": "", "price_vnd": 700, "stock": 0}]


@pytest.fixture
def shop(repo, tmp_path):  # noqa: F811
    folder = tmp_path / "du-tru"
    telegram, tuno = FakeTelegram(), FakeTuno()
    tuno.rows, tuno.funds = [dict(r) for r in ROWS], 21_500
    bot = StoreBot(_settings(reserve_dir=str(folder)), repo, telegram, "test_store_bot",
                   fulfiller=Fulfiller(repo, FakeFatCat(), 200, [Supplier(TUNO, tuno)]), executor=InlineExecutor())
    bot.handle_update(_click(ADMIN, "spl:tuno:on", "boss"))
    muse = next(p for p in repo.list_products(include_inactive=True) if p.upstream_ref == "MUSE-4B")
    repo.set_state(f"markup:{muse.upstream_id}", "vnd:2000")
    bot.sync_extras()
    with repo._tx() as conn:
        conn.execute("UPDATE products SET price = 2900, active = 1 WHERE id = ?", (muse.id,))
    repo.adjust_balance(BUYER, 100_000, "test", "admin")
    bot.check_reserve()
    telegram.sent.clear()
    return bot, telegram, tuno, folder, muse.id


def _drop(folder, name, lines, age=10):
    path = folder / name
    path.parent.mkdir(exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    os.utime(path, (time.time() - age,) * 2)
    return path


def _goods(n, tag="a"):
    return [f"{tag}{i}@x.com|1|p|c|cookie{i}" for i in range(n)]


def _admin_text(telegram):
    return "\n".join(text for chat, text, _ in telegram.sent if chat == ADMIN)


def test_file_is_imported_and_sold_without_calling_the_source(shop):
    bot, telegram, tuno, folder, muse = shop
    path = _drop(folder, "MUSE AI 4B TOKENS_x3_8e462381.txt", _goods(3))
    bot.check_reserve()
    assert not path.exists() and (folder / "da-nhap" / path.name).exists()
    product = bot.repo.get_product(muse)
    assert (product.stock, product.reserve, product.on_sale) == (3, 3, True)
    assert "Đã nhập <b>3</b>" in _admin_text(telegram)
    assert telegram.broadcasts  # món hết hàng vừa có lại: báo khách

    order = bot.repo.buy(BUYER, muse, 2)
    assert order.status == "done" and order.items == _goods(3)[:2] and order.total == 5_800
    assert bot.repo.order_cost(order.id) == 1_800 and tuno.calls == []
    assert bot.repo.get_product(muse).reserve == 1


def test_wallet_books_ignore_reserve_orders(shop):
    """Mua dự trữ: ví giảm, sổ vốn tự ghi. Lúc giao cho khách ví không đổi nên không được ghi thêm dòng nào."""
    bot, _, tuno, folder, muse = shop
    bot.fulfiller.refresh_funds(TUNO)
    tuno.funds -= 2 * 900
    bot.fulfiller.refresh_funds(TUNO)
    assert [c["amount"] for c in bot.repo.recent_capital(supplier=TUNO)][0] == -1_800
    rows = bot.repo.capital_count(TUNO)
    _drop(folder, "MUSE-4B_x2_1.txt", _goods(2))
    bot.check_reserve()
    bot.repo.buy(BUYER, muse, 2)
    with bot.repo._tx() as conn:  # qua khoảng «yên» để vòng đối chiếu chạy thật
        old = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat(timespec="seconds")
        conn.execute("UPDATE orders SET updated_at = ?", (old,))
        conn.execute("UPDATE state SET value = json_set(value, '$.at', ?) WHERE key = 'funds_base:tuno'",
                     ((datetime.now(timezone.utc) - timedelta(minutes=20)).isoformat(timespec="seconds"),))
    bot.fulfiller.refresh_funds(TUNO)
    assert bot.repo.capital_count(TUNO) == rows
    assert bot.repo.supplier_cost(TUNO) == 0
    assert bot.repo.capital_total(TUNO) == tuno.funds
    assert bot.repo.sales_by_product()[muse] == (2, 5_800, 1_800)


def test_not_enough_reserve_uses_the_source_for_the_whole_order(shop):
    bot, _, tuno, folder, muse = shop
    _drop(folder, "MUSE-4B_x2_1.txt", _goods(2))
    bot.check_reserve()
    with pytest.raises(StoreError) as error:
        bot.repo.buy(BUYER, muse, 3)
    assert error.value.code == "out_of_stock" and error.value.info["available"] == 2
    tuno.rows[0]["stock"] = 5
    bot.sync_extras()
    order = bot.repo.buy(BUYER, muse, 3)
    assert order.status == "pending" and bot.repo.get_product(muse).reserve == 2


def test_reserve_still_sells_when_the_source_is_off(shop):
    bot, _, _, folder, muse = shop
    _drop(folder, "MUSE-4B_x1_1.txt", _goods(1))
    bot.check_reserve()
    bot.repo.hide_supplier(TUNO)
    with pytest.raises(StoreError):
        bot.repo.buy(BUYER, muse, 2)
    assert bot.repo.buy(BUYER, muse, 1).status == "done"
    assert not bot.repo.get_product(muse).on_sale


def test_random_mix_can_use_a_ready_source_instead_of_reserve(shop, monkeypatch):
    """Có cả dự trữ lẫn nguồn giao được ngay: đồng xu quyết mỗi đơn (anh duyệt 26/12)."""
    bot, _, tuno, folder, muse = shop
    tuno.rows[0]["stock"] = 5  # nguồn còn hàng, ví đủ
    bot.sync_extras()
    _drop(folder, "MUSE-4B_x2_1.txt", _goods(2))
    bot.check_reserve()
    monkeypatch.setattr("store.repo.sourcing._toss", lambda: False)  # đồng xu ra dự trữ
    first = bot.repo.buy(BUYER, muse, 1)
    assert first.status == "done" and tuno.calls == [] and bot.repo.get_product(muse).reserve == 1
    monkeypatch.setattr("store.repo.sourcing._toss", lambda: True)  # đồng xu ra nguồn API
    second = bot.repo.buy(BUYER, muse, 1)
    assert second.status == "pending" and bot.repo.get_product(muse).reserve == 1  # dự trữ không bị đụng


def test_random_keeps_reserve_when_the_source_would_wait_for_funds(shop, monkeypatch):
    """Dù đồng xu ra nguồn, nếu nguồn phải chờ nạp ví thì vẫn giao dự trữ ngay, không bắt khách chờ."""
    bot, _, tuno, folder, muse = shop
    tuno.rows[0]["stock"] = 5
    tuno.funds = 100  # ví nguồn gần cạn
    bot.sync_extras()
    bot.fulfiller.refresh_funds(TUNO)
    _drop(folder, "MUSE-4B_x1_1.txt", _goods(1))
    bot.check_reserve()
    monkeypatch.setattr("store.repo.sourcing._toss", lambda: True)
    order = bot.repo.buy(BUYER, muse, 1)
    assert order.status == "done" and tuno.calls == [] and bot.repo.get_product(muse).reserve == 0


def test_admin_sees_total_reserve_in_one_screen(shop):
    bot, telegram, _, folder, muse = shop
    _drop(folder, "MUSE AI 4B TOKENS_x3_1.txt", _goods(3))
    bot.check_reserve()
    telegram.sent.clear()
    bot.handle_update(_click(ADMIN, "a:rv", "boss"))
    text = "\n".join(html for chat, _, html, _ in telegram.edits if chat == ADMIN)
    assert "HÀNG DỰ TRỮ" in text and "<b>3</b>" in text and "MUSE AI 4B" in text


def test_delivered_account_is_never_sold_twice(shop):
    bot, _, _, folder, muse = shop
    _drop(folder, "MUSE-4B_x1_1.txt", _goods(1))
    bot.check_reserve()
    bot.repo.buy(BUYER, muse, 1)
    _drop(folder, "MUSE-4B_x2_2.txt", _goods(2))  # xuất lại cả đơn cũ
    bot.check_reserve()
    assert bot.repo.get_product(muse).reserve == 1
    other = next(p.id for p in bot.repo.list_products(include_inactive=True) if p.upstream_ref == "6")
    assert bot.repo.add_stock(other, _goods(2))[0] == 0  # đang nằm ở món khác


@pytest.mark.parametrize("name, lines, reason", [
    ("MUSE-4B_x5_1.txt", 3, "tên file ghi 5 món"),
    ("Mon la_x2_1.txt", 2, "không nhận ra món nào"),
    ("ghi chu.txt", 2, "không nhận ra món nào"),
    ("MUSE-4B_x1_1.txt", 0, "file trống"),
])
def test_doubtful_file_stays_and_is_reported_once(shop, name, lines, reason):
    bot, telegram, _, folder, muse = shop
    path = _drop(folder, name, _goods(lines))
    bot.check_reserve()
    bot.check_reserve()
    assert not path.exists() and (folder / "CAN-XEM" / name).exists() and bot.repo.get_product(muse).reserve == 0
    assert _admin_text(telegram).count(reason) == 1
    assert "cookie" not in _admin_text(telegram)


def test_product_folder_and_unfinished_file(shop):
    bot, _, _, folder, muse = shop
    _drop(folder, f"{muse} - Muse/hang.txt", _goods(2))
    fresh = _drop(folder, "MUSE-4B_x1_9.txt", _goods(1, "b"), age=0)  # app vừa ghi, chưa chắc xong
    bot.check_reserve()
    assert bot.repo.get_product(muse).reserve == 2 and fresh.exists()


def _names(folder, status):
    return sorted(p.name for p in (folder / status).iterdir())


def test_each_account_has_one_file_that_follows_its_status(shop):
    bot, _, _, folder, muse = shop
    _drop(folder, "MUSE-4B_x3_1.txt", _goods(3))
    bot.check_reserve()
    files = _names(folder, "CON-HANG")
    assert len(files) == 3 and all(f.startswith(f"{muse}-MUSE-AI-4B-TOKENS-BH-6H_") for f in files)
    assert [(folder / "CON-HANG" / f).read_text().strip() for f in files] == _goods(3)
    order = bot.repo.buy(BUYER, muse, 1)
    bot.check_reserve()
    assert _names(folder, "CON-HANG") == files[1:] and _names(folder, "DA-GIAO") == [f"don-{order.id}_{files[0]}"]
    bot.repo.drop_reserve(muse)  # nút «Gỡ dự trữ» trong bot
    bot.check_reserve()
    assert _names(folder, "CON-HANG") == [] and _names(folder, "LOI-NGUNG-BAN") == files[1:]


def test_dragging_a_file_stops_selling_that_account(shop):
    bot, telegram, _, folder, muse = shop
    _drop(folder, "MUSE-4B_x2_1.txt", _goods(2))
    bot.check_reserve()
    first = _names(folder, "CON-HANG")[0]
    (folder / "CON-HANG" / first).rename(folder / "LOI-NGUNG-BAN" / first)
    bot.check_reserve()
    bot.check_reserve()
    assert bot.repo.get_product(muse).reserve == 1 and _admin_text(telegram).count("Đã ngừng bán") == 1
    assert bot.repo.buy(BUYER, muse, 1).items == _goods(2)[1:]


def test_dragging_a_delivered_account_changes_nothing(shop):
    bot, telegram, _, folder, muse = shop
    _drop(folder, "MUSE-4B_x1_1.txt", _goods(1))
    bot.check_reserve()
    order = bot.repo.buy(BUYER, muse, 1)
    bot.check_reserve()
    sold = _names(folder, "DA-GIAO")[0]
    (folder / "DA-GIAO" / sold).rename(folder / "LOI-NGUNG-BAN" / sold)
    bot.check_reserve()
    assert bot.repo.get_order(order.id).items == _goods(1) and "Đã ngừng bán" not in _admin_text(telegram)


def test_deleted_or_edited_file_does_not_change_stock(shop):
    bot, _, _, folder, muse = shop
    _drop(folder, "MUSE-4B_x2_1.txt", _goods(2))
    bot.check_reserve()
    files = _names(folder, "CON-HANG")
    (folder / "CON-HANG" / files[0]).unlink()
    (folder / "CON-HANG" / files[1]).write_text("sửa bậy")
    bot.check_reserve()
    assert _names(folder, "CON-HANG") == files
    assert bot.repo.buy(BUYER, muse, 2).items == _goods(2)


def test_reviewed_file_goes_in_through_the_product_folder(shop):
    """File sai số lượng: admin xem rồi bỏ vào thư mục số món thì nhập, không kẹt vòng lặp."""
    bot, _, _, folder, muse = shop
    _drop(folder, "MUSE-4B_x5_1.txt", _goods(3))
    bot.check_reserve()
    (folder / str(muse)).mkdir()
    (folder / "CAN-XEM" / "MUSE-4B_x5_1.txt").rename(folder / str(muse) / "MUSE-4B_x5_1.txt")
    bot.check_reserve()
    assert bot.repo.get_product(muse).reserve == 3 and _names(folder, "CAN-XEM") == []


def test_expired_warranty_is_reported_once_per_batch(shop):
    bot, telegram, _, folder, muse = shop
    _drop(folder, "MUSE-4B_x2_1.txt", _goods(2))
    bot.check_reserve()
    assert "hết hạn bảo hành" not in _admin_text(telegram)
    with bot.repo._tx() as conn:
        conn.execute("UPDATE stock_items SET added_at = ?",
                     ((datetime.now(timezone.utc) - timedelta(hours=7)).isoformat(timespec="seconds"),))
    bot.check_reserve()
    bot.check_reserve()
    assert _admin_text(telegram).count("hết hạn bảo hành") == 1 and bot.repo.get_product(muse).reserve == 2


def test_shop_own_stock_is_not_written_to_the_folder(shop):
    bot, _, _, folder, _ = shop
    bot.repo.add_stock(bot.repo.add_product("Hàng shop", 5_000, ""), ["bi-mat"])
    bot.check_reserve()
    assert _names(folder, "CON-HANG") == []


def test_match_by_sku_name_and_ambiguity(shop):
    bot, *_ = shop
    products = bot.repo.list_products(include_inactive=True)
    assert reserve.match("6", products).upstream_ref == "6"
    assert reserve.match("MUSE_AI_1B_TOKENS", products).upstream_ref == "6"
    assert reserve.match("MUSE AI", products) is None
    assert reserve.match("???", products) is None


def test_match_real_app_file_name():
    """Tên file thật app lưu 24/12/2026: chữ tiếng Việt có dấu thành «_»."""
    def item(ident, ref, name):
        return Product(ident, name, "", 1_300, True, 0, upstream_id=ident, supplier=TUNO, upstream_ref=ref)

    products = [item(55, "5", "MUSE AI TK TRẮNG ( CHƯA REDEEM MÃ ) (BH 6H)"), item(54, "6", "MUSE AI 1B TOKENS ( BH 6H )")]
    parts = reserve.APP_NAME.match("MUSE_AI_TK_TR_NG___CH_A_REDEEM_M_x10_927c336f")
    assert parts["quantity"] == "10" and reserve.match(parts["goods"], products).id == 55
    assert reserve.match(parts["goods"], [*products, item(77, "9", "MUSE AI TK TRỐNG ( CHỈA REDEEM MÀ )")]) is None


def test_order_waiting_for_wallet_is_served_first(shop):
    bot, telegram, tuno, folder, muse = shop
    tuno.rows[0]["stock"], tuno.funds = 5, 0
    bot.sync_extras()
    order = bot.repo.buy(BUYER, muse, 1)
    assert order.waiting_funds
    _drop(folder, "MUSE-4B_x1_1.txt", _goods(1))
    bot.check_reserve()
    done = bot.repo.get_order(order.id)
    assert done.status == "done" and done.items == _goods(1) and not done.waiting_funds
    assert any(chat == BUYER and "cookie0" in text for chat, text, _ in telegram.sent) or telegram.documents
    assert tuno.calls == [] and bot.repo.waiting_orders() == []


def test_price_never_rises_above_list_for_costly_reserve(shop):
    bot, _, _, folder, muse = shop
    _drop(folder, "MUSE-4B_x1_1.txt", _goods(1))
    bot.check_reserve()
    with bot.repo._tx() as conn:
        conn.execute("UPDATE stock_items SET cost = 5000")
    assert bot.repo.buy(BUYER, muse, 1).total == 2_900


def test_admin_pastes_and_removes_reserve(shop):
    bot, telegram, _, folder, muse = shop
    bot.repo.add_stock(muse, _goods(2))
    bot.handle_update(_click(ADMIN, f"a:p:{muse}", "boss"))
    screen = str(telegram.edits[-1])
    assert "🧺 Dự trữ: <b>2</b>" in screen and f"a:sx:{muse}" in screen and f"a:st:{muse}" in screen
    bot.handle_update(_click(ADMIN, f"a:sx:{muse}", "boss"))
    assert bot.repo.get_product(muse).reserve == 2
    bot.handle_update(_click(ADMIN, f"a:sxy:{muse}", "boss"))
    assert bot.repo.get_product(muse).reserve == 0
    assert bot.repo.add_stock(muse, _goods(2))[0] == 0


def test_folder_setting():
    env = {"STORE_BOT_TOKEN": "t", "STORE_ADMIN_IDS": "1"}
    assert load_settings(env).reserve_dir == DEFAULT_RESERVE_DIR
    assert load_settings({**env, "STORE_RESERVE_DIR": "off"}).reserve_dir == ""

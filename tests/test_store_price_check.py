"""PLAN-259: soát giá — gói lớn rẻ hơn gói nhỏ, gói lớn gần bằng giá gói nhỏ, một món hiện nhiều dòng giá."""

from __future__ import annotations

from store.bot import StoreBot
from store.price_check import Issue, Item, check, pair_key, prune, read_verdict, size, warranty_class
from tests.test_store_bot import ADMIN, FakeTelegram, InlineExecutor, _click, _settings, repo  # noqa: F401


def _kinds(items):
    return [(i.kind, [x.id for x in i.items]) for i in check(items)]


def test_warranty_class_groups_synonyms():
    assert warranty_class("fw") == warranty_class("bhf") == "full"
    assert warranty_class("nw") == warranty_class("kbh") == "none"
    assert warranty_class("bh20d") == "20d" and warranty_class("w25d") == "25d" and warranty_class(None) is None


def test_warranty_separates_same_size_but_keeps_same_warranty():
    # BH 20 ngày vs BHF: khác bảo hành nên là hai món, hết báo «cùng món»
    assert check([Item(1, "ChatGPT Plus 1 tháng BH 20D", 264_000), Item(2, "ChatGPT Plus 1 tháng BHF", 303_000)]) == []
    # FW và BHF đều là bảo hành full: vẫn là một món hai dòng giá
    assert _kinds([Item(1, "Capcut Pro 1M (FW)", 39_000), Item(2, "Capcut Pro 30D BHF", 47_000)]) == [("trung", [1, 2])]


def test_read_verdict_and_prune():
    items = (Item(1, "A BHF", 1), Item(2, "A BHF", 2))
    assert read_verdict(" DIFFERENT ") is False and read_verdict("Same.") is True and read_verdict("ờ") is None
    assert prune([Issue("trung", items)], {pair_key(items)}) == []
    assert prune([Issue("trung", items)], set()) == [Issue("trung", items)]


def test_ai_suppresses_a_pair_it_calls_different(repo):  # noqa: F811
    telegram = FakeTelegram()
    bot = StoreBot(_settings(), repo, telegram, "test_store_bot", executor=InlineExecutor())
    for name, price in (("ChatGPT Plus 1 tháng BHF", 100_000), ("ChatGPT Plus 1 thang BHF", 120_000)):
        repo.add_stock(repo.add_product(name, price, ""), ["x"])
    assert bot.price_issues()  # luật báo «cùng món»
    calls = []
    bot.chat_generate = lambda p: (calls.append(p), ("DIFFERENT", {}))[1]
    bot.refresh_price_ai()
    assert len(calls) == 1 and bot.price_issues() == []  # AI nói khác → hết báo
    bot.refresh_price_ai()
    assert len(calls) == 1  # đã nhớ, không hỏi lại


def test_size_reads_amounts_and_days():
    assert size("Muse Ai 2 Billion Token (NW)")[1] == 2e9 and size("MUSE AI 4B TOKENS (BH 6H)")[1] == 4e9
    assert size("Muse Ai 2 Billion Token (NW)")[0] == size("MUSE AI 4B TOKENS (BH 6H)")[0]
    assert size("HMA VPN 30D (FW)")[1] == 30 and size("HMA VPN (7 Days)")[1] == 7
    assert size("Veo3 45K Credits (W25D)")[1] == 45_000  # hạn bảo hành không phải dung lượng
    assert size("Netflix") is None


def test_flags_the_live_muse_and_hma_cases():
    items = [Item(1, "Muse AI 1B Tokens (NW)", 2_700), Item(2, "MUSE AI 4B TOKENS (BH 6H)", 2_900),
             Item(3, "Muse Ai 2 Billion Token (NW)", 4_400), Item(4, "MUSE AI 1B TOKEN (NW)", 2_200),
             Item(5, "HMA VPN (7 Days)", 20_000), Item(6, "HMA VPN 30D (FW)", 22_000)]
    assert _kinds(items) == [("dao", [3, 2]), ("trung", [4, 1]), ("gan", [5, 6]), ("gan", [1, 2])]


def test_sane_ladder_is_quiet():
    items = [Item(1, "Muse AI 1B (NW)", 2_000), Item(2, "Muse AI 4B (NW)", 5_900), Item(3, "Muse AI 30B (NW)", 22_000),
             Item(4, "Surfshark VPN 7D", 20_000), Item(5, "Surfshark VPN 2M", 55_000), Item(6, "Capcut Pro 1M", 35_000)]
    assert check(items) == []


def test_bot_alerts_once_and_shows_screen(repo):  # noqa: F811
    telegram = FakeTelegram()
    bot = StoreBot(_settings(), repo, telegram, "test_store_bot", executor=InlineExecutor())
    for name, price in (("Muse AI 1B (NW)", 2_700), ("Muse AI 4B (NW)", 2_900)):
        repo.add_stock(repo.add_product(name, price, ""), [f"{name}-{i}" for i in range(3)])
    bot.alert_price_issues()
    bot.alert_price_issues()
    alerts = [t for t in telegram.texts_to(ADMIN) if "Giá lệch" in t]
    assert len(alerts) == 1 and "1 chỗ" in alerts[0]
    bot.handle_update(_click(ADMIN, "apc", "boss"))
    assert "Gói lớn gần bằng giá gói nhỏ" in telegram.edits[-1][2]
    bot.handle_update(_click(ADMIN, "agp", "boss"))
    assert "Giá lệch (1)" in str(telegram.edits[-1][3])


def test_million_credits_are_sizes_not_months():
    small, big = "10M Credit API Claude 1 Tháng - BHF", "50M Credit API Claude 1 Tháng - BHF"
    assert size(small)[1] == 10e6 and size(big)[1] == 50e6
    dollars = Item(3, "500$ API CLAUDE 30D (FW)", 220_000)  # đo bằng đô, không so với gói đo bằng token
    assert _kinds([Item(1, small, 33_000), Item(2, big, 69_000), dollars]) == []
    assert _kinds([Item(1, small, 70_000), Item(2, big, 69_000)]) == [("dao", [1, 2])]

"""PLAN-294: thứ tự món và tên món trên bot + web; món bán chạy cho web."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from store import messages as msg
from store.site.site_api import ai_store_json
from tests.test_store_bot import product, repo  # noqa: F401


@pytest.fixture
def make(repo, product):  # noqa: F811
    base = repo.get_product(product)
    return lambda i, name, price, stock=5: replace(base, id=i, name=name, price=price, stock=stock)


def test_gpt_group_is_sorted_by_price_sold_out_last(make):
    items = [make(1, "GPT Plus 4 tháng", 800), make(2, "Codex Verify Phone", 11), make(3, "ChatGPT Plus 1M", 200),
             make(4, "Chat GPT rẻ", 5, stock=0)]
    (category, shown), = msg.by_category(items)
    assert category.key == "gpt" and [p.id for p in shown] == [2, 3, 1, 4]


@pytest.mark.parametrize("name, key", [
    ("20M Credit API DeepSeek 1 Tháng - BHF", "api_deepseek"), ("FPT Play Premium chính chủ 3 tháng", "fun"),
    ("Clone 6159 - name việt", "facebook"), ("50M Credit API Claude 1 Ngày", "api_claude")])
def test_groups(name, key):
    assert msg.category_of(name).key == key


@pytest.mark.parametrize("raw, nice", [
    ("Capcut Pro TEAM 30D BH 30 ngày", "CapCut Pro Team 30 ngày"), ("🔥Muse AI 100 video 1 tháng BHF", "Muse AI 100 video 1 tháng"),
    ("SLOT Adobe All Apps 1 tháng", "Slot Adobe All Apps 1 tháng")])
def test_names(raw, nice):
    assert msg.nice_name(raw) == nice


def test_hot_ids_only_in_stock_most_sold_first(make):
    items = [make(1, "Muse A", 10), make(2, "Muse B", 10), make(3, "Muse C", 10, stock=0), make(4, "Muse D", 10)]
    settings = SimpleNamespace(bot_username="bot")
    data = ai_store_json(settings, items, {1: 2, 2: 9, 3: 99})
    assert data["hot"] == [2, 1] and "99" not in str(data["hot"])
    assert ai_store_json(settings, items)["hot"] == []

"""PLAN-202: bai so hai shop tu review. Bridge gia, DB tam, khong mo Cloak va khong dang Threads."""

from datetime import datetime, timedelta, timezone

import pytest

from cashback_bot import product_review
from cashback_bot.db import TrackingRepository
from cashback_bot.product_review import CatalogShop

NOW = datetime(2026, 12, 2, 4, 0, tzinfo=timezone.utc)


class FakeFetcher:
    def __init__(self, details, reviews):
        self.details = details
        self.payloads = reviews
        self.calls = []

    def detail(self, shop_id, item_id):
        self.calls.append(("detail", shop_id, item_id))
        return self.details[(shop_id, item_id)]

    def reviews(self, shop_id, item_id):
        self.calls.append(("reviews", shop_id, item_id))
        return self.payloads[(shop_id, item_id)]


def _summary(total=20):
    return {"rating_total": total, "stars": {"1": 1, "2": 1, "3": 2, "4": 6, "5": 10}}


def _reviews(*comments, author="nguoi_mua_an"):
    return {"summary": _summary(), "reviews": [{"comment": text, "author": author, "star": 5} for text in comments]}


@pytest.fixture
def repo(tmp_path):
    database = TrackingRepository(str(tmp_path / "cashback.sqlite"))
    database.migrate()
    return database


def _catalog():
    return {"polo": (
        CatalogShop("SSIXMEN", "11", "101"),
        CatalogShop("POLOMANOR", "22", "202"),
        CatalogShop("DONGHANG", "33", "303"),
    )}


def test_flag_off_does_not_call_bridge(repo, monkeypatch):
    monkeypatch.setattr(product_review, "CATALOG", _catalog())
    fetcher = FakeFetcher({}, {})
    assert product_review.draft_comparison(now=NOW, repo=repo, fetcher=fetcher) is None
    assert fetcher.calls == []


def test_two_shops_make_one_post_without_names_or_discount(repo, monkeypatch):
    monkeypatch.setattr(product_review, "CATALOG", _catalog())
    repo.set_state(product_review.FLAG_KEY, "1")
    fetcher = FakeFetcher(
        {("11", "101"): {"name": "Ao polo SSIXMEN"}, ("22", "202"): {"name": "Ao polo POLOMANOR"}},
        {
            ("11", "101"): _reviews("vai cotton mem", "vai cotton mat", "form rong"),
            ("22", "202"): _reviews("duong may deu", "duong may sach", "mau dung"),
        },
    )
    draft = product_review.draft_comparison(now=NOW, repo=repo, fetcher=fetcher)
    assert draft is not None
    assert "SSIXMEN" in draft.text and "POLOMANOR" in draft.text
    assert "nguoi_mua_an" not in draft.text
    assert "%" not in draft.text and "thắng" not in draft.text.casefold()
    assert "vai cotton" in draft.text
    assert "form rong" not in draft.text
    assert product_review.same_post(draft.text, draft.receipt)
    assert fetcher.calls.count(("reviews", "11", "101")) == 1


def test_fresh_cache_does_not_call_bridge_again(repo, monkeypatch):
    monkeypatch.setattr(product_review, "CATALOG", _catalog())
    repo.set_state(product_review.FLAG_KEY, "1")
    fetcher = FakeFetcher(
        {("11", "101"): {"name": "Ao polo SSIXMEN"}, ("22", "202"): {"name": "Ao polo POLOMANOR"}},
        {
            ("11", "101"): _reviews("vai cotton mem", "vai cotton mat"),
            ("22", "202"): _reviews("duong may deu", "duong may sach"),
        },
    )
    assert product_review.draft_comparison(now=NOW, repo=repo, fetcher=fetcher) is not None
    calls = len(fetcher.calls)
    assert product_review.draft_comparison(now=NOW + timedelta(hours=1), repo=repo, fetcher=fetcher) is not None
    assert len(fetcher.calls) == calls


def test_captcha_side_uses_same_tier_stand_in(repo, monkeypatch):
    monkeypatch.setattr(product_review, "CATALOG", _catalog())
    repo.set_state(product_review.FLAG_KEY, "1")

    class CaptchaThenStandIn(FakeFetcher):
        def reviews(self, shop_id, item_id):
            self.calls.append(("reviews", shop_id, item_id))
            if (shop_id, item_id) == ("11", "101"):
                raise RuntimeError("captcha")
            return self.payloads[(shop_id, item_id)]

    fetcher = CaptchaThenStandIn(
        {
            ("11", "101"): {"name": "Ao polo SSIXMEN"},
            ("22", "202"): {"name": "Ao polo POLOMANOR"},
            ("33", "303"): {"name": "Ao polo dong hang"},
        },
        {
            ("22", "202"): _reviews("duong may deu", "duong may sach"),
            ("33", "303"): _reviews("vai day dep", "vai day mem"),
        },
    )
    draft = product_review.draft_comparison(now=NOW, repo=repo, fetcher=fetcher)
    assert draft is not None
    assert "SSIXMEN" not in draft.text
    assert "POLOMANOR" in draft.text and "DONGHANG" in draft.text


def test_one_usable_shop_does_not_publish(repo, monkeypatch):
    monkeypatch.setattr(product_review, "CATALOG", {"polo": _catalog()["polo"][:2]})
    repo.set_state(product_review.FLAG_KEY, "1")
    fetcher = FakeFetcher(
        {("11", "101"): {"name": "Ao polo SSIXMEN"}, ("22", "202"): {"name": "Ao polo POLOMANOR"}},
        {("11", "101"): _reviews("vai cotton mem"), ("22", "202"): _reviews()},
    )
    assert product_review.draft_comparison(now=NOW, repo=repo, fetcher=fetcher) is None

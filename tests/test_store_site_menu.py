"""PLAN-224 / PLAN-233: menu chính 5 mục theo việc của khách, tab phụ cho trang mua hàng, chân trang chia nhóm."""

import re

from store_bot.site.info import lookup_html
from tests.test_store_site_ui import _pages, _settings

MENU = ["/", "/ma-giam-gia", "/hoan-tien", "/ai-store", "/tra-cuu"]


def _nav(page: str, cls: str) -> str:
    return page.split(f'<nav class="{cls}"', 1)[1].split("</nav>", 1)[0]


def _hrefs(html: str) -> list[str]:
    return re.findall(r'href="([^"#]+)"', html)


def test_same_items_on_top_bar_and_bottom_bar():
    for page in (*_pages().values(), lookup_html(_settings())):
        assert _hrefs(_nav(page, "nav")) == MENU and _hrefs(_nav(page, "tabbar")) == MENU


def test_shopping_pages_have_one_current_tab():
    for key, path in (("home", "/"), ("flash", "/flash-sale"), ("tiktok", "/tiktok")):
        page = _pages()[key]
        assert re.findall(r'href="([^"]+)" aria-current="page"', _nav(page, "subnav")) == [path]
        assert '<a href="/" aria-current="true">' in _nav(page, "nav")


def test_info_page_marks_itself_and_has_no_shopping_tabs():
    page = lookup_html(_settings())
    assert 'class="subnav"' not in page and 'href="/tra-cuu" aria-current="page"' in _nav(page, "nav")
    assert 'aria-current="true"' not in _nav(page, "nav")


def test_footer_groups_every_page():
    footer = _pages()["home"].split("<footer>", 1)[1].split("</footer>", 1)[0]
    assert re.findall(r'<nav aria-label="([^"]+)"', footer) == ["Săn deal", "Tiền của bạn", "Hỗ trợ"]
    assert {*MENU, "/flash-sale", "/tiktok", "/tin-cay", "/ai-store"} <= set(_hrefs(footer))

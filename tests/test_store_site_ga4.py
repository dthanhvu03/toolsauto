"""PLAN-216: GA4 gắn trong mã nguồn web."""

from __future__ import annotations

from dataclasses import replace

from store_bot.config import _ga4_id
from store_bot.site import deals_html, flash_html, landing_html, outfits_html, tet_html, tiktok_html
from store_bot.site.deals import DealFeed
from store_bot.site.flash import EMPTY
from store_bot.site.guard import SECURITY_HEADERS
from tests.test_store_site_proof import NOW
from tests.test_store_site_ui import TIKTOK, _settings

GTAG = '<script async src="https://www.googletagmanager.com/gtag/js?id=G-YMJCXVCWQY"></script>'


def _pages(settings):
    return {"home": deals_html(settings, DealFeed((), NOW), now=NOW), "tet": tet_html(settings, DealFeed((), NOW), now=NOW),
            "flash": flash_html(settings, EMPTY, now=NOW), "tiktok": tiktok_html(settings, TIKTOK),
            "outfits": outfits_html(settings, (), now=NOW), "ai-store": landing_html(settings, ga=True)}


def test_every_site_page_has_one_tag_in_head_and_click_event():
    for name, page in _pages(_settings()).items():
        head = page.split("</head>")[0]
        assert page.count(GTAG) == 1 and GTAG in head, name
        assert head.count("gtag('config','G-YMJCXVCWQY')") == 1, name  # một page_view mặc định mỗi lượt tải
        assert "marketplace_outbound_click" in head and "{marketplace:m}" in head, name  # chỉ tên sàn
        assert head.index("window.nativeReplace=") < head.index(GTAG), name  # giữ replaceState gốc trước gtag.js
    assert GTAG not in landing_html(_settings())  # cửa API (host khác) không gắn


def test_filters_change_url_without_gtag_history_wrapper():
    for name in ("home", "tet", "tiktok"):
        page = _pages(_settings())[name]
        assert "(window.nativeReplace||history.replaceState).call(history,null," in page, name
        assert "history.replaceState(null," not in page, name


def test_ga_id_setting_and_csp():
    assert _ga4_id(None) == "G-YMJCXVCWQY" and _ga4_id("") == "" and _ga4_id(" g-abc123 ") == "G-ABC123"
    assert _ga4_id("G-1');alert(1)//") == ""  # chèn vào <script>: chỉ nhận dạng G-XXXX
    off = _pages(replace(_settings(), site_ga4_id=""))
    assert all("googletagmanager" not in page for page in off.values())
    csp = SECURITY_HEADERS["Content-Security-Policy"]
    assert "script-src 'self' 'unsafe-inline' https://static.cloudflareinsights.com https://www.googletagmanager.com" in csp
    assert "https://*.google-analytics.com" in csp and "https://*.analytics.google.com" in csp

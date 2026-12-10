"""PLAN-207: giao diện theo việc của khách. Biểu tượng Lucide thay emoji, ô dán link, chọn kênh Telegram / Zalo."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from cashback_bot import start_links
from cashback_bot.service import start_source, web_deal_url
from store_bot.config import DEFAULT_CASHBOT_ZALO_URL, Settings, load_settings
from store_bot.site import _DIR, deals_html, flash_html, tiktok_html
from store_bot.site.deals import EMPTY as DEALS_EMPTY
from store_bot.site.flash import build_feed
from store_bot.site.tiktok import TikTokFeed, pick
from tests.test_store_site_tiktok import FOUND

NOW = datetime(2026, 12, 8, 4, 30, tzinfo=timezone.utc)
T = int(NOW.timestamp())
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


def _settings(**extra) -> Settings:
    return Settings(bot_token="t", admin_ids=frozenset({1}), deals_db_path="/nonexistent.sqlite",
                    affiliate_id="17312345678", **extra)


def _row(item: int, start: int) -> dict:
    return {"itemid": item, "shopid": 77, "title": f"Món {item}", "price": 9_000, "original_price": 90_000,
            "percent": 90, "amount": 50, "sale_time": start, "img": "https://down-vn.img.susercontent.com/file/a"}


FLASH = build_feed([_row(1, T - 1800), _row(2, T - 1800), _row(3, T + 1800)], NOW)
TIKTOK = TikTokFeed(pick(FOUND), 1_796_706_000.0)


def _pages(settings: Settings | None = None) -> dict[str, str]:
    settings = settings or _settings()
    return {"home": deals_html(settings, DEALS_EMPTY, flash=FLASH, now=NOW, tiktok=TIKTOK),
            "flash": flash_html(settings, FLASH, now=NOW), "tiktok": tiktok_html(settings, TIKTOK)}


def _links(page: str) -> dict:
    return json.loads(page.split('id="bot-links">', 1)[1].split("</script>", 1)[0])


def test_pages_use_real_icons_not_emoji():
    sprite = (_DIR / "ui/icons.svg").read_text(encoding="utf-8")
    have = set(re.findall(r'<symbol id="i-([a-z0-9-]+)"', sprite))
    assert "ISC License" in sprite and len(have) >= 40
    for name, page in _pages().items():
        visible = re.sub(r"<script.*?</script>", "", page, flags=re.S)
        assert not EMOJI.search(visible), f"{name}: còn emoji {EMOJI.findall(visible)[:5]}"
        used = set(re.findall(r'#i-([a-z0-9-]+)', page)) | set(re.findall(r"ic\('([a-z0-9-]+)'\)", page))
        assert used and used <= have, f"{name}: thiếu biểu tượng {used - have}"
        assert '<symbol id="i-leaf"' in page


def test_home_puts_paste_box_first_then_strips():
    page = _pages()["home"]
    assert page.index('id="link"') < page.index('class="strip flashy"') < page.index('id="deals"') \
        < page.index('id="tt-title"') < page.index('id="nhan-hoan"')
    assert 'id="go"' in page and 'id="paste"' in page and "Kiểm tra hoàn tiền" in page
    assert '<a class="all" href="/tiktok">3 món' in page and 'class="mini" href="/tiktok/mua/1006"' in page
    # AI Store chỉ còn ở chân trang, không ở thanh điều hướng.
    nav = page.split('<nav class="nav"', 1)[1].split("</nav>", 1)[0]
    assert "AI Store" not in nav and 'href="/ai-store"' in page.split("<footer>", 1)[1]


def test_bot_link_templates_include_tiktok_web_and_zalo():
    links = _links(_pages()["home"])
    assert links["deal"] == "https://t.me/zt_shopee_bot?start=w_{shop}_{item}"
    assert links["tiktok"] == "https://t.me/zt_shopee_bot?start=tt_{product}"
    assert links["web"] == "https://t.me/zt_shopee_bot?start=web" and links["zalo"] == DEFAULT_CASHBOT_ZALO_URL
    filled = links["tiktok"].replace("{product}", "1731897625963104941").split("start=")[1]
    assert start_links.TIKTOK_RE.fullmatch(filled)



def test_short_link_code_reaches_bot_as_the_same_link():
    """Dán link rút gọn ở trang chủ: web gửi `l_<máy>_<mã>`, bot dựng lại đúng link khách dán (không mở bot trống)."""
    links = _links(_pages()["home"])
    assert links["short"] == "https://t.me/zt_shopee_bot?start=l_{host}_{code}"
    page = _pages()["home"]
    for host, prefix in start_links.SHORT_HOSTS.items():
        assert f"'{host}'" in page or host == "t"  # bảng máy JS khớp Python
        code = links["short"].replace("{host}", host).replace("{code}", "3Qn8C1iK").split("start=")[1]
        assert len(code) <= 64 and web_deal_url(f"/start {code}") == f"{prefix}3Qn8C1iK"
        assert start_source(f"/start {code}") == "web"
    assert web_deal_url("/start l_x_3Qn8C1iK") is None and web_deal_url("/start l_v_a b") is None

def test_channel_switch_follows_zalo_setting():
    for page in _pages().values():
        assert 'data-ch="zalo"' in page and 'data-ch="telegram"' in page
    off = _pages(_settings(cashbot_zalo_url=""))
    for page in off.values():
        assert 'data-ch="zalo"' not in page and _links(page)["zalo"] == ""


def test_zalo_url_setting():
    base = {"STORE_BOT_TOKEN": "t", "STORE_ADMIN_IDS": "1"}
    assert load_settings(base).cashbot_zalo_url == DEFAULT_CASHBOT_ZALO_URL
    assert load_settings({**base, "STORE_CASHBOT_ZALO_URL": "off"}).cashbot_zalo_url == ""
    assert load_settings({**base, "STORE_CASHBOT_ZALO_URL": "https://zalo.me/123"}).cashbot_zalo_url == "https://zalo.me/123"
    assert load_settings({**base, "STORE_CASHBOT_ZALO_URL": "javascript:x"}).cashbot_zalo_url == DEFAULT_CASHBOT_ZALO_URL

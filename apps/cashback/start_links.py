"""Mã trong link mở Cashbot `t.me/<bot>?start=<mã>` từ web chondogiadung (PLAN-206 mục 2).

Một chỗ ghép (web Python, JS trang Flash qua `templates`) và một chỗ đọc (bot), để đổi quy ước ở đây là hai bên cùng
đổi. Telegram chỉ nhận chữ, số, gạch dưới, tối đa 64 ký tự.

- `web`: mở bot từ menu web (nguồn khách «web»).
- `w_<shop>_<item>`: món Shopee (PLAN-205 Đợt 2): bot tạo link như khi khách tự dán.
- `tt_<product>`: món TikTok Shop (PLAN-205 §9).
- `f_<giờ mở unix>_<shop>_<item>`: nhắc giờ Flash Sale (PLAN-205 Đợt 4, `flash_remind`).
- `<mã>__<nguồn>_<chiến dịch>`: nguồn khách nối sau hai gạch dưới (PLAN-223, `attribution`).
- `dn_<mã>`: đăng nhập web bằng app Telegram (PLAN-290, `tg_login`).
- `l_<máy>_<mã>`: link rút gọn khách dán ở ô trang chủ (`vn.shp.ee/<mã>`…): bot dựng lại link rồi xử lý như khách tự dán.
"""

from __future__ import annotations

import re

from cashback import attribution

WEB = "web"
SUPPORT = "hotro"  # mở thẳng trang Hỗ trợ / khiếu nại (PLAN-223)
LOOKUP = "tracuu"  # mở trang Tra cứu đơn
DEAL = "w_{shop}_{item}"
TIKTOK = "tt_{product}"
REMIND = "f_{start}_{shop}_{item}"
SHORT = "l_{host}_{code}"
LOGIN = "dn_{code}"
# Mã máy → đầu link rút gọn. JS trang chủ dùng cùng bảng (qua `templates`).
SHORT_HOSTS = {
    "s": "https://s.shopee.vn/",
    "v": "https://vn.shp.ee/",
    "vt": "https://vt.tiktok.com/",
    "vm": "https://vm.tiktok.com/",
    "t": "https://www.tiktok.com/t/",
}

DEAL_RE = re.compile(r"w_(\d{1,12})_(\d{1,15})")
TIKTOK_RE = re.compile(r"tt_(\d{6,25})")
REMIND_RE = re.compile(r"f_(\d{10})_(\d{1,12})_(\d{1,15})")
LOGIN_RE = re.compile(r"dn_([0-9a-f]{32})")
SHORT_RE = re.compile(r"l_(s|v|vt|vm|t)_([A-Za-z0-9-]{3,40})")


def url(bot: str, code: str) -> str:
    """Link mở bot với mã; chưa cấu hình bot thì chuỗi rỗng."""
    return f"{bot}?start={code}" if bot else ""


def web(bot: str) -> str:
    return url(bot, WEB)


def deal(bot: str, shop_id: int, item_id: int) -> str:
    return url(bot, DEAL.format(shop=shop_id, item=item_id))


def tiktok(bot: str, product_id: str | int) -> str:
    return url(bot, TIKTOK.format(product=product_id))


def remind(bot: str, start: int, shop_id: int, item_id: int) -> str:
    return url(bot, REMIND.format(start=start, shop=shop_id, item=item_id))


def login(bot: str, code: str) -> str:
    return url(bot, LOGIN.format(code=code))


def short_url(code: str) -> str | None:
    """`l_v_3Qn8C1iK` → `https://vn.shp.ee/3Qn8C1iK`; mã sai thì None."""
    found = SHORT_RE.fullmatch(code)
    return f"{SHORT_HOSTS[found.group(1)]}{found.group(2)}" if found else None


def templates(bot: str) -> dict[str, str]:
    """Mẫu cho JS: thay `{shop}`, `{item}`, `{start}`, `{product}`, `{host}`, `{code}` (ô dán link trang chủ, PLAN-207)."""
    if not bot:
        return {}
    return {"deal": url(bot, DEAL), "remind": url(bot, REMIND), "tiktok": url(bot, TIKTOK), "short": url(bot, SHORT),
            "web": web(bot), "src": len(attribution.SEP)}  # số gạch dưới trước mã nguồn (app.js)

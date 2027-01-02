"""Gắn mã giới thiệu của shop vào link trang dịch vụ trong mô tả món nguồn (PLAN-302).

Khai ở `STORE_REFERRAL_LINKS` trong `.env`: các link giới thiệu đầy đủ, cách nhau dấu phẩy. Mô tả nguồn nhắc trang chủ
của dịch vụ đó thì đổi thành link của shop.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit


def parse(raw: str) -> dict[str, str]:
    """`https://wibi.pro/?ref=ABC` → {"wibi.pro": "https://wibi.pro/?ref=ABC"}; mục không phải link https thì bỏ."""
    links = {}
    for link in (part.strip() for part in raw.split(",")):
        url = urlsplit(link)
        if url.scheme == "https" and url.hostname and url.query:
            links[url.hostname.removeprefix("www.")] = link
    return links


def apply(text: str, links: dict[str, str]) -> str:
    """Link trang chủ → link giới thiệu. Tên miền viết trơn («WIBI.PRO») bỏ đuôi: Telegram tự biến nó thành link
    không có mã. Link tới trang con giữ nguyên."""
    for host, link in links.items():
        name = re.escape(host)
        text = re.sub(rf"(?i)https?://(?:www\.)?{name}/?(?![\w/?#&=-])", lambda _m: link, text)
        text = re.sub(rf"(?i)(?<![\w@./-])(?:www\.)?({re.escape(host.rsplit('.', 1)[0])})\.{re.escape(host.rsplit('.', 1)[1])}(?![\w/?.-])",
                      r"\1", text)
    return text

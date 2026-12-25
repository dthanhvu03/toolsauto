"""Danh mục shop: món vào đúng nhóm theo từ khoá đứng sớm nhất, cùng hãng đứng cạnh nhau, tên bớt IN HOA."""

from __future__ import annotations

import pytest

from store import messages as msg
from store import price_check
from store.db import Product


@pytest.mark.parametrize("name, key", [
    ("10M Credit API Codex 1 Tháng - BHF", "api_codex"), ("100$ API Claude 30D (FW)", "api_claude"),
    ("Grok API 50M Credit 1 tháng BHF", "api_ai"), ("𝐕𝐈𝐏 𝟭. API MUSE - Tạo 250 video 10s - 30D BH 15D", "api_ai"),
    ("API Cursor Pro 2600 Credits 1 tháng BHF", "api_ai"), ("Outlook Trusted (Graph API) | Live 3-6T", "mail"), ("Codex Verify Phone", "gpt"), ("Chat GPT Plus", "gpt"),
    ("MUSE AI 1B - GMAIL (W1D)", "muse"), ("🔥GMAIL SẴN TRIAL GPT,YTB PRE,CAPCUT", "mail"), ("Dola Cookie | Facebook", "ai"),
    ("Admin MS365 12M (FW)", "office"), ("Key Windows 10/11 Pro", "office"), ("ZOOM PRO 14 NGÀY", "office"),
    ("Autodesk App All", "office"), ("HMA Account 1 Tháng", "vpn"), ("Proxy V4 US Datacenter", "vpn"),
    ("Proton Unlimited 1 tháng", "vpn"), ("WInk VIp+ 1M (FW)", "design"), ("Meitu Vip 12M (FW)", "design"),
    ("Veo3 45K Credits", "video"), ("🔥ElevenLabs Redeem 131K Credit", "video"), ("Tài khoản VieON VIP 3 tháng", "fun"),
    ("Hàng lạ", "other"),
])
def test_mon_vao_dung_nhom(name, key):
    assert msg.category_of(name).key == key


def test_nhom_api_xep_goi_dai_ngay_truoc_roi_gia():
    names = [("10M Credit API Claude 1 Ngày - BHF", 28), ("50M Credit API Claude 1 Tháng - BHF", 69),
             ("1B Credit API Claude 7 Ngày - BHF", 657), ("10M Credit API Claude 1 Tháng - BHF", 33)]
    (_, found), = msg.by_category([Product(i, n, "", price, True, 5) for i, (n, price) in enumerate(names)])
    assert [p.price for p in found] == [33, 69, 657, 28]


def test_soat_gia_khong_so_credit_khac_han_dung():
    items = [price_check.Item(1, "200M Credit API Codex 1 Tháng - BHF", 233), price_check.Item(2, "500M Credit API Codex 7 Ngày - BHF", 220)]
    assert price_check.check(items) == []
    items.append(price_check.Item(3, "500M Credit API Codex 1 Tháng - BHF", 200))
    assert [i.kind for i in price_check.check(items)] == ["dao"]


def test_cung_hang_dung_canh_nhau_mon_het_xuong_cuoi():
    names = [("NordVPN 7D", 20, 1), ("HMA VPN 30D", 24, 1), ("ExpressVPN 3D", 90, 1), ("HMA VPN 7D", 20, 1), ("NordVPN 3D", 1, 0)]
    items = [Product(i, name, "", price, True, stock) for i, (name, price, stock) in enumerate(names, 1)]
    (_, found), = msg.by_category(items)
    assert [p.name for p in found] == ["ExpressVPN 3D", "HMA VPN 7D", "HMA VPN 30D", "NordVPN 7D", "NordVPN 3D"]


@pytest.mark.parametrize("raw, nice", [
    ("SLOT CANVA PRO 1 THÁNG BHF", "Slot Canva Pro 1 tháng"), ("MUSE AI TK TRẮNG ( CHƯA REDEEM MÃ ) (BH 6H)",
                                                               "Muse AI TK trắng (chưa redeem mã)"),
    ("CHATGPT GGPAY 1M (W12H)", "ChatGPT GGPay 1 tháng"), ("WInk VIp+ 1M (FW)", "Wink VIP+ 1 tháng"),
    ("Slot riêng tư Netflix Premium 4K 3TH (BHF)", "Slot riêng tư Netflix Premium 4K 3 tháng"),
    ("𝐕𝐈𝐏 𝟭. API MUSE - 30D BH 15D", "VIP 1. API Muse - 30 ngày"),
    ("KEY HMA VPN Androi/PC 30 ngày BHF", "KEY HMA VPN Android/PC 30 ngày"),
])
def test_ten_bot_in_hoa(raw, nice):
    assert msg.nice_name(raw) == nice

"""Danh mục shop: món vào đúng nhóm theo từ khoá đứng sớm nhất, cùng hãng đứng cạnh nhau, tên bớt IN HOA."""

from __future__ import annotations

import pytest

from store import messages as msg
from store.db import Product


@pytest.mark.parametrize("name, key", [
    ("10M Credit API Codex 1 Tháng - BHF", "gpt"), ("Codex Verify Phone", "gpt"), ("Chat GPT Plus", "gpt"),
    ("MUSE AI 1B - GMAIL (W1D)", "muse"), ("🔥GMAIL SẴN TRIAL GPT,YTB PRE,CAPCUT", "mail"), ("Dola Cookie | Facebook", "ai"),
    ("Admin MS365 12M (FW)", "office"), ("Key Windows 10/11 Pro", "office"), ("ZOOM PRO 14 NGÀY", "office"),
    ("Autodesk App All", "office"), ("HMA Account 1 Tháng", "vpn"), ("Proxy V4 US Datacenter", "vpn"),
    ("Proton Unlimited 1 tháng", "vpn"), ("WInk VIp+ 1M (FW)", "design"), ("Meitu Vip 12M (FW)", "design"),
    ("Veo3 45K Credits", "video"), ("🔥ElevenLabs Redeem 131K Credit", "video"), ("Tài khoản VieON VIP 3 tháng", "fun"),
    ("Hàng lạ", "other"),
])
def test_mon_vao_dung_nhom(name, key):
    assert msg.category_of(name).key == key


def test_cung_hang_dung_canh_nhau_mon_het_xuong_cuoi():
    names = [("NordVPN 7D", 20, 1), ("HMA VPN 30D", 24, 1), ("ExpressVPN 3D", 90, 1), ("HMA VPN 7D", 20, 1), ("NordVPN 3D", 1, 0)]
    items = [Product(i, name, "", price, True, stock) for i, (name, price, stock) in enumerate(names, 1)]
    (_, found), = msg.by_category(items)
    assert [p.name for p in found] == ["ExpressVPN 3D", "HMA VPN 7D", "HMA VPN 30D", "NordVPN 7D", "NordVPN 3D"]


@pytest.mark.parametrize("raw, nice", [
    ("SLOT CANVA PRO 1 THÁNG BHF", "Slot Canva Pro 1 tháng"), ("MUSE AI TK TRẮNG ( CHƯA REDEEM MÃ ) (BH 6H)",
                                                               "Muse AI TK trắng (chưa redeem mã)"),
    ("CHATGPT GGPAY 1M (W12H)", "ChatGPT GGPay 1 tháng"), ("WInk VIp+ 1M (FW)", "Wink VIP+ 1 tháng"),
    ("KEY HMA VPN Androi/PC 30 ngày BHF", "KEY HMA VPN Android/PC 30 ngày"),
])
def test_ten_bot_in_hoa(raw, nice):
    assert msg.nice_name(raw) == nice

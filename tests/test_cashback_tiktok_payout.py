"""PLAN-225: kỳ thanh toán TikTok dùng chung bộ đối soát Shopee, hoa hồng ghi sổ trước thuế, thẻ báo giá ghi rõ
ước tính. SQLite tạm, RioHub giả, không gọi mạng."""

from __future__ import annotations

import json
import sqlite3
from datetime import timedelta

import pytest

from cashback_bot import tiktok_payout, tiktok_sync
from cashback_bot.riohub_client import parse_order
from cashback_bot.settlement import MATCHED, SettlementEngine
from tests.test_cashback_tiktok import ADMIN, NOW, FakeOrders, _bot, _conversion, _entry, _links, _order, _tiktok_link
from tests.test_cashback_wallet import _financially_ready

PAID = {"status": 2, "actual": "13500.00", "est_commission": "13500.00", "isr": "-750.00", "iva": "-750.00", "pit": None,
        "settled_at_iso": "2026-10-26T01:00:00Z"}
LATER = NOW + timedelta(days=30)


def _batches(bot):
    with bot.repo.connect() as conn:
        return conn.execute("SELECT * FROM settlement_batches WHERE shopee_payment_ref LIKE 'tiktok-%' ORDER BY id").fetchall()


def _admin(bot, data: str):
    return bot.admin_panel.handle_callback(ADMIN, data, "private", LATER)


def _buttons(reply) -> list[str]:
    return [data for row in reply.inline_keyboard for _label, data in row]


def test_hoa_hong_truoc_thue_khong_tru_hai_lan(tmp_path):
    """Số thật đơn 12/2026: thực nhận 2.316đ = 2.574đ − 129đ − 129đ; ước tính 7.074đ = 7.860đ − 393đ − 393đ."""
    base = {"order_id": "1", "sku_id": "2"}
    paid = parse_order({**base, "status": 2, "actual_commission": "2316.00", "isr": "-129.00", "iva": "-129.00", "pit": None})
    wait = parse_order({**base, "status": 1, "est_commission": "7074.00", "est_isr": "-393.00", "est_iva": "-393.00"})
    old = parse_order({**base, "status": 2, "actual_commission": "3220.00", "pit": "0.00"})
    assert paid.actual_commission_vnd + paid.tax_vnd == 2_574 and wait.est_commission_vnd + wait.tax_vnd == 7_860
    assert old.tax_vnd == 0
    bot = _bot(tmp_path)
    tiktok_sync.run(bot.repo, FakeOrders([_order(_tiktok_link(bot), **PAID)]), NOW)
    bot.refresh_wallet(NOW)
    assert _conversion(bot)["net_commission_vnd"] == 15_000
    assert _entry(bot)["cashback_vnd"] == _links(bot)[0]["estimated_cashback"], "đúng bằng số báo lúc tạo link"


def test_phi_dich_vu_khop_hai_ky_that():
    assert (tiktok_payout.service_fee(4_416), tiktok_payout.service_fee(2_316)) == (68, 36)


def test_tinh_lai_don_cu_tu_du_lieu_da_luu(tmp_path):
    bot = _bot(tmp_path)
    tiktok_sync.run(bot.repo, FakeOrders([_order(_tiktok_link(bot), **PAID)]), NOW)
    with bot.repo.connect() as conn:
        conn.execute("UPDATE shopee_conversions SET net_commission_vnd = 13500, gross_commission_vnd = 13500")
    assert tiktok_sync.recalc_tax(bot.repo, NOW) == 1 and _conversion(bot)["net_commission_vnd"] == 15_000
    assert tiktok_sync.recalc_tax(bot.repo, NOW) == 0, "chạy lại không ghi gì"
    with bot.repo.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM admin_notifications WHERE event_type = 'ORDER_ORDER_UPDATE'").fetchone()[0] == 0


def test_tu_don_da_tra_toi_vi_khach(tmp_path):
    bot = _bot(tmp_path)
    sub = _tiktok_link(bot)
    rows = [_order(sub, **PAID), _order(sub, sku_id="1730000000000010", **PAID),  # một đơn hai món
            _order("", order_id="5800000000000002", **{**PAID, "settled_at_iso": None}),  # ngoài bot, đã trả từ trước
            _order(sub, order_id="5800000000000003")]  # chưa trả
    tiktok_sync.run(bot.repo, FakeOrders(rows), NOW)
    _financially_ready(bot, users=(ADMIN,))
    assert tiktok_payout.poll(bot.repo, ADMIN, LATER) == 1
    assert tiktok_payout.poll(bot.repo, ADMIN, LATER) == 0, "không lập trùng"
    [batch] = _batches(bot)
    assert (batch["reported_commission_vnd"], batch["tax_withheld_vnd"], batch["fee_vnd"], batch["shopee_payout_vnd"]) == (
        30_000, 3_000, 416, 26_584)
    bot.refresh_wallet(LATER)
    assert _entry(bot)["status"] == "holding", "chưa xác nhận tiền về thì chưa vào ví"
    with bot.repo.connect() as conn:
        [notice] = conn.execute("SELECT * FROM admin_notifications WHERE event_type = 'TIKTOK_PAYOUT'").fetchall()
    confirm = json.loads(notice["reply_markup_json"])["inline_keyboard"][0][0]["callback_data"]
    assert confirm == f"c:sm:bok:{batch['id']}:26584" and "Shopee" not in notice["message_html"].replace("như đơn Shopee", "")

    assert "Chờ anh xác nhận: 1 kỳ" in _admin(bot, "c:tk:pay").text and "c:tk:pay" in _buttons(_admin(bot, "c:tk:home"))
    detail = _admin(bot, f"c:sm:b:{batch['id']}")
    assert confirm in _buttons(detail) and "Thuế TikTok giữ" in detail.text and "TikTok 26/10" in detail.text
    assert "Gõ số tiền" in _admin(bot, f"c:sm:box:{batch['id']}").text
    assert "số dự kiến đã đổi" in _admin(bot, f"c:sm:bok:{batch['id']}:27000").text.lower(), "sai số không ghi được"

    _admin(bot, confirm)
    assert SettlementEngine(bot.repo).batch(batch["id"])["status"] == MATCHED
    bot.refresh_wallet(LATER)
    with bot.repo.connect() as conn:
        states = [r[0] for r in conn.execute("SELECT status FROM cashback_entries WHERE conversion_id LIKE 'tt:%' ORDER BY conversion_id")]
    assert sorted(states) == ["available", "available", "pending"]


def test_go_so_thuc_nhan_khac_thi_tinh_lai_phi_va_van_phai_xac_nhan(tmp_path):
    bot = _bot(tmp_path)
    tiktok_sync.run(bot.repo, FakeOrders([_order(_tiktok_link(bot), **PAID)]), NOW)
    _financially_ready(bot, users=(ADMIN,))
    tiktok_payout.poll(bot.repo, ADMIN, LATER)
    batch_id = _batches(bot)[0]["id"]

    def typed(text):
        return bot.admin_panel.consume_text(ADMIN, text, LATER)

    assert typed("13000") is None, "chưa bấm nút thì số gõ không phải của màn này"
    _admin(bot, f"c:sm:box:{batch_id}")
    assert "Gõ một số" in typed("mười ba nghìn").text and "lớn hơn" in typed("13501").text and "bằng 0" in typed("0").text
    assert _batches(bot)[0]["shopee_payout_vnd"] == 13_292, "gõ sai không ghi gì"
    for text, amount in (("13.000đ", 13_000), ("13200", 13_200), ("13000", 13_000)):  # gõ lại số cũ vẫn được
        _admin(bot, f"c:sm:box:{batch_id}")
        reply = typed(text)
        [row] = _batches(bot)
        assert (row["fee_vnd"], row["shopee_payout_vnd"], row["bank_received_vnd"]) == (13_500 - amount, amount, None)
        assert f"c:sm:bok:{batch_id}:{amount}" in _buttons(reply)
    assert typed("12000") is None, "xong là thôi chờ"
    _admin(bot, f"c:sm:box:{batch_id}")
    _admin(bot, f"c:sm:b:{batch_id}")
    assert typed("12000") is None, "bấm Hủy là thôi chờ"
    _admin(bot, f"c:sm:bok:{batch_id}:13000")
    assert SettlementEngine(bot.repo).batch(batch_id)["status"] == MATCHED
    assert "không nhập số được" in _admin(bot, f"c:sm:box:{batch_id}").text
    bot.refresh_wallet(LATER)
    assert _entry(bot)["cashback_vnd"] == _links(bot)[0]["estimated_cashback"], "phí không trừ vào phần khách"


def test_chua_du_ngay_giu_thi_chua_vao_vi(tmp_path):
    bot = _bot(tmp_path)
    tiktok_sync.run(bot.repo, FakeOrders([_order(_tiktok_link(bot), **PAID)]), NOW)
    _financially_ready(bot, users=(ADMIN,))
    tiktok_payout.poll(bot.repo, ADMIN, LATER)
    _admin(bot, f"c:sm:bok:{_batches(bot)[0]['id']}:13292")
    bot.refresh_wallet(NOW + timedelta(days=5))
    assert _entry(bot)["status"] == "holding"
    bot.refresh_wallet(LATER)
    assert _entry(bot)["status"] == "available"
    tiktok_sync.run(bot.repo, FakeOrders([_order(_links(bot)[0]["sub_id"], status=3)]), LATER)
    bot.refresh_wallet(LATER)
    assert _entry(bot)["status"] == "cancelled", "TikTok huỷ sau khi vào ví thì trừ lại như Shopee"


def test_ngay_tra_chua_qua_thi_cho_va_don_ve_muon_vao_ky_moi(tmp_path):
    bot = _bot(tmp_path)
    sub = _tiktok_link(bot)
    tiktok_sync.run(bot.repo, FakeOrders([_order(sub, **PAID)]), NOW)
    assert tiktok_payout.poll(bot.repo, ADMIN, NOW.replace(day=26, hour=10)) == 0
    assert tiktok_payout.poll(bot.repo, ADMIN, LATER) == 1
    tiktok_sync.run(bot.repo, FakeOrders([_order(sub, order_id="5800000000000009", **PAID)]), LATER)
    assert tiktok_payout.poll(bot.repo, ADMIN, LATER) == 1
    assert [b["shopee_payment_ref"] for b in _batches(bot)] == ["tiktok-20261026", "tiktok-20261026-2"]


def test_khoa_db_ban_cu_duoc_thay_va_san_la_van_bi_khoa(tmp_path):
    bot = _bot(tmp_path)
    name = "financial_lock_platform_entry_update"
    with bot.repo.connect() as conn:
        conn.execute(f"DROP TRIGGER {name}")
        conn.execute(f"CREATE TRIGGER {name} BEFORE UPDATE OF status ON cashback_entries WHEN 0 "
                     "BEGIN SELECT RAISE(ABORT, 'platform != shopee'); END")
    bot.repo.migrate()
    tiktok_sync.run(bot.repo, FakeOrders([_order(_tiktok_link(bot), **PAID)]), NOW)
    bot.refresh_wallet(NOW)
    with bot.repo.connect() as conn:
        assert "'tiktok'" in conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (name,)).fetchone()[0]
        conn.execute("UPDATE shopee_conversions SET platform = 'shopeefood', settlement_status = 'SETTLED'")
    with pytest.raises(sqlite3.IntegrityError, match="financial_lock"), bot.repo.connect() as conn:
        conn.execute("UPDATE cashback_entries SET status = 'available'")


def test_mua_mon_khac_noi_dung_ly_do_va_the_bao_gia_ghi_uoc_tinh(tmp_path):
    bot = _bot(tmp_path)
    sub = _tiktok_link(bot)
    with bot.repo.connect() as conn:
        conn.execute("UPDATE link_requests SET item_id = 999, price_vnd = 1104000, estimated_cashback = 35379")
    tiktok_sync.run(bot.repo, FakeOrders([_order(sub)]), NOW)
    with bot.repo.connect() as conn:
        html = conn.execute("SELECT message_html FROM admin_notifications WHERE event_type = 'ORDER_ORDER_NEW'").fetchone()[0]
        card = conn.execute("SELECT message_html FROM admin_notifications WHERE event_type = 'LINK_READY'").fetchone()
    assert "bạn mua món khác món trong link" in html and "1.104.000" not in html
    if card is not None:
        assert "có thể thấp hơn" in card[0]


def test_man_rieng_cua_don_tiktok_khong_ghi_shopee(tmp_path):
    """Chủ bot 17/12: chứng từ kỳ TikTok ghi «Báo cáo thanh toán Shopee»."""
    from app.features.bots_finance import settlement as web

    bot = _bot(tmp_path)
    tiktok_sync.run(bot.repo, FakeOrders([_order(_tiktok_link(bot), **PAID)]), NOW)
    _financially_ready(bot, users=(ADMIN,))
    bot.repo.set_state("wallet_enabled", "1")
    bot.refresh_wallet(NOW)
    tiktok_payout.poll(bot.repo, ADMIN, LATER)
    batch_id, conversion = _batches(bot)[0]["id"], _conversion(bot)
    link = conversion["matched_link_id"]
    bot.refresh_wallet(LATER)

    def check():
        with bot.repo.connect() as conn:
            papers = [r[0] for r in conn.execute("SELECT id FROM settlement_evidence WHERE batch_id = ?", (batch_id,))]
            page = json.dumps(web.detail(conn, bot.repo, batch_id), ensure_ascii=False)
            notices = [r[0] for r in conn.execute("SELECT message_html FROM admin_notifications WHERE event_type = 'WALLET_ENTRY'")]
        screens = {d: _admin(bot, d) for d in (
            f"c:sm:b:{batch_id}", f"c:sm:items:{batch_id}", f"c:sm:ev:{batch_id}", f"c:sm:box:{batch_id}", "c:tk:pay", *(f"c:sm:e:{i}" for i in papers), f"c:cv:o:{conversion['conversion_id']}")}
        for data, reply in screens.items():
            assert "hiệu lực" not in reply.text, data
            assert "Shopee" not in reply.text + str(reply.inline_keyboard), (data, reply.text)
        [line] = [x for x in _admin(bot, "c:sm:bank").text.splitlines() if "TikTok 26/10" in x]
        assert "TikTok báo" in line and "Shopee" not in line
        found = _admin(bot, f"c:in:l:{link}").text
        assert "TikTok báo" in found and "Shopee báo" not in found
        member = _admin(bot, f"c:wl:u:{conversion['telegram_user_id']}").text
        assert "TikTok báo" in member and "Shopee báo" not in member
        assert "Shopee" not in page and notices and not any("Shopee" in n for n in notices)

    check()
    _admin(bot, f"c:sm:bok:{batch_id}:13292")
    bot.refresh_wallet(LATER)
    check()

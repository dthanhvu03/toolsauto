"""PLAN-271: 11 lỗi rà soát thuật toán cashback (26/12/2026). SQLite tạm, không gọi mạng."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from cashback import (
    all_users,
    customer_orders,
    deals,
    growth_funnel,
    growth_report,
    messages,
    order_lookup,
    order_notify,
    payouts,
    price_watch,
    shopee_payout,
    shopee_sync,
)
from cashback.admin.handlers import web_batch
from cashback.admin.handlers.wallet import WalletAdmin
from cashback.commission_validation import assess, is_cancelled
from cashback.price_watch import PricePoint
from cashback.settlement import EVIDENCE_PENDING, MATCHED, PARTIALLY_MATCHED, EvidenceError, SettlementEngine
from cashback.wallet import BankAccount
from tests import test_cashback_price_drop as drop_tests
from tests import test_cashback_referral as ref_tests
from tests import test_cashback_shopee_payout as payout_tests
from tests import test_web_batch as batch_tests
from tests.test_cashback_payout_lifecycle import ACCOUNT, T, _advance, _available, _ready, _rows, _sent, _status, _to
from tests.test_cashback_wallet import ADMIN, USER, _bot, _callback, _customer_events, _link, _order, _verify_bank

NEW_ACCOUNT = BankAccount("VCB", "9998887776", "NGUYEN VAN A")
DONE = {"status": "COMPLETED", "complete": "2026-10-21T10:00:00Z", "approved": True}
CANCEL = {"status": "CANCEL", "complete": "2026-10-21T10:00:00Z"}


# --- 1. «Đã chuyển» từ «cần kiểm tra» ------------------------------------------------------------------


def _type_paid(bot, ref: str = "FT26102488888"):
    version = int(bot.wallet.payout(1)["version"])
    _callback(bot, ADMIN, f"c:wl:paid:1:{version}:ok")
    return bot.handle_text(ADMIN, "admin", ref, update_id=77, now=T)


def _requested(tmp_path):
    bot = _ready(tmp_path)
    _available(bot, 20_000, "a")
    bot.refresh_wallet(T)
    bot.wallet.save_bank(USER, ACCOUNT, T)
    bot.wallet.request_payout(USER, T)
    _verify_bank(bot)
    return bot


def _notes(bot):
    return _rows(bot, "SELECT from_status, to_status, actor, note, evidence_ref FROM payout_events ORDER BY id")


@pytest.mark.parametrize("money_left", [False, True])
def test_can_kiem_tra_ghi_da_chuyen_duoc_kem_ly_do_co_dinh(tmp_path, money_left):
    bot = _sent(tmp_path) if money_left else _requested(tmp_path)
    bot.wallet.save_bank(USER, NEW_ACCOUNT, T)  # khách đổi tài khoản khi yêu cầu đang mở → cần kiểm tra
    assert _status(bot) == "needs_review"
    reply = _type_paid(bot)
    assert _status(bot) == "paid_confirmed", reply.text
    assert "Đã chuyển tiền hoàn" in _customer_events(bot)[-1]
    step = next(row for row in _notes(bot) if row[0] == "needs_review")
    assert step[1] == ("sent_unconfirmed" if money_left else "under_review")
    assert step[2] == f"admin:{ADMIN}" and "FT26102488888" in step[3] and "Admin xác nhận" in step[3]
    with bot.repo.connect() as conn:
        assert payouts.invariants(conn) == []


def test_can_kiem_tra_van_bi_chan_khi_khoan_giu_da_mat(tmp_path):
    bot = _requested(tmp_path)
    sub = _rows(bot, "SELECT sub_id FROM link_requests WHERE link_status = 'created'")[0][0]
    _order(bot, sub, commission=20_000, cid="a", **CANCEL)
    bot.refresh_wallet(T)
    assert _status(bot) == "needs_review"
    _type_paid(bot)
    assert _status(bot) in ("needs_review", "under_review"), "đơn đã huỷ: không được ghi đã trả"


# --- 2. Khoản đã trừ lại / đã giữ cho yêu cầu rút rồi rời ví và quay lại --------------------------------


def _split(bot, prefix: str = "a"):
    return _rows(bot, "SELECT conversion_id, commission_vnd, cashback_vnd, status FROM cashback_entries "
                      "WHERE instr(conversion_id, ?) = 1 ORDER BY conversion_id", (prefix,))


def _reverse_batch(bot, cid: str = "a") -> None:
    with bot.repo.connect() as conn:
        conn.execute("UPDATE shopee_conversions SET settlement_status = 'NOT_VERIFIED' WHERE conversion_id = ?", (cid,))


def _cut(tmp_path):
    """Đơn 100.000đ hoa hồng đã vào ví (khách 70.000đ), Shopee giảm còn 60.000đ: ví còn 42.000đ."""
    bot = _ready(tmp_path)
    bot.admin_notifier = MagicMock()
    sub = _link(bot)
    _order(bot, sub, commission=100_000, cid="a", **DONE)
    bot.refresh_wallet(T)
    assert bot.wallet.balance(USER).withdrawable_vnd == 70_000
    _order(bot, sub, commission=60_000, cid="a", **DONE)
    bot.refresh_wallet(T)
    assert bot.wallet.balance(USER).withdrawable_vnd == 42_000
    return bot, sub


@pytest.mark.parametrize("how", ["batch", "cancel", "batch_then_cancel"])
def test_don_da_tru_lai_roi_vi_roi_quay_lai_van_du_tien(tmp_path, how):
    bot, sub = _cut(tmp_path)
    if how.startswith("batch"):
        _reverse_batch(bot)
        bot.refresh_wallet(T + timedelta(hours=1))
        bot.refresh_wallet(T + timedelta(hours=1))
        assert bot.wallet.refresh_failures == []
        assert bot.wallet.balance(USER).withdrawable_vnd == 0 and bot.wallet.balance(USER).held_vnd == 42_000
    if how.endswith("cancel"):
        _order(bot, sub, commission=0, cid="a", **CANCEL)
        bot.refresh_wallet(T + timedelta(hours=1))
        bot.refresh_wallet(T + timedelta(hours=1))
        balance = bot.wallet.balance(USER)
        assert (balance.pending_vnd, balance.withdrawable_vnd) == (0, 0), "dòng trừ lại không được treo riêng"
    _order(bot, sub, commission=60_000, cid="a", **DONE)
    bot.refresh_wallet(T + timedelta(hours=2))
    assert bot.wallet.refresh_failures == []
    assert bot.wallet.balance(USER).withdrawable_vnd == 42_000
    assert _split(bot) == [("a", 100_000, 70_000, "available"), ("a:clawback:1", -40_000, -28_000, "available")]
    bot.refresh_wallet(T + timedelta(hours=3))
    assert bot.wallet.balance(USER).withdrawable_vnd == 42_000


def test_quay_lai_voi_hoa_hong_thap_hon_nua_thi_tru_them_ngay(tmp_path):
    bot, sub = _cut(tmp_path)
    _order(bot, sub, commission=60_000, cid="a", **CANCEL)
    bot.refresh_wallet(T)
    _order(bot, sub, commission=50_000, cid="a", **DONE)
    bot.refresh_wallet(T)
    assert bot.wallet.balance(USER).withdrawable_vnd == 35_000


def test_ky_dao_dung_luc_shopee_giam_hoa_hong_khong_bi_ket(tmp_path):
    """Kỳ bị đảo và hoa hồng giảm trong cùng một lượt: trước đây trigger trần hoa hồng chặn, đơn kẹt mãi."""
    bot = _ready(tmp_path)
    sub = _link(bot)
    _order(bot, sub, commission=100_000, cid="a", **DONE)
    bot.refresh_wallet(T)
    _order(bot, sub, commission=60_000, cid="a", **DONE)
    _reverse_batch(bot)
    bot.refresh_wallet(T)
    assert bot.wallet.refresh_failures == [] and _split(bot)[0][3] == "holding"
    bot.refresh_wallet(T)
    assert _split(bot) == [("a", 60_000, 42_000, "holding")], "chưa trừ lại, chưa rút: tính lại theo hoa hồng mới"
    _order(bot, sub, commission=60_000, cid="a", **DONE)
    bot.refresh_wallet(T)
    assert bot.wallet.balance(USER).withdrawable_vnd == 42_000


def test_khoan_da_rut_quay_lai_giu_so_goc_va_tru_phan_giam(tmp_path):
    bot = _ready(tmp_path)
    bot.admin_notifier = MagicMock()
    sub = _link(bot)
    _order(bot, sub, commission=100_000, cid="a", **DONE)
    bot.refresh_wallet(T)
    bot.wallet.save_bank(USER, ACCOUNT, T)
    bot.wallet.request_payout(USER, T)
    _verify_bank(bot)
    _to(bot, 1, "under_review", "approved_for_payment", "processing", "sent_unconfirmed")
    assert _advance(bot, 1, "paid_confirmed", evidence="FT26102466666") == "ok"
    _order(bot, sub, commission=60_000, cid="a", **CANCEL)
    bot.refresh_wallet(T)
    bot.refresh_wallet(T)
    _order(bot, sub, commission=60_000, cid="a", **DONE)
    bot.refresh_wallet(T)
    assert _split(bot) == [("a", 100_000, 70_000, "available"), ("a:clawback:1", -40_000, -28_000, "available")]
    with bot.repo.connect() as conn:
        assert payouts.structural_problems(conn) == [], "không được giữ quá số tiền của khoản"
    _order(bot, sub, commission=100_000, cid="b", **DONE)
    bot.refresh_wallet(T)
    assert bot.wallet.balance(USER).withdrawable_vnd == 42_000, "70.000 món mới trừ 28.000 còn nợ của món cũ"


def test_thuong_moi_ban_da_tru_lai_quay_lai_van_du(tmp_path):
    bot = ref_tests._bot(tmp_path)
    ref_tests._financially_ready(bot, users=(ref_tests.REFERRER, ref_tests.FRIEND))
    bot.wallet.set_enabled(True)
    bot.wallet.set_hold_days(0)
    bot.admin_notifier = MagicMock()
    bot.handle_text(ref_tests.FRIEND, "ban", f"ref {ref_tests._code(bot)}", update_id=1, now=ref_tests.NOW)
    sub = ref_tests._sub(bot, ref_tests.FRIEND, 2)
    _order(bot, sub, commission=10_000, **DONE)
    bot.refresh_wallet(T)
    _order(bot, sub, commission=6_000, **DONE)
    bot.refresh_wallet(T)
    bot.refresh_wallet(T)
    wallet = lambda: bot.wallet.balance(ref_tests.REFERRER).withdrawable_vnd  # noqa: E731
    assert wallet() == 600
    for leave in ("batch", "cancel"):
        if leave == "batch":
            _reverse_batch(bot, "o1")
        else:
            _order(bot, sub, commission=0, **CANCEL)
        bot.refresh_wallet(T)
        bot.refresh_wallet(T)
        assert wallet() == 0 and bot.wallet.refresh_failures == []
        _order(bot, sub, commission=6_000, **DONE)
        bot.refresh_wallet(T)
        bot.refresh_wallet(T)
        assert wallet() == 600, leave
        assert bot.wallet.balance(ref_tests.FRIEND).withdrawable_vnd == 4_200


# --- 3. Lập kỳ dừng giữa chừng --------------------------------------------------------------------------


def _payout_bot(tmp_path):
    bot = _bot(tmp_path)
    sub = _link(bot)
    _order(bot, sub, status="COMPLETED", commission=10_000, cid="o1")
    _order(bot, sub, status="COMPLETED", commission=3_000, cid="o3")
    _order(bot, None, status="COMPLETED", commission=5_000, cid="nb")
    _order(bot, None, status="COMPLETED", commission=2_000, cid="nb2")
    return bot


def test_lap_ky_loi_giua_chung_luot_sau_lam_not(tmp_path, monkeypatch):
    bot = _payout_bot(tmp_path)
    real = SettlementEngine.import_document
    monkeypatch.setattr(SettlementEngine, "import_document", MagicMock(side_effect=sqlite3.OperationalError("locked")))
    with pytest.raises(sqlite3.OperationalError):
        payout_tests._poll(bot, payout_tests.FakeShopee())
    assert payout_tests._events(bot) == []
    monkeypatch.setattr(SettlementEngine, "import_document", real)
    payout_tests._poll(bot, payout_tests.FakeShopee())
    batches = payout_tests._rows(bot, "SELECT * FROM settlement_batches")
    assert len(batches) == 1 and batches[0]["statement_evidence_id"] is not None
    assert batches[0]["reported_commission_vnd"] == 20_000 and batches[0]["status"] == EVIDENCE_PENDING
    assert payout_tests._rows(bot, "SELECT COUNT(*) FROM settlement_items")[0][0] == 4
    [event] = payout_tests._events(bot)
    assert "Hoa hồng sau phí: 19.800đ" in event["message_html"]


def test_mot_ky_hong_khong_chan_ky_sau(tmp_path, monkeypatch):
    bot = _payout_bot(tmp_path)
    other = {**payout_tests._bill(payout_tests.DAY_B, 2_000, 1_980), "payout_id": "17315920094261030",
             "payout_created_time": payout_tests.CREATED + 60}
    client = payout_tests.FakeShopee([payout_tests._bill(payout_tests.DAY_A, 18_000, 17_820), other])
    real = SettlementEngine.import_document

    def first_fails(self, batch_id, raw, actor, **kwargs):
        if batch_id == 1:
            raise EvidenceError("duplicate_evidence")
        return real(self, batch_id, raw, actor, **kwargs)

    monkeypatch.setattr(SettlementEngine, "import_document", first_fails)
    with pytest.raises(EvidenceError):  # vẫn ném ra để lượt đồng bộ ghi log cảnh báo
        payout_tests._poll(bot, client)
    assert [e["event_key"] for e in payout_tests._events(bot)] == ["payout_new:17315920094261030"], "không báo kỳ 0đ"


# --- 4. «Đối soát lại» ----------------------------------------------------------------------------------


def _recheck_bot(tmp_path):
    """Kỳ có một đơn lệch tiền (bot ghi 9.000đ, Shopee trả 10.000đ)."""
    bot = _bot(tmp_path)
    sub = _link(bot)
    _order(bot, sub, status="COMPLETED", commission=9_000, cid="o1")
    _order(bot, sub, status="COMPLETED", commission=3_000, cid="o3")
    _order(bot, None, status="COMPLETED", commission=5_000, cid="nb")
    _order(bot, None, status="COMPLETED", commission=2_000, cid="nb2")
    payout_tests._poll(bot, payout_tests.FakeShopee())
    engine = SettlementEngine(bot.repo)
    result = shopee_payout.confirm_bank(bot.repo, 1, shopee_payout.expected_payout(engine.batch(1)), ADMIN)
    assert result.status == PARTIALLY_MATCHED
    return bot, sub, engine


def test_doi_soat_lai_khop_khi_don_da_dung_so(tmp_path):
    bot, sub, engine = _recheck_bot(tmp_path)
    assert engine.reconcile(1, "admin:7").status == PARTIALLY_MATCHED, "chưa có gì đổi thì vẫn lệch"
    _order(bot, sub, status="COMPLETED", commission=10_000, cid="o1")
    assert engine.reconcile(1, "admin:7").status == MATCHED
    settled = dict(_rows(bot, "SELECT conversion_id, settlement_status FROM shopee_conversions"))
    assert settled["o1"] == settled["o3"] == "SETTLED"


def test_doi_soat_lai_gan_don_ve_sau(tmp_path):
    bot = _bot(tmp_path)
    sub = _link(bot)
    for cid, commission, link in (("o3", 3_000, sub), ("nb", 5_000, None), ("nb2", 2_000, None)):
        _order(bot, link, status="COMPLETED", commission=commission, cid=cid)
    payout_tests._poll(bot, payout_tests.FakeShopee())
    engine = SettlementEngine(bot.repo)
    shopee_payout.confirm_bank(bot.repo, 1, shopee_payout.expected_payout(engine.batch(1)), ADMIN)
    _order(bot, sub, status="COMPLETED", commission=10_000, cid="o1")
    assert engine.reconcile(1, "admin:7").status == MATCHED
    assert _rows(bot, "SELECT conversion_id, is_bot, telegram_user_id, match_status FROM settlement_items "
                      "WHERE order_ref = 'SN-o1' ORDER BY id DESC LIMIT 1") == [("o1", 1, USER, "MATCHED")]


def test_doi_soat_lai_khong_keo_ky_da_khop_ra(tmp_path):
    """Shopee giảm hoa hồng sau khi kỳ đã khớp: đi đường điều chỉnh, không làm cả kỳ mất khớp."""
    bot, sub, engine = _recheck_bot(tmp_path)
    _order(bot, sub, status="COMPLETED", commission=10_000, cid="o1")
    engine.reconcile(1, "admin:7")
    _order(bot, sub, status="COMPLETED", commission=8_000, cid="o1")
    assert engine.reconcile(1, "admin:7").status == MATCHED


# --- 5. Link chưa lưu không được phát ở lần bấm sau -----------------------------------------------------


def _choice(bot):
    reply = bot.handle_text(USER, "buyer", "https://shopee.vn/product/9/8", update_id=1,
                            now=datetime(2026, 10, 21, 8, tzinfo=timezone.utc))
    return next(data for row in reply.inline_keyboard for _label, data in row if ":fb:" in data)


def test_link_luu_loi_thi_lan_bam_sau_tao_lai(tmp_path):
    bot = _bot(tmp_path)
    button = _choice(bot)
    real, calls = bot.repo.insert_created, []

    def flaky(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise sqlite3.OperationalError("database is locked")
        return real(*args, **kwargs)

    bot.repo.insert_created = flaky
    assert _callback(bot, USER, button).text == messages.GENERIC_FAIL
    second = _callback(bot, USER, button)
    saved = _rows(bot, "SELECT sub_id, affiliate_url FROM link_requests WHERE link_status = 'created'")
    assert len(saved) == 1 and second.button_url == saved[0][1], "link phát ra phải nằm trong DB mới ghi được đơn"
    third = _callback(bot, USER, button)
    assert third.button_url == saved[0][1] and len(calls) == 2, "bấm lại trong ngày: gửi lại đúng link cũ"


def test_loi_doc_muc_chia_khong_phat_link_chua_luu(tmp_path):
    bot = _bot(tmp_path)
    button = _choice(bot)
    real = bot._resolve_for
    bot._resolve_for = MagicMock(side_effect=sqlite3.OperationalError("database is locked"))
    assert _callback(bot, USER, button).text == messages.GENERIC_FAIL
    bot._resolve_for = real
    second = _callback(bot, USER, button)
    assert _rows(bot, "SELECT affiliate_url FROM link_requests WHERE link_status = 'created'") == [(second.button_url,)]


# --- 6. Lô web lỗi giữa chừng ---------------------------------------------------------------------------


def _pay_batch(tmp_path):
    bot = batch_tests._requested(tmp_path)
    web_batch.create_request(bot.repo, "pay", [{"id": 1, "version": 1, "ref": "FT2612100001", "verify": True}], ADMIN,
                             batch_tests._now())
    return bot, batch_tests._buttons_of_last_event(bot)[0]


def _batch_row(bot):
    status, results = _rows(bot, "SELECT status, result_json FROM web_admin_requests WHERE id = 1")[0]
    return status, json.loads(results or "[]")


def test_lo_web_mot_mon_loi_van_chot_lo_va_bao_ro(tmp_path, monkeypatch):
    bot, ok = _pay_batch(tmp_path)
    monkeypatch.setattr(WalletAdmin, "_mark_paid", MagicMock(side_effect=sqlite3.OperationalError("locked")))
    reply = _callback(bot, ADMIN, ok)
    status, results = _batch_row(bot)
    assert status == "done" and [r["ok"] for r in results] == [False]
    assert "xong 0/1" in reply.text and "lỗi giữa chừng" in reply.text


@pytest.mark.parametrize("already_paid", [False, True])
def test_lo_web_treo_o_dang_chay_bam_lai_thi_chay_not(tmp_path, already_paid):
    """Bot tắt giữa lô: dòng nằm ở «running». Quá 5 phút bấm lại thì chạy tiếp, không ghi trả hai lần."""
    bot, ok = _pay_batch(tmp_path)
    if already_paid:
        _verify_bank(bot)
        assert "Đã ghi" in WalletAdmin(bot.repo)._mark_paid(ADMIN, 1, "FT2612100001", batch_tests._now()).text
    now = batch_tests._now()
    with bot.repo.connect() as conn:
        conn.execute("UPDATE web_admin_requests SET status = 'running', decided_at = ?", (web_batch.stamp(now),))
    fresh = _callback(bot, ADMIN, ok)
    assert "Đang chạy" in fresh.text and _batch_row(bot)[0] == "running", "lượt khác có thể đang chạy thật"
    assert [d for row in fresh.inline_keyboard for _l, d in row] == [ok]
    with bot.repo.connect() as conn:
        conn.execute("UPDATE web_admin_requests SET decided_at = ?", (web_batch.stamp(now - timedelta(minutes=6)),))
    done = _callback(bot, ADMIN, ok)
    assert "xong 1/1" in done.text and _batch_row(bot)[0] == "done"
    assert bot.wallet.balance(USER).paid_vnd == 14_000
    assert sum("Đã chuyển tiền hoàn" in text for text in _customer_events(bot)) == 1


# --- 7. Trạng thái «CANCEL» -----------------------------------------------------------------------------


@pytest.mark.parametrize("status, expected", [("CANCEL", True), ("CANCELLED", True), ("canceled", True),
                                              ("COMPLETED", False), ("", False), (None, False)])
def test_nhan_dien_don_huy(status, expected):
    assert is_cancelled(status) is expected


def test_don_cancel_bao_khach_va_hien_da_huy(tmp_path):
    bot = _bot(tmp_path, customer_notifications_enabled=True)
    sub = _link(bot)
    order_notify.sync_activation(bot.repo, order_notify.NotifyConfig(True), datetime(2026, 10, 1, tzinfo=timezone.utc))
    for status in ("PENDING", "CANCEL"):
        net = 0 if status == "CANCEL" else 10_000
        bot.repo.record_conversion_snapshot(
            conversion_id="g", sub_id=sub, order_sn="SN-g", order_status=status, conversion_status="",
            purchase_time="2026-10-21T09:00:00Z", gross_commission_vnd=10_000, net_commission_vnd=net, raw_json="{}",
            details={}, assessment=assess({}, {"order_status": status, "items": []}, net))
    with bot.repo.connect() as conn:
        detail = customer_orders.detail(conn, USER, "g")
    assert messages.order_status_label(detail["order_status"]) == "Đơn đã huỷ"
    assert messages._order_steps(detail)[-1] == "❌ Đơn đã huỷ"
    assert messages.commission_label(None, "CANCEL") == "Không đủ điều kiện hoa hồng"
    assert messages._ineligible(detail)
    [new, update] = _rows(bot, "SELECT message_html FROM admin_notifications WHERE source_ref = 'conversion:g' ORDER BY id")
    assert "Có đơn mới" in new[0] and update[0].startswith("⚠️ <b>Đơn đã huỷ</b>")


def test_thong_ke_khong_dem_don_cancel(tmp_path):
    bot = _bot(tmp_path)
    _order(bot, _link(bot), status="CANCEL")
    path, since, until = Path(bot.repo.path), datetime(2026, 1, 1, tzinfo=timezone.utc), datetime(2027, 6, 1, tzinfo=timezone.utc)
    assert [p.orders for p in all_users._cashback_people(path) if p.user_id == USER] == [0]
    assert growth_report._cashbot(path, since, until, since)["order_w"] == 0
    with bot.repo.connect() as conn:
        conn.execute("UPDATE telegram_users SET created_at = '2026-10-01T00:00:00Z'")
        people = growth_funnel._customers(conn, "cashbot", since, until)
        growth_funnel._cashbot(conn, people, since, until)
    assert "link" in people[USER].events and "order" not in people[USER].events
    assert order_lookup._order("x", ("CANCEL", None, None, "", None, None, None, None, None)).status.key == "cancelled"


# --- 8. Vòng gửi deal không giữ khoá ghi khi gọi mạng ---------------------------------------------------


def test_gui_deal_khong_giu_khoa_ghi_khi_rut_gon_link(tmp_path, monkeypatch):
    bot = _bot(tmp_path)
    repo, now = bot.repo, datetime(2026, 12, 26, 3, tzinfo=timezone.utc)
    at = deals._stamp(now)
    pool = {}
    for index, (user, cat) in enumerate(((111, "nu"), (222, "nam"), (333, "dep")), 1):
        repo.upsert_user(user, f"u{user}")
        repo.set_state(f"deal_cats:{user}", cat)
        pool[str(index)] = {"item_id": index, "shop_id": 9, "name": "Áo", "price": 50_000, "usual": 100_000,
                            "lowest_30d": False, "cashback": 1_000, "rating": 5.0, "sold_30d": 500, "cat": cat,
                            "first": at, "seen": at}
    deals._save(repo, deals.POOL_KEY, pool)
    writes = []

    def shorten(_deal):  # chỗ này gọi mạng thật: tiến trình khác phải ghi được DB
        other = sqlite3.connect(repo.path, timeout=0)
        try:
            other.execute("INSERT INTO bot_state (key, value) VALUES (?, '1')", (f"probe{len(writes)}",))
            other.commit()
            writes.append("ok")
        except sqlite3.OperationalError as exc:
            writes.append(str(exc))
        finally:
            other.close()

    monkeypatch.setattr(deals, "_shorten", shorten)
    monkeypatch.setattr(deals, "_sale_soon", lambda *_a: False)
    assert deals.send_round(repo, now) == 3
    assert writes and set(writes) == {"ok"}


# --- 9. Phí MCN của checkout nhiều đơn -------------------------------------------------------------------


def test_ky_thanh_toan_tru_phi_mcn_nhu_luc_dong_bo():
    unit = 100_000
    row = {"affiliate_net_commission": str(2_700 * unit), "mcn_management_fee_commission": str(300 * unit), "orders": [
        {"order_sn": "SN1", "items": [{"item_commission": 1_000 * unit}]},
        {"order_sn": "SN2", "items": [{"item_commission": 2_000 * unit}]},
    ]}
    assert shopee_payout.order_amounts([row]) == {"SN1": 900, "SN2": 1_800}
    row.pop("mcn_management_fee_commission")
    assert shopee_payout.order_amounts([row]) == {"SN1": 1_000, "SN2": 2_000}, "không có phí thì giữ như cũ"


# --- 10. Báo giảm giá khi lượt theo dõi đã hết hạn -------------------------------------------------------


@pytest.mark.parametrize("days_left, expected", [(1, 0), (-1, 1)])
def test_theo_doi_het_han_thi_bao_giam_gia_lai(tmp_path, days_left, expected):
    bot = _bot(tmp_path)
    _link(bot)
    now = drop_tests.EVENING
    with bot.repo.connect() as conn:
        conn.execute("INSERT INTO price_watches (telegram_user_id, link_id, item_id, shop_id, start_price_vnd, "
                     "last_price_vnd, created_at, expires_at) VALUES (?, 1, 8, 9, 250000, 250000, ?, ?)",
                     (USER, price_watch._stamp(now - timedelta(days=2)), price_watch._stamp(now + timedelta(days=days_left))))
    client = drop_tests.FakePrices({8: PricePoint(200_000, True, True)})
    assert price_watch.run(bot.repo, client, now) == expected


# --- 11. Trần trang của báo cáo click --------------------------------------------------------------------


def test_click_co_tran_trang_rieng_cao_hon_don(monkeypatch):
    monkeypatch.setattr(shopee_sync, "PAGE_SIZE", 1)

    def fetch(page_no, **_kw):
        return {"data": {"list": [{"id": page_no}] if page_no <= 25 else []}}

    few, many = shopee_sync.PageStats(), shopee_sync.PageStats()
    assert len(list(shopee_sync._paged(fetch, 0, 1, ("list",), few))) == shopee_sync.MAX_PAGES
    assert few.problems == [f"{shopee_sync.TRUNCATED}:{shopee_sync.MAX_PAGES}"]
    got = list(shopee_sync._paged(fetch, 0, 1, ("list",), many, max_pages=shopee_sync.MAX_CLICK_PAGES))
    assert len(got) == 25 and many.problems == []

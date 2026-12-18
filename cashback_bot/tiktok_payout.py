"""Kỳ thanh toán TikTok Shop (PLAN-225): lập kỳ từ đơn RioHub báo đã trả, dùng chung bộ đối soát với Shopee.

Sau mỗi lượt kéo đơn (tiktok_sync): đơn RioHub ghi SETTLED mà chưa nằm trong kỳ nào được gom theo ngày TikTok trả
(giờ VN) thành một kỳ, mã `tiktok-YYYYMMDD`, nhập bằng đúng định dạng của shopee_payout. Chủ bot thấy tiền về thì bấm
«✅ Đã nhận đúng …» (shopee_payout.confirm_bank); kỳ khớp thì đơn thành SETTLED và wallet.refresh đưa tiền vào ví khách
như Shopee. Module này không mở ví, không chuyển tiền, không gọi mạng.

RioHub không trả mã lần chuyển tiền như Shopee, nên ngày trả là cách gom sát nhất có trong dữ liệu.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from cashback_bot.commission_validation import FRAUD, REJECTED
from cashback_bot.db import TrackingRepository, enqueue_event
from cashback_bot.money import format_vnd
from cashback_bot.riohub_client import parse_order
from cashback_bot.settlement import FORMAT, REVERSED, TIKTOK_REF_PREFIX, EvidenceError, SettlementEngine, is_tiktok_ref
from cashback_bot.shopee_payout import confirm_buttons

logger = logging.getLogger("cashback_bot")

ICT = ZoneInfo("Asia/Ho_Chi_Minh")
ACTOR = "tiktok_sync"
# RioHub chậm hơn TikTok tối đa khoảng 3 giờ: ngày trả kết thúc được 6 giờ mới lập kỳ, để đơn cuối ngày về đủ.
LAG = timedelta(hours=6)
# TikTok trừ phí dịch vụ trên số sau thuế, RioHub không ghi. Tỷ lệ suy từ hai kỳ chủ bot báo 17/12/2026:
# 4.416 → 68đ, 2.316 → 36đ. Lệch thì chủ bot bấm «Nhập số khác» (set_received).
FEE_BPS = 154


def service_fee(paid: int) -> int:
    return (paid * FEE_BPS + 5_000) // 10_000


def _day(stamp: str | None) -> str | None:
    try:
        moment = datetime.strptime(stamp or "", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return moment.astimezone(ICT).strftime("%Y%m%d")


def unbilled(conn) -> dict[str, list[tuple[str, int, int]]]:
    """{ngày trả: [(mã đơn bot, hoa hồng trước thuế, thực nhận)]} của đơn đã trả chưa nằm trong kỳ nào."""
    days: dict[str, list[tuple[str, int, int]]] = {}
    for row in conn.execute(
        """
        SELECT conversion_id, matched_link_id, net_commission_vnd, complete_time, raw_json FROM shopee_conversions c
        WHERE platform = 'tiktok' AND order_status = 'COMPLETED' AND checkout_status = 'SETTLED'
          AND validation_status NOT IN (?, ?) AND net_commission_vnd > 0
          AND NOT EXISTS (SELECT 1 FROM settlement_items i JOIN settlement_batches b ON b.id = i.batch_id
                          WHERE i.conversion_id = c.conversion_id AND b.status != ?)
        ORDER BY complete_time, conversion_id
        """, (REJECTED, FRAUD, REVERSED),
    ):
        order = parse_order(json.loads(row["raw_json"] or "{}").get("riohub") or {})
        if order is None or order.actual_commission_vnd is None:
            continue
        if row["matched_link_id"] is None and order.settled_at_iso is None:
            continue  # đơn ngoài bot trả từ trước, RioHub không ghi ngày trả
        day = _day(row["complete_time"])
        if day is not None:
            days.setdefault(day, []).append(
                (row["conversion_id"], int(row["net_commission_vnd"]), order.actual_commission_vnd))
    return days


def _statement(ref: str, day: str, orders: list[tuple[str, int, int]]) -> dict:
    gross, paid = sum(o[1] for o in orders), sum(o[2] for o in orders)
    fee = service_fee(paid)
    return {
        "format": FORMAT, "kind": "shopee_payment_report", "period": f"{day[:4]}-{day[4:6]}",
        "document_ref": ref, "shopee_payment_ref": ref,
        "source_note": f"TikTok: {len(orders)} món RioHub báo đã trả ngày {day[6:]}/{day[4:6]} (PLAN-225). "
                       "Phí dịch vụ do bot tính.",
        "totals": {"reported_commission_vnd": gross, "adjustments_vnd": 0, "fee_vnd": fee, "fee_vat_vnd": 0,
                   "fee_includes_vat": True, "tax_withheld_vnd": gross - paid, "payout_vnd": paid - fee},
        "items": [{"order_ref": cid, "approved_vnd": amount, "settled_vnd": amount} for cid, amount, _paid in orders],
    }


def set_received(repo: TrackingRepository, batch_id: int, amount: int, admin_id: int) -> None:
    """Chủ bot gõ số thực nhận: phí = sau thuế − số gõ, thay báo cáo của kỳ. Chưa xác nhận tiền về, chưa mở ví."""
    engine = SettlementEngine(repo)
    batch = engine.batch(batch_id)
    if batch is None or batch["status"] == REVERSED or not is_tiktok_ref(batch["shopee_payment_ref"]):
        raise EvidenceError("no_batch")
    if batch["bank_evidence_id"] is not None:
        raise EvidenceError("bank_already_confirmed")
    if batch["statement_evidence_id"] is None or batch["tax_withheld_vnd"] is None:
        raise EvidenceError("no_batch")
    after_tax = int(batch["reported_commission_vnd"]) + int(batch["adjustments_vnd"] or 0) - int(batch["tax_withheld_vnd"])
    if not 0 < amount <= after_tax:
        raise EvidenceError("bad_amount")
    if amount == batch["shopee_payout_vnd"]:
        return
    old = int(batch["statement_evidence_id"])
    with repo.connect() as conn:
        stored = conn.execute("SELECT stored_name FROM settlement_evidence WHERE id = ?", (old,)).fetchone()[0]
    statement = json.loads((engine.evidence_dir / stored).read_text(encoding="utf-8"))
    statement["totals"].update(fee_vnd=after_tax - amount, payout_vnd=amount)
    # Mỗi lần gõ thay một bản khác nên mã theo id bản cũ không bao giờ trùng.
    statement["document_ref"] = f"{batch['shopee_payment_ref']}-r{old}"
    statement["source_note"] = f"Chủ bot gõ số thực nhận {amount} (admin:{admin_id}), thay chứng từ #{old}."
    engine.import_document(batch_id, json.dumps(statement, ensure_ascii=False).encode(), f"admin:{admin_id}", replaces=old)


def _open_batch(repo: TrackingRepository, engine: SettlementEngine, day: str) -> tuple[int, str]:
    """Kỳ trống cho ngày này. Ngày đã có kỳ (đơn về muộn, kỳ bị đảo) thì thêm số thứ tự."""
    with repo.connect() as conn:
        used = {row["shopee_payment_ref"]: row for row in conn.execute(
            "SELECT * FROM settlement_batches WHERE shopee_payment_ref LIKE ?", (f"{TIKTOK_REF_PREFIX}{day}%",))}
    number = 1
    while True:
        ref = f"{TIKTOK_REF_PREFIX}{day}" + (f"-{number}" if number > 1 else "")
        row = used.get(ref)
        if row is None:
            return engine.create_batch(f"{day[:4]}-{day[4:6]}", ACTOR, ref), ref
        if row["statement_evidence_id"] is None and row["status"] != REVERSED:
            return int(row["id"]), ref  # lượt trước dừng giữa chừng
        number += 1


def _notify(repo: TrackingRepository, chat_id: int | None, batch, day: str, count: int) -> None:
    if chat_id is None:
        return
    buttons = confirm_buttons(batch)
    keyboard = [[{"text": text, "callback_data": data} for text, data in buttons]] if buttons else []
    keyboard.append([{"text": "🧾 Xem kỳ", "callback_data": f"c:sm:b:{batch['id']}"}])
    html = "\n".join([
        "💸 <b>RioHub báo TikTok đã trả hoa hồng</b>", "",
        f"Ngày trả: {day[6:]}/{day[4:6]} · {count} món",
        f"Hoa hồng trước thuế: {format_vnd(int(batch['reported_commission_vnd']))}",
        f"Thuế TikTok đã trừ: {format_vnd(int(batch['tax_withheld_vnd']))}",
        f"Phí dịch vụ (bot tính 1,54%): {format_vnd(int(batch['fee_vnd']))}",
        f"Thực nhận: <b>{format_vnd(int(batch['shopee_payout_vnd']))}</b>", "",
        "Anh kiểm tra tiền đã về, đúng số thì bấm nút dưới, lệch thì bấm «Nhập số khác». Bot không tự chuyển tiền.",
        "ⓘ Xác nhận xong, tiền hoàn của khách vào ví khi đủ ngày giữ, như đơn Shopee.",
    ])
    with repo.connect() as conn:
        enqueue_event(
            conn, event_key=f"tiktok_payout:{batch['shopee_payment_ref']}", event_type="TIKTOK_PAYOUT",
            chat_id=int(chat_id), message_html=html,
            reply_markup_json=json.dumps({"inline_keyboard": keyboard}, ensure_ascii=False),
            source_ref=f"settlement_batch:{batch['id']}",
        )


def poll(repo: TrackingRepository, chat_id: int | None, now: datetime | None = None) -> int:
    """Lập kỳ cho các ngày trả đã qua, báo admin mỗi kỳ một lần. Trả số kỳ mới."""
    today = ((now or datetime.now(timezone.utc)) - LAG).astimezone(ICT).strftime("%Y%m%d")
    with repo.connect() as conn:
        days = {day: orders for day, orders in unbilled(conn).items() if day < today}
    engine = SettlementEngine(repo)
    for day, orders in sorted(days.items()):
        batch_id, ref = _open_batch(repo, engine, day)
        engine.import_document(batch_id, json.dumps(_statement(ref, day, orders), ensure_ascii=False).encode(), ACTOR)
        _notify(repo, chat_id, engine.batch(batch_id), day, len(orders))
        logger.info("[Cashback] lập kỳ TikTok ref=%s orders=%s", ref, len(orders))
    return len(days)

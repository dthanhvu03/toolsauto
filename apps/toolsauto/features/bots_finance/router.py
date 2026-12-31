"""API dashboard tiền hai bot (PLAN-211). Nằm sau cookie đăng nhập của dashboard (middleware app/main.py, SameSite=lax).

Đợt 1 chỉ đọc. Đợt 2 thêm thao tác, mỗi thao tác gọi đúng hàm admin Telegram đang dùng và ghi cùng nhật ký.

Lỗi đọc một bot (DB khoá, thiếu file) không làm hỏng bot kia: trả `errors` để giao diện báo.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from toolsauto.features.bots_finance import commissions, data, engage, payout_batch, settlement, store_admin
from cashback.admin.handlers import web_batch
from store import web_batch as store_batch
from cashback.db import TrackingRepository
from cashback import insights, support, platforms

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/bots/api", tags=["bots-finance"])
SORTS = {"wallet", "cashback", "commission", "margin", "orders", "recent", "paid"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _fail(errors: list[str], who: str, exc: Exception) -> None:
    logger.warning("[Bots] đọc %s lỗi: %s", who, exc)
    errors.append(f"{who}: {type(exc).__name__}")


@router.get("/summary")
def summary(period: str = "30d", platform: str = ""):
    period = period if period in insights.PERIODS else "30d"
    now, errors = _now(), []
    cash = store = None
    try:
        with data.cashbot() as conn:
            cash = data.cashbot_summary(conn, period, now, platforms.get(platform))
    except (sqlite3.Error, OSError) as exc:
        _fail(errors, "Cashbot", exc)
    try:
        store = data.store_summary(data.store(), period, now)
    except (sqlite3.Error, OSError) as exc:
        _fail(errors, "AI Store", exc)
    return {"period": period, "periods": insights.PERIODS, "cashbot": cash, "store": store, "errors": errors}


@router.get("/transactions")
def transactions(days: int = Query(30, ge=1, le=3650), bot: str = "", direction: str = "",
                 page: int = Query(1, ge=1), per_page: int = Query(50, ge=1, le=200)):
    now, errors = _now(), []
    since = now - timedelta(days=days)
    rows: list[dict] = []
    if bot in ("", "cashbot"):
        try:
            with data.cashbot() as conn:
                rows += data.transactions(conn, None, since)
        except (sqlite3.Error, OSError) as exc:
            _fail(errors, "Cashbot", exc)
    if bot in ("", "store"):
        try:
            rows += data.transactions(None, data.store(), since)
        except (sqlite3.Error, OSError) as exc:
            _fail(errors, "AI Store", exc)
    rows.sort(key=lambda r: r["at"] or "", reverse=True)
    if direction in ("in", "out"):
        rows = [r for r in rows if r["dir"] == direction]
    totals = {"in": sum(r["amount"] for r in rows if r["dir"] == "in"),
              "out": sum(r["amount"] for r in rows if r["dir"] == "out")}
    pages = max(1, -(-len(rows) // per_page))
    page = min(page, pages)
    return {"days": days, "total": len(rows), "totals": totals, "page": page, "pages": pages,
            "rows": rows[(page - 1) * per_page: page * per_page], "errors": errors}


@router.get("/wallets")
def wallets(q: str = "", sort: str = "wallet", only_money: bool = True,
            page: int = Query(1, ge=1), per_page: int = Query(50, ge=1, le=200)):
    now = _now()
    with data.cashbot() as conn:
        rows = data.wallets(conn, now)
    if only_money:
        rows = [r for r in rows if r["cashback"] or r["wallet"] or r["requested"] or r["paid"]]
    words = q.strip().lower().lstrip("@#")
    if words:
        rows = [r for r in rows if words in str(r["user_id"]) or words in (r["label"] or "").lower()]
    sort = sort if sort in SORTS else "wallet"
    key = (lambda r: r["last_active"] or "") if sort == "recent" else (lambda r: r[sort] or 0)
    rows.sort(key=key, reverse=True)
    totals = {k: sum(r[k] for r in rows) for k in ("wallet", "cashback", "commission", "margin", "requested", "paid")}
    pages = max(1, -(-len(rows) // per_page))
    page = min(page, pages)
    return {"total": len(rows), "totals": totals, "page": page, "pages": pages,
            "rows": rows[(page - 1) * per_page: page * per_page]}


@router.get("/wallets/{user_id}")
def wallet(user_id: int):
    with data.cashbot() as conn:
        found = data.wallet_detail(conn, user_id, _now())
    if found is None:
        raise HTTPException(404, "Không có khách này")
    return found


@router.get("/payouts")
def payouts():
    with data.cashbot() as conn:
        rows = data.payouts(conn)
    by_status: dict[str, dict] = {}
    for r in rows:
        group = by_status.setdefault(r["status"], {"status": r["status"], "label": r["status_label"], "count": 0,
                                                   "amount": 0, "open": r["open"]})
        group["count"] += 1
        group["amount"] += r["amount"]
    return {"rows": rows, "groups": list(by_status.values())}


@router.get("/policy")
def policy():
    with data.cashbot() as conn:
        return data.policy(conn, _now())


@router.get("/store")
def store():
    return data.store_detail(data.store())


class ReviewBody(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=commissions.MAX_ACK)


@router.get("/commissions")
def commission_list(name: str = Query("alert", alias="list"), q: str = "", platform: str = ""):
    key = name if name in commissions.ORDER else "alert"
    with data.cashbot() as conn:
        return {"list": key, "labels": commissions.LIST_LABELS, "counts": commissions.counts(conn, platforms.get(platform)),
                "by_platform": {p.code: commissions.counts(conn, p)["total"] for p in platforms.ALL},
                "rows": commissions.listing(conn, key, q, platform=platforms.get(platform))}


@router.get("/commissions/{conversion_id}")
def commission_detail(conversion_id: str):
    with data.cashbot() as conn:
        found = commissions.detail(conn, conversion_id)
    if found is None:
        raise HTTPException(404, "Không có đơn qua bot này")
    return found


@router.post("/commissions/review")
def commission_review(body: ReviewBody):
    admin_id = data.cashbot_admin_id()
    if admin_id is None:
        raise HTTPException(409, "Chưa cấu hình CASHBACK_ADMIN_USER_IDS")
    result = commissions.acknowledge(data.cashbot_db(), admin_id, body.ids, _now())
    logger.info("[Bots] web đánh dấu đã kiểm tra %d đơn (bỏ qua %d)", len(result["done"]), len(result["skipped"]))
    return result


# --- Rút tiền theo lô: web tạo lô, chủ bot bấm một nút Telegram (cashback_bot/admin/handlers/web_batch.py) -------


class BatchItem(BaseModel):
    id: int
    version: int
    ref: str = ""
    verify: bool = False
    reason: str = ""


class BatchBody(BaseModel):
    kind: str
    items: list[BatchItem] = Field(min_length=1, max_length=web_batch.MAX_ITEMS)


@router.get("/payouts/open")
def payouts_open():
    locked = payout_batch.locked_reasons(TrackingRepository(data.cashbot_db()))
    with data.cashbot() as conn:
        rows = payout_batch.open_payouts(conn, locked, _now())
    return {"locked": locked, "rows": rows, "total": sum(r["amount"] for r in rows)}


@router.get("/payouts/{payout_id}/transfer")
def payout_transfer(payout_id: int):
    locked = payout_batch.locked_reasons(TrackingRepository(data.cashbot_db()))
    with data.cashbot() as conn:
        found = payout_batch.transfer(conn, payout_id, locked)
    if found is None:
        raise HTTPException(404, "Yêu cầu không còn mở hoặc khoá tài chính chưa mở")
    return found


@router.get("/payouts/{payout_id}/qr.png")
def payout_qr(payout_id: int):
    locked = payout_batch.locked_reasons(TrackingRepository(data.cashbot_db()))
    with data.cashbot() as conn:
        image = payout_batch.qr_image(conn, payout_id, locked)
    if image is None:
        raise HTTPException(404, "Không tạo được mã QR")
    return Response(image, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/batches")
def batch_create(body: BatchBody):
    admin_id = data.cashbot_admin_id()
    if admin_id is None:
        raise HTTPException(409, "Chưa cấu hình CASHBACK_ADMIN_USER_IDS")
    try:
        created = web_batch.create_request(TrackingRepository(data.cashbot_db()), body.kind,
                                           [i.model_dump() for i in body.items], admin_id, _now())
    except web_batch.BatchError as exc:
        raise HTTPException(422, str(exc)) from exc
    logger.info("[Bots] web tạo lô #%s (%s, %d món)", created["id"], body.kind, created["items"])
    return created


@router.get("/batches")
def batch_list():
    with TrackingRepository(data.cashbot_db()).connect() as conn:
        return {"rows": web_batch.recent(conn, _now())}


@router.get("/batches/{request_id}")
def batch_status(request_id: int):
    with TrackingRepository(data.cashbot_db()).connect() as conn:
        found = web_batch.load(conn, request_id, _now())
    if found is None:
        raise HTTPException(404, "Không có lô này")
    return found


# --- Tỷ lệ hoàn / hạng: xem trước trên web, áp dụng sau một nút Telegram ------------------------------------------


class PolicyPreviewBody(BaseModel):
    share_bps: int | None = None
    tiers: dict[str, int] = Field(default_factory=dict)
    fee_bps: int | None = None
    tax_bps: int | None = None


class PolicyChange(BaseModel):
    type: str
    bps: int | None = None
    when: str = "now"
    tier: str = ""
    key: str = ""
    value: int | None = None
    account_kind: str = ""
    fee_bps: int | None = None
    tax_bps: int | None = None
    policy_kind: str = ""
    policy_id: int | None = None


class PolicyBatchBody(BaseModel):
    changes: list[PolicyChange] = Field(min_length=1, max_length=12)


@router.post("/policy/preview")
def policy_preview(body: PolicyPreviewBody):
    with data.cashbot() as conn:
        return data.policy_preview(conn, _now(), body.share_bps, body.tiers, body.fee_bps, body.tax_bps)


@router.post("/policy/batch")
def policy_batch(body: PolicyBatchBody):
    admin_id = data.cashbot_admin_id()
    if admin_id is None:
        raise HTTPException(409, "Chưa cấu hình CASHBACK_ADMIN_USER_IDS")
    try:
        created = web_batch.create_request(
            TrackingRepository(data.cashbot_db()), "policy", [c.model_dump() for c in body.changes], admin_id, _now(),
            **data.policy_defaults())
    except web_batch.BatchError as exc:
        raise HTTPException(422, str(exc)) from exc
    logger.info("[Bots] web tạo lô chính sách #%s (%d thay đổi)", created["id"], created["items"])
    return created


# --- Kỳ thanh toán Shopee: đối soát lại / đã xem làm thẳng; tiền về + đóng điều chỉnh qua một nút Telegram --------


class SettlementChange(BaseModel):
    type: str
    batch_id: int | None = None
    amount: int | None = None
    adjustment_id: int | None = None


class SettlementBatchBody(BaseModel):
    changes: list[SettlementChange] = Field(min_length=1, max_length=web_batch.MAX_ITEMS)


def _admin() -> int:
    admin_id = data.cashbot_admin_id()
    if admin_id is None:
        raise HTTPException(409, "Chưa cấu hình CASHBACK_ADMIN_USER_IDS")
    return admin_id


@router.get("/settlement")
def settlement_overview():
    with data.cashbot() as conn:
        return settlement.overview(conn)


@router.get("/settlement/{batch_id}")
def settlement_detail(batch_id: int):
    repo = TrackingRepository(data.cashbot_db())
    with data.cashbot() as conn:
        found = settlement.detail(conn, repo, batch_id)
    if found is None:
        raise HTTPException(404, "Không có kỳ này")
    return found


@router.post("/settlement/{batch_id}/reconcile")
def settlement_reconcile(batch_id: int):
    admin_id = _admin()
    try:
        result = settlement.reconcile(TrackingRepository(data.cashbot_db()), batch_id, admin_id)
    except LookupError as exc:
        raise HTTPException(404, "Không có kỳ này") from exc
    logger.info("[Bots] web đối soát lại kỳ #%s → %s", batch_id, result["status"])
    return result


@router.post("/settlement/evidence/{evidence_id}/seen")
def settlement_seen(evidence_id: int):
    admin_id = _admin()
    if not settlement.mark_viewed(TrackingRepository(data.cashbot_db()), evidence_id, admin_id):
        raise HTTPException(404, "Không có chứng từ này hoặc đã đánh dấu")
    return {"ok": True}


@router.post("/settlement/batch")
def settlement_batch(body: SettlementBatchBody):
    admin_id = _admin()
    try:
        created = web_batch.create_request(TrackingRepository(data.cashbot_db()), "settlement",
                                           [c.model_dump() for c in body.changes], admin_id, _now())
    except web_batch.BatchError as exc:
        raise HTTPException(422, str(exc)) from exc
    logger.info("[Bots] web tạo lô kỳ thanh toán #%s (%d món)", created["id"], created["items"])
    return created


# --- AI Store: mức tăng giá, bật/tắt món làm thẳng; nạp tay, huỷ nạp, cộng/trừ ví qua một nút Telegram ------------


class MarkupBody(BaseModel):
    product_id: int | None = None
    code: str = ""


class ActiveBody(BaseModel):
    active: bool


class StoreChange(BaseModel):
    type: str
    id: int | None = None
    user_id: int | None = None
    delta: int | None = None
    note: str = ""


class StoreBatchBody(BaseModel):
    changes: list[StoreChange] = Field(min_length=1, max_length=store_batch.MAX_ITEMS)


def _store_admin() -> int:
    admin_id = data.store_admin_id()
    if admin_id is None:
        raise HTTPException(409, "Chưa cấu hình STORE_ADMIN_IDS")
    return admin_id


def _discount() -> int:
    try:
        return data.store_discount_bps()
    except Exception as exc:
        raise HTTPException(409, "Không đọc được cấu hình AI Store (FATCAT_DISCOUNT_BPS)") from exc


@router.get("/store/products")
def store_products():
    return store_admin.products(data.store(), _discount())


@router.post("/store/markup/preview")
def store_markup_preview(body: MarkupBody):
    try:
        return store_admin.preview(data.store(), _discount(), body.product_id, body.code)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, "Món này không phải hàng FatCat đang bán") from exc


@router.post("/store/markup")
def store_markup(body: MarkupBody):
    admin_id = _store_admin()
    try:
        changed = store_admin.apply_markup(data.store_writer(), _discount(), body.product_id, body.code, admin_id)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, "Món này không phải hàng FatCat đang bán") from exc
    return {"changed": changed}


@router.post("/store/products/{product_id}/active")
def store_product_active(product_id: int, body: ActiveBody):
    admin_id = _store_admin()
    try:
        return store_admin.set_active(data.store_writer(), product_id, body.active, admin_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, "Không có món này") from exc


@router.get("/store/money")
def store_money():
    repo = data.store_writer()
    return {"topups": store_admin.pending_topups(repo), "batches": store_batch.recent(repo, _now())}


@router.get("/store/wallets")
def store_wallets():
    return {"rows": data.store_wallets(data.store())}


@router.get("/store/wallets/{user_id}")
def store_wallet(user_id: int):
    found = data.store_wallet(data.store(), user_id)
    if found is None:
        raise HTTPException(404, "Không có khách này")
    return found


@router.get("/store/customer")
def store_customer(q: str = Query(min_length=1, max_length=64)):
    found = store_admin.find_customer(data.store(), q)
    if found is None:
        raise HTTPException(404, "Không thấy khách (gõ @username hoặc ID, khách phải từng /start bot)")
    return found


@router.post("/store/batch")
def store_batch_create(body: StoreBatchBody):
    _store_admin()
    try:
        created = store_batch.create_request(data.store_writer(), [c.model_dump() for c in body.changes], _now())
    except store_batch.BatchError as exc:
        raise HTTPException(422, str(exc)) from exc
    logger.info("[Bots] web tạo lô AI Store #%s (%d việc)", created["id"], created["items"])
    return created


@router.get("/store/batch/{request_id}")
def store_batch_status(request_id: int):
    found = store_batch.load(data.store_writer(), request_id, _now())
    if found is None:
        raise HTTPException(404, "Không có lô này")
    return found


# --- Hỗ trợ, tin giới thiệu, deal hời, nhắc mùa sale: không đụng tiền, làm thẳng (cùng hàm, cùng 📊 Lịch sử) ---------


class TicketStatusBody(BaseModel):
    status: str
    note: str = Field("", max_length=1_000)


class TicketReplyBody(BaseModel):
    text: str = Field(min_length=1, max_length=1_000)


class SwitchBody(BaseModel):
    on: bool


class SlotBody(BaseModel):
    action: str


def _cashbot_admin() -> int:
    admin_id = data.cashbot_admin_id()
    if admin_id is None:
        raise HTTPException(409, "Chưa cấu hình CASHBACK_ADMIN_USER_IDS")
    return admin_id


def _repo() -> TrackingRepository:
    return TrackingRepository(data.cashbot_db())


@router.get("/support")
def support_list(group: str = "new"):
    with data.cashbot() as conn:
        return engage.support_overview(conn, group)


@router.get("/support/{ticket_id}")
def support_ticket(ticket_id: int):
    found = engage.support_detail(_repo(), ticket_id)
    if found is None:
        raise HTTPException(404, "Không thấy yêu cầu này")
    return found


@router.post("/support/{ticket_id}/status")
def support_status(ticket_id: int, body: TicketStatusBody):
    admin_id = _cashbot_admin()
    try:
        engage.support_status(_repo(), ticket_id, admin_id, body.status, body.note, _now())
    except support.SupportError as exc:
        code = exc.args[0] if exc.args else ""
        raise HTTPException(422, {"reason": "Cần lý do (khách sẽ thấy).",
                                  "transition": "Không chuyển được từ trạng thái hiện tại."}.get(code, "Không thấy yêu cầu.")) from exc
    return engage.support_detail(_repo(), ticket_id)


@router.post("/support/{ticket_id}/reply")
def support_reply(ticket_id: int, body: TicketReplyBody):
    admin_id = _cashbot_admin()
    try:
        engage.support_reply(_repo(), ticket_id, admin_id, body.text, _now())
    except support.SupportError as exc:
        raise HTTPException(422, "Không gửi được: ticket đã đóng hoặc nội dung rỗng.") from exc
    return engage.support_detail(_repo(), ticket_id)


@router.get("/engage")
def engage_overview():
    repo, now = _repo(), _now()
    return {"switches": engage.switches(repo), "deals": engage.deals_view(repo, now),
            "sale": engage.sale_view(repo, now), "announcements": engage.announcements(repo, now)}


@router.post("/engage/switch/{key}")
def engage_switch(key: str, body: SwitchBody):
    if key not in engage.SWITCHES:
        raise HTTPException(404, "Không có công tắc này")
    admin_id = _cashbot_admin()
    engage.switch(_repo(), engage.web_audit(data.cashbot_db()), admin_id, key, body.on, _now())
    return {"key": key, "on": engage.switches(_repo())[key]}


@router.post("/engage/deals/{item_id}")
def engage_deal(item_id: int, body: SwitchBody):
    """on = món còn được gửi (bỏ chọn = ❌ Bỏ món, như Telegram)."""
    admin_id = _cashbot_admin()
    engage.deal_item(_repo(), engage.web_audit(data.cashbot_db()), admin_id, item_id, not body.on, _now())
    return {"item_id": item_id, "on": body.on}


@router.post("/engage/sale/{slot_id}")
def engage_slot(slot_id: str, body: SlotBody):
    if body.action not in ("approve", "skip", "undo"):
        raise HTTPException(422, "Thao tác không hợp lệ")
    admin_id = _cashbot_admin()
    try:
        status = engage.slot_action(_repo(), engage.web_audit(data.cashbot_db()), admin_id, slot_id, body.action, _now())
    except LookupError as exc:
        raise HTTPException(404, "Không có lượt này") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"id": slot_id, "status": status}


@router.post("/engage/announce/{key}")
def engage_announce(key: str):
    admin_id = _cashbot_admin()
    try:
        result = engage.send_announcement(_repo(), engage.web_audit(data.cashbot_db()), admin_id, key, _now())
    except LookupError as exc:
        raise HTTPException(404, "Không có tin này") from exc
    logger.info("[Bots] web gửi tin giới thiệu %s: %s khách", key, result["queued"])
    return result

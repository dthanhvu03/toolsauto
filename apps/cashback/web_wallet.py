"""Các trang ví trên web: Rút tiền, Đơn hàng, Mời bạn, Hạng, Hỗ trợ, Điều khoản (chủ bot 25/12/2026: làm bản web, không đưa bảng của bot lên).

Trước đây bốn nút này gửi «u:p:…» vào lõi bot rồi web vẽ lại tin nhắn. Ở đây trả dữ liệu để web tự vẽ trang và biểu mẫu.
Không có phép tính tiền nào ở file này: số dư, hạn mức, điều kiện và việc tạo yêu cầu rút đều do `wallet` / `payouts` làm,
đi cùng đường với nút trong bot (`CashbackService.withdraw`). Khách chỉ đọc / ghi được dữ liệu của chính mình (user_id lấy từ phiên).
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Callable

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from cashback import customer_orders, membership, payout_readiness, payouts, referral, support, terms
from cashback.messages import invite_link, order_card
from cashback.wallet import BANKS, BankAccount, parse_bank_text

PAGE_SIZE = 10
HISTORY = 10
TICKETS = 20
_NONCE = re.compile(r"^[A-Za-z0-9-]{8,40}$")
_LABEL = re.compile(r"^[^\w]+", re.U)  # biểu tượng đầu nhãn của bot («📦 Không thấy đơn»): web có biểu tượng riêng


def _plain(label: str) -> str:
    return _LABEL.sub("", label)


def _text(value: object, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


class WalletPages:
    def __init__(self, service, clean_html: Callable[[str], str]):
        self.service = service
        self.repo = service.repo
        self.wallet = service.wallet
        self.clean_html = clean_html

    # --- Rút tiền ------------------------------------------------------------------------------
    def withdraw_page(self, user_id: int, now: datetime) -> dict:
        settings = self.wallet.settings()
        balance = self.wallet.balance(user_id)
        bank = self.wallet.bank(user_id) if settings.enabled else None
        with self.repo.connect() as conn:
            limits = payouts.active_limits(conn)
            agreed = all(item.ok for item in payout_readiness.user_conditions(conn, user_id))
            until = None if bank is None else payouts.bank_cooldown_until(
                conn, user_id, payouts.account_sha(bank.bank_code, bank.account_no))
            rows = conn.execute(
                "SELECT amount_vnd, status, bank_code, account_no, transfer_note, created_at FROM cashback_payouts "
                "WHERE telegram_user_id = ? ORDER BY id DESC LIMIT ?", (user_id, HISTORY)).fetchall()
        history = [{"amount": int(r["amount_vnd"]), "status": r["status"], "open": r["status"] in payouts.OPEN,
                    "bank": f"{BANKS[r['bank_code']][1] if r['bank_code'] in BANKS else r['bank_code']} ••••{r['account_no'][-4:]}",
                    "note": r["transfer_note"] or "", "at": r["created_at"]} for r in rows]
        amount = max(0, self.wallet.request_amount(user_id, now)) if settings.enabled else 0
        minimum = max(settings.min_withdraw_vnd, 0 if limits is None else limits.min_vnd)
        blocked = ("disabled" if not settings.enabled else "pending_exists" if any(h["open"] for h in history)
                   else "no_bank" if bank is None else "below_min" if balance.withdrawable_vnd < minimum
                   else "over_limit" if amount < minimum else "terms" if not agreed
                   else "bank_cooldown" if until is not None and now < until else None)
        return {
            "enabled": settings.enabled, "withdrawable": balance.withdrawable_vnd, "pending": balance.pending_vnd,
            "paid": balance.paid_vnd, "min_withdraw": minimum, "amount": amount, "blocked": blocked,
            "bank": None if bank is None else {"code": bank.bank_code, "name": bank.bank_name, "tail": bank.account_no[-4:],
                                               "owner": bank.account_name},
            "wait_until": until.strftime("%Y-%m-%dT%H:%M:%SZ") if until is not None and now < until else None,
            "limits": None if limits is None else {"once": limits.max_per_request_vnd, "day": limits.daily_total_vnd,
                                                   "month": limits.monthly_total_vnd},
            "banks": [{"code": code, "name": name} for code, (_bin, name) in BANKS.items()], "history": history,
        }

    def save_bank(self, user_id: int, body: dict, now: datetime) -> dict:
        if not self.wallet.settings().enabled:
            return {"ok": False, "error": "disabled"}
        code = _text(body.get("bank"), 10)
        number, owner = _text(body.get("number"), 40), _text(body.get("owner"), 80)
        if code not in BANKS:
            return {"ok": False, "error": "bank"}
        # Hai ô riêng nên kiểm riêng: số tài khoản lẫn chữ không được trôi sang phần tên.
        if not re.fullmatch(r"[\d .\-]+", number):
            return {"ok": False, "error": "account"}
        if not owner or owner[0].isdigit():
            return {"ok": False, "error": "name"}
        account = parse_bank_text(f"{number} {owner}", code)
        if not isinstance(account, BankAccount):
            return {"ok": False, "error": account}
        self.wallet.save_bank(user_id, account, now)
        return {"ok": True}

    def withdraw(self, user_id: int, body: dict) -> dict:
        """Khách xác nhận đúng số tiền đang thấy. `key` do trang sinh một lần: bấm đúp / mạng gửi lại không tạo hai yêu cầu."""
        key, amount = body.get("key"), body.get("amount")
        if not isinstance(key, str) or not _NONCE.fullmatch(key) or type(amount) is not int or amount <= 0:
            raise HTTPException(status_code=400)
        payout, code = self.service.withdraw(user_id, f"web:{user_id}:{key}", amount)
        if payout is None:
            return {"ok": False, "error": code}
        return {"ok": True, "amount": int(payout["amount_vnd"]), "note": payout["transfer_note"] or ""}

    # --- Đơn hàng --------------------------------------------------------------------------------
    def orders_page(self, user_id: int, number: int) -> dict:
        with self.repo.connect() as conn:
            stats = customer_orders.summary(conn, user_id)
            rows, page, _pages = customer_orders.page(conn, user_id, number, PAGE_SIZE)
        return {"stats": stats, "page": page, "per": PAGE_SIZE, "orders": [
            {"id": row["conversion_id"], "code": row["order"], "date": row["date"], "cashback": row["cashback"],
             "link_code": row["sub_id"] or "", **order_card(row)} for row in rows]}

    # --- Mời bạn ---------------------------------------------------------------------------------
    def invite_page(self, user_id: int, now: datetime) -> dict:
        settings = self.service.settings
        if not settings.referral_enabled:
            return {"enabled": False}
        with self.repo.connect() as conn:
            stats = referral.stats(conn, user_id, now)
            joined = referral.referrer_of(conn, user_id) is not None
            can_join = referral.can_join(conn, user_id, now)
        return {"enabled": True, "code": stats.code, "link": invite_link(stats.code),
                "telegram": f"https://t.me/{settings.bot_username}?start=ref_{stats.code}", "invited": stats.invited,
                "waiting": stats.waiting_vnd, "in_wallet": stats.in_wallet_vnd, "percent": referral.SHARE_BPS // 100,
                "months": referral.TERM.days // 30, "joined": joined, "can_join": can_join}

    def join(self, user_id: int, body: dict, now: datetime) -> dict:
        """Khách nhập mã mời của bạn bè; luật gắn mã là của `referral.attach`, như bot."""
        if not self.service.settings.referral_enabled or not self.service.allowed(user_id):
            return {"ok": False, "error": "disabled"}
        code = referral.clean(body.get("code"))
        result = "unknown" if code is None else self.service.accept_invite(user_id, code, now)
        return {"ok": True} if result == "ok" else {"ok": False, "error": result}

    # --- Hạng thành viên -------------------------------------------------------------------------
    def rank_page(self, user_id: int, now: datetime) -> dict:
        """Không trả tỷ lệ chia (số nội bộ), như tin /hang của bot."""
        if not self.service.settings.membership_enabled:
            return {"enabled": False}
        with self.repo.connect() as conn:
            p, values = membership.progress(conn, user_id, now), membership.thresholds(conn)
        return {"enabled": True, "rank": p.rank_code, "orders": p.orders, "cashback": p.cashback_vnd, "window": p.window,
                "next": p.next_code, "need_orders": p.need_orders, "need_vnd": p.need_vnd, "keep_orders": p.keep_orders,
                "keep_vnd": p.keep_vnd, "protected_until": p.protected_until,
                "tiers": [{"code": code, "label": membership.LABELS[code], "orders": need[0], "vnd": need[1]}
                          for code in membership.ORDER for need in [membership.need_for(code, values)]]}

    # --- Hỗ trợ ----------------------------------------------------------------------------------
    def support_page(self, user_id: int) -> dict:
        with self.repo.connect() as conn:
            tickets = [{**self._ticket(t), "talk": self._talk(conn, t.id)} for t in support.user_tickets(conn, user_id, TICKETS)]
        return {"categories": [{"code": code, "label": _plain(label)} for code, label in support.CATEGORIES.items()],
                "max": support.MAX_MESSAGE, "tickets": tickets}

    @staticmethod
    def _ticket(ticket: support.Ticket) -> dict:
        return {"id": ticket.id, "category": _plain(support.CATEGORIES.get(ticket.category, ticket.category)), "message": ticket.message,
                "status": ticket.status, "status_label": _plain(support.STATUS_LABELS.get(ticket.status, ticket.status)),
                "closed": ticket.status in support.FINAL, "resolution": ticket.resolution or "", "at": ticket.created_at}

    @staticmethod
    def _talk(conn, ticket_id: int) -> list[dict]:
        return [{"mine": row["action"] == "customer_reply", "text": str(row["note"]), "at": row["created_at"]}
                for row in support.events(conn, ticket_id) if row["action"] in {"reply", "customer_reply"} and row["note"]]

    def send_ticket(self, user_id: int, body: dict, now: datetime, update_id: int) -> dict:
        """Mở yêu cầu mới (`category`) hoặc bổ sung vào yêu cầu đang mở (`ticket`), báo admin như bot."""
        text, ticket_id = _text(body.get("text"), 4000), body.get("ticket")
        user = self.repo.get_user(user_id)
        username = None if user is None else user["username"]
        try:
            with self.repo.connect() as conn:
                if type(ticket_id) is int:
                    ticket = support.customer_reply(conn, ticket_id, user_id, text, now, update_id)
                else:
                    ticket, _created = support.open_ticket(conn, user_id, _text(body.get("category"), 20), text, now, update_id)
        except support.SupportError as exc:
            return {"ok": False, "error": str(exc.args[0]) if exc.args else "failed"}
        notifier = self.service.admin_notifier
        if notifier is not None:
            (notifier.notify_support_reply if type(ticket_id) is int else notifier.notify_support_ticket)(ticket, username)
        return {"ok": True, "id": ticket.id}

    # --- Điều khoản ------------------------------------------------------------------------------
    def terms_page(self, user_id: int, now: datetime) -> dict:
        with self.repo.connect() as conn:
            live = terms.current(conn, now)
            accepted = None if live is None else terms.acceptance(conn, user_id, live.id)
        if live is None:
            return {"version": None}
        return {"version": live.version, "id": live.id, "title": live.title, "from": live.effective_from,
                "accepted_at": None if accepted is None else accepted["accepted_at"],
                "sections": [{"key": key, "label": _plain(label), "html": self.clean_html(text)} for key, label, text in live.sections]}

    def accept_terms(self, user_id: int, body: dict, now: datetime) -> dict:
        if type(body.get("id")) is not int:
            raise HTTPException(status_code=400)
        try:
            with self.repo.connect() as conn:
                terms.accept(conn, user_id, body["id"], "web_button", now)
        except terms.TermsError:
            return {"ok": False, "error": "not_current"}
        return {"ok": True}


def routes(pages: WalletPages, *, guard, need, limit, clock, read_body, next_update_id) -> APIRouter:
    """guard / need / limit của kênh web: khoá chung, phiên khách, giới hạn thao tác mỗi phút."""
    router = APIRouter(prefix="/wallet")

    def who(secret: str | None, token: str | None) -> int:
        guard(secret)
        return need(token).user_id

    @router.get("/{name}")
    def read(name: str, page: int = 1, x_web_secret: str | None = Header(None), x_session: str | None = Header(None)):
        user_id = who(x_web_secret, x_session)
        if name == "withdraw":
            return pages.withdraw_page(user_id, clock())
        if name == "orders":
            return pages.orders_page(user_id, page)
        if name == "invite":
            return pages.invite_page(user_id, clock())
        if name == "rank":
            return pages.rank_page(user_id, clock())
        if name == "support":
            return pages.support_page(user_id)
        if name == "terms":
            return pages.terms_page(user_id, clock())
        raise HTTPException(status_code=404)

    @router.post("/{name}")
    async def write(name: str, request: Request, x_web_secret: str | None = Header(None), x_session: str | None = Header(None)):
        guard(x_web_secret)
        body = await read_body(request)

        def run() -> dict:  # luồng riêng: SQLite có thể chờ khoá lúc bot đang cập nhật sổ
            user_id = need(x_session).user_id
            if not limit.ok(str(user_id)):
                raise HTTPException(status_code=429)
            now = clock()
            if name == "withdraw":
                return pages.withdraw(user_id, body)
            if name == "bank":
                return pages.save_bank(user_id, body, now)
            if name == "invite":
                return pages.join(user_id, body, now)
            if name == "support":
                return pages.send_ticket(user_id, body, now, next_update_id(user_id, "text", now))
            if name == "terms":
                return pages.accept_terms(user_id, body, now)
            raise HTTPException(status_code=404)
        return await run_in_threadpool(run)

    return router

"""Native Stars orchestration. Provider calls follow durable SQLite fences."""
from __future__ import annotations

import hashlib
import html
import json
import logging
import secrets
import sqlite3
from datetime import datetime, timezone

from store_bot.stars_ledger import StarsError, StarsLedger
from store_bot.suppliers import FATCAT

logger = logging.getLogger(__name__)


def _message_time(message: dict) -> str | None:
    value = message.get('date')
    if type(value) is not int or value < 0:
        return None
    try:
        return datetime.fromtimestamp(value,timezone.utc).isoformat()
    except (ValueError,OverflowError,OSError):
        return None


def financial_update(update: dict) -> bool:
    message = update.get('message') or {}
    return 'pre_checkout_query' in update or 'successful_payment' in message or 'refunded_payment' in message


class StarsCheckout:
    def __init__(self, bot):
        self.bot = bot
        self.repo = bot.repo
        self.ledger = StarsLedger(bot.repo)
        self.tg = bot.tg

    def selected(self, product_id: int) -> bool:
        return (self.bot.settings.stars_enabled and self.bot.settings.stars_product_id==product_id) or self.ledger.managed_product(product_id)

    def offer_ready(self, product_id: int) -> bool:
        settings = self.bot.settings
        return bool(settings.stars_enabled and settings.stars_product_id==product_id
                    and settings.stars_price_xtr and settings.stars_terms_ref)

    @staticmethod
    def _quote_hash(product_id: int, upstream_id: int, name: str, reference_price_vnd: int,
                    amount_xtr: int, terms_ref: str) -> str:
        quote = [product_id,upstream_id,name,reference_price_vnd,amount_xtr,terms_ref]
        return hashlib.sha256(json.dumps(quote,ensure_ascii=False).encode()).hexdigest()

    def _offer(self, product_id: int) -> dict | None:
        if not self.offer_ready(product_id) or self.bot.closed_note():
            return None
        product = self.repo.get_product(product_id)
        if not product or not product.on_sale or product.upstream_id is None or product.supplier != FATCAT:
            return None
        settings = self.bot.settings
        return {'product':product,'amount_xtr':settings.stars_price_xtr,'terms_ref':settings.stars_terms_ref,
                'quote_hash':self._quote_hash(product.id,product.upstream_id,product.name,product.price,
                                              settings.stars_price_xtr,settings.stars_terms_ref)}

    def show_terms(self, user_id: int, product_id: int) -> None:
        offer = self._offer(product_id)
        if not offer:
            self.tg.send_message(user_id,'Sản phẩm chưa mở thanh toán Stars.')
            return
        token = secrets.token_hex(12)
        self.repo.set_state(f'stars_consent:{user_id}',json.dumps(
            {'product_id':product_id,'quote_hash':offer['quote_hash'],'token':token,'shown_at':datetime.now(timezone.utc).isoformat()}))
        text = (f"<b>{html.escape(offer['product'].name)}</b>\n1 sản phẩm · {offer['amount_xtr']} Stars\n"
                f"Điều kiện giao hàng, bảo hành và hoàn: {html.escape(offer['terms_ref'])}\n\n"
                'Vui lòng đọc điều kiện trước khi đồng ý. Shop chịu trách nhiệm về giao dịch mua hàng; '
                'Telegram Support không xử lý giao dịch này. Hỗ trợ thanh toán: /paysupport.')
        self.tg.send_message(user_id,text,{'inline_keyboard':[[{
            'text':f"Tôi đã đọc và đồng ý · {offer['amount_xtr']} Stars",
            'callback_data':f'xagree:{product_id}:{token}'}]]})

    def _consume_consent(self, user_id: int, product_id: int, token: str | None, quote_hash: str) -> dict | None:
        if not isinstance(token,str) or not token:
            return None
        key = f'stars_consent:{user_id}'
        with self.repo._tx() as conn:
            stored = conn.execute('SELECT value FROM state WHERE key=?',(key,)).fetchone()
            try:
                consent = json.loads(stored[0]) if stored else {}
                age = (datetime.now(timezone.utc)-datetime.fromisoformat(consent['shown_at'])).total_seconds()
                valid = (consent['product_id']==product_id and consent['quote_hash']==quote_hash
                         and secrets.compare_digest(consent['token'],token) and 0<=age<=900)
            except (KeyError,TypeError,ValueError):
                valid = False
            if not valid:
                return None
            conn.execute("UPDATE state SET value='' WHERE key=?",(key,))
            return {'quote_hash':quote_hash,'agreed_at':datetime.now(timezone.utc).isoformat()}

    def invoice(self, user_id: int, product_id: int, *, consent: str | None = None) -> None:
        offer = self._offer(product_id)
        if not offer:
            self.tg.send_message(user_id,'Sản phẩm chưa mở thanh toán Stars.')
            return
        agreement = self._consume_consent(user_id,product_id,consent,offer['quote_hash'])
        if agreement is None:
            self.show_terms(user_id,product_id)
            return
        try:
            checkout = self.ledger.create(user_id,product_id,offer['amount_xtr'],offer['terms_ref'])
        except StarsError:
            self.tg.send_message(user_id,'Sản phẩm hiện chưa thể thanh toán Stars. Vui lòng thử lại sau.')
            return
        locked_hash = self._quote_hash(checkout['product_id'],checkout['upstream_id'],checkout['product_name'],
                                       checkout['reference_price_vnd'],checkout['amount_xtr'],checkout['terms_ref'])
        current = self._offer(product_id)
        if locked_hash!=offer['quote_hash'] or not current or current['quote_hash']!=locked_hash:
            self.show_terms(user_id,product_id)
            return
        agreement['amount_xtr'] = checkout['amount_xtr']
        self.repo.set_state('stars_agreement:'+checkout['payload'],json.dumps(agreement))
        self.ledger.invoice_result(checkout['payload'],sending=True)
        message_id = None
        try:
            message_id = self.tg.send_invoice(
                user_id,checkout['product_name'][:32],
                '1 sản phẩm. Điều kiện giao hàng/bảo hành: '+checkout['terms_ref'],
                checkout['payload'],checkout['amount_xtr'])
        finally:
            self.ledger.invoice_result(checkout['payload'],message_id)

    def precheckout(self, query: dict) -> None:
        settings = self.bot.settings
        try:
            ok,error = self.ledger.precheckout(
                query,enabled=settings.stars_enabled,product_id=settings.stars_product_id,
                amount_xtr=settings.stars_price_xtr,terms_ref=settings.stars_terms_ref,
                shop_open=not bool(self.bot.closed_note()))
        except sqlite3.OperationalError:
            ok,error = False,'checkout_storage_unavailable'
        # No provider HTTP or executor queue before this time-sensitive response.
        self.tg.answer_pre_checkout(query.get('id',''),ok,None if ok else
                                   'Hiện chưa thể giao sản phẩm này. Vui lòng thử lại sau hoặc liên hệ hỗ trợ.')
        if error:
            logger.info('[Stars] precheckout rejected: %s',error)

    def payment(self, message: dict) -> None:
        user_id = message['chat']['id']
        payload,new = self.ledger.payment(user_id,message['successful_payment'],_message_time(message))
        if payload:
            try:
                self.bot.executor.submit(self.work,payload)
            except Exception:
                # Payment has committed; background recovery owns the durable pending work.
                logger.exception('[Stars] pending fulfillment could not be scheduled')
        elif new:
            self.tg.send_message(user_id,'Đã ghi nhận khoản thanh toán cần đối chiếu. Vui lòng liên hệ /support; không thanh toán lại.')
            self.bot.notify_admins('⚠️ Có khoản Stars cần đối chiếu. Xem sổ Stars; không tạo đơn hoặc hoàn VND.')

    def refunded(self, message: dict) -> None:
        self.ledger.record_refund(message['chat']['id'],message['refunded_payment'],_message_time(message))

    def work(self, payload: str) -> None:
        existing = self.ledger.get(payload)
        if existing and existing['status']=='fulfilled':
            self.deliver(payload)
            return
        client = self.bot.fulfiller.client
        if client is None:
            return  # Keep paid durable; never manufacture fulfillment without a provider.
        row = self.ledger.claim_vendor(payload)
        if row is None:
            return
        try:
            result = client.buy(row['upstream_id'],1,row['vendor_request_id'])
        except Exception:
            # Preserve stable key and unknown fence without exposing credentials/items.
            with self.repo._tx() as conn:
                conn.execute("UPDATE stars_checkouts SET status='unknown',note='vendor_request_unknown' WHERE payload=? AND status='processing'",(payload,))
            logger.warning('[Stars] vendor request outcome unknown')
            return
        try:
            self.ledger.vendor_result(payload,result)
        except Exception:
            # A charged request must be recovered with its original vendor key.
            try:
                with self.repo._tx() as conn:
                    conn.execute("UPDATE stars_checkouts SET status='unknown',note='vendor_result_persistence_unknown' WHERE payload=? AND status='processing'",(payload,))
            except Exception:
                logger.warning('[Stars] storage unavailable; processing lease retained')
            logger.warning('[Stars] vendor outcome needs durable recovery')
            return
        current = self.ledger.get(payload)
        if current['status']=='fulfilled':
            self.deliver(payload)
        elif current['status']=='refund_required':
            self.tg.send_message(current['user_id'],'Thanh toán Stars đã ghi nhận nhưng chưa giao được hàng. Shop cần đối chiếu/hoàn Stars; không hoàn vào ví VND.')
            self.bot.notify_admins('⚠️ Đơn Stars cần xử lý hoàn. Chỉ hoàn đúng charge sau khi được duyệt; không hoàn VND.')

    def deliver(self, payload: str, *, explicit: bool = False) -> None:
        claim = self.ledger.begin_delivery(payload,explicit=explicit)
        if not claim:
            return
        row,attempt_id = claim
        message_id = None
        try:
            title = html.escape(row['product_name'])
            if len(row['item']) > 2500:
                message_id = self.tg.send_document_receipt(row['user_id'],'don-stars.txt',row['item'].encode(),f'Đơn Stars: {title}')
            else:
                message_id = self.tg.send_message(row['user_id'],f'✅ {title}\n<pre>{html.escape(row["item"])}</pre>')
        finally:
            try:
                self.ledger.finish_delivery(payload,attempt_id,message_id)
            except sqlite3.Error:
                logger.warning('[Stars] delivery receipt persistence unknown; no automatic resend')

    def recover(self) -> None:
        # At most one durable vendor/delivery job per background tick.
        self.ledger.recover_stale_fences()
        for row in self.ledger.expire_stale_unpaid():
            self.bot.notify_admins(f'ℹ️ Đơn Stars {html.escape(row["payload"])} qua 24 giờ không có tiền: đã nhả vốn FatCat giữ cho đơn. '
                                   'Nếu tiền về muộn, bot ghi «cần đối chiếu» và báo lại; không tự mua.')
        for payload in self.ledger.recoverable():
            self.work(payload)

    def own_orders(self, user_id: int) -> None:
        rows = self.ledger.list_own(user_id)
        keyboard = [[{'text':f'{row["product_name"][:28]} · {row["amount_xtr"]} Stars',
                      'callback_data':'xs:'+row['payload']}] for row in rows]
        self.tg.send_message(user_id,'Đơn Stars gần đây:' if rows else 'Chưa có đơn Stars đã thanh toán.',
                             {'inline_keyboard':keyboard} if rows else None)

    def own_order(self, user_id: int, payload: str) -> None:
        row = self.ledger.get(payload,user_id)
        if not row or not row['charge_id']:
            self.tg.send_message(user_id,'Không tìm thấy đơn Stars của tài khoản này.')
        elif row['status']=='fulfilled':
            self.ledger.recover_stale_fences()
            if self.ledger.get(payload)['delivery_state']=='sending':
                self.tg.send_message(user_id,'Đơn đang được gửi. Vui lòng chờ một lát rồi mở lại /stars.')
            else:
                self.deliver(payload,explicit=True)
        else:
            self.tg.send_message(user_id,'Đơn Stars đang được xử lý/đối chiếu. Vui lòng không thanh toán lại; cần hỗ trợ dùng /support.')

    def legacy_paid_intent(self, user_id: int, product_id: int, quantity: int, client_ref: str) -> bool:
        if not client_ref.startswith('topup:') or not client_ref[6:].isdigit():
            return False
        topup = self.repo.get_topup(int(client_ref[6:]))
        return bool(topup and topup.status=='paid' and topup.user_id==user_id
                    and topup.intent_product_id==product_id and topup.intent_quantity==quantity)

    def refund_authorized(self, charge_id: str, authorization_ref: str) -> bool:
        """Operator-only entry point, never invoked automatically or by customer UI."""
        charge = self.ledger.begin_refund(charge_id,authorization_ref)
        if charge is None:
            return False
        confirmed = False
        try:
            confirmed = self.tg.refund_star_payment(charge['user_id'],charge_id) is True
        finally:
            self.ledger.finish_refund(charge_id,confirmed)
        return confirmed

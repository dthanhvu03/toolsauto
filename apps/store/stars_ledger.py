"""Isolated XTR receipts and conservative one-checkout vendor reservation.

Never writes VND orders, customer balances or the VND money ledger.
"""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone


SCHEMA = """
CREATE TABLE IF NOT EXISTS stars_checkouts (
    payload TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(user_id),
    product_id INTEGER NOT NULL REFERENCES products(id),
    product_name TEXT NOT NULL,
    upstream_id INTEGER NOT NULL,
    amount_xtr INTEGER NOT NULL CHECK(amount_xtr > 0),
    reference_price_vnd INTEGER NOT NULL,
    reserved_cost_vnd INTEGER NOT NULL CHECK(reserved_cost_vnd > 0),
    terms_ref TEXT NOT NULL,
    invoice_state TEXT NOT NULL DEFAULT 'not_sent',
    invoice_message_id INTEGER,
    source TEXT,
    created_at TEXT NOT NULL,
    approved_at TEXT,
    paid_at TEXT,
    received_at TEXT,
    charge_id TEXT UNIQUE,
    vendor_request_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'created',
    vendor_started_at TEXT,
    vendor_attempted_at TEXT,
    vendor_completed_at TEXT,
    vendor_order_id TEXT,
    vendor_charged_vnd INTEGER,
    vendor_refunded_vnd INTEGER,
    actual_vendor_cost_vnd INTEGER,
    vendor_cost_source TEXT,
    funds_reconciled INTEGER NOT NULL DEFAULT 0,
    item TEXT,
    delivered_at TEXT,
    delivery_state TEXT NOT NULL DEFAULT 'not_sent',
    message_id INTEGER,
    note TEXT
);
CREATE TABLE IF NOT EXISTS stars_charges (
    charge_id TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    currency TEXT NOT NULL,
    amount INTEGER NOT NULL,
    provider_charge_id TEXT,
    paid_at TEXT,
    received_at TEXT NOT NULL,
    disposition TEXT NOT NULL,
    reason TEXT,
    refund_state TEXT NOT NULL DEFAULT 'not_requested',
    refund_authorization_ref TEXT,
    refund_requested_at TEXT,
    refunded_at TEXT
);
CREATE TABLE IF NOT EXISTS stars_precheckouts (
    query_id TEXT PRIMARY KEY,
    request_hash TEXT NOT NULL,
    payload TEXT NOT NULL,
    approved INTEGER NOT NULL,
    error TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stars_delivery_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    payload TEXT NOT NULL REFERENCES stars_checkouts(payload),
    created_at TEXT NOT NULL,
    state TEXT NOT NULL,
    message_id INTEGER,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS stars_vnd_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    payload TEXT NOT NULL REFERENCES stars_checkouts(payload),
    net_settled_proceeds_vnd INTEGER NOT NULL CHECK(net_settled_proceeds_vnd >= 0),
    additional_fees_vnd INTEGER NOT NULL CHECK(additional_fees_vnd >= 0),
    outstanding_liability_vnd INTEGER NOT NULL CHECK(outstanding_liability_vnd >= 0),
    direct_cost_vnd INTEGER NOT NULL CHECK(direct_cost_vnd >= 0),
    proof_ref TEXT NOT NULL UNIQUE,
    recorded_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stars_operator_reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    payload TEXT NOT NULL REFERENCES stars_checkouts(payload),
    kind TEXT NOT NULL,
    proof_ref TEXT NOT NULL UNIQUE,
    recorded_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS stars_checkout_work ON stars_checkouts(status);
"""


class StarsError(Exception):
    pass


# PLAN-261: đơn đã qua precheckout mà không có tiền giữ vốn FatCat, chặn mọi đơn FatCat khác. Telegram giữ update
# chưa giao tối đa 24 giờ, nên quá mốc này mà chưa có successful_payment thì coi là bỏ dở và tự nhả. Tiền về muộn
# hơn nữa vẫn được ghi «quarantined» và báo admin (payment()), không mất.
UNPAID_AUTO_RELEASE = timedelta(hours=24)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fresh(value: str | None, at: datetime, seconds: int = 300) -> bool:
    try:
        parsed = datetime.fromisoformat(value or "")
        return parsed.tzinfo is not None and 0 <= (at - parsed).total_seconds() <= seconds
    except (TypeError, ValueError):
        return False


def vendor_hold(conn) -> bool:
    """Old DB readers remain compatible before the additive migration."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='stars_checkouts'").fetchone():
        return False
    return conn.execute(
        """SELECT 1 FROM stars_checkouts WHERE status IN ('approved','paid','processing','unknown')
           OR (vendor_started_at IS NOT NULL AND funds_reconciled=0) LIMIT 1"""
    ).fetchone() is not None


def reconciliation_cost(conn, read_at: str) -> int | None:
    """None freezes auto-capital; known costs are consumed exactly once."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='stars_checkouts'").fetchone():
        return 0
    unresolved = conn.execute(
        """SELECT 1 FROM stars_checkouts WHERE status IN ('approved','paid','processing','unknown')
           OR (vendor_started_at IS NOT NULL AND funds_reconciled=0 AND
               (actual_vendor_cost_vnd IS NULL OR vendor_completed_at IS NULL
                OR julianday(vendor_completed_at)>julianday(?))) LIMIT 1""", (read_at,)
    ).fetchone()
    if unresolved:
        return None
    return int(conn.execute(
        "SELECT COALESCE(SUM(actual_vendor_cost_vnd),0) FROM stars_checkouts WHERE vendor_started_at IS NOT NULL AND funds_reconciled=0"
    ).fetchone()[0])


def finish_reconciliation(conn, read_at: str) -> None:
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='stars_checkouts'").fetchone():
        conn.execute(
            """UPDATE stars_checkouts SET funds_reconciled=1 WHERE vendor_started_at IS NOT NULL
               AND actual_vendor_cost_vnd IS NOT NULL AND julianday(vendor_completed_at)<=julianday(?)""", (read_at,)
        )


def as_utc(value: datetime) -> datetime:
    """Mốc cũ lưu trước khi có offset vẫn là UTC. So sánh với mốc có múi giờ thì không được ném TypeError."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def observe_vendor_balance(repo, balance: int, snapshot_started_at: datetime,
                           key: str = 'upstream_balance') -> bool:
    """A late GET must not overwrite a newer balance or unlock a newer spend."""
    started = as_utc(snapshot_started_at)
    at = started.isoformat()
    with repo._tx() as conn:
        old = conn.execute("SELECT value FROM state WHERE key=?", (f'{key}_observed_at',)).fetchone()
        if old:
            try:
                previous = as_utc(datetime.fromisoformat(old[0]))
            except (TypeError, ValueError):
                previous = None
            if previous is not None and previous > started:
                return False
        conn.executemany(
            "INSERT INTO state(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            [(key,str(balance)),(f'{key}_observed_at',at)])
        return True


class StarsLedger:
    def __init__(self, repo):
        self.repo = repo

    def get(self, payload: str, user_id: int | None = None) -> dict | None:
        with self.repo._read() as conn:
            sql = "SELECT * FROM stars_checkouts WHERE payload=?"
            args = [payload]
            if user_id is not None:
                sql += " AND user_id=?"
                args.append(user_id)
            row = conn.execute(sql, args).fetchone()
            return dict(row) if row else None

    def managed_product(self, product_id: int) -> bool:
        """A SKU already quoted in Stars must not silently fall back to QR on rollback."""
        with self.repo._read() as conn:
            if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='stars_checkouts'").fetchone():
                return False
            return conn.execute("SELECT 1 FROM stars_checkouts WHERE product_id=? LIMIT 1",(product_id,)).fetchone() is not None

    def vendor_reserved(self) -> bool:
        with self.repo._read() as conn:
            return vendor_hold(conn)

    def create(self, user_id: int, product_id: int, amount_xtr: int, terms_ref: str) -> dict:
        if type(amount_xtr) is not int or not 0 < amount_xtr <= 100000 or not terms_ref.strip():
            raise StarsError("invalid_offer")
        with self.repo._tx() as conn:
            product = conn.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
            if not product or not product['active'] or not product['upstream_available'] or not product['upstream_id'] or product['supplier'] != 'fatcat':
                raise StarsError("product_unavailable")
            cost = product['upstream_cost']
            if not cost or cost <= 0:
                raise StarsError("cost_unknown")
            payload = 'sx_' + secrets.token_hex(16)
            source = conn.execute("SELECT value FROM state WHERE key=?", (f'src:{user_id}',)).fetchone()
            conn.execute(
                """INSERT INTO stars_checkouts(payload,user_id,product_id,product_name,upstream_id,
                   amount_xtr,reference_price_vnd,reserved_cost_vnd,terms_ref,source,created_at,vendor_request_id)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (payload,user_id,product_id,product['name'],product['upstream_id'],amount_xtr,
                 product['price'],cost,terms_ref,source[0] if source else None,now_iso(),'apsx-'+secrets.token_hex(16))
            )
        return self.get(payload)

    def invoice_result(self, payload: str, message_id: int | None = None, *, sending: bool = False) -> None:
        with self.repo._tx() as conn:
            state = 'sending' if sending else ('confirmed' if type(message_id) is int and message_id>0 else 'unknown')
            conn.execute("UPDATE stars_checkouts SET invoice_state=?,invoice_message_id=? WHERE payload=?",(state,message_id,payload))

    def precheckout(self, query: dict, *, enabled: bool, product_id: int | None,
                    amount_xtr: int | None, terms_ref: str, shop_open: bool) -> tuple[bool, str | None]:
        ident = query.get('id')
        payload = query.get('invoice_payload', '')
        buyer = (query.get('from') or {}).get('id')
        request = [payload,buyer,query.get('currency'),query.get('total_amount')]
        request_hash = hashlib.sha256(json.dumps(request,sort_keys=True).encode()).hexdigest()
        if not isinstance(ident,str) or not ident:
            return False, 'invalid_query'
        at = datetime.now(timezone.utc)
        with self.repo._tx(busy_timeout_ms=1000) as conn:
            old = conn.execute("SELECT * FROM stars_precheckouts WHERE query_id=?", (ident,)).fetchone()
            if old:
                return (bool(old['approved']),old['error']) if old['request_hash']==request_hash else (False,'query_changed')
            row = conn.execute("SELECT * FROM stars_checkouts WHERE payload=?", (payload,)).fetchone()
            error = None
            if not row or row['user_id'] != buyer:
                error = 'checkout_not_found'
            elif not enabled or not shop_open or row['product_id'] != product_id or row['terms_ref'] != terms_ref:
                error = 'offer_disabled'
            elif query.get('currency') != 'XTR' or type(query.get('total_amount')) is not int or query['total_amount'] != row['amount_xtr'] or row['amount_xtr'] != amount_xtr:
                error = 'payment_mismatch'
            elif row['status'] != 'created' or not _fresh(row['created_at'],at,900):
                error = 'checkout_not_open'
            elif vendor_hold(conn) or conn.execute("""SELECT 1 FROM orders o JOIN products p ON p.id=o.product_id
                              WHERE o.status='pending' AND p.supplier='fatcat' LIMIT 1""").fetchone():
                error = 'vendor_busy'
            elif conn.execute("""SELECT 1 FROM topups t JOIN products p ON p.id=t.intent_product_id WHERE p.upstream_id IS NOT NULL AND p.supplier='fatcat' AND
                              (t.status='pending' OR (t.status='paid'
                              AND NOT EXISTS(SELECT 1 FROM orders o WHERE o.client_ref='topup:'||t.id AND o.user_id=t.user_id))) LIMIT 1""",
                              ()).fetchone():
                error = 'legacy_checkout_pending'
            else:
                product = conn.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
                funds = conn.execute("SELECT value FROM state WHERE key='upstream_balance'").fetchone()
                base = conn.execute("SELECT value FROM state WHERE key='funds_base'").fetchone()
                try:
                    observed = json.loads(base[0])['at'] if base else None
                    balance = int(funds[0]) if funds else None
                except (ValueError,TypeError,KeyError):
                    observed,balance = None,None
                if not product or not product['active'] or not product['upstream_available'] or product['upstream_id'] != row['upstream_id'] or product['price'] != row['reference_price_vnd']:
                    error = 'product_changed'
                elif not _fresh(product['synced_at'],at) or not _fresh(observed,at):
                    error = 'stale_availability'
                elif not product['upstream_stock'] or product['upstream_stock'] < 1:
                    error = 'out_of_stock'
                elif not product['upstream_cost'] or balance is None or balance < product['upstream_cost']:
                    error = 'insufficient_vendor_funds'
                else:
                    conn.execute("UPDATE stars_checkouts SET status='approved',approved_at=?,reserved_cost_vnd=? WHERE payload=?",
                                 (at.isoformat(),product['upstream_cost'],payload))
            conn.execute("INSERT INTO stars_precheckouts VALUES (?,?,?,?,?,?)",
                         (ident,request_hash,payload,int(error is None),error,at.isoformat()))
            return error is None,error

    def payment(self, user_id: int, payment: dict, paid_at: str | None) -> tuple[str | None, bool]:
        """Journal even unmatched/duplicate-charge liabilities before any network work."""
        charge = payment.get('telegram_payment_charge_id')
        if not isinstance(charge,str) or not charge:
            raise StarsError('missing_charge_id')
        payload = payment.get('invoice_payload','')
        amount = payment.get('total_amount')
        if type(amount) is not int or amount < 0 or not isinstance(payload,str):
            raise StarsError('invalid_payment_receipt')
        received = now_iso()
        with self.repo._tx() as conn:
            old = conn.execute("SELECT * FROM stars_charges WHERE charge_id=?", (charge,)).fetchone()
            if old:
                if (old['payload'],old['user_id'],old['currency'],old['amount']) != (payload,user_id,payment.get('currency',''),amount):
                    raise StarsError('charge_receipt_conflict')
                return payload if old['disposition']=='matched' else None,False
            row = conn.execute("SELECT * FROM stars_checkouts WHERE payload=?", (payload,)).fetchone()
            matched = bool(row and row['user_id']==user_id and payment.get('currency')=='XTR'
                           and amount==row['amount_xtr'] and row['charge_id'] is None and row['status']=='approved')
            reason = None if matched else ('extra_charge' if row and row['charge_id'] else 'unmatched_receipt')
            conn.execute("""INSERT INTO stars_charges(charge_id,payload,user_id,currency,amount,provider_charge_id,
                         paid_at,received_at,disposition,reason) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                         (charge,payload,user_id,payment.get('currency',''),amount,payment.get('provider_payment_charge_id'),
                          paid_at,received,'matched' if matched else 'quarantined',reason))
            if matched:
                conn.execute("UPDATE stars_checkouts SET status='paid',charge_id=?,paid_at=?,received_at=? WHERE payload=?",
                             (charge,paid_at,received,payload))
            return payload if matched else None,True

    def claim_vendor(self, payload: str) -> dict | None:
        with self.repo._tx() as conn:
            row = conn.execute("SELECT * FROM stars_checkouts WHERE payload=?", (payload,)).fetchone()
            if not row or (row['status'] not in ('paid','unknown') and not
                           (row['status']=='processing' and not _fresh(row['vendor_attempted_at'],datetime.now(timezone.utc),90))):
                return None
            # Unknown retries use the persisted request ID, never a second purchase key.
            at=now_iso()
            conn.execute("UPDATE stars_checkouts SET status='processing',vendor_started_at=COALESCE(vendor_started_at,?),vendor_attempted_at=? WHERE payload=?",
                         (at,at,payload))
            return dict(row)

    def vendor_result(self, payload: str, result) -> None:
        at = now_iso()
        with self.repo._tx() as conn:
            row = conn.execute("SELECT * FROM stars_checkouts WHERE payload=?", (payload,)).fetchone()
            if not row or row['vendor_started_at'] is None or row['vendor_completed_at'] is not None or row['status'] not in ('processing','refunded'):
                return
            already_refunded = row['status']=='refunded'
            if result.kind=='delivered':
                items = result.items
                good = len(items)==1 and isinstance(items[0],str) and bool(items[0])
                charged,refunded = result.price,result.refunded
                actual = charged - (refunded or 0) if type(charged) is int and charged>=0 and (refunded is None and good or type(refunded) is int and 0<=refunded<=charged) else None
                conn.execute("""UPDATE stars_checkouts SET status=?,vendor_completed_at=?,vendor_order_id=?,
                             vendor_charged_vnd=?,vendor_refunded_vnd=?,actual_vendor_cost_vnd=?,vendor_cost_source=?,item=?,note=? WHERE payload=?""",
                             ('refunded' if already_refunded else ('fulfilled' if good else 'refund_required'),at,result.upstream_order_id,charged,refunded,
                              actual,'provider_response' if actual is not None else None,items[0] if good else None,
                              'refunded_during_vendor_request' if already_refunded else (None if good else 'invalid_delivered_item_count'),payload))
                if good:
                    conn.execute("UPDATE products SET upstream_stock=MAX(COALESCE(upstream_stock,0)-1,0) WHERE id=? AND upstream_id=?",(row['product_id'],row['upstream_id']))
            elif result.kind=='rejected':
                conn.execute("""UPDATE stars_checkouts SET status=?,vendor_completed_at=?,
                             actual_vendor_cost_vnd=0,vendor_cost_source='provider_rejected',note=? WHERE payload=?""",
                             ('refunded' if already_refunded else 'refund_required',at,'vendor_rejected',payload))
            else:
                conn.execute("UPDATE stars_checkouts SET status=?,note='vendor_outcome_unknown' WHERE payload=?",('refunded' if already_refunded else 'unknown',payload))

    def recoverable(self) -> list[str]:
        with self.repo._read() as conn:
            cutoff=(datetime.now(timezone.utc)-timedelta(seconds=90)).isoformat()
            return [r[0] for r in conn.execute("""SELECT payload FROM stars_checkouts WHERE status IN ('paid','unknown')
                       OR (status='processing' AND julianday(vendor_attempted_at)<=julianday(?))
                       OR (status='fulfilled' AND delivery_state='not_sent') ORDER BY created_at LIMIT 1""",(cutoff,))]

    def recover_stale_fences(self) -> None:
        cutoff=(datetime.now(timezone.utc)-timedelta(seconds=90)).isoformat()
        with self.repo._read() as conn:
            stale=conn.execute("""SELECT 1 FROM stars_delivery_attempts WHERE state='sending' AND julianday(created_at)<=julianday(?)
                               UNION ALL SELECT 1 FROM stars_charges WHERE refund_state='sending' AND julianday(refund_requested_at)<=julianday(?)
                               UNION ALL SELECT 1 FROM stars_checkouts WHERE invoice_state='sending' AND julianday(created_at)<=julianday(?) LIMIT 1""",
                               (cutoff,cutoff,cutoff)).fetchone()
        if not stale:
            return
        with self.repo._tx() as conn:
            conn.execute("""UPDATE stars_checkouts SET delivery_state='unknown' WHERE delivery_state='sending' AND payload IN
                         (SELECT payload FROM stars_delivery_attempts WHERE state='sending' AND julianday(created_at)<=julianday(?))""",(cutoff,))
            conn.execute("UPDATE stars_delivery_attempts SET state='unknown',finished_at=? WHERE state='sending' AND julianday(created_at)<=julianday(?)",(now_iso(),cutoff))
            conn.execute("UPDATE stars_checkouts SET invoice_state='unknown' WHERE invoice_state='sending' AND julianday(created_at)<=julianday(?)",(cutoff,))
            conn.execute("UPDATE stars_charges SET refund_state='unknown' WHERE refund_state='sending' AND julianday(refund_requested_at)<=julianday(?)",(cutoff,))

    def recover_interrupted(self) -> None:
        """Call only at startup under the existing single-bot process lock."""
        with self.repo._tx() as conn:
            conn.execute("UPDATE stars_checkouts SET status='unknown' WHERE status='processing'")
            conn.execute("UPDATE stars_checkouts SET delivery_state='unknown' WHERE delivery_state='sending'")
            conn.execute("UPDATE stars_delivery_attempts SET state='unknown',finished_at=? WHERE state='sending'",(now_iso(),))
            conn.execute("UPDATE stars_checkouts SET invoice_state='unknown' WHERE invoice_state='sending'")
            conn.execute("UPDATE stars_charges SET refund_state='unknown' WHERE refund_state='sending'")

    def begin_delivery(self, payload: str, *, explicit: bool = False) -> tuple[dict,int] | None:
        with self.repo._tx() as conn:
            row = conn.execute("SELECT * FROM stars_checkouts WHERE payload=?",(payload,)).fetchone()
            if not row or row['status']!='fulfilled' or row['delivery_state']=='sending' or (row['delivery_state']!='not_sent' and not explicit):
                return None
            conn.execute("UPDATE stars_checkouts SET delivery_state='sending' WHERE payload=?",(payload,))
            ident = conn.execute("INSERT INTO stars_delivery_attempts(payload,created_at,state) VALUES (?,?,'sending')",(payload,now_iso())).lastrowid
            return dict(row),ident

    def finish_delivery(self, payload: str, attempt_id: int, message_id: int | None) -> None:
        confirmed = type(message_id) is int and message_id>0
        state = 'confirmed' if confirmed else 'unknown'
        at = now_iso()
        with self.repo._tx() as conn:
            conn.execute("UPDATE stars_delivery_attempts SET state=?,message_id=?,finished_at=? WHERE id=? AND payload=?",
                         (state,message_id,at,attempt_id,payload))
            conn.execute("UPDATE stars_checkouts SET delivery_state=?,message_id=?,delivered_at=CASE WHEN ? THEN ? ELSE delivered_at END WHERE payload=?",
                         (state,message_id,int(confirmed),at,payload))

    def record_refund(self, user_id: int, refund: dict, refunded_at: str | None) -> bool:
        with self.repo._tx() as conn:
            row = conn.execute("SELECT * FROM stars_charges WHERE charge_id=?",(refund.get('telegram_payment_charge_id'),)).fetchone()
            if not row or row['user_id']!=user_id or (row['payload'],row['currency'],row['amount'])!=(refund.get('invoice_payload'),refund.get('currency'),refund.get('total_amount')):
                raise StarsError('refund_receipt_mismatch')
            conn.execute("UPDATE stars_charges SET refund_state='confirmed',refunded_at=? WHERE charge_id=?",(refunded_at or now_iso(),row['charge_id']))
            # An extra-charge refund must never cancel the checkout's first legitimate payment.
            conn.execute("UPDATE stars_checkouts SET status='refunded' WHERE charge_id=?",(row['charge_id'],))
            return True

    def begin_refund(self, charge_id: str, authorization_ref: str) -> dict | None:
        if not authorization_ref.strip():
            raise StarsError('refund_authorization_required')
        with self.repo._tx() as conn:
            row = conn.execute("SELECT * FROM stars_charges WHERE charge_id=?",(charge_id,)).fetchone()
            if not row or row['currency']!='XTR' or row['refund_state']!='not_requested':
                return None
            checkout = conn.execute("SELECT status FROM stars_checkouts WHERE charge_id=?",(charge_id,)).fetchone()
            if row['disposition']=='matched' and (not checkout or checkout['status']!='refund_required'):
                raise StarsError('vendor_outcome_not_refundable')
            conn.execute("UPDATE stars_charges SET refund_state='sending',refund_authorization_ref=?,refund_requested_at=? WHERE charge_id=?",(authorization_ref,now_iso(),charge_id))
            return dict(row)

    def finish_refund(self, charge_id: str, confirmed: bool) -> None:
        with self.repo._tx() as conn:
            conn.execute("UPDATE stars_charges SET refund_state=?,refunded_at=? WHERE charge_id=? AND refund_state='sending'",
                         ('confirmed' if confirmed else 'unknown',now_iso() if confirmed else None,charge_id))
            if confirmed:
                conn.execute("UPDATE stars_checkouts SET status='refunded' WHERE charge_id=?",(charge_id,))

    def list_own(self, user_id: int) -> list[dict]:
        with self.repo._read() as conn:
            return [dict(row) for row in conn.execute("SELECT payload,product_name,amount_xtr,status FROM stars_checkouts WHERE user_id=? AND charge_id IS NOT NULL ORDER BY received_at DESC LIMIT 10",(user_id,))]

    def expire_stale_unpaid(self, now: datetime | None = None) -> list[dict]:
        """Nhả đơn ``approved`` chưa có tiền sau ``UNPAID_AUTO_RELEASE``. Trả các đơn vừa nhả để báo admin."""
        at = as_utc(now) if now is not None else datetime.now(timezone.utc)
        cutoff = (at - UNPAID_AUTO_RELEASE).isoformat()
        with self.repo._tx() as conn:
            rows = [dict(r) for r in conn.execute(
                """SELECT * FROM stars_checkouts c WHERE status='approved' AND charge_id IS NULL
                   AND approved_at IS NOT NULL AND julianday(approved_at)<=julianday(?)
                   AND NOT EXISTS(SELECT 1 FROM stars_charges s WHERE s.payload=c.payload)""", (cutoff,))]
            for row in rows:
                conn.execute("INSERT OR IGNORE INTO stars_operator_reviews(payload,kind,proof_ref,recorded_at) VALUES (?,?,?,?)",
                             (row['payload'],'auto_expired_unpaid','auto:no-payment-24h:'+row['payload'],at.isoformat()))
                conn.execute("UPDATE stars_checkouts SET status='expired_unpaid',note='auto_no_payment_24h' WHERE payload=? AND status='approved'",
                             (row['payload'],))
        return rows

    def release_verified_unpaid(self, payload: str, proof_ref: str) -> None:
        """Owner review of Telegram transactions is required; a timeout alone is not proof."""
        if not proof_ref.strip():
            raise StarsError('operator_proof_required')
        with self.repo._tx() as conn:
            row=conn.execute("SELECT * FROM stars_checkouts WHERE payload=?",(payload,)).fetchone()
            if not row or row['status']!='approved' or row['charge_id'] is not None or _fresh(row['approved_at'],datetime.now(timezone.utc),1800):
                raise StarsError('checkout_not_releasable')
            if conn.execute("SELECT 1 FROM stars_charges WHERE payload=?",(payload,)).fetchone():
                raise StarsError('payment_liability_exists')
            conn.execute("INSERT INTO stars_operator_reviews(payload,kind,proof_ref,recorded_at) VALUES (?,'verified_unpaid',?,?)",(payload,proof_ref,now_iso()))
            conn.execute("UPDATE stars_checkouts SET status='expired_unpaid',note='owner_verified_unpaid' WHERE payload=?",(payload,))

    def record_verified_vendor_cost(self, payload: str, charged_vnd: int, refunded_vnd: int, proof_ref: str) -> None:
        if type(charged_vnd) is not int or type(refunded_vnd) is not int or not 0<=refunded_vnd<=charged_vnd or not proof_ref.strip():
            raise StarsError('invalid_vendor_cost_proof')
        with self.repo._tx() as conn:
            row=conn.execute("SELECT * FROM stars_checkouts WHERE payload=?",(payload,)).fetchone()
            if not row or row['vendor_started_at'] is None or row['status'] not in ('fulfilled','refund_required','refunded') or row['actual_vendor_cost_vnd'] is not None:
                raise StarsError('cost_not_open_for_review')
            conn.execute("INSERT INTO stars_operator_reviews(payload,kind,proof_ref,recorded_at) VALUES (?,'verified_vendor_cost',?,?)",(payload,proof_ref,now_iso()))
            conn.execute("UPDATE stars_checkouts SET vendor_charged_vnd=?,vendor_refunded_vnd=?,actual_vendor_cost_vnd=?,vendor_cost_source=?,vendor_completed_at=COALESCE(vendor_completed_at,?) WHERE payload=?",
                         (charged_vnd,refunded_vnd,charged_vnd-refunded_vnd,'owner_verified:'+proof_ref,now_iso(),payload))

    def add_vnd_evidence(self, payload: str, *, net_settled_proceeds_vnd: int, additional_fees_vnd: int,
                         outstanding_liability_vnd: int, direct_cost_vnd: int, proof_ref: str) -> None:
        """Operator evidence only; net proceeds already include any deducted fees/refunds."""
        values=(net_settled_proceeds_vnd,additional_fees_vnd,outstanding_liability_vnd,direct_cost_vnd)
        if any(type(x) is not int or x<0 for x in values) or not proof_ref.strip():
            raise StarsError('incomplete_vnd_evidence')
        with self.repo._tx() as conn:
            conn.execute("""INSERT INTO stars_vnd_evidence(payload,net_settled_proceeds_vnd,additional_fees_vnd,
                         outstanding_liability_vnd,direct_cost_vnd,proof_ref,recorded_at) VALUES (?,?,?,?,?,?,?)""",
                         (payload,*values,proof_ref,now_iso()))

    def contribution(self, payload: str) -> int | None:
        with self.repo._read() as conn:
            row = conn.execute("""SELECT c.*,e.net_settled_proceeds_vnd,e.additional_fees_vnd,e.outstanding_liability_vnd,
                              e.direct_cost_vnd FROM stars_checkouts c LEFT JOIN stars_vnd_evidence e ON e.id=(
                              SELECT MAX(id) FROM stars_vnd_evidence WHERE payload=c.payload) WHERE c.payload=?""",(payload,)).fetchone()
            if not row or row['paid_at'] is None or row['delivery_state']!='confirmed' or row['actual_vendor_cost_vnd'] is None or row['net_settled_proceeds_vnd'] is None:
                return None
            if conn.execute("SELECT 1 FROM stars_charges WHERE payload=? AND ((disposition='quarantined' AND refund_state!='confirmed') OR (disposition='matched' AND refund_state!='not_requested')) LIMIT 1",(payload,)).fetchone():
                return None
            return row['net_settled_proceeds_vnd']-row['actual_vendor_cost_vnd']-row['additional_fees_vnd']-row['outstanding_liability_vnd']-row['direct_cost_vnd']

"""PLAN-195: isolated money, concurrency, crash recovery and payment receipts."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from store_bot.bot import StoreBot, run_forever
from store_bot.config import ConfigError, Settings, load_settings
from store_bot.db import StoreError, StoreRepository
from store_bot.fulfill import Fulfiller
from store_bot.stars_ledger import StarsError, now_iso, observe_vendor_balance, vendor_hold
from store_bot.telegram_api import TelegramApi
from store_bot.upstream import BuyResult, DELIVERED, PENDING, REJECTED


class Queue:
    def __init__(self):
        self.jobs = []

    def submit(self, fn, *args):
        self.jobs.append((fn,args))

    def run(self):
        while self.jobs:
            fn,args = self.jobs.pop(0)
            fn(*args)


class Telegram:
    def __init__(self):
        self.messages = []
        self.invoices = []
        self.answers = []
        self.refunds = []
        self.delivery_timeout = False
        self.refund_timeout = False

    def send_message(self, chat_id, text, markup=None, **kwargs):
        self.messages.append((chat_id,text,markup))
        return None if self.delivery_timeout else len(self.messages)+100

    def edit_message_text(self, chat_id, message_id, text, markup=None):
        self.messages.append((chat_id,text,markup))
        return True

    def send_invoice(self, *args):
        self.invoices.append(args)
        return len(self.invoices)+500

    def answer_pre_checkout(self, *args):
        self.answers.append(args)
        return True

    def answer_callback(self, *args):
        return None

    def send_document_receipt(self, *args):
        self.messages.append(args)
        return None if self.delivery_timeout else len(self.messages)+100

    def refund_star_payment(self, *args):
        self.refunds.append(args)
        if self.refund_timeout:
            raise TimeoutError('unknown')
        return True


class Vendor:
    def __init__(self):
        self.calls = []
        self.results = []
        self.funds = 10000

    def balance(self):
        return self.funds

    def buy(self, product_id, quantity, request_id):
        self.calls.append((product_id,quantity,request_id))
        result = self.results.pop(0) if self.results else BuyResult(DELIVERED,['private-item'],'vendor-order',1000,200)
        if isinstance(result,Exception):
            raise result
        return result


@pytest.fixture
def env(tmp_path):
    repo = StoreRepository(str(tmp_path/'store.sqlite'))
    repo.migrate()
    repo.touch_user(1,'admin','Admin')
    repo.touch_user(2,'buyer','Buyer')
    repo.touch_user(3,'other','Other')
    repo.adjust_balance(2,5000,'fixture','admin')
    repo.adjust_balance(3,5000,'fixture','admin')
    repo.sync_upstream([
        {'id':101,'name':'Verified pilot','price_vnd':1000,'stock':3,'max_quantity':10},
        {'id':102,'name':'Other VND product','price_vnd':1000,'stock':3,'max_quantity':10},
    ],lambda cost,upstream_id:1500)
    product = repo.list_products()[0]
    other = repo.list_products()[1]
    repo.set_state('upstream_balance','10000')
    repo.set_state('funds_base',json.dumps({'balance':10000,'at':now_iso()}))
    tg,client,queue = Telegram(),Vendor(),Queue()
    settings = Settings('test-token',frozenset({1}),db_path=repo.path,stars_enabled=True,
                        stars_product_id=product.id,stars_price_xtr=200,stars_terms_ref='verified:terms-v1')
    bot = StoreBot(settings,repo,tg,'test_bot',Fulfiller(repo,client),queue)
    return SimpleNamespace(repo=repo,bot=bot,tg=tg,client=client,queue=queue,product=product,other=other,
                           ledger=bot.stars.ledger)


def checkout(e, user=2):
    return e.ledger.create(user,e.product.id,200,'verified:terms-v1')


def query(row, ident='q1', **changes):
    result = {'id':ident,'from':{'id':row['user_id']},'invoice_payload':row['payload'],
              'currency':'XTR','total_amount':row['amount_xtr']}
    result.update(changes)
    return result


def approve(e,row,ident='q1'):
    e.bot.handle_update({'pre_checkout_query':query(row,ident)})
    assert e.tg.answers[-1][1] is True


def paid(row, charge='charge1', **changes):
    receipt={'currency':'XTR','total_amount':row['amount_xtr'],'invoice_payload':row['payload'],
             'telegram_payment_charge_id':charge,'provider_payment_charge_id':''}
    receipt.update(changes)
    return {'message':{'chat':{'id':row['user_id'],'type':'private'},'from':{'id':row['user_id']},
                       'date':int(datetime.now(timezone.utc).timestamp()),'successful_payment':receipt}}


def legacy_snapshot(e):
    with e.repo._read() as conn:
        return {table:[tuple(row) for row in conn.execute('SELECT * FROM '+table+' ORDER BY 1')]
                for table in ('users','orders','ledger','topups','stock_items','order_items')}


def test_default_off_and_no_guessed_xtr_quote():
    settings=load_settings({'STORE_BOT_TOKEN':'x','STORE_ADMIN_IDS':'1'})
    assert not settings.stars_enabled and settings.stars_price_xtr is None and settings.stars_product_id is None
    with pytest.raises(ConfigError):
        load_settings({'STORE_BOT_TOKEN':'x','STORE_ADMIN_IDS':'1','STORE_STARS_ENABLED':'true'})


@pytest.mark.parametrize('key,value',[('STORE_STARS_ENABLED','maybe'),('STORE_STARS_PRICE_XTR','-1'),
                                     ('STORE_STARS_PRODUCT_ID','0')])
def test_invalid_config_fails_closed(key,value):
    with pytest.raises(ConfigError):
        load_settings({'STORE_BOT_TOKEN':'x','STORE_ADMIN_IDS':'1',key:value})


def test_native_invoice_does_not_debit_or_purchase(env):
    before=legacy_snapshot(env)
    env.bot.stars.invoice(2,env.product.id)
    assert not env.tg.invoices
    token=env.tg.messages[-1][2]['inline_keyboard'][0][0]['callback_data'].split(':')[2]
    env.bot.stars.invoice(2,env.product.id,consent=token)
    assert len(env.tg.invoices)==1 and env.tg.invoices[0][-1]==200
    assert env.client.calls==[] and legacy_snapshot(env)==before
    row=env.ledger.get(env.tg.invoices[0][3])
    assert row['invoice_state']=='confirmed' and row['invoice_message_id']
    env.bot.settings=replace(env.bot.settings,stars_enabled=False)
    env.bot.stars.invoice(2,env.product.id)
    assert len(env.tg.invoices)==1


def stars_callback(e, data, user_id=2, chat_id=None):
    e.bot.handle_update({'callback_query':{'id':'cb','from':{'id':user_id},'data':data,
                         'message':{'chat':{'id':user_id if chat_id is None else chat_id,'type':'private'},'message_id':10}}})


def consent_button(e):
    return e.tg.messages[-1][2]['inline_keyboard'][0][0]['callback_data']


def test_stars_callback_displays_terms_before_explicit_agreement(env):
    stars_callback(env,f'xbuy:{env.product.id}')
    assert not env.tg.invoices and not env.client.calls
    text=env.tg.messages[-1][1]
    assert '200 Stars' in text and 'verified:terms-v1' in text and '/paysupport' in text
    assert 'Shop chịu trách nhiệm' in text and 'Telegram Support không xử lý' in text
    callback=consent_button(env)
    assert callback.startswith(f'xagree:{env.product.id}:') and len(callback.encode())<=64
    stars_callback(env,callback)
    assert len(env.tg.invoices)==1 and not env.client.calls
    payload=env.tg.invoices[0][3]
    agreement=json.loads(env.repo.get_state('stars_agreement:'+payload))
    assert agreement['amount_xtr']==200 and agreement['agreed_at'] and len(agreement['quote_hash'])==64
    assert env.repo.get_user(2).balance==5000 and not env.repo.list_orders(2)
    stars_callback(env,callback)
    assert len(env.tg.invoices)==1  # Consumed agreement cannot send a second invoice.


@pytest.mark.parametrize('invalid',[None,'','tampered'])
def test_missing_or_tampered_consent_redisplays_terms_without_invoice(env,invalid):
    env.bot.stars.show_terms(2,env.product.id)
    old=consent_button(env)
    env.bot.stars.invoice(2,env.product.id,consent=invalid)
    assert not env.tg.invoices and consent_button(env)!=old
    with env.repo._read() as conn:
        assert conn.execute('SELECT COUNT(*) FROM stars_checkouts').fetchone()[0]==0


@pytest.mark.parametrize('change',['price','terms','name','upstream','reference_price'])
def test_consent_rejects_changed_price_terms_or_product_identity(env,change):
    env.bot.stars.show_terms(2,env.product.id)
    old=consent_button(env)
    if change=='price':
        env.bot.settings=replace(env.bot.settings,stars_price_xtr=201)
    elif change=='terms':
        env.bot.settings=replace(env.bot.settings,stars_terms_ref='verified:terms-v2')
    else:
        column,value={'name':('name','Updated pilot'),'upstream':('upstream_id',303),
                      'reference_price':('price',1600)}[change]
        with env.repo._tx() as conn:
            conn.execute(f'UPDATE products SET {column}=? WHERE id=?',(value,env.product.id))
    stars_callback(env,old)
    assert not env.tg.invoices and consent_button(env)!=old
    text=env.tg.messages[-1][1]
    assert str(env.bot.settings.stars_price_xtr)+' Stars' in text
    assert env.bot.settings.stars_terms_ref in text
    if change=='name':
        assert 'Updated pilot' in text


def test_consent_is_buyer_and_selected_product_bound(env):
    env.bot.stars.show_terms(2,env.product.id)
    old=consent_button(env)
    stars_callback(env,old,user_id=3)
    assert not env.tg.invoices
    env.bot.settings=replace(env.bot.settings,stars_product_id=env.other.id)
    stars_callback(env,old.replace(f':{env.product.id}:',f':{env.other.id}:'))
    assert not env.tg.invoices
    assert consent_button(env).startswith(f'xagree:{env.other.id}:')


def test_expired_consent_and_group_callbacks_cannot_send_invoice(env):
    env.bot.stars.show_terms(2,env.product.id)
    old=consent_button(env)
    key='stars_consent:2'
    record=json.loads(env.repo.get_state(key))
    record['shown_at']=(datetime.now(timezone.utc)-timedelta(seconds=901)).isoformat()
    env.repo.set_state(key,json.dumps(record))
    stars_callback(env,old)
    assert not env.tg.invoices and consent_button(env)!=old
    fresh=consent_button(env)
    stars_callback(env,fresh,chat_id=-100)
    assert not env.tg.invoices
    stars_callback(env,fresh)
    assert len(env.tg.invoices)==1


def test_product_changed_between_consent_and_checkout_needs_new_agreement(env,monkeypatch):
    env.bot.stars.show_terms(2,env.product.id)
    token=consent_button(env).split(':')[2]
    create=env.ledger.create
    def changed(*args):
        with env.repo._tx() as conn:
            conn.execute("UPDATE products SET name='Changed during checkout' WHERE id=?",(env.product.id,))
        return create(*args)
    monkeypatch.setattr(env.ledger,'create',changed)
    env.bot.stars.invoice(2,env.product.id,consent=token)
    assert not env.tg.invoices and 'Changed during checkout' in env.tg.messages[-1][1]


@pytest.mark.parametrize('command',['/paysupport','/paysupport@test_bot'])
def test_paysupport_uses_existing_support_with_stars_off_and_no_money_effects(env,command):
    env.bot.settings=replace(env.bot.settings,stars_enabled=False)
    env.bot._set_await(2,'qty',pid=env.product.id)
    before=legacy_snapshot(env)
    env.bot.handle_update({'message':{'chat':{'id':2,'type':'private'},'from':{'id':2},'text':command}})
    assert 'Hỗ trợ khách hàng' in env.tg.messages[-1][1] and '@admin' in env.tg.messages[-1][1]
    assert env.bot._await(2) is None
    after=legacy_snapshot(env)
    assert {k:v for k,v in after.items() if k!='users'}=={k:v for k,v in before.items() if k!='users'}
    assert env.repo.get_user(2).balance==5000 and not env.tg.refunds and not env.tg.invoices and not env.client.calls


@pytest.mark.parametrize('changes',[
    {'currency':'VND'},{'total_amount':199},{'total_amount':True},{'from':{'id':3}},
    {'invoice_payload':'not-a-checkout'},
])
def test_tampered_precheckout_never_reserves_or_buys(env,changes):
    row=checkout(env)
    env.bot.handle_update({'pre_checkout_query':query(row,**changes)})
    assert env.tg.answers[-1][1] is False and env.client.calls==[]
    with env.repo._read() as conn:
        assert not vendor_hold(conn)


@pytest.mark.parametrize('change',["UPDATE products SET upstream_stock=0",
                                  "UPDATE products SET upstream_cost=20000",
                                  "UPDATE products SET upstream_id=999 WHERE upstream_id=101",
                                  "UPDATE products SET active=0",
                                  "UPDATE products SET price=9999",
                                  "UPDATE products SET synced_at='2000-01-01T00:00:00+00:00'"])
def test_availability_changes_fail_before_payment(env,change):
    row=checkout(env)
    with env.repo._tx() as conn:
        conn.execute(change)
    env.bot.handle_update({'pre_checkout_query':query(row)})
    assert env.tg.answers[-1][1] is False and not env.client.calls


def test_stale_funds_and_closed_shop_reject(env):
    row=checkout(env)
    env.repo.set_state('funds_base',json.dumps({'balance':10000,'at':'2000-01-01T00:00:00+00:00'}))
    env.bot.handle_update({'pre_checkout_query':query(row)})
    assert env.tg.answers[-1][1] is False
    ok,error=env.ledger.precheckout(query(row,'q2'),enabled=True,product_id=env.product.id,
                                  amount_xtr=200,terms_ref='verified:terms-v1',shop_open=False)
    assert not ok and error=='offer_disabled'


def test_atomic_reservation_duplicate_and_vnd_purchase_guard(env):
    row=checkout(env)
    approve(env,row)
    approve(env,row)  # same query replays its durable decision
    assert not env.client.calls and len(env.ledger.list_own(2))==0
    env.repo.set_state('upstream_balance','10000')  # a provider sync cannot clear the hold
    with pytest.raises(StoreError,match='vendor_reserved'):
        env.repo.buy(2,env.other.id,1,'vnd-after-stars')
    assert env.repo.get_user(2).balance==5000 and env.repo.release_waiting()==[]


def test_pending_vnd_order_blocks_stars_precheckout(env):
    env.repo.buy(2,env.other.id,1,'existing-vnd')
    row=checkout(env)
    env.bot.handle_update({'pre_checkout_query':query(row)})
    assert env.tg.answers[-1][1] is False


def test_concurrent_precheckouts_only_one_approval(env):
    rows=[checkout(env,2),checkout(env,3)]
    barrier=threading.Barrier(2)
    results=[]
    def run(i):
        barrier.wait()
        results.append(env.ledger.precheckout(query(rows[i],f'qc{i}'),enabled=True,
                       product_id=env.product.id,amount_xtr=200,terms_ref='verified:terms-v1',shop_open=True))
    threads=[threading.Thread(target=run,args=(i,)) for i in range(2)]
    for thread in threads:thread.start()
    for thread in threads:thread.join()
    assert len(results)==2 and sum(x[0] for x in results)==1


def test_payment_is_durable_before_executor_and_duplicate_is_one_purchase(env):
    row=checkout(env);approve(env,row)
    before=legacy_snapshot(env)
    env.bot.handle_update(paid(row))
    assert env.ledger.get(row['payload'])['status']=='paid' and not env.client.calls
    env.bot.handle_update(paid(row))
    env.queue.run()
    current=env.ledger.get(row['payload'])
    assert len(env.client.calls)==1 and env.client.calls[0][1]==1
    assert current['paid_at'] and current['received_at'] and current['vendor_completed_at']
    assert current['delivery_state']=='confirmed' and current['delivered_at'] and current['message_id']
    # touch_user legitimately refreshes last_seen metadata, but money tables stay unchanged.
    after=legacy_snapshot(env)
    for table in ('orders','ledger','topups','stock_items','order_items'):
        assert before[table]==after[table]
    assert env.repo.get_user(2).balance==5000 and env.ledger.contribution(row['payload']) is None


def test_extra_charge_is_liability_not_a_second_order(env):
    row=checkout(env);approve(env,row)
    env.bot.handle_update(paid(row))
    env.bot.handle_update(paid(row,'charge2'))
    with env.repo._read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM stars_charges").fetchone()[0]==2
        assert conn.execute("SELECT disposition FROM stars_charges WHERE charge_id='charge2'").fetchone()[0]=='quarantined'
    env.queue.run()
    assert len(env.client.calls)==1


def test_paid_receipt_survives_flag_off_and_product_hidden(env):
    row=checkout(env);approve(env,row)
    env.bot.settings=replace(env.bot.settings,stars_enabled=False)
    with env.repo._tx() as conn:conn.execute('UPDATE products SET active=0')
    env.bot.handle_update(paid(row))
    env.queue.run()
    assert env.ledger.get(row['payload'])['delivery_state']=='confirmed' and len(env.client.calls)==1


def test_unknown_payment_persisted_without_fulfillment(env):
    row=checkout(env)
    env.bot.handle_update(paid(row,invoice_payload='unknown'))
    with env.repo._read() as conn:
        assert conn.execute("SELECT disposition FROM stars_charges").fetchone()[0]=='quarantined'
    env.queue.run()
    assert not env.client.calls


def test_crash_after_paid_commit_recovers_without_executor(env):
    row=checkout(env);approve(env,row)
    env.bot.handle_update(paid(row))
    env.queue.jobs.clear()  # process lost the in-memory work item
    env.bot.stars.recover()
    assert len(env.client.calls)==1 and env.ledger.get(row['payload'])['delivery_state']=='confirmed'


def test_vendor_timeout_and_restart_reuse_same_request_id(env):
    row=checkout(env);approve(env,row)
    env.client.results=[BuyResult(PENDING,status_code=202),BuyResult(DELIVERED,['item'],'v1',1000,200)]
    env.bot.handle_update(paid(row));env.queue.run()
    assert env.ledger.get(row['payload'])['status']=='unknown'
    env.bot.stars.recover()
    assert len(env.client.calls)==2 and env.client.calls[0][2]==env.client.calls[1][2]
    assert env.ledger.get(row['payload'])['delivery_state']=='confirmed'


def test_crash_during_vendor_call_recovers_with_stable_key(env):
    row=checkout(env);approve(env,row)
    env.ledger.payment(2,paid(row)['message']['successful_payment'],now_iso())
    claimed=env.ledger.claim_vendor(row['payload'])
    assert claimed
    env.ledger.recover_interrupted()
    env.bot.stars.recover()
    assert env.client.calls[0][2]==row['vendor_request_id']


def test_delivery_timeout_is_unknown_and_requires_explicit_own_retrieval(env):
    row=checkout(env);approve(env,row)
    env.tg.delivery_timeout=True
    env.bot.handle_update(paid(row));env.queue.run()
    assert env.ledger.get(row['payload'])['delivery_state']=='unknown'
    sent=len(env.tg.messages)
    env.bot.stars.recover()
    assert len(env.tg.messages)==sent and len(env.client.calls)==1
    env.tg.delivery_timeout=False
    env.bot.stars.own_order(3,row['payload'])
    assert 'private-item' not in env.tg.messages[-1][1]
    env.bot.stars.own_order(2,row['payload'])
    assert env.ledger.get(row['payload'])['delivery_state']=='confirmed' and len(env.client.calls)==1


def test_vendor_rejection_never_refunds_vnd_or_automatically_calls_refund(env):
    row=checkout(env);approve(env,row)
    env.client.results=[BuyResult(REJECTED,status_code=402)]
    before=legacy_snapshot(env)
    env.bot.handle_update(paid(row));env.queue.run()
    assert env.ledger.get(row['payload'])['status']=='refund_required'
    assert not env.tg.refunds and env.repo.get_user(2).balance==5000
    assert legacy_snapshot(env)['ledger']==before['ledger']
    assert env.bot.stars.refund_authorized('charge1','owner:approved-test')
    assert env.ledger.get(row['payload'])['status']=='refunded'
    assert not env.bot.stars.refund_authorized('charge1','owner:approved-test')
    assert len(env.tg.refunds)==1


def test_refund_timeout_is_durable_unknown_and_not_retried(env):
    row=checkout(env);approve(env,row)
    env.client.results=[BuyResult(REJECTED,status_code=400)]
    env.bot.handle_update(paid(row));env.queue.run()
    env.tg.refund_timeout=True
    with pytest.raises(TimeoutError):env.bot.stars.refund_authorized('charge1','owner:test')
    assert not env.bot.stars.refund_authorized('charge1','owner:test-again')
    with env.repo._read() as conn:
        assert conn.execute('SELECT refund_state FROM stars_charges').fetchone()[0]=='unknown'
    receipt=dict(paid(row)['message']['successful_payment'])
    env.bot.handle_update({'message':{'chat':{'id':2,'type':'private'},'from':{'id':2},'refunded_payment':receipt}})
    assert env.ledger.get(row['payload'])['status']=='refunded' and env.repo.get_user(2).balance==5000


def test_stars_vendor_spend_reconciles_once_without_phantom_capital(env):
    row=checkout(env);approve(env,row)
    env.repo.reconcile_funds(10000,datetime.now(timezone.utc))
    env.bot.handle_update(paid(row));env.queue.run()
    at=datetime.now(timezone.utc)+timedelta(seconds=1)
    assert env.repo.reconcile_funds(9000,at) is None
    assert env.repo.reconcile_funds(9000,at+timedelta(seconds=1)) is None
    assert env.ledger.get(row['payload'])['funds_reconciled']==1
    assert env.repo.auto_capital_after(0)==[]


def test_missing_actual_cost_freezes_capital_and_contribution(env):
    row=checkout(env);approve(env,row)
    env.client.results=[BuyResult(DELIVERED,['item'],'v1',None,200)]
    env.bot.handle_update(paid(row));env.queue.run()
    env.repo.reconcile_funds(9000,datetime.now(timezone.utc)+timedelta(seconds=1))
    assert env.ledger.get(row['payload'])['actual_vendor_cost_vnd'] is None
    assert env.ledger.get(row['payload'])['funds_reconciled']==0
    assert env.ledger.contribution(row['payload']) is None and env.repo.auto_capital_after(0)==[]


def test_balance_get_started_before_charge_cannot_release_hold(env):
    row=checkout(env);approve(env,row)
    old_snapshot_start=datetime.now(timezone.utc)
    env.bot.handle_update(paid(row));env.queue.run()
    assert env.repo.reconcile_funds(10000,old_snapshot_start) is None
    assert env.ledger.get(row['payload'])['funds_reconciled']==0
    assert env.repo.auto_capital_after(0)==[]
    env.repo.reconcile_funds(9000,datetime.now(timezone.utc)+timedelta(seconds=1))
    assert env.ledger.get(row['payload'])['funds_reconciled']==1


def test_naive_observed_at_does_not_crash_or_overwrite_a_newer_balance(env):
    env.repo.set_state("upstream_balance", "10000")
    env.repo.set_state("upstream_balance_observed_at", "2026-12-03T05:00:00")
    older = datetime(2026, 12, 3, 4, 0, tzinfo=timezone.utc)
    assert observe_vendor_balance(env.repo, 1, older) is False
    assert env.repo.get_state("upstream_balance") == "10000"
    newer = datetime(2026, 12, 3, 5, 1, tzinfo=timezone.utc)
    assert observe_vendor_balance(env.repo, 9000, newer) is True
    assert env.repo.get_state("upstream_balance") == "9000"


def test_older_balance_get_does_not_overwrite_newer_observation(env):
    old=datetime.now(timezone.utc)-timedelta(seconds=1)
    fresh=datetime.now(timezone.utc)
    assert observe_vendor_balance(env.repo,9000,fresh)
    assert not observe_vendor_balance(env.repo,10000,old)
    assert env.repo.get_state('upstream_balance')=='9000'


def test_contribution_requires_explicit_settlement_and_cost_evidence(env):
    row=checkout(env);approve(env,row)
    env.bot.handle_update(paid(row));env.queue.run()
    assert env.ledger.contribution(row['payload']) is None
    env.ledger.add_vnd_evidence(row['payload'],net_settled_proceeds_vnd=2000,additional_fees_vnd=10,
                              outstanding_liability_vnd=20,direct_cost_vnd=30,proof_ref='actual:test-bank-settlement')
    assert env.ledger.contribution(row['payload'])==940
    with pytest.raises(StarsError):
        env.ledger.add_vnd_evidence(row['payload'],net_settled_proceeds_vnd=2000,additional_fees_vnd=0,
                                  outstanding_liability_vnd=0,direct_cost_vnd=0,proof_ref='')


def test_additive_migration_twice_preserves_vnd_data(env):
    before=legacy_snapshot(env)
    env.repo.migrate();env.repo.migrate()
    assert legacy_snapshot(env)==before


def test_selected_sku_stale_vnd_callbacks_cannot_charge_wallet(env):
    env.bot.pay_by_qr(2,None,env.repo.get_user(2),env.product.id,1)
    result=env.bot.buy_and_deliver(2,None,env.repo.get_user(2),env.product.id,1,'stale-vnd')
    assert result[1] is True and env.repo.get_user(2).balance==5000
    with env.repo._read() as conn:
        assert conn.execute('SELECT COUNT(*) FROM topups').fetchone()[0]==0
        assert conn.execute('SELECT COUNT(*) FROM orders').fetchone()[0]==0


def test_native_api_contract_and_precheckout_timeout(monkeypatch):
    api=TelegramApi('never-used-token')
    calls=[]
    def call(method,**kwargs):
        calls.append((method,kwargs))
        return {'message_id':10} if method=='sendInvoice' else True
    monkeypatch.setattr(api,'_call',call)
    assert api.send_invoice(2,'Item','Terms','sx_payload',200)==10
    body=calls[0][1]['json']
    assert body['currency']=='XTR' and body['provider_token']==''
    assert body['prices']==[{'label':'Item','amount':200}] and body['start_parameter']
    api.answer_pre_checkout('q',True)
    assert calls[-1][1]['timeout']==5


def test_payment_persistence_failure_keeps_offset_and_stops_batch(env,monkeypatch):
    row=checkout(env);approve(env,row)
    first=paid(row);first['update_id']=40
    seen=[]
    class StopPolling(BaseException):pass
    class Polling:
        def get_updates(self,offset):
            seen.append(offset)
            if len(seen)>1:raise StopPolling()
            return [first,{'update_id':41,'message':{'text':'must-not-process'}}]
    handled=[]
    def broken(update):
        handled.append(update['update_id'])
        raise sqlite3.OperationalError('disk full')
    monkeypatch.setattr(env.bot,'handle_update',broken)
    monkeypatch.setattr('store_bot.bot.time.sleep',lambda _:None)
    with pytest.raises(StopPolling):run_forever(env.bot,env.repo,Polling())
    assert seen==[0,0] and handled==[40] and env.repo.get_state('tg_offset') is None


def test_precheckout_storage_lock_rejects_within_deadline(env):
    row=checkout(env)
    lock=sqlite3.connect(env.repo.path,isolation_level=None)
    lock.execute('BEGIN IMMEDIATE')
    started=time.monotonic()
    try:
        env.bot.stars.precheckout(query(row))
    finally:
        lock.rollback();lock.close()
    assert time.monotonic()-started<2.5 and env.tg.answers[-1][1] is False
    assert env.ledger.get(row['payload'])['status']=='created'


def test_refund_racing_vendor_completion_preserves_cost_without_delivery(env):
    row=checkout(env);approve(env,row)
    env.ledger.payment(2,paid(row)['message']['successful_payment'],now_iso())
    env.ledger.claim_vendor(row['payload'])
    env.ledger.record_refund(2,paid(row)['message']['successful_payment'],now_iso())
    env.ledger.vendor_result(row['payload'],BuyResult(DELIVERED,['sensitive-item'],'real-vendor-id',1000,200))
    current=env.ledger.get(row['payload'])
    assert current['status']=='refunded' and current['actual_vendor_cost_vnd']==1000
    assert current['vendor_order_id']=='real-vendor-id' and current['item']=='sensitive-item'
    env.bot.stars.recover()
    assert not env.tg.messages and not env.client.calls
    env.repo.reconcile_funds(9000,datetime.now(timezone.utc))
    assert env.repo.auto_capital_after(0)==[] and env.ledger.get(row['payload'])['funds_reconciled']==1


def test_verified_unpaid_release_retains_late_payment_as_liability(env):
    row=checkout(env);approve(env,row)
    with pytest.raises(StarsError):env.ledger.release_verified_unpaid(row['payload'],'owner:too-soon')
    with env.repo._tx() as conn:
        conn.execute('UPDATE stars_checkouts SET approved_at=?',((datetime.now(timezone.utc)-timedelta(hours=1)).isoformat(),))
    with pytest.raises(StarsError):env.ledger.release_verified_unpaid(row['payload'],'')
    env.ledger.release_verified_unpaid(row['payload'],'owner:telegram-transactions-unpaid')
    with env.repo._read() as conn:assert not vendor_hold(conn)
    env.bot.handle_update(paid(row))
    with env.repo._read() as conn:
        assert conn.execute('SELECT disposition FROM stars_charges').fetchone()[0]=='quarantined'
    env.queue.run()
    assert not env.client.calls


def test_missing_cost_owner_proof_then_fresh_observation_releases_hold(env):
    row=checkout(env);approve(env,row)
    env.client.results=[BuyResult(DELIVERED,['item'],'v1',None,200)]
    env.bot.handle_update(paid(row));env.queue.run()
    with pytest.raises(StarsError):env.ledger.record_verified_vendor_cost(row['payload'],1000,0,'')
    env.ledger.record_verified_vendor_cost(row['payload'],1000,0,'owner:vendor-charge-receipt')
    with env.repo._read() as conn:assert vendor_hold(conn)
    env.repo.reconcile_funds(9000,datetime.now(timezone.utc))
    with env.repo._read() as conn:assert not vendor_hold(conn)
    assert env.repo.auto_capital_after(0)==[]


def test_legacy_paid_qr_obligation_can_finish_after_stars_enable(env):
    env.bot.settings=replace(env.bot.settings,stars_enabled=False)
    topup=env.repo.create_topup(2,1500,env.product.id,1,1500)
    env.repo.confirm_topup(topup.id,'fixture',credited=1500)
    env.bot.settings=replace(env.bot.settings,stars_enabled=True)
    result=env.bot.buy_and_deliver(2,None,env.repo.get_user(2),env.product.id,1,f'topup:{topup.id}',1500)
    assert result[1] is False and len(env.queue.jobs)==1
    assert env.repo.get_user(2).balance==5000
    with env.repo._read() as conn:assert conn.execute('SELECT COUNT(*) FROM orders').fetchone()[0]==1


def test_legacy_pending_qr_defers_new_stars_approval(env):
    env.repo.create_topup(2,1500,env.product.id,1,1500)
    row=checkout(env)
    env.bot.handle_update({'pre_checkout_query':query(row)})
    assert env.tg.answers[-1][1] is False and not env.client.calls


def test_old_paid_qr_obligation_never_expires_out_of_stars_guard(env):
    topup=env.repo.create_topup(2,1500,env.product.id,1,1500)
    env.repo.confirm_topup(topup.id,'fixture',credited=1500)
    with env.repo._tx() as conn:
        conn.execute('UPDATE topups SET resolved_at=? WHERE id=?',((datetime.now(timezone.utc)-timedelta(hours=1)).isoformat(),topup.id))
    row=checkout(env)
    env.bot.handle_update({'pre_checkout_query':query(row)})
    assert env.tg.answers[-1][1] is False
    result=env.bot.buy_and_deliver(2,None,env.repo.get_user(2),env.product.id,1,f'topup:{topup.id}',1500)
    assert result[1] is False and len(env.queue.jobs)==1


def test_rollback_never_reopens_quoted_stars_sku_as_qr(env):
    row=checkout(env)
    env.bot.settings=replace(env.bot.settings,stars_enabled=False,stars_product_id=None,stars_price_xtr=None,stars_terms_ref='')
    assert env.bot.stars.selected(env.product.id) and not env.bot.stars.offer_ready(env.product.id)
    env.bot.show_product(2,None,env.repo.get_user(2),env.product.id)
    assert 'tạm đóng' in env.tg.messages[-1][1]
    env.bot.stars.invoice(2,env.product.id)
    env.bot.pay_by_qr(2,None,env.repo.get_user(2),env.product.id,1)
    assert not env.tg.invoices
    with env.repo._read() as conn:
        assert conn.execute('SELECT COUNT(*) FROM topups').fetchone()[0]==0
    assert env.ledger.get(row['payload'])['charge_id'] is None


def test_financial_service_receipts_do_not_require_optional_sender_metadata(env):
    row=checkout(env);approve(env,row)
    payment=paid(row)
    payment['message'].pop('from')
    env.bot.handle_update(payment)
    assert env.ledger.get(row['payload'])['status']=='paid'
    refund={'message':{'chat':{'id':2,'type':'private'},'refunded_payment':payment['message']['successful_payment']}}
    env.bot.handle_update(refund)
    env.queue.run()
    assert env.ledger.get(row['payload'])['status']=='refunded' and not env.client.calls


def test_other_sku_legacy_qr_obligation_blocks_shared_stars_reservation(env):
    env.repo.create_topup(3,1500,env.other.id,1,1500)
    row=checkout(env)
    env.bot.handle_update({'pre_checkout_query':query(row)})
    assert env.tg.answers[-1][1] is False


def test_reserved_vendor_cannot_accept_new_vnd_order_qr(env):
    row=checkout(env);approve(env,row)
    env.bot.pay_by_qr(3,None,env.repo.get_user(3),env.other.id,1)
    with env.repo._read() as conn:
        assert conn.execute('SELECT COUNT(*) FROM topups').fetchone()[0]==0
    assert 'đang xử lý' in env.tg.messages[-1][1]


def test_qr_creation_and_stars_reservation_are_mutually_exclusive(env):
    row=checkout(env)
    barrier=threading.Barrier(2)
    results={}
    def qr():
        barrier.wait()
        try:
            env.repo.create_topup(3,1500,env.other.id,1,1500)
            results['qr']=True
        except StoreError as exc:
            assert exc.code=='vendor_reserved'
            results['qr']=False
    def stars():
        barrier.wait()
        ok,_=env.ledger.precheckout(query(row),enabled=True,product_id=env.product.id,
                                  amount_xtr=200,terms_ref='verified:terms-v1',shop_open=True)
        results['stars']=ok
    threads=[threading.Thread(target=qr),threading.Thread(target=stars)]
    for thread in threads:thread.start()
    for thread in threads:thread.join()
    assert len(results)==2 and sum(results.values())==1


def test_startup_converts_invoice_and_refund_fences_to_unknown(env):
    row=checkout(env);approve(env,row)
    env.ledger.invoice_result(row['payload'],sending=True)
    env.ledger.payment(2,paid(row)['message']['successful_payment'],now_iso())
    with env.repo._tx() as conn:
        conn.execute("UPDATE stars_charges SET refund_state='sending'")
    env.ledger.recover_interrupted()
    assert env.ledger.get(row['payload'])['invoice_state']=='unknown'
    with env.repo._read() as conn:assert conn.execute('SELECT refund_state FROM stars_charges').fetchone()[0]=='unknown'
    assert not env.client.calls and not env.tg.refunds


def test_delayed_provider_get_cannot_unlock_or_create_capital(env):
    entered,resume=threading.Event(),threading.Event()
    def slow_balance():
        snapshot=10000
        entered.set()
        assert resume.wait(5)
        return snapshot
    env.client.balance=slow_balance
    thread=threading.Thread(target=env.bot.fulfiller.refresh_funds)
    thread.start()
    assert entered.wait(5)
    row=checkout(env);approve(env,row)
    env.bot.handle_update(paid(row));env.queue.run()
    resume.set();thread.join(5)
    assert not thread.is_alive()
    assert env.ledger.get(row['payload'])['funds_reconciled']==0 and env.repo.auto_capital_after(0)==[]
    env.client.balance=lambda:9000
    env.bot.fulfiller.refresh_funds()
    assert env.ledger.get(row['payload'])['funds_reconciled']==1 and env.repo.auto_capital_after(0)==[]


def test_transient_vendor_result_db_failure_recovers_same_key(env,monkeypatch):
    row=checkout(env);approve(env,row)
    real=env.ledger.vendor_result
    attempts=[]
    def fail_once(*args):
        attempts.append(1)
        if len(attempts)==1:raise sqlite3.OperationalError('transient disk failure')
        return real(*args)
    monkeypatch.setattr(env.ledger,'vendor_result',fail_once)
    env.bot.handle_update(paid(row));env.queue.run()
    assert env.ledger.get(row['payload'])['status']=='unknown'
    env.bot.stars.recover()
    assert env.ledger.get(row['payload'])['delivery_state']=='confirmed'
    assert len(env.client.calls)==2 and env.client.calls[0][2]==env.client.calls[1][2]


def test_expired_processing_lease_recovers_without_process_restart(env):
    row=checkout(env);approve(env,row)
    env.ledger.payment(2,paid(row)['message']['successful_payment'],now_iso())
    env.ledger.claim_vendor(row['payload'])
    assert env.ledger.recoverable()==[]
    with env.repo._tx() as conn:
        conn.execute('UPDATE stars_checkouts SET vendor_attempted_at=?',((datetime.now(timezone.utc)-timedelta(seconds=100)).isoformat(),))
    env.bot.stars.recover()
    assert env.ledger.get(row['payload'])['delivery_state']=='confirmed'
    assert len(env.client.calls)==1 and env.client.calls[0][2]==row['vendor_request_id']


def test_delivery_receipt_db_failure_never_automatically_resends(env,monkeypatch):
    row=checkout(env);approve(env,row)
    real=env.ledger.finish_delivery
    def broken(*args):raise sqlite3.OperationalError('db outage after send')
    monkeypatch.setattr(env.ledger,'finish_delivery',broken)
    env.bot.handle_update(paid(row));env.queue.run()
    assert env.ledger.get(row['payload'])['delivery_state']=='sending'
    sent=len(env.tg.messages)
    with env.repo._tx() as conn:
        conn.execute('UPDATE stars_delivery_attempts SET created_at=?',((datetime.now(timezone.utc)-timedelta(seconds=100)).isoformat(),))
    env.bot.stars.recover()
    assert env.ledger.get(row['payload'])['delivery_state']=='unknown' and len(env.tg.messages)==sent
    monkeypatch.setattr(env.ledger,'finish_delivery',real)
    env.bot.stars.own_order(2,row['payload'])
    assert env.ledger.get(row['payload'])['delivery_state']=='confirmed' and len(env.client.calls)==1

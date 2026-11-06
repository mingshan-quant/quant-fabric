"""Idempotent wire boundary called only by the original Freqtrade exchange.

Persist SUBMITTING before the one vendor create. A retry can only retrieve the
same client ID. Recovery uses the official ORM in the same sole bot process.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime,timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3

from executor.execution_environment import environment,order_id_valid


class WireError(ValueError):pass


def encoded(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)


def amount(value):
    v=Decimal(str(value))
    if not v.is_finite()or v<=0:raise WireError('live_wire_positive_amount')
    return format(v.normalize(),'f')


class WireJournal:
    def __init__(self,db,binding,api):
        if environment(binding)!='LIVE':raise WireError('live_wire_scope')
        self.db=Path(db);self.binding=binding;self.api=api
        if not self.db.is_file()or self.db.is_symlink():raise WireError('live_existing_guard_db')
        self.context=ContextVar('qf_live_wire',default=None)
        self.create=api.create_order
        with self.tx()as c:
            c.execute('CREATE TABLE IF NOT EXISTS live_wire_v1(client_id TEXT PRIMARY KEY,body TEXT NOT NULL,seed TEXT NOT NULL,state TEXT NOT NULL,returned TEXT,created_at TEXT NOT NULL)')

    @contextmanager
    def tx(self):
        c=sqlite3.connect(self.db.as_uri()+'?mode=rw',uri=True,timeout=5,isolation_level=None)
        try:
            c.execute('PRAGMA synchronous=FULL');c.execute('PRAGMA trusted_schema=OFF');c.execute('BEGIN IMMEDIATE')
            yield c;c.commit()
        except BaseException:c.rollback();raise
        finally:c.close()

    @contextmanager
    def operation(self,client_id,seed):
        if not client_id.startswith('qf-')or len(client_id)>36:raise WireError('live_wire_client_id')
        token=self.context.set((client_id,seed))
        try:yield
        finally:self.context.reset(token)

    def row(self,c,client):
        r=c.execute('SELECT body,seed,state,returned FROM live_wire_v1 WHERE client_id=?',(client,)).fetchone()
        return None if r is None else {'body':json.loads(r[0]),'seed':json.loads(r[1]),'state':r[2],
                                      'returned':None if r[3]is None else json.loads(r[3])}

    def validate(self,order,client,body):
        if type(order)is not dict:raise WireError('live_wire_order_response')
        oid=str(order.get('id',''))
        if (not order_id_valid(oid,'LIVE')or order.get('clientOrderId')!=client
                or order.get('symbol')!=body['symbol']or order.get('side')!=body['side']
                or amount(order.get('amount'))!=body['amount']):
            raise WireError('live_wire_return_identity')
        def no_secrets(v):
            if type(v)is dict:
                if any(str(k).lower()in('apikey','api_key','secret','signature','x-mbx-apikey')for k in v):raise WireError('live_wire_private_response')
                for x in v.values():no_secrets(x)
            elif type(v)is list:
                for x in v:no_secrets(x)
        no_secrets(order)
        raw=encoded(order)
        if len(raw.encode())>131072:raise WireError('live_wire_response_bound')
        return json.loads(raw)

    def lookup(self,client,body):
        try:
            order=self.api.fetch_order(None,body['symbol'],{'origClientOrderId':client})
        except Exception:
            raise WireError('live_wire_unknown_no_resubmit')from None
        return self.validate(order,client,body)

    def returned(self,client,body,order):
        order=self.validate(order,client,body)
        with self.tx()as c:
            row=self.row(c,client)
            if row is None or row['body']!=body:raise WireError('live_wire_record_changed')
            if row['returned']is not None:
                if str(row['returned']['id'])!=str(order['id']):raise WireError('live_wire_conflicting_order')
            c.execute("UPDATE live_wire_v1 SET state='RETURNED',returned=? WHERE client_id=?",(encoded(order),client))
        return order

    def create_once(self,symbol,type,side,amount_,price=None,params=None):
        context=self.context.get()
        if context is None:raise WireError('live_wire_original_operation_required')
        client,seed=context;params=dict(params or {})
        if params.get('newClientOrderId',client)!=client:raise WireError('live_wire_client_changed')
        params['newClientOrderId']=client
        if type not in('limit','market')or side not in('buy','sell'):raise WireError('live_wire_order_type')
        body={'run_id':self.binding['run_id'],'symbol':symbol,'type':type,'side':side,
              'amount':amount(amount_),'price':None if price is None else amount(price),'params':params}
        with self.tx()as c:
            row=self.row(c,client)
            if row is None:
                c.execute("INSERT INTO live_wire_v1 VALUES(?,?,?,'PREPARED',NULL,?)",(client,encoded(body),encoded(seed),datetime.now(timezone.utc).isoformat()))
                row=self.row(c,client)
            if row['body']!=body or row['seed']!=seed:raise WireError('live_wire_frozen_request_changed')
            if row['state']in('RETURNED','ADOPTED'):return row['returned']
            first=row['state']=='PREPARED'
            if first:c.execute("UPDATE live_wire_v1 SET state='SUBMITTING' WHERE client_id=? AND state='PREPARED'",(client,))
        if not first:
            return self.returned(client,body,self.lookup(client,body))
        try:
            order=self.create(symbol,type,side,amount_,price,params)
        except Exception:
            with self.tx()as c:
                c.execute("UPDATE live_wire_v1 SET state='UNKNOWN' WHERE client_id=? AND state='SUBMITTING'",(client,))
            return self.returned(client,body,self.lookup(client,body))
        return self.returned(client,body,order)

    def install(self):
        if type(getattr(self.api,'options',None))is not dict:raise WireError('live_wire_vendor_options')
        # One invocation must also mean one vendor HTTP create attempt.
        self.api.maxRetriesOnFailure=0;self.api.options['maxRetriesOnFailure']=0
        def guarded(symbol,type,side,amount,price=None,params=None):
            return self.create_once(symbol,type,side,amount,price,params)
        self.api.create_order=guarded

    def recover(self,bot,guard,account):
        """Import a proven original response, never create or cancel an order."""
        from freqtrade.enums import TradingMode
        from freqtrade.persistence import Order,Trade
        from sqlalchemy import select
        with self.tx()as c:
            rows=c.execute("SELECT client_id,body,seed,state,returned FROM live_wire_v1 WHERE state<>'ADOPTED' ORDER BY created_at,client_id LIMIT 16").fetchall()
        for client,raw,seed_raw,state,returned in rows:
            body=json.loads(raw);seed=json.loads(seed_raw)
            if state=='PREPARED':continue  # No send intent existed; original logic may still dispatch it once.
            saved=None if returned is None else self.validate(json.loads(returned),client,body)
            existing=[] if saved is None else Trade.session.scalars(select(Order).where(Order.order_id==str(saved['id']),Order.ft_pair==seed['pair'])).all()
            order=saved if existing else self.lookup(client,body)
            oid=str(order['id']);filled=Decimal(str(order.get('filled')or 0))
            if not existing:
                existing=Trade.session.scalars(select(Order).where(Order.order_id==oid,Order.ft_pair==seed['pair'])).all()
            if len(existing)>1:raise WireError('live_recovery_duplicate_native_order')
            if not existing:
                if seed['kind']=='EXIT':
                    trade=Trade.session.get(Trade,seed['trade_id'])
                    if trade is None or trade.pair!=seed['pair']:raise WireError('live_recovery_exit_trade')
                elif filled==0 and order['status']in('canceled','expired','rejected'):
                    trade=None  # A venue-confirmed zero fill is not a completed trade.
                else:
                    values=dict(seed['trade'])
                    values['trading_mode']=TradingMode(values['trading_mode'])
                    values['open_date']=datetime.fromtimestamp(order['timestamp']/1000,timezone.utc) if order.get('timestamp') else datetime.fromisoformat(values['open_date'])
                    trade=Trade(**values)
                    Trade.session.add(trade)
                if trade is not None:
                    native=Order.parse_from_ccxt_object(order,seed['pair'],body['side'],float(body['amount']),float(seed['rate']))
                    trade.orders.append(native)
                    trade.update_trade(native)
                    Trade.commit()
            if seed['kind']=='ENTRY':
                account.returned(client,order,recovered=True)
            with self.tx()as c:
                c.execute("INSERT OR IGNORE INTO order_bindings VALUES(?,?,?,?,?)",(seed['pair'],oid,seed['signal_at'],seed['kind'],datetime.now(timezone.utc).isoformat().replace('+00:00','Z')))
                c.execute("UPDATE live_wire_v1 SET state='ADOPTED',returned=? WHERE client_id=?",(encoded(order),client))


def seed_for(bot,kw,signal):
    """Fields mirror the fixed official 2026.10 execute_entry Trade constructor."""
    from freqtrade.exchange import timeframe_to_minutes
    rate=amount(kw['rate']);pair=kw['pair'];side=kw['side']
    if kw.get('reduceOnly')is True:
        from freqtrade.persistence import Trade
        trades=[t for t in Trade.get_open_trades()if t.pair==pair]
        if len(trades)!=1:raise WireError('live_exit_single_trade')
        trade=trades[0]
        sequence=sum(o.ft_order_side!=trade.entry_side for o in trade.orders)
        client='qf-x-'+hashlib.sha256((str(bot._qf_binding['run_id'])+'|'+str(trade.id)+'|'+str(sequence)).encode()).hexdigest()[:24]
        return client,{'kind':'EXIT','trade_id':trade.id,'pair':pair,'rate':rate,'signal_at':signal['signal_at']if signal else datetime.now(timezone.utc).isoformat().replace('+00:00','Z')}
    if not signal or not signal.get('client_id'):raise WireError('live_entry_original_signal')
    fee=bot.exchange.get_fee(symbol=pair)
    values={'pair':pair,'base_currency':pair.split('/')[0],'stake_currency':'USDT',
        'stake_amount':float(Decimal(rate)*Decimal(str(kw['amount']))),'amount':0,'amount_requested':kw['amount'],
        'is_open':True,'fee_open':fee,'fee_close':fee,'open_rate':float(rate),'open_rate_requested':float(rate),
        'open_date':signal['signal_at'],'exchange':bot.exchange.id,'strategy':bot.strategy.get_strategy_name(),
        'enter_tag':signal.get('enter_tag'),'timeframe':timeframe_to_minutes(bot.config['timeframe']),
        'leverage':1.0,'is_short':side=='sell','trading_mode':'futures','funding_fees':0.0,
        'amount_precision':bot.exchange.get_precision_amount(pair),'price_precision':bot.exchange.get_precision_price(pair),
        'precision_mode':bot.exchange.precisionMode,'precision_mode_price':bot.exchange.precision_mode_price,
        'contract_size':bot.exchange.get_contract_size(pair)}
    return signal['client_id'],{'kind':'ENTRY','pair':pair,'rate':rate,'signal_at':signal['signal_at'],'trade':values}

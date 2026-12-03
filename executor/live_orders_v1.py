"""Idempotent wire boundary called only by the original Freqtrade exchange.

Persist SUBMITTING before the one vendor create. A retry can only retrieve the
same client ID. Recovery uses the official ORM in the same sole bot process.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime,timezone
from decimal import Decimal,InvalidOperation
import hashlib
import json
import re
from pathlib import Path
import sqlite3

from executor.execution_environment import environment,order_id_valid


class WireError(ValueError):pass
class WireNotFound(WireError):pass
class WireRejected(WireError):pass


def encoded(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)


def amount(value):
    try:v=Decimal(str(value))
    except InvalidOperation:raise WireError('live_wire_positive_amount')from None
    if not v.is_finite()or v<=0:raise WireError('live_wire_positive_amount')
    return format(v.normalize(),'f')


def target_trade_identity(trade, *, allow_closed=False):
    """Bind an adjustment to the original trade and its first entry order."""
    entries = sorted((order for order in trade.orders if order.ft_order_side == trade.entry_side),
                     key=lambda order: order.id)
    if (type(trade.id) is not int or trade.id <= 0 or (not allow_closed and trade.is_open is not True)
            or not entries or entries[0].ft_trade_id != trade.id or entries[0].ft_pair != trade.pair
            or not order_id_valid(str(entries[0].order_id), 'LIVE')):
        raise WireError('live_target_original_trade_required')
    return {'id': trade.id, 'pair': trade.pair, 'is_short': trade.is_short,
            'open_date': trade.open_date_utc.isoformat(), 'entry_order_id': str(entries[0].order_id),
            'strategy': trade.strategy, 'exchange': trade.exchange, 'leverage': amount(trade.leverage)}


class WireJournal:
    def __init__(self,db,binding,api,*,control_path=Path('/control/entry_gate.json'),entries_disabled=False):
        if environment(binding)!='LIVE':raise WireError('live_wire_scope')
        self.db=Path(db);self.binding=binding;self.api=api;self.control_path=Path(control_path)
        self.entries_disabled=entries_disabled
        if not self.db.is_file()or self.db.is_symlink():raise WireError('live_existing_guard_db')
        self.context=ContextVar('qf_live_wire',default=None)
        self.create=api.create_order
        with self.tx()as c:
            c.execute('CREATE TABLE IF NOT EXISTS live_wire_v1(client_id TEXT PRIMARY KEY,body TEXT NOT NULL,seed TEXT NOT NULL,state TEXT NOT NULL,returned TEXT,created_at TEXT NOT NULL)')
            c.execute('CREATE TABLE IF NOT EXISTS live_wire_no_orders_v1(client_id TEXT PRIMARY KEY,proof TEXT NOT NULL)')

    def milliseconds(self):
        return int(self.api.milliseconds())-int(self.api.options.get('timeDifference',0))

    def owns_target_trade(self, trade):
        identity = target_trade_identity(trade)
        with self.tx() as connection:
            rows = connection.execute('''SELECT client_id,body,seed,returned FROM live_wire_v1
                WHERE state='ADOPTED' AND json_extract(body,'$.symbol')=?
                AND CAST(json_extract(returned,'$.id') AS TEXT)=?''',
                                      (identity['pair'], identity['entry_order_id'])).fetchall()
        if len(rows) != 1:
            return False
        client, body, seed, returned = rows[0]
        body, seed, returned = map(json.loads, (body, seed, returned))
        plan = seed.get('live_target_order') or {}
        return (body['run_id'] == self.binding['run_id'] and seed['kind'] == 'ENTRY'
                and returned['clientOrderId'] == client and plan.get('action') == 'OPEN'
                and plan.get('client_order_id') == client and plan.get('trade_id') is None
                and plan.get('position_quantity') == '0'
                and plan.get('side') == ('sell' if identity['is_short'] else 'buy')
                and plan.get('reduce_only') is False)

    def _owner_entry_allowed(self, owner, *, control=None, now=None):
        from executor.account_native_client import read_fixed
        from executor.execution_environment import entry_deadline

        if self.entries_disabled:
            return False
        if control is None:
            if (self.binding.get('live_entry_admission') is not None
                    and datetime.now(timezone.utc) >= entry_deadline(self.binding)):
                return False
        else:
            from executor.account_native_client import net_entry_deadline

            if now >= net_entry_deadline(self.binding,control,self.control_path,owner):
                return False
        value = read_fixed(self.control_path.with_name('owner_live_switch.json'), owner)
        return (value.get('enabled') is True and value.get('run_id') == self.binding['run_id']
                and value.get('source_commit') == self.binding['account_gate_scope']['source_commit'])

    def entry_allowed(self):
        from executor.account_native_client import net_activation_enabled, read_fixed
        from executor.daily_probe_ctl import utc

        if self.entries_disabled:
            return False
        try:
            now = datetime.now(timezone.utc)
            owner = self.control_path.parent.stat().st_uid
            control = read_fixed(self.control_path, owner, 50_000)
            if (control.get('live_rule_execution') == 'SIGNED_NET_TARGET_V1'
                    or net_activation_enabled(self.control_path,owner,self.binding)):
                return False
            plan = control.get('live_retirement')
            if type(plan) is dict and utc(plan['execute_at']) <= now:
                return False
            return self._owner_entry_allowed(owner)
        except(OSError,ValueError,KeyError,TypeError,AttributeError):return False

    def target_order_allowed(self, client, seed, body):
        """Recheck the protected exact net order at the single vendor-create boundary."""
        from executor.account_native_client import check_entry_control,read_fixed
        from executor.daily_probe_ctl import utc

        plan = seed['live_target_order']
        try:
            with self.tx() as connection:
                cursor = connection.execute('SELECT revision_sha256 FROM main.live_rule_cursor WHERE run_id=?',
                                            (self.binding['run_id'],)).fetchone()
                unresolved = connection.execute('''SELECT 1 FROM main.live_wire_v1 WHERE client_id<>?
                    AND state IN ('PREPARED','SUBMITTING','UNKNOWN','RETURNED')
                    AND json_extract(body,'$.symbol')=? LIMIT 1''', (client, body['symbol'])).fetchone()
            if unresolved or cursor != (plan['revision_sha256'],):
                return False
            # Protected reads follow the SQLite wait.
            owner = self.control_path.parent.stat().st_uid
            control = read_fixed(self.control_path, owner, 50_000)
            if seed['kind'] == 'ENTRY' and (not self._owner_entry_allowed(
                    owner,control=control,now=datetime.now(timezone.utc))
                    or read_fixed(self.control_path, owner, 50_000) != control):
                return False
            now = datetime.now(timezone.utc)
            check_entry_control(self.binding, control, now=now)
            if (control.get('live_rule_execution') != 'SIGNED_NET_TARGET_V1'
                    or any(control.get(key) for key in ('live_retirement', 'live_retirement_hold', 'live_retirement_error'))):
                return False
            holding = Decimal(plan['position_quantity'])
            target = Decimal(plan['target_quantity'])
            pending = Decimal(plan['in_flight_quantity'])
            if not all(value.is_finite() for value in (holding, target, pending)):
                return False
            # An opposite target first reduces the original position to zero.
            effective = Decimal(0) if holding * target < 0 else target
            delta = effective - holding - pending
            submitted = Decimal(body['amount']) * (1 if body['side'] == 'buy' else -1)
            reducing = holding * submitted < 0
            action = plan['action']
            original_trade = seed.get('target_trade')
            if action == 'OPEN':
                action_bound = (holding == 0 and plan['trade_id'] is None and original_trade is None
                                and seed['kind'] == 'ENTRY')
            else:
                action_bound = (action in ('ADD', 'REDUCE', 'CLOSE') and holding != 0
                                and type(plan['trade_id']) is int and type(original_trade) is dict
                                and plan['target_trade'] == original_trade
                                and original_trade['id'] == seed['trade_id'] == plan['trade_id']
                                and original_trade['pair'] == body['symbol']
                                and original_trade['is_short'] is (holding < 0)
                                and (action == 'ADD') is (seed['kind'] == 'ENTRY')
                                and (action == 'ADD' or (action == 'CLOSE') is (abs(submitted) == abs(holding))))
            return (type(plan) is dict and plan == control.get('live_target_order')
                    and action_bound and pending == 0
                    and re.fullmatch(r'[0-9a-f]{64}', plan['revision_sha256']) is not None
                    and plan['revision_sha256'] == control.get('live_rule_revision_sha256')
                    and re.fullmatch(r'[0-9a-f]{64}', plan['decision_sha256']) is not None
                    and plan['client_order_id'] == client
                    and plan['pair'] == seed['pair'] == body['symbol']
                    and plan['side'] == body['side'] and plan['amount'] == body['amount']
                    and plan['order_type'] == body['type'] and plan['limit_price'] == body['price']
                    and plan['reduce_only'] is (body['params'].get('reduceOnly') is True)
                    and plan['reduce_only'] is (seed['kind'] == 'EXIT')
                    and plan['reduce_only'] is reducing and delta * submitted > 0
                    and abs(submitted) <= abs(delta) and (not reducing or abs(submitted) <= abs(holding))
                    and plan['signal_at'] == seed['signal_at']
                    and utc(plan['signal_at']) <= now < utc(plan['valid_until'])
                    and control['reconciliation'] == 'PASS'
                    and (plan['reduce_only'] or control['new_entries_allowed'] is True))
        except (OSError,ValueError,KeyError,TypeError,AttributeError,ArithmeticError,sqlite3.Error):
            return False

    def retirement_allowed(self, seed, body):
        from executor.account_native_client import check_entry_control, read_fixed
        from executor.daily_probe_ctl import utc

        try:
            owner = self.control_path.parent.stat().st_uid
            control = read_fixed(self.control_path, owner, 50_000)
            switch = read_fixed(self.control_path.with_name('owner_live_switch.json'), owner)
            now = datetime.now(timezone.utc)
            check_entry_control(self.binding, control, now=now)
            plan = control['live_retirement']
            return (seed['kind'] == 'EXIT' and body['params'].get('reduceOnly') is True
                    and body['type'] == plan['order_type'] == 'market'
                    and plan['retirement_sha256'] == seed['retirement_sha256']
                    and plan['writer_run_id'] == self.binding['run_id']
                    and plan['writer_package_sha256'] == self.binding['package_sha256']
                    and utc(plan['execute_at']) <= now < utc(plan['expires_at'])
                    and control.get('reconciliation') == 'PASS' and control.get('new_entries_allowed') is False
                    and switch.get('enabled') is True and switch.get('run_id') == self.binding['run_id']
                    and switch.get('package_sha256') == self.binding['package_sha256']
                    and switch.get('source_commit') == self.binding['account_gate_scope']['source_commit'])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return False

    def no_order(self,client,body,kind,*,code=None,times=None,prepared=False):
        proof={'kind':kind,'terminal':True,'request_timestamp':body['params']['timestamp'],
               'recvWindow':body['params']['recvWindow'],'observations_ms':times or[],
               'venue_error_code':code}
        with self.tx()as c:
            states=('PREPARED',)if prepared else('SUBMITTING','UNKNOWN')
            marks=','.join('?'for _ in states)
            changed=c.execute("UPDATE live_wire_v1 SET state='REJECTED_NO_ORDER' WHERE client_id=? AND returned IS NULL AND state IN ("+marks+")",(client,*states)).rowcount
            if not changed:return False
            c.execute('INSERT OR REPLACE INTO live_wire_no_orders_v1 VALUES(?,?)',(client,encoded(proof)))
        return True

    def absent_after_window(self,client,body):
        # A current not-found lookup alone is not enough. The original
        # frozen signature must have expired; two distinct queries must span
        # another recvWindow, within the venue's shortest order-retention period.
        now=self.milliseconds();sent=body['params'].get('timestamp');window=body['params'].get('recvWindow')
        if(type(sent)is not int or window!=5000 or now<sent+2*window or now-sent>=3*86400000):return False
        with self.tx()as c:
            row=c.execute('SELECT proof FROM live_wire_no_orders_v1 WHERE client_id=?',(client,)).fetchone()
            prior=json.loads(row[0])if row else{}
            times=prior.get('observations_ms',[])
            if not times or now-times[-1]>=window:times=(times+[now])[-2:]
            if len(times)<2:
                proof={'kind':'WAIT_EXPIRED_NOT_FOUND','terminal':False,'observations_ms':times}
                c.execute('INSERT OR REPLACE INTO live_wire_no_orders_v1 VALUES(?,?)',(client,encoded(proof)))
                return False
        return self.no_order(client,body,'EXPIRED_WINDOW_NOT_FOUND',times=times)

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
        except Exception as error:
            from ccxt import OrderNotFound
            if isinstance(error,OrderNotFound):raise WireNotFound('live_wire_not_found')from None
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
        with self.tx()as c:
            row=self.row(c,client)
            if row:
                params.update({k:row['body']['params'][k]for k in('timestamp','recvWindow')})
            else:params.update(timestamp=self.milliseconds(),recvWindow=5000)
            body={'run_id':self.binding['run_id'],'symbol':symbol,'type':type,'side':side,
                  'amount':amount(amount_),'price':None if price is None else amount(price),'params':params}
            if row is None:
                c.execute("INSERT INTO live_wire_v1 VALUES(?,?,?,'PREPARED',NULL,?)",(client,encoded(body),encoded(seed),datetime.now(timezone.utc).isoformat()))
                row=self.row(c,client)
            if row['body']!=body or row['seed']!=seed:raise WireError('live_wire_frozen_request_changed')
            if row['state']in('RETURNED','ADOPTED'):return row['returned']
            if row['state']in('REJECTED_NO_ORDER','ADOPTED_NO_ORDER'):raise WireRejected('live_wire_confirmed_no_order')
            first=row['state']=='PREPARED'
        if first:
            with self.tx()as c:
                first=c.execute("UPDATE live_wire_v1 SET state='SUBMITTING' WHERE client_id=? AND state='PREPARED'",(client,)).rowcount==1
        if first and 'live_target_order' in seed and 'retirement_sha256' in seed:
            if self.no_order(client,body,'MIXED_ORDER_AUTHORITY_BEFORE_POST'):
                raise WireRejected('live_wire_mixed_order_authority_no_order')
            first=False
        if first and 'live_target_order' in seed and not self.target_order_allowed(client,seed,body):
            if self.no_order(client,body,'TARGET_AUTHORITY_CHANGED_BEFORE_POST'):
                raise WireRejected('live_wire_target_authority_changed_no_order')
            first=False
        if first and seed['kind']=='ENTRY' and 'live_target_order' not in seed and not self.entry_allowed():
            # SQLite can wait on a writer. Read authority after the commit, at
            # the last boundary before the one possible vendor create.
            if self.no_order(client,body,'ENTRY_AUTHORITY_CLOSED_BEFORE_POST'):
                raise WireRejected('live_wire_entry_authority_closed_no_order')
            first=False
        if first and 'retirement_sha256' in seed and not self.retirement_allowed(seed,body):
            if self.no_order(client,body,'RETIREMENT_AUTHORITY_CLOSED_BEFORE_POST'):
                raise WireRejected('live_wire_retirement_authority_closed_no_order')
            first=False
        if not first:
            return self.returned(client,body,self.lookup(client,body))
        try:
            order=self.create(symbol,type,side,amount_,price,params)
        except Exception as error:
            from ccxt import InvalidOrder,InsufficientFunds
            match=re.search(r'code[\"\x27]?\s*:\s*(-?[0-9]+)',str(error))
            code=int(match[1])if match else None
            definite=isinstance(error,(InvalidOrder,InsufficientFunds))and code in{-1013,-1111,-2010,-2019,-2021,-2022,-2027,-4003,-4004,-4005,-4014,-4023,-4164}
            if definite:
                try:found=self.lookup(client,body)
                except WireNotFound:
                    if self.no_order(client,body,'VENUE_DEFINITE_REJECTION',code=code):
                        raise WireRejected('live_wire_venue_rejected_no_order')from None
                    with self.tx()as c:winner=self.row(c,client)
                    if winner['returned']is not None:return self.validate(winner['returned'],client,body)
                    raise WireError('live_wire_rejection_race_inspect')from None
                except WireError:pass
                else:return self.returned(client,body,found)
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
        with self.tx()as c:
            rows=c.execute("SELECT client_id,body,seed,state,returned FROM live_wire_v1 WHERE state NOT IN ('ADOPTED','ADOPTED_NO_ORDER') ORDER BY CASE state WHEN 'RETURNED' THEN 0 ELSE 1 END,created_at,client_id LIMIT 16").fetchall()
        pending=[]
        for client,raw,seed_raw,state,returned in rows:
            try:self.recover_one(client,raw,seed_raw,state,returned,account)
            except WireNotFound:
                if self.absent_after_window(client,json.loads(raw)):
                    try:self.recover_one(client,raw,seed_raw,'REJECTED_NO_ORDER',None,account)
                    except Exception:pending.append(client)
                else:pending.append(client)
            except Exception:
                from freqtrade.persistence import Trade
                Trade.session.rollback();pending.append(client)
        return pending

    def recover_one(self,client,raw,seed_raw,state,returned,account):
        from freqtrade.enums import TradingMode
        from freqtrade.persistence import Order,Trade
        from sqlalchemy import select
        body=json.loads(raw);seed=json.loads(seed_raw)
        if state=='PREPARED':
            if not self.no_order(client,body,'PROCESS_DIED_BEFORE_SEND',prepared=True):return
            state='REJECTED_NO_ORDER'
        if state=='REJECTED_NO_ORDER':
            if seed['kind']=='ENTRY':account.rejected(client)
            with self.tx()as c:c.execute("UPDATE live_wire_v1 SET state='ADOPTED_NO_ORDER' WHERE client_id=?",(client,))
            return
        saved=None if returned is None else self.validate(json.loads(returned),client,body)
        existing=[] if saved is None else Trade.session.scalars(select(Order).where(Order.order_id==str(saved['id']),Order.ft_pair==seed['pair'])).all()
        order=saved if existing else self.lookup(client,body)
        oid=str(order['id']);filled=Decimal(str(order.get('filled')or 0))
        if not existing:
            existing=Trade.session.scalars(select(Order).where(Order.order_id==oid,Order.ft_pair==seed['pair'])).all()
        if len(existing)>1:raise WireError('live_recovery_duplicate_native_order')
        original_trade = seed.get('target_trade')
        planned_trade = None
        if original_trade is not None:
            planned_trade = Trade.session.get(Trade, original_trade['id'])
            if (planned_trade is None or planned_trade.pair != seed['pair']
                    or (existing and existing[0].ft_trade_id != planned_trade.id)
                    or target_trade_identity(planned_trade, allow_closed=bool(existing)) != original_trade):
                raise WireError('live_recovery_original_target_trade_changed')
        if not existing:
            if (seed['kind']=='ENTRY' and planned_trade is not None and filled == 0
                    and order['status'] in ('canceled','expired','rejected')):
                trade = None
            elif planned_trade is not None:
                trade = planned_trade
            elif seed['kind']=='EXIT':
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
        if signal and 'live_target_order' in signal:
            plan = signal['live_target_order']
            if signal.get('trade') is not trade or not bot._qf_live_wire.owns_target_trade(trade):
                raise WireError('live_exit_original_target_not_owned')
            seed = {'kind': 'EXIT', 'trade_id': trade.id, 'pair': pair, 'rate': rate,
                    'signal_at': signal['signal_at'], 'live_target_order': plan,
                    'target_trade': target_trade_identity(trade)}
            return plan['client_order_id'], seed
        sequence=sum(o.ft_order_side!=trade.entry_side for o in trade.orders)
        with bot._qf_live_wire.tx()as c:
            failed=c.execute("SELECT COUNT(*) FROM live_wire_no_orders_v1 n JOIN live_wire_v1 w USING(client_id) WHERE json_extract(n.proof,'$.terminal')=1 AND json_extract(w.seed,'$.kind')='EXIT' AND json_extract(w.seed,'$.trade_id')=?",(trade.id,)).fetchone()[0]
        client='qf-x-'+hashlib.sha256((str(bot._qf_binding['run_id'])+'|'+str(trade.id)+'|'+str(sequence)+'|'+str(failed)).encode()).hexdigest()[:24]
        seed={'kind':'EXIT','trade_id':trade.id,'pair':pair,'rate':rate,'signal_at':signal['signal_at']if signal else datetime.now(timezone.utc).isoformat().replace('+00:00','Z')}
        if signal and signal.get('daily_request_id'):
            seed['daily_request_id'] = signal['daily_request_id']
        if signal and signal.get('retirement_sha256'):
            seed['retirement_sha256'] = signal['retirement_sha256']
        return client,seed
    if not signal or not signal.get('client_id'):raise WireError('live_entry_original_signal')
    if 'live_target_order' in signal and signal['live_target_order']['action'] == 'ADD':
        trade = signal['trade']
        if not bot._qf_live_wire.owns_target_trade(trade):
            raise WireError('live_add_original_target_not_owned')
        seed = {'kind':'ENTRY', 'pair':pair, 'rate':rate, 'signal_at':signal['signal_at'],
                'trade_id':trade.id, 'target_trade':target_trade_identity(trade),
                'live_target_order':signal['live_target_order']}
        return signal['client_id'],seed
    fee=bot.exchange.get_fee(symbol=pair)
    values={'pair':pair,'base_currency':pair.split('/')[0],'stake_currency':'USDT',
        'stake_amount':float(Decimal(rate)*Decimal(str(kw['amount']))/Decimal(str(kw['leverage']))),'amount':0,'amount_requested':kw['amount'],
        'is_open':True,'fee_open':fee,'fee_close':fee,'open_rate':float(rate),'open_rate_requested':float(rate),
        'open_date':signal['signal_at'],'exchange':bot.exchange.id,'strategy':bot.strategy.get_strategy_name(),
        'enter_tag':signal.get('enter_tag'),'timeframe':timeframe_to_minutes(bot.config['timeframe']),
        'leverage':float(kw['leverage']),'is_short':side=='sell','trading_mode':'futures','funding_fees':0.0,
        'amount_precision':bot.exchange.get_precision_amount(pair),'price_precision':bot.exchange.get_precision_price(pair),
        'precision_mode':bot.exchange.precisionMode,'precision_mode_price':bot.exchange.precision_mode_price,
        'contract_size':bot.exchange.get_contract_size(pair)}
    seed={'kind':'ENTRY','pair':pair,'rate':rate,'signal_at':signal['signal_at'],'trade':values}
    if signal.get('daily_request_id'):
        seed['daily_request_id'] = signal['daily_request_id']
    if 'live_target_order' in signal:
        seed['live_target_order'] = signal['live_target_order']
    return signal['client_id'],seed

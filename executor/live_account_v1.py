"""LIVE account source for the existing native supervisor and account gate."""
from datetime import datetime,timezone
from decimal import Decimal
import json
from pathlib import Path

from executor.account_gate_v1 import AccountGate,POLICY,digest,encoded,stamp
from executor.position_policy import policy_for,is_dynamic
from executor.account_native_client import read_fixed
from executor.account_native_root import NativeAccountRoot
from executor.execution_environment import environment
from executor.live_venue_v1 import BinanceReads,ReadError,number,pair,reconcile


def save_source(path,value):
    from executor.native_test_rotation import atomic
    raw=encoded(value).encode()
    if len(raw)>4_000_000:raise ReadError('live_source_capacity')
    atomic(path,raw)


class LiveAccountRoot(NativeAccountRoot):
    def __init__(self,consumer,record,*,worker_uid=65532,clock=None,reader_factory=BinanceReads):
        if environment(record)!='LIVE':raise ReadError('live_account_scope')
        self.consumer,self.record=consumer,record;self.cfg=record['account_gate_scope']
        self.uid=worker_uid;self.owner=Path(consumer.db).stat().st_uid
        self.base=Path(consumer.directory)/record['package_sha256']
        self.clock=clock or(lambda:datetime.now(timezone.utc));self.incident=None;self.retired_history=None
        self.entry_mode=self.cfg.get('entry_mode','STRATEGY')
        self.gate=AccountGate(consumer.db,environment='LIVE',exchange=self.cfg['exchange'],
            account_id=self.cfg['account_id'],policy=policy_for(self.cfg),clock=self.clock)
        self.reader_factory=reader_factory;self.venue_orders={};self.venue=None;self.no_order_proofs=[]
        with consumer.connect()as c:
            c.execute('CREATE TABLE IF NOT EXISTS live_venue_orders_v1(pair TEXT,order_id TEXT,body TEXT NOT NULL,PRIMARY KEY(pair,order_id))')
            c.execute('CREATE TABLE IF NOT EXISTS live_funding_v1(run_id TEXT,trade_id INTEGER,body TEXT NOT NULL,PRIMARY KEY(run_id,trade_id))')

    def enabled(self):
        try:
            value=read_fixed(self.cfg['live_switch_file'],self.owner)
            return (value.get('schema_version')==1 and value.get('enabled')is True
                    and value.get('source_commit')==self.cfg['source_commit'])
        except (OSError,ValueError):return False

    def _order(self,reader,native):
        name,oid=native['ft_pair'],str(native['order_id'])
        with self.consumer.connect()as c:
            row=c.execute('SELECT body FROM live_venue_orders_v1 WHERE pair=? AND order_id=?',(name,oid)).fetchone()
        if row:
            prior=json.loads(row[0])
            if prior['complete']:return prior
        symbol=name.split('/')[0]+'USDT';before=len(reader.sources)
        order=reader.read('/fapi/v1/order',{'symbol':symbol,'orderId':oid})
        if type(order)is not dict or str(order.get('orderId'))!=oid or order.get('symbol')!=symbol:
            raise ReadError('live_venue_order_binding')
        fills=reader.read('/fapi/v1/userTrades',{'symbol':symbol,'orderId':oid,'limit':1000})
        if type(fills)is not list or len(fills)>1000:raise ReadError('live_venue_fills_schema')
        if any(str(f.get('orderId'))!=oid or f.get('symbol')!=symbol for f in fills):raise ReadError('live_venue_fill_binding')
        quantity=sum((number(f['qty'])for f in fills),Decimal(0));expected=number(order['executedQty'])
        complete=(order['status']in('FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH','REJECTED')
                  and len(fills)<1000 and abs(quantity-expected)<=Decimal('.00000001'))
        result={'order':order,'fills':fills,'complete':complete,'sources':reader.sources[before:]}
        with self.consumer.connect()as c:
            c.execute('INSERT OR REPLACE INTO live_venue_orders_v1 VALUES(?,?,?)',(name,oid,encoded(result)))
        return result

    def _funding(self,reader,trade,orders):
        with self.consumer.connect()as c:
            row=c.execute('SELECT body FROM live_funding_v1 WHERE run_id=? AND trade_id=?',(self.record['run_id'],trade['id'])).fetchone()
        if row:return json.loads(row[0])
        all_fills=[f for o in orders for f in o['fills']]
        if not all_fills or not all(o['complete']for o in orders):return None
        start=min(int(f['time'])for f in all_fills);end=max(int(f['time'])for f in all_fills)
        symbol=trade['pair'].split('/')[0]+'USDT';before=len(reader.sources)
        data=reader.read('/fapi/v1/income',{'symbol':symbol,'incomeType':'FUNDING_FEE','startTime':start,'endTime':end,'limit':1000,'page':1})
        if type(data)is not list or len(data)>=1000:return None
        if any(x.get('symbol')!=symbol or x.get('incomeType')!='FUNDING_FEE'or x.get('asset')!='USDT'
               or not start<=int(x['time'])<=end for x in data):raise ReadError('live_funding_binding')
        total=sum((number(x['income'])for x in data),Decimal(0))
        native=trade.get('funding_fees')
        value={'amount':str(total),'currency':'USDT','start_time':start,'end_time':end,
               'basis':'EXCHANGE_INCOME_HISTORY_AT_COLLECTION','complete':True,'sources':reader.sources[before:],
               'native_agrees':native is not None and abs(number(str(native))-total)<=Decimal('.00000001')}
        value['complete']=value['native_agrees']
        # A missing or disagreeing native funding observation stays retryable;
        # an empty income page alone must not freeze a zero-cost receipt.
        if not value['complete']:return None
        with self.consumer.connect()as c:
            c.execute('INSERT OR IGNORE INTO live_funding_v1 VALUES(?,?,?)',(self.record['run_id'],trade['id'],encoded(value)))
        return value

    def full_scope(self,current_snapshot,current_control,quote_source,*,collector,quotes=None):
        reader=self.reader_factory(self.cfg['credentials_file'],credential_identity=self.cfg['credentials_identity'])
        venue=reader.snapshot();before_permissions=len(reader.sources);permissions=reader.permissions()
        permission_sources=reader.sources[before_permissions:]
        checked=reconcile(current_snapshot,venue)
        checked['reconciled'] &= all(permissions.values())
        # Query every new or unresolved native order. Terminal complete receipts
        # remain in the same protected consumer DB and are not refetched per tick.
        for native in current_snapshot['orders']:
            value=self._order(reader,native);self.venue_orders[(native['ft_pair'],str(native['order_id']))]=value
            actual=value['order'];native_filled=number(str(native.get('filled')or 0))
            if (native_filled!=number(actual['executedQty'])or
                    str(native.get('ft_order_side')).upper()!=actual.get('side')):
                checked['reconciled']=False
        # The original return journal can outlive a deleted zero-fill FT model.
        worker=self.base/'state/entry_attempts.sqlite3'
        from executor.account_native_root import connect_ro
        with self.gate.tx()as c:
            held=[r[0]for r in c.execute("SELECT client_order_id FROM account_gate_intents WHERE scope=? AND state IN ('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')",(self.gate.scope,))]
        with connect_ro(worker,self.uid)as c:
            pending=[r for client in held for r in c.execute('SELECT body,order_id FROM account_native_requests WHERE client_id=? AND order_id IS NOT NULL',(client,))]
            requesting=False
            request_path=self.base/'state/account_request.json'
            if request_path.exists():
                request=read_fixed(request_path,self.uid)
                row=c.execute('SELECT phase FROM account_native_requests WHERE client_id=?',(request['intent']['client_order_id'],)).fetchone()
                requesting=row==('REQUESTED',)
            terminal=[]
            for client in held:
                row=c.execute("SELECT r.body,w.body,n.proof FROM account_native_requests r JOIN live_wire_v1 w ON w.client_id=r.client_id JOIN live_wire_no_orders_v1 n ON n.client_id=r.client_id WHERE r.client_id=? AND r.phase='REJECTED_NO_ORDER' AND r.order_id IS NULL AND w.returned IS NULL",(client,)).fetchone()
                if row:terminal.append((client,)+tuple(json.loads(x)for x in row))
        self.no_order_proofs=[]
        for client,intent,wire,proof in terminal:
            elapsed=int(self.clock().timestamp()*1000)-wire['params']['timestamp']
            if not(proof.get('terminal')is True and wire['params']['recvWindow']==5000
                   and 10000<=elapsed<3*86400000 and checked['reconciled']
                   and not any(pair(p['symbol'])==intent['pair'] for p in venue['positions'])
                   and not any(pair(o['symbol'])==intent['pair'] for o in venue['open_orders'])):continue
            try:reader.read('/fapi/v1/order',{'symbol':intent['pair'].split('/')[0]+'USDT','origClientOrderId':client})
            except ReadError as error:
                if error.venue_code==-2013:
                    self.no_order_proofs.append({'scope':self.gate.scope,'intent_id':intent['intent_id'],
                        'client_order_id':client,'run_id':intent['run_id'],'package_sha256':intent['package_sha256'],
                        'request_timestamp':wire['params']['timestamp'],'recvWindow':5000,'venue_code':-2013,
                        'pair_flat':True,'pair':intent['pair'],'native_order_absent':True,'observed_at':stamp(self.clock())})
        for body,oid in pending:
            body=json.loads(body);key=(body['pair'],str(oid))
            if key not in self.venue_orders:self.venue_orders[key]=self._order(reader,{'ft_pair':body['pair'],'order_id':str(oid)})
        rounds={}
        for trade in current_snapshot['trades']:
            if trade['is_open']:continue
            native_orders=[o for o in current_snapshot['orders']if o['ft_trade_id']==trade['id']]
            receipts=[self.venue_orders[(o['ft_pair'],str(o['order_id']))]for o in native_orders]
            funding=self._funding(reader,trade,receipts)
            if receipts and all(r['complete']for r in receipts)and funding is not None:
                rounds[str(trade['id'])]={'orders':{str(r['order']['orderId']):{
                    'order':r['order'],'fills':r['fills'],'receipt_sha256':digest(r),
                    'original_ref':{'database':'consumer.sqlite3','table':'live_venue_orders_v1','pair':trade['pair'],'order_id':str(r['order']['orderId'])}}
                    for r in receipts},'funding':funding,'complete':True}
        queries=reader.sources[len(venue['sources'])+len(permission_sources):]
        if is_dynamic(self.cfg) and any(s['endpoint']=='/fapi/v1/order' for s in queries):
            # A late lookup may discover an order created after snapshot's balance.
            # Read balance last; only then may that order skip its local reserve.
            latest=reader.account_balance()
            latest['sources']=venue['sources']+latest['sources']
            venue.update(latest)
        self.venue=venue;self.reconciled=checked['reconciled']
        source={'venue':venue,'permissions':permissions,'permission_sources':permission_sources,'reconciliation':checked,
                'no_order_queries':queries,
                'no_order_proofs':self.no_order_proofs}
        source_sha=digest(source)
        source_dir=Path(self.consumer.directory)/'live_sources';source_dir.mkdir(mode=0o700,exist_ok=True)
        source_path=source_dir/(source_sha+'.json')
        prior=self.gate.snapshot()['account']
        at=venue['observed_at'];day=at[:10]
        retain=(prior.get('observation')is None or prior.get('risk_day')!=day
                or number(venue['equity'])>number(prior.get('peak_equity')or venue['equity'])or requesting or bool(self.no_order_proofs))
        save_source(source_dir/'LATEST.json',source)
        if retain and not source_path.exists():save_source(source_path,source)
        observation={'environment':'LIVE','exchange':self.cfg['exchange'],'account_id':self.cfg['account_id'],
            'source_kind':'OWNER_ACCOUNT_ALL_WRITERS','source_sha256':source_sha,'observed_at':at,
            'equity':venue['equity'],'position_margin':venue['position_margin'],'pair_notionals':venue['pair_notionals'],
            'unknown_orders':checked['unknown_orders'],'reconciled':checked['reconciled'],'execution_version':self.cfg['source_commit']}
        if is_dynamic(self.cfg):
            observation.update(available_balance=venue['available_balance'],
                reflected_client_order_ids=sorted({str(v['order'].get('clientOrderId'))
                    for v in self.venue_orders.values() if v['order'].get('clientOrderId')
                    and v['order']['status']in('NEW','PARTIALLY_FILLED','FILLED','CANCELED','EXPIRED','EXPIRED_IN_MATCH','REJECTED')}))
        self.gate.set_live_enabled(self.enabled())
        account=self.gate.observe_account(observation)
        current_control.update(equity=venue['equity'],day_start_equity=account['day_start_equity'],
            peak_equity=account['peak_equity'],day_halt=account['day_halt'],drawdown_halt=account['drawdown_halt'],
            reconciliation='PASS'if checked['reconciled']else'UNKNOWN_OR_FAILED',
            live_venue={'rounds':rounds,'permissions':permissions,'source_sha256':source_sha,
                        'observed_at':at,'reconciliation':checked},
            new_entries_allowed=bool(current_control.get('live_candidate_entry_eligible'))and self.enabled()and checked['reconciled']
                and (is_dynamic(self.cfg) or not account['day_halt'])and not account['drawdown_halt'])
        bundle={self.record['run_id']:{'record':self.record,'snapshot':current_snapshot,'control':current_control,'state_path':self.base/'state'}}
        return observation,account,bundle

    def reconcile(self,bundle):
        if self.reconciled:
            for proof in self.no_order_proofs:
                proof=dict(proof,source_sha256=digest(json.loads((Path(self.consumer.directory)/'live_sources/LATEST.json').read_bytes())))
                self.gate.settle_venue_no_order(proof['intent_id'],proof)
            return super().reconcile(bundle)

    def terminal_cancel(self,item,local,native):
        if local['order_id']is None:return None
        body=local['body'];value=self.venue_orders.get((body['pair'],str(local['order_id'])))
        if (not value or not value['complete']or number(value['order']['executedQty'])!=0
                or value['order']['status']not in('CANCELED','EXPIRED','EXPIRED_IN_MATCH','REJECTED')):return None
        return {'schema_version':1,'order_id':str(local['order_id']),'pair':body['pair'],
                'venue_receipt_sha256':digest(value),'source':'EXCHANGE_TERMINAL_ZERO_FILL'}

    def update(self,*args,**kwargs):
        result=super().update(*args,**kwargs)
        result['live_enabled']=self.enabled();result['environment']='LIVE'
        return result

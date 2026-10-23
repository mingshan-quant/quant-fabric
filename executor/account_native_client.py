"""Bounded permit client inside the existing native worker and EntryGuard DB.

No Root DB access, socket, scheduler, credential, new order client or second
writer. Request/permit files carry intent metadata only. LIVE is hard denied.
"""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib,json,os,re,sqlite3,stat,tempfile
from pathlib import Path
from executor.daily_probe_ctl import Blocked,encoded,utc,stamp,dec


def need(ok,why):
    if not ok:raise Blocked(why)


def h(v):return hashlib.sha256(encoded(v).encode()).hexdigest()


def read_fixed(path,owner,limit=16384):
    path=Path(path);need(path.is_absolute() and path.parent.resolve()==path.parent,'account_physical_parent')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        st=os.fstat(fd);need(stat.S_ISREG(st.st_mode) and st.st_uid==owner and st.st_nlink==1
            and not st.st_mode&0o022 and st.st_size<=limit,'account_protected_file')
        raw=os.read(fd,limit+1);need(len(raw)==st.st_size and len(raw)<=limit,'account_file_bound')
    finally:os.close(fd)
    def pairs(rows):
        value={}
        for k,v in rows:need(k not in value,'account_duplicate_key');value[k]=v
        return value
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=lambda _:(_ for _ in ()).throw(Blocked('account_nonfinite')))


def atomic(path,value,*,mode=0o600):
    raw=encoded(value).encode();need(len(raw)<=16384,'account_message_bound')
    path=Path(path);need(path.parent.resolve()==path.parent,'account_physical_parent')
    fd,name=tempfile.mkstemp(prefix='.account-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            os.fchmod(f.fileno(),mode);f.write(raw);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if os.path.exists(name):os.unlink(name)


class WorkerPermit:
    def __init__(self,binding,guard,*,control_owner=0,clock=None):
        self.binding,self.guard=dict(binding),guard
        self.cfg=binding['account_gate_scope'];self.clock=clock or (lambda:datetime.now(timezone.utc))
        need(self.cfg['environment']=='TEST' and binding['mode']=='DRYRUN'
             and self.cfg['run_id']==binding['run_id'] and self.cfg['package_sha256']==binding['package_sha256']
             and self.cfg['adapter_status'] in ('TEST_DAILY_NATIVE_BRIDGE_V1','TEST_NATIVE_SHARED_BRIDGE_V2')
             and self.cfg['leverage']=='1' and self.cfg['max_order_notional']=='50'
             and type(self.cfg['signal_ttl_seconds']) is int and 1<=self.cfg['signal_ttl_seconds']<=120,
             'account_TEST_bound_profile_required')
        self.scope=encoded([self.cfg[k] for k in ('environment','exchange','account_id')])
        self.owner=control_owner;self.db=Path(guard.db);self.request=Path(guard.state)/'account_request.json'
        self.permit=Path(guard.control).parent/'account_permit.json'
        need(self.db.name=='entry_attempts.sqlite3' and self.db.resolve()==self.db and self.db.is_file(),'account_existing_EntryGuard_DB_required')
        with closing(sqlite3.connect(self.db)) as c,c:
            tables={r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            required={'signals','order_bindings'}
            if self.cfg.get('entry_mode','DAILY')=='DAILY':required.add('daily_native_intents')
            need(required<=tables,'account_original_daily_schema_required')
            c.execute('CREATE TABLE IF NOT EXISTS account_native_requests(client_id TEXT PRIMARY KEY,body TEXT NOT NULL,phase TEXT NOT NULL,order_id TEXT UNIQUE,reason TEXT NOT NULL)')
    def row(self,c,key):
        r=c.execute('SELECT body,phase,order_id,reason FROM account_native_requests WHERE client_id=?',(key,)).fetchone()
        return None if r is None else {'body':json.loads(r[0]),'phase':r[1],'order_id':r[2],'reason':r[3]}
    def expected(self,client_id,slot,pair):
        need(type(client_id) is str and re.fullmatch(r'qf-[A-Za-z0-9_-]{1,30}',client_id)
             and pair in self.binding['pairs'],'account_request_identity')
        utc(slot)
        return {'intent_id':client_id,'client_order_id':client_id,'signal_id':'sig-'+h([client_id,slot]),
            'signal_at':slot,'run_id':self.binding['run_id'],'package_sha256':self.binding['package_sha256'],
            'execution_version':self.cfg['source_commit'],'strategy_id':self.binding['strategy_class'],
            'pair':pair,'notional':'50','leverage':'1'}
    def _permit(self,body):
        value=read_fixed(self.permit,self.owner);now=utc(self.clock())
        need(type(value.get('schema_version')) is int and value.get('schema_version')==1 and value.get('scope')==self.scope
             and value.get('intent_sha256')==h(body) and value.get('intent_id')==body['intent_id']
             and value.get('run_id')==body['run_id'] and value.get('package_sha256')==body['package_sha256']
             and value.get('execution_version')==body['execution_version'],'account_permit_binding')
        if value.get('state')=='REJECTED':raise Blocked('account_rejected:'+str(value.get('reason','UNKNOWN')))
        need(value.get('state')=='AUTHORIZED','account_wait_authorization')
        at,end=utc(value['observed_at']),utc(value['valid_until'])
        deadline=utc(body['signal_at'])+timedelta(seconds=self.cfg['signal_ttl_seconds'])
        need(0<=(now-at).total_seconds()<=15 and now<end<=at+timedelta(seconds=15)
             and now<deadline and value.get('expires_at')==stamp(deadline)
             and value.get('risk_day')==now.date().isoformat(),'account_permit_stale_or_expired')
        return value
    def predispatch(self,c,*,client_id,slot,pair):
        """Called in Controller's SAME transaction before any daily dispatch."""
        body=self.expected(client_id,slot,pair);row=self.row(c,client_id)
        if row is None:
            need(c.execute('SELECT COUNT(*) FROM account_native_requests').fetchone()[0]<128,'account_local_history_bound')
            c.execute("INSERT INTO account_native_requests VALUES(?,?,'REQUESTED',NULL,'WAIT_ROOT')",(client_id,encoded(body)))
            row=self.row(c,client_id)
        need(row['body']==body,'account_frozen_intent_changed')
        if row['phase']!='REQUESTED':raise Blocked('account_dispatch_already_consumed_no_retry')
        now=utc(self.clock())
        if now>=utc(slot)+timedelta(seconds=self.cfg['signal_ttl_seconds']):
            self.abort(c,client_id,'SIGNAL_EXPIRED_BEFORE_DISPATCH');raise Blocked('account_signal_expired')
        atomic(self.request,{'schema_version':1,'intent':body})
        try:self._permit(body)
        except FileNotFoundError:return False
        except Blocked as e:
            if str(e) in ('account_wait_authorization','account_permit_binding','account_permit_stale_or_expired'):
                c.execute('UPDATE account_native_requests SET reason=? WHERE client_id=?',(str(e),client_id))
                return False
            raise
        c.execute("UPDATE account_native_requests SET phase='ARMED',reason='ROOT_PERMIT_CONSUMED_BEFORE_DAILY_DISPATCH' WHERE client_id=? AND phase='REQUESTED'",(client_id,))
        return True
    def abort(self,c,client_id,reason):
        row=self.row(c,client_id)
        if row is None:return False
        if row['phase'] in ('REQUESTED','ARMED') and row['order_id'] is None:
            c.execute("UPDATE account_native_requests SET phase='ABORTED_BEFORE_CREATE',reason=? WHERE client_id=?",(reason,client_id));return True
        return row['phase']=='ABORTED_BEFORE_CREATE'
    def abort_after_original_proof(self,client_id):
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute('PRAGMA synchronous=FULL');c.execute('BEGIN IMMEDIATE')
            original=c.execute('SELECT state,original_order_id FROM daily_native_intents WHERE request_id=?',(client_id,)).fetchone()
            need(original in (None,('NO_CREATE',None)),'account_original_no_create_required')
            return self.abort(c,client_id,'ORIGINAL_DAILY_NO_CREATE_PROOF')
    def before_create(self,client_id,kwargs):
        if kwargs.get('reduceOnly') is True:return
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute('PRAGMA synchronous=FULL');c.execute('BEGIN IMMEDIATE')
            row=self.row(c,client_id)
            need(row and row['phase']=='ARMED' and row['order_id'] is None,'account_single_native_create_required')
            self._permit(row['body'])
            need(kwargs.get('pair')==row['body']['pair'] and kwargs.get('side')=='buy'
                 and dec(kwargs['leverage'])==1 and 0<dec(kwargs['amount'])*dec(kwargs['rate'])<=dec(row['body']['notional'])
                 and kwargs.get('initial_order') is not False,'account_final_native_order_bound')
            c.execute("UPDATE account_native_requests SET phase='CREATE_ATTEMPTED',reason='BEFORE_ORIGINAL_CREATE' WHERE client_id=?",(client_id,))
    def returned(self,client_id,order):
        oid=str(order['id']);need(oid.startswith('dry_run_') and len(oid)<=128,'account_original_dry_order_required')
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute('PRAGMA synchronous=FULL');c.execute('BEGIN IMMEDIATE');row=self.row(c,client_id)
            need(row and row['phase']=='CREATE_ATTEMPTED' and row['order_id'] in (None,oid),'account_order_return_binding')
            c.execute("UPDATE account_native_requests SET phase='ORDER_RETURNED',order_id=?,reason='AWAIT_ROOT_RECONCILIATION' WHERE client_id=?",(oid,client_id))
    def unknown(self,client_id):
        with closing(sqlite3.connect(self.db)) as c,c:
            c.execute("UPDATE account_native_requests SET phase='UNKNOWN',reason='ORIGINAL_ORDER_UNKNOWN_NO_RESUBMIT' WHERE client_id=? AND phase='CREATE_ATTEMPTED'",(client_id,))

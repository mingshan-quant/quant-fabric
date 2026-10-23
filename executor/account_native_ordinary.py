"""Ordinary strategy path on the original worker/EntryGuard, shared Root gate.

Wait before the old signal INSERT, not after execute_entry or create_order.
No second order client, loop, account database, signal mutation or trade tag.
"""
from contextlib import contextmanager
from datetime import datetime,timedelta,timezone
import hashlib,json,sqlite3
from pathlib import Path
from executor.account_native_client import WorkerPermit,need,h
from executor.daily_probe_ctl import Blocked,utc,stamp
from executor.daily_native_bridge import WorkerLease,read_protected

class OrdinaryAccount:
    def __init__(self,binding,guard,worker_lock,*,control_owner=0,clock=None):
        self.binding,self.guard=dict(binding),guard;self.clock=clock or (lambda:datetime.now(timezone.utc))
        need(binding.get('account_execution_role')=='ORIGINAL_STRATEGY'
             and binding['account_gate_scope'].get('entry_mode')=='STRATEGY'
             and 'daily_config_sha256' not in binding,'ordinary_explicit_role_required')
        self.lease=WorkerLease(worker_lock,Path(guard.state)/'worker.lock')
        self.account=WorkerPermit(binding,guard,control_owner=control_owner,clock=self.clock)
    @contextmanager
    def tx(self):
        self.lease.verify()
        c=sqlite3.connect(self.guard.db,timeout=2)
        try:
            c.execute('PRAGMA synchronous=FULL');c.execute('BEGIN IMMEDIATE')
            yield c;c.commit()
        except BaseException:c.rollback();raise
        finally:c.close()
    def expire_precreate(self):
        """A persisted CREATE_ATTEMPTED is never timed out or refunded."""
        with self.tx() as c:
            rows=c.execute("SELECT client_id,body FROM account_native_requests WHERE phase IN ('REQUESTED','ARMED') LIMIT 129").fetchall()
            need(len(rows)<=128,'ordinary_pending_bound')
            for key,raw in rows:
                body=json.loads(raw)
                if utc(self.clock())>=utc(body['signal_at'])+timedelta(seconds=self.account.cfg['signal_ttl_seconds']):
                    self.account.abort(c,key,'SIGNAL_EXPIRED_WITHOUT_ORIGINAL_CREATE')
    def begin_entry(self,pair,signal_at,direction):
        self.lease.verify();self.expire_precreate()
        if direction!='long':return False,'ordinary_short_not_authorized',None
        allowed,reason=self.guard.allow()
        if not allowed:return False,reason,None
        key=hashlib.sha256(f'{self.binding["run_id"]}|{pair}|{signal_at}|{direction}'.encode()).hexdigest()
        client='qf-'+key[:28]
        with self.tx() as c:
            row=self.account.row(c,client)
            if row and row['phase']!='REQUESTED':return False,'original_signal_already_attempted_or_closed',client
            if c.execute('SELECT 1 FROM signals WHERE key=?',(key,)).fetchone():
                self.account.abort(c,client,'ORIGINAL_SIGNAL_ALREADY_ATTEMPTED');return False,'signal_already_attempted',client
            try:ready=self.account.predispatch(c,client_id=client,slot=signal_at,pair=pair)
            except Blocked as exc:
                self.account.abort(c,client,'PREDISPATCH_REJECTED:'+str(exc));return False,str(exc),client
            if not ready:return False,'WAIT_ROOT_ACCOUNT_PERMIT',client
            # Same transaction: permit ARMED and the ORIGINAL signal reservation.
            c.execute('INSERT INTO signals VALUES(?,?)',(key,stamp(self.clock())))
        return True,key,client
    def finish_entry(self,client):
        # The original method returned/raised, and this sole thread is back.
        # ARMED proves the protected before_create hook was never crossed.
        with self.tx() as c:
            row=self.account.row(c,client)
            if row and row['phase']=='ARMED':self.account.abort(c,client,'ORIGINAL_ENTRY_RETURNED_BEFORE_CREATE')
    def before_create(self,kwargs):
        self.lease.verify()
        signal=self.guard.context.get()
        need(signal and signal.get('kind')=='ENTRY' and signal.get('client_id'),'ordinary_original_entry_context_required')
        self.account.before_create(signal['client_id'],kwargs)
        return signal['client_id']
    def returned(self,client,result):self.account.returned(client,result)
    def unknown(self,client):self.account.unknown(client)

def prepare_ordinary_bridge(binding,guard,lock,*,input_root=Path('/input'),control_owner=0):
    cfg=read_protected(input_root/'account_gate_config.json',owner=control_owner)
    need(h(cfg)==binding['account_gate_config_sha256'] and cfg==binding['account_gate_scope'],'ordinary_config_hash_binding')
    return OrdinaryAccount(binding,guard,lock,control_owner=control_owner)

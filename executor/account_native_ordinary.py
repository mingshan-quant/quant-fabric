"""Ordinary strategy path on the original worker/EntryGuard, shared Root gate.

Wait before the old signal INSERT, not after execute_entry or create_order.
No second order client, loop, account database, signal mutation or trade tag.
"""
from contextlib import closing, contextmanager
from datetime import datetime,timedelta,timezone
from decimal import Decimal,InvalidOperation
import hashlib,json,re,sqlite3
from pathlib import Path
from executor.account_native_client import WorkerPermit,need,h,read_fixed
from executor.daily_probe_ctl import Blocked,utc,stamp
from executor.daily_native_bridge import WorkerLease,read_protected
from executor.position_policy import is_dynamic

# Filled only in Main's fixed, reviewed release after the real signed TEST
# package arrives. Not a request/control/config flag. None enables no incident.
INCIDENT_TARGET_PACKAGE_SHA256='7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe'

def fixed_incident_target(binding):
    package=INCIDENT_TARGET_PACKAGE_SHA256
    if package is None:return False
    need(type(package) is str and re.fullmatch('[0-9a-f]{64}',package),'ordinary_incident_source_pin_invalid')
    # Same existing Consumer.prepare identity, no source_commit/hash cycle.
    run='dry-'+hashlib.sha256((package+':freqtrade2026.9:v1').encode()).hexdigest()[:32]
    package_match=binding['package_sha256']==package;run_match=binding['run_id']==run
    need(package_match==run_match,'ordinary_incident_fixed_target_binding_mismatch')
    return package_match

class OrdinaryAccount:
    def __init__(self,binding,guard,worker_lock,*,control_owner=0,clock=None):
        self.binding,self.guard=dict(binding),guard;self.clock=clock or (lambda:datetime.now(timezone.utc))
        need(binding.get('account_execution_role')=='ORIGINAL_STRATEGY'
             and binding['account_gate_scope'].get('entry_mode')=='STRATEGY'
             and ('daily_config_sha256' not in binding
                  or binding.get('daily_execution_role') == 'OWNER_DAILY_DIAGNOSTIC'),
             'ordinary_explicit_role_required')
        self._fixed_incident_target=fixed_incident_target(self.binding) if binding['mode']=='DRYRUN' else False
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
    def entry_identity(self,pair,signal_at,direction):
        key=hashlib.sha256(f'{self.binding["run_id"]}|{pair}|{signal_at}|{direction}'.encode()).hexdigest()
        return key,'qf-'+key[:28]
    def frozen_request(self,pair,signal_at,direction):
        self.lease.verify();self.expire_precreate()
        _,client=self.entry_identity(pair,signal_at,direction)
        with closing(sqlite3.connect(self.guard.db)) as c, c:
            return self.account.row(c,client)
    def begin_entry(self,pair,signal_at,direction,*,notional=None,fee_rate=None,order_plan=None,position_plan=None,commission_quote=None):
        self.lease.verify();self.expire_precreate()
        if direction not in ('long','short') or (direction=='short'
                and self.binding['mode']!='LIVE' and not is_dynamic(self.binding)):
            return False,'ordinary_direction_not_authorized',None
        allowed,reason=self.guard.allow()
        if not allowed:return False,reason,None
        try:entry_source=self._incident_request_filter(pair,signal_at)
        except (Blocked,KeyError,TypeError,ValueError,AttributeError,OverflowError,InvalidOperation,OSError) as exc:return False,'ordinary_incident_request_rejected:'+str(exc),None
        key,client=self.entry_identity(pair,signal_at,direction)
        with self.tx() as c:
            row=self.account.row(c,client)
            if row and row['phase']!='REQUESTED':return False,'original_signal_already_attempted_or_closed',client
            if c.execute('SELECT 1 FROM signals WHERE key=?',(key,)).fetchone():
                self.account.abort(c,client,'ORIGINAL_SIGNAL_ALREADY_ATTEMPTED');return False,'signal_already_attempted',client
            try:ready=self.account.predispatch(c,client_id=client,slot=signal_at,pair=pair,
                notional=notional,fee_rate=fee_rate,order_plan=order_plan,position_plan=position_plan,commission_quote=commission_quote,entry_source=entry_source)
            except Blocked as exc:
                self.account.abort(c,client,'PREDISPATCH_REJECTED:'+str(exc));return False,str(exc),client
            if not ready:return False,'WAIT_ROOT_ACCOUNT_PERMIT',client
            # Same transaction: permit ARMED and the ORIGINAL signal reservation.
            c.execute('INSERT INTO signals VALUES(?,?)',(key,stamp(self.clock())))
        return True,key,client
    def _incident_request_filter(self,pair,signal_at):
        """Finite Root offer permits REQUESTED creation, never create_order.
        Consumes existing protected entry control, before any request/signal write.
        Mode is selected by the fixed SOURCE pin and protected input binding,
        never by whether this mutable projection happens to retain markers.
        Genuine non-target v1 follows its original flow unchanged.
        """
        control=read_fixed(self.guard.control,self.account.owner,50000)
        account=control.get('account_gate',{})
        if not self._fixed_incident_target:
            need(type(account) is dict and not
              {'risk_kind','incident_request_offer','incident_new_entries_allowed'}&set(account),
              'ordinary_incident_fixed_source_target_required')
            return account.get('entry_source')
        need(type(account) is dict,'ordinary_incident_complete_account_projection')
        need(account.get('risk_kind')=='KEYLESS_TEST_SINGLE_INCIDENT_R3','ordinary_incident_projection_version')
        # G0 guard.allow() is not proof about this independently read G1.
        # Recheck the ORIGINAL entry conditions on the SAME protected object
        # whose finite offer is consumed below; never re-read a different G2.
        now=utc(self.clock());binding=self.guard.binding
        need(control['package_sha256']==binding['package_sha256'] and control['run_id']==binding['run_id']
          and control['observed_at'].endswith('Z') and control['valid_until'].endswith('Z')
          and utc(control['observed_at'])<=now
          and (now-utc(control['observed_at'])).total_seconds()<=20
          and now<utc(control['valid_until']) and now<utc(binding['expires_at'])
          and control['reconciliation']=='PASS' and control['new_entries_allowed'] is True
          and type(account['incident_new_entries_allowed']) is bool and account['incident_new_entries_allowed'] is True,
          'ordinary_incident_current_entry_control_closed')
        equity,day,peak=(Decimal(control[k]) for k in ('equity','day_start_equity','peak_equity'))
        need(all(x.is_finite() and x>0 for x in (equity,day,peak))
          and equity>day*Decimal('.95') and equity>peak*Decimal('.80'),
          'ordinary_incident_current_risk_basis_or_loss_limit')
        offer=account.get('incident_request_offer')
        need(type(offer) is dict and set(offer)=={'schema_version','kind','scope','intent','intent_sha256','expires_at','effective_source_commit'}
          and type(offer['schema_version']) is int and offer['schema_version']==1
          and offer['kind']=='ONE_FROZEN_REQUEST_NOT_ORDER_PERMISSION' and offer['scope']==self.account.scope,
          'ordinary_incident_offer_schema')
        key=hashlib.sha256(f'{self.binding["run_id"]}|{pair}|{signal_at}|long'.encode()).hexdigest()
        expected=self.account.expected('qf-'+key[:28],signal_at,pair)
        deadline=utc(signal_at)+timedelta(seconds=self.account.cfg['signal_ttl_seconds'])
        need(offer['intent']==expected and offer['intent_sha256']==h(expected)
          and offer['effective_source_commit']==self.account.cfg['source_commit']
          and offer['expires_at']==stamp(deadline) and utc(signal_at)<=now<deadline,
          'ordinary_incident_only_frozen_signal')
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

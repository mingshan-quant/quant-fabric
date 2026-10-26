"""One fixed TEST incident compatibility branch, default OFF.
This source candidate has NO activation document/provider pin. Root evidence
provider remains a separate required seam; tests inject it only in private DBs.
No endpoint, scheduler, secondary ledger, LIVE, history rewrite or auto-enable.
"""
from contextlib import closing
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import hashlib,json,os,re,stat,types
from pathlib import Path
from producer.contract_v1 import ContractError
from executor.account_gate_v1 import POLICY,HELD,encoded,digest,number,utc,stamp

SCOPE='["TEST","binance","qfthin-binance-test"]'
OLD_RUN='dry-d1e7d07a8095bf19bd6b7429699bae85'
STOPPED098_RUN='dry-ac32f847c3bac35c295d131eb651bb25'
OLD_PACKAGE='11def540aa512938586b2680fa6f8d01f529f279d97b2a82eac640fa4bbf02a7'
OLD_HELD='qf-cc54b20b955c6c6794ff0c55d242'
BASELINE_SHA='b063689a515b7ef64b685acf04ac2899f8a8169d83a8e6df1ad7b510fba7be78'
STOP_SHA='bf48037662136d0543db409fa4a7413941ce76d1c520120ed3a3eab5ff29b784'
ACTIVATION_PIN_NAME='keyless_test_incident_r3.sha256'  # Future reviewed source may name only the fixed Root pin file, not embed its hash.
ROOT_PROVIDER_SHA256='c403592b03530b677807fcf1655f7bf13ff4415c639a5dd7070b6bf989fa6c61'
BASE_POLICY_SOURCE='5759cbc94d5a63ab80e925f89b687e5f70f23731'
EFFECTIVE_FILES=frozenset({'executor/keyless_test_incident_v1.py','executor/account_gate_v1.py','executor/account_native_root.py',
 'executor/freqtrade_native_supervisor.py','executor/freqtrade_bootstrap.py','executor/account_native_client.py','executor/account_native_ordinary.py'})
INTENT_KEYS={'intent_id','client_order_id','signal_id','signal_at','run_id','package_sha256','execution_version','strategy_id','pair','notional','leverage'}
INTENT_COLUMNS='body,client_order_id,intent_id,order_id,reason,receipt,scope,signal_id,state,strategy_id'

def need(ok,reason):
    if not ok:raise ContractError(reason)
def hashed(raw):return hashlib.sha256(raw).hexdigest()
def parsed(v):return json.loads(v) if isinstance(v,(str,bytes)) else v
def rows(c,query,args=()):
    cur=c.execute(query,args);names=[x[0] for x in cur.description]
    return [dict(zip(names,r)) for r in cur.fetchall()]

def expected_intent(record,signal_at):
    utc(signal_at);pair=record['pairs'][0]
    key=hashed(f'{record["run_id"]}|{pair}|{signal_at}|long'.encode());client='qf-'+key[:28]
    return {'intent_id':client,'client_order_id':client,'signal_id':'sig-'+digest([client,signal_at]),
        'signal_at':signal_at,'run_id':record['run_id'],'package_sha256':record['package_sha256'],
        'execution_version':record['account_gate_scope']['source_commit'],'strategy_id':record['strategy_class'],
        'pair':pair,'notional':'50','leverage':'1'}

def native_incident_entry_allowed(adapter,account):
    if getattr(adapter,'incident',None) is None:return True
    return (account.get('risk_kind')=='KEYLESS_TEST_SINGLE_INCIDENT_R3'
      and type(account.get('incident_new_entries_allowed')) is bool
      and account['incident_new_entries_allowed'] is True)

class IncidentContract:
    """Internal Root object, never constructed from a worker request/facts flag.
    Production construction is only load_optional's fixed protected bytes; the
    missing Root source seam intentionally prevents actual use of this candidate.
    """
    def __init__(self,baseline_raw,document,provider,clock=None):
        need(len(baseline_raw)==214559 and hashed(baseline_raw)==BASELINE_SHA,'incident_complete_baseline')
        self.old=json.loads(baseline_raw);self.doc=document;self.provider=provider
        self.clock=clock or (lambda:datetime.now(timezone.utc));self.frame=None
        required={'schema_version','kind','scope','baseline_sha256','stop_result_sha256','stop_completed_at','target_record','target_prepared_at','target_intent',
          'base_policy_source_commit','effective_source_commit','effective_code_hashes'}
        need(type(document) is dict and set(document)==required and type(document['schema_version']) is int and document['schema_version']==1
          and document['kind']=='SINGLE_KEYLESS_TEST_INCIDENT_R3' and document['scope']==SCOPE
          and document['baseline_sha256']==BASELINE_SHA and document['stop_result_sha256']==STOP_SHA,'incident_document')
        need(document['base_policy_source_commit']==BASE_POLICY_SOURCE and type(document['effective_source_commit']) is str
          and re.fullmatch('[0-9a-f]{40}',document['effective_source_commit']) and document['effective_source_commit']!=BASE_POLICY_SOURCE
          and type(document['effective_code_hashes']) is dict and set(document['effective_code_hashes'])==EFFECTIVE_FILES
          and all(type(v) is str and re.fullmatch('[0-9a-f]{64}',v) for v in document['effective_code_hashes'].values()),'incident_new_effective_source_required')
        utc(document['stop_completed_at']);utc(document['target_prepared_at'])
        self.record=document['target_record'];self.target=document['target_intent']
        self.history=self.old['runs'];self.hids=frozenset(self.history)
        need(len(self.hids)==6 and OLD_RUN in self.hids,'incident_six_history')
        cfg=self.record.get('account_gate_scope',{})
        need(self.record.get('mode')=='DRYRUN' and cfg.get('environment')=='TEST' and cfg.get('live_enabled') is False
          and encoded([cfg.get(k) for k in ('environment','exchange','account_id')])==SCOPE
          and self.record.get('account_execution_role')=='ORIGINAL_STRATEGY' and cfg.get('entry_mode')=='STRATEGY'
          and type(cfg.get('legacy_run_ids')) is list and len(cfg['legacy_run_ids'])==6 and set(cfg['legacy_run_ids'])==self.hids
          and type(cfg.get('signal_ttl_seconds')) is int and 1<=cfg['signal_ttl_seconds']<=120
          and cfg.get('source_commit')==document['effective_source_commit']
          and self.record.get('run_id') not in self.hids and re.fullmatch(r'dry-[0-9a-f]{32}',self.record.get('run_id',''))
          and re.fullmatch('[0-9a-f]{64}',self.record.get('package_sha256','')) and len(self.record.get('pairs',[]))==1,'incident_target_record')
        need(type(self.target) is dict and set(self.target)==INTENT_KEYS
          and self.target==expected_intent(self.record,self.target.get('signal_at','')),'incident_complete_target_schema')
        need(utc(document['target_prepared_at'])<=utc(self.target['signal_at'])<utc(self.record['expires_at']),'incident_target_signature_window')
        self.scope_row=self.old['account_scope_rows'][0];self.basis=parsed(self.scope_row['body'])
        need(len(self.old['account_scope_rows'])==1 and self.scope_row['scope']==SCOPE,'incident_original_scope')
        self.old_rows=self.old['account_intent_rows'];self.old_ids={r['intent_id'] for r in self.old_rows}
        need(len(self.old_rows)==len(self.old_ids)==54 and self.target['intent_id'] not in self.old_ids,'incident_original_intent_set')
        held=[r for r in self.old_rows if r['state'] in HELD]
        need(len(held)==1 and held[0]['intent_id']==OLD_HELD and held[0]['state']=='ORDER_KNOWN'
          and parsed(held[0]['body'])['notional']=='50','incident_held50')
        self.historical_pnl=sum((Decimal(str(t['close_profit_abs'])) for v in self.history.values() for t in v['tables']['trades']),Decimal(0))
        need(self.historical_pnl==Decimal('-.89406564'),'incident_loss_carry')

    def _db(self,c,record,stage):
        need(record==self.record,'incident_exact_record')
        rr=rows(c,'SELECT run_id,status,prepared_at,record FROM runs ORDER BY run_id LIMIT 129')
        need(len(rr)<=128,'incident_scope_bound');assigned=[]
        database=Path(c.execute('PRAGMA database_list').fetchone()[2]);root=database.parent
        root_events={r[0] for r in c.execute('SELECT DISTINCT run_id FROM order_events')}
        for r in rr:
            rec=parsed(r['record']);cfg=rec.get('account_gate_scope')
            package=rec.get('package_sha256')
            need(type(package) is str and re.fullmatch('[0-9a-f]{64}',package),'incident_retained_package_path')
            try:scope=None if cfg is None else encoded([cfg[k] for k in ('environment','exchange','account_id')])
            except (KeyError,TypeError):raise ContractError('incident_retained_scope_invalid') from None
            if cfg is not None:
                need(type(cfg) is dict and cfg.get('environment') in ('TEST','LIVE')
                  and all(type(cfg.get(k)) is str and re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}',cfg[k]) for k in ('exchange','account_id')),
                  'incident_retained_scope_invalid')
            if r['run_id']=='dry-922591aa0b526f186e1bdec352af78f6':
                skip=getattr(self.provider,'inactive_row',None)
                if callable(skip)and skip(c,r,root_events):continue
            if r['run_id']==STOPPED098_RUN:
                stopped=getattr(self.provider,'stopped098_row',None)
                if callable(stopped)and stopped(c,r,root_events):continue
            if r['run_id'] in self.hids or scope==SCOPE:assigned.append(r)
            elif scope is None:
                state=root/package/'state'
                never_started=(r['status']=='PREPARED' and not (state/'trades.dryrun.sqlite').exists()
                  and not (state/'loaded_runtime.json').exists() and r['run_id'] not in root_events)
                need(never_started,'account_unassigned_executed_run')
        ids=[r['run_id'] for r in assigned]
        need(len(ids)==len(set(ids))==7 and set(ids)==self.hids|{record['run_id']},'incident_H_union_T')
        for r in assigned:
            if r['run_id'] in self.hids:
                old=self.history[r['run_id']]['run']
                need(parsed(r['record'])==parsed(old['record']) and r['status']==old['status'] and r['prepared_at']==old['prepared_at'],'incident_history_run_unchanged')
            else:
                # First real observe occurs before serve promotes STARTING to RUNNING.
                # Only view may inspect STARTING; check() still requires the full
                # loaded child/provider facts. Transaction checkpoints stay RUNNING.
                allowed=(('PREPARED','STARTING','RUNNING') if stage=='native_slot'
                         else ('STARTING','RUNNING') if stage=='view' else ('RUNNING',))
                need(r['status'] in allowed and r['prepared_at']==self.doc['target_prepared_at'] and parsed(r['record'])==record,'incident_target_authoritative')
        scopes=rows(c,'SELECT body,policy_hash,scope FROM account_gate_scope WHERE scope=?',(SCOPE,))
        need(scopes==[self.scope_row],'incident_original_basis_unchanged')
        all_intents=rows(c,'SELECT '+INTENT_COLUMNS+' FROM account_gate_intents WHERE scope=? ORDER BY intent_id',(SCOPE,))
        old=[r for r in all_intents if r['intent_id'] in self.old_ids]
        need(sorted(old,key=lambda x:x['intent_id'])==sorted(self.old_rows,key=lambda x:x['intent_id']),'incident_original54_unchanged')
        target=[r for r in all_intents if r['intent_id'] not in self.old_ids]
        need(len(target)<=1 and all(r['intent_id']==self.target['intent_id'] for r in target),'incident_only_target_delta')
        if target:
            body=parsed(target[0]['body']);expected=self.body()
            need(body==expected and target[0]['scope']==SCOPE and target[0]['client_order_id']==self.target['client_order_id']
              and target[0]['signal_id']==self.target['signal_id'] and target[0]['strategy_id']==self.target['strategy_id'],'incident_target_delta_body')
        return target

    def body(self):
        return {**self.target,'expires_at':stamp(utc(self.target['signal_at'])+timedelta(seconds=self.record['account_gate_scope']['signal_ttl_seconds'])),
          'policy_sha256':self.scope_row['policy_hash'],'scope':SCOPE}

    def check(self,c,record,stage):
        target=self._db(c,record,stage);f=self.provider.capture(c,record,stage)
        now=self.clock();at=utc(f['sampled_at'])
        need(utc(self.doc['stop_completed_at'])<=at<=now and (now-at).total_seconds()<=20,'incident_fresh_after_real_stop')
        need(f['stop_result_sha256']==STOP_SHA and f['old_kernel_reappeared']==[] and f['old_run_cgroup_members']==[]
          and f['old_restart_sources']==[],'incident_nonreplay')
        need(f['history_tables']=={rid:v['tables_sha256'] for rid,v in self.history.items()}
          and f['actual_config_dry_run'] is True and f['actual_runmode']=='DRY_RUN' and f['credential_keys_present']==[]
          and f['external_order_sources']==[] and f['sdk_pins_verified'] is True,'incident_root_source_boundary')
        need(f['effective_source_commit']==self.doc['effective_source_commit']
          and f['effective_code_hashes']==self.doc['effective_code_hashes'],'incident_effective_consumer_source')
        if stage=='native_slot':need(f['target_prepared_source_verified'] is True,'incident_target_prepared_source')
        else:need(f['target_record_config_loaded'] is True and f['target_stoploss_on_exchange'] is False,'incident_loaded_target_guard')
        need(now.date().isoformat()==self.basis['risk_day'],'incident_no_day_reset')
        self.target_root_state=target[0]['state'] if target else None
        self._local_facts(f)
        return f,target

    def _local_facts(self,f):
        # Absence is not an empty journal. All five facts must come from the
        # same complete protected capture, including before the first request.
        keys={'local_phase','local_request_body','local_order_id','signal_consumed','native_dispatches'}
        need(type(f) is dict and keys<=set(f),'incident_complete_local_facts')
        phase,body,order=f['local_phase'],f['local_request_body'],f['local_order_id']
        need((phase is None or type(phase) is str and bool(phase))
          and (body is None or type(body) is dict)
          and (order is None or type(order) is str and bool(order))
          and type(f['signal_consumed']) is bool and type(f['native_dispatches']) is list,
          'incident_typed_local_facts')
        return (phase,body,order,f['signal_consumed'],f['native_dispatches'])

    def native_slot(self,c,record,other_rows):
        self.check(c,record,'native_slot')
        if len(other_rows)==2 and sorted(tuple(r)for r in other_rows)==sorted(((OLD_RUN,),(STOPPED098_RUN,))):
            stopped=getattr(self.provider,'stopped098_slot',None)
            need(callable(stopped)and stopped(c,record)is True,'incident_stopped098_exact_slot_proof')
            return
        need(len(other_rows)==1 and other_rows[0][0]==OLD_RUN,'incident_exact_native_slot_exception')

    def entry_reason(self,gate,c,body,notional,leverage,executing,checkpoint):
        try:
            need(gate.mode=='TEST' and gate.scope==SCOPE and body==self.body(),'incident_exact_original_intent')
            need(checkpoint in ('reserve','begin_submit','revalidate'),'incident_checkpoint')
            f,target=self.check(c,self.record,checkpoint)
            need(0<notional<=50 and leverage==1,'incident_order_cap')
            now=self.clock();need(utc(body['signal_at'])<=now<utc(body['expires_at']) and now<utc(self.record['expires_at']),'incident_original_signal_or_signature_expired')
            expected_state={'reserve':None,'begin_submit':'RESERVED','revalidate':'SUBMITTING'}[checkpoint]
            need((not target if expected_state is None else len(target)==1 and target[0]['state']==expected_state and target[0]['order_id'] is None),'incident_unknown_result_query_only')
            need(f['local_request_body']==self.target and f['local_phase']=='REQUESTED' and f['local_order_id'] is None
              and f['signal_consumed'] is False and f['native_dispatches']==[],'incident_original_local_REQUESTED')
            need(self.frame is not None and f['target_snapshot_sha256']==self.frame['snapshot_sha256'],'incident_target_snapshot_changed')
            view=self.risk_view(f)
            need(not view['day_halt'] and not view['drawdown_halt'],'incident_existing_halt')
            # Old50 is excluded only from executable-slot count, NEVER money.
            margin=number(view['position_margin'])+Decimal(50)+notional/leverage
            pair=number(view['pair_notionals'].get(body['pair'],'0'))+Decimal(50)+notional
            need(margin<=gate.caps['max_total_margin'] and pair<=gate.caps['max_pair_notional'],'incident_financial_caps')
            return None
        except (ContractError,KeyError,ValueError) as exc:return str(exc) if isinstance(exc,ContractError) else 'incident_source_wait'

    def risk_view(self,f):
        need(self.frame is not None and (self.clock()-utc(self.frame['at'])).total_seconds()<=20,'incident_frame_stale')
        target=self.frame['target_view'];eq=Decimal(500)+self.historical_pnl+number(target['equity'])-500
        peak=max(number(self.basis['peak_equity']),eq,number(target['peak_equity'])+self.historical_pnl)
        day=number(self.basis['day_start_equity']);b=self.basis
        now=self.clock();deadline=utc(self.target['signal_at'])+timedelta(seconds=self.record['account_gate_scope']['signal_ttl_seconds'])
        request_window=(utc(self.target['signal_at'])<=now<deadline and now<utc(self.record['expires_at']))
        phase,body,order,consumed,dispatches=self._local_facts(f)
        clean=(order is None and consumed is False and dispatches==[])
        empty=(phase is None and body is None)
        requested=(phase=='REQUESTED' and body==self.target)
        request_only=(self.target_root_state is None and (empty or requested))
        reserved=(self.target_root_state in ('RESERVED','SUBMITTING') and requested)
        allowed=request_window and clean and (request_only or reserved)
        offer={'schema_version':1,'kind':'ONE_FROZEN_REQUEST_NOT_ORDER_PERMISSION','scope':SCOPE,'intent':self.target,
          'intent_sha256':digest(self.target),'expires_at':stamp(deadline),'effective_source_commit':self.doc['effective_source_commit']}
        return {'equity':str(eq),'day_start_equity':str(day),'peak_equity':str(peak),'risk_day':b['risk_day'],
            'day_halt':b['day_halt'] or eq<=day*Decimal('.95'),'drawdown_halt':b['drawdown_halt'] or eq<=peak*Decimal('.8'),
            'position_margin':self.frame['position_margin'],'pair_notionals':self.frame['pair_notionals'],
            'live_enabled':False,'risk_kind':'KEYLESS_TEST_SINGLE_INCIDENT_R3','historical_reconciliation':'UNVERIFIED',
            'native_history_reconciled':False,'incident_held_notional':'50',
            'base_policy_source_commit':BASE_POLICY_SOURCE,'effective_source_commit':self.doc['effective_source_commit'],
            'target_dispatch_state':self.target_root_state,
            'incident_new_entries_allowed':allowed,
            'incident_request_offer':offer if allowed else None}

    def full_scope(self,adapter,snapshot,control,quote_source,collector,quotes):
        from executor.freqtrade_supervisor import risk_control
        from executor.account_native_root import connect_ro
        with closing(connect_ro(adapter.consumer.db,adapter.owner)) as c:f,_=self.check(c,adapter.record,'view')
        need(snapshot.get('source')=='native_freqtrade_sqlite_readonly' and control['reconciliation']=='PASS','incident_target_strict_collector')
        need(f['target_snapshot_sha256']==snapshot['snapshot_sha256'],'incident_target_snapshot_changed')
        quotes=dict(quotes or quote_source(adapter.record['pairs']))
        target=risk_control(snapshot,quotes,adapter.record,control,now=self.clock())
        need(target['reconciliation']=='PASS','incident_target_controller')
        margin=sum((Decimal(str(t['stake_amount'])) for t in snapshot['trades'] if t['is_open']),Decimal(0));notionals={}
        for t in snapshot['trades']:
            if t['is_open']:notionals[t['pair']]=str(Decimal(str(t['amount']))*Decimal(str(quotes[t['pair']]['mark'])))
        self.frame={'at':stamp(self.clock()),'target_view':target,'position_margin':str(margin),'pair_notionals':notionals,'snapshot_sha256':snapshot['snapshot_sha256']}
        account=self.risk_view(f)
        observation={'observed_at':self.frame['at'],'source_sha256':digest({'history':BASELINE_SHA,'target':snapshot['snapshot_sha256'],'frame':self.frame}),
          'equity':account['equity'],'source_kind':'KEYLESS_TEST_INCIDENT_RISK_NOT_RECONCILIATION','reconciled':False}
        # Deliberately only strict target enters original automatic reconcile.
        bundle={adapter.record['run_id']:{'record':adapter.record,'snapshot':snapshot,'prior':control,
          'state_path':adapter.base/'state','status':'RUNNING'}}
        return observation,account,bundle

    def reconcile_targets(self,adapter,held,bundle):
        need(set(bundle)=={self.record['run_id']},'incident_reconcile_target_only')
        return [b for b in held if b['intent_id']==self.target['intent_id']]
    def assert_mutable_intent(self,intent_id):
        need(intent_id==self.target['intent_id'],'incident_old_held_immutable')

def load_optional(consumer,record):
    """Production opt-in cannot run until fixed Root bytes/provider are reviewed.
    No worker/config/request flag can choose this branch. Default is original v1.
    """
    directory=Path(consumer.directory)/OLD_PACKAGE/'control'
    path=directory/'keyless_test_incident_r3.json'
    if not path.exists():return None
    need(os.geteuid()==0 and ACTIVATION_PIN_NAME=='keyless_test_incident_r3.sha256' and type(ROOT_PROVIDER_SHA256) is str,'incident_root_activation_not_frozen')
    ds=directory.lstat();need(directory.resolve(strict=True)==directory and stat.S_ISDIR(ds.st_mode) and ds.st_uid==0 and not ds.st_mode&0o022,'incident_protected_control_directory')
    def read(p,cap,pin=None,private=False):
        st=p.lstat();need(p.resolve(strict=True)==p and stat.S_ISREG(st.st_mode) and st.st_uid==0
          and st.st_nlink==1 and not st.st_mode&0o022 and 0<st.st_size<=cap
          and (not private or stat.S_IMODE(st.st_mode)==0o600),'incident_protected_source')
        raw=p.read_bytes();need(len(raw)==st.st_size and (pin is None or hashed(raw)==pin),'incident_source_pin');return raw
    # Separate Root-owned config pin prevents document <-> code-hash cycles.
    # No request/caller may supply this path, expected hash, or activation mode.
    activation=read(directory/ACTIVATION_PIN_NAME,65,private=True).decode('ascii').strip()
    need(re.fullmatch('[0-9a-f]{64}',activation),'incident_activation_pin')
    doc=json.loads(read(path,50000,activation,private=True))
    if record['run_id']!=doc['target_record']['run_id']:return None
    release=Path(__file__).resolve().parents[1]
    need(release.name==doc['effective_source_commit'],'incident_fixed_release_source')
    need(set(doc['effective_code_hashes'])==EFFECTIVE_FILES,'incident_effective_manifest')
    for member,pin in doc['effective_code_hashes'].items():read(release/member,100000,pin)
    source=Path(__file__).with_name('keyless_test_incident_root_source_v1.py')
    raw=read(source,100000,ROOT_PROVIDER_SHA256);module=types.ModuleType('fixed_incident_root_source');module.__file__=str(source);exec(compile(raw,str(source),'exec'),module.__dict__)
    baseline=module.read_original_baseline(BASELINE_SHA)
    return IncidentContract(baseline,doc,module.build_root_provider(consumer,doc))

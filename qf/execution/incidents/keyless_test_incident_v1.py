"""One fixed TEST incident compatibility branch, default OFF.
This source candidate has NO activation document/provider pin. Root evidence
provider remains a separate required seam; tests inject it only in private DBs.
No endpoint, scheduler, secondary ledger, LIVE, history rewrite or auto-enable.
"""
from contextlib import closing, contextmanager
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import hashlib,json,os,re,stat,types,time,threading,sqlite3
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
ROOT_PROVIDER_SHA256='6adbc4539da627a9ebd49d05132d755a80a8cf863e8790861bc43fbe3d7098b8'
BASE_POLICY_SOURCE='5759cbc94d5a63ab80e925f89b687e5f70f23731'
EFFECTIVE_FILES=frozenset({'executor/keyless_test_incident_v1.py','executor/account_gate_v1.py','executor/account_native_root.py',
 'executor/freqtrade_native_supervisor.py','executor/freqtrade_bootstrap.py','executor/account_native_client.py','executor/account_native_ordinary.py'})
EXECUTION_SOURCE='89e20756a30d27443376825cf159ec69c0c97a81'
EXECUTION_MANIFEST={'bytes':5952,'sha256':'b64bf696a19af08dea6fecca038aa23473aadf7d2a17f3b84ee9f51de82729bc'}
WARM_RUN='dry-2fb8de446a2c0d00ea8ef5245642c9cf'
WARM_PACKAGE='7ef78b4d8f343bdf0ca0b4d2dfab7d28577f44cbc1c318bb1f3c63df62fd31fe'
INTENT_KEYS={'intent_id','client_order_id','signal_id','signal_at','run_id','package_sha256','execution_version','strategy_id','pair','notional','leverage'}
INTENT_COLUMNS='body,client_order_id,intent_id,order_id,reason,receipt,scope,signal_id,state,strategy_id'

class FinalSampleExpired(ContractError):
    """Freshness wait only; no incident-health or financial reset."""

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
        self.clock=clock or (lambda:datetime.now(timezone.utc));self.frame=None;self._batch=None
        required={'schema_version','kind','scope','baseline_sha256','stop_result_sha256','stop_completed_at','target_record','target_prepared_at','target_intent',
          'base_policy_source_commit','effective_source_commit','effective_code_hashes'}
        self.warm=type(document)is dict and document.get('schema_version')==2
        extra={'execution_source_commit','execution_manifest','warm_health_reference'} if self.warm else set()
        need(type(document) is dict and set(document)==required|extra and type(document['schema_version']) is int
          and document['schema_version']==(2 if self.warm else 1)
          and document['kind']==('SINGLE_KEYLESS_TEST_INCIDENT_R44_WARM_V2' if self.warm else 'SINGLE_KEYLESS_TEST_INCIDENT_R3') and document['scope']==SCOPE
          and document['baseline_sha256']==BASELINE_SHA and document['stop_result_sha256']==STOP_SHA,'incident_document')
        need(document['base_policy_source_commit']==BASE_POLICY_SOURCE and type(document['effective_source_commit']) is str
          and re.fullmatch('[0-9a-f]{40}',document['effective_source_commit']) and document['effective_source_commit']!=BASE_POLICY_SOURCE
          and type(document['effective_code_hashes']) is dict and set(document['effective_code_hashes'])==EFFECTIVE_FILES
          and all(type(v) is str and re.fullmatch('[0-9a-f]{64}',v) for v in document['effective_code_hashes'].values()),'incident_new_effective_source_required')
        if self.warm:
            need(document['execution_source_commit']==EXECUTION_SOURCE and document['execution_manifest']==EXECUTION_MANIFEST
              and document['effective_source_commit']!=EXECUTION_SOURCE and provider.warm is True
              and type(document['warm_health_reference'])is dict
              and set(document['warm_health_reference'])=={'bytes','sha256'}
              and type(document['warm_health_reference']['bytes'])is int and 0<document['warm_health_reference']['bytes']<=100000
              and re.fullmatch('[0-9a-f]{64}',document['warm_health_reference']['sha256']), 'incident_exact_warm_document')
        self.execution_source=document['execution_source_commit'] if self.warm else document['effective_source_commit']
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
          and cfg.get('source_commit')==self.execution_source
          and (not self.warm or self.record.get('package_sha256')==WARM_PACKAGE and self.record.get('run_id')==WARM_RUN)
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
        need(not self.warm or stage!='native_slot','incident_warm_no_cold_or_start')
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
                recovering=(self.warm and stage=='view' and r['status']=='UNVERIFIED')
                if recovering:need(self.provider.warm_row(c,record,stage)is True,'incident_exact_warm_row')
                need((r['status'] in allowed or recovering) and r['prepared_at']==self.doc['target_prepared_at'] and parsed(r['record'])==record,'incident_target_authoritative')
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
        target=self._db(c,record,stage)
        if self._batch is None:f=self.provider.capture(c,record,stage)
        else:f=self._batch_facts(c,record,stage)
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
        if self.warm:
            need(type(f.get('warm_recovery_pending'))is bool,'incident_warm_complete_health_fact')
            self.recovering=f['warm_recovery_pending']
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
        need(self.frame is not None and 0<=(self.clock()-utc(self.frame['at'])).total_seconds()<=20,'incident_frame_stale')
        if 'deadline' in self.frame:self.final_sample_fresh()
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
        allowed=request_window and clean and (request_only or reserved) and not getattr(self,'recovering',False)
        offer={'schema_version':1,'kind':'ONE_FROZEN_REQUEST_NOT_ORDER_PERMISSION','scope':SCOPE,'intent':self.target,
          'intent_sha256':digest(self.target),'expires_at':stamp(deadline),'effective_source_commit':self.execution_source}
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
        from executor.account_native_root import connect_ro
        began=self.clock();mono=time.monotonic()
        with closing(connect_ro(adapter.consumer.db,adapter.owner)) as c:f,_=self.check(c,adapter.record,'view')
        need(snapshot.get('source')=='native_freqtrade_sqlite_readonly' and control['reconciliation']=='PASS','incident_target_strict_collector')
        need(f['target_snapshot_sha256']==snapshot['snapshot_sha256'],'incident_target_snapshot_changed')
        snapshot=self._fresh_frame(adapter,f,control,quote_source,collector,began,mono)
        account=self.risk_view(f)
        observation={'observed_at':self.frame['at'],'source_sha256':digest({'history':BASELINE_SHA,'target':snapshot['snapshot_sha256'],'frame':self.frame}),
          'equity':account['equity'],'source_kind':'KEYLESS_TEST_INCIDENT_RISK_NOT_RECONCILIATION','reconciled':False}
        bundle={adapter.record['run_id']:{'record':adapter.record,'snapshot':snapshot,'prior':control,
          'state_path':adapter.base/'state','status':'RUNNING'}}
        return observation,account,bundle

    def _fresh_frame(self,adapter,f,control,quote_source,collector,began,mono):
        from executor.freqtrade_supervisor import risk_control
        # Actual new DB/HTTP reads after the complete original capture. Never
        # relabel the incoming snapshot or quote timestamps.
        sampled_begin=self.clock();sampled_mono=time.monotonic()
        snapshot=collector(adapter.base/'state',adapter.record)
        need(snapshot.get('source')=='native_freqtrade_sqlite_readonly'
          and snapshot['snapshot_sha256']==f['target_snapshot_sha256'],'incident_final_snapshot_changed')
        quotes=quote_source(adapter.record['pairs']);sampled=self.clock()
        need(set(quotes)==set(adapter.record['pairs']),'incident_final_quote_pairs')
        frozen={}
        for pair,q in quotes.items():
            need(type(q.get('raw_sha256')) is str and re.fullmatch('[0-9a-f]{64}',q['raw_sha256'])
              and utc(q['observed_at'])<=utc(q['collected_at'])<=sampled,'incident_final_quote_source')
            frozen[pair]={k:str(v) for k,v in q.items()}
        target=risk_control(snapshot,quotes,adapter.record,control,now=sampled)
        target['new_entries_allowed'] = target['new_entries_allowed'] and control.get('new_entries_allowed') is True
        if control.get('capacity_blocker'):target['capacity_blocker']=control['capacity_blocker'];target['new_entries_allowed']=False
        margin=sum((Decimal(str(t['stake_amount'])) for t in snapshot['trades'] if t['is_open']),Decimal(0));notionals={}
        for t in snapshot['trades']:
            if t['is_open']:notionals[t['pair']]=str(Decimal(str(t['amount']))*Decimal(str(quotes[t['pair']]['mark'])))
        deadline=min([utc(target['valid_until']),utc(f['sampled_at'])+timedelta(seconds=20),utc(adapter.record['expires_at'])]
                     +[utc(q['observed_at'])+timedelta(seconds=20) for q in quotes.values()])
        target['valid_until']=stamp(min(utc(target['valid_until']),deadline))
        self.frame={'at':stamp(sampled),'target_view':target,'position_margin':str(margin),'pair_notionals':notionals,
          'snapshot_sha256':snapshot['snapshot_sha256'],'quotes':frozen,'sample_started_at':stamp(sampled_begin),'facts_sampled_at':f['sampled_at'],'deadline':stamp(deadline)}
        if getattr(self,'recovering',False):target['new_entries_allowed']=False;target['warm_health_pending']=True
        self._frame_mono=sampled_mono
        self.final_sample_fresh()
        return snapshot

    def final_sample_fresh(self):
        f=self.frame;now=self.clock()
        if not(f and 'deadline' in f and 0<=(now-utc(f['sample_started_at'])).total_seconds()<=20
          and 0<=(now-utc(f['facts_sampled_at'])).total_seconds()<=20
          and 0<=time.monotonic()-self._frame_mono<=20 and utc(f['at'])<=now<utc(f['deadline'])
          and all(0<=(now-utc(q['observed_at'])).total_seconds()<=20 for q in f['quotes'].values())):
            raise FinalSampleExpired('incident_final_sample_expired')
        return now

    def _batch_facts(self,c,record,stage):
        b=self._batch
        try:
            need(b is not None and c is b['connection'] and c.in_transaction
              and threading.get_ident()==b['thread'] and record==self.record and not b['poison'],
              'incident_batch_scope')
            need(b['cursor']<len(b['stages']) and stage==b['stages'][b['cursor']],'incident_batch_stage')
            self.final_sample_fresh();b['cursor']+=1
            return json.loads(encoded(b['facts']))
        except BaseException:
            if b is not None:b['poison']=True
            raise

    @contextmanager
    def request_batch(self,c,adapter,control,quote_source,collector):
        need(self._batch is None and c.in_transaction and adapter.incident is self,
          'incident_batch_nested_or_unlocked')
        began=self.clock();mono=time.monotonic();self.frame=None
        # Only a never-dispatched REQUESTED target uses this path. Reconcile
        # and all other worker phases stay on the original update path.
        target=self._db(c,self.record,'reserve')
        state=target[0]['state'] if target else None
        stages={None:['reserve','begin_submit','revalidate'],
          'RESERVED':['begin_submit','revalidate'],'SUBMITTING':['revalidate']}
        need(state in stages,'incident_batch_unknown_query_only')
        facts,_=self.check(c,self.record,'reserve')
        anchor={'identity':facts['target_runtime_identity'],'config_sha256':facts['target_runtime_config_sha256']}
        need(type(anchor['identity']) is dict and type(anchor['config_sha256']) is str,'incident_batch_runtime_anchor')
        need(self._local_facts(facts)==('REQUESTED',self.target,None,False,[]),'incident_batch_requested_only')
        snapshot=self._fresh_frame(adapter,facts,control,quote_source,collector,began,mono)
        need(not snapshot['trades'] and not snapshot['orders'],'incident_batch_no_execution')
        self._batch={'connection':c,'thread':threading.get_ident(),'stages':stages[state],'cursor':0,
          'facts':json.loads(encoded(facts)),'runtime':anchor,'poison':False,'finished':False}
        batch=self._batch
        def no_transaction_change(action,*unused):
            if action in (sqlite3.SQLITE_TRANSACTION,sqlite3.SQLITE_SAVEPOINT):
                batch['poison']=True;return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        c.set_authorizer(no_transaction_change)
        try:
            yield
            need(not self._batch['poison'] and self._batch['finished'],'incident_batch_not_finalized')
        except BaseException:
            self.frame=None;self._frame_mono=None
            raise
        finally:
            c.set_authorizer(None);self._batch=None

    def refresh_request_batch(self,c,adapter,control,quote_source,collector):
        b=self._batch
        need(b is not None and c is b['connection'] and c.in_transaction and not b['poison']
          and threading.get_ident()==b['thread'] and b['cursor']==len(b['stages']),
          'incident_batch_refresh_scope')
        # Real complete original capture again, not a renewed timestamp on b.
        # Original Provider bounds this individual scan and repeats ALL facts.
        self._batch=None
        try:fresh,_=self.check(c,self.record,'revalidate')
        finally:self._batch=b
        need(not b['poison'] and c.in_transaction,'incident_batch_refresh_scope')
        need(fresh['target_runtime_identity']==b['runtime']['identity']
          and fresh['target_runtime_config_sha256']==b['runtime']['config_sha256'],
          'incident_batch_runtime_changed')
        fields=('target_snapshot_sha256','local_phase','local_request_body','local_order_id','signal_consumed','native_dispatches')
        need(all(fresh[k]==b['facts'][k] for k in fields),'incident_batch_journal_changed')
        self._fresh_frame(adapter,fresh,control,quote_source,collector,self.clock(),time.monotonic())
        b['facts']=json.loads(encoded(fresh));b['stages']=['revalidate'];b['cursor']=0

    def finish_request_batch(self,c,allowed):
        b=self._batch
        need(b is not None and c is b['connection'] and c.in_transaction and not b['poison']
          and threading.get_ident()==b['thread'],'incident_batch_finish_scope')
        if allowed:need(b['cursor']==len(b['stages']),'incident_batch_missing_checkpoint')
        # A complete second capture just revalidated histories/sources/restarts;
        # mutable target/kernel facts are reread after final actual DB/HTTP reads.
        runtime=self.provider.target_runtime(c,'revalidate')
        need(runtime['identity']==b['runtime']['identity'] and digest(runtime['config'])==b['runtime']['config_sha256'],
          'incident_batch_runtime_changed')
        journal=self.provider.target_journal()
        need(all(journal[k]==b['facts'][k] for k in journal),'incident_batch_journal_changed')
        final=self._db(c,self.record,'revalidate')
        self.target_root_state=final[0]['state'] if final else None
        self.final_sample_fresh()
        b['finished']=True

    @contextmanager
    def health_promotion(self,c,record):
        need(self.warm and getattr(self,'recovering',False) and c.in_transaction,'incident_warm_promotion_scope')
        began=self.clock();mono=time.monotonic();poison=[False]
        def original_transaction_only(action,*unused):
            if action in (sqlite3.SQLITE_TRANSACTION,sqlite3.SQLITE_SAVEPOINT):
                poison[0]=True;return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        c.set_authorizer(original_transaction_only)
        try:
            self.check(c,record,'view')
            need(self.recovering,'incident_warm_original_unverified_required')
            self.provider.warm_root(c,allow_running=False)
            yield
            need(c.in_transaction and not poison[0],'incident_warm_transaction_changed')
            self.provider.warm_root(c,allow_running=True)
            self.check(c,record,'view')
            need(not self.recovering,'incident_warm_original_serve_status_required')
            self.provider.warm_promotion_tail(c)
            need(c.in_transaction and not poison[0]
              and 0<=(self.clock()-began).total_seconds()<=60 and 0<=time.monotonic()-mono<=60,
              'incident_warm_promotion_tail_expired')
        finally:c.set_authorizer(None)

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

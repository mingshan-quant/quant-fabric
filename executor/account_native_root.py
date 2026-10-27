"""Root adapter in the ORIGINAL native observer; no new process or database."""
from contextlib import closing
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import json,os,re,sqlite3,stat
from pathlib import Path
from producer.contract_v1 import ContractError
from executor.account_gate_v1 import AccountGate,POLICY,HELD,encoded,digest,stamp,utc,number
from executor.account_native_client import (read_fixed,atomic,h,cancel_pair,
    cancel_model_pair,unposted_model,MODEL_DELETE_SDK_FILES)
from executor.freqtrade_supervisor import collect_native,risk_control


def need(ok,why):
    if not ok:raise ContractError(why)


def connect_ro(path,owner):
    path=Path(path);st=path.lstat()
    need(path.resolve()==path and stat.S_ISREG(st.st_mode) and st.st_nlink==1
         and st.st_uid==owner and not st.st_mode&0o022,'account_original_SQLite_identity')
    c=sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=2)
    c.execute('PRAGMA query_only=ON');c.execute('PRAGMA trusted_schema=OFF');return c


def native_time(value):
    need(type(value) is str,'account_native_time_missing')
    value=datetime.fromisoformat(value.replace('Z','+00:00'))
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class NativeAccountRoot:
    def __init__(self,consumer,record,*,worker_uid=65532,clock=None):
        self.consumer,self.record=consumer,record;self.cfg=record['account_gate_scope']
        self.uid=worker_uid;self.clock=clock or (lambda:datetime.now(timezone.utc))
        from executor.keyless_test_incident_v1 import load_optional
        self.incident=load_optional(consumer,record)
        self.retired_history=(_isolated_reference(consumer,record) if self.incident is None else None)
        self.entry_mode=self.cfg.get('entry_mode','DAILY')
        role_ok=(self.entry_mode=='DAILY' and record.get('daily_execution_role')=='OWNER_DAILY_DIAGNOSTIC'
            or self.entry_mode=='STRATEGY' and record.get('account_execution_role')=='ORIGINAL_STRATEGY' and 'daily_config_sha256' not in record)
        need(role_ok
             and record['mode']=='DRYRUN' and self.cfg['environment']=='TEST'
             and self.cfg['adapter_status'] in ('TEST_DAILY_NATIVE_BRIDGE_V1','TEST_NATIVE_SHARED_BRIDGE_V2'),'account_original_TEST_daily_only')
        policy={**POLICY,'signal_ttl_seconds':self.cfg['signal_ttl_seconds']}
        self.gate=AccountGate(consumer.db,environment='TEST',exchange=self.cfg['exchange'],
                              account_id=self.cfg['account_id'],policy=policy,clock=self.clock,incident=self.incident)
        self.owner=Path(consumer.db).stat().st_uid
        self.base=Path(consumer.directory)/record['package_sha256']
    def _record_scope(self,r):
        cfg=r.get('account_gate_scope')
        return None if cfg is None else encoded([cfg[k] for k in ('environment','exchange','account_id')])
    def full_scope(self,current_snapshot,current_control,quote_source,*,collector=collect_native,quotes=None):
        if self.incident is not None:return self.incident.full_scope(self,current_snapshot,current_control,quote_source,collector,quotes)
        now=self.clock();day=now.date().isoformat();root=Path(self.consumer.directory)
        retired=getattr(self,'retired_history',None)
        with closing(connect_ro(self.consumer.db,self.owner)) as c:
            if retired is not None:
                c.execute('BEGIN')
                _isolated_history_guard(self.consumer,self.record,c,retired,stage='view',uid=self.uid)
            rows=c.execute('SELECT run_id,status,record FROM runs ORDER BY run_id LIMIT 129').fetchall()
            root_events={r[0] for r in c.execute('SELECT DISTINCT run_id FROM order_events')}
        if retired is not None:now=self.clock();day=now.date().isoformat()
        need(len(rows)<=128,'account_scope_run_bound')
        legacy=set(self.cfg['legacy_run_ids']);ids={r[0] for r in rows}
        need(legacy<=ids,'account_legacy_scope_ID_missing')
        bundle={};required_pairs=set();evidence=[]
        for rid,status,raw in rows:
            r=json.loads(raw)
            need(type(r.get('package_sha256')) is str and re.fullmatch('[0-9a-f]{64}',r['package_sha256']), 'account_retained_package_path')
            base=root/r['package_sha256'];state=base/'state'
            scope=self._record_scope(r)
            if scope is None and retired is not None:scope=retired['ownership'].get(rid)
            assigned=scope==self.gate.scope or rid in legacy
            has_db=(state/'trades.dryrun.sqlite').exists()
            never_started=status=='PREPARED' and not has_db and not (state/'loaded_runtime.json').exists() and rid not in root_events
            if not assigned:
                need(scope is not None or never_started,'account_unassigned_executed_run')
                continue
            need(r.get('mode')=='DRYRUN' and r.get('run_id')==rid,'account_retained_run_identity')
            if never_started:
                evidence.append({'run_id':rid,'state':'PREPARED_NOT_RUN','record_sha256':digest(r)});continue
            need(has_db,'account_retained_native_ledger_missing')
            snap=current_snapshot if rid==self.record['run_id'] else collector(state,r)
            need(snap.get('source')=='native_freqtrade_sqlite_readonly','account_original_collector_required')
            if not (snap['trades'] or snap['orders']) and rid in root_events:
                self.cancelled_empty_history(r,state)
            if rid==self.record['run_id']:prior=current_control
            else:
                path=base/'control/entry_gate.json'
                prior=read_fixed(path,self.owner) if path.exists() else None
                if snap['trades'] or snap['orders']:
                    need(prior and prior.get('run_id')==rid and prior.get('package_sha256')==r['package_sha256']
                         and prior.get('snapshot_sha256')==snap['snapshot_sha256'], 'account_retained_risk_basis_unbound')
            required_pairs.update(r['pairs'])
            need(len(required_pairs)<=32,'account_scope_pair_bound')
            bundle[rid]={'record':r,'snapshot':snap,'prior':prior,'state_path':state,'status':status}
        need(self.record['run_id'] in bundle,'account_current_native_ledger_missing')
        # Independent run peaks may occur at different times. Without a prior
        # whole-account observation, only one traded history has a provable
        # inherited peak. Existing scope state is never re-bootstrapped here.
        if self.gate.snapshot()['account']['observation'] is None:
            need(sum(bool(x['snapshot']['trades'] or x['snapshot']['orders'])
                     for x in bundle.values()) <= 1,
                 'account_cold_multirun_peak_basis_unproven')
        quotes=dict(quotes or {})
        missing=required_pairs-set(quotes)
        if missing:quotes.update(quote_source(sorted(missing)))
        equity=Decimal(500);day_base=Decimal(500);peak=Decimal(500);margin=Decimal(0)
        notionals={};unknown=0;halt=False;dd_halt=False
        for rid,item in bundle.items():
            r,snap,prior=item['record'],item['snapshot'],item['prior']
            view=risk_control(snap,quotes,r,prior,now=now)
            need(view['reconciliation']=='PASS','account_native_reconciliation_failed')
            eq=number(view['equity']);equity+=eq-500
            if prior and prior.get('risk_date')==day:
                day_base+=number(prior['day_start_equity'])-500
            elif not snap['trades']:
                pass
            else:
                need(all(not bool(t['is_open']) and native_time(t.get('close_date'))<now.replace(hour=0,minute=0,second=0,microsecond=0)
                         for t in snap['trades']),'account_day_basis_unknown')
                day_base+=eq-500
            peak+=max(Decimal(500),eq,number((prior or {}).get('peak_equity','500')))-500
            halt=halt or bool(prior and prior.get('risk_date')==day and prior.get('day_halt'))
            dd_halt=dd_halt or bool(prior and prior.get('drawdown_halt'))
            for t in snap['trades']:
                if bool(t['is_open']):
                    margin+=Decimal(str(t['stake_amount']))
                    value=Decimal(str(t['amount']))*Decimal(str(quotes[t['pair']]['mark']))
                    notionals[t['pair']]=notionals.get(t['pair'],Decimal(0))+abs(value)
            unknown+=sum(bool(o['ft_is_open']) for o in snap['orders'])
            evidence.append({'run_id':rid,'record_sha256':digest(r),'snapshot_sha256':snap['snapshot_sha256'],
                             'retained_risk_basis':prior,'equity':str(eq)})
        quote_evidence={p:{k:str(v) if isinstance(v,Decimal) else v for k,v in q.items()} for p,q in quotes.items()}
        source=digest({'scope':self.gate.scope,'runs':evidence,'quotes':quote_evidence})
        observation={'environment':'TEST','exchange':self.cfg['exchange'],'account_id':self.cfg['account_id'],
            'source_kind':'SIMULATOR_ALL_RUNS','source_sha256':source,'observed_at':stamp(now),
            'equity':str(equity),'position_margin':str(margin),'pair_notionals':{p:str(v) for p,v in notionals.items()},
            'unknown_orders':unknown,'reconciled':True,'execution_version':self.cfg['source_commit']}
        basis={'source_sha256':source,'risk_day':day,'day_start_equity':str(day_base),'peak_equity':str(max(peak,equity)),
               'day_halt':halt,'drawdown_halt':dd_halt}
        self.gate.initialize_observed_basis(observation,basis)
        account=self.gate.observe_account(observation)
        return observation,account,bundle
    def worker_row(self,item,client_id):
        with closing(connect_ro(item['state_path']/'entry_attempts.sqlite3',self.uid)) as c:
            tables={r[0] for r in c.execute("SELECT name FROM sqlite_schema WHERE type='table'")}
            mode=item['record'].get('account_gate_scope',{}).get('entry_mode','DAILY')
            required={'account_native_requests','order_bindings'}
            if mode=='DAILY':required.add('daily_native_intents')
            need(required<=tables,'account_worker_journal_schema_missing')
            row=c.execute('SELECT body,phase,order_id FROM account_native_requests WHERE client_id=?',(client_id,)).fetchone()
            if mode=='DAILY':native=c.execute('SELECT state,original_order_id FROM daily_native_intents WHERE request_id=?',(client_id,)).fetchone()
            elif row:
                body=json.loads(row[0])
                bound=c.execute("SELECT order_id FROM order_bindings WHERE pair=? AND signal_at=? AND kind='ENTRY' LIMIT 3",(body['pair'],body['signal_at'])).fetchall()
                need(len(bound)<=1,'account_original_signal_order_ambiguous')
                native=('ORDINARY_BOUND',str(bound[0][0])) if bound else None
            else:native=None
        return (None if row is None else {'body':json.loads(row[0]),'phase':row[1],'order_id':row[2]}),native
    def terminal_cancel(self,item,local,native):
        if local is None or local['phase'] not in ('ORDER_RETURNED','UNKNOWN') or not local['order_id']:
            return None
        body=local['body'];oid=local['order_id'];client=body['client_order_id']
        with closing(connect_ro(item['state_path']/'entry_attempts.sqlite3',self.uid)) as c:
            if not c.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='account_native_cancel_terminal'").fetchone():
                return None  # Existing run: no retroactive evidence manufactured.
            row=c.execute('SELECT client_id,body FROM account_native_cancel_terminal WHERE order_id=?',(oid,)).fetchone()
        if row is None:return None
        need(len(row[1].encode())<=14000,'account_cancel_proof_bound')
        proof=json.loads(row[1]);r=item['record'];cfg=r.get('account_gate_scope',{})
        fields={'schema_version','source','scope','client_order_id','order_id','run_id','package_sha256',
                'execution_version','signal_at','pair','side','observed_at','before','after','before_sha256','after_sha256'}
        model_v2=type(proof) is dict and proof.get('source')=='ORIGINAL_TEST_MODEL_DELETE'
        if model_v2:fields|={'model_before','model_delete','model_sha256','sdk_sha256','delete_route','phase'}
        need(type(proof) is dict and set(proof)==fields and type(proof['schema_version']) is int
             and (model_v2 and proof['schema_version']==2 or not model_v2 and proof['schema_version']==1
                  and proof['source']=='ORIGINAL_TEST_CANCEL_WITH_PRE_FETCH')
             and proof['scope']==self.gate.scope and row[0]==client
             and proof['client_order_id']==client and proof['order_id']==oid
             and all(proof[k]==body[k] for k in ('run_id','package_sha256','execution_version','signal_at','pair'))
             and proof['run_id']==r['run_id'] and proof['package_sha256']==r['package_sha256']
             and proof['execution_version']==cfg.get('source_commit') and proof['pair'] in r['pairs']
             and proof['side']=='buy' and native is not None and native[1]==oid,
             'account_cancel_original_binding')
        need(h(proof['before'])==proof['before_sha256'] and h(proof['after'])==proof['after_sha256'],
             'account_original_model_delete_required' if model_v2 else 'account_cancel_zero_fill_original_required')
        if model_v2:
            loaded=read_fixed(item['state_path']/'loaded_runtime.json',self.uid)
            need(cfg.get('terminal_model_delete_v2') is True and cfg.get('environment')=='TEST'
                 and r['mode']=='DRYRUN' and proof['sdk_sha256']==MODEL_DELETE_SDK_FILES
                 and proof['delete_route']=='FreqtradeBot.handle_cancel_enter/Trade.delete'
                 and proof['phase']=='BEFORE_ORIGINAL_DELETE'
                 and loaded.get('model_delete_terminal_v2')=={'sdk_sha256':MODEL_DELETE_SDK_FILES}
                 and loaded.get('account_gate_source_commit')==cfg['source_commit']
                 and loaded.get('run_id')==r['run_id'] and loaded.get('package_sha256')==r['package_sha256']
                 and proof['model_before']==proof['model_delete']
                 and h(proof['model_delete'])==proof['model_sha256']
                 and unposted_model(proof['model_delete'],oid,body['pair'])
                 and cancel_model_pair(proof['before'],proof['after'],oid,body['pair']),
                 'account_original_model_delete_required')
        else:
            need(cancel_pair(proof['before'],proof['after'],oid,body['pair']),
                 'account_cancel_zero_fill_original_required')
        need(utc(body['signal_at'])<=utc(proof['observed_at'])<=self.clock(),'account_cancel_fact_time')
        return proof
    def cancelled_empty_history(self,record,state):
        # FT deletes a wholly unfilled entry. Permit that exact omission only
        # when EVERY historical Root order is covered by an original durable
        # cancel proof; an unrelated disappeared closed/filled order still fails.
        with closing(connect_ro(self.consumer.db,self.owner)) as c:
            events=c.execute('SELECT body FROM order_events WHERE run_id=? LIMIT 4097',(record['run_id'],)).fetchall()
            roots=[json.loads(r[0]) for r in c.execute('SELECT body FROM account_gate_intents WHERE scope=?',(self.gate.scope,))]
        need(0<len(events)<=4096,'account_native_history_missing')
        item={'state_path':state,'record':record};covered={}
        for body in roots:
            if body['run_id']!=record['run_id']:continue
            local,native=self.worker_row(item,body['client_order_id'])
            if local is None:continue
            need(local['body']=={k:body[k] for k in local['body']},'account_local_intent_conflict')
            proof=self.terminal_cancel(item,local,native)
            if proof is not None:covered[proof['order_id']]=proof
        for row in events:
            e=json.loads(row[0]);proof=covered.get(e.get('order_id'))
            need(proof is not None and e.get('run_id')==record['run_id']
                 and e.get('package_sha256')==record['package_sha256']
                 and e.get('strategy_class')==record['strategy_class'] and e.get('mode')=='DRYRUN'
                 and e.get('pair')==proof['pair'] and e.get('signal_at')==proof['signal_at']
                 and e.get('status') in ('open','canceled'), 'account_native_history_missing')
    def reconcile(self,bundle):
        with self.gate.tx() as c:
            held=[json.loads(r[0]) for r in c.execute("SELECT body FROM account_gate_intents WHERE scope=? AND state IN ('RESERVED','SUBMITTING','UNKNOWN','ORDER_KNOWN')",(self.gate.scope,))]
        if self.incident is not None:held=self.incident.reconcile_targets(self,held,bundle)
        scope_flat=all(not any(bool(t['is_open']) for t in item['snapshot']['trades'])
                       and not any(bool(o['ft_is_open']) for o in item['snapshot']['orders'])
                       for item in bundle.values())
        for body in held:
            item=bundle.get(body['run_id'])
            if item is None:continue
            client=body['client_order_id'];local,native=self.worker_row(item,client)
            if local is None:continue
            expected={k:body[k] for k in local['body']}
            need(local['body']==expected,'account_local_intent_conflict')
            snap=item['snapshot']
            if item['record'].get('account_gate_scope',{}).get('entry_mode','DAILY')=='STRATEGY':
                ids={v for v in (local['order_id'],native[1] if native else None) if v is not None}
                need(len(ids)<=1,'account_ordinary_return_UUID_conflict')
                matched=[o for o in snap['orders'] if str(o['order_id']) in ids]
                need(len(matched)<=1,'account_original_order_UUID_ambiguous')
                trades=[t for t in snap['trades'] if matched and t['id']==matched[0]['ft_trade_id']]
            else:trades=[t for t in snap['trades'] if t.get('enter_tag')==client]
            need(len(trades)<=1,'account_native_client_trade_ambiguous')
            source=digest({'snapshot_sha256':snap['snapshot_sha256'],'local':local,'native':native})
            if local['phase']=='ABORTED_BEFORE_CREATE' and not trades and native in (None,('NO_CREATE',None)):
                self.gate.settle_confirmed_no_create(body['intent_id'],dict(source='ORIGINAL_NATIVE_CONFIRMED_NO_CREATE',
                    source_sha256=source,scope=self.gate.scope,intent_id=body['intent_id'],client_order_id=client,
                    run_id=body['run_id'],package_sha256=body['package_sha256'],observed_at=stamp(self.clock()),
                    worker_phase=local['phase'],native_dispatch_state='ABSENT' if native is None else native[0],native_matching_orders=0))
                continue
            if not trades:
                proof=self.terminal_cancel(item,local,native)
                if proof is not None and scope_flat:
                    if proof['schema_version']==2:
                        need(not any(t['id']==proof['model_delete']['trade_id'] for t in snap['trades']),
                             'account_model_original_trade_still_present')
                    need(not any(str(o['order_id'])==proof['order_id'] for o in snap['orders']),
                         'account_cancel_order_still_present')
                    scope_source={rid:x['snapshot']['snapshot_sha256'] for rid,x in bundle.items()}
                    self.gate.settle(body['intent_id'],dict(source='ORIGINAL_NATIVE_ORDER_RECONCILIATION',
                        source_sha256=digest({'kind':('TEST_MODEL_TERMINAL_NO_POSTING' if proof['schema_version']==2 else 'CANCELED_ZERO_FILL_RECONCILIATION'),
                            'cancel_proof':proof,'scope_snapshots':scope_source,'local':local,'native':native}),
                        scope=self.gate.scope,intent_id=body['intent_id'],client_order_id=client,
                        order_id=proof['order_id'],run_id=body['run_id'],package_sha256=body['package_sha256'],
                        observed_at=stamp(self.clock()),terminal=True,position_flat=True,pending_orders=0,reconciled=True))
                elif local['phase'] in ('UNKNOWN','CREATE_ATTEMPTED','ORDER_RETURNED'):
                    self.gate.unknown(body['intent_id'])
                continue
            t=trades[0];orders=[o for o in snap['orders'] if o['ft_trade_id']==t['id']]
            entries=[o for o in orders if o['ft_order_side']=='buy']
            need(t['pair']==body['pair'] and t['strategy']==body['strategy_id'] and not t['is_short']
                 and len(entries)==1,'account_original_trade_order_identity')
            oid=str(entries[0]['order_id'])
            need(local['order_id'] in (None,oid) and (native is None or native[1] in (None,oid)), 'account_original_UUID_conflict')
            self.gate.order_returned(body['intent_id'],oid)
            if not t['is_open'] and not any(o['ft_is_open'] for o in orders):
                self.gate.settle(body['intent_id'],dict(source='ORIGINAL_NATIVE_ORDER_RECONCILIATION',source_sha256=source,
                    scope=self.gate.scope,intent_id=body['intent_id'],client_order_id=client,order_id=oid,
                    run_id=body['run_id'],package_sha256=body['package_sha256'],observed_at=stamp(self.clock()),
                    terminal=True,position_flat=True,pending_orders=0,reconciled=True))
    def _incident_request(self,body,control,quote_source,collector):
        outcome=self.gate.authorize_incident_request(body,self,control,quote_source,collector)
        # No publication before the original Root transaction has committed.
        now=self.incident.final_sample_fresh();frame=self.incident.frame
        deadline=utc(body['signal_at'])+timedelta(seconds=self.cfg['signal_ttl_seconds'])
        allowed=outcome['allowed'] and utc(body['signal_at'])<=now<deadline
        account=self.incident.risk_view({'local_phase':'REQUESTED','local_request_body':body,
          'local_order_id':None,'signal_consumed':False,'native_dispatches':[]})
        state=self._incident_projection(account,frame)
        permit={'schema_version':1,'scope':self.gate.scope,'intent_sha256':h(body),'intent_id':body['intent_id'],
          'run_id':body['run_id'],'package_sha256':body['package_sha256'],'execution_version':body['execution_version'],
          'expires_at':stamp(deadline),'observed_at':stamp(now),
          'valid_until':stamp(min(now+timedelta(seconds=15),utc(frame['deadline']),deadline)),
          'risk_day':account['risk_day'],'state':'AUTHORIZED' if allowed else 'REJECTED',
          'reason':outcome['reason'],'source_sha256':state['source_sha256']}
        self.incident.final_sample_fresh()
        atomic(self.base/'control/account_permit.json',permit,mode=0o444)
        try:
            self.incident.final_sample_fresh()
            need(not allowed or self.clock()<utc(permit['valid_until']),'incident_permit_write_expired')
        except Exception:
            atomic(self.base/'control/account_permit.json',{**permit,'state':'REJECTED','reason':'FINAL_SAMPLE_EXPIRED_DURING_WRITE'},mode=0o444)
            from executor.keyless_test_incident_v1 import FinalSampleExpired
            raise FinalSampleExpired('incident_final_sample_expired') from None
        state.update(last_intent_id=body['intent_id'],permit_state=permit['state'])
        return state

    def _incident_projection(self,account,frame):
        result={k:account[k] for k in ('equity','day_start_equity','peak_equity','day_halt','drawdown_halt','live_enabled',
          'risk_kind','historical_reconciliation','native_history_reconciled','incident_held_notional',
          'base_policy_source_commit','effective_source_commit','target_dispatch_state','incident_new_entries_allowed','incident_request_offer')}
        result.update(scope=self.gate.scope,observed_at=frame['at'],source_sha256=digest({'history':self.incident.doc['baseline_sha256'],'frame':frame}),
          scope_run_ids=sorted(self.incident.hids|{self.record['run_id']}),risk_day_utc=account['risk_day'])
        return result

    def final_incident_control(self):
        need(self.incident is not None,'incident_final_control_only')
        self.incident.final_sample_fresh()
        return json.loads(json.dumps(self.incident.frame['target_view']))

    def update(self,current_snapshot,current_control,quote_source,*,collector=collect_native,quotes=None):
        if self.incident is not None:
            pending=self.base/'state/account_request.json'
            if pending.exists():
                req=read_fixed(pending,self.uid)
                need(set(req)=={'schema_version','intent'} and type(req['schema_version']) is int and req['schema_version']==1,'account_request_schema')
                need(req['intent']==self.incident.target,'incident_one_frozen_signal_only')
                local,native=self.worker_row({'record':self.record,'state_path':self.base/'state'},req['intent']['client_order_id'])
                if (local is not None and local['phase']=='REQUESTED' and native is None
                  and current_control.get('new_entries_allowed') is True and not current_control.get('capacity_blocker')):
                    return self._incident_request(req['intent'],current_control,quote_source,collector)
        observation,account,bundle=self.full_scope(current_snapshot,current_control,quote_source,collector=collector,quotes=quotes)
        self.reconcile(bundle)
        request_path=self.base/'state/account_request.json'
        state={'scope':self.gate.scope,'observed_at':observation['observed_at'],'source_sha256':observation['source_sha256'],
            'scope_run_ids':(sorted(self.incident.hids|{self.record['run_id']}) if self.incident is not None else list(bundle)),'equity':observation['equity'],'day_start_equity':account['day_start_equity'],
            'peak_equity':account['peak_equity'],'risk_day_utc':account['risk_day'],
            'day_halt':account['day_halt'],'drawdown_halt':account['drawdown_halt'],'live_enabled':False}
        if self.incident is not None:
            required={'risk_kind','historical_reconciliation','native_history_reconciled','incident_held_notional',
              'base_policy_source_commit','effective_source_commit','target_dispatch_state','incident_new_entries_allowed','incident_request_offer'}
            need(required<=set(account) and account['risk_kind']=='KEYLESS_TEST_SINGLE_INCIDENT_R3'
              and type(account['incident_new_entries_allowed']) is bool,'incident_complete_account_projection')
            state.update({k:account[k] for k in required})
        if not request_path.exists():return state
        req=read_fixed(request_path,self.uid);need(set(req)=={'schema_version','intent'} and type(req['schema_version']) is int and req['schema_version']==1,'account_request_schema')
        body=req['intent'];need(type(body) is dict and body.get('run_id')==self.record['run_id']
            and body.get('package_sha256')==self.record['package_sha256'] and body.get('execution_version')==self.cfg['source_commit'],
            'account_request_runtime_binding')
        if self.incident is not None:need(body==self.incident.target,'incident_one_frozen_signal_only')
        local,native=self.worker_row(bundle[self.record['run_id']],body['client_order_id'])
        if local is None:
            # Request file can become visible before the original SQLite
            # transaction commits. Wait; never manufacture a grant or mark the
            # healthy run UNVERIFIED because of this expected atomic boundary.
            return {**state,'permit_state':'WAIT_LOCAL_COMMIT','reason':'ORIGINAL_REQUEST_JOURNAL_NOT_COMMITTED'}
        need(local['body']==body,'account_request_original_journal_required')
        now=self.clock();deadline=utc(body['signal_at'])+timedelta(seconds=self.cfg['signal_ttl_seconds'])
        permit={'schema_version':1,'scope':self.gate.scope,'intent_sha256':h(body),'intent_id':body['intent_id'],
            'run_id':body['run_id'],'package_sha256':body['package_sha256'],'execution_version':body['execution_version'],
            'expires_at':stamp(deadline),'observed_at':stamp(now),'valid_until':stamp(now+timedelta(seconds=15)),
            'risk_day':account['risk_day'],'state':'WAIT','reason':'WAIT_ORIGINAL_JOURNAL','source_sha256':observation['source_sha256']}
        if local['phase']=='REQUESTED' and native is None:
            if current_control['new_entries_allowed']:
                row=self.gate.reserve_intent(body)
                if row['state']=='RESERVED':row=self.gate.begin_submit(body['intent_id'])
                if row['state']=='SUBMITTING':
                    fresh=self.gate.revalidate_unconsumed_permit(body['intent_id'])
                    permit.update(state='AUTHORIZED' if fresh['allowed'] else 'REJECTED',
                        reason='DURABLE_RESERVED_ORIGINAL_WRITER_ONLY' if fresh['allowed'] else fresh['reason'])
                elif row['state'] in ('REJECTED','EXPIRED','NO_CREATE','SETTLED'):permit.update(state='REJECTED',reason=row['reason'])
            else:permit['reason']='ORIGINAL_ENTRY_GATE_CLOSED'
        elif local['phase']=='ARMED':
            # Never turn this into another authorization. The already-read grant
            # remains valid only for its original short validity and signal TTL.
            return state
        atomic(self.base/'control/account_permit.json',permit,mode=0o444)
        state['last_intent_id']=body['intent_id'];state['permit_state']=permit['state']
        return state


# Read-only, fixed-root stopped-history facts for a separately prepared TEST.
# This is not an authority/intent/proof replacement. Missing files keep v1.
_ISOLATED_NAME = 'isolated_test_stopped_history_v1.json'
_ISOLATED_PIN_NAME = 'isolated_test_stopped_history_v1.sha256'
_ISOLATED_PROFILE_NAME = 'isolated_test_legacy11def_profile.json'
_ISOLATED_ROOT_NAME = 'isolated_test_original573.json'
_ISOLATED_TABLES = {
    'runs': ('digest',), 'order_events': ('event_id',),
    'account_gate_scope': ('scope',), 'account_gate_intents': ('scope', 'intent_id')}
_ISOLATED_FILES = {}  # Only stopped immutable files; never a live DB/checkpoint.
_ISOLATED_KIND = 'R44_STOPPED_HISTORY_FACTS_V1'
_ISOLATED_UID = 65532


def _isolated_source():
    from executor import keyless_test_incident_root_source_v1 as p
    return p


def _isolated_scope(record):
    cfg = record.get('account_gate_scope')
    return None if cfg is None else encoded([cfg[k] for k in ('environment','exchange','account_id')])


def _isolated_target(record, old_scope):
    p=_isolated_source()
    cfg=record.get('account_gate_scope', {})
    need(record.get('mode')=='DRYRUN' and record.get('account_execution_role')=='ORIGINAL_STRATEGY'
      and 'daily_config_sha256' not in record and cfg.get('entry_mode')=='STRATEGY'
      and cfg.get('environment')=='TEST' and cfg.get('exchange')=='binance'
      and cfg.get('live_enabled') is False and cfg.get('legacy_run_ids')==[]
      and cfg.get('adapter_status')=='TEST_NATIVE_SHARED_BRIDGE_V2'
      and cfg.get('max_order_notional')=='50' and cfg.get('leverage')=='1'
      and type(cfg.get('signal_ttl_seconds')) is int and 1<=cfg['signal_ttl_seconds']<=120
      and type(cfg.get('account_id')) is str
      and re.fullmatch(r'[A-Za-z0-9_-]{1,80}',cfg['account_id'])
      and re.fullmatch(r'[0-9a-f]{40}',cfg.get('source_commit',''))
      and re.fullmatch(r'[0-9a-f]{64}',record.get('package_sha256',''))
      and record.get('run_id')=='dry-'+p.sha((record['package_sha256']+':freqtrade2026.9:v1').encode())[:32]
      and _isolated_scope(record)!=old_scope, 'isolated_distinct_prepared_TEST_scope_required')
    need(record.get('account_gate_config_sha256')==digest(cfg),'isolated_target_config_binding')


def _isolated_old_ownership(baseline, profile_raw, old_rows):
    """Derive missing scope from original protected 11def profile, not caller IDs."""
    p=_isolated_source();history=baseline['runs'];old=history[p.OLD_RUN]['run']['record']
    need(len(history)==6 and p.sha(profile_raw)==old['native_profile_sha256'],'isolated_original_profile_pin')
    profile=p.parse(profile_raw);cfg=old['account_gate_scope']
    keys=('environment','exchange','account_id','source_commit','signal_ttl_seconds','legacy_run_ids')
    need(all(profile[k]==cfg[k] for k in keys) and profile['daily_diagnostic'] is False
      and profile['support_sha256']==old['daily_support_sha256']
      and _isolated_scope(old)==p.SCOPE
      and set(profile['legacy_run_ids'])==set(history)-{p.OLD_RUN},
      'isolated_original_unique_legacy_ownership')
    rows={r['run_id']:r for r in old_rows};need(set(history)<=set(rows),'isolated_history_row_missing')
    owners={}
    for rid,item in history.items():
        original=item['run'];row=rows[rid];rec=p._json_sql(row['record'])
        need(rec==original['record'] and row['status']==original['status']
          and row['prepared_at']==original['prepared_at'],'isolated_H6_record_changed')
        scope=_isolated_scope(rec)
        if scope is None:
            need(rid in profile['legacy_run_ids'],'isolated_unassigned_history')
            owners[rid]=p.SCOPE
        else:
            need(scope==p.SCOPE,'isolated_conflicting_history_scope')
        for target in rec.get('account_gate_scope',{}).get('legacy_run_ids',[]):
            need(target in history and scope==p.SCOPE,'isolated_conflicting_legacy_claim')
    need(len(owners)==2,'isolated_exact_two_legacy_rows')
    return owners


def _isolated_new_delta(table,row,record):
    """Only full native identities may be removed from the old-root projection."""
    p=_isolated_source();rid,pkg=record['run_id'],record['package_sha256'];scope=_isolated_scope(record)
    cfg=record['account_gate_scope'];policy=digest({**POLICY,'signal_ttl_seconds':cfg['signal_ttl_seconds']})
    if table=='runs':
        touches=row.get('run_id')==rid or row.get('digest')==pkg
        if touches:
            need(row['run_id']==rid and row['digest']==pkg
              and p._json_sql(row['record'])==record
              and row['status'] in ('PREPARED','STARTING','RUNNING'),
              'isolated_new_run_binding_or_status')
        return touches
    if table=='account_gate_scope':
        if row['scope']!=scope:return False
        body=p._json_sql(row['body'])
        need(row['policy_hash']==policy and type(body) is dict and set(body)=={
          'observation','risk_day','day_start_equity','peak_equity','day_halt','drawdown_halt'},
          'isolated_new_scope_policy')
        return True
    body=p._json_sql(row['body'])
    need(type(body) is dict,'isolated_Root_body_object')
    touches=(row.get('run_id')==rid or body.get('run_id')==rid or body.get('package_sha256')==pkg
      or row.get('scope')==scope or body.get('scope')==scope)
    if not touches:return False
    need(body.get('run_id')==rid and body.get('package_sha256')==pkg,
      'isolated_cross_target_delta')
    if table=='order_events':
        need(set(body)=={'package_sha256','run_id','strategy_class','pair','order_id','trade_id',
          'status','signal_at','order_at','snapshot_sha256','mode'}
          and row['run_id']==rid and row['event_id']==p.sha(p.canonical(body))
          and body['strategy_class']==record['strategy_class'] and body['mode']=='DRYRUN'
          and body['pair'] in record['pairs'],'isolated_event_identity')
    else:
        need(set(body)=={'intent_id','client_order_id','signal_id','signal_at','run_id','package_sha256',
          'execution_version','strategy_id','pair','notional','leverage','expires_at','policy_sha256','scope'}
          and row['scope']==body['scope']==scope and body['policy_sha256']==policy
          and body['strategy_id']==record['strategy_class'] and body['pair'] in record['pairs']
          and body['execution_version']==cfg['source_commit']
          and all(row[k]==body[k] for k in ('intent_id','client_order_id','strategy_id','signal_id')),
          'isolated_intent_identity')
    return True


def _isolated_summary(schema, table_rows, record=None):
    """Typed, length-framed SHA256 in unique PK order; all tables/rows covered."""
    import hashlib
    p=_isolated_source()
    names={r['name'] for r in schema if r['type']=='table'}
    need(names==set(_ISOLATED_TABLES) and len(schema)<=128,'isolated_root_schema')
    result={'encoding':'typed-canonical-length-u64-PK-v1','schema_sha256':p.sha(p.post_bytes(schema)),'tables':{}}
    # Preserve dump_connection's complete JSON+LF bound, including framing.
    size=len(p.post_bytes({'schema':schema,'tables':{name:[] for name in names}}))
    need(size<=16000000,'isolated_original_logical_bound')
    for name,keys in _ISOLATED_TABLES.items():
        digestor=hashlib.sha256();count=0;seen=0;last=None
        for row in table_rows(name):
            seen+=1;need(seen<=8192,'isolated_original_table_bound')
            typed={k:p.typed(v) for k,v in row.items()}
            identity=tuple(row[k] for k in keys)
            need(all(type(x) is str for x in identity) and (last is None or last<identity),
              'isolated_PK_order_or_duplicate')
            last=identity
            raw=p.canonical(typed);size+=len(raw)+int(seen>1)
            need(size<=16000000,'isolated_original_logical_bound')
            if record is not None and _isolated_new_delta(name,typed,record):continue
            digestor.update(len(raw).to_bytes(8,'big'));digestor.update(raw);count+=1
        result['tables'][name]={'rows':count,'sha256':digestor.hexdigest()}
    return result


def _isolated_logical_summary(logical):
    return _isolated_summary(logical['schema'],lambda name:iter(sorted(logical['tables'][name],
      key=lambda row:tuple(row[k] for k in _ISOLATED_TABLES[name]))))


def _isolated_stream_root(c,record,ref):
    p=_isolated_source()
    need(c.in_transaction,'isolated_consistent_transaction_required')
    need(any(x[1]=='main' and Path(x[2])==p.BASE/'consumer.sqlite3'
      for x in c.execute('PRAGMA database_list')),'isolated_original_consumer_database')
    schema=p._rows(c,'SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name')
    def rows(name):
        cursor=c.execute('SELECT * FROM "'+name+'" ORDER BY '+','.join(_ISOLATED_TABLES[name]))
        columns=[x[0] for x in cursor.description]
        for row in cursor:yield dict(zip(columns,row))
    actual=_isolated_summary(schema,rows,record)
    need(actual==ref['root_summary'],'isolated_old_root_projection_changed')
    rows=p._rows(c,'SELECT digest,run_id,status,prepared_at,record FROM runs ORDER BY digest LIMIT 129')
    need(len(rows)==len(ref['rows'])+1 and len(rows)<=128,'isolated_unknown_run')
    target=[r for r in rows if r['run_id']==record['run_id']]
    need(len(target)==1 and target[0]['prepared_at']==ref['target_prepared_at'],
      'isolated_target_preparation_changed')
    old=[{k:p.typed(v) for k,v in r.items()} for r in rows if r['run_id']!=record['run_id']]
    need(old==ref['rows'],'isolated_old_rows_changed')


def _isolated_file_pin(pin,allow_empty=False):
    need(type(pin) is dict and set(pin)=={'bytes','sha256'}
      and type(pin['bytes']) is int and int(not allow_empty)<=pin['bytes']<=160000000
      and type(pin['sha256']) is str and re.fullmatch('[0-9a-f]{64}',pin['sha256']),
      'isolated_file_pin')
    return pin


def _isolated_file(path,expected,owner):
    """One streaming rehash per stopped-file physical identity. No live caches."""
    import hashlib
    p=_isolated_source();path=Path(path)
    _isolated_file_pin(expected,allow_empty=True)
    need(path.resolve(strict=True)==path,'isolated_stopped_physical_file')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        st=os.fstat(fd);identity=p._stat(st)
        need(stat.S_ISREG(st.st_mode) and st.st_uid==owner and st.st_nlink==1
          and not st.st_mode&0o022 and st.st_size==expected['bytes'] and st.st_size<=160000000,
          'isolated_stopped_file_protection')
        key=(str(path),expected['bytes'],expected['sha256'],owner)
        if _ISOLATED_FILES.get(key)!=identity:
            digestor=hashlib.sha256();count=0
            while True:
                raw=os.read(fd,65536)
                if not raw:break
                count+=len(raw);need(count<=expected['bytes'],'isolated_stopped_file_growth');digestor.update(raw)
            need(count==expected['bytes'] and digestor.hexdigest()==expected['sha256'],
              'isolated_stopped_file_changed')
            need(len(_ISOLATED_FILES)<128 or key in _ISOLATED_FILES,'isolated_cache_bound')
            _ISOLATED_FILES[key]=identity
        need(identity==p._stat(os.fstat(fd))==p._stat(path.lstat()),'isolated_stopped_file_race')
    finally:os.close(fd)


# Proposed insertion in executor/account_native_root.py, existing isolated facts.
# Full original provider constants and Root financial state remain unchanged.
_ISOLATED_7EF_WALLET_PIN = {'bytes':6907,'sha256':'0414de13d7ebae30ed18721644f52f703cbff94d682be1901279f77d25fa2874'}
_ISOLATED_7EF_OLD_TRADE_PIN = {'bytes':6692,'sha256':'f66d4a20b3d98bd4ec436a9c52988554833276d86231e8fe6741e40ed3192fd8'}
_ISOLATED_7EF_WALLET_ROW = {'id':1,'timestamp':'2026-10-27 00:00:00.000000','currency':'USDT',
    'rate':1.0,'quote_currency':'USDT','balance':500.0,'total_quote':500.0,
    'total_position_value':None,'collateral':None,'leverage':1.0,'bot_managed':1}


def _isolated_7ef_ledger_pin(name,logical):
    """Exact retained 7ef fact only; never reconcile or rewrite a database.

    The sole admitted forward delta is the already observed SDK daily wallet
    row. Its complete current hash and its lossless old-preimage projection are
    both required. The projection is an in-memory comparison, never a DB write.
    """
    p=_isolated_source()
    need(name in p.STATE_NAMES and type(logical)is dict and set(logical)=={'schema','tables'},
      'isolated_7ef_exact_logical_shape')
    raw=p.post_bytes(logical);got={'bytes':len(raw),'sha256':p.sha(raw)}
    if name=='entry_attempts.sqlite3':
        need(set(logical['tables'])==p.STOPPED098_JOURNAL
          and all(rows==[]for rows in logical['tables'].values())
          and got['sha256']==p.WARM_TARGET_LOGICAL_SHA[name],
          'isolated_7ef_complete_original_journal')
        return got
    zero={'trades','orders','pairlocks','trade_custom_data'};tables=logical['tables']
    need(set(tables)==zero|{'KeyValueStore','wallet_history'} and all(tables[n]==[]for n in zero)
      and len(tables['KeyValueStore'])==4,'isolated_7ef_zero_transactional_tables')
    if tables['wallet_history']==[]:
        need(got['sha256']==p.WARM_TARGET_LOGICAL_SHA[name],'isolated_7ef_original_full_SDK')
    else:
        need(p.canonical(tables['wallet_history'])==p.canonical([_ISOLATED_7EF_WALLET_ROW])
          and got==_ISOLATED_7EF_WALLET_PIN,'isolated_7ef_exact_observed_daily_wallet')
        before={'schema':logical['schema'],'tables':dict(tables,wallet_history=[])}
        old=p.post_bytes(before)
        need({'bytes':len(old),'sha256':p.sha(old)}==_ISOLATED_7EF_OLD_TRADE_PIN
          and p.sha(old)==p.WARM_TARGET_LOGICAL_SHA[name],
          'isolated_7ef_daily_wallet_preserves_original_preimage')
    return got


def _isolated_stop_certificate675(p,certificate):
    old={'PRE.json','POST.json','RESULT.json','STOP_INTENT.json','SUBMITTED.json'}
    if set(certificate)==old:return True
    if set(certificate)!=(old-{'RESULT.json'})|{'POSTSTOP_COMPLETION.json'}:return False
    work=Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/R44_7EF_EXACT_CHILD_STOP_UNRECONCILED_ONCE')
    need(not os.path.lexists(work/'RESULT.json')and not os.path.lexists(work/'RESUME_SUCCESS.json'),'isolated675_original_success_must_remain_absent')
    raw=p.protected(work/'POSTSTOP_COMPLETION.json',100000,pin=certificate['POSTSTOP_COMPLETION.json'],private=True)
    d=p.parse(raw)
    need(d.get('kind')=='R44_675_INDEPENDENT_POSTCLOSE_COMPLETION'and d.get('original_close_check')=='UNKNOWN'
      and d.get('original_result_absent')is d.get('resume_success_absent')is True
      and d.get('actuators')is d.get('additional_retry_authorized')is False
      and d.get('conclusion')=={'disposition':'STOP_UNRECONCILED','target_status':'UNVERIFIED','entire_original_child_quiet':True,
        'old_history_and_financial_ledger_unchanged':True,'restore_authorized':False,'admission_authorized':False,'LIVE':False},
      'isolated675_independent_completion_only')
    exact={'FAILURE.json':{'bytes': 112, 'sha256': 'c58c9b187280c235275ead720737fde6ef928c7185d1ae69e53d6461ec726cb1'},'RESUME_FAILURE.json':{'bytes': 228, 'sha256': 'b2a56521df705bb4fca8ba4cfcddfd5d29c0f1615323dc2ac8dc6ea629005c96'}}
    need(all(d['original_event'].get(n)==v for n,v in exact.items()),'isolated675_exact_preserved_failures')
    for n,v in exact.items():p.protected(work/n,1000,pin=v,private=True)
    need(all(d['original_event'].get(n)==certificate[n]for n in old-{'RESULT.json'}),'isolated675_original_four_members')
    return True


def _isolated_reference(consumer,record):
    p=_isolated_source();a=p.CONTROL/_ISOLATED_NAME;b=p.CONTROL/_ISOLATED_PIN_NAME
    if not os.path.lexists(a) and not os.path.lexists(b):return None
    need(Path(consumer.directory)==p.BASE and Path(consumer.db)==p.BASE/'consumer.sqlite3'
      and os.geteuid()==0,'isolated_fixed_Root_consumer')
    p.root_tree(p.CONTROL)
    need(os.path.lexists(a) and os.path.lexists(b),'isolated_partial_reference')
    pin=p.protected(b,65,private=True)
    need(re.fullmatch(rb'[0-9a-f]{64}\n',pin),'isolated_reference_pin')
    raw=p.protected(a,200000,private=True)
    need(p.sha(raw)==pin.decode().strip(),'isolated_reference_bytes')
    ref=p.parse(raw)
    required={'schema_version','kind','baseline','reference386','root573','ownership_profile',
      'rows','ownership','scope','root_summary','target_record','target_prepared_at',
      'databases','certificate','pid_births','financial_reconciliation','admission_authorized','restore_authorized','LIVE'}
    need(set(ref)==required and type(ref['schema_version']) is int and ref['schema_version']==1 and ref['kind']==_ISOLATED_KIND
      and ref['scope']==p.SCOPE and ref['baseline']=={'bytes':214559,'sha256':p.BASELINE_SHA}
      and ref['reference386']==p.REFERENCE_PIN
      and ref['root573']=={'bytes':8714890,'sha256':p.WARM_ROOT_LOGICAL_SHA}
      and ref['target_record']==record and ref['financial_reconciliation']=='UNVERIFIED'
      and ref['admission_authorized'] is False and ref['restore_authorized'] is False
      and ref['LIVE'] is False,'isolated_fact_reference_schema')
    _isolated_target(record,p.SCOPE)
    baseline=p.parse(p.read_original_baseline(p.BASELINE_SHA))
    profile=p.protected(p.CONTROL/_ISOLATED_PROFILE_NAME,16384,private=True,pin=ref['ownership_profile'])
    need(ref['ownership']==_isolated_old_ownership(baseline,profile,ref['rows']),
      'isolated_ownership_reference')
    oldids=set(baseline['runs'])|{p.STOPPED098_RUN,p.WARM_RUN,p.INACTIVE_RUN}
    need(len(ref['rows'])==9 and {r['run_id'] for r in ref['rows']}==oldids
      and all(r['status'] in ('STOPPED','UNVERIFIED','PREPARED') for r in ref['rows']),
      'isolated_exact_retained_history')
    need(record['run_id'] not in oldids,'isolated_new_target_required')
    original=p.parse(p.fixed_copy(p.REFERENCE_NAME,p.REFERENCE_PIN))
    byid={r['run_id']:r for r in ref['rows']}
    for item in original['all_original_runs']:
        row=byid[item['run_id']];blob=row['record']
        need(type(blob) is dict and set(blob)=={'sqlite_blob_hex'}
          and p.sha(bytes.fromhex(blob['sqlite_blob_hex']))==item['record_sha256']
          and (row['digest'],row['status'],row['prepared_at'])==
            (item['package_sha256'],item['status'],item['prepared_at']),
          'isolated_original_H6_typed_rows')
    inactive=p.inactive_reference();stopped=p.stopped098_reference()
    need(inactive is not None and stopped is not None
      and byid[p.INACTIVE_RUN]==inactive['row'] and byid[p.STOPPED098_RUN]==stopped['row'],
      'isolated_original_retained_references')
    p._stopped098_record(byid[p.STOPPED098_RUN])
    need(p.sha(p.canonical(byid[p.WARM_RUN]))==p.WARM_TYPED_ROW_SHA,
      'isolated_original_7ef_UNVERIFIED')
    need(set(ref['certificate'])=={'old380','stopped098','stopped7ef'}
      and ref['certificate']['old380']=={'reference':p.REFERENCE_PIN,'result_sha256':p.RESULT_SHA}
      and ref['certificate']['stopped098']==p.STOPPED098_CERTIFICATE
      and _isolated_stop_certificate675(p,ref['certificate']['stopped7ef']),
      'isolated_complete_stop_provenance')
    for pin in ref['certificate']['stopped7ef'].values():p._pin_row(pin)
    need(type(ref['pid_births']) is dict and 0<len(ref['pid_births'])<=32
      and all(type(k) is str and k.isdigit() and type(v) is int and v>0 for k,v in ref['pid_births'].items()),
      'isolated_old_kernel_identities')
    known={str(pid):birth for pid,birth in p.OLD_KERNEL}
    known.update(stopped['pid_births']);known.update({'3063039':167162753,
      '3091492':169006111,'3090099':168926207})
    need(all(ref['pid_births'].get(pid)==birth for pid,birth in known.items()),
      'isolated_complete_known_births')
    packages={r['run_id']:r['digest'] for r in ref['rows']}
    expected={rid+'/'+name for rid in oldids-{p.INACTIVE_RUN} for name in p.STATE_NAMES}
    need(set(ref['databases'])==expected,'isolated_complete16_stopped_databases')
    for key,info in ref['databases'].items():
        rid,name=key.split('/');need(set(info)=={'logical','files'},'isolated_stopped_database_metadata')
        p._pin_row(info['logical'])
        need(name in info['files'] and set(info['files'])<={name,name+'-wal',name+'-shm',name+'-journal'},
          'isolated_stopped_sidecar_set')
        for member,fp in info['files'].items():_isolated_file_pin(fp,allow_empty=member!=name)
    original_dbs={v['run_id']+'/'+Path(v['source']).name:v['logical_sha256']
      for v in original['history_databases']}
    original_dbs.update({p.STOPPED098_RUN+'/'+name:v['sha256'] for name,v in stopped['databases'].items()})
    original_dbs.update({p.WARM_RUN+'/'+name:value for name,value in p.WARM_TARGET_LOGICAL_SHA.items()})
    # The only forward SDK fact is the exact643 daily wallet snapshot.
    # Builder verifies its lossless original preimage; original Root/H6 stay pinned.
    warm_trade=p.WARM_RUN+'/trades.dryrun.sqlite'
    if ref['databases'][warm_trade]['logical']==_ISOLATED_7EF_WALLET_PIN:
        original_dbs[warm_trade]=_ISOLATED_7EF_WALLET_PIN['sha256']
    need(set(original_dbs)==expected and all(ref['databases'][k]['logical']['sha256']==v
      for k,v in original_dbs.items()),'isolated_all16_original_logical_pins')
    return ref


def _isolated_kernel(ref,record,stage,uid):
    """Fresh unit/cgroup/whole-UID inventory; no stop/start/kill command."""
    p=_isolated_source()
    need(uid==_ISOLATED_UID and stage in ('native_slot','after_start','view'),
      'isolated_kernel_scope')
    for pid,tick in ref['pid_births'].items():
        try:need(p._birth(int(pid))!=tick,'isolated_old_birth_live')
        except FileNotFoundError:pass
    oldids={r['run_id'] for r in ref['rows']}
    for rid in oldids:
        unit='qf-native-'+rid+'.service';u=p._unit(unit)
        need(u.get('LoadState') in ('not-found','loaded') and u.get('ActiveState') in ('inactive','failed')
          and u.get('MainPID')=='0' and u.get('ControlPID')=='0' and not p._cgroup_members(unit),
          'isolated_old_unit_live_or_unknown')
        if u['LoadState']=='loaded':
            need(u.get('Restart')=='no' and u.get('Transient')=='yes'
              and all(u.get(k)=='' for k in ('SourcePath','DropInPaths','Triggers','TriggeredBy',
                'OnFailure','PartOf','BindsTo','BoundBy','RequiredBy','WantedBy')),
              'isolated_old_restart_source')
    target='qf-native-'+record['run_id']+'.service';members=p._cgroup_members(target)
    if stage in ('view','after_start'):
        need(0<len(members)<=128,'isolated_current_child_missing')
    need(len(members)<=128,'isolated_current_member_bound')
    tokens=[r['digest'].encode() for r in ref['rows']]+[r.encode() for r in oldids]
    procs=[v for v in Path('/proc').iterdir() if v.name.isdigit()]
    need(len(procs)<=8192,'isolated_process_inventory_bound')
    actual=set()
    for proc in procs:
        try:
            cmd=p._proc_read(proc/'cmdline');group=p._proc_read(proc/'cgroup')
            status=p._proc_read(proc/'status').decode()
        except FileNotFoundError:continue
        need(not any(t in cmd or t in group for t in tokens),'isolated_old_process_reappeared')
        uids=next((line.split()[1:] for line in status.splitlines() if line.startswith('Uid:')),None)
        need(uids is not None and len(uids)==4 and all(v.isdigit() for v in uids),'isolated_process_UID_unknown')
        if str(uid) in uids:
            need(uids==[str(uid)]*4 and int(proc.name) in members,'isolated_extra_UID_writer')
            actual.add(int(proc.name))
        if b'executor.freqtrade_native_supervisor' in cmd:
            need(int(proc.name) in members or int(proc.name)==os.getpid(),'isolated_extra_supervisor')
    # Root bootstrap may coexist briefly before UID drop only at the slot check;
    # Native's original strict verifier still proves final all-UID membership.
    if stage in ('view','after_start'):need(actual==members,'isolated_child_UID_membership')
    return members


def _isolated_history_guard(consumer,record,c,ref,*,stage,uid):
    p=_isolated_source()
    need(_isolated_reference(consumer,record)==ref and ref is not None,'isolated_reference_changed')
    _isolated_stream_root(c,record,ref)
    inactive=p.inactive_reference();p.inactive_fresh_guard(inactive,c)
    byid={r['run_id']:r for r in ref['rows']};identities={}
    for key,item in ref['databases'].items():
        rid,name=key.split('/');base=p.BASE/byid[rid]['digest']/'state'
        names={name+suffix for suffix in ('','-wal','-shm','-journal') if os.path.lexists(base/(name+suffix))}
        need(names==set(item['files']),'isolated_stopped_sidecar_changed')
        for member,pin in item['files'].items():
            path=base/member;_isolated_file(path,pin,uid);identities[path]=p._stat(path.lstat())
    current=_isolated_kernel(ref,record,stage,uid)
    p.inactive_fresh_guard(inactive,c)
    # Close the read/slow-unit-query seam without caching writable checkpoints.
    need(all(p._stat(path.lstat())==identity for path,identity in identities.items()),
      'isolated_stopped_file_changed_at_tail')
    need(_isolated_reference(consumer,record)==ref,'isolated_reference_changed_at_tail')
    return current

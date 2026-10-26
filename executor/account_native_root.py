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
        with closing(connect_ro(self.consumer.db,self.owner)) as c:
            rows=c.execute('SELECT run_id,status,record FROM runs ORDER BY run_id LIMIT 129').fetchall()
            root_events={r[0] for r in c.execute('SELECT DISTINCT run_id FROM order_events')}
        need(len(rows)<=128,'account_scope_run_bound')
        legacy=set(self.cfg['legacy_run_ids']);ids={r[0] for r in rows}
        need(legacy<=ids,'account_legacy_scope_ID_missing')
        bundle={};required_pairs=set();evidence=[]
        for rid,status,raw in rows:
            r=json.loads(raw)
            need(type(r.get('package_sha256')) is str and re.fullmatch('[0-9a-f]{64}',r['package_sha256']), 'account_retained_package_path')
            base=root/r['package_sha256'];state=base/'state'
            scope=self._record_scope(r)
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

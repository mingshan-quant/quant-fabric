"""Bounded canonical development observation. No Hub writes or dispatch."""
import importlib.util
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("batch_context", HERE.parent / "context.py")
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)

CODE = r'''
import datetime,hashlib,json,sqlite3,sys,time
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse
R=Path('/opt/quant-fabric')
PROGRAM='economic-loop-btc-turnover-20260919'
FIRST=PROGRAM+'-throttle12-001'
o={'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
   'program_id':PROGRAM,'first_task_id':FIRST,'scope':'DEVELOPMENT_ONLY_READ_ONLY',
   'tasks':[],'evidence':[],'results':[],'writes_hub':False,'dispatches':0,
   'old_parent_full_cost_comparison':False}
registry_path=R/'09_configs/research_programs_v1.json'
assert registry_path.stat().st_size<=256*1024
registry=json.loads(registry_path.read_bytes())
o['program_files']=[]
for ref in registry.get('programs',[]):
    rel=ref.get('path','')
    if not ref.get('enabled') or not rel.startswith('11_packages/research_programs/economic-loop-btc-turnover-20260919'):
        continue
    path=(R/rel).resolve();assert path.is_relative_to(R/'11_packages/research_programs')
    assert path.stat().st_size<=256*1024
    raw=path.read_bytes();program=json.loads(raw)
    assert program.get('program_id')==PROGRAM
    raw_sha=hashlib.sha256(raw).hexdigest()
    semantic_sha=hashlib.sha256(json.dumps(program,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    o['program_files'].append({'path':str(path),'raw_sha256':raw_sha,
        'registry_raw_sha256':ref.get('sha256'),'raw_registry_match':raw_sha==ref.get('sha256'),
        'canonical_json_sha256':semantic_sha,'budget':program.get('budget'),
        'expires_at':program.get('expires_at'),'owner_allocation':program.get('owner_allocation')})
deadline=time.monotonic()+18
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
rows=list(c.execute("SELECT payload_json,commit_seq FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.params.research_program_id')=? ORDER BY commit_seq,ordinal LIMIT 61",(str(R/'14_ledgers/tasks.jsonl'),PROGRAM)))
assert len(rows)<=60,'bounded_task_history_exceeded'
latest={};claims_by_task={}
for raw,seq in rows:
    t=json.loads(raw);p=t.get('params') or {}
    assert p.get('candidate_stage') in ('discovery','development','developmental')
    assert not p.get('oos_timerange') and not p.get('forward_timerange')
    assert p.get('timerange')=='20250601-20260712'
    t['_v8_commit_seq']=seq
    latest[t['task_id']]=t
    if t.get('claim_id'):
        claims_by_task.setdefault(t['task_id'],{}).setdefault(t['claim_id'],{
            'commit_seq':seq,'runtime_identity':p.get('require_cashflow_worker_identity')})
    o['tasks'].append({k:t.get(k) for k in ('task_id','status','timestamp','claim_id','target_node')})
    o['tasks'][-1].update(commit_seq=seq,trial_id=p.get('research_program_trial_id'),
                         program_sha256=p.get('research_program_sha256'))
ids=sorted(latest)
if ids:
    marks=','.join('?' for _ in ids)
    index=list(c.execute("SELECT payload_json,commit_seq FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id') IN ("+marks+") ORDER BY commit_seq,ordinal LIMIT 31",(str(R/'14_ledgers/evidence_index.jsonl'),*ids)))
    assert len(index)<=30,'bounded_evidence_history_exceeded'
    results=list(c.execute("SELECT payload_json,commit_seq FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id') IN ("+marks+") ORDER BY commit_seq,ordinal LIMIT 31",(str(R/'14_ledgers/results.jsonl'),*ids)))
    assert len(results)<=30,'bounded_result_history_exceeded'
else:
    index=[];results=[]
c.close()
sys.path.insert(0,str(R/'10_scripts'))
from development_economic_interpretation import validated_cashflow,cashflow_branch,received_body_custody
sys.path.insert(0,str(R/'11_packages/local-worker-client_windows_v1'))
from qf_native_execution_artifact import read_capsule
capsule_sources={}
for raw,seq in results:
    r=json.loads(raw)
    o['results'].append({k:r.get(k) for k in ('task_id','timestamp','status','verdict','details_hash','evidence_refs','source_evidence_id','source_content_sha256','content_sha256','development_economic_interpretation') if k in r})
    o['results'][-1]['commit_seq']=seq
    o['results'][-1]['keys']=sorted(r)
    o['results'][-1]['details_keys']=sorted(r.get('details') or {})
for raw,seq in index:
    row=json.loads(raw)
    if row.get('evidence_type')!='freqtrade_min_backtest':
        o['evidence'].append({k:row.get(k) for k in ('task_id','evidence_id','evidence_type','stored_as','content_sha256')})
        o['evidence'][-1].update(commit_seq=seq,body_read=False)
        if row.get('evidence_type')=='freqtrade_native_execution_sources':
            name=row['stored_as'];assert Path(name).name==name and '/' not in name and '\\' not in name
            path=R/'03_evidence/inbox'/name
            assert path.is_file() and not path.is_symlink() and path.stat().st_size<=16*1024*1024
            capsule=path.read_bytes()
            o['evidence'][-1].update(body_read=True,bytes=len(capsule),
                hash_verified=hashlib.sha256(capsule).hexdigest()==row['content_sha256'])
            assert o['evidence'][-1]['hash_verified']
            source,parts=read_capsule(capsule)
            o['evidence'][-1]['member_hashes_verified']=True
            o['evidence'][-1]['capsule_source']=source
            capsule_sources[row['task_id']]=source
        continue
    name=row['stored_as'];assert Path(name).name==name and '/' not in name and '\\' not in name
    path=R/'03_evidence/inbox'/name
    assert path.is_file() and not path.is_symlink() and path.stat().st_size<=16*1024*1024
    body=path.read_bytes();assert hashlib.sha256(body).hexdigest()==row['content_sha256']
    outer=json.loads(body);ev=outer.get('evidence',outer)
    assert ev.get('task_id')==row['task_id'] and ev.get('node_id')=='local-01'
    p=latest[row['task_id']]['params']
    item={k:row.get(k) for k in ('task_id','evidence_id','evidence_type','stored_as','content_sha256')}
    item.update(commit_seq=seq,body_read=True,received_bytes=len(body),hash_verified=True,
                status_ok=ev.get('status_ok'),evidence_keys=sorted(ev),
                timerange=ev.get('timerange'),external_fetch_allowed=ev.get('external_fetch_allowed'),
                producer_attestation=row.get('producer_attestation'))
    task_for_custody=dict(latest[row['task_id']],_absorber_claims=claims_by_task.get(row['task_id'],{}))
    try:
        _,custody=received_body_custody(body,dict(row,kernel_commit_seq=seq),task_for_custody)
        item['received_body_custody']={'valid':True,**custody}
    except (ValueError,TypeError,KeyError) as exc:
        item['received_body_custody']={'valid':False,'error':str(exc)}
    structured=ev.get('structured_backtest_result') or {}
    item['structured_keys']=sorted(structured)
    item['structured_summary']={k:structured[k] for k in (
        'total_trades','profit_total_abs','profit_total_pct','native_profit_fields','profit_factor',
        'max_drawdown','max_drawdown_account','unknown_exit_ratio','avg_trade_duration_minutes',
        'exit_reason_unknown_ratio','exit_reason_counts','average_duration','rejected_signals',
        'native_execution_conformance','export_file_hash','input_dataset_sha256','signal_count') if k in structured}
    native_report=((structured.get('native_execution_conformance') or {}).get('report') or {})
    item['native_capsule_source_matches_report']=capsule_sources.get(row['task_id'])==native_report.get('source')
    item['input_artifact']={k:(ev.get('research_input_artifact') or {}).get(k) for k in (
        'ok','artifact_id','artifact_version','bundle_sha256','manifest_sha256','research_identity','errors','failure_stage','transport_failure')}
    item['metadata']={k:(ev.get('deterministic_validator_metadata') or {}).get(k) for k in (
        'runtime_audit_valid','execution_contract_sha256','errors')}
    artifact=ev.get('research_input_artifact') or {}
    expected=p['research_input_artifact']
    item['task_binding_checks']={
        'program_hash_matches_registered_canonical_json':any(p.get('research_program_sha256')==r['canonical_json_sha256'] for r in o['program_files']),
        'artifact_identity_and_hashes':artifact.get('ok') is True and all(artifact.get(k)==expected.get(k) for k in (
            'artifact_id','artifact_version','bundle_sha256','manifest_sha256','research_identity')),
        'metadata_execution_contract':item['metadata']['runtime_audit_valid'] is True and item['metadata']['execution_contract_sha256']==p['execution_contract_sha256'],
        'window_and_external_fetch':ev.get('timerange')==p['timerange'] and ev.get('external_fetch_allowed') is False}
    item['frozen_inputs']={k:p.get(k) for k in ('candidate_stage','timerange','pair','timeframe',
        'fee','slippage_assumption','stress_slippage_assumption','initial_balance','stake_amount',
        'leverage','max_open_trades','data_fingerprint','strategy_file_sha256','strategy_contract_sha256',
        'cashflow_evidence_contract','candidate_contract_path')}
    manifest_name=Path(urlparse(expected['manifest_url']).path).name
    assert manifest_name.startswith('qf_research_artifact_') and manifest_name.endswith('.json')
    manifest_path=R/'11_packages/research_artifacts'/manifest_name
    assert manifest_path.stat().st_size<=256*1024
    manifest_bytes=manifest_path.read_bytes()
    assert hashlib.sha256(manifest_bytes).hexdigest()==expected['manifest_sha256']
    manifest=json.loads(manifest_bytes)
    item['retained_market_components']=[{k:x.get(k) for k in ('component','artifact_path','sha256','row_count',
        'first_timestamp_ms','last_timestamp_ms')} for x in manifest['components']]
    item['input_dataset_manifest']=ev.get('input_dataset_manifest')
    item['execution_failure']={k:ev[k] for k in ('reason','error','errors','failure_stage','execution_error','returncode','exit_code') if k in ev}
    cash=structured.get('trade_cashflow_evidence')
    if isinstance(cash,dict):
        item['raw_cashflow']={k:cash.get(k) for k in (
            'schema','status','valid','complete','strategy','canonical_sha256','contract_sha256',
            'count','reconciliation','totals','native_profit_total_abs','native_profit_abs_tolerance','errors','validity_scope')}
        try:
            summary=validated_cashflow(structured,p)
        except (ValueError,TypeError,KeyError) as exc:
            item['cashflow_consumer_validation']={'valid':False,'error':str(exc)}
        else:
            item['cashflow_consumer_validation']={'valid':True,**summary}
            item['cashflow_only_branch']=cashflow_branch(cash) if ev.get('status_ok') is True else None
            t=cash['totals'];denom=Decimal(t['open_notional'])+Decimal(t['close_notional'])
            item['net_bps_per_executed_notional']=str(Decimal(10000)*Decimal(t['net_after_slippage'])/denom) if denom else None
            trades=cash['trades']
            durations=[(Decimal(x['close_timestamp'])-Decimal(x['open_timestamp']))/Decimal(3600000) for x in trades]
            item['exposure']={'trade_count':len(trades),'long_count':sum(x.get('direction')=='long' for x in trades),
                'short_count':sum(x.get('direction')=='short' for x in trades),
                'notional_hours':str(sum((Decimal(x['open_notional'])*h for x,h in zip(trades,durations)),Decimal(0))),
                'mean_duration_hours':str(sum(durations)/len(durations)) if durations else None,
                'max_duration_hours':str(max(durations)) if durations else None,
                'funding_settlement_timeline_proven_by_aggregate':False}
    o['evidence'].append(item)
statepath=R/'14_ledgers/research_program_state.json'
if statepath.exists():
    assert statepath.stat().st_size<=4*1024*1024
    b=statepath.read_bytes();state=json.loads(b)
    o['observer_state']={'path':str(statepath),'sha256':hashlib.sha256(b).hexdigest(),
        'generated_at':state.get('generated_at'),'programs':[p for p in state.get('programs',[]) if p.get('program_id')==PROGRAM]}
o['latest_task_states']=[{'task_id':tid,'trial_id':t['params'].get('research_program_trial_id'),
    'status':t.get('status'),'timestamp':t.get('timestamp'),'claim_id':t.get('claim_id')} for tid,t in latest.items()]
print(json.dumps(o,ensure_ascii=True,allow_nan=False))
'''

if __name__ == "__main__":
    result = context.run(CODE, limit=45)
    snapshots = HERE / "development-observations"
    snapshots.mkdir(exist_ok=True)
    prior = HERE / "development-observation.json"
    if prior.exists():
        raw = prior.read_bytes()
        previous = json.loads(raw)
        previous_name = previous["observed_at"].replace(":", "-") + ".json"
        preserved = snapshots / previous_name
        if preserved.exists():
            assert preserved.read_bytes() == raw
        else:
            with preserved.open("xb") as handle:
                handle.write(raw)
    raw = (json.dumps(result, ensure_ascii=True, indent=2) + "\n").encode()
    output = snapshots / (result["observed_at"].replace(":", "-") + ".json")
    with output.open("xb") as handle:
        handle.write(raw)
    print(json.dumps({"observed_at": result["observed_at"], "tasks": result["latest_task_states"],
        "evidence": [{"task_id":e.get('task_id'),'type':e.get('evidence_type'),
            'status_ok':e.get('status_ok'),'hash_verified':e.get('hash_verified'),
            'cashflow_totals':(e.get('raw_cashflow') or {}).get('totals'),
            'count':(e.get('raw_cashflow') or {}).get('count'),
            'binding':e.get('task_binding_checks'),'custody':e.get('received_body_custody'),
            'exposure':e.get('exposure'),'net_bps':e.get('net_bps_per_executed_notional')}
            for e in result["evidence"]],
        "observer_state": {'generated_at':result.get('observer_state',{}).get('generated_at'),
            'programs':[{'status':p.get('status'),'evidence_trials':list(p.get('evidence',{}))} for p in result.get('observer_state',{}).get('programs',[])]},
        'snapshot_path':str(output),'snapshot_sha256':hashlib.sha256(raw).hexdigest(),
        'program_files':result['program_files']}, indent=2))

"""Retained illustrative trade repeated for byte/CPU capacity ONLY; not research."""
from pathlib import Path
from copy import deepcopy
from decimal import Decimal
import base64,json,sys,time,tracemalloc
HERE=Path(__file__).resolve().parents[1];sys.path.insert(0,str(HERE/'runtime'));sys.dont_write_bytecode=True
import qf_ft9_received_cost_r1 as h
import qf_ft9_evidence_transport_r1 as t
c,l=h.cost();v=json.loads((HERE.parent/'typed-ft9-capsule-forward-r2/verification/SYNTHETIC_REQUEST.json').read_bytes());src,parts=c.read_capsule(base64.b64decode(v['capsule_b64']))
results=[]
for n in (100,1000):
    p=deepcopy(v['params']);p['cashflow_evidence_contract']['max_trades']=1000
    p.update(D_ft_child_export='typed-FT9-finite-backtesting-memory-r5',runtime_profile='freqtrade-2026.9-staged-v1',research_only=True,candidate_stage='development',
        live_forbidden=True,dry_run_forbidden=True,auto_download_missing_data=False,timeout_seconds=120,
        execution_contract_sha256=p['deterministic_validator_metadata']['execution_contract_sha256'],
        research_input_artifact={'artifact_id':'synthetic','artifact_version':'1','bundle_sha256':'a'*64,'manifest_sha256':'b'*64,'research_identity':{'sample':'capacity_only'}})
    context=deepcopy(src['context']);context['params_sha256']=c.params_digest(p)
    stats=json.loads(parts['stats.json']);native=stats['strategy'][p['strategy_class']]
    trade=deepcopy(native['trades'][0]);native['trades']=[]
    for ordinal in range(n):
        row=deepcopy(trade);row['open_timestamp']=native['backtest_start_ts']+ordinal;row['close_timestamp']=native['backtest_start_ts']+10000+ordinal
        row['orders'][0]['order_filled_timestamp']=row['open_timestamp'];row['orders'][1]['order_filled_timestamp']=row['close_timestamp'];native['trades'].append(row)
    native['total_trades']=n;stats['strategy_comparison'][0]['trades']=n
    native['profit_total_abs']=str(Decimal('10.79')*n);native['profit_total']=str(Decimal(native['profit_total_abs'])/Decimal(1000));native['profit_total_pct']=str(Decimal(native['profit_total'])*100)
    raw=c.make_capsule(json.dumps(stats).encode(),parts['export_metadata.json'],p,parts['strategy.py'],json.loads(parts['runtime_audit.json']),src['runtime_identity'],context,v['window'])
    started=time.monotonic();tracemalloc.start()
    value,paired,bound,source=h.summary(raw,p,context,v['window']);elapsed=time.monotonic()-started;current,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
    proc={'returncode':0,'timeout':False,'input_fully_sent':True,'pipe_threads_closed':True,'tree_exit_confirmed':True,'job_close_confirmed':True,'terminal_marker_committed':True,'schema':'typed_FT9_memory_kernel_process_r7','elapsed_seconds':1,
         'stdout_bytes':100,'stderr_bytes':0,'stdout_sha256':'0'*64,'stderr_sha256':'0'*64,'request_sha256':'1'*64,
         'raw_stderr_exported':False,'automatic_retry':False,'refund':False}
    parent={'capsule_reference':{'context':context},'process':proc,'verifier_process':dict(proc),'candidate':paired,
      'capture_identity':{'stats_sha256':source['files']['stats.json']['sha256'],'metadata_sha256':source['files']['export_metadata.json']['sha256'],'runtime_identity':source['runtime_identity'],'execution_window_seconds':v['window']},
      'parent_preparation':{'retained_artifact':{'prepared':dict(p['research_input_artifact'],ok=True)}}}
    from types import SimpleNamespace
    document=t.document(SimpleNamespace(task={'task_id':context['task_id'],'claim_id':context['claim_id'],'worker_generation':context['worker_generation'],'params':p}),raw,parent)
    assert n==value['total_trades'] and len(document)<8192 and len(h.encoded(value))<=h.MAX_RECOMPUTED
    results.append({'trades':n,'capsule_bytes':len(raw),'document_bytes':len(document),'recomputed_summary_bytes':len(h.encoded(value)),'elapsed_seconds_with_tracemalloc':elapsed,'python_tracemalloc_peak_bytes':peak,'eight_checks_MATCH':all(v['quality']=='MATCH' for v in bound['report']['checks'].values())})
print(json.dumps({'schema':'FT9_finite_receipt_capacity_r1','results':results,'input':'synthetic repeated illustrative trade, no independent market/engine/economic evidence','limits':{'capsule':h.MAX_CAPSULE,'document':h.MAX_DOCUMENT,'active_result_reference':8192,'pure_recomputed_original_result_bound':h.MAX_RECOMPUTED},'production_calls':0},sort_keys=True))

"""Read-only replay of original exports, not an economic rerun or admission."""
import sys
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from context import run, save

CODE = r'''
import sys, json, hashlib, datetime, sqlite3
from pathlib import Path
sys.dont_write_bytecode=True
R=Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'))
from qf_native_execution_artifact import read_capsule, recompute_native_execution
from qf_research_cashflow import build_cashflow_evidence, load_export_bytes
from normal_run_recovered_consumer import structured_projection
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sources':{},'children':{},'canonical_evidence':[]}
capsules={
 '01':'2026-09-20T06-05-51_local-01_0fb8e305d224_native_source_recovery_ff522adcfddab51f75e9462b44b0e9c1889b53c4f54723153f74075471609b90.zip',
 '02':'2026-09-20T07-46-36_local-01_367759310114_native_execution_sources_58fa3561f160d7891217af142c08f2de1fde8d01b09f389440e42fb8d08a903a.zip',
 '03':'2026-09-20T08-07-02_local-01_a36564c731fc_native_execution_sources_1d5f66113c2ec2e05ea2fc73ce9507a07ffb945dd2e8e04f65f50c784e05e380.zip'}
for child,basename in capsules.items():
 program=R/'11_packages/research_programs'/('economic-loop-c01-governed-r9-child-'+child+'-run-01')
 p=program/'trial.task.json';b=p.read_bytes();task=json.loads(b)
 out['sources'][str(p)]={'sha256':hashlib.sha256(b).hexdigest(),'text':b.decode()}
 for p in [program/'program.json',program/'proposal.received.json',program/('economic-loop-c01-governed-r9-child-'+child+'-run-01-trial.contract.json'),R/'11_packages/research_supply'/('economic-loop-c01-governed-r9-child-'+child)/'requests/001/request.json']:
  b=p.read_bytes();out['sources'][str(p)]={'sha256':hashlib.sha256(b).hexdigest(),'text':b.decode()}
 cap_path=R/'03_evidence/inbox'/basename;cap=cap_path.read_bytes()
 source,parts=read_capsule(cap);export=load_export_bytes(parts['stats.json']);params=task['params']
 cash=build_cashflow_evidence(export,params['strategy_class'],params)
 structured=structured_projection(export,params)
 report=recompute_native_execution(cap,params,structured,source['execution_window_seconds'])
 out['children'][child]={'task_id':task['task_id'],'capsule_path':str(cap_path),'capsule_sha256':hashlib.sha256(cap).hexdigest(),
  'source':source,'cashflow':cash,'native_recomputed':report,'strategy_text':parts['strategy.py'].decode(),
  'native_trade_count':len(export['strategy'][params['strategy_class']]['trades']),
  'native_trades':export['strategy'][params['strategy_class']]['trades']}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('pragma query_only=on')
for seq,ledger,body in c.execute("select commit_seq,ledger_path,payload_json from outbox where commit_seq>=4385 and commit_seq<=4470 and ledger_path like '%evidence%'"):
 row=json.loads(body)
 if any(name in body for name in capsules.values()) or any('economic-loop-c01-governed-r9-child-'+n+'-run-01-trial-001' in body for n in capsules):
  out['canonical_evidence'].append({'commit':seq,'ledger':ledger,'record':row})
c.close()
for name in ['development_economic_interpretation.py','daily_report_v6.py','daily_report_canonical_snapshot.py','research_operating_report.py','canonical_research_evidence_projector.py']:
 p=R/'10_scripts'/name
 if p.is_file():
  b=p.read_bytes();out['sources'][str(p)]={'sha256':hashlib.sha256(b).hexdigest(),'text':b.decode()}
for p in [R/'04_reports/R47.json',R/'04_reports/R46.json',R/'04_reports/operating_daily/qf-daily-20260920-bj0600/current.json']:
 if p.is_file():
  b=p.read_bytes();out['sources'][str(p)]={'sha256':hashlib.sha256(b).hexdigest(),'text':b.decode()}
print(json.dumps(out,default=str))
'''

if __name__ == '__main__':
    result=run(CODE,180)
    save('r48-continuation/economic-truth/raw-recomputation.json',result)
    print(json.dumps({'at':result['at'],'children':{k:{'task':v['task_id'],'cashflow_sha256':v['cashflow']['canonical_sha256'],'totals':v['cashflow']['totals'],'source':v['source'],'checks':v['native_recomputed']['checks']} for k,v in result['children'].items()},'canonical_refs':len(result['canonical_evidence'])},ensure_ascii=False))

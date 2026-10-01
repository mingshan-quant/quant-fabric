"""Exact, discovery-only canonical task/result readback."""
import json
from read_current import HERE, context

CODE=r'''
import datetime,hashlib,json,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric');o={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'tasks':{},'results':{},'files':{}}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON')
ids=['observer-organ-bnb_strategy_family_-btc_usdt_usd-20260915-lay074207',
 'root-ascent-paired-basis-sign-calibration-620b42b9e73a15f4-118-001',
 'root-ascent-paired-basis-sign-calibration-620b42b9e73a15f4-117-001']
for tid in ids:
 v=c.execute('SELECT payload_json FROM outbox WHERE ledger_path=? AND json_extract(payload_json,\'$.task_id\')=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 1',(str(R/'14_ledgers/tasks.jsonl'),tid)).fetchone()
 t=json.loads(v[0]);p=t['params'];assert p['candidate_stage']=='discovery' and not p.get('forward_timerange')
 if p.get('oos_timerange'):
  assert p['timerange'].split('-')[1] <= p['oos_timerange'].split('-')[0]
 o['tasks'][tid]=t
 o['results'][tid]=[json.loads(raw) for (raw,) in c.execute('SELECT payload_json FROM outbox WHERE ledger_path=? AND json_extract(payload_json,\'$.task_id\')=? ORDER BY commit_seq DESC,ordinal DESC LIMIT 1',(str(R/'14_ledgers/results.jsonl'),tid))]
c.close()
paths=['11_packages/research_programs/root-ascent-paired-620b42b9e73a15f4-w118/task-template.json',
 '11_packages/strategy_family_candidates/btc_basis_dislocation_relative_value_reversion_v1.contract.json']
for name in paths:
 p=R/name;raw=p.read_bytes();o['files'][name]={'sha256':hashlib.sha256(raw).hexdigest(),'text':raw.decode()}
o['relevant_names']={}
for name in ['09_configs/schemas','14_ledgers','04_reports/CODEX-QUANT-ROOT-ASCENT-20260909','11_packages']:
 o['relevant_names'][name]=[p.name for p in (R/name).iterdir() if any(x in p.name.lower() for x in ('r2','readiness','lineage','85','source','blueprint'))]
print(json.dumps(o))
'''

if __name__=='__main__':
    r=context.run(CODE);(HERE/'development-read.json').write_text(json.dumps(r,indent=2)+'\n')
    for name,item in r['files'].items():
        p=HERE/'snapshot'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(item['text'])
    for tid,rows in r['results'].items():
        print(tid,[{'keys':list(v),'details':list((v.get('details') or {}))} for v in rows])
    print(json.dumps(r['relevant_names'],indent=2))

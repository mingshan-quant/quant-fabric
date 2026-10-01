"""Existing guarded SSH transport; bounded reads only, outputs local to this package."""
import hashlib
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import context

CODE = r'''
from pathlib import Path
import datetime,hashlib,json
R=Path('/opt/quant-fabric')
B=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01'
paths=[R/'09_configs/research_programs_v1.json',R/'11_packages/research_supply/economic-loop-supply-c01-20260919/policy.json']
paths += [B/'supply-deployment'/n for n in ['observer_candidate_bridge.py.preimage','safe_task_ingestion.py.preimage','registry.preimage.json']]
paths += [B/'operations/preimage/10_scripts'/n for n in ['mission_live_facts.py','observer_knowledge_projection.py','operating_report.py','reporting_dimensions.py','reporting_snapshot.py','research_program_controller.py']]
D=B/'worker-publication/targets/v122/transaction-120-to-122'
paths += [p for p in D.rglob('*') if p.is_file() and (p.suffix in ['.json','.zip'] or p.name=='transaction.json')]
rows=[]
for p in paths:
 d={'path':str(p),'exists':p.is_file()}
 if p.is_file():
  raw=p.read_bytes();d.update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
  if p==R/'09_configs/research_programs_v1.json':
   reg=json.loads(raw);d.update(development_supply=reg.get('development_supply'),programs=reg.get('programs'))
 rows.append(d)
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'mode':'guarded_read_only','files':rows,'worker':{k:n.get(k) for k in ['timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','worker_generation']}}))
'''
if __name__ == '__main__':
    result = context.run(CODE, 45)
    path = HERE / 'fresh-preimages.json'
    path.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'missing':[r['path'] for r in result['files'] if not r['exists']],'worker':result['worker']}))

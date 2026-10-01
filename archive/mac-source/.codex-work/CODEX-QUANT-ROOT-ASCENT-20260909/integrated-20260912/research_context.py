"""Read only public precommit metadata and the existing one-shot settlement."""
import hashlib
import json
from pathlib import Path
import subprocess
from context import B, SSH, PY

SCRIPT = r'''
import datetime,hashlib,json,pathlib,sqlite3
R=pathlib.Path('/opt/quant-fabric'); D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
s=json.loads((R/'14_ledgers/v81_information_gain_state.json').read_text())
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
'precommit':{k:s.get(k) for k in ('pending_candidate','pending_candidate_sha256','phase','source_artifact_sha256','validation_escrow_sha256','next_reopen_at')},'budget':{}}
for n,p in [('settlement',D/'research/calendar-control-20260911/settlement.json'),
 ('registry',R/'09_configs/research_programs_v1.json'),
 ('program',R/'11_packages/research_programs/carry-cashflow-development-20260909-v10/program.json')]:
 b=p.read_bytes();out['budget'][n]={'path':str(p),'sha256':hashlib.sha256(b).hexdigest(),'data':json.loads(b)}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON')
out['settlement_commit']=[{'ledger':r[0],'record':json.loads(r[1])} for r in c.execute('SELECT ledger_path,payload_json FROM outbox WHERE commit_seq=2865')]
c.close();print(json.dumps(out,ensure_ascii=False))
'''
if __name__=='__main__':
    p=subprocess.run(SSH+[PY+' -B -'],input=SCRIPT,text=True,capture_output=True,check=True,timeout=30)
    data=json.loads(p.stdout)
    path=B/'research-context.json'
    with path.open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
    print(json.dumps({'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'at':data['at'],
                      'phase':data['precommit']['phase'],'remaining':data['budget']['settlement']['data']['remaining']}))

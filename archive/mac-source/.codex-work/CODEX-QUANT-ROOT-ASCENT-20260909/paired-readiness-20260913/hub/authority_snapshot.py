"""Read exact active program/grant sources plus direct simulation dependencies."""
import base64
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from context import run

CODE = r'''
import base64,datetime,hashlib,json,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric');out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
paths=['10_scripts/'+n+'.py' for n in ['research_program_recovery','development_economic_interpretation',
 'capacity_guard','hypothesis_execution_gate','worker_lane_governance_gate','qf_native_execution_artifact','qf_research_cashflow']]
paths+=['00_root_seed/distributed_quant_self_operating_root_v9.txt',
 '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/MISSION.md',
 '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/calendar-control-20260911/allocation.json',
 '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/calendar-control-20260911/OWNER_GRANT.txt']
registry=json.loads((R/'09_configs/research_programs_v1.json').read_bytes())
for ref in registry['programs']:
 paths.append(ref['path'])
 program=json.loads((R/ref['path']).read_bytes())
 owner=program.get('owner_allocation') or {}
 if owner.get('source'):paths.append(owner['source'])
 if owner.get('allocation_record'):paths.append(owner['allocation_record'])
for name in dict.fromkeys(paths):
 p=R/name
 if not p.is_file():out['files'][name]={'missing':True};continue
 raw=p.read_bytes();assert len(raw)<300000
 out['files'][str(p.relative_to(R))]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
out['canonical_head']=c.execute('SELECT max(commit_seq) FROM outbox').fetchone()[0]
out['ledger_inventory']=[list(r) for r in c.execute('SELECT ledger_path,COUNT(*) FROM outbox GROUP BY ledger_path')]
rows=c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE payload_json LIKE '%OWNER_EXPLICIT%' OR payload_json LIKE '%owner_grant_sha256%' OR payload_json LIKE '%REOPEN%' OR payload_json LIKE '%620b42b9e73a15f4%' ORDER BY commit_seq,ordinal")
def clean(o):
 if isinstance(o,dict):return {k:('[REDACTED]' if any(s in k.lower() for s in ['token','secret','password','api_key','authorization']) else clean(v)) for k,v in o.items()}
 if isinstance(o,list):return [clean(v) for v in o]
 return o
out['matching_rows']=[{'commit':a,'ledger':b,'record':clean(json.loads(d))} for a,b,d in rows]
c.close();print(json.dumps(out))
'''

if __name__ == '__main__':
    result = run(CODE, 120)
    for name, rec in result['files'].items():
        if 'base64' not in rec:
            continue
        raw = base64.b64decode(rec.pop('base64'))
        assert hashlib.sha256(raw).hexdigest() == rec['sha256']
        p = HERE / 'live' / name
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open('xb') as f:
            f.write(raw)
    with (HERE / 'authority-snapshot.json').open('x') as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(json.dumps(result, indent=2, ensure_ascii=False))

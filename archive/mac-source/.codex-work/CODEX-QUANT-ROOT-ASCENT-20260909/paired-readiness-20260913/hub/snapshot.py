"""Guarded read-only Hub source and bounded governance snapshot."""
import base64
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from context import run

CODE = r'''
import ast,base64,datetime,hashlib,json,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric')
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
     'guard_passed':{'hostname':'cloud-hub-01','instance':'i-j6c5p1lit9c8w4oq4wlr','region':'cn-hongkong','ip':'47.239.19.85'},'files':{}}
names=['paired_research_contract.py','paired_program_runtime.py','research_program_controller.py',
       'worker_dispatch_gate.py','safe_task_ingestion.py','qf_paired_calibration.py',
       'research_identity_v7.py','v8_canonical_kernel.py','strategy_compatibility.py','active_root_contract.py',
       'research_data_time_contract.py','metadata_preflight_observability_contract.py','jsonl_safe_reader.py',
       'topology_policy.py','private_paired_artifact.py']
for name in names:
 p=R/'10_scripts'/name
 raw=p.read_bytes()
 out['files'][str(p.relative_to(R))]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
for rel in ['09_configs/research_programs_v1.json','14_ledgers/research_program_state.json','00_root_seed/current_root_package.json']:
 p=R/rel
 raw=p.read_bytes()
 out['files'][rel]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
p=R/'06_services/cloud-hub-api/main.py'; raw=p.read_bytes(); s=raw.decode();tree=ast.parse(s);lines=s.splitlines(True)
out['api_identity']={'path':str(p),'sha256':hashlib.sha256(raw).hexdigest()}
out['api_functions']=[{'name':n.name,'start':n.lineno,'end':n.end_lineno} for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))]
out['api_paired_edges']=[{'start':n.lineno,'end':n.end_lineno,'name':getattr(n,'name',None),'source':''.join(lines[n.lineno-1:n.end_lineno])} for n in tree.body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ImportFrom,ast.Import)) and 'paired' in ''.join(lines[n.lineno-1:n.end_lineno]).lower()]
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON')
out['canonical_head']=c.execute('SELECT max(commit_seq) FROM outbox').fetchone()[0]
out['governance_inventory']=[list(r) for r in c.execute("SELECT ledger_path,COUNT(*),MIN(commit_seq),MAX(commit_seq) FROM outbox WHERE ledger_path LIKE '%budget%' OR ledger_path LIKE '%allocation%' OR ledger_path LIKE '%governance%' OR ledger_path LIKE '%reopen%' OR ledger_path LIKE '%program%' GROUP BY ledger_path")]
out['governance_rows']=[{'commit':a,'ledger':b,'record':json.loads(d)} for a,b,d in c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE ledger_path LIKE '%budget%' OR ledger_path LIKE '%allocation%' OR ledger_path LIKE '%governance%' OR ledger_path LIKE '%reopen%' OR ledger_path LIKE '%research_program%' ORDER BY commit_seq,ordinal")]
c.close()
out['governance_paths']=[str(p.relative_to(R)) for top in ['00_root_seed','09_configs','14_ledgers','04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'] for p in (R/top).rglob('*') if p.is_file() and any(k in p.name.lower() for k in ['budget','allocation','reopen','grant']) and not any(k in str(p).lower() for k in ['secret','credential','token','api_key'])]
print(json.dumps(out))
'''

if __name__ == '__main__':
    result = run(CODE, 120)
    folder = HERE / 'live'
    for name, rec in result['files'].items():
        raw = base64.b64decode(rec.pop('base64'))
        assert hashlib.sha256(raw).hexdigest() == rec['sha256']
        p = folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open('xb') as f:
            f.write(raw)
    with (HERE / 'live-snapshot.json').open('x') as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(json.dumps({k:v for k,v in result.items() if k not in ['api_paired_edges','governance_rows','api_functions']}, indent=2))

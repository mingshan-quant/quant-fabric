"""Read only this exact task's canonical rows and original hash-bound evidence."""
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess

BASE=Path(__file__).resolve().parent
remote=r'''
import ast,hashlib,importlib.util,json,sys
from datetime import datetime,timezone
from pathlib import Path
sys.dont_write_bytecode=True
root=Path('/opt/quant-fabric')
base=root/'04_reports/governance-receiving-20261009-r1/budget100-20261009/profile163-once'
old=root/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/worker163-candidate'
common_raw=(old/'maintenance010_common.py').read_bytes()
assert hashlib.sha256(common_raw).hexdigest()=='4749222939d3cb1382db254ae031d6bf7b272ac9607d5faf2732ff6a9bdcbfeb'
spec=importlib.util.spec_from_file_location('profile_read_common',old/'maintenance010_common.py')
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
c.TASK='qf-material-profile163-readonly-20261009-001'
raw=c.read(old/'collect_maintenance010_r2.py')
assert c.sha(raw)=='1688b66c96dcd40600a42f14cb0184ffca6943c7b58d3bf835593d5a52042549'
tree=ast.parse(raw)
nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in ('selected_rows','read_small_report','evidence')]
assert len(nodes)==3
import os,stat
namespace={'c':c,'Path':Path,'json':json,'os':os,'stat':stat}
exec(compile(ast.Module(body=nodes,type_ignores=[]),str(old/'collect_maintenance010_r2.py'),'exec'),namespace)
intent=json.loads(c.read(base/'ingest.intent.json'))
assert intent['task_id']==c.TASK and intent['mode']=='ingest'
db=c.database()
try:
    end=c.ceiling(db);floor=intent['pre_call_canonical_ceiling']
    rows=namespace['selected_rows'](db,floor,end)
finally:db.close()
reports=namespace['evidence'](rows)
summary=[]
for row in rows:
    p=row['payload']
    summary.append({'commit_seq':row['commit_seq'],'ordinal':row['ordinal'],
        'ledger':Path(row['ledger_path']).name,
        **{k:p.get(k) for k in ('event','status','result_status','task_id','task_type','claim_id','worker_generation','node_id','failure_reason')}})
print(json.dumps({'observed_utc':datetime.now(timezone.utc).isoformat(),'task_id':c.TASK,
    'canonical_floor':floor,'canonical_ceiling':end,'rows':rows,'reports':reports,'summary':summary,
    'read_only':True,'task_dispatched_by_collector':False,'Provider_calls':0},ensure_ascii=False))
'''
result=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=10','-p','443','cloud-hub-01',
    '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -I -B -'],
    input=remote,text=True,capture_output=True,timeout=30)
if result.returncode:
    print(result.stderr[-2000:]);raise SystemExit(result.returncode)
value=json.loads(result.stdout)
stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
path=BASE/('COLLECT_'+stamp+'.json')
with path.open('x') as stream:json.dump(value,stream,ensure_ascii=False,indent=2)
print(json.dumps({'path':str(path),'summary':value['summary'],
    'reports':[{'stored_as':r['stored_as'],'readback':r['readback']} for r in value['reports']]},ensure_ascii=False))

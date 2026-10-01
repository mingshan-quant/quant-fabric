"""Capture fresh incident/task identity and exact source snapshots, read-only."""
import hashlib,json
from context import B,REMOTE,run,save,stage_files

CODE=r'''
from pathlib import Path
import datetime,hashlib,json,sqlite3,os
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
x={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':[],'source':[]}
for p in [R/'04_reports'/n for n in ('paired_economic_execution_20260913_R1.json','defect_package_paired_preflight_20260913_R1.json','funnel_economic_evidence_velocity_20260913_R1.json','paired_planned_task_20260913.json')]+[R/'00_root_seed/current_root_package.json',R/'09_configs/research_programs_v1.json',R/'14_ledgers/research_program_state.json']:
 if p.is_file():x['files'].append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'text':p.read_text()})
for p in [R/'11_packages/local-worker-client_windows_v1'/n for n in ('worker_client.py','qf_paired_worker.py','qf_paired_readiness.py','qf_paired_calibration.py','qf_paired_contract.py')]+[R/'10_scripts'/n for n in ('paired_program_runtime.py','paired_research_contract.py','research_program_controller.py','worker_dispatch_gate.py','canonical_delivery_registry.py')]:
 if p.is_file():x['source'].append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'text':p.read_text()})
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True);c.execute('PRAGMA query_only=ON')
x['head']=c.execute('select max(commit_seq) from outbox').fetchone()[0]
x['records']=[{'commit':s,'ledger':l,'record':json.loads(b)} for s,l,b in c.execute('select commit_seq,ledger_path,payload_json from outbox where commit_seq>=3316 order by commit_seq,ordinal') if any(t in b for t in ('620b42b9e73a15f4','PAIRED','paired','REPORT_CANONICAL_SOURCE_UNAVAILABLE'))]
c.close()
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01'];x['worker']={k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','runtime_instance_id','startup_owner')}
fs=os.statvfs(R);x['capacity']={'available':fs.f_bavail*fs.f_frsize,'total':fs.f_blocks*fs.f_frsize}
print(json.dumps(x))
'''
result=run(CODE,90)
save('initial-p0.json',result)
for row in result['source']:
    p=B/'preimage'/row['path'].removeprefix('/opt/quant-fabric/');p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb') as f:f.write(row['text'].encode())
    assert hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256']
for row in result['files']:
    p=B/'originals'/row['path'].split('/')[-1];p.parent.mkdir(exist_ok=True)
    with p.open('xb') as f:f.write(row['text'].encode())
    assert hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256']
receipt={'mission':B.parent.name,'defect':'QF-DEFECT-PAIRED-LIVE-PREFLIGHT-20260913','at':result['at'],'root_unchanged':any(r['sha256']=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d' for r in result['files']),
 'sources':[{k:v for k,v in r.items() if k!='text'} for r in result['files']],'new_allocation':False,'builder_self_acceptance':False}
save('intake-receipt.json',receipt)
stage_files([B/'OWNER_SCOPE.md',B/'intake-receipt.json']+[p for p in (B/'originals').iterdir()])
print(json.dumps({'at':result['at'],'head':result['head'],'worker':result['worker'],'records':len(result['records']),'sources':[r['path'] for r in result['source']]}))

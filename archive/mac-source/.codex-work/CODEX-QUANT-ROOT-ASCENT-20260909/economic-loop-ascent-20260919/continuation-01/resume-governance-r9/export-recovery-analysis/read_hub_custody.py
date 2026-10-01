"""Exact-task canonical metadata and recovery consumer sources; no dispatch/import."""
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
C = HERE.parents[1]
spec = importlib.util.spec_from_file_location('c_readonly_context', C / 'context.py')
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)
CODE = r'''
import base64,datetime,hashlib,json,os,sqlite3,sys
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
T='economic-loop-c01-governed-r9-child-01-run-01-trial-001'
def readonly(event,args):
 if event in {'subprocess.Popen','os.system'} or event.startswith('socket.'): raise RuntimeError('readonly')
 if event=='open':
  mode,flags=args[1],args[2]
  if (isinstance(mode,str) and any(x in mode for x in 'wax+')) or (isinstance(flags,int) and flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC)): raise RuntimeError('readonly')
sys.addaudithook(readonly)
files={}
def capture(p,limit=200000):
 if p.is_file():
  raw=p.read_bytes()
  if len(raw)>limit:raise ValueError('size')
  files[str(p)]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'base64':base64.b64encode(raw).decode()}
for name in ['native_execution_result_custody.py','qf_native_execution_artifact.py','worker_dispatch_gate.py','development_economic_interpretation.py']:
 capture(R/'10_scripts'/name)
W=D/'economic-loop-ascent-20260919/continuation-01/worker-publication/targets/v130/stage-v130'
for name in ['qf_native_execution_artifact.py','qf_paired_worker.py']:
 capture(W/name)
capture(D/'research/prepare_original_recovery_task.py')
db=R/'14_ledgers/v8_canonical_core.sqlite3'
connection=sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=5)
connection.execute('PRAGMA query_only=ON')
rows=connection.execute('SELECT ledger_path,payload_json,commit_seq,ordinal FROM outbox WHERE json_extract(payload_json,?)=? ORDER BY commit_seq,ordinal LIMIT 129',('$.task_id',T)).fetchall()
connection.close()
if len(rows)>=129:raise ValueError('history_bound')
outrows=[]
tasks=[]
for ledger,raw,seq,ordinal in rows:
 v=json.loads(raw)
 keys=['task_id','task_type','target_node','status','timestamp','created_at','finished_at','claim_id','worker_generation','result_id','summary','_v8_commit_sha256','evidence_id','evidence_type','content_sha256','stored_as','node_id','require_worker_version']
 entry={'ledger':ledger,'commit_seq':seq,'ordinal':ordinal,'payload_sha256':hashlib.sha256(raw.encode()).hexdigest(),**{k:v[k] for k in keys if k in v}}
 att=v.get('producer_attestation')
 if att:
  entry['producer_attestation']={k:att[k] for k in ['attestation_status','runtime_identity_match','conflicts','authenticated_scope','runtime_identity','artifact_binding'] if k in att}
  entry['producer_attestation']['lineage']={k:att.get('lineage',{}).get(k) for k in ['task_id','claim_id','evidence_id']}
 if ledger.endswith('/tasks.jsonl'):
  p=v.get('params') or {}; tasks.append(v)
  entry['params_sha256_canonical']=hashlib.sha256(json.dumps(p,sort_keys=True,ensure_ascii=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
  entry['params']={k:p.get(k) for k in ['research_program_id','research_program_sha256','research_program_trial_id','timeout_seconds','require_trade_cashflows','require_native_execution_contract_v1','strategy_artifact_sha256','execution_contract_sha256','strategy_contract_sha256']}
 if ledger.endswith('/evidence_index.jsonl') and v.get('stored_as') and Path(v['stored_as']).name==v['stored_as']:
  p=R/'03_evidence/inbox'/v['stored_as']
  if p.is_file():
   rawbody=p.read_bytes()
   if len(rawbody)>40*1024*1024:raise ValueError('evidence_byte_limit')
   entry['received_file_sha256']=hashlib.sha256(rawbody).hexdigest();entry['received_bytes']=len(rawbody)
 outrows.append(entry)
registry=R/'09_configs/research_programs_v1.json'
reg=json.loads(registry.read_bytes())
programs=[]
pid=(tasks[-1].get('params') or {}).get('research_program_id') if tasks else None
for ref in reg.get('programs',[]):
 p=(R/ref['path']).resolve();p.relative_to(R)
 raw=p.read_bytes();v=json.loads(raw)
 if v.get('program_id')==pid:
  programs.append({'reference':ref,'actual_sha256':hashlib.sha256(raw).hexdigest(),'program_id':pid,
    'budget':v.get('budget'),'review_consumer':v.get('review_consumer'),'transport_retry_policy':v.get('transport_retry_policy'),'engineering_predecessors':v.get('engineering_predecessors'), 'trials':[{'trial_id':x.get('trial_id')} for x in v.get('trials',[])]})
state=R/'14_ledgers/research_program_state.json'
s=json.loads(state.read_bytes()) if state.is_file() else {}
manifest=R/'11_packages/local-worker-client_windows_v1_manifest.json'
m=json.loads(manifest.read_bytes())
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':files,
 'task_id':T,'canonical_rows':outrows,'programs':programs,
 'registry_sha256':hashlib.sha256(registry.read_bytes()).hexdigest(),
 'program_state':s,
 'worker_manifest':{k:m.get(k) for k in ['worker_version','source_hash','package_hash','files','capabilities']},
 'worker_manifest_file_sha256':hashlib.sha256(manifest.read_bytes()).hexdigest(),
 'scope':'READ_ONLY_EXACT_TASK_METADATA_AND_CODE_NO_DISPATCH_NO_ACCOUNT_READ'}))
'''
result = context.run(CODE, 60)
out = HERE / ('hub-custody-' + result['at'].replace(':', '').replace('-', '').replace('+', '_'))
out.mkdir(parents=True, exist_ok=False)
for remote, record in result['files'].items():
    target = out / 'snapshot' / Path(remote).relative_to('/opt/quant-fabric')
    target.parent.mkdir(parents=True, exist_ok=True)
    raw = base64.b64decode(record.pop('base64'), validate=True)
    if hashlib.sha256(raw).hexdigest() != record['sha256']:
        raise ValueError('snapshot_hash')
    with target.open('xb') as stream:
        stream.write(raw)
    record['local'] = str(target)
with (out / 'receipt.json').open('x') as stream:
    json.dump(result, stream, indent=2)
print(json.dumps({'directory':str(out),'at':result['at'],'canonical_rows':result['canonical_rows'],
                  'programs':result['programs'],'program_state':result['program_state'],
                  'source_hashes':{k:v['sha256'] for k,v in result['files'].items()},
                  'worker_manifest':{k:v for k,v in result['worker_manifest'].items() if k not in ('files','capabilities')}},indent=2))

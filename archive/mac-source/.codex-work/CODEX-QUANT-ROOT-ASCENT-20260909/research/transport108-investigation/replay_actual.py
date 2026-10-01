"""Read-only physical077-080 replay; no live API invocation or ledger write."""
import hashlib
import json
from pathlib import Path
import subprocess

HERE=Path(__file__).resolve().parent
REMOTE=r'''
import ast,hashlib,json,sqlite3,uuid
from datetime import datetime,timedelta,timezone
from pathlib import Path
ROOT=Path('/opt/quant-fabric'); INBOX=ROOT/'03_evidence/inbox'
source=(ROOT/'06_services/cloud-hub-api/main.py').read_bytes()
assert hashlib.sha256(source).hexdigest()=='c008e1a0534f6854492c6adc750518e87fc6d774123459d1eaef49109d874b52'
conn=sqlite3.connect((ROOT/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=3)
conn.execute('PRAGMA query_only=ON')
rows=conn.execute('SELECT o.ledger_path,o.payload_json,o.commit_seq,o.ordinal,o.payload_sha256,k.command_id,k.commit_sha256 FROM outbox o JOIN commits k ON k.commit_seq=o.commit_seq WHERE o.commit_seq BETWEEN 2660 AND 2685 ORDER BY o.commit_seq,o.ordinal LIMIT 256').fetchall()
assert len(rows)<256
conn.close()
tasks={}; indexes={}; generic_indexes={}; evidence_rows=[]; physical=[]
for path,raw,seq,ordinal,payload_sha,command,commit_sha in rows:
 row=json.loads(raw); task_id=row.get('task_id','')
 if not task_id.endswith(('-077','-078','-079','-080')):continue
 assert row.get('_v8_commit_seq')==seq and row.get('_v8_projection_ordinal')==ordinal
 assert row.get('_v8_payload_sha256')==payload_sha and row.get('_v8_command_id')==command and row.get('_v8_commit_sha256')==commit_sha
 physical.append({'task_id':task_id,'ledger':Path(path).name,'commit_seq':seq,'ordinal':ordinal,'payload_sha256':payload_sha,'projection_sha256':hashlib.sha256(raw.encode()).hexdigest()})
 if Path(path).name=='tasks.jsonl':tasks[task_id]=row
 if Path(path).name=='evidence_index.jsonl':generic_indexes[task_id]=row; evidence_rows.append(row)
 if Path(path).name=='evidence_index.jsonl' and row.get('evidence_type')=='worker_self_update':indexes[task_id]=row
manifest=json.loads((ROOT/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes())
target=(manifest['worker_version'].lstrip('Vv'),manifest['package_hash'],manifest['source_hash'],hashlib.sha256(json.dumps(manifest,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest())
output={'read_only':True,'observed_at':datetime.now(timezone.utc).isoformat(),'preimage_main_sha256':hashlib.sha256(source).hexdigest(),'target':target,'physical_rows':physical,'cases':[]}
names={'ensure_worker_upgrade_task','self_update_task_target','normalize_worker_version','next_task_id','_transport_latest_index'}
selected=[n for n in ast.parse(CANDIDATE).body if isinstance(n,ast.FunctionDef) and n.name in names]
assert {n.name for n in selected}==names
for task_id,task in sorted(tasks.items()):
 index=indexes.get(task_id,{})
 # This historical clock includes the captured later recovery releases.
 as_of=datetime(2026,9,9,13,14,tzinfo=timezone.utc)
 decision=self_update_transport_backoff('local-01',target,{task_id:task},lambda tid,t:indexes.get(tid,{}),INBOX,as_of)
 doc=_transport_evidence(task_id,task,index,INBOX)
 # Also inspect bounded allowlisted timing fields when the candidate refuses;
 # this diagnostic never substitutes for candidate authentication.
 observed={}
 name=index.get('stored_as','')
 if name and Path(name).name==name and not (INBOX/name).is_symlink():
  with (INBOX/name).open('rb') as f: raw=f.read(1048577)
  assert len(raw)<=1048576 and hashlib.sha256(raw).hexdigest()==index['content_sha256']
  decoded=json.loads(raw)
  observed={k:decoded.get(k) for k in ('schema_version','task_type','task_id','node_id','started_at','finished_at','current_runtime_instance_id','current_runtime_source_hash','current_version','update_state','status_ok','restart_after_result','activation_pending','target_version')}
  observed['exact_read_timeout']=decoded.get('error')=='The read operation timed out'
 events=[]; created=[]; superseded=[]; memory_states={task_id:task}
 def append_memory(path,row):
  assert path=='memory-tasks'
  created.append(dict(row)); memory_states[row['task_id']]=dict(row)
 ns={'hashlib':hashlib,'json':json,'uuid':uuid,'ensure_failure_pattern_worker_self_update_cascade':lambda:None,
     'current_worker_manifest':lambda:manifest,'current_worker_manifest_identity_hash':lambda:target[3],
     'worker_at_target_package':lambda *a:(False,'fixture-preactivation'),
     'persisted_worker_upgrade_intervention':lambda *a:{},'latest_task_states':lambda:memory_states,
     'self_update_admin_intervention':lambda *a:{},'append_task_generation':events.append,
     'TASK_GENERATION_LEDGER':'memory-generation','EVIDENCE_INDEX':'memory-index',
     'read_jsonl_tail':lambda path,**k:events if path=='memory-generation' else evidence_rows,
     'latest_evidence_by_task':lambda:generic_indexes,'EVIDENCE_INBOX':INBOX,'_transport_time':_transport_time,
     'self_update_transport_backoff':lambda *a:self_update_transport_backoff(*a,now=as_of),
     'worker_supports_self_update':lambda *a:True,'TASKS_LEDGER':'memory-tasks',
     'WORKER_PUBLIC_BASE_URL':'https://47.239.19.85:18080','now_iso':lambda:as_of.isoformat(),
     'append_jsonl':append_memory,'supersede_self_update_task':lambda *a:superseded.append(a)}
 exec(compile(ast.Module(body=selected,type_ignores=[]),'isolated_native_API_body','exec'),ns)
 api_return=ns['ensure_worker_upgrade_task']('local-01','historical-readonly-replay')
 assert ns['ensure_worker_upgrade_task']('local-01','repeat-after-release-evidence')==api_return==''
 assert len(events)==1 and not created and not superseded
 cooldown_proof={'native_api_return':api_return,'native_task_writes':len(created),'native_supersedes':len(superseded),
                 'native_cooldown_events':len(events),'repeat_call_deduped':True}
 as_of=datetime.fromisoformat(decision['retry_not_before'])
 released=ns['ensure_worker_upgrade_task']('local-01','deadline-readonly-replay')
 assert released and ns['ensure_worker_upgrade_task']('local-01','postrelease-repeat')==released
 assert len(created)==1 and not superseded and 'claim_id' not in created[0]
 assert [e['event'] for e in events]==['task_generation_skipped','task_generation_task_created','task_generation_deduped']
 release_proof={'as_of':as_of.isoformat(),'memory_tasks':1,'generation_events':[e['event'] for e in events],
                'same_id_after_release':True,'claim_minted':False}
 expired=self_update_transport_backoff('local-01',target,{task_id:task},lambda tid,t:indexes.get(tid,{}),INBOX,datetime(2026,9,9,13,30,tzinfo=timezone.utc))
 assert expired=={}
 output['cases'].append({'task_id':task_id,'status':task.get('status'),'completed_at':task.get('completed_at'),
    'claimed_at':task.get('claimed_at'),'result_fence_status':task.get('result_fence_status'),
    'claim_id':task.get('claim_id'),'worker_generation':task.get('worker_generation'),
    'actual_parameter_keys':sorted((task.get('params') or {}).keys()),
    'actual_target_params':{k:task['params'].get(k) for k in ('target_worker_version','package_hash','source_hash','manifest_identity_hash')},
    'evidence_attestation':{k:index.get('producer_attestation',{}).get(k) for k in ('attestation_status','authenticated_scope','runtime_identity_match','conflicts','runtime_identity','lineage','artifact_binding')},
    'raw_error_metadata':observed,'physical_candidate_match':_transport_physical_records(task,index,INBOX),
    'candidate_authenticated_raw_match':bool(doc),'as_of':'2026-09-09T13:14:00+00:00','decision':decision,
    'latest_any_evidence_type':generic_indexes[task_id].get('evidence_type'),
    'latest_any_evidence_commit_seq':generic_indexes[task_id].get('_v8_commit_seq'),
    **cooldown_proof,'deadline_release_proof':release_proof,'asof_1330_decision':expired,
    'native_execution':'AST body; all write sinks memory-only'})
print(json.dumps(output))
'''


if __name__=='__main__':
    helper=(HERE/'backoff_candidate.py').read_text()
    candidate=(HERE/'candidate_main.py').read_text()
    script=helper+'\nCANDIDATE='+repr(candidate)+'\n'+REMOTE
    command=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UpdateHostKeys=no',
             '-o','ConnectTimeout=8','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'root@47.239.19.85',
             '/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -']
    result=subprocess.run(command,input=script,capture_output=True,text=True,timeout=40)
    if result.returncode:
        raise RuntimeError(result.stderr[-1800:])
    data=json.loads(result.stdout)
    data['helper_sha256']=hashlib.sha256(helper.encode()).hexdigest()
    data['candidate_main_sha256']=hashlib.sha256(candidate.encode()).hexdigest()
    path=HERE/'ACTUAL_REPLAY_FINAL.json'; path.write_text(json.dumps(data,indent=2)+'\n')
    print(json.dumps({'receipt':str(path),'observed_at':data['observed_at'],'candidate_main_sha256':data['candidate_main_sha256'],
        'cases':[{k:c[k] for k in ('task_id','latest_any_evidence_type','latest_any_evidence_commit_seq',
        'candidate_authenticated_raw_match','native_task_writes','native_cooldown_events','deadline_release_proof','asof_1330_decision')} for c in data['cases']]}))

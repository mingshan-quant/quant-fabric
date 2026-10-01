"""Read-only082 attribution. No HTTP probes, live API calls or remote writes."""
import ast
import hashlib
import json
from pathlib import Path
import subprocess

HERE=Path(__file__).resolve().parent
D=HERE.parents[3]
WORKER=D/'worker-v106/local_worker_client.py'
REMOTE=r'''
import ast,datetime,hashlib,json,os,re,sqlite3,stat,subprocess,time
from pathlib import Path
from urllib.parse import urlsplit
R=Path('/opt/quant-fabric'); A=R/'06_services/cloud-hub-api'
tid='worker-self-update-local-01-001-082'
out={'observed_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'read_only':True,'task_id':tid,'physical_records':[]}
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=2)
c.execute('PRAGMA query_only=ON'); deadline=time.monotonic()+6
c.set_progress_handler(lambda:int(time.monotonic()>deadline),10000)
rows=c.execute("SELECT o.ledger_path,o.payload_json,o.commit_seq,o.ordinal,o.payload_sha256,k.command_id,k.commit_sha256 FROM outbox o JOIN commits k ON k.commit_seq=o.commit_seq WHERE o.ledger_path IN (?,?,?) AND json_extract(o.payload_json,'$.task_id')=? ORDER BY o.commit_seq,o.ordinal LIMIT 129",tuple(str(R/'14_ledgers'/n) for n in ('tasks.jsonl','evidence_index.jsonl','results.jsonl'))+(tid,)).fetchall()
assert len(rows)<129; c.close(); task={}; index={}; result={}
for path,raw,seq,ordinal,payload_sha,command,commit_sha in rows:
 row=json.loads(raw)
 assert (row.get('_v8_commit_seq'),row.get('_v8_projection_ordinal'),row.get('_v8_payload_sha256'),row.get('_v8_command_id'),row.get('_v8_commit_sha256'))==(seq,ordinal,payload_sha,command,commit_sha)
 name=Path(path).name
 out['physical_records'].append({'ledger':name,'commit_seq':seq,'ordinal':ordinal,'event':row.get('event'),'status':row.get('status'),'timestamp':row.get('timestamp'),'payload_sha256':payload_sha})
 if name=='tasks.jsonl':task=row
 if name=='results.jsonl':result=row
 if name=='evidence_index.jsonl' and row.get('evidence_type')=='worker_self_update':index=row
assert task and index and result
out['task']={k:task.get(k) for k in ('task_id','target_node','task_type','status','claimed_at','completed_at','claim_id','worker_generation','lease_fencing_required','result_fence_status','producer_attestation_status','_v8_commit_seq')}
out['task']['params']={k:task.get('params',{}).get(k) for k in ('target_worker_version','package_hash','source_hash','manifest_identity_hash')}
for key in ('manifest_url','download_url'):
 u=urlsplit(task.get('params',{}).get(key,'')); out['task']['params'][key]={'scheme':u.scheme,'host':u.hostname,'port':u.port,'path':u.path}
name=index['stored_as']; assert Path(name).name==name and name not in ('.','..')
fd=os.open(R/'03_evidence/inbox'/name,os.O_RDONLY|os.O_NOFOLLOW)
with os.fdopen(fd,'rb') as f:
 info=os.fstat(f.fileno()); assert stat.S_ISREG(info.st_mode) and 0<info.st_size<=1048576
 raw=f.read(1048577)
assert len(raw)==index['size_bytes'] and hashlib.sha256(raw).hexdigest()==index['content_sha256']
doc=json.loads(raw); att=index.get('producer_attestation') or {}; lineage=att.get('lineage') or {}; runtime=att.get('runtime_identity') or {}; binding=att.get('artifact_binding') or {}
auth=(att.get('attestation_status')=='VERIFIED' and att.get('authenticated_scope')=='node_bound'
 and att.get('runtime_identity_match') is True and att.get('conflicts')==[] and lineage.get('task_id')==tid
 and lineage.get('claim_id')==task.get('claim_id') and runtime.get('runtime_instance_id')==task.get('worker_generation')
 and binding.get('hub_computed') is True and binding.get('bound') is True and binding.get('artifact_sha256')==index['content_sha256']
 and doc.get('task_id')==tid and doc.get('node_id')==task.get('target_node') and doc.get('current_runtime_instance_id')==task.get('worker_generation')
 and doc.get('current_runtime_source_hash')==runtime.get('runtime_source_hash'))
assert auth and task.get('result_fence_status')=='lease_fence_match'
out['evidence']={'evidence_id':index.get('evidence_id'),'stored_as':name,'commit_seq':index['_v8_commit_seq'],'timestamp':index['timestamp'],
 'size_bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'canonical_physical_and_raw_binding_verified':auth,
 'metadata':{k:doc.get(k) for k in ('schema_version','task_id','task_type','node_id','started_at','finished_at','current_version','current_runtime_source_hash','current_runtime_instance_id','target_version','status_ok','update_state','activation_pending','restart_after_result')},
 'field_presence':{k:k in doc for k in ('target_version','download_url','expected_package_hash','actual_package_hash','phase','stage','traceback','bytes_received','response_status')},
 'error_code':'read_operation_timed_out' if doc.get('error')=='The read operation timed out' else 'other_redacted_engineering_error'}
out['result']={k:result.get(k) for k in ('status','timestamp','result_id','producer_attestation_status','_v8_commit_seq')}
details=result.get('details') or {}; out['result']['details_match_raw_stage_failure']=all(details.get(k)==doc.get(k) for k in ('task_id','update_state','error','started_at','finished_at'))
out['journals']={}; out['services']={}
for unit in ('cloud-hub-api-tls.service','cloud-hub-api.service','cloud-hub-worker-transport-mux.service'):
 p=subprocess.run(['journalctl','-u',unit,'--since','2026-09-09 14:02:00 UTC','--until','2026-09-09 14:07:00 UTC','-n','1500','-o','json','--no-pager'],capture_output=True,text=True,timeout=10)
 assert p.returncode==0 and len(p.stdout.encode())<4194304
 lines=p.stdout.splitlines(); access=[]; errors=[]; counts={}
 for line in lines:
  row=json.loads(line); msg=str(row.get('MESSAGE',''))
  m=re.search(r'(?:(\d+\.\d+\.\d+\.\d+):(\d+)\s+-\s+)?"(GET|POST|HEAD) ([^ ?\"]+)[^\"]*" (\d{3})',msg)
  if m:
   peer,port,method,path,status=m.groups(); key=method+' '+path+' '+status; counts[key]=counts.get(key,0)+1
   if path.startswith('/api/package/'):
    access.append({'at':datetime.datetime.fromtimestamp(int(row['__REALTIME_TIMESTAMP'])/1e6,datetime.timezone.utc).isoformat(),
      'pid':row.get('_PID'),'peer_ip':peer,'peer_port':int(port) if port else None,'method':method,'path':path,'status':int(status),
      'response_bytes_logged':None,'task_id_logged':None})
  kinds=re.findall(r'(?:TimeoutError|ConnectionResetError|BrokenPipeError|OSError|RuntimeError|Errno \d+)',msg)
  if kinds:errors.append({'unix_us':row.get('__REALTIME_TIMESTAMP'),'error_types':kinds})
 out['journals'][unit]={'start':'2026-09-09T14:02:00+00:00','end':'2026-09-09T14:07:00+00:00','entries_read':len(lines),'possibly_truncated':len(lines)==1500,'access_counts':counts,'package_access':access,'errors':errors}
 p=subprocess.run(['systemctl','show',unit,'--no-pager','-p','MainPID','-p','ActiveState','-p','ExecMainStartTimestamp','-p','NRestarts'],capture_output=True,text=True,timeout=5)
 out['services'][unit]=dict(line.split('=',1) for line in p.stdout.splitlines() if '=' in line)
out['sources']={}
for filename in ('main.py','worker_transport_mux.py'):
 raw=(A/filename).read_bytes(); source=raw.decode(); names={'package_download','current_worker_manifest_identity_hash'}
 spans=[]
 if filename=='main.py':
  for node in ast.parse(source).body:
   if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name in names:
    spans.append({'name':node.name,'start_line':node.lineno,'end_line':node.end_lineno,'source':ast.get_source_segment(source,node)})
 out['sources'][filename]={'path':str(A/filename),'sha256':hashlib.sha256(raw).hexdigest(),'spans':spans}
raw=(R/'11_packages/local-worker-client_windows_v1_manifest.json').read_bytes(); manifest=json.loads(raw)
canonical=json.dumps(manifest,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
pretty=(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n').encode()
out['manifest_representation']={'path':str(R/'11_packages/local-worker-client_windows_v1_manifest.json'),'raw_bytes':len(raw),'raw_sha256':hashlib.sha256(raw).hexdigest(),
 'canonical_bytes':len(canonical),'canonical_sha256':hashlib.sha256(canonical).hexdigest(),'bytes_saved':len(raw)-len(canonical),
 'saving_percent':round(100*(len(raw)-len(canonical))/len(raw),4),'exact_pretty_indent2_newline':raw==pretty,
 'json_value_equal':json.loads(canonical)==manifest,'task_identity_matches_canonical_sha256':task['params']['manifest_identity_hash']==hashlib.sha256(canonical).hexdigest(),
 'raw_header_hash_would_change':raw!=canonical,'canonical_remains_above_64KiB':len(canonical)>65536,'package_size_bytes':manifest.get('package_size_bytes'),
 'package_hash_unchanged_by_representation':manifest.get('package_hash')==task['params'].get('package_hash'),
 'source_hash_unchanged_by_representation':manifest.get('source_hash')==task['params'].get('source_hash')}
out['budget']={'http_requests':0,'package_downloads':0,'raw_engineering_artifacts_read':1,'ssh_sessions':1,'canonical_rows':len(rows),'remote_writes':0,'worker_direct_access':False}
print(json.dumps(out))
'''

if __name__=='__main__':
    raw=WORKER.read_bytes(); assert hashlib.sha256(raw).hexdigest()=='47cb59dbf9bc45028cfc0147ca30d1e1d4bdd42a6d5cd8cf1326784cfdfe8268'
    p=subprocess.run(['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','UpdateHostKeys=no','-o','ConnectTimeout=8',
        '-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'root@47.239.19.85','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python -B -'],
        input=REMOTE,capture_output=True,text=True,timeout=60)
    if p.returncode:raise RuntimeError(p.stderr[-1000:])
    out=json.loads(p.stdout); source=raw.decode()
    names={'_execute_worker_self_update','_fetch_worker_manifest','_download_url_to_file','_manifest_identity_hash'}
    out['worker_source']={'path':str(WORKER),'sha256':hashlib.sha256(raw).hexdigest(),'spans':[
        {'name':n.name,'start_line':n.lineno,'end_line':n.end_lineno,'source':ast.get_source_segment(source,n)}
        for n in ast.walk(ast.parse(source)) if isinstance(n,ast.FunctionDef) and n.name in names]}
    assert out['worker_source']['sha256']==out['evidence']['metadata']['current_runtime_source_hash']
    (HERE/'SNAPSHOT.json').write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps({k:v for k,v in out.items() if k not in ('sources','worker_source')}))

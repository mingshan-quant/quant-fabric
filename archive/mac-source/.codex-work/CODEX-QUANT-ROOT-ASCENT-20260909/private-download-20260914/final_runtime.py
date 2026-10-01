"""Bind real Worker receipt to the deployed API; no new network artifact GET."""
import json
from context import B, REMOTE, run, save, stage_files

CODE = 'BASE=' + repr(REMOTE) + r'''
import datetime,hashlib,json,os,sqlite3,subprocess,sys,time
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);sys.path.insert(0,str(R/'10_scripts'))
from worker_dispatch_gate import evaluate_worker_dispatch
from private_paired_artifact import read_private
from paired_research_contract import digest
t=json.loads((B/'probe118/task.json').read_bytes());tid=t['task_id']
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=4)
c.execute('PRAGMA query_only=ON');end=time.monotonic()+8;c.set_progress_handler(lambda:int(time.monotonic()>end),10000);c.execute('BEGIN')
rows=[];update=[]
for seq,ledger,raw in c.execute("SELECT commit_seq,ledger_path,payload_json FROM outbox WHERE commit_seq>=3385 AND (json_extract(payload_json,'$.task_id')=? OR json_extract(payload_json,'$.task_id')=?) ORDER BY commit_seq,ordinal LIMIT 101",(tid,'worker-self-update-local-01-001-100')):
 v=json.loads(raw);assert 'lease_token' not in v
 item={'commit':seq,'ledger':ledger,'payload_sha256':hashlib.sha256(raw.encode()).hexdigest(),'record':v}
 (rows if v.get('task_id')==tid else update).append(item)
assert len(rows)+len(update)<=100;c.close()
completed=[x for x in rows if x['ledger'].endswith('/results.jsonl') and x['record'].get('status')=='success']
assert len(completed)==1,'REAL_PROBE_RESULT_NOT_YET_SUCCESS'
uploads=[x for x in rows if x['ledger'].endswith('/evidence_index.jsonl') and x['record'].get('event')=='evidence_upload']
assert len(uploads)==1,'AMBIGUOUS_PROBE_EVIDENCE'
u=uploads[0]['record'];p=R/'03_evidence/inbox'/u['stored_as'];raw=p.read_bytes()
assert p.resolve().is_relative_to(R/'03_evidence/inbox') and not p.is_symlink()
assert hashlib.sha256(raw).hexdigest()==u['content_sha256'] and len(raw)==u['size_bytes']
e=json.loads(raw);tr=e['transport'];assert tr['mode']=='DOWNLOADED_VERIFIED' and tr['cache_hit'] is False
assert tr['sha256']=='ff7d0f833f9e4750474606896e10b97fcdb2488e4bd0fc4bb10cc384523d7131' and tr['bytes']==268972
assert len(tr['events'])==tr['attempts'] and tr['events'][-1]['ok'] is True
assert e['quality']['events']==73 and e['quality']['no_economic_results_computed'] is True
for k in ('engine_started','economic_execution_performed','allocation_created','reservation_created','settlement_performed','formal_acceptance'):
 assert e[k] is False,k
mf=R/'11_packages/local-worker-client_windows_v1_manifest.json';mraw=mf.read_bytes();m=json.loads(mraw)
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes())['workers']['local-01']
identity={k:n.get(k) for k in ('worker_version','runtime_source_hash','package_hash','manifest_identity_hash')}
assert identity==e['preflight_binding']['runtime_identity']
assert identity=={'worker_version':'1.1.23.118','runtime_source_hash':m['source_hash'],'package_hash':m['package_hash'],'manifest_identity_hash':digest(m)}
assert e['preflight_binding']['current_claim']['worker_generation']==n['runtime_instance_id']
paths=['06_services/cloud-hub-api/main.py','06_services/cloud-hub-api/worker_transport_mux.py',
 '10_scripts/paired_research_contract.py','10_scripts/private_paired_artifact.py','10_scripts/research_program_controller.py',
 '11_packages/local-worker-client_windows_v1/local_worker_client.py','11_packages/local-worker-client_windows_v1/qf_paired_worker.py',
 '11_packages/local-worker-client_windows_v1/qf_research_artifact_transport.py','11_packages/local-worker-client_windows_v1/qf_paired_calibration.py',
 '00_root_seed/current_root_package.json','11_packages/local-worker-client_windows_v1_manifest.json','11_packages/local-worker-client_windows_v1.zip']
pins=[]
for name in paths:
 q=R/name;assert q.is_file() and not q.is_symlink();body=q.read_bytes()
 pins.append({'path':str(q),'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest()})
assert pins[0]['sha256']=='33952aa0463871b77777109a8055c32a35f264c60113b5743dc038848665cf10'
assert pins[1]['sha256']=='8c33cd0304d88151fe82326de683139a1f6cf3c0d5f986b67cbc7f97862fe7b8'
assert pins[8]['sha256']=='0eb8096a9294799efe720b1502db8a68d601b553aa1ba8ced7081c326e1c8a05'
assert pins[9]['sha256']=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
source=t['params']['paired_input'];from urllib.parse import urlsplit
parts=urlsplit(source['url']).path.split('/');private=read_private(R/'11_packages/research_artifacts',parts[-2],parts[-1],'local-01')
assert hashlib.sha256(private).hexdigest()==tr['sha256'] and len(private)==tr['bytes']
def command(args):return subprocess.check_output(args,text=True,stderr=subprocess.STDOUT,timeout=10)
api_log=command(['journalctl','-u','cloud-hub-api-tls.service','--since','2026-09-14 01:53:00','--no-pager','-o','cat'])
mux_log=command(['journalctl','-u','cloud-hub-worker-transport-mux.service','--since','2026-09-14 01:53:00','--no-pager','-o','cat'])
assert len(api_log.encode())<262144 and len(mux_log.encode())<262144
server_records=[]
for line in api_log.splitlines():
 if 'private_artifact_transfer ' in line:server_records.append(json.loads(line.split('private_artifact_transfer ',1)[1]))
gate=evaluate_worker_dispatch('local-01',root=R,require_idle=True,required_version='V1.1.23.118',required_capabilities=['paired_live_preflight_v1'],task_risk_class='RESEARCH_EXECUTION',task_type='research_paired_calibration')
fs=os.statvfs(R)
print(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'task_id':tid,'records':rows,'update_records':update,
 'evidence':{'path':str(p),'sha256':u['content_sha256'],'bytes':len(raw),'raw_utf8':raw.decode(),'parsed':e},
 'node':{k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','runtime_instance_id','current_task','current_claim_id')},
 'deployed':pins,'server_transfer_records':server_records,'tls_journal':api_log,'mux_journal':mux_log,
 'services':command(['systemctl','show','cloud-hub-api.service','cloud-hub-api-tls.service','cloud-hub-worker-transport-mux.service','hermes-gateway-cloud-hub.service','-p','Id','-p','MainPID','-p','ActiveState','-p','ExecMainStartTimestamp','-p','NRestarts']),
 'sockets':command(['ss','-tonp','state','fin-wait-2']), 'gate':gate,'private_input_rehashed_without_outcome_read':True,
 'capacity':{'available_bytes':fs.f_bavail*fs.f_frsize,'free_inodes':fs.f_favail,'load':Path('/proc/loadavg').read_text()},
 'new_economic_attempts':0,'economic_result_increment':0,'independent_acceptance':False}))
'''
if __name__ == '__main__':
    out=run(CODE,60)
    p=save('runtime/final-runtime.json',out)
    stage_files([p,B/'final_runtime.py'])
    print(json.dumps({'path':str(p),'at':out['at'],'node':out['node'],'transport':out['evidence']['parsed']['transport'],
                      'server_transfers':out['server_transfer_records'],'gate':out['gate']['decision']}))

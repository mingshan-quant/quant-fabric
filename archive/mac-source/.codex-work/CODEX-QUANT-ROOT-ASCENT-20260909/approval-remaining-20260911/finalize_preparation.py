"""Bind prep evidence and publish only the same Mission's knowledge references."""
import datetime,hashlib,io,json,subprocess,tarfile
from pathlib import Path
B=Path(__file__).resolve().parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
now=datetime.datetime.now(datetime.timezone.utc).isoformat()
fresh=json.loads((B/'fresh-preparation.json').read_text())
prior=json.loads(fresh['documents']['approval-interaction-20260911/receipt.json']['text'])
command=prior['remaining_permission']['command']
assert hashlib.sha256(command.encode()).hexdigest()=='da3f8be01d0b17e87f89ade10a0c8685fa101d994accd2c6b26aef12542f8bf3'
assert fresh['old_process_present'] is False and not fresh['hermes_return_files']
receipt={'mission':B.parent.name,'at':now,'status':'REMAINING_SCOPE_AND_PERMISSION_PREPARED_NO_REVIEW_STARTED','source_receipt_sha256':sha(B/'source-receipt.json'),'readiness_path':str(B.name+'/READINESS.md'),'readiness_sha256':sha(B/'READINESS.md'),'fresh_p0_sha256':sha(B/'fresh-preparation.json'),'interface_evidence_sha256':sha(B/'interface-evidence.json'),'previous_checks_reused':11,'formal_acceptance':False,'canonical_receipt':None,'pending_native_prompt':False,'owner_available':False,'old_entry_consumed':True,'single_query_retry':False,'bounded_delegation_verified':False,'blocked_command_hash_verified':True,'code_or_policy_changed':False,'independent_tests_run':False,'economic_delta':0,'next_receiver':'Hermes via existing native attended mechanism AFTER Owner availability and actual scoped permission','scope_matrix':'READINESS.md','builder_not_acceptor':True}
coord={'mission':B.parent.name,'at':now,'status':'SCOPED_WAIT_OWNER_ATTENDANCE_NOT_DISPATCHED','receipt_sha256':None,'obligation':'Existing frozen scope adjudication and canonical consumption','receiver':'cloud-hub-01/Hermes independent context','new_task':False,'new_scheduler':False,'retry_old_session':False,'owner_action_now':'NONE_NOW; no prompt exists; await Owner availability before new native request','missing':['qualified remaining behavior/recovery evidence','scope verdict','controlled signing authorization exercised','actual canonical consumption receipt']}
with (B/'receipt.json').open('x') as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
coord['receipt_sha256']=sha(B/'receipt.json')
with (B/'coordination.json').open('x') as f:json.dump(coord,f,ensure_ascii=False,indent=2)
files=[p for p in B.iterdir() if p.is_file()]
index={'kind':'SUPPORTING_MISSION_EVIDENCE_NOT_NEW_ACCEPTANCE_TARGET','mission':B.parent.name,'created_at':now,'members':[{'path':p.name,'sha256':sha(p),'bytes':p.stat().st_size} for p in sorted(files)],'frozen_targets_unchanged':fresh['frozen_identities'],'independent_acceptance':False}
with (B/'evidence-index.json').open('x') as f:json.dump(index,f,ensure_ascii=False,indent=2)
SSH=['ssh','-F','/dev/null','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85']
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w') as t:
 for p in sorted(B.iterdir()):
  if p.is_file():t.add(p,arcname=B.name+'/'+p.name,recursive=False)
D='/opt/quant-fabric/04_reports/'+B.parent.name
gate='test "$(hostname)" = cloud-hub-01 && test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/instance-id)" = i-j6c5p1lit9c8w4oq4wlr && test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/region-id)" = cn-hongkong && test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/eipv4)" = 47.239.19.85'
subprocess.run(SSH+[gate+' && test ! -e '+D+'/'+B.name+' && tar -xf - --no-same-owner -C '+D],input=buf.getvalue(),check=True,timeout=40)
remote=r'''
import datetime,fcntl,hashlib,importlib.util,json
from pathlib import Path
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909');B=D/'approval-remaining-20260911'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for item in json.loads((B/'evidence-index.json').read_text())['members']:assert sha(B/item['path'])==item['sha256']
spec=importlib.util.spec_from_file_location('existing_index',D/'offline-collaboration-20260911/existing_index_writer.py');w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
fresh=json.loads((B/'fresh-preparation.json').read_text())
with w.LOCK.open('a+') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX);before=w.INDEX.read_bytes()
 assert hashlib.sha256(before).hexdigest()==fresh['documents']['knowledge/delivery-checkpoint.json']['sha256'],'INDEX_CAS_CHANGED'
 with (B/'knowledge-index-preimage.json').open('xb') as f:f.write(before)
 current=json.loads(before);now=datetime.datetime.now(datetime.timezone.utc).isoformat()
 for entry in current['entries']:
  if entry['role'] in ('source_record','coordination'):
   p=B/('receipt.json' if entry['role']=='source_record' else 'coordination.json');entry.update(path=str(p.relative_to(D)),sha256=sha(p),recorded_at=now)
  w.validate_entry(entry)
 w.atomic_json(w.INDEX,current)
 out={'at':now,'status':'HUB_SAVED_HASH_MATCH_INDEX_UPDATED','evidence_index_sha256':sha(B/'evidence-index.json'),'before_sha256':hashlib.sha256(before).hexdigest(),'after_sha256':sha(w.INDEX),'canonical_write':False,'session_started':False,'rollback':'Under existing index lock restore this preimage only if current index still matches after_sha256; preserve source records and frozen deliveries.'}
 with (B/'hub-receipt.json').open('x') as f:json.dump(out,f,indent=2)
 print(json.dumps(out))
'''
p=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],input=remote,text=True,capture_output=True,check=True,timeout=30)
with (B/'hub-receipt.json').open('x') as f:f.write(p.stdout)
print(p.stdout)

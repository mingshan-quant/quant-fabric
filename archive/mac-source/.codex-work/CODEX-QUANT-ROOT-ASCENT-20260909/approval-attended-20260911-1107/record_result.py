"""Preserve native refusal facts and existing knowledge state; no native retry."""
import datetime,hashlib,io,json,subprocess,tarfile
from pathlib import Path
B=Path(__file__).resolve().parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
d=json.loads((B/'observation-111138.json').read_text());end=d['end']
assert end['session_id']=='20260911_190947_477fda' and end['status']=='NATIVE_TIMEOUT'
call=next(m for m in d['messages'] if m['id']==92243)
command=json.loads(json.loads(call['tool_calls'])[0]['function']['arguments'])['command']
assert hashlib.sha256(command.encode()).hexdigest()=='da3f8be01d0b17e87f89ade10a0c8685fa101d994accd2c6b26aef12542f8bf3'
now=datetime.datetime.now(datetime.timezone.utc).isoformat()
r={'mission':B.parent.name,'at':now,'status':'ATTENDED_NATIVE_TIMEOUT_STOPPED_NO_RETRY','user_report':'Owner reports double-clicked entry; actual startup confirmed','session_id':end['session_id'],'request_sha256':d['request_sha256'],'command_sha256':hashlib.sha256(command.encode()).hexdigest(),'start_at':d['start']['at'],'ended_at':end['at'],'native_process_exit':end['native_process_exit_code'],'launcher_exit':end['launcher_exit_code'],'tool_message_id':92244,'successful_tool_actions':0,'command_executed':False,'native_consent_received':False,'prompt_visibly_rendered':'UNKNOWN','raw_user_keys_received':'UNKNOWN','qualified_verdict':None,'canonical_receipt':None,'economic_delta':0,'automatic_retry':False,'owner_action':'Do not reopen; clarify whether native Allow once option was visible','next_receiver':'Codex same-Mission interaction diagnosis awaiting one visibility fact; Hermes remains stopped','raw_capture_sha256':sha(B/'observation-111138.json'),'builder_custody_not_acceptance':True}
with (B/'receipt.json').open('x') as f:json.dump(r,f,ensure_ascii=False,indent=2)
with (B/'launch_end.json').open('x') as f:json.dump(end,f,ensure_ascii=False,indent=2)
coord={'mission':B.parent.name,'at':now,'status':r['status'],'receipt_sha256':sha(B/'receipt.json'),'new_session_id':end['session_id'],'existing_obligation':'Same original independent acceptance; no new task','next_condition':'Clarify actual native prompt visibility; no automatic reopening','formal_acceptance':False,'no_new_research':True}
with (B/'coordination.json').open('x') as f:json.dump(coord,f,indent=2)
ssh=['ssh','-F','/dev/null','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85']
names=['receipt.json','coordination.json','observation-111138.json','observe.py','record_result.py','probe-receipt.json','desktop-preimage.json']
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w') as t:
 for n in names:t.add(B/n,arcname=B.name+'/'+n,recursive=False)
rd='/opt/quant-fabric/04_reports/'+B.parent.name
subprocess.run(ssh+['test "$(hostname)" = cloud-hub-01 && test ! -e '+rd+'/'+B.name+'/receipt.json && tar -xf - --no-same-owner -C '+rd],input=buf.getvalue(),check=True,timeout=30)
remote=r'''
import datetime,fcntl,hashlib,importlib.util,json
from pathlib import Path
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909');B=D/'approval-attended-20260911-1107'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert not Path('/proc/611461').exists(),'REVIEW_PROCESS_STILL_EXISTS'
assert json.loads((B/'launch_end.json').read_text())['status']=='NATIVE_TIMEOUT'
spec=importlib.util.spec_from_file_location('existing',D/'offline-collaboration-20260911/existing_index_writer.py');w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
with w.LOCK.open('a+') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX);before=w.INDEX.read_bytes();current=json.loads(before)
 with (B/'knowledge-index-preimage.json').open('xb') as f:f.write(before)
 assert current['mission']==D.name
 now=datetime.datetime.now(datetime.timezone.utc).isoformat()
 for e in current['entries']:
  if e['role'] in ('source_record','coordination','native_approval'):
   name={'source_record':'receipt.json','coordination':'coordination.json','native_approval':'launch_end.json'}[e['role']]
   p=B/name;e.update(path=str(p.relative_to(D)),sha256=sha(p),recorded_at=now)
  w.validate_entry(e)
 w.atomic_json(w.INDEX,current)
 out={'at':now,'before_sha256':hashlib.sha256(before).hexdigest(),'after_sha256':sha(w.INDEX),'receipt_sha256':sha(B/'receipt.json'),'review_process_absent':True,'canonical_write':False,'retry':False}
 with (B/'hub-result-receipt.json').open('x') as f:json.dump(out,f,indent=2)
 print(json.dumps(out))
'''
p=subprocess.run(ssh+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],input=remote,text=True,capture_output=True,check=True,timeout=20)
with (B/'hub-result-receipt.json').open('x') as f:f.write(p.stdout)
print(p.stdout)

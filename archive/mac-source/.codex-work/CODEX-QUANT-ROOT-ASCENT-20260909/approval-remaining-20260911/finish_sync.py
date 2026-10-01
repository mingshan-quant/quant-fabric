"""Verify publication observations once; never convert custody into acceptance."""
import datetime,hashlib,io,json,subprocess,tarfile
from pathlib import Path
B=Path(__file__).resolve().parent;K=B.parent/'knowledge'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
now=datetime.datetime.now(datetime.timezone.utc).isoformat()
checks=[]
for label,name in [('entry','PUBLISHED_ENTRY.md'),('latest','latest_handoff.md')]:
 r=json.loads((B/('cloud-'+label+'-readback.json')).read_text());raw=r['content'].encode('utf-8')
 assert raw==(B/name).read_bytes(),'CLOUD_TEXT_READBACK_MISMATCH'
 checks.append({'file_id':r['id'],'url':r['url'],'modified_at':r['modified_time'],'local_path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'readback_scope':'FULL_CONNECTOR_UTF8_TEXT_BYTES_MATCH'})
cloud={'at':now,'status':'SESSION_UPLOAD_AND_READBACK_MATCH','files':checks,'unattended_hub_publication':'DEFAULT_GOOGLE_TOKEN_PATH_ABSENT','not_long_term_oauth_proof':True}
last=json.loads((K/'runtime/last-run.json').read_text());state=json.loads((K/'runtime/pull-state.json').read_text())
note=Path('/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志/'+B.parent.name+'.md')
assert sha(note)==state['entry_sha256'] and last['remote_sha256']==sha(B/'latest_handoff.md')
assert note.read_bytes().count((B/'latest_handoff.md').read_bytes())==1
mac={'at':now,'status':'NATURAL_LAUNCHD_PULL_AND_NOTE_READBACK_MATCH','last_run':last,'note':str(note),'note_sha256':sha(note),'launchd_label':'com.dengmingshan.quant-root-ascent-20260909.knowledge-pull','launchd_runs_observed':31,'last_exit_code':0,'interval_seconds':900,'manual_pull_this_turn':False,'multi_day_offline_proof':False}
for name,value in [('cloud-reference.json',cloud),('mac-reference.json',mac)]:
 with (B/name).open('x') as f:json.dump(value,f,ensure_ascii=False,indent=2)
completion={'mission':B.parent.name,'at':now,'status':'PREPARATION_COMPLETE_NATIVE_ATTENDANCE_AND_QUALIFIED_VERDICT_PENDING','source_identity_correction':json.loads((B/'source-identity-correction.json').read_text()),'readiness_sha256':sha(B/'READINESS.md'),'previous_successful_tool_results_referenced':11,'independent_standards_claimed_passed':0,'qualified_verdict':None,'canonical_receipt':None,'new_review_started':False,'economic_delta':0,'entry':checks[0],'cloud_reference_sha256':sha(B/'cloud-reference.json'),'mac_reference_sha256':sha(B/'mac-reference.json'),'hub_unattended_gap':'DEFAULT_GOOGLE_TOKEN_PATH_ABSENT','no_new_owner_prompt':True,'remaining_native_condition':'Owner availability, then exact native per-action permissions where required; no existing stopped session reuse','next_receiver':'Qualified Hermes original scope review, not dispatched this turn'}
with (B/'completion.json').open('x') as f:json.dump(completion,f,ensure_ascii=False,indent=2)
new=['received-original.txt','source-identity-correction.json','correct_text_identity.py','prepare_publication.py','cloud-entry-preimage.md','PUBLISHED_ENTRY.md','latest_handoff.md','cloud-entry-readback.json','cloud-latest-readback.json','cloud-reference.json','mac-reference.json','completion.json','finish_sync.py']
artifact={'kind':'APPEND_ONLY_PREPARATION_AND_PUBLICATION_CORRECTION','mission':B.parent.name,'base_evidence_index_sha256':sha(B/'evidence-index.json'),'files':[{'path':name,'sha256':sha(B/name)} for name in new]}
with (B/'publication-index.json').open('x') as f:json.dump(artifact,f,indent=2)
new.append('publication-index.json')
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w') as t:
 for name in new:t.add(B/name,arcname=B.name+'/'+name,recursive=False)
SSH=['ssh','-F','/dev/null','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85']
D='/opt/quant-fabric/04_reports/'+B.parent.name
subprocess.run(SSH+['test "$(hostname)" = cloud-hub-01 && test ! -e '+D+'/'+B.name+'/completion.json && tar -xf - --no-same-owner -C '+D],input=buf.getvalue(),check=True,timeout=30)
remote=r'''
import datetime,fcntl,hashlib,importlib.util,json
from pathlib import Path
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909');B=D/'approval-remaining-20260911'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
for m in json.loads((B/'publication-index.json').read_text())['files']:assert sha(B/m['path'])==m['sha256']
spec=importlib.util.spec_from_file_location('existing_index',D/'offline-collaboration-20260911/existing_index_writer.py');w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
with w.LOCK.open('a+') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX);before=w.INDEX.read_bytes()
 assert hashlib.sha256(before).hexdigest()==json.loads((B/'hub-receipt.json').read_text())['after_sha256']
 with (B/'knowledge-sync-preimage.json').open('xb') as f:f.write(before)
 current=json.loads(before);now=datetime.datetime.now(datetime.timezone.utc).isoformat()
 replacements={'source_record':'completion.json','google_upload':'cloud-reference.json','mac_mirror':'mac-reference.json'}
 for e in current['entries']:
  if e['role'] in replacements:
   p=B/replacements[e['role']];e.update(path=str(p.relative_to(D)),sha256=sha(p),recorded_at=now)
  w.validate_entry(e)
 w.atomic_json(w.INDEX,current)
 out={'at':now,'before_sha256':hashlib.sha256(before).hexdigest(),'after_sha256':sha(w.INDEX),'completion_sha256':sha(B/'completion.json'),'status':'PUBLICATION_PROOFS_INDEXED','no_canonical_or_approval_write':True,'rollback':'Restore knowledge-sync-preimage.json under original lock only if current hash matches after_sha256.'}
 with (B/'sync-receipt.json').open('x') as f:json.dump(out,f,indent=2)
 print(json.dumps(out))
'''
p=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],input=remote,text=True,capture_output=True,check=True,timeout=30)
with (B/'sync-receipt.json').open('x') as f:f.write(p.stdout)
print(p.stdout)

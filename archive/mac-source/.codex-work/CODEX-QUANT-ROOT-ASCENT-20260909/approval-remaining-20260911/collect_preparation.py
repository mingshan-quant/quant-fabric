"""Read-only coordination inventory; never execute a reviewer test or signing action."""
import datetime, hashlib, json, subprocess
from pathlib import Path
B = Path(__file__).resolve().parent
SSH = ['ssh','-F','/dev/null','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85']
remote = r'''
import datetime,hashlib,json,sqlite3,socket,urllib.request
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';B=D/'approval-interaction-20260911'
host={k:urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip() for k in ['instance-id','region-id','eipv4']}
assert host=={'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'} and socket.gethostname()=='cloud-hub-01'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
man=json.loads((B/'supporting_manifest_r1.json').read_text())
registry=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_text())
fields=('delivery_identity','manifest_sha256','status','registry_role','canonical_accepted','acceptance_evidence_path','acceptance_evidence_sha256','accepted_at','canonical_decision')
scopes={m['path']:[{k:r.get(k) for k in fields} for r in registry.get('deliveries',[]) if r.get('manifest_sha256')==m['sha256']] for m in man['unchanged_mature_scopes']}
paths=['MISSION.md','R2_FROZEN/README.md','r3/FROZEN/README.md','r3/independent_acceptance_request.md','approval-20260910-055218/REVIEW_CHECKLIST.md','research/claim-no-result-20260911/independent_acceptance_package.json','monitor-daily-20260911/independent_acceptance_package.json','offline-collaboration-20260911/frozen/independent_acceptance_package.json','approval-interaction-20260911/INDEPENDENT_PACKAGE.md','approval-interaction-20260911/receipt.json','approval-interaction-20260911/coordination.json','approval-interaction-20260911/launch_end.json','knowledge/delivery-checkpoint.json','knowledge/latest_handoff.md']
docs={}
for rel in paths:
 p=D/rel
 docs[rel]={'exists':p.is_file(),'sha256':sha(p) if p.is_file() else None,'text':p.read_text() if p.is_file() else None}
c=sqlite3.connect('file:'+str(R/'09_configs/hermes/state.db')+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
sessions=[]
for r in c.execute("SELECT DISTINCT session_id FROM messages WHERE id>=92222 AND role='user' AND instr(content,?)>0",(D.name,)):
 s=dict(c.execute('SELECT * FROM sessions WHERE id=?',(r[0],)).fetchone())
 sessions.append({k:v for k,v in s.items() if k in ('id','source','created_at','started_at','ended_at','end_reason','model','provider')})
own=[{'path':str(p.relative_to(D)),'sha256':sha(p)} for p in D.glob('approval*/hermes-return/**/*') if p.is_file() and not p.is_symlink()]
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'host':host,'registry_scopes':scopes,'sessions_since_review':sessions,'hermes_return_files':own,'documents':docs,'frozen_identities':{m['path']:sha(D/m['path']) for m in man['unchanged_mature_scopes']},'config_sha256':sha(R/'09_configs/hermes/config.yaml'),'scanner_sha256':sha(R/'09_configs/hermes/bin/tirith'),'root_pointer_sha256':sha(R/'00_root_seed/current_root_package.json'),'helpers':{n:sha(R/'10_scripts'/n) for n in ['hub_canonical_accept.py','canonical_delivery_registry.py']},'old_process_present':Path('/proc/600642').exists(),'native_review_launched':False,'independent_tests_executed':False,'canonical_writes':False}
print(json.dumps(out,ensure_ascii=False))
'''
p=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],input=remote,text=True,capture_output=True,timeout=45,check=True)
data=json.loads(p.stdout)
with (B/'fresh-preparation.json').open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
source=(B/'received-contract.txt').read_bytes()
receipt={'mission':B.parent.name,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source':json.loads((B/'source-metadata.json').read_text()),'content_sha256':hashlib.sha256(source).hexdigest(),'bytes':len(source),'identity_scope':'FETCHED_UTF8_TEXT','fresh_preparation_sha256':hashlib.sha256((B/'fresh-preparation.json').read_bytes()).hexdigest(),'native_session_start':False,'canonical_write':False,'economic_delta':0,'receiver':'OpenAI Codex Builder; same Mission'}
with (B/'source-receipt.json').open('x') as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
print(json.dumps({k:v for k,v in data.items() if k!='documents'},ensure_ascii=False,indent=2))
for rel in ['R2_FROZEN/README.md','r3/FROZEN/README.md','knowledge/latest_handoff.md']:
 print(rel, data['documents'][rel]['text'])

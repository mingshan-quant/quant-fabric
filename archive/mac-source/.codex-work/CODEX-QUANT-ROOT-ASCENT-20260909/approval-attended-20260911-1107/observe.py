"""Read only the exact new review and preserve observations without adjudication."""
import datetime,hashlib,json,subprocess
from pathlib import Path
B=Path(__file__).resolve().parent
SSH=['ssh','-F','/dev/null','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85']
remote=r'''
import datetime,hashlib,json,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric');D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909';B=D/'approval-attended-20260911-1107'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
start=json.loads((B/'launch_started.json').read_text());prompt=(B/'REVIEW_REQUEST_R1.md').read_text()
c=sqlite3.connect('file:'+str(R/'09_configs/hermes/state.db')+'?mode=ro',uri=True);c.row_factory=sqlite3.Row
matches=c.execute("SELECT DISTINCT session_id FROM messages WHERE id>? AND role='user' AND content=?",(start['message_watermark'],prompt)).fetchall()
assert len(matches)==1,'EXACT_SESSION_NOT_UNIQUE'
sid=matches[0][0];session=dict(c.execute('SELECT * FROM sessions WHERE id=?',(sid,)).fetchone())
messages=[dict(r) for r in c.execute('SELECT * FROM messages WHERE session_id=? ORDER BY id',(sid,))]
own=[{'path':str(p.relative_to(B)),'sha256':sha(p),'bytes':p.stat().st_size} for p in (B/'hermes-return').rglob('*') if p.is_file() and not p.is_symlink()]
registry=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_text())
man=json.loads((D/'approval-interaction-20260911/supporting_manifest_r1.json').read_text())
fields=['delivery_identity','manifest_sha256','status','registry_role','canonical_accepted','acceptance_evidence_path','acceptance_evidence_sha256','accepted_at','canonical_decision']
scopes={m['path']:[{k:r.get(k) for k in fields} for r in registry.get('deliveries',[]) if r.get('manifest_sha256')==m['sha256']] for m in man['unchanged_mature_scopes']}
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'request_sha256':sha(B/'REVIEW_REQUEST_R1.md'),'start':start,'session':session,'messages':messages,'end':json.loads((B/'launch_end.json').read_text()) if (B/'launch_end.json').exists() else None,'hermes_files':own,'registry_scopes':scopes,'builder_custody_not_acceptance':True}
print(json.dumps(out,ensure_ascii=False))
'''
p=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],input=remote,text=True,capture_output=True,check=True,timeout=20)
data=json.loads(p.stdout);name='observation-'+datetime.datetime.now(datetime.timezone.utc).strftime('%H%M%S')+'.json'
with (B/name).open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
summary={'path':str(B/name),'at':data['at'],'session':{k:v for k,v in data['session'].items() if k in ['id','started_at','ended_at','end_reason','model']},'end':data['end'],'hermes_files':data['hermes_files'],'last_messages':[{'id':m['id'],'role':m['role'],'tool':m.get('tool_name'),'content':m.get('content','')[:4000],'tool_calls':m.get('tool_calls')} for m in data['messages'][-4:]]}
print(json.dumps(summary,ensure_ascii=False,indent=2))

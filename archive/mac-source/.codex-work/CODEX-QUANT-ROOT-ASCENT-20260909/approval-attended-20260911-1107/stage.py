import ast,datetime,hashlib,io,json,os,shutil,subprocess,tarfile
from pathlib import Path
B=Path(__file__).resolve().parent;D=B.parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
old=D/'approval-interaction-20260911'
assert sha(old/'launch_review_r1.py')=='78c673f85492e8b82ff032cddb684b068c270c4a186f350620fbb7d4d0b111aa'
assert (B/'launch_review.py').read_text()==(old/'launch_review_r1.py').read_text().replace("A = D / 'approval-interaction-20260911'","A = D / 'approval-attended-20260911-1107'")
shutil.copy2(old/'outcome.py',B/'outcome.py')
ast.parse((B/'launch_review.py').read_text())
subprocess.run(['zsh','-n',str(B/'Open_Hub_Hermes.command')],check=True)
os.chmod(B/'Open_Hub_Hermes.command',0o700)
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'mission':D.name,'kind':'NEW_ATTENDED_ATTEMPT_SAME_ACCEPTANCE_OBLIGATION','owner_attendance':'Explicit current user message; not native command approval','native_answer_injection':False,'old_session_resume':False,'launcher_delta':'Attempt directory only; same tested implementation and bounds','files':{n:sha(B/n) for n in ['launch_review.py','outcome.py','REVIEW_REQUEST_R1.md','Open_Hub_Hermes.command']},'native_session_started':False,'approval_policy_changed':False}
with (B/'preparation-receipt.json').open('x') as f:json.dump(receipt,f,indent=2)
ssh=['ssh','-F','/dev/null','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85']
rd='/opt/quant-fabric/04_reports/'+D.name
gate='test "$(hostname)" = cloud-hub-01 && test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/instance-id)" = i-j6c5p1lit9c8w4oq4wlr && test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/region-id)" = cn-hongkong && test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/eipv4)" = 47.239.19.85'
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w') as t:
 for p in B.iterdir():
  if p.is_file():t.add(p,arcname=B.name+'/'+p.name,recursive=False)
subprocess.run(ssh+[gate+' && test ! -e '+rd+'/'+B.name+' && tar -xf - --no-same-owner -C '+rd],input=buf.getvalue(),check=True,timeout=30)
p=subprocess.run(ssh+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B '+rd+'/'+B.name+'/launch_review.py --probe'],text=True,capture_output=True,check=True,timeout=20)
probe=json.loads(p.stdout);assert probe['mode']=='ATTENDED_NATIVE_TTY' and probe['request_sha256']==receipt['files']['REVIEW_REQUEST_R1.md']
with (B/'probe-receipt.json').open('x') as f:json.dump(probe,f,indent=2)
link=Path.home()/'Desktop/Hub-Hermes-验收入口.command'
assert link.is_symlink() and link.resolve()==old/'Open_Hub_Hermes_R1.command'
with (B/'desktop-preimage.json').open('x') as f:json.dump({'path':str(link),'target':str(link.resolve()),'sha256':sha(link.resolve())},f,indent=2)
temp=link.with_name(link.name+'.new-1107');temp.symlink_to(B/'Open_Hub_Hermes.command');os.replace(temp,link)
assert link.resolve()==B/'Open_Hub_Hermes.command'
print(json.dumps({'entry':str(link),'target':str(link.resolve()),'probe':probe,'native_session_started':False},ensure_ascii=False))

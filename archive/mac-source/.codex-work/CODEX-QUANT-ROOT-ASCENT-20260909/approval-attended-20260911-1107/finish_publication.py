import datetime,hashlib,io,json,subprocess,tarfile
from pathlib import Path
B=Path(__file__).resolve().parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
proof=[]
for label,name in [('entry','ENTRY.md'),('latest','latest_handoff.md')]:
 r=json.loads((B/('cloud-'+label+'-readback.json')).read_text())
 assert r['content'].encode()==(B/name).read_bytes()
 proof.append({'id':r['id'],'modified_at':r['modified_time'],'sha256':sha(B/name),'bytes':(B/name).stat().st_size,'readback':'FULL_UTF8_MATCH'})
mac=json.loads((B.parent/'knowledge/runtime/last-run.json').read_text())
assert mac['remote_sha256']==sha(B/'latest_handoff.md')
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'cloud':proof,'mac':mac,'mac_trigger':'EXISTING_PULL_INVOKED_ONCE','hub_unattended_google':'DEFAULT_GOOGLE_TOKEN_PATH_ABSENT','economic_delta':0,'independent_acceptance':False,'native_retry':False}
with (B/'publication-receipt.json').open('x') as f:json.dump(receipt,f,indent=2)
names=['ENTRY.md','latest_handoff.md','cloud-entry-readback.json','cloud-latest-readback.json','publication-receipt.json','finish_publication.py']
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w') as t:
 for n in names:t.add(B/n,arcname=B.name+'/'+n,recursive=False)
ssh=['ssh','-F','/dev/null','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85']
D='/opt/quant-fabric/04_reports/'+B.parent.name
subprocess.run(ssh+['test "$(hostname)" = cloud-hub-01 && test ! -e '+D+'/'+B.name+'/publication-receipt.json && tar -xf - --no-same-owner -C '+D],input=buf.getvalue(),check=True,timeout=30)
p=subprocess.run(ssh+['sha256sum '+D+'/'+B.name+'/ENTRY.md '+D+'/'+B.name+'/publication-receipt.json'],capture_output=True,text=True,check=True,timeout=20)
assert p.stdout.split()[0]==sha(B/'ENTRY.md')
print(p.stdout)

import datetime,hashlib,io,json,subprocess,tarfile
from pathlib import Path
B=Path(__file__).resolve().parent
checks=[]
for label,name in [('entry','FINAL_ENTRY.md'),('latest','latest_handoff-final.md')]:
 r=json.loads((B/('final-cloud-'+label+'.json')).read_text());raw=r['content'].encode()
 assert raw==(B/name).read_bytes(),label
 checks.append({'id':r['id'],'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'modified_at':r['modified_time'],'readback':'FULL_FETCHED_UTF8_BYTES_MATCH'})
record={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'publication':checks,'mac':json.loads((B/'mac-final-readback.json').read_text()),'canonical_acceptance':False,'new_native_session':False,'economic_delta':0,'index_update_again':False,'reason':'No recursive receipt-index republishing loop; existing index points to verified publication observations.'}
with (B/'final-publication-receipt.json').open('x') as f:json.dump(record,f,indent=2)
names=['FINAL_ENTRY.md','latest_handoff-final.md','mac-final-readback.json','final-cloud-entry.json','final-cloud-latest.json','final_publication.py','close_publication.py','final-publication-receipt.json']
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w') as t:
 for n in names:t.add(B/n,arcname=B.name+'/'+n,recursive=False)
ssh=['ssh','-F','/dev/null','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85']
D='/opt/quant-fabric/04_reports/'+B.parent.name
subprocess.run(ssh+['test "$(hostname)" = cloud-hub-01 && test ! -e '+D+'/'+B.name+'/FINAL_ENTRY.md && tar -xf - --no-same-owner -C '+D],input=buf.getvalue(),check=True,timeout=25)
remote=subprocess.run(ssh+['sha256sum '+D+'/'+B.name+'/FINAL_ENTRY.md '+D+'/'+B.name+'/final-publication-receipt.json'],capture_output=True,text=True,check=True,timeout=20)
assert remote.stdout.split()[0]==checks[0]['sha256']
print(remote.stdout)
print(json.dumps(record,indent=2))

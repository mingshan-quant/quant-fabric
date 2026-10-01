"""Persist one bounded authorized integration process on Hub, never on Mac."""
import hashlib
import json
import subprocess
from context import B,D,PY,SSH

def main():
    names=['runtime_cutover.py','flash-migration/flash_migration.py']
    payload={n:(B/n).read_text() for n in names}
    script=r'''
import datetime,hashlib,json,os,pathlib,subprocess,urllib.request
B=pathlib.Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/integrated-20260912')
for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
 assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
payload=PAYLOAD
os.umask(0o077)
for name,content in payload.items():
 p=B/name;raw=content.encode();compile(raw,name,'exec')
 if p.exists():assert p.read_bytes()==raw,'Staged source identity conflict'
 else:p.write_bytes(raw)
run=B/'hermes-upgrade/main-launch-receipt.json'
if run.exists():
 print(run.read_text());raise SystemExit(0)
log=B/'hermes-upgrade/main-cutover.private.log'
with log.open('xb') as out:
 p=subprocess.Popen(['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python','-B',str(B/'runtime_cutover.py')],stdin=subprocess.DEVNULL,stdout=out,stderr=out,start_new_session=True,cwd=B)
receipt={'pid':p.pid,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'log':str(log),
 'source_sha256':hashlib.sha256((B/'runtime_cutover.py').read_bytes()).hexdigest(),'new_daemon':False,'approval_session':False}
with run.open('x') as f:json.dump(receipt,f,indent=2)
print(json.dumps(receipt))
'''.replace('PAYLOAD',repr(payload))
    p=subprocess.run(SSH+[PY+' -B -'],input=script,text=True,capture_output=True,check=True,timeout=40)
    result=json.loads(p.stdout)
    target=B/'runtime-launch.json'
    if not target.exists():target.write_text(json.dumps(result,indent=2))
    print(json.dumps(result))

if __name__=='__main__':main()

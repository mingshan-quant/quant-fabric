import hashlib,json,subprocess,shlex
from pathlib import Path
from datetime import datetime,timezone

OUT=Path(__file__).parent/'source'
def save(path,body):
 p=OUT/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(body)
 return {'path':path,'sha256':hashlib.sha256(body).hexdigest(),'size_bytes':len(body)}
def remote(code):
 return subprocess.check_output(['ssh','cloud-hub-01','python3','-c',shlex.quote(code)])
pins={
 'hermes':('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.5-f97608f178d1-20260927-staged','https://github.com/NousResearch/hermes-agent.git','f97608f178d1ffeca59860195ab7da295f7c8e5f'),
 'freqtrade':('/opt/quant-fabric/06_services/freqtrade/freqtrade-2026.8-20260902T001001+0800','https://github.com/freqtrade/freqtrade.git','9f10e357a93c1dcf10c2a2b367659214d89c073e')}
records=[]
for name,(root,url,commit) in pins.items():
 for file in ('pyproject.toml','uv.lock','LICENSE','requirements.txt'):
  body=remote(f'import pathlib,sys;p=pathlib.Path({root!r})/{file!r};sys.stdout.buffer.write(p.read_bytes() if p.is_file() else b"")')
  if body: records.append(save(f'third_party/{name}/{file}',body))
 if name=='freqtrade':
  body=subprocess.check_output(['ssh','cloud-hub-01',f'git -C {shlex.quote(root)} diff HEAD -- freqtrade/freqtradebot.py'])
  if body: records.append(save('third_party/freqtrade/project.patch',body))
 code=f'import json,subprocess;from pathlib import Path;r=Path({root!r});print(json.dumps(dict(commit=subprocess.check_output(["git","-C",str(r),"rev-parse","HEAD"]).decode().strip(),source={url!r},path=str(r),tracked_delta=subprocess.check_output(["git","-C",str(r),"diff","--name-only","HEAD"]).decode().splitlines(),install_date="NOT_PROVEN")))'
 info=json.loads(remote(code)); records.append(save(f'evidence/{name}-upstream.json',(json.dumps(info,indent=2)+'\n').encode()))
# Locked names/versions only, never pip URLs or service environments.
for name,python in [('api','/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python'),('hermes',pins['hermes'][0]+'/venv/bin/python')]:
 script='import importlib.metadata;print("\\n".join(sorted({d.metadata["Name"]+"=="+d.version for d in importlib.metadata.distributions() if d.metadata["Name"]})))'
 body=subprocess.check_output(['ssh','cloud-hub-01',shlex.quote(python)+' -c '+shlex.quote(script)])
 records.append(save(f'deploy/requirements-{name}-snapshot.txt',body))
units=['cloud-hub-api.service','cloud-hub-api-tls.service','cloud-hub-worker-transport-mux.service','hermes-gateway-cloud-hub.service','quant-fabric-self-operating-daemon.service']
for unit in units:
 body=subprocess.check_output(['ssh','cloud-hub-01','systemctl','cat',unit,'--no-pager'])
 records.append(save('deploy/systemd/'+unit,body))
code='''import pathlib,json,platform,os,subprocess
mem={l.split(':')[0]:l.split(':')[1].strip() for l in pathlib.Path('/proc/meminfo').read_text().splitlines()}
print(json.dumps(dict(host='cloud-hub-01',architecture=platform.machine(),os_release=pathlib.Path('/etc/os-release').read_text(),cpu_count=os.cpu_count(),memory_total_kib=mem['MemTotal'],memory_available_kib=mem['MemAvailable'],filesystem=subprocess.check_output(['df','-B1','/']).decode(),inodes=subprocess.check_output(['df','-i','/']).decode(),services=subprocess.check_output(['systemctl','is-active','cloud-hub-api.service','hermes-gateway-cloud-hub.service','quant-fabric-self-operating-daemon.service']).decode(),hermes_pointer=str(pathlib.Path('/opt/quant-fabric/06_services/hermes/hermes-agent').resolve()),install_dates='NOT_PROVEN')))
'''
snapshot=json.loads(remote(code));snapshot['fact_cutoff_utc']=datetime.now(timezone.utc).isoformat()
snapshot['MacBook']={'os':subprocess.check_output(['sw_vers']).decode(),'architecture':subprocess.check_output(['uname','-m']).decode().strip(),'role':'ENGINEERING_ENTRY_NOT_LONG_RUNNING_PRODUCTION_DEPENDENCY'}
snapshot['local-01']={'os':'Windows; no direct access in this import','source_package':'runtime/worker','source_version':'1.1.23.132','running_version':'NOT_REFRESHED_IN_THIS_READ_ONLY_IMPORT','hardware_capacity':'HISTORICAL_ONLY_NOT_REFRESHED','roles':['Worker','DeepSeek Harness','Freqtrade'],'Hermes':False,'CodeBuddy':'EMERGENCY_ONLY'}
snapshot['actual_model']={'model':'gpt-6.1-sol','reasoning_effort':'high','turn_id':'01a0f967-504f-76d0-afd2-b98132f142ce','source':'latest turn_context in native session journal','speed_requested':'Standard','speed_effective':'NOT_PROVEN'}
records.append(save('evidence/topology-snapshot.json',(json.dumps(snapshot,ensure_ascii=False,indent=2)+'\n').encode()))
(OUT/'evidence/support-artifacts.json').write_text(json.dumps(records,indent=2)+'\n')
print(json.dumps({'support_files':len(records),'bytes':sum(r['size_bytes'] for r in records)}))
